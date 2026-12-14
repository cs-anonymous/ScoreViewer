"""Persistent, page-by-page proofreading and atomic application of a project review."""

import asyncio
import logging
import re
from unicodedata import normalize
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from .agent_context import context_window
from .kern_rhythm import InvalidKernRhythm, require_aligned_kern
from .omr_assistant import AssistantRequest, ChatText, available, propose_kern
from .omr_chat import ReviewRange


LOG = logging.getLogger(__name__)
ACTIVE = {'queued', 'running'}
REVIEW_RETRIES = 3
PAGE_RANGES = (
    re.compile(r'(?<![\d\-–—])(\d{1,4})\s*页?\s*(?:[-–—~]|到|至)\s*第?\s*(\d{1,4})\s*页'),
    re.compile(r'\bpages?\s+(\d{1,4})\s*(?:[-–—~]|to|through)\s*(?:page\s+)?(\d{1,4})\b', re.I),
)


class ReviewPrompt(BaseModel):
    prompt: ChatText
    page_range: ReviewRange | None = None


def requested_ranges(prompt):
    text = normalize('NFKC', prompt)
    return {(int(start), int(end)) for pattern in PAGE_RANGES for start, end in pattern.findall(text)}


def page_bounds(prompt, page_range, total):
    requested = requested_ranges(prompt)
    if page_range:
        bounds = (page_range.start_page, page_range.end_page)
        if requested and requested != {bounds}:
            raise HTTPException(422, 'The selected page range differs from the range in your instructions.')
    elif len(requested) > 1:
        raise HTTPException(422, 'Enter a single page range for this review.')
    else:
        bounds = next(iter(requested), (1, total))
    if not 1 <= bounds[0] <= bounds[1] <= total:
        raise HTTPException(422, f'Choose a page range from 1 to {total}.')
    return bounds


