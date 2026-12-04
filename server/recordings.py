import csv
import hashlib
import math
import os
from collections import defaultdict
from dataclasses import dataclass
from functools import cache, lru_cache
from pathlib import Path
from threading import Lock


LOCAL_OUTPUTS = Path(__file__).resolve().parents[2] / 'transcoda' / 'outputs'
EPR = Path.home() / 'EPR' / 'PianistTransformer'


def configured_path(name: str, default: Path) -> Path | None:
    value = os.environ.get(name, str(default))
    return Path(value).expanduser().resolve() if value else None


CATALOG = configured_path('SCOREVIEWER_CATALOG', LOCAL_OUTPUTS / 'piano-kern-library' / 'catalog.csv')
PIANOCORE = configured_path('SCOREVIEWER_PIANOCORE_DIR', EPR / 'backup' / 'PianoCoRe')
ASAP = configured_path('SCOREVIEWER_ASAP_DIR', EPR / 'results' / 'pt_rendering_public_recipe_20261124' / 'asap-dataset-master')


def rows(path: Path):
    if path.is_file():
        with path.open(encoding='utf-8-sig', newline='') as handle:
            yield from csv.DictReader(handle)


@cache
def catalog_sources() -> dict[str, tuple[tuple[str, str], ...]]:
    result = defaultdict(set)
    if CATALOG:
        for row in rows(CATALOG):
            result[row['kern']].add((row['dataset'], row['source_relative']))
    return {kern: tuple(sorted(sources)) for kern, sources in result.items()}


def dataset_file(root: Path, value: str, suffixes: set[str]) -> Path | None:
    if not value:
        return None
    path = (root / value).resolve()
    if path.is_relative_to(root) and path.suffix.lower() in suffixes and path.is_file():
        return path
    return None


@dataclass(frozen=True)
class Recording:
    id: str
    label: str
    performer: str
    dataset: str
    source: str
    duration: float | None
    midi: Path
    score_midi: Path | None
    performance_alignment: Path | None
    score_alignment: Path | None
    transcription: bool = False
    duplicate: bool = False
    low_quality: bool = False
    created_at: str | None = None

    def summary(self) -> dict:
        return {'id': self.id, 'label': self.label, 'performer': self.performer, 'dataset': self.dataset,
                'source': self.source, 'duration': self.duration, 'aligned': self.aligned,
                'transcription': self.transcription, 'createdAt': self.created_at,
                'alignmentKind': ('beat' if self.dataset == 'ASAP' else 'note') if self.aligned else None}

    @property
    def aligned(self) -> bool:
        return bool(self.score_midi and self.performance_alignment and (self.dataset != 'ASAP' or self.score_alignment))


def recording_id(dataset: str, path: str) -> str:
    return hashlib.sha256(f'{dataset}:{path}'.encode()).hexdigest()[:24]


def seconds(value: str) -> float | None:
    try:
        duration = float(value)
    except (TypeError, ValueError):
        return None
    return duration if math.isfinite(duration) and duration > 0 else None


PIANOCORE_FIELDS = ('performance_id', 'performance_dataset', 'performer', 'performance_midi_path', 'score_midi_path',
                    'performance_duration', 'raw_alignment_path', 'quality_label', 'is_transcription', 'is_duplicate')
ASAP_FIELDS = ('midi_performance', 'midi_score', 'performance_annotations', 'midi_score_annotations')
INDEX_LOCK = Lock()


@lru_cache(maxsize=2)
def metadata_index(dataset: str, metadata: Path, modified: int):
    index = defaultdict(list)
    if dataset == 'PianoCoRe':
        for row in rows(metadata):
            if row['score_xml_path'] and row['performance_midi_path'] and row['quality_label'] != 'score':
                index[row['score_xml_path']].append(tuple(row[field] for field in PIANOCORE_FIELDS))
    else:
        for row in rows(metadata):
            if row['xml_score'] and row['midi_performance']:
                index[row['xml_score']].append(tuple(row[field] for field in ASAP_FIELDS))
    return index


def indexed_rows(dataset: str, root: Path, relative: str):
    metadata = root / 'metadata.csv'
    try:
        modified = metadata.stat().st_mtime_ns
    except FileNotFoundError:
        return []
    # Serialize the first large CSV read when requests arrive simultaneously.
    with INDEX_LOCK:
        return metadata_index(dataset, metadata, modified).get(relative, [])


def pianocore_recordings(relative: str):
    if not PIANOCORE:
        return
    root = (PIANOCORE / 'raw').resolve()
    for info in indexed_rows('PianoCoRe', PIANOCORE, relative):
        identity, source, performer, midi, score, duration, alignment, quality, transcription, duplicate = info
        path = dataset_file(root, midi, {'.mid', '.midi'})
        if path:
            yield Recording(recording_id('PianoCoRe', midi), performer or identity, performer, 'PianoCoRe',
                            source or 'PianoCoRe', seconds(duration), path, dataset_file(root, score, {'.mid', '.midi'}),
                            dataset_file(root, alignment, {'.npz'}), None, transcription == 'True',
                            duplicate == 'True', quality in ('low quality', 'corrupted'))


def asap_recordings(relative: str):
    if not ASAP:
        return
    for midi, score, performance_annotations, score_annotations in indexed_rows('ASAP', ASAP, relative):
        path = dataset_file(ASAP, midi, {'.mid', '.midi'})
        if path:
            yield Recording(recording_id('ASAP', midi), path.stem, '', 'ASAP', 'ASAP', None, path,
                            dataset_file(ASAP, score, {'.mid', '.midi'}),
                            dataset_file(ASAP, performance_annotations, {'.txt'}),
                            dataset_file(ASAP, score_annotations, {'.txt'}))


def recordings_for(sources: tuple[tuple[str, str], ...]) -> list[Recording]:
    by_id = {}
    for dataset, relative in sources:
        if dataset == 'PianoCoRe':
            recordings = pianocore_recordings(relative)
        elif dataset == 'ASAP':
            recordings = asap_recordings(relative)
        else:
            continue
        by_id.update((recording.id, recording) for recording in recordings)
    return sorted(by_id.values(), key=lambda recording: (
        not recording.aligned, recording.duplicate, recording.low_quality,
        not recording.performer, recording.label.casefold(), recording.id))
