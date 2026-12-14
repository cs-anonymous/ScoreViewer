<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, Maximize, Minimize, Plus, Send, Trash2, X } from '@lucide/vue'
import { agentApi } from './agentApi.js'
import { submitOnEnter } from './agentContext.js'
import { renderAgentMarkdown } from './agentMarkdown.js'
import PageProgress from './PageProgress.vue'

const props = defineProps({
  endpoint: String, pageNumber: Number, totalPages: Number, prompt: { type: String, default: '' },
  text: String, revision: String, ready: Boolean, dirty: Boolean, busy: Boolean, preview: Object, review: Object,
  mode: { type: String, default: 'omr' }, guidance: String,
  renderPerformance: Function, commitSuggestion: Function,
  customComposer: Boolean, dock: Object, open: Boolean, expanded: Boolean, standalone: Boolean, retryRecognition: Boolean,
  selectedThread: String, resourceTitle: String,
})
const emit = defineEmits([
  'preview', 'decide', 'response', 'page-saved', 'select-page', 'locate', 'open-score', 'thread', 'toggle', 'expand', 'open-agent', 'deleted',
])
const operationTitles = { edit: 'Edit', form: 'Form analysis', synthesize: 'Synthesize', review: 'Review pages' }
const editPrompt = '请按以下要求修改当前乐谱，保留其余记谱内容，并提供可预览的修改建议。\n\n修改要求：'
const formPrompt = '请分析当前乐谱的曲式。先概述整体曲式与主调，再用 Markdown 表格列出段落、乐句的小节范围及主要调性变化。结合主题重复、对比、再现或终止式说明划分依据，并指出有歧义的边界。'
const formAnnotationPrompt = `请同时用 Annotation 把曲式标到谱内，每个有标注的页面合成一组。
按实际曲式标记段落和起止小节，如 A、B、A′、Coda。乐句用 ①②③ 编号，每个段落重新编号。请以完整乐句划分，默认每句至少 4 小节。若第 1–6 小节是一个完整乐句，就合为一句，避免把动机拆成多个乐句。
段落和乐句标在起始 measure 上，并写明范围。序号后可以用短词描述内容。段落和首句同时开始时合成一条，如「A(1-14) ①(1-6)开头」。单乐句的 Coda 只标段落与范围。跨页时页首不加「B 续」等续标。
有分析意义的变化可用简洁文字标在实际音符上方或下方。若怀疑第 6 小节有 B♭ 低音，请先核实当前乐谱，再将「B♭ 低音」标在对应音符附近。`
const input = ref('')
const annotateForm = ref(false)
const chatDraft = ref('')
const composerInput = ref(null)
const operation = ref('ask')
const scope = ref('project')
const fromPage = ref(1)
const throughPage = ref(props.totalPages)
const state = ref(null)
const run = ref('')
const delta = ref('')
const activity = ref([])
const streamedPages = ref(null)
const deciding = ref(false)
const submitting = ref(false)
const synthesizing = ref(false)
const problem = ref('')
const transcript = ref(null)
const selected = ref(props.selectedThread || '')
const visible = computed(() => props.standalone || props.open)
const activeReview = computed(() => state.value?.project_review)
const annotationPages = computed(() => {
  const latest = state.value?.run
  const current = run.value || latest?.id
  const persisted = latest?.id === current ? latest?.page_progress : null
  const streamed = streamedPages.value?.id === current ? streamedPages.value : null
  const progress = (streamed?.seq ?? -1) > (persisted?.seq ?? -1) ? streamed : persisted
  if (!progress) return []
  const stopped = latest?.id === current && latest?.state === 'failed'
  return progress.statuses.map((status, index) => ({
    number: progress.start + index,
    status: stopped && ['queued', 'running'].includes(status) ? 'stopped' : status,
  }))
})
const pending = computed(() => submitting.value || Boolean(run.value))
const canStop = computed(() => run.value && !['synthesize', 'transcoda'].includes(state.value?.run?.operation))
const canChangeThread = computed(() => !(props.busy || deciding.value || submitting.value))
const stale = computed(() => props.ready && state.value?.suggestion && !props.preview &&
  (state.value.suggestion.base !== props.text || (state.value.suggestion.revision && state.value.suggestion.revision !== props.revision)))
