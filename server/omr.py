"""Persistent recognition queue and page review endpoints."""

import asyncio
import hashlib
import json
import logging
import re
import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from filelock import FileLock, Timeout
from pydantic import BaseModel, Field, PositiveInt, StringConstraints, ValidationError

from . import history
from .omr_assistant import ChatText, available
from .agent_store import AgentStore
from .agent_context import DEFAULT_CONTEXT_WINDOW
from .agent_tools import start_mcp_job
from .omr_chat import ChatRequest, Context, OmrChat, ReviewDecision
from .omr_engine import recognize_pages, stage_source
from .omr_kern import combine_pages
from .omr_review import ProjectReviews, ReviewPrompt


LOG = logging.getLogger(__name__)
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_KERN_BYTES = 4 * 1024 * 1024
ADAPTER = Path(__file__).resolve().parents[1] / '_includes/scripts/scoreviewer-transcoda.js'
KEY = re.compile(r'[0-9a-f]{32}')
SCORE_REFERENCE = re.compile(r'^!!!(OTL|COM):[ \t]*(.*)$', re.MULTILINE)
TITLE = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
LABEL = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]


class PageCorrection(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=MAX_KERN_BYTES)]
    reviewed: bool = False
    revision: Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{64}$')]
    proofreading_note: ChatText | None = None
    action: Literal['save', 'apply'] = 'save'
    base: Annotated[str, StringConstraints(min_length=1, max_length=MAX_KERN_BYTES)] | None = None


class ExportScore(BaseModel):
    title: TITLE
    composer: LABEL = ''
    style: LABEL = ''
    start_page: PositiveInt | None = None
    end_page: PositiveInt | None = None


class DraftPage(PageCorrection):
    number: PositiveInt


class ProjectDrafts(BaseModel):
    pages: list[DraftPage] = Field(min_length=1, max_length=100)


