"""Version timelines backed by deduplicated, compressed Kern snapshots."""

import hashlib
import json
import sqlite3
import zlib
from contextlib import contextmanager
from datetime import datetime, timezone

from fastapi import HTTPException
from pydantic import BaseModel, NonNegativeInt, PositiveInt


class RestoreVersion(BaseModel):
    version: PositiveInt
    head: NonNegativeInt


def prepare(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS history_kern (
            digest TEXT PRIMARY KEY,
            compressed BLOB NOT NULL
        );
        CREATE TABLE IF NOT EXISTS history_versions (
            scope TEXT NOT NULL,
            number INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            action TEXT NOT NULL,
            restored_from INTEGER,
            snapshot TEXT NOT NULL,
            changed TEXT NOT NULL,
            PRIMARY KEY (scope, number)
        );
    """)


@contextmanager
def score_database(directory, *, create=True):
    path = directory / 'history.sqlite3'
    db = sqlite3.connect(path if create else path.as_uri() + '?mode=ro', timeout=30, uri=not create)
    db.row_factory = sqlite3.Row
    try:
        if create:
            prepare(db)
        with db:
            yield db
    finally:
        db.close()


def latest(db, scope):
    return db.execute(
        'SELECT number, snapshot FROM history_versions WHERE scope=? ORDER BY number DESC LIMIT 1', (scope,),
    ).fetchone()


def version(db, scope, number):
    row = db.execute('SELECT snapshot FROM history_versions WHERE scope=? AND number=?', (scope, number)).fetchone()
    if row is None:
        raise HTTPException(404, 'Version not found.')
    return json.loads(row['snapshot'])


def restore_snapshot(db, scope, request):
    head = latest(db, scope)
    if (head['number'] if head else 0) != request.head:
        raise HTTPException(409, 'History changed. Reopen it before restoring.')
    return version(db, scope, request.version)


def timeline(db, scope):
    rows = db.execute("""
        SELECT number, created_at, action, restored_from, changed FROM history_versions
        WHERE scope=? ORDER BY number DESC
    """, (scope,))
    return [{**dict(row), 'changed': json.loads(row['changed'])} for row in rows]


def store_text(db, text):
    data = text.encode('utf-8')
    digest = hashlib.sha256(data).hexdigest()
    if not db.execute('SELECT 1 FROM history_kern WHERE digest=?', (digest,)).fetchone():
        db.execute('INSERT INTO history_kern VALUES (?,?)', (digest, zlib.compress(data)))
    return digest


def read_text(db, digest):
    row = db.execute('SELECT compressed FROM history_kern WHERE digest=?', (digest,)).fetchone()
    return zlib.decompress(row['compressed']).decode('utf-8')


def read_part(db, part):
    return {**part, 'text': read_text(db, part['text'])}


def snapshot_parts(db, snapshot):
    return {key: read_part(db, part) for key, part in snapshot.items()}


def append(db, scope, action, parts, *, restored_from=None, only_if_changed=False):
    head = latest(db, scope)
    before = json.loads(head['snapshot']) if head else {}
    snapshot = {str(key): {**part, 'text': store_text(db, part['text'])} for key, part in parts.items()}
    changed = sorted(int(key) for key in before.keys() | snapshot.keys() if before.get(key) != snapshot.get(key))
    if head and only_if_changed and not changed:
        return head['number']
    number = head['number'] + 1 if head else 1
    db.execute('INSERT INTO history_versions VALUES (?,?,?,?,?,?,?)', (
        scope, number, datetime.now(timezone.utc).isoformat(), action, restored_from,
        json.dumps(snapshot, ensure_ascii=False), json.dumps(changed),
    ))
    return number


def compare(db, scope, base, target, part=None):
    older = version(db, scope, base) if base else {}
    newer = version(db, scope, target)
    changed = sorted(int(key) for key in older.keys() | newer.keys() if older.get(key) != newer.get(key))
    selected = part if part is not None else next(iter(changed), 0)

    def read(snapshot):
        value = snapshot.get(str(selected))
        return read_part(db, value) if value is not None else None

    return {'part': selected, 'changed': changed, 'before': read(older), 'after': read(newer)}
