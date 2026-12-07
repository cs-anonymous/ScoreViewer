<script setup>
import { computed, ref, watch } from 'vue'
import { annotationTsvLines } from './annotationTsv.js'

const props = defineProps({ text: String, savedText: String, readonly: Boolean, selectedGroup: String, diff: Array })
const emit = defineEmits(['change', 'select-group'])
const input = ref(null)
const backdrop = ref(null)
const lines = computed(() => annotationTsvLines(props.text))
const savedLines = computed(() => props.diff ? annotationTsvLines(props.savedText) : [])
const changes = computed(() => {
  let row = 0, savedRow = 0
  return (props.diff ?? []).flatMap(change => {
    const text = change.value.endsWith('\n') ? change.value.slice(0, -1) : change.value
    const count = text.split('\n').length
    const content = change.removed ? savedLines.value.slice(savedRow, savedRow + count) : lines.value.slice(row, row + count)
    if (!change.removed) row += count
    if (!change.added) savedRow += count
    return content.map(line => ({ ...line, kind: change.added ? 'add' : change.removed ? 'remove' : undefined }))
  })
})

function syncScroll() {
  if (!backdrop.value || !input.value) return
  backdrop.value.scrollTop = input.value.scrollTop
  backdrop.value.scrollLeft = input.value.scrollLeft
}
watch(() => props.text, syncScroll, { flush: 'post' })

function selectAtCaret(event) {
  if (event?.type === 'keyup' && !['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return
  const { value, selectionStart } = input.value
  const index = value.slice(0, selectionStart).split('\n').length - 1
  const group = (value === props.text ? lines.value : annotationTsvLines(value))[index]?.group
  if (group) emit('select-group', group)
}

function update() {
  emit('change', input.value.value)
}

function insertTab(event) {
  if (props.readonly || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return
  event.preventDefault()
  if (!document.execCommand('insertText', false, '\t')) {
    input.value.setRangeText('\t', input.value.selectionStart, input.value.selectionEnd, 'end')
    update()
  }
}
</script>

<template>
  <div v-if="diff" class="annotation-tsv-section">
    <span>TSV changes</span>
    <pre class="annotation-tsv annotation-diff" aria-label="Annotation TSV changes" tabindex="0"><span
      v-for="(line, index) in changes" :key="index" class="annotation-tsv-line"
      :data-change="line.kind" :data-selected="Boolean(line.group && line.group === selectedGroup)"
      @click="line.group && emit('select-group', line.group)"><span
        v-for="(field, col) in line.fields" :key="col" :class="'tsv-column-' + (field.column % 7)">{{ field.value }}</span>{{ line.fields.every(field => !field.value) ? ' ' : '' }}</span></pre>
  </div>
  <div v-else class="annotation-tsv-section">
    <label for="annotation-tsv-input">TSV editor</label>
    <div class="annotation-tsv-editor">
      <pre ref="backdrop" class="annotation-tsv annotation-tsv-colors" aria-hidden="true"><span
        v-for="(line, index) in lines" :key="index" class="annotation-tsv-line"
        :data-selected="Boolean(line.group && line.group === selectedGroup)"><span
          v-for="(field, col) in line.fields" :key="col" :class="'tsv-column-' + (field.column % 7)">{{ field.value }}</span>{{ line.fields.every(field => !field.value) ? ' ' : '' }}</span></pre>
      <textarea id="annotation-tsv-input" ref="input" class="annotation-tsv annotation-tsv-input" spellcheck="false"
        aria-label="Annotation TSV" wrap="off" :value="text" :readonly="readonly"
        @input="update" @scroll="syncScroll" @click="selectAtCaret" @keyup="selectAtCaret" @keydown.tab="insertTab" />
    </div>
  </div>
</template>