const projectScope = computed(() => operation.value === 'review')
const currentReview = computed(() => props.review || activeReview.value)
const reviewBlocksSend = computed(() => currentReview.value?.blocks_new_review)
const validRange = computed(() => !projectScope.value || scope.value !== 'range' || (
  Number.isInteger(fromPage.value) && Number.isInteger(throughPage.value) &&
  fromPage.value >= 1 && fromPage.value <= throughPage.value && throughPage.value <= props.totalPages
))
const requiresScore = computed(() => ['omr', 'reader', 'melody'].includes(props.mode))
const formEdits = computed(() => operation.value === 'form' && annotateForm.value)
const messageLimit = computed(() => formEdits.value ? 3998 - formAnnotationPrompt.length : 4000)
const canSend = computed(() => Boolean(input.value.trim() && state.value?.id && state.value?.available && !pending.value &&
  !props.busy && validRange.value && input.value.trim().length <= messageLimit.value &&
  (!formEdits.value || (props.revision && !props.dirty && !props.preview)) &&
  (operation.value !== 'edit' || input.value.trim() !== editPrompt) && (projectScope.value ?
    !props.dirty && !props.preview && !reviewBlocksSend.value : !requiresScore.value || props.ready)))
const canSynthesize = computed(() => Boolean(props.renderPerformance && state.value?.inspire_available &&
  props.ready && !props.preview && !props.busy && !pending.value && !synthesizing.value))

let source
let stateRequest
let reviewTimer

function closeEvents() {
  source?.close()
  source = undefined
}

function maybePreview() {
  const suggestion = state.value?.suggestion
  if (!props.standalone && props.mode !== 'melody' && visible.value && props.ready && suggestion && !stale.value &&
      !props.preview && suggestion.base === props.text) emit('preview', suggestion)
}

async function readState() {
  if (!props.endpoint || !visible.value) return
  stateRequest?.abort()
  const request = new AbortController()
  stateRequest = request
  const url = new URL(props.endpoint, location.origin)
  if (props.endpoint.includes('/local-') && props.resourceTitle) url.searchParams.set('local_title', props.resourceTitle)
  if (selected.value) url.searchParams.set('thread', selected.value)
  try {
    const result = await agentApi(url, { signal: request.signal })
    if (request.signal.aborted) return
    state.value = result
    selected.value = result.id
    emit('thread', result)
    if (result.run?.state === 'running') track(result.run.id)
    else if (result.run?.id !== run.value || !source) {
      run.value = ''
      delta.value = ''
      if (result.run?.error) problem.value = result.run.error
    }
    maybePreview()
    clearTimeout(reviewTimer)
    if (['queued', 'running'].includes(result.project_review?.status)) reviewTimer = setTimeout(readState, 1200)
  } catch (error) {
    if (!request.signal.aborted) problem.value = error.message
  }
}

function track(id) {
  if (!visible.value || (run.value === id && source)) return
  closeEvents()
  problem.value = ''
  run.value = id
  delta.value = ''
  activity.value = []
  const stream = new EventSource('/api/agent/runs/' + encodeURIComponent(id) + '/events')
  source = stream
  stream.onmessage = async ({ data, lastEventId }) => {
    if (source !== stream) return
    const event = JSON.parse(data)
    if (event.type === 'annotation-progress') {
      streamedPages.value = { ...event, id, seq: Number(lastEventId) }
    }
    if (event.type === 'text') delta.value += event.text
    if (event.type === 'page-saved') emit('page-saved', event)
    if (event.type === 'progress' || event.type === 'tool') {
      const label = event.label || event.message
      const entry = { label, status: event.status || '' }
      const previous = activity.value.findLastIndex(item => item.label === label && item.status === 'running')
      if (previous >= 0 && entry.status === 'completed') activity.value.splice(previous, 1, entry)
      else activity.value.push(entry)
    }
    if (event.type === 'review') {
      emit('response')
      void readState()
    }
    if (event.type === 'error') problem.value = event.message
    if (event.type === 'done') {
      closeEvents()
      run.value = ''
      await readState()
      emit('response')
    }
  }
  stream.onerror = () => {
    if (source === stream && stream.readyState === EventSource.CLOSED) {
      closeEvents()
      void readState()
    }
  }
}

