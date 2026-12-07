"""Versioned Reader annotation layers and their Verovio score addresses."""

import json
import re
import sqlite3
import subprocess
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from difflib import SequenceMatcher
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid4, uuid5
from xml.etree import ElementTree as ET

from fastapi import HTTPException
from pydantic import BaseModel, Field, PositiveInt, StringConstraints, model_validator


ROOT = Path(__file__).resolve().parents[1]
TYPE = Literal['fingering', 'warning', 'text', 'melody_trace', 'box']
HAND = Literal['left', 'right', '']
DIGIT = Annotated[int, Field(strict=True, ge=1, le=5)]
DIGEST = Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{64}$')]
ADDRESS = Annotated[str, StringConstraints(pattern=r'^(?:(?:note|chord|rest|mrest)-L[1-9]\d*F[1-9]\d*(?:S[1-9]\d*)?|measure-L[1-9]\d*)$')]
ID = Annotated[str, StringConstraints(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}$')]
COLOR = Annotated[str, StringConstraints(pattern=r'^#[0-9a-fA-F]{6}$')]
DESCRIPTION = Annotated[str, StringConstraints(max_length=2000)]
COLORS = dict(fingering='#2457A7', warning='#C62B37', text='#7546A3', melody_trace='#EBC746', box='#138A8E')
XML_ID = '{http://www.w3.org/XML/1998/namespace}id'
MEI_NS = '{http://www.music-encoding.org/ns/mei}'
MUSIC_FIELDS = ('kind', 'staff', 'voice', 'beat', 'pitch', 'duration')


class AnnotationItem(BaseModel, extra='forbid'):
    target: ADDRESS
    digit: DIGIT | None = None
    hand: HAND = ''
    circle: bool = False
    accidental: Literal['', '♯', '♭', '♮'] = ''
    role: Literal['chord', 'text'] = 'text'
    text: Annotated[str, StringConstraints(max_length=2000)] = ''
    placement: Literal['above', 'below'] = 'above'
    staff: PositiveInt | None = None
    offset: Annotated[str, StringConstraints(pattern=r'^\d{1,8}(?:/[1-9]\d{0,7})?$')] | None = None


class AnnotationGroup(BaseModel, extra='forbid'):
    id: ID
    number: Annotated[int, Field(strict=True, ge=1, le=2**53 - 1)] | None = None
    type: TYPE
    page: PositiveInt
    color: COLOR
    updated_at: datetime | None = None
    source: Literal['manual', 'assistant'] = 'manual'
    description: DESCRIPTION = ''
    items: Annotated[list[AnnotationItem], Field(min_length=1, max_length=2000)]

    @model_validator(mode='after')
    def validate_items(self):
        keys = set()
        for item in self.items:
            allowed = {
                'fingering': {'digit', 'hand'},
                'warning': {'circle', 'accidental'},
                'text': {'role', 'text', 'placement', 'staff', 'offset'},
            }.get(self.type, set())
            if item.model_fields_set - {'target'} - allowed:
                raise ValueError('Use the data columns for this annotation type.')
            if self.type == 'fingering' and item.digit is None:
                raise ValueError('A fingering needs a digit from 1 to 5.')
            if self.type == 'warning' and not (item.circle or item.accidental):
                raise ValueError('A warning needs a circle or accidental.')
            if self.type == 'text' and not item.text.strip():
                raise ValueError('A text annotation needs content.')
            key = (item.target, item.staff, item.offset)
            if key in keys:
                raise ValueError('Use each address once per group.')
            keys.add(key)
        if self.updated_at and self.updated_at.utcoffset() is None:
            raise ValueError('The update time must include a time zone.')
        return self

    def record(self):
        group = self.model_dump(mode='json', exclude={'items'})
        if self.number is None:
            group.pop('number')
        group['items'] = [item.model_dump(mode='json', exclude_unset=True) for item in self.items]
        return group


class AnnotationWrite(BaseModel, extra='forbid'):
    score_revision: DIGEST
    kern_sha256: DIGEST
    revision: Annotated[int, Field(ge=0)]
    groups: Annotated[list[AnnotationGroup], Field(max_length=3000)]

    @model_validator(mode='after')
    def unique_groups(self):
        if len({group.id for group in self.groups}) != len(self.groups):
            raise ValueError('Every annotation group must have a unique ID.')
        if sum(len(group.items) for group in self.groups) > 12000:
            raise ValueError('This annotation layer has too many entries.')
        return self


class AnnotationMigration(BaseModel):
    previous: DIGEST
    score_revision: DIGEST


def annotation_heading_type(group):
    if group['type'] == 'text' and all(item.get('role') == 'chord' for item in group['items']):
        return 'chord'
    return group['type']


def number_annotation_groups(groups):
    separated = []
    for group in groups:
        chords = chord_entries(group)
        if chords and len(chords) < len(group['items']):
            separated.append({**group, 'items': [item for item in group['items'] if item.get('role') != 'chord']})
            separated.append({**group, 'id': uuid5(NAMESPACE_URL, 'notadance:chord:' + group['id']).hex,
                              'number': None, 'items': chords})
        else:
            separated.append(group)

    used = defaultdict(set)
    for group in separated:
        used[annotation_heading_type(group)].add(group.get('number') or 0)
    assigned = defaultdict(set)
    next_number = {kind: max(numbers) + 1 for kind, numbers in used.items()}
    result = []
    for group in separated:
        kind, number = annotation_heading_type(group), group.get('number')
        if not number or number in assigned[kind]:
            number = next_number[kind]
            if number >= 2**53:
                number = 1
                while number in used[kind] or number in assigned[kind]:
                    number += 1
            next_number[kind] = number + 1
        assigned[kind].add(number)
        result.append({**group, 'number': number})
    return result


class AnnotationStore:
    def __init__(self, root):
        self.path = root / 'annotations.sqlite3'

    def prepare(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS annotation_layers (
                owner TEXT NOT NULL, score TEXT NOT NULL, score_revision TEXT NOT NULL,
                source_digest TEXT NOT NULL, revision INTEGER NOT NULL, groups TEXT NOT NULL,
                PRIMARY KEY (owner, score, score_revision)
            )""")
            db.execute('BEGIN IMMEDIATE')
            for owner, score, score_revision, digest, revision, encoded in db.execute('SELECT * FROM annotation_layers'):
                prior = json.loads(encoded)
                groups = number_annotation_groups(prior)
                if groups != prior:
                    self.upsert(db, (owner, score, score_revision), digest, revision + (len(groups) != len(prior)), groups)

    def connect(self):
        return sqlite3.connect(self.path, timeout=15)

    @staticmethod
    def read(db, scope):
        row = db.execute("""SELECT source_digest, revision, groups FROM annotation_layers
                            WHERE owner=? AND score=? AND score_revision=?""", scope).fetchone()
        return (row[0], row[1], json.loads(row[2])) if row else ('', 0, [])

    def fetch(self, scope):
        with closing(self.connect()) as db:
            return self.read(db, scope)

    @staticmethod
    def upsert(db, scope, digest, revision, groups):
        db.execute("""INSERT INTO annotation_layers VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(owner, score, score_revision) DO UPDATE
                    SET source_digest=excluded.source_digest, revision=excluded.revision, groups=excluded.groups""",
                   (*scope, digest, revision, json.dumps(groups, ensure_ascii=False)))

    def save(self, scope, digest, expected, groups):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            prior_digest, revision, prior = self.read(db, scope)
            if prior_digest and prior_digest != digest:
                raise HTTPException(409, 'The engraving source has changed. Reload the annotations.')
            by_id = {group['id']: group for group in prior}
            groups = number_annotation_groups([
                {**group, 'number': group.get('number', by_id.get(group['id'], {}).get('number'))} for group in groups
            ])
            now = datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
            for group in groups:
                original = by_id.get(group['id'], {})
                same = {k: v for k, v in original.items() if k != 'updated_at'} == {
                    k: v for k, v in group.items() if k != 'updated_at'}
                group['updated_at'] = original['updated_at'] if same else now
            if prior == groups:
                return revision, groups
            if expected != revision:
                raise HTTPException(409, 'Annotations changed on another device. Reload or export this draft before retrying.')
            self.upsert(db, scope, digest, revision + 1, groups)
            return revision + 1, groups

    def migrate(self, scope, digest, groups):
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            current_digest, revision, prior = self.read(db, scope)
            if current_digest and current_digest != digest:
                raise HTTPException(409, 'The engraving source has changed. Reload the annotations.')
            existing = {group['id']: group for group in prior}
            skipped = []
            for group in groups:
                old = existing.get(group['id'])
                if old:
                    if any(value != old.get(key) for key, value in group.items() if key != 'updated_at'):
                        skipped.append(group['id'])
                    continue
                existing[group['id']] = group
            combined = number_annotation_groups(existing.values())
            if combined != prior:
                revision += 1
                self.upsert(db, scope, digest, revision, combined)
            return {'revision': revision, 'groups': combined, 'skipped': skipped}


def tag(element):
    return element.tag.removeprefix(MEI_NS)


def number(value, default=1):
    return int(value) if value and value.isdecimal() else default


def duration(element, factor):
    reciprocal = element.get('dur')
    if not reciprocal:
        return Fraction()
    value = {'breve': 8, 'long': 16, 'maxima': 32}.get(reciprocal)
    base = Fraction(value) if value else Fraction(4, number(reciprocal))
    return factor * base * (2 - Fraction(1, 2 ** number(element.get('dots'), 0)))


def pitch(element):
    pname, octave = element.get('pname'), element.get('oct')
    accidental = next(iter(element.findall(MEI_NS + 'accid')), None)
    sign = element.get('accid') or element.get('accid.ges')
    if accidental is not None:
        sign = accidental.get('accid') or accidental.get('accid.ges') or sign
    alteration = {'s': '#', 'f': 'b', 'ss': '##', 'ff': 'bb', 'x': '##'}.get(sign, '')
    return f'{pname.upper()}{alteration}{octave}' if pname and octave else ''


@lru_cache(maxsize=8)
def score_index(text):
    try:
        result = subprocess.run(['node', str(ROOT / 'tools/annotation-index.mjs')],
                                input=text, text=True, capture_output=True, timeout=40, check=True)
        notation = json.loads(result.stdout)
        root = ET.fromstring(notation['mei'])
    except (OSError, subprocess.SubprocessError, ValueError, ET.ParseError) as exc:
        raise HTTPException(422, 'Verovio could not index this score for annotations.') from exc

    targets = {}
    measures = []
    flags = defaultdict(list)
    for element in root.iter():
        kind = tag(element)
        if kind in ('tie', 'slur'):
            for attr, edge in (('startid', 'start'), ('endid', 'end')):
                if value := element.get(attr):
                    flags[value.lstrip('#')].append(kind + '_' + edge)

    def read_layer(parent, base, factor, properties):
        position = base
        for element in parent:
            kind = tag(element)
            if kind in ('beam', 'tuplet', 'graceGrp', 'ligature', 'bTrem', 'fTrem'):
                ratio = Fraction(number(element.get('numbase')), number(element.get('num'))) if kind == 'tuplet' else 1
                position = read_layer(element, position, factor * ratio, properties)
                continue
            if kind not in ('note', 'chord', 'rest', 'mRest', 'space'):
                continue
            length = duration(element, factor)
            if element.get('grace') or tag(parent) == 'graceGrp':
                length = Fraction()
            events = [element, *element.findall(MEI_NS + 'note')] if kind == 'chord' else [element]
            for event in events:
                target = event.get(XML_ID)
                page = notation['pages'].get(target)
                if not page:
                    continue
                targets[target] = {**properties, 'page': page, 'kind': tag(event).lower(),
                                   'beat': str(position), 'duration': str(length),
                                   'pitch': pitch(event), 'marks': flags.get(target, [])}
                if finger := event.get('fing'):
                    targets[target]['existing_fingering'] = finger
            position += length
        return position

    context = {}
    for element in root.iter():
        kind = tag(element)
        if kind in ('keySig', 'meterSig', 'tempo', 'key.sig', 'meterSigGrp'):
            if data := {attr: value for attr, value in element.attrib.items() if attr != XML_ID}:
                context[kind] = data
        if kind != 'measure':
            continue
        target = element.get(XML_ID)
        page = notation['pages'].get(target)
        if not page:
            continue
        measure_number = len(measures) + 1
        base = {'measure': measure_number, 'measure_label': element.get('n', str(measure_number)), 'context': context.copy()}
        staves = {}
        for staff in element.findall(MEI_NS + 'staff'):
            staff_number = number(staff.get('n'))
            ends = []
            for layer in staff.findall(MEI_NS + 'layer'):
                ends.append(read_layer(layer, Fraction(), Fraction(1), {
                    **base, 'staff': staff_number, 'voice': number(layer.get('n')),
                }))
            meter = context.get('meterSig', {})
            count = sum(number(term, 0) for term in re.split(r'[^0-9]+', meter.get('count', '4'))) or 4
            default_duration = Fraction(4 * count, number(meter.get('unit'), 4))
            staves[staff_number] = str(max(ends, default=Fraction()) or default_duration)
        targets[target] = {**base, 'page': page, 'kind': 'measure', 'staves': staves}
        measures.append(target)
    for element in root.iter(MEI_NS + 'fing'):
        target = element.get('startid', '').lstrip('#')
        if target in targets and (digit := ''.join(element.itertext()).strip()):
            targets[target]['existing_fingering'] = digit
    return {'digest': notation['digest'], 'kern': notation['kern'], 'targets': targets, 'measures': measures,
            'page_count': notation['pageCount']}


def validate_groups(groups, index):
    for group in groups:
        previous = None
        for item in group.items:
            target = index['targets'].get(item.target)
            label = f'{group.id}: {item.target}'
            if not target:
                raise HTTPException(422, f'{label} is missing from this score version.')
            if target['page'] != group.page:
                raise HTTPException(422, f'{label} belongs to page {target["page"]}.')
            if group.type in ('fingering', 'warning', 'melody_trace', 'box') and target['kind'] != 'note':
                raise HTTPException(422, f'{label} must refer to an individual note.')
            if target['kind'] == 'measure':
                length = target['staves'].get(item.staff)
                if not length or item.offset is None or Fraction(item.offset) >= Fraction(length):
                    raise HTTPException(422, f'{label} needs a valid staff and beat within this measure.')
            elif item.staff is not None or item.offset is not None:
                raise HTTPException(422, f'{label} already identifies its staff and position.')
            if group.type == 'melody_trace':
                order = target['measure'], Fraction(target['beat'])
                if previous is not None and order < previous:
                    raise HTTPException(422, f'{label} is out of melodic order.')
                previous = order


def split_group(group, targets):
    items = defaultdict(list)
    for item in group['items']:
        items[targets[item['target']]['page']].append(item)
    if len(items) == 1:
        page, entries = next(iter(items.items()))
        return [{**group, 'page': page, 'items': entries}]
    return [{**group, 'id': f'{group["id"]}.{index}', 'page': page, 'items': entries}
            for index, (page, entries) in enumerate(items.items(), 1)]


def chord_entries(group):
    return [item for item in group['items'] if item.get('role') == 'chord'] if group['type'] == 'text' else []


def group_chords_by_page(groups, targets, pages, *, color=None, preferred=()):
    """Consolidate harmony on the affected pages and separate mixed text groups."""
    by_page = defaultdict(list)
    for group in groups:
        if group['page'] in pages and (chords := chord_entries(group)):
            by_page[group['page']].append((group, chords))

    merged = {}
    removed = set()
    for page_groups in by_page.values():
        if color is None and len(page_groups) == 1 and len(page_groups[0][1]) == len(page_groups[0][0]['items']):
            continue
        combined = {}
        for group, chords in page_groups:
            for item in chords:
                address = item['target'], item.get('staff'), item.get('offset')
                if group['id'] in preferred or address not in combined:
                    combined[address] = item
            if len(chords) != len(group['items']):
                merged[group['id']] = {**group, 'items': [item for item in group['items'] if item.get('role') != 'chord']}
            else:
                removed.add(group['id'])
        pure = [group for group, chords in page_groups if len(chords) == len(group['items'])]
        preferred_group = next((group for group, _ in reversed(page_groups) if group['id'] in preferred), None)
        template = pure[0] if pure else {**page_groups[0][0], 'id': uuid4().hex, 'description': 'Harmony'}
        labels = list(dict.fromkeys(description for group, _ in page_groups if (description := group.get('description'))))
        items = sorted(combined.values(), key=lambda item: (
            targets[item['target']]['measure'],
            Fraction(item.get('offset') or targets[item['target']].get('beat') or '0'),
        ))
        merged[template['id']] = {**template, 'items': items,
                                   'color': color or (preferred_group or template)['color'],
                                   'description': '\n'.join(labels)[:2000] if pure else 'Harmony'}
        removed.discard(template['id'])
    return [merged.pop(group['id'], group) for group in groups if group['id'] not in removed] + list(merged.values())


def migrate_groups(groups, old, new):
    lines = [index['kern'].splitlines() for index in (old, new)]
    # Reference records and layout directives may move addresses without changing the music.
    music = [[line for line in source if line and not line.startswith('!')] for source in lines]
    musical_changes = [op for op in SequenceMatcher(None, *music).get_opcodes() if op[0] != 'equal']
    changed = sum(max(b - a, d - c) for _, a, b, c, d in musical_changes)
    if changed > max(2, len(music[0]) // 20) or any(
        line.startswith(('*', '=')) for _, a, b, c, d in musical_changes for line in (*music[0][a:b], *music[1][c:d])
    ):
        return [], [group['id'] for group in groups]
    line_map = {a + offset + 1: b + offset + 1
                for a, b, size in SequenceMatcher(None, *lines).get_matching_blocks()
                for offset in range(size)}
    migrated, skipped = [], []
    for group in groups:
        items = []
        for item in group['items']:
            address = item['target']
            line = int(re.search(r'-L(\d+)', address)[1])
            original = old['targets'].get(address)
            if original and original['kind'] == 'measure' and not musical_changes and original['measure'] <= len(new['measures']):
                # Verovio gives an implicit first measure a synthetic source line.
                target = new['measures'][original['measure'] - 1]
            else:
                target = re.sub(r'-L\d+', f'-L{line_map[line]}', address) if line in line_map else ''
            candidate = new['targets'].get(target)
            if not original or not candidate or any(original.get(key) != candidate.get(key) for key in MUSIC_FIELDS):
                break
            if candidate['measure'] != original['measure'] or candidate.get('marks') != original.get('marks'):
                break
            if original['kind'] == 'measure' and musical_changes:
                break
            items.append({**item, 'target': target})
        else:
            migrated.extend(split_group({**group, 'items': items}, new['targets']))
            continue
        skipped.append(group['id'])
    return migrated, skipped
