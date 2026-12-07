<script setup>
import { submitOnEnter } from './agentContext.js'
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { Download, Pencil, Upload, X } from '@lucide/vue'
import { ANNOTATION_TYPES as types, beatNumber, byScoreOrder, formatAnnotationTsv as format, parseAnnotationTsv as parse, splitAnnotationGroup } from './annotationTsv.js'
import { lineChanges } from './kernReview.js'
import { READER_DEFAULTS } from './panelSettings.js'

const props = defineProps({
  score: Object, viewer: Object, rendered: Boolean, blocked: Boolean,
  open: Boolean, currentPage: Number, composer: Object, review: Object, agentState: Object,
  font: String, size: Number, fingeringSize: Number,
})
const emit = defineEmits(['inspect-group', 'agent-run', 'agent-refresh', 'agent-stop', 'display-change'])
const textFonts = {
  sans: { label: 'Sans serif', family: 'Inter, system-ui, sans-serif' },
  serif: { label: 'Serif', family: '"STIX Two Text", Georgia, "Songti SC", "Noto Serif CJK SC", serif' },
  mono: { label: 'Monospace', family: '"IBM Plex Mono", ui-monospace, monospace' },
}
const textSizes = [12, 14, 16, 18, 20, 24]
const fingeringSizes = [10, ...textSizes]
const textFont = computed(() => Object.hasOwn(textFonts, props.font) ? props.font : READER_DEFAULTS.annotationFont)
const textSize = computed(() => textSizes.includes(props.size) ? props.size : READER_DEFAULTS.annotationSize)
const fingeringSize = computed(() => fingeringSizes.includes(props.fingeringSize) ? props.fingeringSize : READER_DEFAULTS.fingeringSize)
const layer = shallowRef(null)
const groups = ref([])
const raw = ref('')
const loading = ref(false)
const saving = ref(false)
const problem = ref('')
const syntax = ref('')
const message = ref('')
const tool = ref('fingering')
const selection = ref([])
const selectedGroup = ref('')
const description = ref('')
const color = ref(types.fingering.color)
const digit = ref(1)
const hand = ref('')
const notesDigits = ref({})
const accidental = ref('')
const circle = ref(true)
const label = ref('')
const role = ref('text')
const placement = ref('above')
const toolsOpen = ref(true)
const from = ref(1)
const pageFrom = ref(1)
const pageThrough = ref(1)
const visible = ref(true)
const filter = ref('')
const staff = ref(1)
const offset = ref('0')
const assistantHand = ref('')
const customInstructions = ref(null)
const instructions = computed({
  get: () => customInstructions.value ?? [
    pageFrom.value === pageThrough.value ? `请分析第 ${pageFrom.value} 页。` : `请分析第 ${pageFrom.value}–${pageThrough.value} 页。`,
    tasks.value.includes('identify_chords') ? '在和声变化的位置标明有把握的和弦。' : '',
    tasks.value.includes('trace_melody') ? '找出主旋律并用选区内的音符连接。' : '',
    tasks.value.includes('suggest_fingering') ? (fingeringMode.value === 'full_range' ?
      '给选区添加连贯的指法，并保留已有指法。' : '只给难点添加指法，重点检查换把、穿指、同音换指和大跳。') : '',
  ].join(''),
  set: value => { customInstructions.value = value },
})
const tasks = ref(['identify_chords', 'trace_melody', 'suggest_fingering'])
const fingeringMode = ref('difficult_passages')
const submitting = ref(false)
const agentRun = computed(() => props.agentState?.run)
const progress = computed(() => submitting.value || (agentRun.value?.operation === 'annotate' && agentRun.value.state === 'running'))
const proposing = computed(() => agentRun.value?.state === 'running')
const proposals = ref([])
const excluded = ref([])
const removals = ref([])
const draftRevision = ref(0)
const reviewing = ref(false)
const file = ref(null)
const imported = ref(null)
const useImported = ref([])
let loadRequest
let assistantRequest

const endpoint = computed(() => props.score?.id && '/api/scores/' + encodeURIComponent(props.score.id) + '/annotations')
const canSave = computed(() => Boolean(layer.value && layer.value.score_revision === props.score?.revision && props.rendered && !props.blocked && !saving.value))
const canEdit = computed(() => canSave.value && !preview.value)
const savedTsv = computed(() => layer.value ? format(layer.value, layer.value.groups) : '')
const isDirty = computed(() => Boolean(layer.value && raw.value !== savedTsv.value))
const activeGroup = computed(() => shownGroups.value.find(group => group.id === selectedGroup.value))
const measures = computed(() => layer.value?.measures ?? [])
const pageCount = computed(() => layer.value?.page_count || 0)
const validPages = computed(() => Number.isInteger(pageFrom.value) && Number.isInteger(pageThrough.value) &&
  pageFrom.value >= 1 && pageFrom.value <= pageThrough.value && pageThrough.value <= pageCount.value)
