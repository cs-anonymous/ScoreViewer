import asyncio
import hashlib
import json
import os
import re
import shutil
import tempfile
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Iterable, Literal
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from filelock import FileLock
from pydantic import BaseModel, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from .accounts import Accounts
from .agent_store import thread_summary
from .agent_tools import start_mcp_job
from . import history
from .annotation_assistant import ProposalRequest, assistant_scope, propose
from .annotations import (
    AnnotationMigration, AnnotationStore, AnnotationWrite, chord_entries, group_chords_by_page,
    migrate_groups, score_index, validate_groups,
)
from .inspire import InspireJobs, configuration as inspire_configuration, saved_alignment, saved_performances
from .library_catalog import catalog_works, format_coverage
from .omr import OmrJobs
from .omr_chat import ChatRequest, Context, ConversationTitle, NewConversation, ReviewDecision
from .recordings import catalog_sources, recordings_for


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
DATA = Path(os.environ.get('SCOREVIEWER_DATA_DIR', ROOT / 'data')).expanduser().resolve()
MANAGED = DATA / 'scores'
SAMPLES = ROOT / 'server' / 'samples'
LOCAL_OUTPUTS = ROOT.parent / 'transcoda' / 'outputs'
FULL_LIBRARY = os.environ.get('SCOREVIEWER_LIBRARY_DIR', str(LOCAL_OUTPUTS / 'kern-with-layout'))
COMPACT_LIBRARY = os.environ.get('SCOREVIEWER_COMPACT_LIBRARY_DIR', str(LOCAL_OUTPUTS / 'transcoda-v2'))
LIBRARY = Path(FULL_LIBRARY).expanduser().resolve() if FULL_LIBRARY else None
COMPACT = Path(COMPACT_LIBRARY).expanduser().resolve() if COMPACT_LIBRARY else None
WEB = ROOT / 'web' / 'dist'
VHV = ROOT / 'build' / 'vhv'
SCORE_EXTENSIONS = {'.krn', '.kern', '.hum'}
MAX_SCORE_BYTES = 4 * 1024 * 1024
PUBLIC_API_ROUTES = {
    ('GET', '/api/health'),
    ('GET', '/api/account'),
    ('POST', '/api/account/register'),
    ('POST', '/api/account/login'),
    ('POST', '/api/account/logout'),
}

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=250)]
ScoreText = Annotated[str, StringConstraints(min_length=1, max_length=MAX_SCORE_BYTES)]
Revision = Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{64}$')]
ScoreFormat = Literal['kern', 'transcoda']
Collection = Literal['full', 'compact', 'my']


def score_header(lines: Iterable[str]) -> tuple[ScoreFormat | None, list[str]]:
    tags = []
    seen_tags = set()
    for line in lines:
        line = line.rstrip('\r\n').lstrip('\ufeff')
        if line.startswith('!!!LAB:'):
            for field in line.split(':', 1)[1].split(','):
                tag = field.strip()
                if tag and tag.casefold() not in seen_tags:
                    tags.append(tag)
                    seen_tags.add(tag.casefold())
        if not line.strip() or line.startswith('!'):
            continue
        fields = line.split('\t')
        if '**kern' in fields:
            return 'kern', tags
        if all(re.fullmatch(r'\*clef\S+', field) for field in fields):
            return 'transcoda', tags
        break
    return None, tags


class ScoreContent(BaseModel):
    text: ScoreText

    @field_validator('text')
    @classmethod
    def check_text(cls, value: str) -> str:
        return validate_score_text(value)


def validate_score_text(value):
    try:
        data = value.encode('utf-8')
    except UnicodeEncodeError as exc:
        raise ValueError('Use valid UTF-8 score text.') from exc
    if len(data) > MAX_SCORE_BYTES:
        raise ValueError('Score text exceeds 4 MiB.')
    if '\x00' in value or not score_header(value.splitlines())[0]:
        raise ValueError('Expected a Humdrum **kern header or Transcoda clef row.')
    return value


class VersionedScore(ScoreContent):
    base: ScoreText | None = None
    action: Literal['save', 'apply'] = 'save'

    @field_validator('base')
    @classmethod
    def check_base(cls, value):
        return validate_score_text(value) if value is not None else None


class NewScore(VersionedScore):
    title: Title
    composer: Label = ''
    style: Label = ''
    source_id: Annotated[str, StringConstraints(max_length=80)] | None = None
    source_revision: Revision | None = None


class UpdatedScore(VersionedScore):
    revision: Revision


