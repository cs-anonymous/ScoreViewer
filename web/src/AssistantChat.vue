<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { MessageCircle, Send, X } from '@lucide/vue'

const props = defineProps({
  endpoint: String, pageNumber: Number, totalPages: Number, prompt: { type: String, default: '' },
  text: String, ready: Boolean, dirty: Boolean, busy: Boolean, preview: Object, review: Object,
  mode: { type: String, default: 'omr' }, label: { type: String, default: 'MuseAgent' },
  guidance: String, renderPerformance: Function, synthesisStatus: String, commitSuggestion: Function,
  customComposer: Boolean, extraMessages: Array, extraProgress: String,
})
const emit = defineEmits(['preview', 'decide', 'response', 'select-page', 'locate', 'open-score'])
const visible = ref(false)
const input = ref(props.prompt)
const scope = ref('project')
const fromPage = ref(1)
const throughPage = ref(props.totalPages)
const state = ref(null)
const sending = ref(false)
const deciding = ref(false)
const synthesizing = ref(false)
const problem = ref('')
const transcript = ref(null)
const messages = computed(() => {
  const chat = state.value?.messages ?? []
  if (!props.extraMessages?.length) return chat
  return [...chat, ...props.extraMessages].sort((a, b) => (Date.parse(a.created_at) || 0) - (Date.parse(b.created_at) || 0))
})
watch([messages, () => props.extraProgress], async () => {
  await nextTick()
  if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
}, { deep: true })
const stale = computed(() => state.value?.suggestion && !props.preview && state.value.suggestion.base !== props.text)
const projectScope = computed(() => props.mode === 'omr' && scope.value !== 'page')
const usesKern = computed(() => ['omr', 'reader', 'melody'].includes(props.mode))
const validRange = computed(() => scope.value !== 'range' || (
  Number.isInteger(fromPage.value) && Number.isInteger(throughPage.value) &&
  fromPage.value >= 1 && fromPage.value <= throughPage.value && throughPage.value <= props.totalPages
))
const canSend = computed(() => Boolean(input.value.trim() && state.value?.thread && !sending.value && !props.busy &&
  validRange.value && (projectScope.value ? !props.dirty && !props.review : !usesKern.value || props.ready)))

async function readState() {
  const endpoint = props.endpoint
  if (!endpoint) return
  try {
    const response = await fetch(endpoint)
    if (!response.ok) throw new Error(`Could not open the OMR conversation (HTTP ${response.status}).`)
    const result = await response.json()
    if (endpoint !== props.endpoint) return
    state.value = result
    if (props.ready && result.suggestion && result.suggestion.base === props.text && props.preview?.id !== result.suggestion.id) {
      emit('preview', result.suggestion)
    }
    await nextTick()
    if (transcript.value) transcript.value.scrollTop = transcript.value.scrollHeight
  } catch (error) {
    if (endpoint === props.endpoint) problem.value = error.message
  }
}

async function send() {
  const question = input.value.trim()
  if (!canSend.value) return
  const endpoint = props.endpoint
  const project = projectScope.value
  const pageRange = scope.value === 'range' ? { start_page: fromPage.value, end_page: throughPage.value } : undefined
  sending.value = true
  problem.value = ''
  input.value = ''
  try {
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        kern: usesKern.value && !project ? props.text : null, project_review: project, page_range: pageRange,
        event: { type: 'threads.add_user_message', params: { thread_id: state.value.thread, input: {
          content: [{ type: 'input_text', text: question }], attachments: [], inference_options: {},
        } } },
      }),
    })
    if (!response.ok) {
      const result = await response.json().catch(() => null)
      throw new Error(typeof result?.detail === 'string' ? result.detail : `Request failed (HTTP ${response.status}).`)
    }
    const stream = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let pending = ''
    let failure
    try {
      for (;;) {
        const { value, done } = await stream.read()
        if (done) break
        pending += value
        const lines = pending.split('\n')
        pending = lines.pop()
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const event = JSON.parse(line.slice(6))
          if (event.type === 'error') failure = event.message || 'The assistant request failed.'
          if (event.type === 'progress_update') sending.value = event.text || true
        }
      }
    } finally {
      stream.releaseLock()
    }
    if (failure) throw new Error(failure)
    emit('response')
  } catch (error) {
    problem.value = error.message
    if (!input.value) input.value = question
  } finally {
    sending.value = false
    void readState()
  }
}

