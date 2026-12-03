"""Persistent, page-by-page proofreading and atomic application of a project review."""

import logging
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

from .omr_assistant import AssistantRequest, ChatText, available, proofread
from .omr_chat import Context


LOG = logging.getLogger(__name__)
ACTIVE = {'queued', 'running'}


class ReviewPrompt(BaseModel):
    prompt: ChatText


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
                status TEXT NOT NULL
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

    @staticmethod
    def summary(db, key):
        run = db.execute('SELECT status, prompt FROM project_reviews WHERE job = ?', (key,)).fetchone()
        if not run:
            return None
        pages = db.execute("""
            SELECT number, status, message FROM project_review_pages WHERE job = ? ORDER BY number
        """, (key,))
        return {**dict(run), 'pages': [dict(page) for page in pages]}

    @staticmethod
    def suggestion(db, key, number):
        row = db.execute("""
            SELECT p.revision, p.base, p.kern FROM project_review_pages p
            JOIN project_reviews r ON r.job = p.job
            WHERE p.job = ? AND p.number = ? AND p.status = 'changed'
        """, (key, number)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def score_pages(db, key):
        return db.execute('SELECT * FROM pages WHERE job = ? ORDER BY number', (key,)).fetchall()

    def record_activity(self, db, key, owner, message, number=None):
        store = self.jobs.chat.store
        thread = store.ensure_project_thread(db, Context(owner, key, number or 1, None))
        store.record_project_activity(db, thread, message, number)

    def start(self, key, owner, prompt):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            existing = db.execute('SELECT prompt FROM project_reviews WHERE job = ?', (key,)).fetchone()
            if existing:
                if existing['prompt'] == prompt:
                    return self.summary(db, key)
                raise HTTPException(409, 'Apply or discard the existing project review first.')
            if not available():
                raise HTTPException(503, 'The OMR assistant has no vision model configured.')
            pages = self.score_pages(db, key)
            if not pages or any(page['status'] != 'ready' for page in pages):
                raise HTTPException(409, 'Every page needs a recognition result or a saved correction first.')
            db.execute("INSERT INTO project_reviews VALUES (?,?,?,'queued')", (key, uuid4().hex, prompt))
            db.executemany('INSERT INTO project_review_pages (job,number,revision) VALUES (?,?,?)', (
                (key, page['number'], self.page_details(page)['revision']) for page in pages
            ))
            self.record_activity(db, key, owner, f'已提交 {len(pages)} 页，等待逐页对照原谱。')
        self.jobs.wake.set()
        with self.jobs.database() as db:
            return self.summary(db, key)

    def retry(self, key, owner):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            run = self.summary(db, key)
            if not run or run['status'] != 'failed':
                raise HTTPException(409, 'There is no paused project review to resume.')
            db.executemany("""
                UPDATE project_review_pages SET revision=?, status='queued', message=NULL
                WHERE job=? AND number=? AND status='failed'
            """, ((self.page_details(page)['revision'], key, page['number']) for page in self.score_pages(db, key)))
            db.execute("UPDATE project_reviews SET status='queued' WHERE job=?", (key,))
            self.record_activity(db, key, owner, '已恢复校订，继续处理剩余页面。')
        self.jobs.wake.set()

    def discard(self, key, owner):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            if db.execute('DELETE FROM project_reviews WHERE job=?', (key,)).rowcount:
                self.record_activity(db, key, owner, '已撤回本轮项目校订。')

    def apply(self, key, owner):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.jobs.find_job(db, key, owner)
            run = self.summary(db, key)
            if not run or run['status'] != 'ready':
                raise HTTPException(409, 'Wait for the review of all pages to finish.')
            by_number = {page['number']: page for page in self.score_pages(db, key)}
            results = db.execute("""
                SELECT number, revision, kern, message FROM project_review_pages
                WHERE job = ? AND status IN ('changed', 'unchanged') ORDER BY number
            """, (key,)).fetchall()
            changed = 0
            for result in results:
                page = by_number[result['number']]
                if page['status'] != 'ready' or self.page_details(page)['revision'] != result['revision']:
                    raise HTTPException(409, f"Page {result['number']} changed after review began. Restart the project review to include the latest draft.")
                if result['kern'] is not None:
                    db.execute('UPDATE pages SET draft=?, reviewed=0 WHERE job=? AND number=?',
                               (result['kern'], key, result['number']))
                    changed += 1
                db.execute('UPDATE pages SET proofreading_note=? WHERE job=? AND number=?',
                           (result['message'], key, result['number']))
            db.execute('DELETE FROM project_reviews WHERE job=?', (key,))
            self.record_activity(db, key, owner, f'已应用 {changed} 页的改动，保存了 {len(results)} 页的校订说明。')

    def process_next(self):
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            entry = db.execute("""
                SELECT p.rowid AS work_id, p.job, p.number, p.revision, p.status, r.prompt, r.id AS run_id, j.owner
                FROM project_review_pages p JOIN project_reviews r ON r.job=p.job
                JOIN jobs j ON j.id=p.job
                WHERE r.status IN ('queued','running') AND p.status IN ('queued','running')
                ORDER BY r.rowid, p.number LIMIT 1
            """).fetchone()
            if not entry:
                return False
            db.execute("UPDATE project_reviews SET status='running' WHERE job=?", (entry['job'],))
            db.execute("UPDATE project_review_pages SET status='running' WHERE rowid=?", (entry['work_id'],))
            if entry['status'] == 'queued':
                self.record_activity(db, entry['job'], entry['owner'], '正在对照原谱与 Kern。', entry['number'])
            page = db.execute('SELECT * FROM pages WHERE job=? AND number=?',
                              (entry['job'], entry['number'])).fetchone()
        details = self.page_details(page)
        base = kern = message = None
        status = 'unchanged'
        pause = False
        try:
            if entry['revision'] != details['revision']:
                raise HTTPException(409, 'This page changed after review began. Restart the project review to use the latest draft.')
            base = self.jobs.prepare_chat_kern(details['text'])
            image = self.jobs.root / entry['job'] / f"page-{entry['number']}.png"
            saved = AssistantRequest(question=entry['prompt'], kern=base)
            reply = proofread(image, entry['number'], base, saved, project_pages=True)
            message = reply.message
            if reply.kern and reply.kern.rstrip('\n') != base.rstrip('\n'):
                self.jobs.validate_chat_kern(reply.kern)
                kern, status = reply.kern, 'changed'
        except HTTPException as exc:
            message, status = str(exc.detail), 'failed'
            pause = exc.status_code in {429, 503, 504}
        except ValidationError:
            message, status = 'This page is too large for the proofreading model.', 'failed'
        except Exception:
            LOG.exception('Project review failed for %s page %s', entry['job'], entry['number'])
            message, status = 'Could not review this page.', 'failed'
        with self.jobs.database() as db:
            db.execute('BEGIN IMMEDIATE')
            result = db.execute("""
                UPDATE project_review_pages SET status=?, base=?, kern=?, message=?
                WHERE rowid=? AND job=? AND number=? AND status='running'
                AND EXISTS (SELECT 1 FROM project_reviews WHERE job=? AND id=?)
            """, (status, base, kern, message, entry['work_id'], entry['job'], entry['number'], entry['job'], entry['run_id']))
            if result.rowcount:
                label = {'changed': '已生成修改', 'unchanged': '校订完成，无改动', 'failed': '校订失败'}[status]
                self.record_activity(db, entry['job'], entry['owner'], f'{label} · {message}', entry['number'])
                statuses = [row['status'] for row in db.execute(
                    'SELECT status FROM project_review_pages WHERE job=?', (entry['job'],)
                )]
                if pause or not ACTIVE.intersection(statuses):
                    final = 'failed' if 'failed' in statuses else 'ready'
                    db.execute('UPDATE project_reviews SET status=? WHERE job=?', (final, entry['job']))
                    done = statuses.count('changed') + statuses.count('unchanged')
                    progress = f'已校订 {done}/{len(statuses)} 页'
                    if final == 'failed':
                        outcome = f'{progress}。任务已暂停，恢复后将继续处理。'
                    else:
                        outcome = f'{progress}。{statuses.count("changed")} 页有改动，可应用到整个项目。'
                    self.record_activity(db, entry['job'], entry['owner'], outcome)
        return True