@dataclass(frozen=True)
class Score:
    id: str
    title: str
    composer: str
    style: str
    writable: bool
    path: Path
    collection: Collection | None
    folders: tuple[str, ...]
    sources: tuple[tuple[str, str], ...] = ()

    def summary(self, notation: ScoreFormat, tags: list[str]) -> dict:
        collection = self.collection or ('compact' if notation == 'transcoda' else 'full')
        if not tags and not self.writable:
            tags = [tag for tag in (self.style, 'Transcoda' if notation == 'transcoda' else 'Humdrum') if tag]
        return {'id': self.id, 'title': self.title, 'composer': self.composer, 'style': self.style,
                'writable': self.writable, 'format': notation, 'collection': collection,
                'folders': self.folders, 'tags': tags}

    def detail(self) -> dict:
        try:
            if self.writable and self.path.with_name('history.sqlite3').is_file():
                with history.score_database(self.path.parent, create=False) as db:
                    data = self.version_data(db)
            else:
                with self.path.open('rb') as score:
                    data = score.read(MAX_SCORE_BYTES + 1)
        except FileNotFoundError as exc:
            raise HTTPException(404, 'Score not found.') from exc
        return self.describe(data)

    def version_data(self, db):
        head = history.latest(db, self.id)
        if head:
            digest = json.loads(head['snapshot'])['0']['text']
            return history.read_text(db, digest).encode('utf-8')
        with self.path.open('rb') as score:
            return score.read(MAX_SCORE_BYTES + 1)

    def describe(self, data):
        if len(data) > MAX_SCORE_BYTES:
            raise HTTPException(413, 'Score text exceeds 4 MiB.')
        try:
            text = data.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise HTTPException(422, 'Score text must be UTF-8.') from exc
        notation, tags = score_header(text.splitlines())
        if not notation:
            raise HTTPException(422, 'Expected a Humdrum **kern or Transcoda score.')
        return {**self.summary(notation, tags), 'text': text, 'revision': hashlib.sha256(data).hexdigest()}


def library_scores(path: Path, prefix: str, collection: Collection | None):
    catalog = catalog_sources() if collection else {}
    for file in path.rglob('*'):
        if file.suffix.lower() not in SCORE_EXTENSIONS or file.is_symlink() or not file.is_file():
            continue
        relative = file.relative_to(path)
        style, composer = ('', '')
        if len(relative.parts) >= 3:
            style, composer = relative.parts[:2]
        elif len(relative.parts) == 2:
            composer = relative.parts[0]
        identity = hashlib.sha256(relative.as_posix().encode('utf-8')).hexdigest()
        sources = catalog.get(relative.as_posix(), ())
        yield Score(prefix + identity, file.stem, composer, style, False, file, collection, relative.parts[:-1], sources)


def managed_score(key: str, owner: str) -> Score:
    if not re.fullmatch(r'[0-9a-f]{32}', key):
        raise HTTPException(404, 'Score not found.')
    directory = MANAGED / key
    try:
        labels = json.loads((directory / 'metadata.json').read_text(encoding='utf-8'))
    except FileNotFoundError as exc:
        raise HTTPException(404, 'Score not found.') from exc
    if labels.get('owner') != owner:
        raise HTTPException(404, 'Score not found.')
    folders = tuple(label for label in (labels['style'], labels['composer']) if label)
    sources = tuple(tuple(source) for source in labels.get('sources', []))
    return Score(key, labels['title'], labels['composer'], labels['style'], True,
                 directory / 'score.krn', 'my', folders, sources)


def read_only_scores():
    yield from library_scores(SAMPLES, 'sample-', None)
    if LIBRARY:
        yield from library_scores(LIBRARY, 'library-', 'full')
    if COMPACT and COMPACT != LIBRARY:
        yield from library_scores(COMPACT, 'compact-', 'compact')


def find_score(key: str, owner: str) -> Score:
    if key.startswith(('sample-', 'library-', 'compact-')):
        for score in read_only_scores():
            if score.id == key:
                return score
        raise HTTPException(404, 'Score not found.')
    return managed_score(key, owner)


def export_omr_score(key: str, labels: dict, text: str, owner: str):
    score = NewScore(**labels, text=text)
    with managed_score_lock(key):
        if (MANAGED / key).is_dir():
            return managed_score(key, owner).detail()
        if (MANAGED / '.deleted' / key).exists():
            key = uuid4().hex
        return write_managed_score(key, score, owner)


accounts = Accounts(DATA / 'accounts')
omr = OmrJobs(DATA / 'omr', lambda text: ScoreContent(text=text).text, export_omr_score, accounts.owner,
              accounts.agent_context_window)
