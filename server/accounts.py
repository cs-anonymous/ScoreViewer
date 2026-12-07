"""Account, session, preferences, and SoundFont storage."""

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Body, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from filelock import FileLock
from pydantic import BaseModel, StringConstraints

from .agent_context import DEFAULT_CONTEXT_WINDOW

SESSION_COOKIE = 'scoreviewer_session'
SESSION_SECONDS = 30 * 24 * 60 * 60
MAX_SOUNDFONT_BYTES = 256 * 1024 * 1024
SECTIONS = ('global', 'reader', 'melody', 'library', 'omr', 'agent')
TOKEN_PATTERN = re.compile(r'[0-9a-f]{64}')
Section = Literal['global', 'reader', 'melody', 'library', 'omr', 'agent']
Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=40,
                                          pattern=r'^[A-Za-z0-9_.-]+$')]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]


class Login(BaseModel):
    username: Username
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Registration(Login):
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]


class Profile(BaseModel):
    displayName: DisplayName


def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024 * 1024)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode('ascii')).hexdigest()


def set_cookie(request: Request, response: Response, key: str, value: str) -> None:
    response.set_cookie(key, value, max_age=SESSION_SECONDS, httponly=True,
                        secure=request.url.scheme == 'https', samesite='lax')


class Accounts:
    def __init__(self, root: Path):
        self.root = root
        self.router = APIRouter(prefix='/api/account', tags=['account'])
        routes = [
            ('', self.session, 'GET'), ('/register', self.register, 'POST'),
            ('/login', self.login, 'POST'), ('/logout', self.logout, 'POST'),
            ('/profile', self.profile, 'PATCH'), ('/settings/{section}', self.settings, 'PATCH'),
            ('/soundfont', self.upload_soundfont, 'PUT'), ('/soundfont', self.soundfont, 'GET'),
            ('/soundfont', self.delete_soundfont, 'DELETE'),
        ]
        for path, endpoint, method in routes:
            self.router.add_api_route(path, endpoint, methods=[method])

    def start(self) -> None:
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.database() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    display_name TEXT NOT NULL,
                    salt BLOB NOT NULL,
                    password BLOB NOT NULL,
                    settings TEXT NOT NULL DEFAULT '{}',
                    soundfont TEXT
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    account TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                    expires INTEGER NOT NULL
                );
            """)

    @contextmanager
    def database(self):
        db = sqlite3.connect(self.root / 'accounts.sqlite3', timeout=30)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys = ON')
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def session_key(request: Request) -> str | None:
        token = request.cookies.get(SESSION_COOKIE, '')
        return token_hash(token) if TOKEN_PATTERN.fullmatch(token) else None

    def current(self, request: Request):
        key = self.session_key(request)
        if key is None:
            return None
        with self.database() as db:
            return db.execute("""
                SELECT accounts.* FROM accounts JOIN sessions ON sessions.account = accounts.id
                WHERE sessions.token = ? AND sessions.expires > ?
            """, (key, int(time.time()))).fetchone()

    def require(self, request: Request):
        row = self.current(request)
        if row is None:
            raise HTTPException(401, 'Sign in to use NotaDance.')
        return row

    def owner(self, request: Request) -> str:
        if not hasattr(request.state, 'account_id'):
            request.state.account_id = self.require(request)['id']
        return request.state.account_id

    @staticmethod
    def snapshot(row) -> dict:
        saved = json.loads(row['settings']) if row is not None else {}
        settings = {section: saved.get(section, {}) for section in SECTIONS}
        settings['agent'].setdefault('contextWindow', DEFAULT_CONTEXT_WINDOW)
        return {
            'user': {'id': row['id'], 'username': row['username'], 'displayName': row['display_name']}
            if row is not None else None,
            'settings': settings,
            'soundFont': json.loads(row['soundfont']) if row is not None and row['soundfont'] else None,
        }

    def session(self, request: Request) -> dict:
        return self.snapshot(self.current(request))

    def start_session(self, db, request: Request, response: Response, account_id: str) -> dict:
        now = int(time.time())
        token = secrets.token_hex(32)
        db.execute('DELETE FROM sessions WHERE expires <= ? OR token = ?', (now, self.session_key(request)))
        db.execute('INSERT INTO sessions VALUES (?, ?, ?)', (token_hash(token), account_id, now + SESSION_SECONDS))
        set_cookie(request, response, SESSION_COOKIE, token)
        return self.snapshot(db.execute('SELECT * FROM accounts WHERE id = ?', (account_id,)).fetchone())

    def register(self, registration: Registration, request: Request, response: Response) -> dict:
        salt, account_id = secrets.token_bytes(16), uuid4().hex
        digest = password_hash(registration.password, salt)
        with self.database() as db:
            try:
                db.execute('INSERT INTO accounts (id, username, display_name, salt, password) VALUES (?, ?, ?, ?, ?)',
                           (account_id, registration.username, registration.username, salt, digest))
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, 'This username is already in use.') from exc
            return self.start_session(db, request, response, account_id)

    def login(self, login: Login, request: Request, response: Response) -> dict:
        with self.database() as db:
            row = db.execute('SELECT id, salt, password FROM accounts WHERE username = ?', (login.username,)).fetchone()
            digest = password_hash(login.password, row['salt'] if row is not None else bytes(16))
            if row is None or not hmac.compare_digest(digest, row['password']):
                raise HTTPException(401, 'Incorrect username or password.')
            return self.start_session(db, request, response, row['id'])

    def logout(self, request: Request, response: Response) -> dict:
        key = self.session_key(request)
        if key:
            with self.database() as db:
                db.execute('DELETE FROM sessions WHERE token = ?', (key,))
        response.delete_cookie(SESSION_COOKIE, httponly=True, secure=request.url.scheme == 'https', samesite='lax')
        return self.snapshot(None)

    def profile(self, profile: Profile, request: Request) -> dict:
        row = self.require(request)
        with self.database() as db:
            return self.snapshot(db.execute('UPDATE accounts SET display_name = ? WHERE id = ? RETURNING *',
                                            (profile.displayName, row['id'])).fetchone())

    def settings(self, section: Section, request: Request, patch: Annotated[dict, Body()]) -> dict:
        row = self.require(request)
        if section == 'agent' and 'contextWindow' in patch:
            window = patch['contextWindow']
            if type(window) is not int or window < 1:
                raise HTTPException(422, 'Enter a positive whole number of tokens.')
        try:
            if len(json.dumps(patch, allow_nan=False)) > 8192:
                raise ValueError
        except (ValueError, RecursionError) as exc:
            raise HTTPException(422, 'Settings must be a JSON object under 8 KiB.') from exc
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            stored = db.execute('SELECT settings FROM accounts WHERE id = ?', (row['id'],)).fetchone()
            settings = json.loads(stored['settings'])
            updated = {**settings.get(section, {}), **patch}
            if len(json.dumps(updated)) > 8192:
                raise HTTPException(422, 'Settings must be a JSON object under 8 KiB.')
            settings[section] = updated
            return self.snapshot(db.execute('UPDATE accounts SET settings = ? WHERE id = ? RETURNING *',
                                            (json.dumps(settings), row['id'])).fetchone())

    def agent_context_window(self, owner: str) -> int:
        with self.database() as db:
            row = db.execute('SELECT settings FROM accounts WHERE id=?', (owner,)).fetchone()
        return json.loads(row['settings']).get('agent', {}).get('contextWindow', DEFAULT_CONTEXT_WINDOW) if row else DEFAULT_CONTEXT_WINDOW

    def soundfont_dir(self, row) -> Path:
        return self.root / 'soundfonts' / row['id']

    def update_font(self, row, metadata: dict | None) -> dict:
        with self.database() as db:
            return self.snapshot(db.execute('UPDATE accounts SET soundfont = ? WHERE id = ? RETURNING *',
                                            (json.dumps(metadata) if metadata else None, row['id'])).fetchone())

    def upload_soundfont(self, request: Request, file: Annotated[UploadFile, File()]) -> dict:
        row = self.require(request)
        name = re.sub(r'[\x00-\x1f\x7f]', '', (file.filename or '').replace('\\', '/').rsplit('/', 1)[-1])
        if len(name) > 250 or Path(name).suffix.lower() not in {'.sf2', '.sf3'}:
            raise HTTPException(415, 'Choose a SoundFont file ending in .sf2 or .sf3.')
        if file.size and file.size > MAX_SOUNDFONT_BYTES:
            raise HTTPException(413, 'SoundFonts are limited to 256 MiB.')
        header = file.file.read(12)
        if len(header) != 12 or header[:4] != b'RIFF' or header[8:12] != b'sfbk':
            raise HTTPException(422, 'This file does not contain a SoundFont.')

        directory = self.soundfont_dir(row)
        directory.mkdir(parents=True, exist_ok=True)
        temp = None
        destination = directory / (uuid4().hex + '.sf')
        try:
            size = len(header)
            with tempfile.NamedTemporaryFile(dir=directory, delete=False) as pending:
                temp = Path(pending.name)
                pending.write(header)
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_SOUNDFONT_BYTES:
                        raise HTTPException(413, 'SoundFonts are limited to 256 MiB.')
                    pending.write(chunk)
            if size != int.from_bytes(header[4:8], 'little') + 8:
                raise HTTPException(422, 'This SoundFont file is incomplete.')
            with FileLock(directory / 'soundfont.lock'):
                temp.replace(destination)
                try:
                    result = self.update_font(row, {'name': name, 'size': size, 'revision': destination.stem})
                except Exception:
                    destination.unlink(missing_ok=True)
                    raise
                for old in directory.glob('*.sf'):
                    if old != destination:
                        old.unlink(missing_ok=True)
                return result
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def soundfont(self, request: Request, revision: str | None = None):
        row = self.require(request)
        directory = self.soundfont_dir(row)
        if not directory.is_dir():
            raise HTTPException(404, 'No SoundFont has been uploaded.')
        with FileLock(directory / 'soundfont.lock'):
            metadata = self.snapshot(self.require(request))['soundFont']
            if metadata is None or (revision is not None and revision != metadata['revision']):
                raise HTTPException(404, 'No SoundFont has been uploaded.')
            try:
                file = (directory / (metadata['revision'] + '.sf')).open('rb')
            except FileNotFoundError as exc:
                raise HTTPException(404, 'The SoundFont file is unavailable.') from exc

        def chunks():
            with file:
                while chunk := file.read(1024 * 1024):
                    yield chunk

        return StreamingResponse(chunks(), media_type='application/octet-stream',
                                 headers={'Content-Length': str(metadata['size'])})

    def delete_soundfont(self, request: Request) -> dict:
        row = self.require(request)
        directory = self.soundfont_dir(row)
        directory.mkdir(parents=True, exist_ok=True)
        with FileLock(directory / 'soundfont.lock'):
            result = self.update_font(row, None)
            for old in directory.glob('*.sf'):
                old.unlink(missing_ok=True)
            return result
