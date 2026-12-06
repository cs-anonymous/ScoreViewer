"""Join reviewed OMR pages into one continuous Humdrum score."""

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from graphlib import CycleError, TopologicalSorter
from itertools import combinations, groupby, pairwise


PAGE_BREAK = '!!LO:PB:g=original'
LAYOUT_BREAK = re.compile(r'^!!LO:(?:LB|PB)(?:[:\s]|$)')
RHYTHMIC_TYPES = {'**kern', '**recip'}
RECIP = re.compile(r'(\d+)(?:%(\d+))?(\.*)')
Spine = tuple[str, int | None, int]


def _is_global(line: str) -> bool:
    return not line.strip() or line.startswith('!!')


@dataclass
class Page:
    number: int
    prefix: list[str]
    lines: list[str]
    spines: list[Spine]

    def error(self, message: str, line_index: int) -> ValueError:
        return ValueError(f'Page {self.number}, line {line_index + len(self.prefix) + 2}: {message}')


def _read_page(text: str, number: int) -> Page:
    lines = text.lstrip('\ufeff').splitlines()
    header_index = next((index for index, line in enumerate(lines) if not _is_global(line)), len(lines))
    if header_index == len(lines):
        raise ValueError(f'Page {number} is empty.')
    header = lines[header_index].split('\t')
    if '**kern' not in header or not all(re.fullmatch(r'\*\*\S+', field) for field in header):
        raise ValueError(f'Page {number} must have a standard Humdrum **kern header.')

    body = lines[header_index + 1:]
    # The Transcoda adapter emits one staff per initial **kern spine, from bottom to top.
    next_staff = header.count('**kern')
    staff_numbers = []
    for kind in header:
        staff_numbers.append(next_staff if kind == '**kern' else None)
        next_staff -= kind == '**kern'
    for line in body:
        if _is_global(line):
            continue
        fields = line.split('\t')
        if len(fields) != len(header) or not all(field.startswith('*') for field in fields):
            break
        if any(field in {'*^', '*v', '*x', '*+', '*-'} for field in fields):
            break
        for index, field in enumerate(fields):
            if staff := re.fullmatch(r'\*staff(\d+)', field):
                staff_numbers[index] = int(staff[1])

    occurrences: Counter[tuple[str, int | None]] = Counter()
    spines = []
    for kind, staff in zip(header, staff_numbers, strict=True):
        key = (kind, staff)
        occurrences[key] += 1
        spines.append((*key, occurrences[key]))
    return Page(number, lines[:header_index], body, spines)


def _common_spines(pages: list[Page]) -> list[Spine]:
    order = TopologicalSorter()
    for page in pages:
        order.add(page.spines[0])
        for earlier, later in pairwise(page.spines):
            order.add(later, earlier)
    try:
        return list(order.static_order())
    except CycleError:
        # An explicit staff assignment lets dynamics and text trade places
        # without changing their staff. Keep all other relative orders.
        order = TopologicalSorter()
        for page in pages:
            for spine in page.spines:
                order.add(spine)
            for earlier, later in combinations(page.spines, 2):
                if ({earlier[0], later[0]} == {'**dynam', '**text'}
                        and earlier[1] is not None and earlier[1] == later[1]):
                    continue
                order.add(later, earlier)
        try:
            return list(order.static_order())
        except CycleError as exc:
            raise ValueError('The reviewed pages put the same staves or annotation spines in different orders.') from exc


def _spine_positions(page: Page, index: int, fields: list[str], columns: list[Spine]) -> list[list[int]]:
    exchanges = [position for position, field in enumerate(fields) if field == '*x']
    pairs = list(zip(exchanges[::2], exchanges[1::2]))
    if len(exchanges) % 2 or any(columns[left] != columns[right] for left, right in pairs):
        raise page.error('A spine exchange must stay within the voices of one staff.', index)
    following = []
    for field, group in groupby(enumerate(fields), key=lambda item: item[1]):
        if field == '*v':
            joined = [position for position, _ in group]
            if len(joined) < 2 or any(columns[position] != columns[joined[0]] for position in joined):
                raise page.error('A spine join must combine the voices of one staff.', index)
            following.append(joined)
        elif field != '*-':
            for position, _ in group:
                following.append([position])
                if field == '*^':
                    following.append([position])
    mapping = {source: destination for left, right in pairs for source, destination in ((left, right), (right, left))}
    for positions in following:
        positions[0] = mapping.get(positions[0], positions[0])
    return following


def _rhythmic_duration(page: Page, index: int, field: str) -> Fraction:
    token = field.split()[0]
    match = RECIP.search(token)
    if 'q' in token or 'Q' in token:
        return Fraction()
    if not match or any(len(group or '') > 32 for group in match.groups()):
        raise page.error(f'Cannot align the absent staff with rhythm token {token!r}.', index)
    reciprocal, ratio, dots = match.groups()
    if int(ratio or 1) == 0:
        raise page.error(f'Invalid rhythm token {token!r}.', index)
    duration = Fraction(int(ratio or 1), int(reciprocal)) if int(reciprocal) else Fraction(2 ** len(reciprocal))
    return duration * (2 - Fraction(1, 2 ** len(dots)))