inspire = InspireJobs()
annotations = AnnotationStore(DATA)


@asynccontextmanager
async def lifespan(app: FastAPI):
    accounts.start()
    annotations.prepare()
    omr.start()
    try:
        yield
    finally:
        await omr.chat.close()
        await omr.close()


app = FastAPI(title='NotaDance', lifespan=lifespan)
app.include_router(accounts.router)
app.include_router(omr.router)


@app.middleware('http')
async def account_api_requests(request: Request, call_next):
    path = request.url.path
    if path in {'/vhv', '/vhv/'} or (path.startswith('/vhv/') and path.endswith('.html')):
        try:
            await run_in_threadpool(accounts.require, request)
        except HTTPException:
            return RedirectResponse('/', status_code=303, headers={'Cache-Control': 'private, no-store'})
        response = await call_next(request)
        response.headers['Cache-Control'] = 'private, no-store'
        return response
    if not path.startswith('/api/'):
        return await call_next(request)
    if (request.method, path.rstrip('/')) not in PUBLIC_API_ROUTES:
        try:
            await run_in_threadpool(accounts.owner, request)
        except HTTPException as error:
            return JSONResponse({'detail': error.detail}, status_code=error.status_code,
                                headers={'Cache-Control': 'private, no-store'})
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        origin = request.headers.get('origin')
        fetch_site = request.headers.get('sec-fetch-site')
        expected_origin = f'{request.url.scheme}://{request.url.netloc}'
        # Browsers determine this header before a proxy can rewrite the URL.
        if fetch_site in {'cross-site', 'same-site'} or (
            origin and origin != expected_origin and fetch_site != 'same-origin'
        ):
            return JSONResponse({'detail': 'Open NotaDance to make this change.'}, status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@app.exception_handler(RequestValidationError)
async def account_validation_error(request: Request, error: RequestValidationError):
    if request.url.path in {'/api/account/register', '/api/account/login'}:
        errors = [{'loc': item['loc'], 'msg': item['msg'], 'type': item['type']} for item in error.errors()]
        return JSONResponse({'detail': errors}, status_code=422)
    return await request_validation_exception_handler(request, error)


@app.get('/api/health')
def health():
    return {'status': 'ok'}


@app.get('/api/scores')
def list_scores(request: Request):
    return library_metadata(accounts.owner(request))


def library_metadata(owner):
    scores = list(read_only_scores())
    if owner is not None and MANAGED.is_dir():
        for path in MANAGED.iterdir():
            if path.is_dir() and re.fullmatch(r'[0-9a-f]{32}', path.name):
                try:
                    scores.append(managed_score(path.name, owner))
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
    summaries = []
    for score in scores:
        try:
            if score.path.stat().st_size > MAX_SCORE_BYTES:
                continue
            if score.writable:
                summaries.append({key: value for key, value in score.detail().items() if key not in ('text', 'revision')})
                continue
            with score.path.open(encoding='utf-8') as handle:
                notation, tags = score_header(handle)
        except (FileNotFoundError, UnicodeError):
            continue
        except HTTPException as exc:
            if exc.status_code in (404, 413, 422):
                continue
            raise
        if notation:
            summaries.append(score.summary(notation, tags))
    return sorted(summaries, key=lambda item: (item['style'].casefold(), item['composer'].casefold(),
                                               item['title'].casefold(), item['id']))


@app.get('/api/library')
def list_library_works(request: Request):
    return catalog_works(library_metadata(accounts.owner(request)))


@app.get('/api/library/coverage')
def library_coverage():
    return format_coverage(catalog_works(library_metadata(None)))


@app.get('/api/scores/{key}')
def get_score(key: str, request: Request):
    return find_score(key, accounts.owner(request)).detail()


def managed_score_lock(key):
    return FileLock(str(MANAGED / '.locks' / (key + '.lock')))


@app.delete('/api/scores/{key}', status_code=204)
def delete_score(key: str, request: Request):
    owner = accounts.owner(request)
    score = find_score(key, owner)
    if not score.writable:
        raise HTTPException(403, 'Only scores in My Library can be deleted.')
    with managed_score_lock(key):
        directory = managed_score(key, owner).path.parent
        deleted = MANAGED / '.deleted'
        deleted.mkdir(exist_ok=True)
        with omr.database() as db:
            db.execute('UPDATE jobs SET library_id=NULL WHERE owner=? AND library_id=?', (owner, key))
            directory.rename(deleted / key)
    return Response(status_code=204)


def annotation_score(key, request):
    owner = accounts.owner(request)
    score = find_score(key, owner)
    return owner, score


def annotation_lock(score):
    return managed_score_lock(score.id) if score.writable else nullcontext()


def annotation_revision(score, revision):
    detail = score.detail()
    if detail['revision'] != revision:
        raise HTTPException(409, 'The score version has changed. Reload it before editing its annotations.')
    return detail


@app.get('/api/scores/{key}/annotations')
def score_annotations(key: str, request: Request):
    owner, score = annotation_score(key, request)
    detail = score.detail()
    index = score_index(detail['text'])
    digest, revision, groups = annotations.fetch((owner, key, detail['revision']))
    if digest and index['digest'] != digest:
        raise HTTPException(409, 'The engraving source changed. Reopen the matching score version.')
    targets = {target: {name: value for name, value in data.items() if name in (
        'page', 'kind', 'measure', 'measure_label', 'staff', 'voice', 'beat', 'staves',
    )} for target, data in index['targets'].items()}
    return {'score_revision': detail['revision'], 'kern_sha256': index['digest'],
            'revision': revision, 'groups': groups, 'targets': targets, 'measures': index['measures'],
            'page_count': index['page_count']}


@app.put('/api/scores/{key}/annotations')
def save_score_annotations(key: str, update: AnnotationWrite, request: Request):
    owner, score = annotation_score(key, request)
    with annotation_lock(score):
        detail = annotation_revision(score, update.score_revision)
        index = score_index(detail['text'])
        if update.kern_sha256 != index['digest']:
            raise HTTPException(409, 'These annotations refer to a different engraving source.')
        validate_groups(update.groups, index)
        revision, groups = annotations.save((owner, key, update.score_revision), index['digest'], update.revision,
                                            [group.record() for group in update.groups])
    return {'revision': revision, 'groups': groups}


@app.post('/api/scores/{key}/annotations/migrate')
def migrate_score_annotations(key: str, migration: AnnotationMigration, request: Request):
    owner, score = annotation_score(key, request)
    if not score.writable or migration.previous == migration.score_revision:
        return {'skipped': []}
    with annotation_lock(score):
        detail = annotation_revision(score, migration.score_revision)
        digest, _, groups = annotations.fetch((owner, key, migration.previous))
        if not groups:
            return {'skipped': []}
        with history.score_database(score.path.parent, create=False) as db:
            row = db.execute('SELECT 1 FROM history_kern WHERE digest=?', (migration.previous,)).fetchone()
            if not row:
                return {'skipped': [group['id'] for group in groups]}
            previous = history.read_text(db, migration.previous)
        old, new = score_index(previous), score_index(detail['text'])
        migrated, skipped = migrate_groups(groups, old, new) if old['digest'] == digest else (
            [], [group['id'] for group in groups])
        result = annotations.migrate((owner, key, detail['revision']), new['digest'], migrated)
    return {**result, 'skipped': [*skipped, *result['skipped']]}


class AnnotationRun(ProposalRequest):
    thread: str


@app.post('/api/scores/{key}/annotations/assist', status_code=202)
async def suggest_score_annotations(key: str, proposal: AnnotationRun, request: Request):
    def prepare():
        owner, score = annotation_score(key, request)
        detail = annotation_revision(score, proposal.score_revision)
        index = score_index(detail['text'])
        _, revision, groups = annotations.fetch((owner, key, detail['revision']))
        scope = assistant_scope(proposal, index, groups)
        return Context(owner, 'score', key, score.title), index, scope, revision, groups

    context, index, scope, revision, saved_groups = await run_in_threadpool(prepare)
    page = f'Page {proposal.start_page}' if proposal.start_page == proposal.end_page else (
        f'Pages {proposal.start_page}–{proposal.end_page}')
    question = f'{page} · Generate annotations'
    if proposal.instructions:
        question += '\n' + proposal.instructions

    async def execute(history, emit):
        scoped = proposal.model_copy(update={'previous': [entry.content[:4000] for entry in history[-4:]]})
        async for result in propose(scoped, index, scope, emit):
            if 'progress' in result:
                emit('progress', message=result['progress'])
                continue
            proposed = result['groups']
            pages = {group['page'] for group in proposed if chord_entries(group)}
            saved = {group['id']: group for group in saved_groups}
            merged = group_chords_by_page([*saved_groups, *proposed], index['targets'], pages,
                                          preferred={group['id'] for group in proposed})
            removed = sorted(saved.keys() - {group['id'] for group in merged})
            proposed = [group for group in merged if saved.get(group['id']) != group]
            document = AnnotationWrite(score_revision=proposal.score_revision, kern_sha256=index['digest'],
                                       revision=revision, groups=merged)
            validate_groups(document.groups, index)
            message = '\n'.join([f"{len(proposed)} groups proposed.", *result['notes'], *result['rejected']])
            artifact = {**result, 'groups': proposed, 'remove_group_ids': removed, 'atomic': bool(removed), 'id': uuid4().hex,
                        'score_revision': proposal.score_revision, 'layer_revision': revision} if proposed or removed else None
            return message, artifact
        raise HTTPException(502, 'MuseAgent did not complete the annotation request.')

    return omr.chat.submit(context, proposal.thread, 'annotate', question, execute)


def local_score(key):
    return re.fullmatch(r'local-(?:[0-9a-f]{64}|[0-9a-f-]{36})', key) is not None


def reader_chat_context(key, request, kern=None, *, include_text=False, local_title=None):
    owner = accounts.owner(request)
    read_only = request.query_params.get('view') == 'melody'
    if local_score(key):
        return Context(owner, 'score', key, local_title or 'Local score', kern=kern, read_only=read_only,
                       inspire_available=bool(inspire_configuration()))
    score = find_score(key, owner)
    groups = None
    layer_revision = None
    saved_kern = None
    saved_groups = None
    revision = None
    if include_text:
        detail = score.detail()
        revision = detail['revision']
        saved_kern = detail['text']
        if kern is None:
            kern = detail['text']
        digest, saved_revision, saved_groups = annotations.fetch((owner, key, revision))
        layer_revision = saved_revision
        if kern == detail['text']:
            groups = saved_groups
        elif digest:
            source = kern.removeprefix('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
            if not source.endswith('\n'):
                source += '\n'
            if hashlib.sha256(source.encode()).hexdigest() == digest:
                groups = saved_groups
    return Context(owner, 'score', key, score.title, kern=kern, revision=revision, read_only=read_only,
                   inspire_available=bool(inspire_configuration()), annotations=groups, annotation_revision=layer_revision,
                   saved_kern=saved_kern, saved_annotations=saved_groups)


@app.get('/api/scores/{key}/chat')
def reader_chat_state(key: str, request: Request, thread: str | None = None, local_title: Title | None = None):
    return omr.chat.state(reader_chat_context(key, request, local_title=local_title), thread)


def workspace_chat_context(workspace, request):
    owner = accounts.owner(request)
    if workspace == 'library':
        return Context(owner, 'library', title='Library', catalog=lambda: catalog_works(library_metadata(owner)))
    if workspace not in {'general', 'home', 'account', 'omr', 'reader', 'melody'}:
        raise HTTPException(404, 'Workspace not found.')
    return Context(owner, 'general')


@app.get('/api/assistant/{workspace}')
def workspace_chat_state(workspace: str, request: Request, thread: str | None = None):
    return omr.chat.state(workspace_chat_context(workspace, request), thread)


@app.post('/api/assistant/{workspace}', status_code=202)
async def workspace_chat(workspace: str, conversation: ChatRequest, request: Request):
    if conversation.kern is not None:
        raise HTTPException(422, 'Open the score in Reader to ask about its Kern.')
    context = await run_in_threadpool(workspace_chat_context, workspace, request)
    return await omr.chat.send(context, conversation)


@app.post('/api/scores/{key}/chat', status_code=202)
async def reader_chat(key: str, conversation: ChatRequest, request: Request):
    context = await run_in_threadpool(reader_chat_context, key, request, conversation.kern, include_text=True)
    return await omr.chat.send(context, conversation)


@app.post('/api/scores/{key}/chat/suggestion', status_code=204)
def reader_chat_decide(key: str, decision: ReviewDecision, request: Request):
    omr.chat.dismiss(reader_chat_context(key, request), decision)
    return Response(status_code=204)


@app.get('/api/agent/threads')
def list_agent_conversations(request: Request):
    owner = accounts.owner(request)
    threads = omr.chat.store.list_threads(owner)
    shared_ids = {item['resource'] for item in threads if item['scope'] == 'score' and
                  item['resource'].startswith(('sample-', 'library-', 'compact-'))}
    shared = {score.id: score.title for score in read_only_scores() if score.id in shared_ids} if shared_ids else {}
    return [agent_thread_summary(item, owner, shared) for item in threads]


def agent_thread_summary(thread, owner, shared=None):
    key = thread['resource']
    scope = thread['scope']
    if scope == 'general':
        return thread_summary(thread, 'Home')
    if scope == 'library':
        return thread_summary(thread, 'Library')
    try:
        if scope == 'omr':
            return thread_summary(thread, omr.project_title(key, owner))
        if local_score(key):
            return thread_summary(thread, thread['local_title'] or 'Local score')
        if shared is not None and key.startswith(('sample-', 'library-', 'compact-')):
            if key not in shared:
                return thread_summary(thread, 'Unavailable score', context_available=False)
            return thread_summary(thread, shared[key])
        return thread_summary(thread, find_score(key, owner).title)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        if scope == 'score' and re.fullmatch(r'[0-9a-f]{32}', key):
            try:
                labels = json.loads((MANAGED / '.deleted' / key / 'metadata.json').read_text(encoding='utf-8'))
                if labels['owner'] == owner:
                    return thread_summary(thread, labels['title'], context_available=False)
            except FileNotFoundError:
                pass
        label = 'Unavailable project' if scope == 'omr' else 'Unavailable score'
        return thread_summary(thread, label, context_available=False)


@app.post('/api/agent/threads', status_code=201)
def create_agent_conversation(conversation: NewConversation, request: Request):
    if conversation.scope in ('general', 'library'):
        if conversation.resource:
            raise HTTPException(422, 'This conversation type does not take a linked resource.')
        context = workspace_chat_context(conversation.scope, request)
    elif conversation.scope == 'score':
        context = reader_chat_context(conversation.resource, request)
    else:
        context = omr.project_context(conversation.resource, request)
    return omr.chat.create(context, conversation.title, conversation.local_title if local_score(context.resource) else None)


@app.get('/api/agent/threads/{thread}')
def agent_conversation_history(thread: str, request: Request):
    owner = accounts.owner(request)
    with omr.database() as db:
        item = omr.chat.store.thread(db, owner, thread)
    state = omr.chat.store.state(owner, thread, item['scope'], item['resource'], item['context_page'] or 0)
    return {**agent_thread_summary(item, owner), 'messages': state['messages'], 'available': False}


@app.patch('/api/agent/threads/{thread}')
def rename_agent_conversation(thread: str, title: ConversationTitle, request: Request):
    owner = accounts.owner(request)
    return agent_thread_summary(omr.chat.store.rename(owner, thread, title.title), owner)


@app.delete('/api/agent/threads/{thread}', status_code=204)
def delete_agent_conversation(thread: str, request: Request):
    omr.chat.store.delete(accounts.owner(request), thread)
    return Response(status_code=204)


@app.get('/api/agent/runs/{run}/events')
def agent_events(run: str, request: Request, after: int = 0):
    header = request.headers.get('last-event-id', '')
    cursor = int(header) if re.fullmatch(r'[0-9]{1,18}', header) else 0
    return omr.chat.stream(accounts.owner(request), run, max(0, min(after, 2**63 - 1), cursor))


@app.post('/api/agent/runs/{run}/cancel', status_code=204)
async def cancel_agent_run(run: str, request: Request):
    omr.chat.cancel(accounts.owner(request), run)
    return Response(status_code=204)


def declared_sources(text: str) -> tuple[tuple[str, str], ...]:
    candidates = []
    for line in text.splitlines():
        line = line.lstrip('\ufeff')
        if line.startswith('!!!XDK:'):
            fields = line.split(':', 1)[1].split('|', 2)
            if len(fields) == 3:
                candidates.append((fields[0].strip(), fields[1].strip()))
        elif line.strip() and not line.startswith('!'):
            break
    if not candidates:
        return ()
    verified = set().union(*catalog_sources().values())
    return tuple(sorted(set(candidates) & verified))


def score_recordings(score):
    sources = score.sources or declared_sources(score.detail()['text'])
    return [*saved_performances(score), *recordings_for(sources)]


def find_recording(key: str, recording_id: str, owner: str):
    score = find_score(key, owner)
    for recording in score_recordings(score):
        if recording.id == recording_id:
            return score, recording
    raise HTTPException(404, 'Recording not found for this score.')


@app.get('/api/scores/{key}/recordings')
def list_recordings(key: str, request: Request):
    owner = accounts.owner(request)
    score = find_score(key, owner)
    revision = score.detail()['revision'] if score.writable else None
    summaries = []
    for recording in score_recordings(score):
        summary = recording.summary()
        if recording.dataset == 'INSPIRE' and saved_alignment(recording, revision, read=False):
            summary.update(aligned=True, alignmentKind='note')
        summaries.append(summary)
    return summaries


@app.get('/api/scores/{key}/recordings/{recording_id}/midi')
def performance_midi(key: str, recording_id: str, request: Request):
    _, recording = find_recording(key, recording_id, accounts.owner(request))
    return FileResponse(recording.midi, media_type='audio/midi')


@app.get('/api/scores/{key}/recordings/{recording_id}/alignment')
def performance_alignment(key: str, recording_id: str, request: Request):
    from .recording_alignment import build_alignment

    owner = accounts.owner(request)
    score, recording = find_recording(key, recording_id, owner)
    if recording.dataset == 'INSPIRE':
        alignment = saved_alignment(recording, score.detail()['revision'])
        if alignment is not None:
            return alignment
    if not recording.aligned:
        raise HTTPException(404, 'Synchronized score playback is unavailable for this recording.')
    try:
        return build_alignment(recording.score_midi, recording.midi, recording.performance_alignment,
                               recording.score_alignment)
    except (ValueError, OSError, KeyError, EOFError) as exc:
        raise HTTPException(422, 'Could not read the score alignment for this recording.') from exc


@app.post('/api/scores', status_code=201)
def create_score(score: NewScore, request: Request):
    return write_managed_score(uuid4().hex, score, accounts.owner(request))


def write_managed_score(key: str, score: NewScore, owner: str, performance=None):
    source = find_score(score.source_id, owner) if score.source_id else None
    source_detail = source.detail() if source else None
    if score.source_revision and (not source_detail or score.source_revision != source_detail['revision']):
        raise HTTPException(409, 'The source score changed after the proposal was generated. Reopen it in Reader.')
    MANAGED.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=MANAGED, prefix='.new-'))
    try:
        labels = score.model_dump(exclude={'text', 'source_id', 'source_revision', 'base', 'action'})
        labels['owner'] = owner
        labels['sources'] = source.sources if source and source.sources else declared_sources(score.text)
        (directory / 'metadata.json').write_text(json.dumps(labels, ensure_ascii=False), encoding='utf-8')
        base = source_detail['text'] if source_detail else score.base
        (directory / 'score.krn').write_bytes(score.text.encode('utf-8'))
        with history.score_database(directory) as db:
            db.execute('BEGIN IMMEDIATE')
            if base is not None:
                history.append(db, key, 'initial', {0: {'text': base}})
            if score.base is not None:
                history.append(db, key, 'before', {0: {'text': score.base}}, only_if_changed=True)
            history.append(db, key, score.action, {0: {'text': score.text}})
        if performance:
            attach_performance(directory, *performance)
        directory.rename(MANAGED / key)
    finally:
        if directory.exists():
            shutil.rmtree(directory)
    return managed_score(key, owner).detail()


