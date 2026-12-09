"""Account-scoped conversations, runs, and replayable MuseAgent events."""

import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException


def now():
    return datetime.now(timezone.utc).isoformat()


THREAD_DETAILS = """t.*, (SELECT text FROM agent_messages m WHERE m.thread=t.id AND m.role='user'
    ORDER BY seq LIMIT 1) AS first_prompt,
    (SELECT page FROM agent_runs r WHERE r.thread=t.id AND r.page>0 ORDER BY r.rowid DESC LIMIT 1) AS context_page"""
LEGACY_TITLES = {'Score conversation', 'OMR conversation', 'Library conversation', 'General conversation', 'Local score'}


def automatic_heading(prompt):
    first_line = prompt.strip().partition('\n')[0]
    if first_line.startswith(('Page ', 'Pages ')) and ' · Generate annotations' in first_line:
        return first_line.replace(' · Generate annotations', ' · Annotations')
    text = ' '.join(prompt.split()).rstrip('.?!。！？…')
    clause = re.split(r'[。！？；;]|[!?](?=\s|$)|\.(?=\s|$)', text, maxsplit=1)[0].strip()
    if not clause:
        return 'New conversation'
    if re.search(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]', clause):
        title = clause[:16]
    else:
        title = ' '.join(clause.split()[:6])[:44]
    title = title.rstrip(' ,，、:：')
    return title + ('…' if title != text else '')


def thread_summary(thread, context_title=None, *, context_available=True):
    title = thread['title']
    automatic = thread['automatic_title']
    if automatic or (automatic is None and (title in LEGACY_TITLES or title == context_title)):
        title = automatic_heading(thread['first_prompt'] or '')
    return {key: thread[key] for key in ('id', 'scope', 'resource', 'created_at', 'updated_at')} | {
        'title': title, 'context_title': context_title, 'context_available': context_available,
        'context_page': thread['context_page'],
    }


