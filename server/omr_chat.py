"""Self-hosted ChatKit conversations scoped to an OMR project or Reader score."""

import json
import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from chatkit.server import ChatKitServer, StreamingResult
from chatkit.store import NotFoundError, Store
from chatkit.types import (
    AssistantMessageContent, AssistantMessageItem, ErrorEvent,
    Page, ProgressUpdateEvent, ThreadItem, ThreadItemDoneEvent, ThreadMetadata, UserMessageItem,
    UserMessageTextContent,
)
from fastapi import HTTPException
from fastapi.responses import Response, StreamingResponse
from filelock import FileLock, Timeout
from pydantic import BaseModel, Field, PositiveInt, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from .omr_assistant import AssistantMessage, AssistantRequest, ChatText, KernText, answer_without_score, proofread


ITEM = TypeAdapter(ThreadItem)
AUTO_PROMPT = '请对照原谱第 {page} 页，在现有 Kern 上补齐力度、渐强渐弱、文字、重音、连音线、延音线和高八度记号。'


class ReviewRange(BaseModel):
    start_page: PositiveInt
    end_page: PositiveInt


class ChatRequest(BaseModel):
    kern: KernText | None = None
    event: dict | None = None
    automatic: bool = False
    project_review: bool = False
    page_range: ReviewRange | None = None


class ChatPrompt(BaseModel):
    question: ChatText


class ReviewDecision(BaseModel):
    id: str


@dataclass(frozen=True)
class Context:
    owner: str
    job: str
    page: int
    kern: str | None
    image: Path | None = None
    automatic: bool = False
    start_project_review: Callable[[str], object] | None = None
    workspace: str = 'omr'
    catalog: Callable[[], list[dict]] | None = None
    inspire_available: bool = False
    annotations: list[dict] | None = None

    @property
    def scope(self) -> tuple[str, str, int]:
        return self.owner, self.job, 0