def attach_performance(score_directory, key, source):
    performances = score_directory / 'performances'
    performances.mkdir(exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix='.new-', dir=performances))
    try:
        for file in source.iterdir():
            shutil.copyfile(file, temporary / file.name)
        temporary.rename(performances / key)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


class InspireRequest(NewScore):
    revision: Revision | None = None
    model: Literal['published', 'v1'] = 'published'
    agent_thread: str | None = None


@app.post('/api/scores/{key}/inspire', status_code=202)
async def start_inspire(key: str, request: Request, snapshot: InspireRequest):
    owner = accounts.owner(request)
    source = None if local_score(key) else await run_in_threadpool(find_score, key, owner)
    if source:
        current = await run_in_threadpool(source.detail)
        if snapshot.revision != current['revision']:
            raise HTTPException(409, 'The score changed after it was opened. Reload it before synthesizing.')
    copy = NewScore(title=source.title if source else snapshot.title, composer=source.composer if source else snapshot.composer,
                    style=source.style if source else snapshot.style, text=snapshot.text, source_id=source.id if source else None)
    revision = hashlib.sha256(snapshot.text.encode()).hexdigest()

    def save(render_id, directory):
        if source and source.writable:
            with managed_score_lock(source.id):
                if source.detail()['revision'] == revision:
                    attach_performance(source.path.parent, render_id, directory)
                    return source.id
        return write_managed_score(uuid4().hex, copy, owner, (render_id, directory))['id']

    def enqueue():
        return inspire.start(owner, snapshot.text, save, model=snapshot.model,
                             labels=copy.model_dump(include={'title', 'composer', 'style'}))

    if not snapshot.agent_thread:
        return await run_in_threadpool(enqueue)

    async def synthesize(history, emit):
        job = await start_mcp_job('inspire', enqueue, emit)
        last = None
        while True:
            result = await asyncio.to_thread(inspire.status, job, owner)
            if result['status'] == 'ready':
                score_id = result['score_id']
                return ('The INSPIRE performance is saved in My Library. '
                        f'[Open score and choose the recording](notadance-link://score?id={score_id})'), None
            if result['status'] == 'failed':
                raise HTTPException(502, result['error'])
            if result['status'] != last:
                emit('progress', message='Rendering with INSPIRE…' if result['status'] == 'running' else 'INSPIRE queued…')
                last = result['status']
            await asyncio.sleep(1)

    context = Context(owner, 'score', key, copy.title)
    return omr.chat.submit(context, snapshot.agent_thread, 'synthesize', 'Synthesize with INSPIRE',
                           synthesize, require_model=False)