const selectedNotes = computed(() => selection.value.filter(id => layer.value?.targets[id]?.kind === 'note'))
const canSend = computed(() => Boolean(props.agentState?.id && props.agentState.available) && !proposing.value && canEdit.value && !syntax.value && !isDirty.value && tasks.value.length && validPages.value)
const assistantProblem = ref('')
const reviewProblem = ref('')
const artifact = computed(() => props.agentState?.annotations)
const matchingLayer = computed(() => Boolean(layer.value && artifact.value &&
  artifact.value.score_revision === layer.value.score_revision && artifact.value.layer_revision === layer.value.revision))
const groupOrder = computed(() => matchingLayer.value && artifact.value.group_order && !excluded.value.length
  ? artifact.value.group_order : null)
const preview = computed(() => matchingLayer.value && !isDirty.value && !props.blocked &&
  (proposals.value.length > 0 || removals.value.length > 0 || Boolean(groupOrder.value)))
const additions = computed(() => proposals.value.filter(group => !excluded.value.includes(group.id)))
const changedIds = computed(() => new Set([...additions.value, ...removals.value.filter(group =>
  !excluded.value.includes(group.id))].map(group => group.id)))
const previousGroups = computed(() => groups.value.filter(group => changedIds.value.has(group.id)))
const recolored = computed(() => {
  const proposed = new Map(additions.value.map(group => [group.id, group.color]))
  return new Map(previousGroups.value.filter(group => proposed.has(group.id) &&
    group.color.toLowerCase() !== proposed.get(group.id).toLowerCase()).map(group => [group.id, group.color]))
})
const colorOnly = computed(() => {
  const prior = new Map(previousGroups.value.map(group => [group.id, group]))
  return new Set(additions.value.filter(group => recolored.value.has(group.id) &&
    format(layer.value, [group]) === format(layer.value, [{ ...prior.get(group.id), color: group.color }]))
    .map(group => group.id))
})
const proposedGroups = computed(() => {
  const pending = new Map(additions.value.map(group => [group.id, group]))
  const updated = []
  for (const group of groups.value) {
    if (!changedIds.value.has(group.id)) updated.push(group)
    else if (pending.has(group.id)) {
      updated.push(pending.get(group.id))
      pending.delete(group.id)
    }
  }
  const next = [...updated, ...pending.values()]
  if (!groupOrder.value) return next
  const byId = new Map(next.map(group => [group.id, group]))
  return groupOrder.value.map(id => byId.get(id))
})
const shownGroups = computed(() => preview.value ? proposedGroups.value : groups.value)
const filteredGroups = computed(() => shownGroups.value.filter(group => !filter.value || group.type === filter.value))
const proposedTsv = computed(() => preview.value ? format(layer.value, proposedGroups.value) : raw.value)
const tsvDiff = computed(() => preview.value ? lineChanges(raw.value, proposedTsv.value) : [])
const saveStatus = computed(() => {
  if (!layer.value || layer.value.score_revision !== props.score?.revision) return ''
  return proposedTsv.value === savedTsv.value ? 'Saved' : 'Unsaved changes'
})
const reviewMessage = computed(() => {
  if (reviewProblem.value) return reviewProblem.value
  if (layer.value && !matchingLayer.value) return 'The saved score or annotations changed. Send a new request for this version.'
  if (props.blocked) return 'Finish reviewing the Kern changes or save your Kern draft to see the annotation changes.'
  if (isDirty.value) return 'Save or discard your annotation draft to see the suggested changes.'
  return ''
})

watch(preview, enabled => {
  if (!enabled) return
  visible.value = true
  filter.value = ''
  emit('inspect-group')
})

function setOverlay() {
  const view = props.viewer
  if (!view) return
  if (props.blocked || !layer.value || !props.rendered) {
    view.setAnnotations?.()
    return
  }
  const editing = props.open && canEdit.value && !syntax.value
  const changes = preview.value ? [
    ...filteredGroups.value.map(group => changedIds.value.has(group.id) ?
      { ...group, change: recolored.value.has(group.id) ? 'recolored' : 'added' } : group),
    ...previousGroups.value.filter(group => !colorOnly.value.has(group.id) && (!filter.value || group.type === filter.value))
      .map(group => ({ ...group, change: 'removed' })),
  ] : filteredGroups.value
  view.setAnnotations?.({
    groups: visible.value ? changes : [],
    selected: editing && toolsOpen.value ? selection.value.map(id => ({ id })) : [],
    targets: layer.value.targets, tool: toolsOpen.value ? tool.value : null, editing,
    textFont: textFonts[textFont.value].family, textSize: textSize.value, fingeringSize: fingeringSize.value,
  })
}
watch([
  () => props.viewer, () => props.rendered, () => props.blocked, () => props.open, toolsOpen,
  filteredGroups, visible, previousGroups, changedIds, recolored, colorOnly, preview, selection, tool, syntax, canEdit, textFont, textSize, fingeringSize],
  setOverlay, { deep: true, flush: 'post' })