class ProjectReviews:
    def __init__(self, jobs, page_details):
        self.jobs = jobs
        self.page_details = page_details

    def prepare(self, db):
        db.executescript("""
            CREATE TABLE IF NOT EXISTS project_reviews (
                job TEXT PRIMARY KEY REFERENCES jobs(id),
                id TEXT NOT NULL,
                prompt TEXT NOT NULL,
                status TEXT NOT NULL,
                thread TEXT REFERENCES agent_threads(id),
                agent_run TEXT REFERENCES agent_runs(id)
            );
            CREATE TABLE IF NOT EXISTS project_review_pages (
                job TEXT NOT NULL REFERENCES project_reviews(job) ON DELETE CASCADE,
                number INTEGER NOT NULL,
                revision TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                base TEXT,
                kern TEXT,
                message TEXT,
                PRIMARY KEY (job, number)
            );
        """)
        db.execute('BEGIN IMMEDIATE')
        columns = {column['name'] for column in db.execute('PRAGMA table_info(project_reviews)')}
        if 'thread' not in columns:
            db.execute('ALTER TABLE project_reviews ADD COLUMN thread TEXT REFERENCES agent_threads(id)')
        if 'agent_run' not in columns:
            db.execute('ALTER TABLE project_reviews ADD COLUMN agent_run TEXT REFERENCES agent_runs(id)')
        if 'auto_apply' not in columns:
            db.execute('ALTER TABLE project_reviews ADD COLUMN auto_apply INTEGER NOT NULL DEFAULT 0')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='page_review_notes'").fetchone():
            db.execute("""
                CREATE TABLE page_review_notes (
                    job TEXT NOT NULL,
                    number INTEGER NOT NULL,
                    review_id TEXT NOT NULL,
                    message TEXT NOT NULL,
                    PRIMARY KEY (job, number, review_id),
                    FOREIGN KEY (job, number) REFERENCES pages(job, number) ON DELETE CASCADE
                )
            """)
            db.execute("""
                INSERT INTO page_review_notes (job, number, review_id, message)
                SELECT p.job, p.number, 'history:' || h.number,
                       json_extract(h.snapshot, '$."' || p.number || '".proofreading_note') AS message
                FROM history_versions h JOIN json_each(h.changed) AS changed
                JOIN pages p ON p.job=h.scope AND p.number=changed.value
                WHERE h.action='apply_project' AND message IS NOT NULL
                ORDER BY h.scope, h.number
            """)
        self.narrow_existing_reviews(db)

    def narrow_existing_reviews(self, db):
        """Honor existing range instructions without discarding completed proposals."""
        runs = db.execute("""
            SELECT r.job, r.prompt, r.thread, j.owner
            FROM project_reviews r JOIN jobs j ON j.id=r.job WHERE j.owner IS NOT NULL
        """).fetchall()
        for run in runs:
            if not run['thread']:
                thread = self.jobs.chat.store.scoped_thread(db, run['owner'], 'omr', run['job'], 'OMR conversation')
                db.execute('UPDATE project_reviews SET thread=? WHERE job=?', (thread['id'], run['job']))
                if not db.execute("SELECT 1 FROM agent_messages WHERE thread=? AND role='user' AND text=?",
                                  (thread['id'], run['prompt'])).fetchone():
                    self.jobs.chat.store.add_message(db, thread['id'], 'user', run['prompt'])
            ranges = requested_ranges(run['prompt'])
            if len(ranges) != 1:
                continue
            start, end = ranges.pop()
            pages = self.summary(db, run['job'])['pages']
            selected = [page for page in pages if start <= page['number'] <= end]
            outside = [page for page in pages if not start <= page['number'] <= end]
            if not 1 <= start <= end or len(selected) != end - start + 1 or not outside:
                continue
            if any(page['status'] in {'changed', 'unchanged'} for page in outside):
                continue
            db.execute("""
                DELETE FROM project_review_pages
                WHERE job=? AND (number<? OR number>?)
            """, (run['job'], start, end))
            if all(page['status'] in {'changed', 'unchanged'} for page in selected):
                db.execute("UPDATE project_reviews SET status='ready' WHERE job=?", (run['job'],))
            self.record_activity(db, run['job'], run['owner'], f'已将待校订范围限制为第 {start}–{end} 页。')
        store = self.jobs.chat.store
        for row in db.execute("SELECT job,thread,agent_run,status FROM project_reviews WHERE thread IS NOT NULL"):
            if not row['agent_run'] and row['status'] in ACTIVE:
                run_id = uuid4().hex
                store.begin_run(db, run_id, row['thread'], 'review', 0)
                db.execute('UPDATE project_reviews SET agent_run=? WHERE job=?', (run_id, row['job']))
            elif row['status'] not in ACTIVE and row['agent_run']:
                store.complete(db, row['agent_run'], row['thread'])

    @staticmethod
    def summary(db, key):
        run = db.execute('SELECT id, status, prompt, thread, agent_run, auto_apply FROM project_reviews WHERE job = ?', (key,)).fetchone()
        if not run:
            return None
        pages = db.execute("""
            SELECT number, status, message FROM project_review_pages WHERE job = ? ORDER BY number
        """, (key,))
        pages = [dict(page) for page in pages]
        needs_decision = not run['auto_apply'] and any(page['status'] == 'changed' for page in pages)
        return {**dict(run), 'pages': pages, 'blocks_new_review': run['status'] in ACTIVE or needs_decision}

    @staticmethod
    def notes(db, key, number):
        return [row['message'] for row in db.execute("""
            SELECT message FROM page_review_notes WHERE job=? AND number=? ORDER BY rowid
        """, (key, number))]

    @staticmethod
    def suggestion(db, key, number):
        row = db.execute("""
            SELECT r.id, p.revision, p.base, p.kern, p.message FROM project_review_pages p
            JOIN project_reviews r ON r.job = p.job
            WHERE p.job = ? AND p.number = ? AND p.status = 'changed' AND r.auto_apply=0
        """, (key, number)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def score_pages(db, key):
        return db.execute('SELECT * FROM pages WHERE job = ? ORDER BY number', (key,)).fetchall()

    def record_activity(self, db, key, owner, message, number=None):
        store = self.jobs.chat.store
        run = self.summary(db, key)
        if run and run['thread']:
            thread_id = store.thread(db, owner, run['thread'], 'omr', key)['id']
        else:
            thread_id = store.scoped_thread(db, owner, 'omr', key, 'OMR conversation')['id']
        text = f'Page {number} · {message}' if number is not None else message
        store.add_message(db, thread_id, 'assistant', text, page=number, activity=True)
        if run and run['agent_run']:
            store.append_event(db, run['agent_run'], 'review', message=text, page=number)

    def start(self, key, owner, prompt, page_range=None, *, thread=None):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            store = self.jobs.chat.store
            if thread:
                store.thread(db, owner, thread, 'omr', key)
            pages = self.score_pages(db, key)
            if not pages:
                raise HTTPException(409, 'Wait until the project pages are available.')
            start, end = page_bounds(prompt, page_range, len(pages))
            pages = [page for page in pages if start <= page['number'] <= end]
            existing = self.summary(db, key)
            if existing and not existing['blocks_new_review']:
                if not existing['auto_apply']:
                    db.execute("""
                        INSERT OR IGNORE INTO page_review_notes (job, number, review_id, message)
                        SELECT job, number, ?, message FROM project_review_pages
                        WHERE job=? AND status='unchanged' AND message IS NOT NULL
                        ORDER BY number
                    """, (existing['id'], key))
                db.execute('DELETE FROM project_reviews WHERE job=?', (key,))
                existing = None
            if existing:
                numbers = [page['number'] for page in existing['pages']]
                if existing['thread'] == thread and existing['prompt'] == prompt and numbers == list(range(start, end + 1)):
                    return existing
                raise HTTPException(409, 'Apply or discard the existing project review first.')
            if not available():
                raise HTTPException(503, 'The OMR assistant has no vision model configured.')
            if len(pages) != end - start + 1 or any(page['status'] != 'ready' for page in pages):
                raise HTTPException(409, 'Each page in the selected range needs a recognition result or a saved correction.')
            thread = thread or store.scoped_thread(db, owner, 'omr', key, 'OMR conversation')['id']
            run_id = uuid4().hex
            store.begin_run(db, run_id, thread, 'review', 0, prompt)
            db.execute("INSERT INTO project_reviews (job,id,prompt,status,thread,agent_run,auto_apply) VALUES (?,?,?,'queued',?,?,0)",
                       (key, uuid4().hex, prompt, thread, run_id))
            db.executemany('INSERT INTO project_review_pages (job,number,revision) VALUES (?,?,?)', (
                (key, page['number'], self.page_details(page)['revision']) for page in pages
            ))
            self.record_activity(db, key, owner, f'已提交第 {start}–{end} 页，等待并行校订。')
        self.jobs.notify()
        with self.jobs.database() as db:
            return self.summary(db, key)

    def retry(self, key, owner):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            run = self.summary(db, key)
            if not run or run['status'] not in ('failed', 'stopped'):
                raise HTTPException(409, 'There is no paused project review to resume.')
            if not available():
                raise HTTPException(503, 'The OMR assistant has no vision model configured.')
            store = self.jobs.chat.store
            thread = run['thread'] or store.scoped_thread(db, owner, 'omr', key, 'OMR conversation')['id']
            resumed = uuid4().hex
            store.begin_run(db, resumed, thread, 'review', 0)
            db.executemany("""
                UPDATE project_review_pages SET revision=?, status='queued', message=NULL
                WHERE job=? AND number=? AND status IN ('failed','stopped')
            """, ((self.page_details(page)['revision'], key, page['number']) for page in self.score_pages(db, key)))
            db.execute("UPDATE project_reviews SET status='queued', thread=?, agent_run=? WHERE job=?", (thread, resumed, key))
            self.record_activity(db, key, owner, '已恢复校订，继续处理剩余页面。')
        self.jobs.notify()

    def discard(self, key, owner):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            run = self.summary(db, key)
            if run:
                if not run['auto_apply']:
                    self.record_activity(db, key, owner, '已撤回本轮项目校订。')
                self.jobs.chat.store.complete(db, run['agent_run'], run['thread'])
                db.execute('DELETE FROM project_reviews WHERE job=?', (key,))
        self.jobs.notify()

    def stop(self, owner, agent_run):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            run = db.execute("""
                SELECT r.job, r.thread FROM project_reviews r JOIN jobs j ON j.id=r.job
                WHERE r.agent_run=? AND j.owner=? AND r.status IN ('queued','running')
            """, (agent_run, owner)).fetchone()
            if run:
                db.execute("UPDATE project_review_pages SET status='stopped' WHERE job=? AND status IN ('queued','running')",
                           (run['job'],))
                db.execute("UPDATE project_reviews SET status='stopped' WHERE job=?", (run['job'],))
                self.record_activity(db, run['job'], owner, '校订已停止。已完成的页面和校订说明已保留。')
                self.jobs.chat.store.complete(db, agent_run, run['thread'])
        self.jobs.notify()

    def apply(self, key, owner):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            run = self.summary(db, key)
            if not run or run['auto_apply'] or run['status'] not in ('ready', 'failed', 'stopped'):
                raise HTTPException(409, 'Wait until the current review finishes or pauses.')
            by_number = {page['number']: page for page in self.score_pages(db, key)}
            results = db.execute("""
                SELECT number, revision, kern, message FROM project_review_pages
                WHERE job = ? AND status IN ('changed', 'unchanged') ORDER BY number
            """, (key,)).fetchall()
            if not results:
                raise HTTPException(409, 'There are no completed pages to apply.')
            self.jobs.capture_history(db, key)
            changed = 0
            for result in results:
                page = by_number[result['number']]
                if page['status'] != 'ready' or self.page_details(page)['revision'] != result['revision']:
                    raise HTTPException(409, f"Page {result['number']} changed after review began. Restart the project review to include the latest draft.")
                self.apply_page(db, key, run['id'], result)
                changed += result['kern'] is not None
            self.jobs.record_history(db, key, 'apply_project')
            outcome = f'已应用 {changed} 页的改动，保存了 {len(results)} 页的校订说明。'
            if run['status'] in ('failed', 'stopped'):
                outcome += '本轮校订已结束。'
            self.record_activity(db, key, owner, outcome)
            db.execute('DELETE FROM project_reviews WHERE job=?', (key,))

    @staticmethod
    def apply_page(db, key, review, result):
        db.execute("""
            UPDATE pages SET draft=COALESCE(?,draft), reviewed=1, proofreading_note=?
            WHERE job=? AND number=?
        """, (result['kern'], result['message'], key, result['number']))
        if result['message'] is not None:
            db.execute('INSERT OR IGNORE INTO page_review_notes VALUES (?,?,?,?)',
                       (key, result['number'], review, result['message']))

    def decide_page(self, key, number, owner, review, accepted):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            page = self.jobs.find_page(db, key, number, owner)
            result = self.suggestion(db, key, number)
            if result is None or result['id'] != review:
                raise HTTPException(409, 'This page suggestion is no longer available.')
            if accepted:
                if page['status'] != 'ready' or self.page_details(page)['revision'] != result['revision']:
                    raise HTTPException(409, 'The saved Kern changed. Revert this suggestion and review the latest version.')
                self.jobs.capture_history(db, key)
                self.apply_page(db, key, review, {**result, 'number': number})
                self.jobs.record_history(db, key, 'apply_project')
            db.execute('UPDATE project_review_pages SET status=?, base=NULL, kern=NULL WHERE job=? AND number=?',
                       ('applied' if accepted else 'reverted', key, number))
            self.record_activity(db, key, owner, '已应用修改。' if accepted else '已撤回修改。', number)

    def recover_pages(self):
        with self.jobs.database() as db:
            db.execute("""
                UPDATE project_review_pages SET status='queued'
                WHERE status='running' AND job IN (SELECT job FROM project_reviews WHERE status IN ('queued','running'))
            """)

    def pending_pages(self):
        with self.jobs.database() as db:
            return db.execute("""
                SELECT p.job, p.number, p.revision, r.prompt, r.thread, r.agent_run, r.auto_apply, r.id AS review_id, j.owner
                FROM project_review_pages p JOIN project_reviews r ON r.job=p.job
                JOIN jobs j ON j.id=p.job
                WHERE r.status IN ('queued','running') AND p.status IN ('queued','running')
                ORDER BY r.rowid, p.number
            """).fetchall()

    async def process_page(self, entry):
        with self.jobs.database() as db:
            current = db.execute("SELECT 1 FROM project_reviews WHERE job=? AND agent_run=?",
                                 (entry['job'], entry['agent_run'])).fetchone()
            if not current:
                return
            page = db.execute('SELECT * FROM pages WHERE job=? AND number=?',
                              (entry['job'], entry['number'])).fetchone()
        details = self.page_details(page)
        base = kern = message = None
        status = 'unchanged'
        try:
            if entry['revision'] != details['revision']:
                raise HTTPException(409, 'This page changed after review began. Restart the project review to use the latest draft.')
            base = details['text']
            source = await asyncio.to_thread(self.jobs.prepare_chat_kern, base)
            message, kern = await self.review_page(entry, source)
            if kern is not None:
                status = 'changed'
        except HTTPException as exc:
            message, status = str(exc.detail), 'failed'
        except ValidationError:
            message, status = 'This page is too large for the proofreading model.', 'failed'
        except Exception:
            LOG.exception('Project review failed for %s page %s', entry['job'], entry['number'])
            message, status = 'Could not review this page.', 'failed'
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            if status != 'failed':
                current = db.execute('SELECT * FROM pages WHERE job=? AND number=?',
                                     (entry['job'], entry['number'])).fetchone()
                if self.page_details(current)['revision'] != entry['revision']:
                    status, kern = 'failed', None
                    message = 'This page changed during review. Review the latest saved Kern.'
            result = db.execute("""
                UPDATE project_review_pages SET status=?, base=?, kern=?, message=?
                WHERE job=? AND number=? AND status IN ('queued','running')
                AND EXISTS (SELECT 1 FROM project_reviews WHERE job=? AND agent_run=?)
            """, (status, base, kern, message, entry['job'], entry['number'], entry['job'], entry['agent_run']))
            if result.rowcount:
                if status != 'failed':
                    db.execute('INSERT OR IGNORE INTO page_review_notes VALUES (?,?,?,?)',
                               (entry['job'], entry['number'], entry['review_id'], message))
                if entry['auto_apply'] and status != 'failed':
                    self.jobs.capture_history(db, entry['job'])
                    db.execute("""
                        UPDATE pages SET draft=COALESCE(?,draft), reviewed=1, proofreading_note=?
                        WHERE job=? AND number=?
                    """, (kern, message, entry['job'], entry['number']))
                    self.jobs.record_history(db, entry['job'], 'apply_project', only_if_changed=True)
                label = {'changed': '待人工核验' if not entry['auto_apply'] else '已保存修改',
                         'unchanged': '校订完成，无改动', 'failed': '校订失败'}[status]
                self.record_activity(db, entry['job'], entry['owner'], f'{label} · {message}', entry['number'])
                statuses = [row['status'] for row in db.execute(
                    'SELECT status FROM project_review_pages WHERE job=?', (entry['job'],)
                )]
                if not ACTIVE.intersection(statuses):
                    final = 'failed' if 'failed' in statuses else 'ready'
                    db.execute('UPDATE project_reviews SET status=? WHERE job=?', (final, entry['job']))
                    done = sum(status in ('changed', 'unchanged', 'applied', 'reverted') for status in statuses)
                    progress = f'已校订 {done}/{len(statuses)} 页'
                    if entry['auto_apply']:
                        outcome = f'{progress}，已保存 {statuses.count("changed")} 页的改动。'
                    elif final == 'failed':
                        outcome = f'{progress}。可重新校订失败页面，或应用已完成的页面。'
                    else:
                        outcome = f'{progress}。{statuses.count("changed")} 页待人工核验。'
                    self.record_activity(db, entry['job'], entry['owner'], outcome)
                    failure = db.execute("""
                        SELECT number,message FROM project_review_pages WHERE job=? AND status='failed' ORDER BY number
                    """, (entry['job'],)).fetchone()
                    error = f"Page {failure['number']} · {failure['message']}" if failure else None
                    self.jobs.chat.store.complete(db, entry['agent_run'], entry['thread'], error=error)

    async def review_page(self, entry, base):
        image = self.jobs.root / entry['job'] / f"page-{entry['number']}.png"
        request = AssistantRequest(question=entry['prompt'], kern=base)

        def mark_running():
            with self.jobs.database() as db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute("SELECT 1 FROM project_reviews WHERE job=? AND agent_run=? AND status IN ('queued','running')",
                                     (entry['job'], entry['agent_run'])).fetchone()
                if not current:
                    raise asyncio.CancelledError
                db.execute("UPDATE project_reviews SET status='running' WHERE job=?", (entry['job'],))
                db.execute("UPDATE project_review_pages SET status='running' WHERE job=? AND number=?",
                           (entry['job'], entry['number']))

        window = context_window.set(self.jobs.context_window_for(entry['owner']))
        feedback = None
        rhythm_error = None
        try:
            for attempt in range(REVIEW_RETRIES + 1):
                try:
                    reply = await propose_kern(image, entry['number'], base, request, project_pages=True,
                                               on_model_start=mark_running, revision_feedback=feedback)
                    if reply.kern and reply.kern.rstrip('\n') != base.rstrip('\n'):
                        try:
                            await require_aligned_kern(reply.kern)
                        except InvalidKernRhythm as exc:
                            feedback = reply.kern, exc.detail
                            rhythm_error = exc
                            raise
                        await asyncio.to_thread(self.jobs.validate_chat_kern, reply.kern)
                        return reply.message, reply.kern
                    if rhythm_error:
                        raise rhythm_error
                    return reply.message, None
                except Exception:
                    if attempt == REVIEW_RETRIES:
                        raise
                    with self.jobs.database() as db:
                        db.execute('BEGIN IMMEDIATE')
                        current = db.execute("SELECT 1 FROM project_reviews WHERE job=? AND agent_run=? AND status IN ('queued','running')",
                                             (entry['job'], entry['agent_run'])).fetchone()
                        if not current:
                            raise asyncio.CancelledError
                        db.execute("UPDATE project_review_pages SET status='queued' WHERE job=? AND number=?",
                                   (entry['job'], entry['number']))
                        self.record_activity(db, entry['job'], entry['owner'],
                                             f'校订失败，开始第 {attempt + 1}/{REVIEW_RETRIES} 次重试。', entry['number'])
        finally:
            context_window.reset(window)