@app.get('/api/inspire/{key}')
def inspire_status(key: str, request: Request):
    return inspire.status(key, accounts.owner(request))


@app.put('/api/scores/{key}')
def save_score(key: str, updated: UpdatedScore, request: Request):
    owner = accounts.owner(request)
    score = find_score(key, owner)
    if not score.writable:
        raise HTTPException(403, 'Save a copy of this score before editing its stored version.')
    with managed_score_lock(key):
        return save_score_version(managed_score(key, owner), updated)


def save_score_version(score, updated):
    key = score.id
    with history.score_database(score.path.parent) as db:
        db.execute('BEGIN IMMEDIATE')
        current = score.describe(score.version_data(db))
        if updated.revision != current['revision']:
            raise HTTPException(409, 'This score changed after it was opened. Reload it before saving.')
        if not history.latest(db, key):
            history.append(db, key, 'initial', {0: {'text': current['text']}})
        if updated.base is not None:
            history.append(db, key, 'before', {0: {'text': updated.base}}, only_if_changed=True)
        history.append(db, key, updated.action, {0: {'text': updated.text}})
        return score.describe(updated.text.encode())


@app.get('/api/scores/{key}/history')
def score_history(key: str, request: Request):
    score = find_score(key, accounts.owner(request))
    if not score.writable:
        return {'versions': []}
    with managed_score_lock(key), history.score_database(managed_score(key, accounts.owner(request)).path.parent) as db:
        if not history.latest(db, key):
            db.execute('BEGIN IMMEDIATE')
            if not history.latest(db, key):
                history.append(db, key, 'initial', {0: {'text': score.describe(score.version_data(db))['text']}})
        return {'versions': history.timeline(db, key)}