async function decide(accepted) {
  const review = props.preview ?? state.value?.suggestion
  if (!review || deciding.value || props.busy) return
  deciding.value = true
  const endpoint = new URL(props.endpoint, location.origin)
  endpoint.pathname += '/suggestion'
  try {
    if (accepted && props.preview?.id === review.id && props.commitSuggestion) await props.commitSuggestion(review)
    const response = await fetch(endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: review.id }),
    })
    if (!response.ok) throw new Error('Could not update this suggestion.')
    if (props.preview?.id === review.id && (!accepted || !props.commitSuggestion)) emit('decide', accepted)
    if (state.value) state.value.suggestion = null
    void readState()
  } catch (error) {
    problem.value = error.message
  } finally {
    deciding.value = false
  }
}

function open() {
  visible.value = true
  void readState()
}

function messageParts(text) {
  return text.split(/(\[[^\]\n]+\]\(chatkit-link:\/\/(?:kern|score|inspire)\?[^\s()]+\))/g).filter(Boolean).map(part => {
    const match = /^\[([^\]\n]+)\]\((chatkit-link:\/\/[^\s()]+)\)$/.exec(part)
    return match ? { label: match[1], url: new URL(match[2]) } : { text: part }
  })
}

async function followLink(url) {
  const query = url.searchParams
  if (url.hostname === 'score' && props.mode === 'library') {
    emit('open-score', query.get('id'))
  } else if (url.hostname === 'kern' && props.mode === 'reader') {
    const [line, field, note] = ['line', 'field', 'note'].map(name => Number(query.get(name)))
    const signature = query.get('signature')
    if (Number.isInteger(line) && line > 0 && Number.isInteger(field) && field >= 0 &&
        Number.isInteger(note) && note >= 0 && /^[a-f0-9]{16}$/.test(signature || '')) {
      emit('locate', { line, field, note, signature })
    }
  } else if (url.hostname === 'inspire') {
    await synthesize(query.get('signature'))
  }
}

async function synthesize(signature) {
  if (!props.renderPerformance || !props.ready || props.preview || props.busy || synthesizing.value) return
  problem.value = ''
  synthesizing.value = true
  try {
    await props.renderPerformance(signature)
  } catch (error) {
    problem.value = error.message
  } finally {
    synthesizing.value = false
  }
}
defineExpose({ open })
watch([() => props.endpoint, () => props.ready], () => {
  void readState()
}, { immediate: true })
watch(() => props.review && [props.review.status, ...props.review.pages.map(page => page.status)].join(','), () => {
  if (visible.value) void readState()
})
</script>

<template>
  <aside class="omr-chat" :class="{ 'score-chat': mode === 'reader' || mode === 'melody' }" @keydown.esc.stop="visible = false">
    <div v-if="preview || stale" class="omr-chat-review">
      <template v-if="preview">
        <button type="button" class="primary" :disabled="busy || deciding" @click="decide(true)">Apply to editor</button>
        <button type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">Revert</button>
      </template>
      <button v-else type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">Dismiss outdated suggestion</button>
    </div>
    <section v-if="visible" id="omr-chat-panel" class="omr-chat-panel" :aria-label="label">
      <header>
        <div><h2>{{ label }}</h2><p v-if="guidance">{{ guidance }}</p></div>
        <button type="button" class="icon-button" title="Close assistant" aria-label="Close assistant" @click="visible = false"><X :size="18" /></button>
      </header>
      <div ref="transcript" class="omr-chat-history" role="log" aria-label="Review conversation">
        <p v-for="message in messages" :key="message.id" :data-role="message.role"><button
            v-if="message.page" type="button" class="text-button" :disabled="busy"
            @click="emit('select-page', message.page)">Page {{ message.page }}</button><template
            v-for="(part, index) in messageParts(message.page ? message.text.slice(('Page ' + message.page).length) : message.text)" :key="index">
            <button v-if="part.url" type="button" class="text-button"
              :disabled="busy || (part.url.hostname === 'inspire' && (!ready || preview || synthesizing))"
              @click="followLink(part.url)">{{ part.label }}</button><template v-else>{{ part.text }}</template>
          </template></p>
        <p v-if="sending" role="status">{{ sending === true ? 'Sending request…' : sending }}</p>
        <p v-if="synthesisStatus" role="status">{{ synthesisStatus }}</p>
        <p v-if="extraProgress" role="status">{{ extraProgress }}</p>
      </div>
      <div v-if="customComposer" class="omr-chat-composer"><slot name="composer" /></div>
      <form v-else-if="endpoint" class="omr-chat-form" @submit.prevent="send">
        <label v-if="mode === 'omr'">Review scope
          <select v-model="scope">
            <option value="project">Project (all pages by default)</option>
            <option value="range">Page range</option>
            <option value="page">Page {{ pageNumber }}</option>
          </select>
        </label>
        <div v-if="scope === 'range'" class="omr-chat-range">
          <label>From page <input v-model.number="fromPage" type="number" min="1" :max="totalPages" required /></label>
          <label>Through page <input v-model.number="throughPage" type="number" min="1" :max="totalPages" required /></label>
        </div>
        <textarea v-model="input" :rows="mode === 'omr' ? 6 : 3" maxlength="4000" :aria-label="mode === 'omr' ? 'Review instructions' : 'Message'" />
        <p v-if="state && !state.available">Connect a model on the server to use the assistant.</p>
        <p v-else-if="!validRange">Choose a range from 1 to {{ totalPages }}.</p>
        <p v-else-if="projectScope && dirty">Save your edits before starting a project review.</p>
        <div class="omr-chat-actions">
          <slot name="actions" />
          <button v-if="renderPerformance && state?.inspire_available" type="button" class="secondary"
            :disabled="synthesizing || !ready || busy || Boolean(preview)" @click="synthesize()">Synthesize with INSPIRE</button>
          <button type="submit" class="primary" :disabled="!canSend"><Send :size="16" /> Send</button>
        </div>
      </form>
    </section>
    <p v-if="problem" role="alert" class="omr-chat-error">{{ problem }}</p>
    <button type="button" class="omr-chat-launcher" :title="(visible ? 'Close ' : 'Open ') + label" :aria-label="label" :aria-expanded="visible"
      @click="visible ? visible = false : open()"><MessageCircle :size="23" /></button>
  </aside>
