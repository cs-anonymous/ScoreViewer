<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, Check, Maximize, Minimize, Plus, Send, Sparkles, Square, Trash2, Undo2, X } from '@lucide/vue'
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
const language = inject('language')
const zh = computed(() => language.value === 'zh')
const operationTitles = computed(() => zh.value
  ? { edit: '编辑', form: '曲式分析', synthesize: '合成演奏', review: '校订乐谱' }
  : { edit: 'Edit', form: 'Form analysis', synthesize: 'Synthesize', review: 'Review pages' })
const greeting = computed(() => {
  if (state.value?.context_available === false) return zh.value ? '无法访问这段对话关联的内容。' : 'The linked content is unavailable.'
  switch (props.mode) {
    case 'library': return zh.value ? '想找哪位作曲家的作品？' : 'Whose music are you looking for?'
    case 'omr': return zh.value ? '想核对哪一页的识谱结果？' : 'Which page would you like to check?'
    case 'melody':
    case 'reader': return zh.value ? '想了解这首曲子的哪一部分？' : 'What would you like to explore in this score?'
    default: return zh.value ? '今天想聊点什么？' : 'What would you like to discuss?'
  }
})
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
  if (!active || !canChangeThread.value || pending.value) return
  if (!window.confirm(zh.value ? `删除“${active.title}”及全部消息？` : `Delete “${active.title}” and its messages?`)) return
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
    <section v-if="visible" class="agent-chat" :aria-label="zh ? 'MuseAgent 助手' : 'MuseAgent'" @keydown.esc.stop="!standalone && emit('toggle', false)">
      <header v-if="!standalone" class="agent-chat-header">
        <div class="agent-chat-title">
          <h2><Sparkles :size="18" />MuseAgent</h2>
          <p v-if="guidance && mode !== 'library'" :title="guidance">{{ guidance }}</p>
        </div>
        <div class="agent-chat-buttons">
          <button v-if="state" type="button" class="icon-button" :title="zh ? '在助手工作区打开' : 'Open in Agent workspace'"
            :aria-label="zh ? '在助手工作区打开' : 'Open in Agent workspace'" @click="emit('open-agent', state.id)"><ArrowUpRight :size="17" /></button>
          <button type="button" class="icon-button" :title="expanded ? (zh ? '恢复侧栏' : 'Restore sidebar') : (zh ? '展开助手' : 'Expand MuseAgent')"
            :aria-label="expanded ? (zh ? '恢复侧栏' : 'Restore sidebar') : (zh ? '展开助手' : 'Expand MuseAgent')" @click="emit('expand')">
            <Minimize v-if="expanded" :size="17" /><Maximize v-else :size="17" />
          </button>
          <button type="button" class="icon-button" :title="zh ? '关闭助手' : 'Close MuseAgent'" :aria-label="zh ? '关闭助手' : 'Close MuseAgent'"
            @click="emit('toggle', false)"><X :size="18" /></button>
        </div>
      </header>

      <div v-if="!standalone && state" class="agent-chat-picker">
        <select :value="selected" :aria-label="zh ? '当前对话' : 'Current conversation'" :disabled="!canChangeThread"
          @change="select($event.target.value)">
          <option v-for="thread in state.threads" :key="thread.id" :value="thread.id">
            {{ thread.title }}
          </option>
        </select>
        <button type="button" class="icon-button" :title="zh ? '新建对话' : 'New conversation'" :aria-label="zh ? '新建对话' : 'New conversation'"
          :disabled="!canChangeThread" @click="create"><Plus :size="18" /></button>
        <button type="button" class="icon-button agent-delete" :title="zh ? '删除对话' : 'Delete conversation'" :aria-label="zh ? '删除对话' : 'Delete conversation'"
          :disabled="!canChangeThread || pending" @click="deleteConversation"><Trash2 :size="16" /></button>
      </div>

      <div ref="transcript" class="agent-chat-history" role="log" :aria-label="zh ? '对话' : 'Conversation'">
        <div v-if="!state?.messages.length && !pending && !problem" class="agent-chat-empty">
          <Sparkles :size="28" :stroke-width="1.5" />
          <p>{{ state ? greeting : (zh ? '正在打开对话…' : 'Opening conversation…') }}</p>
        </div>
        <div v-for="message in state?.messages || []" :key="message.id" class="agent-bubble" :data-role="message.role">
          <button v-if="message.page" type="button" class="text-button" :disabled="busy"
            @click="emit('select-page', message.page)">{{ zh ? '第 ' + message.page + ' 页' : 'Page ' + message.page }}</button>
          <div v-if="message.role === 'assistant'" class="agent-markdown" @click="clickMessage"
            v-html="renderAgentMarkdown(message.page ? message.text.replace(/^Page \d+/, '').trimStart() : message.text)" />
          <div v-else>{{ message.text }}</div>
        </div>
        <ul v-if="activity.length" class="agent-activity" :aria-label="zh ? '助手任务进度' : 'Agent activity'">
          <li v-for="(event, index) in activity" :key="index">{{ event.label }}{{ event.status === 'running' ? '…' : event.status === 'completed' ? ' ✓' : '' }}</li>
        </ul>
        <div v-if="delta" class="agent-bubble agent-markdown" data-role="assistant" @click="clickMessage" v-html="renderAgentMarkdown(delta)" />
        <p v-else-if="pending && !activity.length && !annotationPages.length && !activeReview" role="status">{{ zh ? '正在等待 MuseAgent 回复…' : 'Waiting for MuseAgent…' }}</p>
      </div>

      <PageProgress v-if="annotationPages.length" class="agent-page-progress" :pages="annotationPages"
        :operation="zh ? '标注进度' : 'Annotation progress'" :running-label="zh ? '标注中' : 'Annotating'" />
      <PageProgress v-if="standalone && activeReview" class="agent-page-progress" :pages="activeReview.pages"
        :operation="zh ? '校订进度' : 'Review progress'" :running-label="zh ? '校订中' : 'Reviewing'" />

      <div v-if="preview || (!standalone && stale)" class="agent-chat-decisions">
        <template v-if="preview">
          <button type="button" class="primary" :disabled="busy || deciding" @click="decide(true)"><Check :size="16" />{{ zh ? '应用修改' : mode === 'omr' ? 'Apply' : 'Apply to editor' }}</button>
          <button type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)"><Undo2 :size="16" />{{ zh ? '撤销' : 'Revert' }}</button>
        </template>
        <button v-else type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">
          {{ zh ? '忽略已过期的建议' : 'Dismiss outdated suggestion' }}
        </button>
      </div>
      <slot name="review-actions" />
      <p v-if="problem" role="alert" class="agent-chat-error">{{ problem }}</p>
      <div v-show="customComposer" class="agent-chat-composer"><slot name="composer" /></div>
      <form v-if="!customComposer && state?.context_available !== false" class="agent-chat-form"
        @submit.prevent="operation === 'synthesize' ? synthesize(undefined, true) : send()">
        <label v-if="operation === 'review'">{{ zh ? '校订范围' : 'Review scope' }}
          <select v-model="scope">
            <option value="project">{{ zh ? '整个项目' : 'Project (all pages)' }}</option>
            <option value="range">{{ zh ? '指定页码' : 'Page range' }}</option>
            <option value="page">{{ zh ? '第 ' + pageNumber + ' 页' : 'Page ' + pageNumber }}</option>
          </select>
        </label>
        <div v-if="scope === 'range' && operation === 'review'" class="agent-chat-range">
          <label>{{ zh ? '起始页' : 'From' }} <input v-model.number="fromPage" type="number" min="1" :max="totalPages" required /></label>
          <label>{{ zh ? '结束页' : 'Through' }} <input v-model.number="throughPage" type="number" min="1" :max="totalPages" required /></label>
        </div>
        <div v-if="operation !== 'ask'" class="agent-chat-actions">
          <strong>{{ operationTitles[operation] }}</strong>
          <button type="button" class="text-button" @click="setOperation('ask')">{{ zh ? '返回对话' : 'Back to chat' }}</button>
        </div>
        <p v-if="operation === 'synthesize'">{{ zh ? '用 INSPIRE 为当前乐谱生成富有表现力的 MIDI 演奏，保存到我的曲库。' : 'Generate an expressive MIDI performance from the current score with INSPIRE and save it in My Library.' }}</p>
        <label v-if="operation === 'form'" class="agent-form-option">
          <input v-model="annotateForm" type="checkbox" /> {{ zh ? '在乐谱中添加标注' : 'Modify score with annotations' }}
        </label>
        <textarea v-if="operation !== 'synthesize'" ref="composerInput" v-model="input" @keydown.enter="submitOnEnter"
          :rows="['review', 'form'].includes(operation) ? 5 : 3" :maxlength="messageLimit"
          :placeholder="zh ? '给 MuseAgent 发送消息…' : 'Message MuseAgent…'"
          :aria-label="operation === 'review' ? (zh ? '校订要求' : 'Review instructions') : (zh ? '消息' : 'Message')" />
        <p v-if="state && !state.available && operation !== 'synthesize'">{{ zh ? '请先在服务器上连接模型，再使用 MuseAgent。' : 'Connect a model on the server to use MuseAgent.' }}</p>
        <p v-else-if="!validRange">{{ zh ? '请选择 1 到 ' + totalPages + ' 页之间的范围。' : 'Choose a range from 1 to ' + totalPages + '.' }}</p>
        <p v-else-if="projectScope && dirty">{{ zh ? '请先保存修改，再开始校订。' : 'Save your edits before starting a project review.' }}</p>
        <p v-else-if="formEdits && (!revision || dirty || preview)">{{ zh ? '添加曲式标注前，请确认 Kern 更改并保存乐谱。' : 'Save the score and resolve any Kern preview before adding form annotations.' }}</p>
        <div v-if="operation === 'ask'" class="agent-chat-actions">
          <button v-if="!standalone && mode === 'reader'" type="button" class="text-button"
            :disabled="!ready || busy || Boolean(preview)" @click="setOperation('edit')">{{ operationTitles.edit }}</button>
          <slot name="actions" />
          <button v-if="renderPerformance && state?.inspire_available" type="button" class="text-button"
            :disabled="!canSynthesize" @click="setOperation('synthesize')">{{ operationTitles.synthesize }}</button>
          <button v-if="!standalone && mode === 'reader'" type="button" class="text-button"
            :disabled="!ready || busy" @click="setOperation('form')">{{ operationTitles.form }}</button>
          <button v-if="!standalone && mode === 'omr'" type="button" class="text-button"
            :disabled="!totalPages || busy" @click="openReview">{{ operationTitles.review }}</button>
          <button v-if="retryRecognition" type="button" class="text-button"
            :disabled="pending || busy" @click="recognize">{{ zh ? '重新识谱' : 'Retry Transcoda' }}</button>
        </div>
        <div class="agent-chat-actions agent-chat-send">
          <button v-if="canStop" type="button" class="secondary" @click="stop"><Square :size="14" />{{ zh ? '停止' : 'Stop' }}</button>
          <button v-if="operation === 'synthesize'" type="submit" class="primary" :disabled="!canSynthesize">{{ zh ? '用 INSPIRE 合成' : 'Synthesize with INSPIRE' }}</button>
          <button v-else type="submit" class="primary" :disabled="!canSend"><Send :size="16" /> {{ zh ? '发送' : 'Send' }}</button>
        </div>
      </form>
    </section>
  </Teleport>
