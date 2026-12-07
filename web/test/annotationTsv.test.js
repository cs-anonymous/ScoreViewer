import assert from 'node:assert/strict'
import test from 'node:test'
import { formatAnnotationTsv, parseAnnotationTsv, splitAnnotationGroup } from '../src/annotationTsv.js'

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
  const document = formatAnnotationTsv(layer, groups)
  assert.deepEqual(parseAnnotationTsv(document, layer), groups)
})

test('the TSV rejects a cross-page group and addresses from another score', () => {
  const document = formatAnnotationTsv(layer, [{ ...group, page: 1 }])
  assert.throws(() => parseAnnotationTsv(document, layer), /belongs to page 2/)
  assert.equal(parseAnnotationTsv(document, layer, false).length, 1)
  assert.throws(() => parseAnnotationTsv(document, { ...layer, score_revision: '3'.repeat(64) }), /score version/)
})

test('TSV writes defaults for optional annotation fields omitted by the server', () => {
  const target = 'note-L6F2S2'
  const document = formatAnnotationTsv(layer, [
    { ...group, id: 'text', page: 1, type: 'text', items: [{ target, text: 'B♭ 低音' }] },
    { ...group, id: 'warning', page: 1, type: 'warning', items: [{ target, accidental: '♭' }] },
  ])
  const [text, warning] = parseAnnotationTsv(document, layer)
  assert.deepEqual(text.items[0], { target, role: 'text', text: 'B♭ 低音', placement: 'above', staff: null, offset: null })
  assert.deepEqual(warning.items[0], { target, circle: false, accidental: '♭' })
})