function rememberDraft() {
  const score = props.score
  if (!score || !layer.value) return
  score.annotationDrafts ??= {}
  const revision = layer.value.score_revision
  if (isDirty.value) score.annotationDrafts[revision] = { text: raw.value, revision: draftRevision.value }
  else delete score.annotationDrafts[revision]
}

async function api(url, options) {
  const response = await fetch(url, options)
  if (response.ok) return response
  const error = await response.json().catch(() => ({}))
  throw new Error(typeof error.detail === 'string' ? error.detail :
    error.detail?.[0]?.msg ?? `Annotation request failed (HTTP ${response.status}).`)
}

function body(method, data, signal) {
  return { method, signal, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

async function load([id, revision], prior) {
  loadRequest?.abort()
  assistantRequest?.abort()
  const request = new AbortController()
  loadRequest = request
  layer.value = null
  raw.value = ''
  groups.value = []
  selection.value = []
  proposals.value = []
  removals.value = []
  excluded.value = []
  selectedGroup.value = ''
  imported.value = null
  loading.value = false
  problem.value = syntax.value = message.value = assistantProblem.value = ''
  if (!id || !revision) return
  loading.value = true
  const url = endpoint.value
  try {
    let skipped = []
    if (prior?.[0] === id && prior[1] !== revision && props.score.annotationMigration === prior[1]) {
      props.score.annotationMigration = null
      const migrated = await api(url + '/migrate', body('POST', { previous: prior[1], score_revision: revision }, request.signal))
      skipped = (await migrated.json()).skipped
    }
    const result = await (await api(url, { signal: request.signal })).json()
    if (request.signal.aborted || result.score_revision !== props.score.revision) return
    layer.value = result
    groups.value = result.groups
    draftRevision.value = result.revision
    raw.value = format(result, result.groups)
    pageFrom.value = Math.min(pageFrom.value || 1, result.page_count)
    pageThrough.value = Math.min(pageThrough.value || pageFrom.value, result.page_count)
    const draft = props.score.annotationDrafts?.[revision]
    if (draft) {
      if (draft.revision !== result.revision) message.value = 'A newer saved layer exists. Export this draft or reload before saving.'
      draftRevision.value = draft.revision
      updateTsv(draft.text)
    } else if (Object.keys(props.score.annotationDrafts ?? {}).length) {
      message.value = 'An unsaved annotation draft is available on a previous score version in this tab.'
    }
    if (skipped.length) message.value = `${skipped.length} annotation groups stayed on the previous score version.`
  } catch (error) {
    if (!request.signal.aborted) problem.value = error.message
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}

watch([() => props.score?.id, () => props.score?.revision], load, { immediate: true })
onBeforeUnmount(() => {
  loadRequest?.abort()
  assistantRequest?.abort()
  props.viewer?.setAnnotations?.()
})

function updateTsv(text) {
  raw.value = text
  try {
    groups.value = parse(text, layer.value)
    syntax.value = ''
  } catch (error) {
    syntax.value = error.message
  }
  rememberDraft()
}

function changeGroups(value) {
  updateTsv(format(layer.value, value))
}

function currentTemplate() {
  return { id: crypto.randomUUID(), type: tool.value, color: color.value, source: 'manual', description: description.value, updated_at: null }
}

function setTool(value) {
  tool.value = value
  color.value = types[value].color
  description.value = ''
  selection.value = []
  notesDigits.value = {}
  selectedGroup.value = ''
}

function pick(ids, toggle) {
  if (!props.open || !toolsOpen.value || !canEdit.value || syntax.value) return
  const accepted = ids.filter(id => {
    const target = layer.value.targets[id]
    return target && (tool.value === 'text' || target.kind === 'note')
  })
  const chosen = new Set(selection.value)
  for (const id of accepted) {
    if (toggle && chosen.has(id)) chosen.delete(id)
    else chosen.add(id)
  }
  selection.value = [...chosen]
  for (const id of accepted) if (!(id in notesDigits.value)) notesDigits.value[id] = digit.value
}

function selectGroup(id) {
  if (!props.open) return
  const group = [...groups.value, ...proposals.value].find(item => item.id === id)
  if (group) selectedGroup.value = group.id
}

function entries(measure = false) {
  if (tool.value === 'text' && !label.value.trim()) throw new Error('Enter text or a chord name.')
  if (measure) return [{ target: measures.value[from.value - 1], text: label.value, role: role.value,
    placement: placement.value, staff: staff.value, offset: offset.value }]
  const rows = selection.value.map(target => {
    if (tool.value === 'fingering') return { target, digit: Number(notesDigits.value[target] || digit.value), hand: hand.value }
    if (tool.value === 'warning') return { target, circle: circle.value, accidental: accidental.value }
    if (tool.value === 'text') return { target, text: label.value, role: role.value, placement: placement.value }
    return { target }
  })
  return tool.value === 'melody_trace' ? rows.sort((a, b) => byScoreOrder(layer.value.targets, a, b)) : rows
}

function addGroup(measure = false) {
  if (!canEdit.value || syntax.value) return
  try {
    const items = entries(measure)
    if (!items.length || !items[0].target) throw new Error('Select a score address first.')
    if (tool.value === 'melody_trace' && items.length < 2) throw new Error('Select at least two notes for a melody.')
    const parts = splitAnnotationGroup({ ...currentTemplate(), items }, layer.value.targets)
    const next = [...groups.value]
    let selectedId = parts[0].id
    for (const part of parts) {
      const index = part.type === 'text' && part.items.every(item => item.role === 'chord')
        ? next.findIndex(group => group.page === part.page && group.type === 'text' && group.items.every(item => item.role === 'chord'))
        : -1
      if (index < 0) next.push(part)
      else {
        const existing = next[index]
        const entries = new Map(existing.items.map(item => [[item.target, item.staff, item.offset].join('|'), item]))
        for (const item of part.items) entries.set([item.target, item.staff, item.offset].join('|'), item)
        next[index] = { ...existing, items: [...entries.values()].sort((a, b) => byScoreOrder(layer.value.targets, a, b) ||
          beatNumber(a.offset ?? '') - beatNumber(b.offset ?? '')) }
        if (selectedId === part.id) selectedId = existing.id
      }
    }
    parse(format(layer.value, next), layer.value)
    changeGroups(next)
    selection.value = []
    selectedGroup.value = selectedId
    problem.value = ''
  } catch (error) {
    problem.value = error.message
  }
}

function appendToGroup() {
  if (!canEdit.value || syntax.value || !activeGroup.value || activeGroup.value.type !== tool.value) return
  try {
    const group = activeGroup.value
    const items = [...group.items, ...entries().filter(item => !group.items.some(old => old.target === item.target))]
    if (items.some(item => layer.value.targets[item.target].page !== group.page)) throw new Error('Select targets on the group’s page.')
    if (group.type === 'melody_trace') items.sort((a, b) => byScoreOrder(layer.value.targets, a, b))
    updateGroup(group.id, { items })
    selection.value = []
  } catch (error) {
    problem.value = error.message
  }
}

function updateGroup(id, change) {
  if (!canEdit.value || syntax.value) return
  if (proposals.value.some(group => group.id === id)) {
    proposals.value = proposals.value.map(group => group.id === id ? { ...group, ...change } : group)
  } else changeGroups(groups.value.map(group => group.id === id ? { ...group, ...change } : group))
}

function deleteGroup(id) {
  if (!canEdit.value || syntax.value) return
  if (proposals.value.some(group => group.id === id)) proposals.value = proposals.value.filter(group => group.id !== id)
  else changeGroups(groups.value.filter(group => group.id !== id))
  selectedGroup.value = ''
}

function repairPages() {
  try {
    const split = parse(raw.value, layer.value, false).flatMap(group => splitAnnotationGroup(group, layer.value.targets))
    changeGroups(split)
  } catch (error) {
    problem.value = error.message
  }
}

function locate(group) {
  void props.viewer?.locateAnnotation?.(group.items[0].target)?.catch(error => { problem.value = error.message })
}

async function save(batch = groups.value, acceptPreview = false) {
  if (!(acceptPreview ? canSave.value : canEdit.value) || syntax.value) return false
  saving.value = true
  problem.value = ''
  const url = endpoint.value, score = props.score, base = layer.value
  try {
    const checked = parse(format(base, batch), base)
    const result = await (await api(url, body('PUT', {
      score_revision: base.score_revision, kern_sha256: base.kern_sha256, revision: draftRevision.value, groups: checked,
    }))).json()
    if (props.score !== score || base !== layer.value) return false
    layer.value = { ...base, ...result }
    draftRevision.value = result.revision
    changeGroups(result.groups)
    message.value = 'Annotations saved.'
    return true
  } catch (error) {
    if (props.score === score && base === layer.value) problem.value = error.message
    return false
  } finally {
    saving.value = false
  }
}

function download() {
  const url = URL.createObjectURL(new Blob([raw.value], { type: 'text/tab-separated-values;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = props.score.title.replace(/[\\/:*?"<>|]/g, '_') + '.annotations.tsv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

async function importTsv(event) {
  const source = event.target.files[0]
  event.target.value = ''
  if (!source || !canEdit.value || syntax.value) return
  try {
    const fileGroups = parse(await source.text(), layer.value)
    const original = new Map(groups.value.map(group => [group.id, group]))
    const content = group => format(layer.value, [{ ...group, updated_at: null }])
    const changes = fileGroups.filter(group => !original.has(group.id) || content(original.get(group.id)) !== content(group))
    imported.value = changes.length ? changes.map(group => ({ group, conflict: original.has(group.id) })) : null
    useImported.value = changes.filter(group => !original.has(group.id)).map(group => group.id)
    message.value = changes.length ? '' : 'This file has no new annotations.'
    problem.value = ''
  } catch (error) {
    problem.value = error.message
  }
}

function applyImport() {
  const merged = new Map(groups.value.map(group => [group.id, group]))
  for (const { group } of imported.value) if (useImported.value.includes(group.id)) merged.set(group.id, group)
  changeGroups([...merged.values()])
  imported.value = null
}

async function openAssistant() {
  const index = layer.value
  const currentPage = Math.max(1, Number(props.currentPage) || 1)
  const usePage = number => {
    pageFrom.value = pageThrough.value = Math.max(1, Math.min(number, pageCount.value || number))
    customInstructions.value = null
  }
  usePage(currentPage)
  const timemap = await props.viewer?.getTimemap?.()?.catch(() => [])
  if (index && layer.value === index && pageFrom.value === pageThrough.value && pageFrom.value === currentPage &&
      customInstructions.value === null) {
    const firstMeasure = timemap?.find(event => event.page === currentPage && index.targets[event.measureOn])
    if (firstMeasure) usePage(index.targets[firstMeasure.measureOn].page)
  }
}

watch([() => artifact.value?.id, layer], () => {
  proposals.value = []
  removals.value = []
  excluded.value = []
  reviewProblem.value = ''
  if (!matchingLayer.value) return
  try {
    proposals.value = parse(format(layer.value, artifact.value.groups), layer.value)
    removals.value = layer.value.groups.filter(group => artifact.value.remove_group_ids?.includes(group.id))
  } catch (error) {
    reviewProblem.value = error.message
  }
}, { immediate: true })

async function suggest() {
  if (!canSend.value || progress.value) return
  const request = new AbortController()
  assistantRequest?.abort()
  assistantRequest = request
  submitting.value = true
  assistantProblem.value = ''
  const range = { start_page: pageFrom.value, end_page: pageThrough.value }
  try {
    const response = await api(endpoint.value + '/assist', body('POST', {
      thread: props.agentState.id, score_revision: layer.value.score_revision, ...range, hand: assistantHand.value,
      tasks: tasks.value, instructions: instructions.value.trim(), fingeringMode: fingeringMode.value,
    }, request.signal))
    const result = await response.json()
    if (!request.signal.aborted) emit('agent-run', result.run)
  } catch (error) {
    if (!request.signal.aborted) assistantProblem.value = error.message
  } finally {
    if (assistantRequest === request) submitting.value = false
  }
}

async function decideProposals(apply) {
  if (!artifact.value || reviewing.value || !endpoint.value || (apply && !preview.value)) return
  const { id } = artifact.value
  const thread = props.agentState.id
  const url = endpoint.value.replace(/\/annotations$/, '/chat/suggestion')
  reviewing.value = true
  reviewProblem.value = ''
  try {
    if (apply && !await save(proposedGroups.value, true)) {
      if (artifact.value?.id === id) reviewProblem.value = problem.value
      return
    }
    await api(url, body('POST', { thread, id, operation: 'annotate' }))
    if (artifact.value?.id === id) {
      proposals.value = []
      removals.value = []
      excluded.value = []
      emit('agent-refresh')
    }
  } catch (error) {
    if (artifact.value?.id === id) reviewProblem.value = error.message
  } finally {
    reviewing.value = false
  }
}

function editTsvKey(event) {
  if (event.key !== 'Tab' || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey || !canEdit.value) return
  event.preventDefault()
  const input = event.target
  input.setRangeText('	', input.selectionStart, input.selectionEnd, 'end')
  updateTsv(input.value)
}

function updateItem(group, index, change) {
  const items = group.items.map((item, i) => i === index ? { ...item, ...change } : item)
  try {
    parse(format(layer.value, [{ ...group, items }]), layer.value)
    updateGroup(group.id, { items })
    problem.value = ''
  } catch (error) { problem.value = error.message }
}

function handleShortcut(event) {
  if (event.key === 'Escape' && selection.value.length) {
    selection.value = []
    event.stopPropagation()
  }
  if ((event.metaKey || event.ctrlKey) && event.code === 'KeyS') {
    event.stopPropagation()
    event.preventDefault()
    void save()
  }
}

function inspectProposal(group) {
  filter.value = ''
  visible.value = true
  selectedGroup.value = group.id
  emit('inspect-group')
  locate(group)
}

defineExpose({ pick, selectGroup, openAssistant, saveStatus })
</script>

<template>
  <section v-show="open" class="annotation-panel" aria-label="Score annotations" @keydown="handleShortcut">
    <div class="annotation-panel-heading">
        <div class="annotation-actions">
          <strong>Annotations</strong>
          <span v-if="saveStatus" class="editor-save-label" :data-save-status="saveStatus">{{ saveStatus }}</span>
        </div>
      <div class="annotation-actions">
        <button class="icon-button" type="button" title="Import TSV" aria-label="Import TSV" :disabled="!canEdit || Boolean(syntax)" @click="file.click()"><Upload :size="16" /></button>
        <button class="icon-button" type="button" title="Download TSV" aria-label="Download TSV" :disabled="!layer" @click="download"><Download :size="16" /></button>
        <button class="secondary" type="button" :disabled="!canEdit || !isDirty || Boolean(syntax)" @click="save()">Save annotations</button>
      </div>
      <input ref="file" hidden type="file" accept=".tsv,text/tab-separated-values" @change="importTsv" />
    </div>
    <p v-if="loading" role="status">Loading score addresses…</p>
    <p v-else-if="!score.id">Save this score to My Library to add annotations.</p>
    <p v-else-if="blocked">Save the score or close the Kern suggestion to edit annotations.</p>
    <p v-if="problem" role="alert">{{ problem }} <button v-if="!layer" class="text-button" type="button" @click="load([score.id, score.revision])">Retry</button></p>
    <p v-if="message" role="status">{{ message }}</p>
    <div v-if="layer" class="annotation-editor">
      <div class="annotation-actions annotation-display" aria-label="Annotation display">
        <label><input v-model="visible" type="checkbox" /> Show annotations</label>
        <label>Filter <select v-model="filter"><option value="">All types</option><option v-for="(item, type) in types" :key="type" :value="type">{{ item.label }}</option></select></label>
      </div>
      <div class="annotation-actions annotation-display">
        <label>Text font <select :value="textFont" @change="emit('display-change', { annotationFont: $event.target.value })">
          <option v-for="(font, id) in textFonts" :key="id" :value="id">{{ font.label }}</option>
        </select></label>
        <label>Text size <select :value="textSize" @change="emit('display-change', { annotationSize: Number($event.target.value) })">
          <option v-for="size in textSizes" :key="size" :value="size">{{ size }} px</option>
        </select></label>
        <label>Fingering size <select :value="fingeringSize" @change="emit('display-change', { fingeringSize: Number($event.target.value) })">
          <option v-for="size in fingeringSizes" :key="size" :value="size">{{ size }} px</option>
        </select></label>
      </div>
      <div v-if="imported" class="annotation-fields">
        <strong>Review imported groups</strong>
        <label v-for="item in imported" :key="item.group.id"><input v-model="useImported" type="checkbox" :value="item.group.id" /> {{ item.conflict ? 'Replace' : 'Add' }} {{ item.group.id }} · Page {{ item.group.page }}</label>
        <div class="annotation-actions"><button class="primary" type="button" @click="applyImport">Import selected</button><button class="secondary" type="button" @click="imported = null">Cancel</button></div>
      </div>
      <details class="annotation-tools" :open="toolsOpen" @toggle="toolsOpen = $event.target.open">
        <summary><Pencil :size="14" /> Tools</summary>
        <fieldset :disabled="!canEdit || Boolean(syntax)" class="annotation-fields">
          <label>Tool <select :value="tool" @change="setTool($event.target.value)"><option v-for="(item, type) in types" :key="type" :value="type">{{ item.label }}</option></select></label>
          <label>Group color <input v-model="color" type="color" /></label>
          <label>Group description <textarea v-model="description" maxlength="2000" rows="2" /></label>
          <template v-if="tool === 'fingering'">
            <label>Hand <select v-model="hand"><option value="">Unspecified</option><option value="left">Left</option><option value="right">Right</option></select></label>
            <label>Default finger <input v-model.number="digit" type="number" min="1" max="5" /></label>
            <label v-for="id in selectedNotes" :key="id">{{ id }} <input v-model.number="notesDigits[id]" :aria-label="'Finger for ' + id" type="number" min="1" max="5" /></label>
          </template>
          <template v-else-if="tool === 'warning'">
            <label><input v-model="circle" type="checkbox" /> Circle note</label>
            <label>Accidental <select v-model="accidental"><option value="">None</option><option>♯</option><option>♭</option><option>♮</option></select></label>
          </template>
          <template v-else-if="tool === 'text'">
            <label>Content <textarea v-model="label" maxlength="2000" rows="2" /></label>
            <label>Kind <select v-model="role"><option value="text">Text</option><option value="chord">Chord</option></select></label>
            <label>Placement <select v-model="placement"><option value="above">Above</option><option value="below">Below</option></select></label>
            <details>
              <summary>Place at a beat</summary>
              <label>Measure <input v-model.number="from" type="number" min="1" :max="measures.length" /></label>
              <label>Staff <input v-model.number="staff" type="number" min="1" /></label>
              <label>Beat offset (quarter notes) <input v-model="offset" placeholder="0 or 1/2" /></label>
              <button class="secondary" type="button" @click="addGroup(true)">Add at beat</button>
            </details>
          </template>
          <p v-if="selection.length" role="status">{{ selection.length }} selected</p>
          <p v-else>{{ tool === 'box' ? 'Drag a box or tap notes on the score.' : 'Select targets on the score.' }}</p>
          <div class="annotation-actions">
            <button class="primary" type="button" :disabled="!selection.length" @click="addGroup()">Add group</button>
            <button v-if="activeGroup?.type === tool" class="secondary" type="button" :disabled="!selection.length" @click="appendToGroup">Add to group</button>
            <button v-if="selection.length" class="text-button" type="button" @click="selection = []">Clear selection</button>
          </div>
        </fieldset>
      </details>

      <div v-if="preview" class="annotation-tsv-section">
        <span>TSV changes</span>
        <pre class="annotation-tsv annotation-diff" aria-label="Annotation TSV changes" tabindex="0"><template
          v-for="(change, index) in tsvDiff" :key="index"><span
            :data-change="change.added ? 'add' : change.removed ? 'remove' : undefined">{{ change.value }}</span></template></pre>
      </div>
      <label v-else class="annotation-tsv-section">
        <span>TSV editor</span>
        <textarea class="annotation-tsv" spellcheck="false" aria-label="Annotation TSV" :value="raw" :readonly="!canEdit"
          @input="updateTsv($event.target.value)" @keydown="editTsvKey" />
      </label>
      <div v-if="syntax" role="alert">
        <p>{{ syntax }}</p>
        <button v-if="syntax.includes('belongs to page')" class="text-button" type="button" @click="repairPages">Split by page</button>
        <button class="text-button" type="button" @click="changeGroups(groups)">Restore last valid TSV</button>
      </div>

      <section v-if="activeGroup" class="annotation-fields" aria-label="Annotation group details">
        <div class="annotation-panel-heading">
          <strong>{{ types[activeGroup.type].label }} · Page {{ activeGroup.page }}</strong>
          <button class="icon-button" type="button" title="Close group details" aria-label="Close group details" @click="selectedGroup = ''"><X :size="14" /></button>
        </div>
        <small>{{ activeGroup.source === 'assistant' ? 'MuseAgent' : 'Manual' }}<template v-if="activeGroup.updated_at"> · {{ new Date(activeGroup.updated_at).toLocaleString() }}</template></small>
        <label>Color <input type="color" :value="activeGroup.color" :disabled="!canEdit || Boolean(syntax)" @input="updateGroup(activeGroup.id, {color: $event.target.value})" /></label>
        <label>Description <textarea :value="activeGroup.description" :readonly="!canEdit || Boolean(syntax)" maxlength="2000" rows="2" @input="updateGroup(activeGroup.id, {description: $event.target.value})" /></label>
        <details v-if="['fingering', 'text', 'warning'].includes(activeGroup.type)">
          <summary>Edit entries</summary>
          <fieldset v-for="(item, i) in activeGroup.items" :key="item.target + ':' + (item.offset ?? '')" class="annotation-fields"
            :disabled="!canEdit || Boolean(syntax)">
            <legend>{{ item.target }}</legend>
            <template v-if="activeGroup.type === 'fingering'">
              <label>Finger <select :value="item.digit" @change="updateItem(activeGroup, i, {digit: Number($event.target.value)})">
                <option v-for="finger in 5" :key="finger" :value="finger">{{ finger }}</option>
              </select></label>
              <label>Hand <select :value="item.hand" @change="updateItem(activeGroup, i, {hand: $event.target.value})">
                <option value="">Unspecified</option><option value="left">Left</option><option value="right">Right</option>
              </select></label>
            </template>
            <template v-else-if="activeGroup.type === 'text'">
              <label>Content <textarea :value="item.text" maxlength="2000" rows="2"
                @change="updateItem(activeGroup, i, {text: $event.target.value})" /></label>
              <label>Placement <select :value="item.placement" @change="updateItem(activeGroup, i, {placement: $event.target.value})">
                <option value="above">Above</option><option value="below">Below</option>
              </select></label>
            </template>
            <template v-else>
              <label><input :checked="item.circle" type="checkbox" @change="updateItem(activeGroup, i, {circle: $event.target.checked})" /> Circle note</label>
              <label>Accidental <select :value="item.accidental" @change="updateItem(activeGroup, i, {accidental: $event.target.value})">
                <option value="">None</option><option>♯</option><option>♭</option><option>♮</option>
              </select></label>
            </template>
          </fieldset>
        </details>
        <div class="annotation-actions"><button class="text-button" type="button" @click="locate(activeGroup)">Locate</button>
          <button class="text-button" type="button" :disabled="!canEdit || Boolean(syntax)" @click="deleteGroup(activeGroup.id)">Delete group</button></div>
      </section>

      <ul v-if="filteredGroups.length" class="annotation-groups" aria-label="Annotation groups">
        <li v-for="group in filteredGroups" :key="group.id">
          <button type="button" class="tree-row" :aria-pressed="selectedGroup === group.id" @click="selectGroup(group.id); locate(group)">
            <span class="annotation-swatch" :style="{background: group.color}"></span>{{ types[group.type].label }} · Page {{ group.page }} <span class="folder-count">{{ group.items.length }}</span>
          </button>
        </li>
      </ul>

    </div>
  </section>
  <Teleport v-if="composer" :to="composer">
    <form class="annotation-composer" aria-label="Generate annotations" @submit.prevent="suggest">
      <p v-if="!score.id">Save this score to My Library to generate annotations.</p>
      <p v-else-if="blocked">Save the score or close the Kern suggestion before generating annotations.</p>
      <p v-else-if="loading" role="status">Loading score pages…</p>
      <p v-else-if="!layer" role="alert">{{ problem || 'Score pages are unavailable.' }}
        <button class="text-button" type="button" @click="load([score.id, score.revision])">Retry</button>
      </p>
      <fieldset class="annotation-fields" :disabled="!canEdit || Boolean(syntax) || Boolean(progress)">
        <legend>Page range</legend>
        <div class="annotation-actions annotation-page-range">
          <label>From page <input v-model.number="pageFrom" type="number" min="1" :max="pageCount" required /></label>
          <label>Through page <input v-model.number="pageThrough" type="number" min="1" :max="pageCount" required /></label>
          <span v-if="pageCount">of {{ pageCount }}</span>
        </div>
        <p v-if="pageCount && !validPages">Choose a range from page 1 to {{ pageCount }}.</p>
        <div class="annotation-actions">
          <label><input v-model="tasks" type="checkbox" value="identify_chords" /> Chords</label>
          <label><input v-model="tasks" type="checkbox" value="trace_melody" /> Melody</label>
          <label><input v-model="tasks" type="checkbox" value="suggest_fingering" /> Fingering</label>
        </div>
        <div v-if="tasks.includes('suggest_fingering')" class="annotation-actions">
          <label>Fingering <select v-model="fingeringMode"><option value="difficult_passages">Difficult passages</option><option value="full_range">Full pages</option></select></label>
          <label>Hand <select v-model="assistantHand"><option value="">Both</option><option value="left">Left</option><option value="right">Right</option></select></label>
        </div>
        <label>Instructions <textarea v-model="instructions" @keydown.enter="submitOnEnter" maxlength="4000" rows="3" /></label>
        <button v-if="customInstructions !== null" class="text-button" type="button" @click="customInstructions = null">Reset prompt</button>
      </fieldset>
      <p v-if="isDirty">Save the annotation draft before generating.</p>
      <p v-if="assistantProblem" role="alert">{{ assistantProblem }}</p>
      <div class="annotation-actions">
        <button class="primary" type="submit" :disabled="!canSend || Boolean(progress)">Send</button>
        <button v-if="progress" class="secondary" type="button" @click="emit('agent-stop')">Cancel</button>
      </div>
    </form>
  </Teleport>
  <Teleport v-if="review && artifact" :to="review">
    <section class="annotation-review" aria-label="Annotation changes">
      <p v-if="reviewMessage" role="status">{{ reviewMessage }}</p>
      <details v-if="preview">
        <summary>Annotation changes</summary>
        <p v-if="groupOrder">Group order updated.</p>
        <div v-for="group in [...proposals, ...removals]" :key="group.id" class="annotation-actions">
          <span v-if="artifact.atomic" class="annotation-swatch" :style="{background: group.color}"></span>
          <label><input v-if="!artifact.atomic" type="checkbox" :checked="!excluded.includes(group.id)" @change="excluded = $event.target.checked ? excluded.filter(id => id !== group.id) : [...excluded, group.id]" />
            {{ removals.some(item => item.id === group.id) ? 'Remove' : groups.some(item => item.id === group.id) ? 'Replace' : 'Add' }} ·
            {{ types[group.type].label }} · Page {{ group.page }}
            <template v-if="recolored.has(group.id)"> · <code>{{ recolored.get(group.id) }}</code> → <code>{{ group.color }}</code></template>
            <template v-if="group.type === 'text'"> · {{ group.items.map(item => item.text).join(' · ') }}</template>
          </label>
          <button class="text-button" type="button" @click="inspectProposal(group)">Inspect</button>
        </div>
      </details>
      <div class="annotation-actions">
        <button class="primary" type="button" :disabled="!preview || !canSave || reviewing || (!changedIds.size && !groupOrder)" @click="decideProposals(true)">Apply annotations</button>
        <button class="secondary" type="button" :disabled="reviewing" @click="decideProposals(false)">Revert annotations</button>
      </div>
    </section>
  </Teleport>
</template>