async function send() {
  if (!canSend.value) return
  const question = input.value.trim()
  const endpoint = props.endpoint
  const thread = state.value.id
  submitting.value = true
  problem.value = ''
  input.value = ''
  const pageRange = projectScope.value && scope.value !== 'project'
    ? scope.value === 'page' ? { start_page: props.pageNumber, end_page: props.pageNumber }
      : { start_page: fromPage.value, end_page: throughPage.value }
    : undefined
  try {
    const result = await agentApi(endpoint, { method: 'POST', data: {
      thread, question: formEdits.value ? question + '\n\n' + formAnnotationPrompt : question, operation: operation.value,
      annotate_form: formEdits.value || undefined,
      kern: requiresScore.value && !projectScope.value ? props.text : undefined,
      revision: !projectScope.value ? props.revision : undefined,
      page_range: pageRange,
    } })
    if (selected.value === thread && props.endpoint === endpoint) {
      track(result.run)
      void readState()
    }
  } catch (error) {
    if (selected.value === thread) {
      problem.value = error.message
      if (!input.value) input.value = question
    }
  } finally {
    submitting.value = false
  }
}

function select(thread) {
  if (thread === selected.value) return
  if (props.preview) emit('decide', false)
  selected.value = thread
  state.value = null
  closeEvents()
  streamedPages.value = null
  run.value = ''
  delta.value = ''
  activity.value = []
  problem.value = ''
  operation.value = 'ask'
  input.value = ''
  chatDraft.value = ''
  void readState()
}

async function create() {
  if (!state.value || props.busy) return
  try {
    const thread = await agentApi('/api/agent/threads', { method: 'POST', data: {
      scope: state.value.scope, resource: state.value.resource,
      local_title: state.value.resource.startsWith('local-') ? props.resourceTitle : undefined,
    } })
    select(thread.id)
  } catch (error) {
    problem.value = error.message
  }
}

async function decide(accepted) {
  const review = props.preview ?? state.value?.suggestion
  if (!review || deciding.value || props.busy) return
  deciding.value = true
  const url = new URL(props.endpoint, location.origin)
  url.pathname += '/suggestion'
  const thread = state.value.id
  try {
    if (accepted && props.preview?.id === review.id) await props.commitSuggestion?.(review, thread)
    if (!accepted || props.mode !== 'omr') {
      await agentApi(url, { method: 'POST', data: { thread, id: review.id } })
    }
    if (!accepted) emit('decide', false)
    void readState()
  } catch (error) {
    problem.value = error.message
  } finally {
    deciding.value = false
  }
}

async function setOperation(action) {
  if (operation.value === 'ask') chatDraft.value = input.value
  operation.value = action
  if (action === 'ask') input.value = chatDraft.value
  else if (action === 'form') {
    input.value = formPrompt
    annotateForm.value = false
  }
  else if (action === 'edit') input.value = editPrompt
  else if (action === 'review') {
    scope.value = 'project'
    throughPage.value = props.totalPages
    input.value = props.prompt
  }
  await nextTick()
  composerInput.value?.focus()
  if (action === 'edit') composerInput.value?.setSelectionRange(input.value.length, input.value.length)
}

function openReview() {
  if (!visible.value) emit('toggle', true)
  setOperation('review')
}

async function stop() {
  if (!run.value) return
  try {
    await agentApi('/api/agent/runs/' + encodeURIComponent(run.value) + '/cancel', { method: 'POST' })
  } catch (error) {
    problem.value = error.message
  }
}

async function recognize() {
  if (!state.value || pending.value) return
  const thread = state.value.id
  problem.value = ''
  submitting.value = true
  try {
    const result = await agentApi(props.endpoint, { method: 'POST', data: {
      thread, question: 'Retry Transcoda recognition', operation: 'transcoda',
    } })
    if (selected.value === thread) {
      track(result.run)
      emit('response')
      void readState()
    }
  } catch (error) {
    problem.value = error.message
  } finally {
    submitting.value = false
  }
}

async function deleteConversation() {
  const active = state.value
  if (!active || !canChangeThread.value || pending.value ||
      !window.confirm(`Delete “${active.title}” and its messages?`)) return
  try {
    await agentApi('/api/agent/threads/' + encodeURIComponent(active.id), { method: 'DELETE' })
    if (selected.value !== active.id) return
    if (props.selectedThread === active.id) emit('deleted', active.id)
    select(active.threads.find(thread => thread.id !== active.id)?.id || '')
  } catch (error) {
    problem.value = error.message
  }
}

function clickMessage(event) {
  const link = event.target.closest('a[data-agent-link]')
  if (!link) return
  event.preventDefault()
  if (props.busy) return
  void followLink(new URL(link.dataset.agentLink))
}