</template>

<style scoped>
.agent-chat {
  --chat-inset: max(.8rem, (100% - 49rem) / 2);
  background: var(--bg);
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  min-width: 0;
}
.agent-chat-header, .agent-chat-picker {
  display: flex; align-items: center; justify-content: space-between; padding: .65rem .8rem; gap: .32rem;
  background: var(--paper); border-bottom: 1px solid var(--line);
}
.agent-chat-title { min-width: 0; }
.agent-chat-header h2 { display: flex; align-items: center; gap: .4rem; font-size: 1rem; letter-spacing: -.025em; }
.agent-chat-header h2 svg, .agent-chat-empty svg { color: var(--brand); }
.agent-chat-header p { color: var(--muted); font-size: .79rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: .2rem; }
.agent-chat-buttons { display: flex; flex-shrink: 0; }
.agent-chat-picker { padding-block: .4rem; }
.agent-chat-picker select { flex: 1; min-width: 0; font-size: .84rem; }
.agent-chat-history {
  flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain;
  display: flex; flex-direction: column; align-items: start; gap: 1rem; padding: 1.15rem var(--chat-inset);
}
.agent-chat-empty {
  align-self: center; display: grid; justify-items: center; gap: .95rem; margin-block: auto;
  font-size: 1.05rem; font-weight: 550; line-height: 1.5; text-align: center; text-wrap: balance;
}
.agent-chat-empty svg { box-sizing: content-box; padding: .95rem; border-radius: 20px; background: var(--pale); }
.agent-chat-history > p, .agent-bubble { font-size: .91rem; line-height: 1.68; white-space: pre-wrap; overflow-wrap: anywhere; max-width: 100%; }
.agent-chat-history > p { color: var(--muted); }
.agent-markdown { white-space: normal; }
.agent-markdown :deep(p), .agent-markdown :deep(pre), .agent-markdown :deep(ul),
.agent-markdown :deep(ol), .agent-markdown :deep(blockquote), .agent-markdown :deep(table) { margin: 0 0 .65rem; }
.agent-markdown :deep(:last-child) { margin-bottom: 0; }
.agent-markdown :deep(h1), .agent-markdown :deep(h2), .agent-markdown :deep(h3) { font-size: 1.05em; margin: .55rem 0 .26rem; }
.agent-markdown :deep(a) { color: var(--brand); text-decoration: underline; text-underline-offset: .15em; }
.agent-markdown :deep(pre), .agent-markdown :deep(table) { display: block; max-width: 100%; overflow: auto; }
.agent-markdown :deep(code) { background: var(--surface); border-radius: 4px; padding: .08rem .23rem; font-size: .92em; }
.agent-markdown :deep(pre code) { display: block; padding: .65rem; border-radius: 8px; min-width: max-content; }
.agent-markdown :deep(table) { border-collapse: collapse; }
.agent-markdown :deep(th) { background: var(--paper); }
.agent-markdown :deep(th), .agent-markdown :deep(td) { padding: .32rem .5rem; border: 1px solid var(--line); }
.agent-markdown :deep(blockquote) { border-left: 3px solid var(--accent); padding-left: .7rem; color: var(--muted); }
.agent-chat-history [data-role="user"] {
  align-self: end; max-width: 90%; border-radius: 15px 15px 4px 15px; padding: .66rem .93rem; background: var(--pale);
}
.agent-activity { color: var(--muted); list-style: none; font-size: .8rem; margin: 0; padding: 0; overflow-wrap: anywhere; }
.agent-chat-composer, .agent-chat-form { flex: 0 1 auto; max-height: 65%; overflow: auto; }
.agent-chat-composer { border-top: 1px solid var(--line); background: var(--paper); }
.agent-chat-form {
  display: grid; grid-template-columns: minmax(0, 1fr); gap: .55rem; margin: .65rem var(--chat-inset) 1rem; padding: .65rem .78rem;
  background: var(--paper); border: 1px solid var(--line); border-radius: 16px; font-size: .85rem;
  box-shadow: var(--shadow); transition: border-color .2s;
}
.agent-chat-form:focus-within { border-color: color-mix(in srgb, var(--accent) 70%, var(--line)); }
.agent-chat-form p { color: var(--muted); font-size: .82rem; line-height: 1.5; }
.agent-chat-form label, .agent-chat-actions, .agent-chat-range { display: flex; align-items: center; gap: .45rem; flex-wrap: wrap; }
.agent-chat-actions:empty { display: none; }
.agent-chat-range input { width: 4rem; padding: .3rem; background: var(--surface); color: inherit; border: 1px solid var(--line); border-radius: 6px; }
.agent-chat-form textarea {
  width: 100%; max-height: 25dvh; resize: vertical; font: inherit; font-size: .91rem; line-height: 1.6;
  color: inherit; background: transparent; padding: .12rem; border: 0; outline: 0;
}
.agent-chat-form textarea::placeholder { color: var(--muted); }
.agent-chat-form label { justify-content: space-between; }
.agent-chat-form .agent-form-option { justify-content: flex-start; }
.agent-chat-actions:not(.agent-chat-send) :deep(.text-button) { background: var(--pale); border-radius: 7px; padding: .24rem .45rem; font-size: .78rem; }
.agent-chat-send { justify-content: flex-end; }
.agent-chat-send button { min-height: 33px; padding: .42rem .68rem; }
.agent-chat-decisions { display: flex; flex-wrap: wrap; gap: .4rem; padding: .4rem var(--chat-inset); }
.agent-page-progress { max-height: 20%; overflow: auto; padding: .45rem var(--chat-inset); border-top: 1px solid var(--line); }
.agent-chat-error { font-size: .82rem; color: var(--danger); padding: .4rem var(--chat-inset); overflow-wrap: anywhere; max-height: 26%; overflow: auto; }
@media (max-height: 630px) {
  .agent-chat-form { gap: .32rem; margin-block: .42rem; padding: .4rem .55rem; }
  .agent-chat-form textarea { max-height: 14dvh; }
}
</style>
