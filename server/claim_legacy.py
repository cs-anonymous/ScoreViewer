"""Assign scores and OMR jobs saved without a signed-in account."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock

from .accounts import TOKEN_PATTERN
from .main import MANAGED, accounts, omr
from .omr import KEY


def assign_scores(owner: str, previous_owner: str | None) -> int:
    count = 0
    for directory in MANAGED.glob('*'):
        metadata = directory / 'metadata.json'
        if not KEY.fullmatch(directory.name) or not metadata.is_file():
            continue
        labels = json.loads(metadata.read_text(encoding='utf-8'))
        if (labels.get('owner') or None) != previous_owner:
            continue
        labels['owner'] = owner
        pending = None
        try:
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=directory, delete=False) as output:
                pending = Path(output.name)
                json.dump(labels, output, ensure_ascii=False)
            pending.replace(metadata)
        finally:
            if pending is not None:
                pending.unlink(missing_ok=True)
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('username', help='Existing account that should receive the records')
    parser.add_argument('--guest-owner', help='Existing guest-… owner value recorded in the data')
    args = parser.parse_args()
    previous_owner = args.guest_owner
    if previous_owner is not None and (
        not previous_owner.startswith('guest-') or not TOKEN_PATTERN.fullmatch(previous_owner[6:])
    ):
        parser.error('--guest-owner must be the stored guest-… owner value.')
    accounts.start()
    with accounts.database() as db:
        account = db.execute('SELECT id FROM accounts WHERE username = ?', (args.username,)).fetchone()
    if account is None:
        parser.error('Create the account in NotaDance first.')

    omr.prepare_database()
    with FileLock(omr.root / 'ownership.lock'):
        scores = assign_scores(account['id'], previous_owner)
        with omr.database() as db:
            db.execute("""
                UPDATE agent_threads SET owner=? WHERE scope='omr' AND owner IS ?
                AND resource IN (SELECT id FROM jobs WHERE owner IS ?)
            """, (account['id'], previous_owner, previous_owner))
            jobs = db.execute('UPDATE jobs SET owner = ? WHERE owner IS ?', (account['id'], previous_owner)).rowcount
    print(f'Assigned {scores} scores and {jobs} OMR jobs to {args.username}.')


if __name__ == '__main__':
    main()