async function followLink(url) {
  const query = url.searchParams
  if (url.hostname === 'score' && ['reader', 'melody', 'library'].includes(props.mode)) {
    emit('open-score', query.get('id'))
  } else if (url.hostname === 'kern' && props.mode === 'reader') {
    const [line, field, note] = ['line', 'field', 'note'].map(name => Number(query.get(name)))
    const signature = query.get('signature')
    if (Number.isInteger(line) && line > 0 && Number.isInteger(field) && field >= 0 &&
        Number.isInteger(note) && note >= 0 && /^[a-f0-9]{16}$/.test(signature || '')) {
      emit('locate', { line, field, note, signature })
    }
  } else if (url.hostname === 'inspire' && query.has('signature')) {
    await synthesize(query.get('signature'))
  }
}

async function synthesize(signature, confirmed = false) {
  if (!canSynthesize.value) return
  problem.value = ''
  synthesizing.value = true
  try {
    const launched = await props.renderPerformance(signature, state.value.id, confirmed)
    if (launched) track(launched)
  } catch (error) {
    problem.value = error.message
  } finally {
    synthesizing.value = false
    void readState()
  }
}

defineExpose({ openReview, readState, track, stop })
watch(() => props.selectedThread, id => { if (id) select(id) })
watch([visible, () => props.endpoint], ([open], previous) => {
  if (!open) {
    stateRequest?.abort()
    closeEvents()
    clearTimeout(reviewTimer)
    run.value = ''
    delta.value = ''
    return
  }
  if (previous?.[1] !== props.endpoint) {
    problem.value = ''
    state.value = null
  }
  void readState()
}, { immediate: true })
watch([() => props.ready, () => props.text], maybePreview)
watch(() => props.review?.pages?.map(page => page.status).join(','), () => {
  if (visible.value) void readState()
})
watch([() => state.value?.messages, delta, activity], async () => {
  await nextTick()
  if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
}, { deep: true })
onBeforeUnmount(() => {
  closeEvents()
  stateRequest?.abort()
  clearTimeout(reviewTimer)
})
</script>