def _page_body(page: Page, spines: list[Spine]) -> list[str]:
    columns = page.spines
    missing = {spine for spine in spines if spine not in columns and spine[0] in RHYTHMIC_TYPES}
    offsets = [Fraction()] * len(columns)
    first_onset = None
    result = []
    found_notes = False
    closed = False
    for index, line in enumerate(page.lines):
        if _is_global(line):
            result.append(line)
            continue
        if closed:
            raise page.error('Unexpected record after the final spine terminator.', index)
        fields = line.split('\t')
        if len(fields) != len(columns) or any(not field for field in fields):
            raise page.error(f'Expected {len(columns)} tab-separated spine fields.', index)
        if all(field == '*-' for field in fields):
            closed = True
            continue
        if any(field.startswith('**') or field == '*+' for field in fields):
            raise page.error('Declare independent annotation or notation spines in the page header.', index)

        if line.startswith('='):
            blank = fields[0]
        elif line.startswith(('*', '!')):
            blank = line[0]
        else:
            blank = '.'
            found_notes |= any(field != '.' and spine[0] == '**kern' for field, spine in zip(fields, columns))
            if missing:
                for position, (field, spine) in enumerate(zip(fields, columns, strict=True)):
                    if field == '.' or spine[0] not in RHYTHMIC_TYPES:
                        continue
                    duration = _rhythmic_duration(page, index, field)
                    if duration and first_onset is None:
                        first_onset = (len(result), {spine: columns.count(spine) for spine in spines})
                    offsets[position] += duration
        groups: dict[Spine, list[str]] = {spine: [] for spine in spines}
        for field, spine in zip(fields, columns, strict=True):
            groups[spine].append(field)

        for spine, group in groups.items():
            if group and all(field == '*-' for field in group):
                if spine[0] in RHYTHMIC_TYPES:
                    raise page.error('A staff must continue until the end of its page.', index)
                # Annotation spines may end mid-page. Keep room for the next page.
                group[-1] = '*'
        result.append('\t'.join(field for spine in spines for field in (groups[spine] or [blank])))
        if line.startswith('*'):
            positions = _spine_positions(page, index, fields, columns)
            if missing:
                offsets = [max(offsets[position] for position in sources) for sources in positions]
            columns = [columns[sources[0]] for sources in positions]

    if not found_notes:
        raise ValueError(f'Page {page.number} has no notation to export.')
    if first_onset:
        # Give each absent rhythmic spine the same duration as this page. A row
        # of only nulls makes humlib start that spine at its first following note.
        row, active = first_onset
        fields = result[row].split('\t')
        duration = max(offsets)
        reciprocal = str(duration.denominator)
        if duration.numerator != 1:
            reciprocal += '%' + str(duration.numerator)
        column = 0
        for spine in spines:
            if spine in missing:
                fields[column] = reciprocal + ('ryy' if spine[0] == '**kern' else '')
            column += max(1, active[spine])
        result[row] = '\t'.join(fields)
    # A standalone page can close while some voices are still split. Close each
    # group of sibling voices separately so adjacent groups never join each other.
    counts = Counter(columns)
    for spine in spines:
        if counts[spine] <= 1:
            continue
        row = [field for column in spines for field in ['*v' if column == spine else '*'] * max(1, counts[column])]
        result.append('\t'.join(row))
        counts[spine] = 1
    return result


def _add_page_break(lines: list[str], width: int) -> None:
    for index in range(len(lines) - 1, -1, -1):
        line = lines[index]
        if not line.strip() or line.startswith(('*', '!')):
            continue
        if line.startswith('='):
            # Verovio assigns only one encoded break to a barline.
            first = index
            while first > 0 and LAYOUT_BREAK.match(lines[first - 1]):
                first -= 1
            lines[first:index] = [PAGE_BREAK]
            return
        break
    lines.extend([PAGE_BREAK, '\t'.join(['='] * width)])


def combine_pages(pages: list[str], title: str, composer: str) -> str:
    if not pages:
        raise ValueError('There are no reviewed pages to export.')
    reviewed = [_read_page(text, number) for number, text in enumerate(pages, 1)]
    spines = _common_spines(reviewed)
    references = []
    for label, value in (('OTL', title), ('COM', composer)):
        if value:
            references.append(f'!!!{label}: ' + ' '.join(value.replace('\t', ' ').splitlines()))
    lines = reviewed[0].prefix[:]
    for page in reviewed:
        if page.number > 1:
            _add_page_break(lines, len(spines))
            lines.extend(page.prefix)
        body = _page_body(page, spines)
        lines.extend(body)

    # Global reference declarations can occur in any of the individual pages.
    # Give explicitly supplied score metadata priority over the source defaults.
    body = []
    for line in lines:
        if line.startswith(('!!!OTL:', '!!!COM:', '!!!RDF', '!!!KERN-LAYOUT:', '!!!LAB:')):
            key = line.partition(':')[0]
            if line not in references and (key.startswith(('!!!RDF', '!!!LAB')) or not any(
                reference.startswith(key + ':') for reference in references
            )):
                references.append(line)
        else:
            body.append(line)
    references.append('\t'.join(spine[0] for spine in spines))
    body.append('\t'.join(['*-'] * len(spines)))
    return '\n'.join(references + body) + '\n'
