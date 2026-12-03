import hashlib
import json
import os
import re
import shutil
import tempfile
from contextlib import asynccontextmanager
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
from .omr import OmrJobs
from .omr_assistant import available as assistant_available
from .omr_chat import ChatRequest, Context, ReviewDecision, domain_key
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
        try:
            data = value.encode('utf-8')
        except UnicodeEncodeError as exc:
            raise ValueError('Use valid UTF-8 score text.') from exc
        if len(data) > MAX_SCORE_BYTES:
            raise ValueError('Score text exceeds 4 MiB.')
        if '\x00' in value or not score_header(value.splitlines())[0]:
            raise ValueError('Expected a Humdrum **kern header or Transcoda clef row.')
        return value


class NewScore(ScoreContent):
    title: Title
    composer: Label = ''
    style: Label = ''
    source_id: Annotated[str, StringConstraints(max_length=80)] | None = None


class UpdatedScore(ScoreContent):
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
            with self.path.open('rb') as score:
                data = score.read(MAX_SCORE_BYTES + 1)
        except FileNotFoundError as exc:
            raise HTTPException(404, 'Score not found.') from exc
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
    if (MANAGED / key).is_dir():
        return managed_score(key, owner).detail()
    return write_managed_score(key, score, owner)


accounts = Accounts(DATA / 'accounts')
omr = OmrJobs(DATA / 'omr', lambda text: ScoreContent(text=text).text, export_omr_score, accounts.owner)


@asynccontextmanager
async def lifespan(app: FastAPI):
    accounts.start()
    omr.start()
    try:
        yield
    finally:
        omr.close()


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
    scores = list(read_only_scores())
    owner = accounts.owner(request)
    if MANAGED.is_dir():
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
            with score.path.open(encoding='utf-8') as source:
                notation, tags = score_header(source)
        except (FileNotFoundError, UnicodeError):
            continue
        if notation:
            summaries.append(score.summary(notation, tags))
    return sorted(summaries, key=lambda item: (item['style'].casefold(), item['composer'].casefold(),
                                               item['title'].casefold(), item['id']))


@app.get('/api/scores/{key}')
def get_score(key: str, request: Request):
    return find_score(key, accounts.owner(request)).detail()


def reader_chat_context(key, request, kern=None):
    owner = accounts.owner(request)
    if not re.fullmatch(r'local-(?:[0-9a-f]{64}|[0-9a-f-]{36})', key):
        find_score(key, owner)
    return Context(owner, 'reader:' + key, 0, kern)


@app.get('/api/scores/{key}/chat')
def reader_chat_state(key: str, request: Request):
    context = reader_chat_context(key, request)
    settings = {'available': assistant_available(), 'domain_key': domain_key()}
    return {**settings, **(omr.chat.state(context) if settings['available'] else {})}


@app.post('/api/scores/{key}/chat')
async def reader_chat(key: str, conversation: ChatRequest, request: Request):
    context = await run_in_threadpool(reader_chat_context, key, request, conversation.kern)
    if not assistant_available():
        raise HTTPException(503, 'The score assistant has no model configured.')
    if conversation.automatic:
        raise HTTPException(422, 'Enter a question about this score.')
    return await omr.chat.handle(conversation, context)


@app.post('/api/scores/{key}/chat/suggestion', status_code=204)
def reader_chat_decide(key: str, decision: ReviewDecision, request: Request):
    omr.chat.store.clear_suggestion(reader_chat_context(key, request), decision.id)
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


def score_recordings(key: str, owner: str):
    score = find_score(key, owner)
    sources = score.sources or declared_sources(score.detail()['text'])
    return recordings_for(sources)


def find_recording(key: str, recording_id: str, owner: str):
    for recording in score_recordings(key, owner):
        if recording.id == recording_id:
            return recording
    raise HTTPException(404, 'Recording not found for this score.')


@app.get('/api/scores/{key}/recordings')
def list_recordings(key: str, request: Request):
    return [recording.summary() for recording in score_recordings(key, accounts.owner(request))]


@app.get('/api/scores/{key}/recordings/{recording_id}/midi')
def performance_midi(key: str, recording_id: str, request: Request):
    recording = find_recording(key, recording_id, accounts.owner(request))
    return FileResponse(recording.midi, media_type='audio/midi')


@app.get('/api/scores/{key}/recordings/{recording_id}/alignment')
def performance_alignment(key: str, recording_id: str, request: Request):
    from .recording_alignment import build_alignment

    recording = find_recording(key, recording_id, accounts.owner(request))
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


def write_managed_score(key: str, score: NewScore, owner: str):
    source = find_score(score.source_id, owner) if score.source_id else None
    MANAGED.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=MANAGED, prefix='.new-'))
    try:
        labels = score.model_dump(exclude={'text', 'source_id'})
        labels['owner'] = owner
        labels['sources'] = source.sources if source and source.sources else declared_sources(score.text)
        (directory / 'metadata.json').write_text(json.dumps(labels, ensure_ascii=False), encoding='utf-8')
        (directory / 'score.krn').write_bytes(score.text.encode('utf-8'))
        directory.rename(MANAGED / key)
    finally:
        if directory.exists():
            shutil.rmtree(directory)
    return managed_score(key, owner).detail()


@app.put('/api/scores/{key}')
def save_score(key: str, updated: UpdatedScore, request: Request):
    score = find_score(key, accounts.owner(request))
    if not score.writable:
        raise HTTPException(403, 'Save a copy of this score before editing its stored version.')
    with FileLock(str(score.path.with_suffix('.lock'))):
        if updated.revision != score.detail()['revision']:
            raise HTTPException(409, 'This score changed after it was opened. Reload it before saving.')
        temporary = score.path.with_suffix('.tmp')
        try:
            temporary.write_bytes(updated.text.encode('utf-8'))
            temporary.replace(score.path)
        finally:
            temporary.unlink(missing_ok=True)
        return score.detail()


@app.get('/vhv', include_in_schema=False)
def vhv_redirect():
    return RedirectResponse('vhv/')


if VHV.is_dir():
    app.mount('/vhv', StaticFiles(directory=VHV, html=True), name='vhv')
else:
    @app.get('/vhv/', include_in_schema=False)
    def vhv_missing():
        raise HTTPException(503, 'Build VHV before opening the editor.')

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
@app.get('/melody/{task_id}', include_in_schema=False)
def score_workspace(task_id: str):
    return web_app()


if WEB.is_dir():
    app.mount('/', StaticFiles(directory=WEB, html=True), name='web')