@app.get('/api/scores/{key}/history/compare')
def compare_score_history(key: str, request: Request, base: int, target: int):
    score = find_score(key, accounts.owner(request))
    if not score.writable or not score.path.with_name('history.sqlite3').is_file():
        raise HTTPException(404, 'Version not found.')
    with history.score_database(score.path.parent, create=False) as db:
        return history.compare(db, key, base, target, 0)


@app.post('/api/scores/{key}/history/restore')
def restore_score_history(key: str, restore: history.RestoreVersion, request: Request):
    score = find_score(key, accounts.owner(request))
    if not score.writable:
        raise HTTPException(403, 'Save a private copy before restoring a version.')
    with managed_score_lock(key), history.score_database(managed_score(key, accounts.owner(request)).path.parent) as db:
        db.execute('BEGIN IMMEDIATE')
        snapshot = history.restore_snapshot(db, key, restore)
        parts = history.snapshot_parts(db, snapshot)
        history.append(db, key, 'restore', parts, restored_from=restore.version)
        return score.describe(parts['0']['text'].encode())


@app.get('/vhv', include_in_schema=False)
def vhv_redirect():
    return RedirectResponse('vhv/')


if VHV.is_dir():
    app.mount('/vhv', StaticFiles(directory=VHV, html=True), name='vhv')
else:
    @app.get('/vhv/', include_in_schema=False)
    def vhv_missing():
        raise HTTPException(503, 'Build VHV before opening the editor.')

@app.get('/agent', include_in_schema=False)
@app.get('/agent/{thread_id}', include_in_schema=False)
@app.get('/library', include_in_schema=False)
@app.get('/account', include_in_schema=False)
@app.get('/settings', include_in_schema=False)
@app.get('/omr', include_in_schema=False)
@app.get('/melody', include_in_schema=False)
@app.get('/reader', include_in_schema=False)
@app.get('/index.html', include_in_schema=False)
@app.get('/', include_in_schema=False)
def web_app():
    index = WEB / 'index.html'
    if not index.is_file():
        raise HTTPException(503, 'Build the Vue app before opening the library.')
    return FileResponse(index, headers={'Cache-Control': 'no-store'})


@app.get('/omr/{task_id}', include_in_schema=False)
@app.get('/reader/{task_id}', include_in_schema=False)
@app.get('/melody/{task_id}', include_in_schema=False)
def score_workspace(task_id: str):
    return web_app()


if WEB.is_dir():
    app.mount('/', StaticFiles(directory=WEB, html=True), name='web')