class ChatStore(Store[Context]):
    def __init__(self, database):
        self.database = database

    def prepare(self, db):
        db.executescript("""
            CREATE TABLE IF NOT EXISTS omr_chat_threads (
                position INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL, job TEXT NOT NULL, page INTEGER NOT NULL,
                id TEXT NOT NULL UNIQUE, metadata TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS omr_chat_scope ON omr_chat_threads (owner, job, page, position);
            CREATE TABLE IF NOT EXISTS omr_chat_items (
                position INTEGER PRIMARY KEY AUTOINCREMENT,
                thread TEXT NOT NULL REFERENCES omr_chat_threads(id) ON DELETE CASCADE,
                id TEXT NOT NULL, item TEXT NOT NULL, UNIQUE (thread, id)
            );
        """)
        db.execute('BEGIN IMMEDIATE')
        projects = db.execute('SELECT DISTINCT owner, job FROM omr_chat_threads WHERE page > 0').fetchall()
        for project in projects:
            rows = db.execute("""
                SELECT id, page, metadata FROM omr_chat_threads WHERE owner=? AND job=? ORDER BY position
            """, tuple(project)).fetchall()
            thread = ThreadMetadata.model_validate_json(rows[-1]['metadata'])
            pages = {}
            for row in rows:
                previous = ThreadMetadata.model_validate_json(row['metadata'])
                pages.update(previous.metadata.get('pages', {}))
                if suggestion := previous.metadata.get('suggestion'):
                    pages[str(row['page'])] = {
                        'suggestion': {**suggestion, 'id': uuid4().hex}, 'reviewed': False,
                    }
                if previous.id == thread.id:
                    continue
                items = db.execute('SELECT position, item FROM omr_chat_items WHERE thread=?', (previous.id,)).fetchall()
                for item in items:
                    data = ITEM.validate_json(item['item'])
                    data.thread_id = thread.id
                    db.execute('UPDATE omr_chat_items SET thread=?, item=? WHERE position=?',
                               (thread.id, data.model_dump_json(), item['position']))
                db.execute('DELETE FROM omr_chat_threads WHERE id=?', (previous.id,))
            thread.metadata.pop('suggestion', None)
            thread.metadata['pages'] = pages
            db.execute('UPDATE omr_chat_threads SET page=0, metadata=? WHERE id=?', (thread.model_dump_json(), thread.id))

    def project_thread(self, context):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            return self.ensure_project_thread(db, context)

    def ensure_project_thread(self, db, context):
        row = db.execute("""
            SELECT metadata FROM omr_chat_threads WHERE owner=? AND job=? AND page=?
            ORDER BY position DESC LIMIT 1
        """, context.scope).fetchone()
        if row:
            return ThreadMetadata.model_validate_json(row['metadata'])
        thread = ThreadMetadata(id=self.generate_thread_id(context), created_at=datetime.now(timezone.utc))
        db.execute('INSERT INTO omr_chat_threads (owner, job, page, id, metadata) VALUES (?,?,?,?,?)',
                   (*context.scope, thread.id, thread.model_dump_json()))
        return thread

    def clear_suggestion(self, context, suggestion_id):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("""
                SELECT metadata FROM omr_chat_threads WHERE owner=? AND job=? AND page=?
                ORDER BY position DESC LIMIT 1
            """, context.scope).fetchone()
            if row is None:
                return
            thread = ThreadMetadata.model_validate_json(row['metadata'])
            state = page_state(thread, context)
            if state.get('suggestion', {}).get('id') == suggestion_id:
                state.pop('suggestion')
                db.execute('UPDATE omr_chat_threads SET metadata=? WHERE id=?', (thread.model_dump_json(), thread.id))

    def save_review(self, thread_id, context, suggestion):
        with self.database() as db:
            db.execute('BEGIN IMMEDIATE')
            thread = ThreadMetadata.model_validate_json(self.thread(db, thread_id, context)['metadata'])
            state = page_state(thread, context)
            if suggestion:
                state['suggestion'] = suggestion
            if context.automatic:
                state['reviewed'] = True
            db.execute('UPDATE omr_chat_threads SET metadata=? WHERE id=?', (thread.model_dump_json(), thread.id))

    def generate_thread_id(self, context):
        return f'thread_{uuid4().hex}'

    @staticmethod
    def thread(db, thread_id, context):
        row = db.execute(
            'SELECT position, metadata FROM omr_chat_threads WHERE owner=? AND job=? AND page=? AND id=?',
            (*context.scope, thread_id),
        ).fetchone()
        if row is None:
            raise NotFoundError()
        return row

    async def load_thread(self, thread_id, context):
        with self.database() as db:
            return ThreadMetadata.model_validate_json(self.thread(db, thread_id, context)['metadata'])

    def transcript(self, thread_id, context):
        with self.database() as db:
            self.thread(db, thread_id, context)
            rows = db.execute('SELECT item FROM omr_chat_items WHERE thread=? ORDER BY position', (thread_id,)).fetchall()
        messages = []
        for row in rows:
            item = ITEM.validate_json(row['item'])
            if isinstance(item, UserMessageItem):
                text = '\n'.join(part.text for part in item.content if isinstance(part, UserMessageTextContent))
                messages.append({'id': item.id, 'role': 'user', 'text': text, 'created_at': item.created_at.isoformat()})
            elif isinstance(item, AssistantMessageItem):
                text = '\n'.join(part.text for part in item.content)
                if text == 'Project review queued. Follow the page-by-page progress above the score.':
                    text = '校订任务已提交，等待处理。'
                page = re.match(r'^Page (\d+) · ', text)
                messages.append({'id': item.id, 'role': 'assistant', 'text': text, 'created_at': item.created_at.isoformat(),
                                 'page': int(page[1]) if page else None})
        return messages

    def record_project_activity(self, db, thread, message, number=None):
        text = f'Page {number} · {message}' if number is not None else message
        item = AssistantMessageItem(id=f'msg_{uuid4().hex}', thread_id=thread.id, created_at=datetime.now(timezone.utc),
                                    content=[AssistantMessageContent(text=text)])
        db.execute('INSERT INTO omr_chat_items (thread, id, item) VALUES (?,?,?)',
                   (thread.id, item.id, item.model_dump_json()))

    async def save_thread(self, thread, context):
        with self.database() as db:
            db.execute("""
                INSERT INTO omr_chat_threads (owner, job, page, id, metadata) VALUES (?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET metadata=excluded.metadata
                WHERE owner=excluded.owner AND job=excluded.job AND page=excluded.page
            """, (*context.scope, thread.id, thread.model_dump_json()))

    async def load_threads(self, limit, after, order, context):
        limit = min(100, max(1, limit))
        asc = order == 'asc'
        with self.database() as db:
            position = self.thread(db, after, context)['position'] if after else (0 if asc else 2**63 - 1)
            rows = db.execute(f"""
                SELECT id, metadata FROM omr_chat_threads WHERE owner=? AND job=? AND page=?
                AND position {'>' if asc else '<'} ? ORDER BY position {'ASC' if asc else 'DESC'} LIMIT ?
            """, (*context.scope, position, limit + 1)).fetchall()
        return Page(data=[ThreadMetadata.model_validate_json(row['metadata']) for row in rows[:limit]],
                    has_more=len(rows) > limit, after=rows[limit-1]['id'] if len(rows) > limit else None)

    async def load_thread_items(self, thread_id, after, limit, order, context):
        limit = min(100, max(1, limit))
        asc = order == 'asc'
        with self.database() as db:
            self.thread(db, thread_id, context)
            position = 0 if asc else 2**63 - 1
            if after:
                row = db.execute('SELECT position FROM omr_chat_items WHERE thread=? AND id=?',
                                 (thread_id, after)).fetchone()
                if row is None:
                    raise NotFoundError()
                position = row['position']
            rows = db.execute(f"""
                SELECT id, item FROM omr_chat_items WHERE thread=? AND position {'>' if asc else '<'} ?
                ORDER BY position {'ASC' if asc else 'DESC'} LIMIT ?
            """, (thread_id, position, limit + 1)).fetchall()
        return Page(data=[ITEM.validate_json(row['item']) for row in rows[:limit]],
                    has_more=len(rows) > limit, after=rows[limit-1]['id'] if len(rows) > limit else None)

    async def save_item(self, thread_id, item, context):
        with self.database() as db:
            self.thread(db, thread_id, context)
            db.execute("""
                INSERT INTO omr_chat_items (thread, id, item) VALUES (?,?,?)
                ON CONFLICT(thread, id) DO UPDATE SET item=excluded.item
            """, (thread_id, item.id, item.model_dump_json()))

    add_thread_item = save_item

    async def load_item(self, thread_id, item_id, context):
        with self.database() as db:
            self.thread(db, thread_id, context)
            row = db.execute('SELECT item FROM omr_chat_items WHERE thread=? AND id=?',
                             (thread_id, item_id)).fetchone()
            if row is None:
                raise NotFoundError()
            return ITEM.validate_json(row['item'])

    async def delete_thread(self, thread_id, context):
        with self.database() as db:
            self.thread(db, thread_id, context)
            db.execute('DELETE FROM omr_chat_threads WHERE id=?', (thread_id,))

    async def delete_thread_item(self, thread_id, item_id, context):
        with self.database() as db:
            self.thread(db, thread_id, context)
            db.execute('DELETE FROM omr_chat_items WHERE thread=? AND id=?', (thread_id, item_id))

    async def save_attachment(self, attachment, context):
        raise NotImplementedError()

    async def load_attachment(self, attachment_id, context):
        raise NotFoundError()

    async def delete_attachment(self, attachment_id, context):
        raise NotFoundError()