def expand_pages(pages: list[str]) -> list[str]:
    """Use the same Transcoda dialect adapter as the browser editor."""
    program = ADAPTER.read_text(encoding='utf-8') + """
const fs = require('node:fs');
const pages = JSON.parse(fs.readFileSync(0, 'utf8'));
const expanded = pages.map((page, index) => {
  try {
    return ScoreViewerTranscoda.prepareHumdrum(page).text;
  } catch (error) {
    throw new Error('Page ' + (index + 1) + ': ' + error.message);
  }
});
process.stdout.write(JSON.stringify(expanded));
"""
    try:
        result = subprocess.run(['node', '-e', program], input=json.dumps(pages),
                                capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError('Could not expand the Transcoda text. Check that Node.js is available.') from exc
    if result.returncode:
        message = re.search(r'^Error: (.+)$', result.stderr, re.MULTILINE)
        raise ValueError(message[1] if message else 'Could not expand the Transcoda text.')
    return json.loads(result.stdout)


def page_details(page: sqlite3.Row) -> dict:
    text = page['draft'] if page['draft'] is not None else page['generated'] or ''
    revision = hashlib.sha256(json.dumps([text, page['reviewed']]).encode()).hexdigest()
    header = next((line for line in text.lstrip('\ufeff').splitlines()
                   if line.strip() and not line.startswith('!')), '')
    return {'text': text, 'generated': page['generated'], 'reviewed': bool(page['reviewed']),
            'revision': revision, 'standard': '**kern' in header.split('\t'),
            'proofreading_note': page['proofreading_note']}


class OmrJobs:
    def __init__(self, root: Path, validate_score: Callable[[str], str], export_score: Callable,
                 owner_for: Callable[[Request], str], context_window_for=lambda owner: DEFAULT_CONTEXT_WINDOW):
        self.root = root
        self.validate_score = validate_score
        self.export_score = export_score
        self.owner_for = owner_for
        self.context_window_for = context_window_for
        self.wake = asyncio.Event()
        self.loop = None
        self.chat = OmrChat(AgentStore(self.database), self.prepare_chat_kern, self.validate_chat_kern, self.root,
                           context_window_for)
        self.reviews = ProjectReviews(self, page_details)
        self.router = APIRouter(prefix='/api/omr', tags=['omr'])
        routes = [
            ('', self.list_jobs, 'GET'), ('', self.upload, 'POST'),
            ('/{key}', self.detail, 'GET'), ('/{key}/source', self.original, 'GET'),
            ('/{key}/pages/{number}', self.page, 'GET'), ('/{key}/pages/{number}', self.save, 'PUT'),
            ('/{key}/pages/{number}/image', self.image, 'GET'),
            ('/{key}/pages/{number}/chat', self.chat_page, 'POST'),
            ('/{key}/pages/{number}/chat', self.chat_state, 'GET'),
            ('/{key}/pages/{number}/chat/suggestion', self.chat_decision, 'POST'),
            ('/{key}/pages/{number}/assist', self.expired_assistant, 'POST'),
            ('/{key}/review', self.start_review, 'POST'),
            ('/{key}/review/retry', self.retry_review, 'POST'),
            ('/{key}/review/discard', self.discard_review, 'POST'),
            ('/{key}/review/apply', self.apply_review, 'POST'),
            ('/{key}/review/pages/{number}', self.decide_review_page, 'POST'),
            ('/{key}/drafts', self.save_drafts, 'PUT'),
            ('/{key}/history', self.list_history, 'GET'),
            ('/{key}/history/compare', self.compare_history, 'GET'),
            ('/{key}/history/restore', self.restore_history, 'POST'),
            ('/{key}/retry', self.retry, 'POST'), ('/{key}/export', self.export, 'POST'),
        ]
        for path, endpoint, method in routes:
            self.router.add_api_route(path, endpoint, methods=[method],
                                      status_code=202 if endpoint == self.upload else 200)

    @contextmanager
    def database(self):
        database = sqlite3.connect(self.root / 'jobs.sqlite3', timeout=30)
        database.row_factory = sqlite3.Row
        database.execute('PRAGMA foreign_keys = ON')
        try:
            with database:
                yield database
        finally:
            database.close()

    def prepare_database(self):
        self.root.mkdir(parents=True, exist_ok=True)
        with self.database() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    title TEXT NOT NULL,
                    composer TEXT NOT NULL DEFAULT '',
                    style TEXT NOT NULL DEFAULT '',
                    error TEXT,
                    library_id TEXT,
                    owner TEXT
                );
                CREATE TABLE IF NOT EXISTS pages (
                    job TEXT NOT NULL REFERENCES jobs(id),
                    number INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued',
                    error TEXT,
                    generated TEXT,
                    draft TEXT,
                    reviewed INTEGER NOT NULL DEFAULT 0,
                    proofreading_note TEXT,
                    PRIMARY KEY (job, number)
                );
            """)
            db.execute('BEGIN IMMEDIATE')
            if not any(column['name'] == 'owner' for column in db.execute('PRAGMA table_info(jobs)')):
                db.execute('ALTER TABLE jobs ADD COLUMN owner TEXT')
            if not any(column['name'] == 'proofreading_note' for column in db.execute('PRAGMA table_info(pages)')):
                db.execute('ALTER TABLE pages ADD COLUMN proofreading_note TEXT')
            db.execute('CREATE INDEX IF NOT EXISTS jobs_owner ON jobs (owner, created_at)')
        with self.database() as db:
            self.chat.store.prepare(db)
        with self.database() as db:
            history.prepare(db)
        with self.database() as db:
            self.reviews.prepare(db)

    def start(self):
        self.prepare_database()
        self.chat.recover()
        self.loop = asyncio.get_running_loop()
        self.worker = asyncio.create_task(self.run_queue(), name='scoreviewer-omr')

    async def close(self):
        self.worker.cancel()
        await asyncio.gather(self.worker, return_exceptions=True)
        self.loop = None

    def notify(self):
        if self.loop is not None:
            self.loop.call_soon_threadsafe(self.wake.set)

    @staticmethod
    def find_job(db, key, owner):
        if not owner or not KEY.fullmatch(key):
            raise HTTPException(404, 'OMR task not found.')
        job = db.execute('SELECT * FROM jobs WHERE id = ? AND owner = ?', (key, owner)).fetchone()
        if not job:
            raise HTTPException(404, 'OMR task not found.')
        return job

    def find_page(self, db, key, number, owner):
        self.find_job(db, key, owner)
        page = db.execute('SELECT * FROM pages WHERE job = ? AND number = ?', (key, number)).fetchone()
        if not page:
            raise HTTPException(404, 'Page not found.')
        return page

    @staticmethod
    def summary(db, job, pages):
        info = dict(job)
        info.pop('owner')
        header = {}
        for row in db.execute("""
            SELECT COALESCE(draft, generated) AS text FROM pages
            WHERE job = ? AND status = 'ready'
              AND (instr(COALESCE(draft, generated), '!!!OTL:') OR instr(COALESCE(draft, generated), '!!!COM:'))
            ORDER BY number
        """, (job['id'],)):
            for label, value in SCORE_REFERENCE.findall(row['text'].lstrip('\ufeff')):
                if title := value.strip():
                    header.setdefault(label, title[:250])
            if len(header) == 2:
                break
        return {
            **info,
            'score_title': header.get('OTL'),
            'score_composer': header.get('COM'),
            'total_pages': len(pages),
            'completed_pages': sum(page['status'] in ('ready', 'failed') for page in pages),
            'ready_pages': sum(bool(page['has_text']) for page in pages),
        }

    @staticmethod
    def page_list(db, key):
        return db.execute("""
            SELECT number, status, error, reviewed, (draft IS NOT NULL OR generated IS NOT NULL) AS has_text
            FROM pages WHERE job = ? ORDER BY number
        """, (key,)).fetchall()

    def list_jobs(self, request: Request):
        with self.database() as db:
            jobs = db.execute('SELECT * FROM jobs WHERE owner = ? ORDER BY created_at DESC',
                              (self.owner_for(request),)).fetchall()
            return [self.summary(db, job, self.page_list(db, job['id'])) for job in jobs]

    def detail(self, key: str, request: Request):
        return self.job_details(key, self.owner_for(request))

    def job_details(self, key, owner):
        with self.database() as db:
            job = self.find_job(db, key, owner)
            pages = self.page_list(db, key)
            return {**self.summary(db, job, pages), 'assistant_available': available(),
                    'project_review': self.reviews.summary(db, key),
                    'pages': [
                {**dict(page), 'reviewed': bool(page['reviewed']), 'has_text': bool(page['has_text'])}
                for page in pages
            ]}

    def upload(self, request: Request, file: Annotated[UploadFile, File()]):
        raw_name = (file.filename or '').replace('\\', '/').rsplit('/', 1)[-1]
        filename = re.sub(r'[\x00-\x1f\x7f]', '', raw_name).strip()
        if Path(filename).suffix.lower() not in {'.pdf', '.png', '.jpg', '.jpeg', '.webp'}:
            raise HTTPException(415, 'Choose a PDF, PNG, JPEG, or WebP file.')
        if len(filename) > 250:
            raise HTTPException(422, 'The filename exceeds 250 characters.')
        if file.size and file.size > MAX_UPLOAD_BYTES:
            raise HTTPException(413, 'Uploads are limited to 50 MiB.')
        owner = self.owner_for(request)
        key = uuid4().hex
        directory = self.root / key
        directory.mkdir()
        try:
            size = 0
            with (directory / 'source').open('wb') as source:
                while chunk := file.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_UPLOAD_BYTES:
                        raise HTTPException(413, 'Uploads are limited to 50 MiB.')
                    source.write(chunk)
            if not size:
                raise HTTPException(422, 'The uploaded file is empty.')
            with self.database() as db:
                db.execute('INSERT INTO jobs (id, filename, status, created_at, title, owner) VALUES (?, ?, ?, ?, ?, ?)',
                           (key, filename, 'queued', datetime.now(timezone.utc).isoformat(), Path(filename).stem, owner))
        except Exception:
            shutil.rmtree(directory)
            raise
        self.notify()
        return self.job_details(key, owner)

    def original(self, key: str, request: Request):
        with self.database() as db:
            job = self.find_job(db, key, self.owner_for(request))
        return FileResponse(self.root / key / 'source', media_type='application/octet-stream',
                            filename=job['filename'], headers={'X-Content-Type-Options': 'nosniff'})

    def image(self, key: str, number: int, request: Request):
        with self.database() as db:
            self.find_page(db, key, number, self.owner_for(request))
        return FileResponse(self.root / key / f'page-{number}.png', media_type='image/png')

    def page(self, key: str, number: int, request: Request):
        with self.database() as db:
            return {**self.page_result(db, self.find_page(db, key, number, self.owner_for(request))),
                    'project_suggestion': self.reviews.suggestion(db, key, number)}

    def page_result(self, db, page):
        return {**page_details(page), 'review_notes': self.reviews.notes(db, page['job'], page['number'])}

    def project_context(self, key: str, request: Request):
        owner = self.owner_for(request)
        return Context(owner, 'omr', key, self.project_title(key, owner))

    def project_title(self, key, owner):
        with self.database() as db:
            job = self.find_job(db, key, owner)
            summary = self.summary(db, job, [])
        return summary['score_title'] or job['title'] or job['filename']

    def chat_context(self, key: str, number: int, request: Request, kern=None, *, require_recognition=False):
        project = self.project_context(key, request)
        with self.database() as db:
            page = self.find_page(db, key, number, project.owner)
        if require_recognition and page['status'] not in ('ready', 'failed'):
            raise HTTPException(409, 'Wait until this page finishes conversion.')
        detail = page_details(page)
        return Context(project.owner, 'omr', key, project.title, page=number, kern=kern or detail.get('text'),
                       revision=detail['revision'], image=self.root / key / f'page-{number}.png')

    async def chat_page(self, key: str, number: int, conversation: ChatRequest, request: Request):
        context = self.chat_context(key, number, request, conversation.kern,
                                    require_recognition=conversation.operation not in ('review', 'transcoda'))
        if conversation.operation == 'review':
            summary = await asyncio.to_thread(self.reviews.start, key, context.owner, conversation.question,
                                              conversation.page_range, thread=conversation.thread)
            return {'run': summary['agent_run']}
        if conversation.operation == 'transcoda':
            async def recognize(history, emit):
                await start_mcp_job('transcoda', lambda: self.retry_recognition(key, context.owner), emit)
                last = None
                while True:
                    job = await asyncio.to_thread(self.job_details, key, context.owner)
                    if job['status'] == 'failed':
                        raise HTTPException(422, job.get('error') or 'Transcoda could not recognize all remaining pages.')
                    if job['status'] == 'ready':
                        return 'Transcoda recognition completed.', None
                    progress = f"Transcoda · {job['ready_pages']} of {job['total_pages']} pages recognized"
                    if progress != last:
                        emit('progress', message=progress)
                        last = progress
                    await asyncio.sleep(1)
            return self.chat.submit(context, conversation.thread, 'transcoda', 'Retry Transcoda recognition',
                                    recognize, require_model=False)

        return await self.chat.send(context, conversation)

    def chat_state(self, key: str, number: int, request: Request, thread: str | None = None):
        state = self.chat.state(self.chat_context(key, number, request), thread)
        with self.database() as db:
            review = self.reviews.summary(db, key)
        state['project_review'] = review if review and review['thread'] in (None, state['id']) else None
        return state

    def chat_decision(self, key: str, number: int, decision: ReviewDecision, request: Request):
        if decision.accepted and decision.operation == 'edit':
            owner = self.owner_for(request)
            with self.database() as db:
                db.execute('BEGIN IMMEDIATE')
                page = self.find_page(db, key, number, owner)
                self.chat.store.thread(db, owner, decision.thread, 'omr', key)
                row = db.execute("""
                    SELECT id, json_extract(artifact, '$.edit') AS suggestion FROM agent_runs
                    WHERE thread=? AND page=? AND json_extract(artifact, '$.edit.id')=?
                """, (decision.thread, number, decision.id)).fetchone()
                if row is None:
                    raise HTTPException(409, 'This Kern suggestion is no longer available.')
                suggestion = json.loads(row['suggestion'])
                revision = self.validate_correction(PageCorrection(
                    text=suggestion['kern'], base=suggestion['base'], revision=suggestion['revision'],
                    reviewed=True, action='apply', proofreading_note=suggestion['message']))
                self.save_correction(db, page, *revision)
                db.execute("UPDATE agent_runs SET artifact=NULLIF(json_remove(artifact, '$.edit'), '{}') WHERE id=?",
                           (row['id'],))
                return self.page_result(db, self.find_page(db, key, number, owner))
        self.chat.dismiss(self.chat_context(key, number, request), decision)
        return Response(status_code=204)

    def expired_assistant(self, key: str, number: int, request: Request):
        with self.database() as db:
            self.find_page(db, key, number, self.owner_for(request))
        raise HTTPException(409, 'Refresh this tab to use the current OMR assistant.')

    def start_review(self, key: str, review: ReviewPrompt, request: Request):
        owner = self.owner_for(request)
        self.reviews.start(key, owner, review.prompt, review.page_range)
        return self.job_details(key, owner)

    def retry_review(self, key: str, request: Request):
        owner = self.owner_for(request)
        self.reviews.retry(key, owner)
        return self.job_details(key, owner)

    def discard_review(self, key: str, request: Request):
        owner = self.owner_for(request)
        self.reviews.discard(key, owner)
        return self.job_details(key, owner)

    def apply_review(self, key: str, request: Request):
        owner = self.owner_for(request)
        self.reviews.apply(key, owner)
        return self.job_details(key, owner)

    def decide_review_page(self, key: str, number: int, review: str, accepted: bool, request: Request):
        owner = self.owner_for(request)
        self.reviews.decide_page(key, number, owner, review, accepted)
        return self.job_details(key, owner)

    def prepare_chat_kern(self, kern):
        try:
            return expand_pages([self.validate_score(kern)])[0]
        except ValueError as exc:
            raise HTTPException(422, 'Fix the current Kern before asking for a revision.') from exc

    def validate_chat_kern(self, kern):
        try:
            combine_pages([self.validate_score(kern)], '', '')
        except ValueError as exc:
            raise HTTPException(502, f'The model returned invalid Humdrum. {exc}') from exc

    @staticmethod
    def history_parts(db, key):
        pages = db.execute("""
            SELECT number, COALESCE(draft, generated) AS text, reviewed, proofreading_note
            FROM pages WHERE job=? AND status='ready' AND COALESCE(draft, generated) IS NOT NULL
        """, (key,))
        return {page['number']: {name: page[name] for name in ('text', 'reviewed', 'proofreading_note')}
                for page in pages}

    def record_history(self, db, key, action, *, only_if_changed=False, restored_from=None):
        return history.append(db, key, action, self.history_parts(db, key),
                              restored_from=restored_from, only_if_changed=only_if_changed)

    def capture_history(self, db, key):
        if not history.latest(db, key):
            generated = db.execute('SELECT number, generated FROM pages WHERE job=? AND generated IS NOT NULL', (key,))
            original = {page['number']: {'text': page['generated'], 'reviewed': 0, 'proofreading_note': None}
                        for page in generated}
            if original:
                history.append(db, key, 'recognition', original)
        self.record_history(db, key, 'before' if history.latest(db, key) else 'initial', only_if_changed=True)

    def list_history(self, key: str, request: Request):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.find_job(db, key, self.owner_for(request))
            if not history.latest(db, key) and self.history_parts(db, key):
                self.capture_history(db, key)
            return {'versions': history.timeline(db, key)}

    def compare_history(self, key: str, request: Request, base: int, target: int, part: PositiveInt | None = None):
        with self.database() as db:
            self.find_job(db, key, self.owner_for(request))
            return history.compare(db, key, base, target, part)

    def restore_history(self, key: str, restore: history.RestoreVersion, request: Request):
        owner = self.owner_for(request)
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            job = self.find_job(db, key, owner)
            review = self.reviews.summary(db, key)
            if job['status'] in ('queued', 'running') or (
                review and review['blocks_new_review']
            ):
                raise HTTPException(409, 'Finish recognition and apply or discard the pending review before restoring.')
            if review:
                db.execute('DELETE FROM project_reviews WHERE job=?', (key,))
            snapshot = history.restore_snapshot(db, key, restore)
            parts = history.snapshot_parts(db, snapshot)
            self.record_history(db, key, 'before', only_if_changed=True)
            for page in self.reviews.score_pages(db, key):
                part = parts.get(str(page['number']))
                if part:
                    db.execute("""
                        UPDATE pages SET draft=?, reviewed=?, proofreading_note=?, status='ready', error=NULL
                        WHERE job=? AND number=?
                    """, (part['text'], part['reviewed'], part['proofreading_note'], key, page['number']))
                else:
                    db.execute("""
                        UPDATE pages SET draft=NULL, reviewed=0, proofreading_note=NULL,
                            status=CASE WHEN generated IS NOT NULL THEN 'ready' ELSE 'failed' END,
                            error=CASE WHEN generated IS NOT NULL THEN NULL ELSE error END
                        WHERE job=? AND number=?
                    """, (key, page['number']))
            self.update_job_status(db, key)
            self.record_history(db, key, 'restore', restored_from=restore.version)
        return self.job_details(key, owner)

    def validate_correction(self, correction):
        try:
            text = self.validate_score(correction.text)
            base = self.validate_score(correction.base) if correction.base is not None else None
        except ValidationError as exc:
            raise HTTPException(422, exc.errors()[0]['msg']) from exc
        return correction, text, base

    def save(self, key: str, number: int, correction: PageCorrection, request: Request):
        prepared = self.validate_correction(correction)
        owner = self.owner_for(request)
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            page = self.find_page(db, key, number, owner)
            self.save_correction(db, page, *prepared)
            return self.page_result(db, self.find_page(db, key, number, owner))

    def save_correction(self, db, page, correction, text, base):
        key, number = page['job'], page['number']
        if page['status'] not in ('ready', 'failed'):
            raise HTTPException(409, 'Wait until this page finishes conversion.')
        if correction.revision != page_details(page)['revision']:
            raise HTTPException(409, 'This page changed after it was opened. Reload before saving.')
        self.capture_history(db, key)
        if base is not None:
            parts = self.history_parts(db, key)
            parts[number] = {'text': base, 'reviewed': page['reviewed'], 'proofreading_note': page['proofreading_note']}
            history.append(db, key, 'before', parts, only_if_changed=True)
        db.execute("""
            UPDATE pages SET draft=?, reviewed=?, status='ready', error=NULL,
                proofreading_note=COALESCE(?, proofreading_note) WHERE job=? AND number=?
        """, (text, correction.reviewed, correction.proofreading_note, key, number))
        self.update_job_status(db, key)
        action = 'apply' if correction.action == 'apply' else 'review' if correction.reviewed else 'save'
        self.record_history(db, key, action)

    def save_drafts(self, key: str, drafts: ProjectDrafts, request: Request):
        owner = self.owner_for(request)
        if len({draft.number for draft in drafts.pages}) != len(drafts.pages):
            raise HTTPException(422, 'Send one draft per page.')
        prepared = []
        for draft in drafts.pages:
            try:
                prepared.append((draft, self.validate_score(draft.text)))
            except ValidationError as exc:
                raise HTTPException(422, f"Page {draft.number}. {exc.errors()[0]['msg']}") from exc
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.find_job(db, key, owner)
            self.capture_history(db, key)
            for draft, text in prepared:
                page = self.find_page(db, key, draft.number, owner)
                if page['status'] not in ('ready', 'failed') or page_details(page)['revision'] != draft.revision:
                    raise HTTPException(409, f'Page {draft.number} changed on the server. Your drafts are still open.')
                db.execute("""
                    UPDATE pages SET draft=?, reviewed=?, status='ready', error=NULL,
                        proofreading_note=COALESCE(?, proofreading_note) WHERE job=? AND number=?
                """, (text, draft.reviewed, draft.proofreading_note, key, draft.number))
            self.update_job_status(db, key)
            self.record_history(db, key, 'save_all')
            return {'pages': {draft.number: self.page_result(db, self.find_page(db, key, draft.number, owner))
                              for draft, _ in prepared}}

    def retry(self, key: str, request: Request):
        return self.retry_recognition(key, self.owner_for(request))

    def retry_recognition(self, key, owner):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            job = self.find_job(db, key, owner)
            if job['status'] != 'failed':
                raise HTTPException(409, 'Only failed tasks can be retried.')
            db.execute("UPDATE pages SET status = 'queued', error = NULL WHERE job = ? AND status = 'failed'", (key,))
            db.execute("UPDATE jobs SET status = 'queued', error = NULL WHERE id = ?", (key,))
        self.notify()
        return self.job_details(key, owner)

    def export(self, key: str, metadata: ExportScore, request: Request):
        owner = self.owner_for(request)
        # Serialize repeated exports without locking the database during Verovio preparation.
        with self.database() as db:
            self.find_job(db, key, owner)
        with FileLock(self.root / key / 'export.lock'):
            with self.database() as db:
                pages = db.execute('SELECT * FROM pages WHERE job = ? ORDER BY number', (key,)).fetchall()
            start, end = metadata.start_page or 1, metadata.end_page or len(pages)
            if not 1 <= start <= end <= len(pages):
                raise HTTPException(422, 'Choose a page range within the project.')
            pages = pages[start - 1:end]
            if any(page['status'] != 'ready' for page in pages):
                raise HTTPException(409, 'Every selected page needs a recognition result or a saved correction before export.')
            texts = [page['draft'] if page['draft'] is not None else page['generated'] for page in pages]
            try:
                if not all(page_details(page)['standard'] for page in pages):
                    texts = expand_pages(texts)
                combined = combine_pages(texts, metadata.title, metadata.composer)
                self.validate_score(combined)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            labels = metadata.model_dump(exclude={'start_page', 'end_page'})
            snapshot = hashlib.sha256(json.dumps([key, start, end, labels, combined]).encode()).hexdigest()[:32]
            score = self.export_score(snapshot, labels, combined, owner)
            with self.database() as db:
                db.execute('UPDATE jobs SET library_id = ?, title = ?, composer = ?, style = ? WHERE id = ?',
                           (score['id'], metadata.title, metadata.composer, metadata.style, key))
            return score

    @staticmethod
    def update_job_status(db, key):
        statuses = {row['status'] for row in db.execute('SELECT status FROM pages WHERE job = ?', (key,))}
        if statuses and not statuses.intersection({'queued', 'running'}):
            status = 'failed' if 'failed' in statuses else 'ready'
            db.execute("UPDATE jobs SET status = ?, error = CASE WHEN ? = 'ready' THEN NULL ELSE error END WHERE id = ?",
                       (status, status, key))

    async def run_queue(self):
        lock = FileLock(self.root / 'worker.lock', timeout=0)
        while True:
            try:
                lock.acquire()
                break
            except Timeout:
                await asyncio.sleep(1)

        recognitions = {}
        reviews = {}
        try:
            self.reviews.recover_pages()
            while True:
                self.wake.clear()
                try:
                    self.dispatch_jobs(recognitions, reviews)
                except Exception:
                    LOG.exception('OMR queue failed')
                    await asyncio.sleep(1)
                    continue
                try:
                    await asyncio.wait_for(self.wake.wait(), timeout=1)
                except TimeoutError:
                    pass
        finally:
            tasks = [*recognitions.values(), *reviews.values()]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            lock.release()

    def dispatch_jobs(self, recognitions, reviews):
        def start(tasks, key, run):
            task = asyncio.create_task(run)
            tasks[key] = task

            def finished(task):
                tasks.pop(key, None)
                if not task.cancelled() and (error := task.exception()):
                    LOG.error('OMR task %s failed', key, exc_info=error)
                self.wake.set()

            task.add_done_callback(finished)

        with self.database() as db:
            jobs = db.execute("SELECT id FROM jobs WHERE status IN ('queued','running') ORDER BY created_at").fetchall()
        for job in jobs:
            key = job['id']
            if key not in recognitions:
                start(recognitions, key, self.recognize_project(key))
        rows = self.reviews.pending_pages()
        active = {(row['agent_run'], row['number']) for row in rows}
        for key, task in reviews.items():
            if key not in active:
                task.cancel()
        for row in rows:
            key = (row['agent_run'], row['number'])
            if key not in reviews:
                start(reviews, key, self.reviews.process_page(row))

    async def recognize_project(self, key):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            claimed = db.execute("""
                UPDATE jobs SET status='running', error=NULL WHERE id=? AND status IN ('queued','running')
            """, (key,))
            if not claimed.rowcount:
                return
            pages = self.page_list(db, key)

        directory = self.root / key
        try:
            if not pages:
                staged = asyncio.create_task(asyncio.to_thread(stage_source, directory / 'source', directory))
                try:
                    count = await asyncio.shield(staged)
                except asyncio.CancelledError:
                    await asyncio.gather(staged, return_exceptions=True)
                    raise
                with self.database() as db:
                    db.executemany('INSERT INTO pages (job, number) VALUES (?, ?)',
                                   ((key, number) for number in range(1, count + 1)))
                    pages = self.page_list(db, key)
            pending = [page['number'] for page in pages if page['status'] in ('queued', 'running')]
            with self.database() as db:
                db.execute("UPDATE pages SET status = 'running' WHERE job = ? AND status = 'queued'", (key,))

            def on_page(number, text, error):
                if text:
                    try:
                        self.validate_score(text)
                    except ValidationError:
                        error = 'Transcoda returned text without a valid Humdrum header.'
                if not text and not error:
                    error = 'Transcoda returned an empty page.'
                with self.database() as db:
                    if error:
                        db.execute('UPDATE jobs SET error=COALESCE(error, ?) WHERE id=?', (error, key))
                    db.execute("UPDATE pages SET status=?, generated=?, error=? WHERE job=? AND number=? AND status='running'",
                               ('failed' if error else 'ready', text if not error else None, error, key, number))

            if pending:
                await recognize_pages(directory, pending, on_page)
        except (RuntimeError, ValueError) as exc:
            self.fail(key, str(exc))
        except Exception:
            LOG.exception('OMR task %s failed', key)
            self.fail(key, 'Conversion failed. See the INSPIRE server log.')
        else:
            with self.database() as db:
                self.update_job_status(db, key)
                if self.history_parts(db, key):
                    self.record_history(db, key, 'recognition', only_if_changed=True)

    def fail(self, key, error):
        with self.database() as db:
            db.execute("UPDATE jobs SET status = 'failed', error = ? WHERE id = ?", (error, key))
            db.execute("UPDATE pages SET status = 'failed', error = ? WHERE job = ? AND status IN ('queued', 'running')",
                       (error, key))
