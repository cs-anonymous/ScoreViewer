"""Read and write the grouped Annotation TSV document used by Reader."""

import csv
from io import StringIO

from .annotations import AnnotationWrite, validate_groups


FIELDS = {
    'fingering': ('target', 'digit', 'hand'),
    'warning': ('target', 'circle', 'accidental'),
    'text': ('target', 'role', 'text', 'placement', 'staff', 'offset'),
    'melody_trace': ('target',),
    'box': ('target',),
}
DEFAULTS = {'role': 'text', 'placement': 'above', 'circle': False}


def headers(score_revision, digest):
    return [('!annotations', '1'), ('!score_revision', score_revision), ('!kern_sha256', digest)]


def format_tsv(score_revision, digest, groups):
    buffer = StringIO(newline='')
    writer = csv.writer(buffer, delimiter='\t', lineterminator='\r\n')
    writer.writerows(headers(score_revision, digest))
    for group in groups:
        writer.writerow(())
        writer.writerow((f"[{group['type']}]", *(group.get(key) for key in (
            'id', 'page', 'color', 'updated_at', 'source', 'description',
        ))))
        for item in group['items']:
            values = (item.get(field, DEFAULTS.get(field)) for field in FIELDS[group['type']])
            writer.writerow([int(value) if isinstance(value, bool) else value for value in values])
    return buffer.getvalue()


def parse_tsv(text, score_revision, revision, index):
    rows = csv.reader(StringIO(text.removeprefix('\ufeff'), newline=''), delimiter='\t', strict=True)
    entries = (fields for fields in rows if len(fields) > 1 or fields and fields[0].strip())
    for key, value in headers(score_revision, index['digest']):
        if next(entries, None) != [key, value]:
            raise ValueError(f'Expected {key} for the current score version.')
    groups = []
    group = None
    for fields in entries:
        line = rows.line_num
        if fields[0].startswith('['):
            if len(fields) != 7 or fields[0][1:-1] not in FIELDS or not fields[0].endswith(']'):
                raise ValueError(f'Line {line}: expected a group type and six columns.')
            heading, group_id, page, color, updated_at, source, description = fields
            group = dict(type=heading[1:-1], id=group_id, page=page, color=color, updated_at=updated_at or None,
                         source=source, description=description, items=[])
            groups.append(group)
            continue
        if group is None:
            raise ValueError(f'Line {line}: start a group before adding entries.')
        columns = FIELDS[group['type']]
        if len(columns) != len(fields):
            raise ValueError(f'Line {line}: expected ' + ', '.join(columns) + '.')
        item = dict(zip(columns, fields))
        if group['type'] == 'fingering':
            if item['digit'] not in ('1', '2', '3', '4', '5'):
                raise ValueError(f'Line {line}: enter a finger number from 1 to 5.')
            item['digit'] = int(item['digit'])
        elif group['type'] == 'warning':
            if item['circle'] not in ('0', '1'):
                raise ValueError(f'Line {line}: use 1 or 0 for the circle.')
            item['circle'] = item['circle'] == '1'
        elif group['type'] == 'text':
            item['staff'] = item['staff'] or None
            item['offset'] = item['offset'] or None
        group['items'].append(item)
    document = AnnotationWrite(score_revision=score_revision, revision=revision, kern_sha256=index['digest'], groups=groups)
    validate_groups(document.groups, index)
    return document.groups
