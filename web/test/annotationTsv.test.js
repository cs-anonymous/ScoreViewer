import assert from 'node:assert/strict'
import test from 'node:test'
import { annotationTsvLines, formatAnnotationTsv, parseAnnotationTsv, splitAnnotationGroup } from '../src/annotationTsv.js'

const layer = {
  score_revision: '1'.repeat(64), kern_sha256: '2'.repeat(64),
  targets: { 'note-L6F2S2': { page: 1, kind: 'note', measure: 1, beat: '1/2' },
    'note-L7F2': { page: 2, kind: 'note', measure: 2, beat: '0' } },
}
const group = {
  id: 'm1', type: 'melody_trace', color: '#EBC746', source: 'assistant',
  updated_at: '2026-12-06T12:00:00Z', description: 'First phrase\n"Rise"\tthen relax',
  items: [{ target: 'note-L6F2S2' }, { target: 'note-L7F2' }],
}

test('grouped TSV round-trips multiline descriptions and derived page IDs', () => {
  const groups = splitAnnotationGroup(group, layer.targets)
  assert.deepEqual(groups.map(({ id, page }) => [id, page]), [['m1.1', 1], ['m1.2', 2]])
  const names = new Map()
  const document = formatAnnotationTsv(layer, groups, names)
  assert.deepEqual(parseAnnotationTsv(document, layer, names), groups.map((group, i) => ({ ...group, number: i + 1 })))
})

test('the TSV rejects a cross-page group and addresses from another score', () => {
  const document = formatAnnotationTsv(layer, [{ ...group, page: 1 }])
  assert.throws(() => parseAnnotationTsv(document, layer), /belongs to page 2/)
  assert.equal(parseAnnotationTsv(document, layer, new Map(), false).length, 1)
  assert.throws(() => parseAnnotationTsv(document, { ...layer, score_revision: '3'.repeat(64) }), /score version/)
})

test('TSV writes defaults for optional annotation fields omitted by the server', () => {
  const target = 'note-L6F2S2'
  const document = formatAnnotationTsv(layer, [
    { ...group, id: 'text', page: 1, type: 'text', items: [{ target, text: 'B♭ 低音' }] },
    { ...group, id: 'chord', page: 1, type: 'text', items: [{ target, role: 'chord', text: 'A♭' }] },
    { ...group, id: 'warning', page: 1, type: 'warning', items: [{ target, accidental: '♭' }] },
  ])
  assert.match(document, /\[text-1\]\t1\t#/)
  assert.match(document, /\[chord-1\]\t1\t#/)
  assert.match(document, /note-L6F2S2\tA♭\tabove/)
  const [text, chord, warning] = parseAnnotationTsv(document, layer)
  assert.deepEqual(text.items[0], { target, role: 'text', text: 'B♭ 低音', placement: 'above', staff: null, offset: null })
  assert.equal(chord.items[0].role, 'chord')
  assert.deepEqual(warning.items[0], { target, circle: false, accidental: '♭' })
})

test('rainbow columns and group selection follow quoted multiline fields', () => {
  const input = '[text-1]\t1\t#7546A3\t""\tmanual\t""\n' +
    'note-L6F2S2\t"line 1\tstill text\n[text-1]\tinside quote\nline ""3"""\tabove\t""\t""\n\n' +
    '"[box-1]"\t2\t"#138A8E"\t""\tmanual\t""\nnote-L7F2'
  const rows = annotationTsvLines(input, new Map([['text-1', 'first'], ['box-1', 'second']]))
  assert.deepEqual(rows.map(row => row.group), ['first', 'first', 'first', 'first', '', 'second', 'second'])
  assert.deepEqual(rows.map(row => row.header), [true, false, false, false, false, true, false])
  assert.equal(rows[2].fields[0].column, 1)
  assert.equal(rows[2].fields[0].value, '[text-1]\tinside quote')
  assert.equal(rows[3].fields[1].column, 2)
  assert.equal(rows[3].fields[1].value, 'above\t')
  assert.equal(rows.map(row => row.fields.map(field => field.value).join('')).join('\n'), input)
})

test('old TSV headers are rejected and existing numbers stay stable after a reorder', () => {
  const names = new Map()
  const groups = splitAnnotationGroup(group, layer.targets).map((item, i) => ({ ...item, number: i + 2 }))
  const document = formatAnnotationTsv(layer, groups.toReversed(), names)
  assert.deepEqual(parseAnnotationTsv(document, layer, names), groups.toReversed())
  assert.throws(() => parseAnnotationTsv(document.replace('!annotations\t2', '!annotations\t1'), layer), /Expected/)
})