</template>

<style scoped>
.omr-chat { position: fixed; z-index: 5; right: max(1rem, env(safe-area-inset-right)); bottom: max(1rem, env(safe-area-inset-bottom)); display: grid; justify-items: end; gap: .65rem; }
.omr-chat.score-chat { bottom: max(3.3rem, calc(env(safe-area-inset-bottom) + 2.5rem)); }
.score-chat .omr-chat-panel { height: min(35rem, calc(100dvh - 9rem)); }
.omr-chat-launcher { width: 50px; height: 50px; display: grid; place-items: center; border: 0; border-radius: 50%; background: #301d52; color: white; box-shadow: 0 4px 18px #21133b35; }
.omr-chat-panel { width: min(27rem, calc(100vw - 2.5rem)); height: min(38rem, calc(100dvh - 6rem)); display: flex; flex-direction: column; overflow: hidden; background: white; border: 1px solid var(--line); border-radius: 14px; box-shadow: 0 10px 40px #24194530; }
.omr-chat-panel header { display: flex; align-items: center; justify-content: space-between; padding: .55rem .72rem; border-bottom: 1px solid var(--line); }
.omr-chat-panel h2 { font-size: .95rem; }
.omr-chat-panel header p { color: var(--muted); font-size: .78rem; }
.omr-chat-history { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: .45rem; padding: .65rem; }
.omr-chat-history p { font-size: .83rem; white-space: pre-wrap; overflow-wrap: anywhere; background: var(--pale); border-radius: 8px; padding: .5rem .65rem; }
.omr-chat-history [data-role="user"] { align-self: end; background: #f1eaf9; }
.omr-chat-composer { flex: 0 1 auto; max-height: 77%; overflow: auto; border-top: 1px solid var(--line); }
.omr-chat-form { display: grid; gap: .45rem; padding: .65rem; border-top: 1px solid var(--line); font-size: .82rem; }
.omr-chat-form label { display: flex; align-items: center; justify-content: space-between; }
.omr-chat-range { display: flex; flex-wrap: wrap; gap: .4rem .8rem; }
.omr-chat-range label { gap: .35rem; }
.omr-chat-range input { width: 4rem; }
.omr-chat-form textarea { display: block; width: 100%; max-height: 25dvh; resize: vertical; font: inherit; border: 1px solid var(--line); border-radius: 7px; padding: .45rem; }
.omr-chat-form button { justify-self: end; }
.omr-chat-actions { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: .4rem; }
.omr-chat-review, .omr-chat-error { background: white; border: 1px solid var(--line); border-radius: 10px; padding: .45rem; display: flex; gap: .4rem; }
.omr-chat-error { max-width: min(26rem, 85vw); font-size: .8rem; color: #a33d35; }
</style>
