"""Assign scores and OMR jobs saved before accounts were introduced."""

import argparse
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from filelock import FileLock

from .main import MANAGED, accounts, omr
from .omr import KEY


def assign_scores(owner: str) -> int:
    count = 0
    for directory in MANAGED.glob('*'):
        metadata = directory / 'metadata.json'
        if not KEY.fullmatch(directory.name) or not metadata.is_file():
            continue
        labels = json.loads(metadata.read_text(encoding='utf-8'))
        if labels.get('owner'):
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
    args = parser.parse_args()
    accounts.start()
    with accounts.database() as db:
        account = db.execute('SELECT id FROM accounts WHERE username = ?', (args.username,)).fetchone()
    if account is None:
        parser.error('Create the account in ScoreViewer first.')

    omr.prepare_database()
    with FileLock(omr.root / 'ownership.lock'):
        scores = assign_scores(account['id'])
        with omr.database() as db:
            jobs = db.execute('UPDATE jobs SET owner = ? WHERE owner IS NULL', (account['id'],)).rowcount
    print(f'Assigned {scores} scores and {jobs} OMR jobs to {args.username}.')


if __name__ == '__main__':
    main()