def page_state(thread, context):
    return thread.metadata.setdefault('pages', {}).setdefault(str(context.page), {})


class OmrChat(ChatKitServer[Context]):
    def __init__(self, store, prepare, validate, root):
        super().__init__(store)
        self.prepare = prepare
        self.validate = validate
        self.root = root

    def state(self, context):
        thread = self.store.project_thread(context)
        state = page_state(thread, context)
        return {'thread': thread.id, 'suggestion': state.get('suggestion'), 'reviewed': state.get('reviewed', False)}

    async def handle(self, conversation, context):
        thread = self.store.project_thread(context)
        event = conversation.event
        if conversation.automatic:
            if context.image is None or not context.kern:
                raise HTTPException(422, 'Open a recognized OMR page to start a review.')
            event = {'type': 'threads.create', 'params': {'input': {
                'content': [{'type': 'input_text', 'text': AUTO_PROMPT.format(page=context.page)}],
                'attachments': [], 'inference_options': {},
            }}}
        if not event:
            raise HTTPException(422, 'Invalid ChatKit request.')
        operation = event.get('type')
        if operation == 'threads.create':
            params = event.get('params')
            if not isinstance(params, dict):
                raise HTTPException(422, 'Invalid ChatKit request.')
            event = {'type': 'threads.add_user_message', 'params': {**params, 'thread_id': thread.id}}
        if operation in {'threads.add_user_message', 'threads.retry_after_item'}:
            params = event.get('params')
            if not isinstance(params, dict) or params.get('thread_id') != thread.id:
                raise HTTPException(404, 'Chat thread not found.')
        if operation in {'threads.delete', 'threads.update'}:
            raise HTTPException(422, 'This conversation belongs to the current project.')
        try:
            result = await self.process(json.dumps(event), context)
        except NotFoundError as exc:
            raise HTTPException(404, 'Chat thread not found.') from exc
        except ValidationError as exc:
            raise HTTPException(422, 'Invalid ChatKit request.') from exc
        if not isinstance(result, StreamingResult):
            return Response(result.json, media_type='application/json')
        if operation not in {'threads.create', 'threads.add_user_message', 'threads.retry_after_item'}:
            raise HTTPException(422, 'Unsupported chat action.')
        directory = self.root / 'chat-locks'
        directory.mkdir(exist_ok=True)
        digest = hashlib.sha256(json.dumps(context.scope).encode()).hexdigest()
        lock = FileLock(directory / digest, timeout=0)
        try:
            lock.acquire()
        except Timeout as exc:
            raise HTTPException(409, 'A response is already in progress for this project.') from exc
        if context.automatic and self.state(context)['reviewed']:
            lock.release()
            return Response(status_code=204)

        async def stream():
            try:
                async for chunk in result:
                    yield chunk
            finally:
                lock.release()

        return StreamingResponse(stream(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})

    async def respond(self, thread, input_user_message, context):
        if not input_user_message:
            yield ErrorEvent(message='Open a page with editable Kern to start.')
            return
        question = '\n'.join(part.text for part in input_user_message.content if isinstance(part, UserMessageTextContent))
        if context.start_project_review:
            try:
                await run_in_threadpool(context.start_project_review, ChatPrompt(question=question).question)
            except HTTPException as exc:
                yield ErrorEvent(message=str(exc.detail))
                return
            except ValidationError:
                yield ErrorEvent(message='Enter a request of 1–4,000 characters.')
                return
            return
        if not context.kern and context.workspace in ('omr', 'reader', 'melody'):
            yield ErrorEvent(message='Open a page with editable Kern to start.')
            return
        previous = await self.store.load_thread_items(thread.id, input_user_message.id, 6, 'desc', context)
        history = []
        for item in reversed(previous.data):
            if isinstance(item, UserMessageItem):
                content = '\n'.join(part.text for part in item.content if isinstance(part, UserMessageTextContent))
                role = 'user'
            elif isinstance(item, AssistantMessageItem):
                content = '\n'.join(part.text for part in item.content)
                role = 'assistant'
            else:
                continue
            if content.strip():
                # Keep provider history in plain text even when a response contains Markdown.
                history.append(AssistantMessage(role=role, content=content[:4000]))

        if context.workspace in ('library', 'general'):
            yield ProgressUpdateEvent(text='Searching library metadata…' if context.catalog else 'Preparing a reply…')
            try:
                question = ChatPrompt(question=question).question
                catalog = await run_in_threadpool(context.catalog) if context.catalog else None
                reply = await run_in_threadpool(answer_without_score, question, history, catalog)
            except HTTPException as exc:
                yield ErrorEvent(message=str(exc.detail), allow_retry=True)
                return
            except ValidationError:
                yield ErrorEvent(message='Enter a request of 1–4,000 characters.')
                return
            allowed = {row['id']: row['title'].replace('[', '(').replace(']', ')') for row in catalog or []}
            links = [f"[Open {allowed[key]}](chatkit-link://score?id={key})"
                     for key in dict.fromkeys(reply.scores) if key in allowed]
            yield ThreadItemDoneEvent(item=self.reply_item(thread, context, reply.message, links))
            return

        yield ProgressUpdateEvent(text='Comparing the original and Kern…' if context.image else 'Reading the score…')
        try:
            request = AssistantRequest(question=question, kern=context.kern, history=history)
            normalized = await run_in_threadpool(self.prepare, context.kern)
            last = thread.metadata.get('pages', {}).get(str(context.page), {}).get('suggestion')
            prior_draft = last['kern'] if last and last['kern'] != normalized else None
            reply = await run_in_threadpool(
                proofread, context.image, context.page, normalized, request, prior_draft,
                read_only=context.workspace == 'melody', annotations=context.annotations,
            )
            if context.workspace == 'melody':
                reply.kern = None
            if reply.kern:
                await run_in_threadpool(self.validate, reply.kern)
        except HTTPException as exc:
            yield ErrorEvent(message=str(exc.detail), allow_retry=True)
            return
        except ValidationError:
            yield ErrorEvent(message='Use a question of 1–4,000 characters and a valid Kern page.')
            return

        suggestion = {'kern': reply.kern, 'base': context.kern, 'id': uuid4().hex, 'message': reply.message} if reply.kern and reply.kern != normalized else None
        if suggestion or context.automatic:
            await run_in_threadpool(self.store.save_review, thread.id, context, suggestion)
        links = source_links(reply.locations, normalized) if context.workspace == 'reader' else []
        if context.workspace in ('reader', 'melody') and reply.synthesize:
            if context.inspire_available:
                links.append(f'[Synthesize with INSPIRE](chatkit-link://inspire?signature={hashlib.sha256(context.kern.encode()).hexdigest()})')
            else:
                reply.message += '\n\nINSPIRE is unavailable on this server.'
        yield ThreadItemDoneEvent(item=self.reply_item(thread, context, reply.message, links))

    def reply_item(self, thread, context, message, links):
        if links:
            message += '\n\n' + ' · '.join(links)
        return AssistantMessageItem(
            id=self.store.generate_item_id('message', thread, context),
            thread_id=thread.id, created_at=datetime.now(timezone.utc),
            content=[AssistantMessageContent(text=message)],
        )


def source_links(locations, source):
    rows = source.split('\n')
    links = []
    for point in locations:
        if point.line > len(rows):
            continue
        line = rows[point.line - 1]
        if not line.strip():
            continue
        field = point.field or 0
        note = point.note or 0
        fields = line.split('\t')
        if field > len(fields) or (note and (not field or note > len(fields[field - 1].split()))):
            continue
        label = f'Line {point.line}' + (f', note {field}.{note or 1}' if field else '')
        signature = hashlib.sha256(line.encode()).hexdigest()[:16]
        links.append(f'[{label}](chatkit-link://kern?line={point.line}&field={field}&note={note}&signature={signature})')
    return list(dict.fromkeys(links))
