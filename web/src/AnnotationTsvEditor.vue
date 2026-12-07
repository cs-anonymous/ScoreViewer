<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Compartment, EditorState, StateEffect, Transaction } from '@codemirror/state'
import { Decoration, drawSelection, EditorView, highlightActiveLine, highlightActiveLineGutter, keymap,
  lineNumbers, ViewPlugin, WidgetType } from '@codemirror/view'
import { defaultKeymap, history, historyKeymap, insertTab } from '@codemirror/commands'
import { searchKeymap } from '@codemirror/search'
import { annotationTsvLines } from './annotationTsv.js'

const props = defineProps({
  text: String, savedText: String, readonly: Boolean, selectedGroup: String, diff: Array, groupNames: Map,
})
const emit = defineEmits(['change', 'select-group', 'locate-group'])
const host = ref(null)
const presentationChanged = StateEffect.define()
const readOnly = new Compartment()
const external = Transaction.userEvent.of('annotation.sync')
const colorField = /^("?)(#[\da-f]{6})\1(?:\t|$)/i
let view
let draft
let reviewMode = false

const review = computed(() => {
  if (!props.diff) return null
  const saved = annotationTsvLines(props.savedText, props.groupNames)
  const proposed = annotationTsvLines(props.text, props.groupNames)
  let oldRow = 0, newRow = 0
  return props.diff.flatMap(change => {
    const lines = change.value.replace(/\n$/, '').split('\n')
    const kind = change.added ? 'add' : change.removed ? 'remove' : ''
    const rows = lines.map((text, i) => ({
      ...(change.removed ? saved[oldRow + i] : proposed[newRow + i]), text, kind,
    }))
    if (!change.added) oldRow += lines.length
    if (!change.removed) newRow += lines.length
    return rows
  })
})

class ColorSwatch extends WidgetType {
  constructor(heading, color, disabled) {
    super()
    this.heading = heading
    this.color = color
    this.disabled = disabled
  }

  eq(other) {
    return this.heading === other.heading && this.color === other.color && this.disabled === other.disabled
  }

  toDOM(editor) {
    const input = document.createElement('input')
    input.type = 'color'
    input.className = 'annotation-tsv-color'
    input.value = this.color
    input.disabled = this.disabled
    input.title = this.disabled ? this.color : 'Change group color'
    input.setAttribute('aria-label', 'Color for annotation group ' + this.heading)
    input.addEventListener('change', () => {
      if (editor.state.readOnly) return
      const line = editor.state.doc.lineAt(editor.posAtDOM(input))
      const row = editor.plugin(tsvPresentation).rows[line.number - 1]
      if (row?.heading === this.heading && row.fields[2]) {
        const from = line.from + row.fields[0].value.length + row.fields[1].value.length
        const color = colorField.exec(row.fields[2].value)
        if (!color) return
        const start = from + color[1].length
        editor.dispatch({ changes: { from: start, to: start + color[2].length, insert: input.value } })
      }
    })
    return input
  }
}

function decorations(editor, rows) {
  const ranges = []
  // Highlight and mount swatches only on the lines CodeMirror renders.
  const { from, to } = editor.viewport
  const start = editor.state.doc.lineAt(from).number
  const end = editor.state.doc.lineAt(to).number
  for (let number = start; number <= end; number++) {
    const row = rows[number - 1]
    if (!row) continue
    const line = editor.state.doc.line(number)
    const selected = Boolean(row.group && row.group === props.selectedGroup)
    if (row.kind || selected) {
      ranges.push(Decoration.line({ class: 'annotation-tsv-line',
        attributes: { 'data-change': row.kind || '', 'data-selected': String(selected) },
      }).range(line.from))
    }
    let position = line.from
    for (const field of row.fields) {
      if (!field.value.length) continue
      const next = position + field.value.length
      ranges.push(Decoration.mark({ class: 'tsv-column-' + (field.column % 7) }).range(position, next))
      const color = row.header && field.column === 2 && colorField.exec(field.value)
      if (color) ranges.push(Decoration.widget({
        widget: new ColorSwatch(row.heading, color[2], editor.state.readOnly), side: -1,
      }).range(position))
      position = next
    }
  }
  return Decoration.set(ranges, true)
}

const tsvPresentation = ViewPlugin.fromClass(class {
  constructor(editor) {
    this.rows = reviewMode ? review.value : annotationTsvLines(editor.state.doc.toString(), props.groupNames)
    this.decorations = decorations(editor, this.rows)
  }

  update(update) {
    const refresh = update.transactions.some(transaction => transaction.effects.some(effect => effect.is(presentationChanged)))
    if (update.docChanged || refresh) {
      this.rows = reviewMode ? review.value : annotationTsvLines(update.state.doc.toString(), props.groupNames)
    }
    if (update.docChanged || update.viewportChanged || refresh) this.decorations = decorations(update.view, this.rows)
  }
}, { decorations: plugin => plugin.decorations })

function createState(doc, readonly) {
  return EditorState.create({ doc, extensions: [
    readOnly.of(EditorState.readOnly.of(readonly)),
    lineNumbers(), highlightActiveLineGutter(), highlightActiveLine(), drawSelection(), history(),
    EditorState.tabSize.of(4),
    EditorView.contentAttributes.of({ 'aria-label': 'Annotation TSV', spellcheck: 'false' }),
    keymap.of([
      { key: 'Mod-s', run: () => true, preventDefault: true, stopPropagation: true },
      { key: 'Tab', run: insertTab },
      ...searchKeymap, ...historyKeymap, ...defaultKeymap,
    ]),
    tsvPresentation,
    EditorView.domEventHandlers({
      dblclick(event, editor) {
        const line = event.target.closest('.cm-line')
        if (!line || event.target.closest('.annotation-tsv-color')) return
        const number = editor.state.doc.lineAt(editor.posAtDOM(line)).number
        const row = editor.plugin(tsvPresentation).rows[number - 1]
        if (row?.group) emit('locate-group', row.group, row.kind === 'remove')
      },
    }),
    EditorView.updateListener.of(update => {
      if (update.docChanged && !reviewMode && !update.transactions.some(transaction => transaction.isUserEvent('annotation.sync'))) {
        emit('change', update.state.doc.toString())
      }
      if (update.selectionSet) {
        const row = update.state.doc.lineAt(update.state.selection.main.head).number
        emit('select-group', update.view.plugin(tsvPresentation).rows[row - 1]?.group || '')
      }
    }),
  ] })
}

function syncDocument() {
  if (!view) return
  if (Boolean(review.value) !== reviewMode) {
    reviewMode = Boolean(review.value)
    if (reviewMode) {
      draft = view.state
      view.setState(createState(review.value.map(row => row.text).join('\n'), true))
    } else {
      view.setState(draft)
      draft = null
    }
  }
  const text = reviewMode ? review.value.map(row => row.text).join('\n') : props.text
  const effects = [presentationChanged.of(null)]
  const readonly = props.readonly || reviewMode
  if (view.state.readOnly !== readonly) effects.push(readOnly.reconfigure(EditorState.readOnly.of(readonly)))
  const current = view.state.doc.toString()
  const annotations = [external, Transaction.addToHistory.of(false)]
  if (current === text) {
    view.dispatch({ effects, annotations })
    return
  }
  let from = 0, to = current.length, end = text.length
  while (from < to && from < end && current[from] === text[from]) from++
  while (to > from && end > from && current[to - 1] === text[end - 1]) { to--; end-- }
  view.dispatch({ changes: { from, to, insert: text.slice(from, end) }, effects, annotations })
}

function revealGroup(group) {
  if (!view) return
  const rows = view.plugin(tsvPresentation).rows
  const index = rows.findIndex(row => row.header && row.group === group && row.kind !== 'remove')
  const match = index < 0 ? rows.findIndex(row => row.group === group) : index
  if (match < 0) return
  const line = view.state.doc.line(match + 1)
  view.dispatch({ selection: { anchor: line.from }, effects: EditorView.scrollIntoView(line.from, { y: 'center', x: 'start' }) })
}

watch([() => props.text, () => props.readonly, review], syncDocument, { flush: 'post' })
watch(() => props.selectedGroup, () => view?.dispatch({ effects: presentationChanged.of(null) }), { flush: 'post' })

onMounted(() => {
  view = new EditorView({ state: createState(props.text, props.readonly), parent: host.value })
  syncDocument()
})
onBeforeUnmount(() => view?.destroy())
defineExpose({ revealGroup })
</script>

<template>
  <section ref="host" class="annotation-tsv-editor" :aria-label="diff ? 'Annotation TSV changes' : 'Annotation TSV editor'"></section>
</template>