<template>
  <Teleport v-if="dock || standalone" :to="dock || 'body'" :disabled="standalone">
    <section v-if="visible" class="agent-chat" aria-label="MuseAgent" @keydown.esc.stop="!standalone && emit('toggle', false)">
      <header class="agent-chat-header">
        <div><h2>MuseAgent</h2><p v-if="guidance">{{ guidance }}</p></div>
        <div v-if="!standalone" class="agent-chat-buttons">
          <button v-if="state" type="button" class="icon-button" title="Open in Agent workspace"
            aria-label="Open in Agent workspace" @click="emit('open-agent', state.id)"><ArrowUpRight :size="17" /></button>
          <button type="button" class="icon-button" :title="expanded ? 'Restore sidebar' : 'Expand MuseAgent'"
            :aria-label="expanded ? 'Restore sidebar' : 'Expand MuseAgent'" @click="emit('expand')">
            <Minimize v-if="expanded" :size="17" /><Maximize v-else :size="17" />
          </button>
          <button type="button" class="icon-button" title="Close MuseAgent" aria-label="Close MuseAgent"
            @click="emit('toggle', false)"><X :size="18" /></button>
        </div>
      </header>

      <div v-if="!standalone && state" class="agent-chat-picker">
        <select :value="selected" aria-label="Current conversation" :disabled="!canChangeThread"
          @change="select($event.target.value)">
          <option v-for="thread in state.threads" :key="thread.id" :value="thread.id">
            {{ thread.title }}
          </option>
        </select>
        <button type="button" class="icon-button" title="New conversation" aria-label="New conversation"
          :disabled="!canChangeThread" @click="create"><Plus :size="18" /></button>
        <button type="button" class="icon-button agent-delete" title="Delete conversation" aria-label="Delete conversation"
          :disabled="!canChangeThread || pending" @click="deleteConversation"><Trash2 :size="16" /></button>
      </div>

      <div ref="transcript" class="agent-chat-history" role="log" aria-label="Conversation">
        <p v-if="!state?.messages.length && !pending" class="agent-chat-empty">{{ state ? 'Start a conversation.' : 'Opening conversation…' }}</p>
        <div v-for="message in state?.messages || []" :key="message.id" class="agent-bubble" :data-role="message.role">
          <button v-if="message.page" type="button" class="text-button" :disabled="busy"
            @click="emit('select-page', message.page)">Page {{ message.page }}</button>
          <div v-if="message.role === 'assistant'" class="agent-markdown" @click="clickMessage"
            v-html="renderAgentMarkdown(message.page ? message.text.replace(/^Page \d+/, '').trimStart() : message.text)" />
          <div v-else>{{ message.text }}</div>
        </div>
        <ul v-if="activity.length" class="agent-activity" aria-label="Agent activity">
          <li v-for="(event, index) in activity" :key="index">{{ event.label }}{{ event.status === 'running' ? '…' : event.status === 'completed' ? ' ✓' : '' }}</li>
        </ul>
        <div v-if="delta" class="agent-bubble agent-markdown" data-role="assistant" @click="clickMessage" v-html="renderAgentMarkdown(delta)" />
        <p v-else-if="pending && !activity.length && !annotationPages.length && !activeReview" role="status">Waiting for MuseAgent…</p>
      </div>

      <PageProgress v-if="annotationPages.length" class="agent-page-progress" :pages="annotationPages"
        operation="Annotation progress" running-label="Annotating" />
      <PageProgress v-if="standalone && activeReview" class="agent-page-progress" :pages="activeReview.pages"
        operation="Review progress" running-label="Reviewing" />

      <div v-if="preview || (!standalone && stale)" class="agent-chat-decisions">
        <template v-if="preview">
          <button type="button" class="primary" :disabled="busy || deciding" @click="decide(true)">{{ mode === 'omr' ? 'Apply' : 'Apply to editor' }}</button>
          <button type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">Revert</button>
        </template>
        <button v-else type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">
          Dismiss outdated suggestion
        </button>
      </div>
      <slot name="review-actions" />
      <p v-if="problem" role="alert" class="agent-chat-error">{{ problem }}</p>
      <div v-show="customComposer" class="agent-chat-composer"><slot name="composer" /></div>
      <form v-if="!customComposer && state?.context_available !== false" class="agent-chat-form"
        @submit.prevent="operation === 'synthesize' ? synthesize(undefined, true) : send()">
        <label v-if="operation === 'review'">Review scope
          <select v-model="scope">
            <option value="project">Project (all pages by default)</option>
            <option value="range">Page range</option>
            <option value="page">Page {{ pageNumber }}</option>
          </select>
        </label>
        <div v-if="scope === 'range' && operation === 'review'" class="agent-chat-range">
          <label>From <input v-model.number="fromPage" type="number" min="1" :max="totalPages" required /></label>
          <label>Through <input v-model.number="throughPage" type="number" min="1" :max="totalPages" required /></label>
        </div>
        <div v-if="operation !== 'ask'" class="agent-chat-actions">
          <strong>{{ operationTitles[operation] }}</strong>
          <button type="button" class="text-button" @click="setOperation('ask')">Back to chat</button>
        </div>
        <p v-if="operation === 'synthesize'">Generate an expressive MIDI performance from the current score with INSPIRE and save it in My Library.</p>
        <label v-if="operation === 'form'" class="agent-form-option">
          <input v-model="annotateForm" type="checkbox" /> Modify score with annotations
        </label>
        <textarea v-if="operation !== 'synthesize'" ref="composerInput" v-model="input" @keydown.enter="submitOnEnter"
          :rows="['review', 'form'].includes(operation) ? 5 : 3" :maxlength="messageLimit"
          :aria-label="operation === 'review' ? 'Review instructions' : 'Message'" />
        <p v-if="state && !state.available && operation !== 'synthesize'">Connect a model on the server to use MuseAgent.</p>
        <p v-else-if="!validRange">Choose a range from 1 to {{ totalPages }}.</p>
        <p v-else-if="projectScope && dirty">Save your edits before starting a project review.</p>
        <p v-else-if="formEdits && (!revision || dirty || preview)">Save the score and resolve any Kern preview before adding form annotations.</p>
        <div v-if="operation === 'ask'" class="agent-chat-actions">
          <button v-if="!standalone && mode === 'reader'" type="button" class="text-button"
            :disabled="!ready || busy || Boolean(preview)" @click="setOperation('edit')">Edit</button>
          <slot name="actions" />
          <button v-if="renderPerformance && state?.inspire_available" type="button" class="text-button"
            :disabled="!canSynthesize" @click="setOperation('synthesize')">Synthesize</button>
          <button v-if="!standalone && mode === 'reader'" type="button" class="text-button"
            :disabled="!ready || busy" @click="setOperation('form')">Form analysis</button>
          <button v-if="!standalone && mode === 'omr'" type="button" class="text-button"
            :disabled="!totalPages || busy" @click="openReview">Review pages</button>
          <button v-if="retryRecognition" type="button" class="text-button"
            :disabled="pending || busy" @click="recognize">Retry Transcoda</button>
        </div>
        <div class="agent-chat-actions agent-chat-send">
          <button v-if="canStop" type="button" class="secondary" @click="stop">Stop</button>
          <button v-if="operation === 'synthesize'" type="submit" class="primary" :disabled="!canSynthesize">Synthesize with INSPIRE</button>
          <button v-else type="submit" class="primary" :disabled="!canSend"><Send :size="16" /> Send</button>
        </div>
      </form>
    </section>
  </Teleport>