class AgentStore:
    def __init__(self, database):
        self.database = database

    def prepare(self, db):
        db.executescript("""
            CREATE TABLE IF NOT EXISTS agent_threads (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                scope TEXT NOT NULL, resource TEXT NOT NULL,
                title TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS agent_thread_scope ON agent_threads(owner, scope, resource, updated_at);
            CREATE TABLE IF NOT EXISTS agent_messages (
                seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
                thread TEXT NOT NULL REFERENCES agent_threads(id) ON DELETE CASCADE,
                role TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL, page INTEGER, activity INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS agent_message_thread ON agent_messages(thread, seq);
            CREATE TABLE IF NOT EXISTS agent_runs (
                id TEXT PRIMARY KEY, thread TEXT NOT NULL REFERENCES agent_threads(id) ON DELETE CASCADE,
                operation TEXT NOT NULL, page INTEGER NOT NULL, state TEXT NOT NULL,
                created_at TEXT NOT NULL, error TEXT, artifact TEXT
            );
            CREATE INDEX IF NOT EXISTS agent_run_thread ON agent_runs(thread);
            CREATE UNIQUE INDEX IF NOT EXISTS agent_active_run ON agent_runs(thread) WHERE state='running';
            CREATE TABLE IF NOT EXISTS agent_events (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                run TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE, payload TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS agent_event_run ON agent_events(run, seq);
            CREATE TABLE IF NOT EXISTS agent_migrations (name TEXT PRIMARY KEY);
        """)
        db.execute('BEGIN IMMEDIATE')
        columns = {row['name'] for row in db.execute('PRAGMA table_info(agent_threads)')}
        if 'automatic_title' not in columns:
            db.execute('ALTER TABLE agent_threads ADD COLUMN automatic_title INTEGER')
        if 'local_title' not in columns:
            db.execute('ALTER TABLE agent_threads ADD COLUMN local_title TEXT')
        if 'history_summary' not in columns:
            db.execute("ALTER TABLE agent_threads ADD COLUMN history_summary TEXT NOT NULL DEFAULT ''")
        if 'summarized_through' not in columns:
            db.execute('ALTER TABLE agent_threads ADD COLUMN summarized_through INTEGER NOT NULL DEFAULT 0')
        if not db.execute("SELECT 1 FROM agent_migrations WHERE name='chatkit'").fetchone():
            self.import_chatkit(db)
            db.execute("INSERT INTO agent_migrations VALUES ('chatkit')")
        if not db.execute("SELECT 1 FROM agent_migrations WHERE name='proposal-kinds'").fetchone():
            db.execute("UPDATE agent_runs SET artifact=json_object(operation, json(artifact)) WHERE artifact IS NOT NULL")
            db.execute("INSERT INTO agent_migrations VALUES ('proposal-kinds')")

    def import_chatkit(self, db):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='omr_chat_threads'").fetchone():
            return
        for row in db.execute('SELECT * FROM omr_chat_threads ORDER BY position'):
            raw = json.loads(row['metadata'])
            job = row['job']
            if job.startswith(('reader:', 'melody:')):
                scope, resource = 'score', job.split(':', 1)[1]
            elif job.startswith('workspace:'):
                scope, resource = ('library', '') if job == 'workspace:library' else ('general', '')
            else:
                scope, resource = 'omr', job
            title = raw.get('title') or {'score': 'Score conversation', 'omr': 'OMR conversation',
                                        'library': 'Library conversation', 'general': 'General conversation'}[scope]
            created = raw.get('created_at') or now()
            db.execute('INSERT INTO agent_threads (id,owner,scope,resource,title,created_at,updated_at) VALUES (?,?,?,?,?,?,?)',
                       (row['id'], row['owner'], scope, resource, title, created, created))
            for item in db.execute('SELECT item FROM omr_chat_items WHERE thread=? ORDER BY position', (row['id'],)):
                item = json.loads(item['item'])
                if item.get('type') not in ('user_message', 'assistant_message'):
                    continue
                role = 'user' if item['type'] == 'user_message' else 'assistant'
                message = '\n'.join(part.get('text', '') for part in item.get('content', []) if 'text' in part)
                if not message.strip():
                    continue
                if message == 'Project review queued. Follow the page-by-page progress above the score.':
                    message = '校订任务已提交，等待处理。'
                page = re.match(r'^Page (\d+) · ', message) if role == 'assistant' and scope == 'omr' else None
                self.add_message(db, row['id'], role, message, item_id=item['id'],
                                 page=int(page[1]) if page else None, activity=bool(page),
                                 created=item.get('created_at') or created)
            pages = dict(raw.get('metadata', {}).get('pages', {}))
            if suggestion := raw.get('metadata', {}).get('suggestion'):
                pages.setdefault(str(row['page']), {'suggestion': suggestion})
            for page, state in pages.items():
                if suggestion := state.get('suggestion'):
                    db.execute("INSERT INTO agent_runs VALUES (?,?,?,?,'completed',?,NULL,?)",
                               (uuid4().hex, row['id'], 'edit', int(page), created, json.dumps(suggestion)))

    @staticmethod
    def thread(db, owner, thread_id, scope=None, resource=None):
        row = db.execute(f'SELECT {THREAD_DETAILS} FROM agent_threads t WHERE owner=? AND id=?',
                         (owner, thread_id)).fetchone()
        if row is None or (scope is not None and (row['scope'], row['resource']) != (scope, resource)):
            raise HTTPException(404, 'MuseAgent conversation not found.')
        return dict(row)

    def rename(self, owner, thread_id, title):
        with self.database() as db:
            self.thread(db, owner, thread_id)
            db.execute('UPDATE agent_threads SET title=?, automatic_title=0 WHERE id=?', (title, thread_id))
            return self.thread(db, owner, thread_id)

    def delete(self, owner, thread_id):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.thread(db, owner, thread_id)
            if db.execute("SELECT 1 FROM agent_runs WHERE thread=? AND state='running'", (thread_id,)).fetchone():
                raise HTTPException(409, 'Finish or stop the active run before deleting this conversation.')
            db.execute('UPDATE project_reviews SET thread=NULL, agent_run=NULL WHERE thread=?', (thread_id,))
            db.execute('DELETE FROM agent_threads WHERE id=?', (thread_id,))
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='omr_chat_threads'").fetchone():
                db.execute('DELETE FROM omr_chat_items WHERE thread=?', (thread_id,))
                db.execute('DELETE FROM omr_chat_threads WHERE id=?', (thread_id,))

    def list_threads(self, owner, scope=None, resource=None):
        with self.database() as db:
            return [dict(row) for row in db.execute(f"""
                SELECT {THREAD_DETAILS} FROM agent_threads t
                WHERE owner=? AND (? IS NULL OR (scope=? AND resource=?))
                ORDER BY updated_at DESC, rowid DESC
            """, (owner, scope, scope, resource))]

    @staticmethod
    def create(db, owner, scope, resource, title, *, automatic=False, local_title=None):
        stamp = now()
        thread_id = uuid4().hex
        db.execute("""
            INSERT INTO agent_threads (id, owner, scope, resource, title, created_at, updated_at, automatic_title, local_title)
            VALUES (?,?,?,?,?,?,?,?,?)
        """,
                   (thread_id, owner, scope, resource, title, stamp, stamp, automatic, local_title))
        return AgentStore.thread(db, owner, thread_id)

    def scoped_thread(self, db, owner, scope, resource, title, *, local_title=None):
        row = db.execute("""
            SELECT * FROM agent_threads WHERE owner=? AND scope=? AND resource=?
            ORDER BY updated_at DESC, rowid DESC LIMIT 1
        """, (owner, scope, resource)).fetchone()
        return dict(row) if row else self.create(db, owner, scope, resource, title, automatic=True, local_title=local_title)

    @staticmethod
    def add_message(db, thread, role, message, *, item_id=None, page=None, activity=False, created=None):
        created = created or now()
        db.execute('INSERT INTO agent_messages (id,thread,role,text,created_at,page,activity) VALUES (?,?,?,?,?,?,?)',
                   (item_id or uuid4().hex, thread, role, message, created, page, activity))
        db.execute('UPDATE agent_threads SET updated_at=max(updated_at, ?) WHERE id=?', (created, thread))

    def state(self, owner, thread_id, scope, resource, page):
        with self.database() as db:
            db.execute('BEGIN')
            thread = self.thread(db, owner, thread_id, scope, resource)
            messages = [dict(row) for row in db.execute("""
                SELECT id, role, text, created_at, page FROM agent_messages WHERE thread=? ORDER BY seq
            """, (thread_id,))]
            run = db.execute("""
                SELECT id, operation, page, state, error FROM agent_runs WHERE thread=? ORDER BY rowid DESC LIMIT 1
            """, (thread_id,)).fetchone()
            run = dict(run) if run else None
            if run and run['operation'] == 'annotate':
                progress = db.execute("""
                    SELECT seq, payload FROM agent_events WHERE run=? AND json_extract(payload, '$.type')='annotation-progress'
                    ORDER BY seq DESC LIMIT 1
                """, (run['id'],)).fetchone()
                if progress:
                    run['page_progress'] = {**json.loads(progress['payload']), 'seq': progress['seq']}
            artifacts = {}
            for row in db.execute("""
                SELECT artifact FROM agent_runs
                WHERE thread=? AND page=? AND artifact IS NOT NULL ORDER BY rowid
            """, (thread_id, page)):
                artifacts.update(json.loads(row['artifact']))
        return {**thread, 'messages': messages, 'run': run,
                'suggestion': artifacts.get('edit'), 'annotations': artifacts.get('annotate')}

    def start(self, run_id, thread_id, operation, page, question):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            thread = db.execute(
                'SELECT history_summary, summarized_through FROM agent_threads WHERE id=?', (thread_id,)
            ).fetchone()
            history = db.execute("""
                SELECT seq, role, text FROM agent_messages
                WHERE thread=? AND activity=0 AND seq>? AND trim(text)<>'' ORDER BY seq
            """, (thread_id, thread['summarized_through'])).fetchall()
            self.begin_run(db, run_id, thread_id, operation, page, question)
            return thread['history_summary'], history

    def save_history_summary(self, thread, through, summary):
        with self.database() as db:
            db.execute("""
                UPDATE agent_threads SET history_summary=?, summarized_through=?
                WHERE id=? AND summarized_through<?
            """, (summary, through, thread, through))

    def begin_run(self, db, run_id, thread, operation, page, question=None):
        if db.execute("SELECT 1 FROM agent_runs WHERE thread=? AND state='running'", (thread,)).fetchone():
            raise HTTPException(409, 'A response is already running in this conversation.')
        db.execute("INSERT INTO agent_runs VALUES (?,?,?,?,'running',?,NULL,NULL)",
                   (run_id, thread, operation, page, now()))
        if question:
            self.add_message(db, thread, 'user', question)

    @staticmethod
    def append_event(db, run, event_type, **data):
        db.execute('INSERT INTO agent_events (run,payload) VALUES (?,?)',
                   (run, json.dumps({'type': event_type, **data}, ensure_ascii=False)))

    def publish(self, run, event_type, **data):
        with self.database() as db:
            self.append_event(db, run, event_type, **data)

    def finish(self, run, thread, message=None, artifact=None, error=None):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.complete(db, run, thread, message, artifact, error)

    def complete(self, db, run, thread, message=None, artifact=None, error=None):
        if artifact and 'id' in artifact:
            operation = db.execute('SELECT operation FROM agent_runs WHERE id=?', (run,)).fetchone()
            if operation is None:
                return
            artifact = {operation['operation']: artifact}
        changed = db.execute("""
            UPDATE agent_runs SET state=?, error=?, artifact=? WHERE id=? AND thread=? AND state='running'
        """, ('failed' if error else 'completed', error, json.dumps(artifact) if artifact else None, run, thread))
        if not changed.rowcount:
            return
        if error and not message:
            fragments = []
            for row in db.execute("""
                SELECT payload FROM agent_events WHERE run=?
                AND json_extract(payload, '$.type') IN ('text','page-saved') ORDER BY seq
            """, (run,)):
                event = json.loads(row['payload'])
                fragments.append(event['text'] if event['type'] == 'text' else
                                 f"\n\nPage {event['page']} · Kern saved. {event['message']}\n\n")
            message = ''.join(fragments).strip()
        if message:
            self.add_message(db, thread, 'assistant', message)
        if error:
            self.append_event(db, run, 'error', message=error)
        if artifact:
            for kind in artifact:
                db.execute("""
                    UPDATE agent_runs SET artifact=NULLIF(json_remove(artifact, ?), '{}')
                    WHERE thread=? AND id<>? AND artifact IS NOT NULL
                    AND page = (SELECT page FROM agent_runs WHERE id=?)
                """, (f'$.{kind}', thread, run, run))
            self.append_event(db, run, 'artifact')
        self.append_event(db, run, 'done')

    def events(self, owner, run, after):
        with self.database() as db:
            state = db.execute("""
                SELECT r.state FROM agent_runs r JOIN agent_threads t ON r.thread=t.id
                WHERE t.owner=? AND r.id=?
            """, (owner, run)).fetchone()
            if state is None:
                raise HTTPException(404, 'MuseAgent run not found.')
            events = db.execute("""
                SELECT seq, payload FROM agent_events WHERE run=? AND seq>? ORDER BY seq LIMIT 200
            """, (run, after)).fetchall()
            return state['state'], events

    def clear(self, owner, thread, page, suggestion_id, operation):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            self.thread(db, owner, thread)
            db.execute("""
                UPDATE agent_runs SET artifact=NULLIF(json_remove(artifact, ?), '{}')
                WHERE thread=? AND page=? AND json_extract(artifact, ?)=?
            """, (f'$.{operation}', thread, page, f'$.{operation}.id', suggestion_id))