</template>

<style scoped>
.agent-chat { background: var(--paper); display: flex; flex-direction: column; height: 100%; min-height: 0; min-width: 0; }
.agent-chat-header, .agent-chat-picker { display: flex; align-items: center; justify-content: space-between; padding: .55rem .8rem; gap: .4rem; border-bottom: 1px solid var(--line); }
.agent-chat-header h2 { font-size: 1rem; }
.agent-chat-header p, .agent-chat-empty { color: var(--muted); font-size: .82rem; overflow-wrap: anywhere; }
.agent-chat-buttons { display: flex; flex-shrink: 0; }
.agent-chat-picker select { flex: 1; min-width: 0; }
.agent-chat-history { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; align-items: start; gap: .5rem; padding: .8rem; }
.agent-chat-history > p, .agent-bubble { font-size: .88rem; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; max-width: min(100%, 76ch); }
.agent-chat-history [data-role] { background: var(--pale); border-radius: 9px; padding: .5rem .65rem; }
.agent-markdown { white-space: normal; }
.agent-markdown :deep(p), .agent-markdown :deep(pre), .agent-markdown :deep(ul),
.agent-markdown :deep(ol), .agent-markdown :deep(blockquote), .agent-markdown :deep(table) { margin: 0 0 .55rem; }
.agent-markdown :deep(:last-child) { margin-bottom: 0; }
.agent-markdown :deep(h1), .agent-markdown :deep(h2), .agent-markdown :deep(h3) { font-size: 1em; margin: .45rem 0 .2rem; }
.agent-markdown :deep(a) { color: var(--brand); text-decoration: underline; }
.agent-markdown :deep(pre), .agent-markdown :deep(table) { display: block; max-width: 100%; overflow: auto; }
.agent-markdown :deep(code) { background: #dce8fa; border-radius: 3px; padding: .08rem .2rem; }
.agent-markdown :deep(pre code) { display: block; padding: .5rem; }
.agent-markdown :deep(th), .agent-markdown :deep(td) { padding: .2rem .4rem; border: 1px solid var(--line); }
.agent-markdown :deep(blockquote) { border-left: 3px solid var(--line); padding-left: .5rem; }
.agent-chat-history [data-role="user"] { align-self: end; background: #f1eaf9; }
.agent-activity { color: var(--muted); list-style: none; font-size: .8rem; margin: 0; padding: 0; }
.agent-chat-composer, .agent-chat-form { flex: 0 1 auto; max-height: 73%; overflow: auto; border-top: 1px solid var(--line); }
.agent-chat-form { display: grid; gap: .45rem; padding: .65rem; font-size: .83rem; }
.agent-chat-form label, .agent-chat-actions { display: flex; align-items: center; gap: .45rem; flex-wrap: wrap; }
.agent-chat-range { display: flex; flex-wrap: wrap; gap: .4rem .8rem; }
.agent-chat-range input { width: 4rem; }
.agent-chat-form textarea { width: 100%; max-height: 25dvh; resize: vertical; font: inherit; border: 1px solid var(--line); border-radius: 7px; padding: .45rem; }
.agent-chat-form label { justify-content: space-between; }
.agent-chat-form .agent-form-option { justify-content: flex-start; }
.agent-chat-send { justify-content: flex-end; }
.agent-chat-decisions { display: flex; flex-wrap: wrap; gap: .4rem; padding: .4rem .65rem; }
.agent-page-progress { flex-shrink: 0; padding: .45rem .65rem; border-top: 1px solid var(--line); }
.agent-chat-error { font-size: .82rem; color: #a33d35; padding: .4rem .65rem; }
</style>
