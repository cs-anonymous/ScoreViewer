<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { MessageCircle, Send, X } from '@lucide/vue'

const props = defineProps({
  endpoint: String, pageNumber: Number, totalPages: Number, prompt: String, text: String, ready: Boolean,
  dirty: Boolean, busy: Boolean, preview: Object, review: Object,
})
const emit = defineEmits(['preview', 'decide', 'response', 'select-page'])
const visible = ref(false)
const input = ref(props.prompt)
const scope = ref('project')
const fromPage = ref(1)
const throughPage = ref(props.totalPages)
const state = ref(null)
const sending = ref(false)
const deciding = ref(false)
const problem = ref('')
const transcript = ref(null)
const stale = computed(() => state.value?.suggestion && !props.preview && state.value.suggestion.base !== props.text)
const projectScope = computed(() => scope.value !== 'page')
const validRange = computed(() => scope.value !== 'range' || (
  Number.isInteger(fromPage.value) && Number.isInteger(throughPage.value) &&
  fromPage.value >= 1 && fromPage.value <= throughPage.value && throughPage.value <= props.totalPages
))
const canSend = computed(() => Boolean(input.value.trim() && state.value?.thread && !sending.value &&
  validRange.value && (projectScope.value ? !props.dirty && !props.review : props.ready)))

async function readState() {
  const endpoint = props.endpoint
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
        kern: project ? null : props.text, project_review: project, page_range: pageRange,
        event: { type: 'threads.add_user_message', params: { thread_id: state.value.thread, input: {
          content: [{ type: 'input_text', text: question }], attachments: [], inference_options: {},
        } } },
      }),
    })
    if (!response.ok) {
      const result = await response.json().catch(() => null)
      throw new Error(typeof result?.detail === 'string' ? result.detail : `Request failed (HTTP ${response.status}).`)
    }
    for (const line of (await response.text()).split('\n')) {
      if (!line.startsWith('data: ')) continue
      const event = JSON.parse(line.slice(6))
      if (event.type === 'error') throw new Error(event.message || 'The review could not start.')
    }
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
  try {
    const response = await fetch(props.endpoint + '/suggestion', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: review.id }),
    })
    if (!response.ok) throw new Error('Could not update this suggestion.')
    if (props.preview?.id === review.id) emit('decide', accepted)
    if (state.value) state.value.suggestion = null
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
defineExpose({ open })
watch([() => props.endpoint, () => props.ready], () => {
  void readState()
}, { immediate: true })
watch(() => props.review && [props.review.status, ...props.review.pages.map(page => page.status)].join(','), () => {
  if (visible.value) void readState()
})
</script>

<template>
  <aside class="omr-chat" @keydown.esc.stop="visible = false">
    <div v-if="preview || stale" class="omr-chat-review">
      <template v-if="preview">
        <button type="button" class="primary" :disabled="busy || deciding" @click="decide(true)">Apply to editor</button>
        <button type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">Revert</button>
      </template>
      <button v-else type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">Dismiss outdated suggestion</button>
    </div>
    <section v-if="visible" id="omr-chat-panel" class="omr-chat-panel" aria-label="OMR assistant">
      <header>
        <h2>OMR assistant</h2>
        <button type="button" class="icon-button" aria-label="Close assistant" @click="visible = false"><X :size="18" /></button>
      </header>
      <div ref="transcript" class="omr-chat-history" role="log" aria-label="Review conversation">
        <p v-for="message in state?.messages" :key="message.id" :data-role="message.role"><button
            v-if="message.page" type="button" class="text-button" :disabled="busy"
            @click="emit('select-page', message.page)">Page {{ message.page }}</button>{{ message.page ? message.text.slice(('Page ' + message.page).length) : message.text }}</p>
        <p v-if="sending" role="status">Sending request…</p>
      </div>
      <form class="omr-chat-form" @submit.prevent="send">
        <label>Review scope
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
        <textarea v-model="input" rows="6" maxlength="4000" aria-label="Review instructions" />
        <p v-if="state && !state.available">Connect a vision model on the server to use the assistant.</p>
        <p v-else-if="!validRange">Choose a range from 1 to {{ totalPages }}.</p>
        <p v-else-if="projectScope && dirty">Save your edits before starting a project review.</p>
        <button type="submit" class="primary" :disabled="!canSend"><Send :size="16" /> Send</button>
      </form>
    </section>
    <p v-if="problem" role="alert" class="omr-chat-error">{{ problem }}</p>
    <button type="button" class="omr-chat-launcher" aria-label="OMR assistant" :aria-expanded="visible"
      @click="visible ? visible = false : open()"><MessageCircle :size="23" /></button>
  </aside>
</template>

<style scoped>
.omr-chat { position: fixed; z-index: 5; right: max(1rem, env(safe-area-inset-right)); bottom: max(1rem, env(safe-area-inset-bottom)); display: grid; justify-items: end; gap: .65rem; }
.omr-chat-launcher { width: 50px; height: 50px; display: grid; place-items: center; border: 0; border-radius: 50%; background: #301d52; color: white; box-shadow: 0 4px 18px #21133b35; }
.omr-chat-panel { width: min(27rem, calc(100vw - 2.5rem)); height: min(38rem, calc(100dvh - 6rem)); display: flex; flex-direction: column; overflow: hidden; background: white; border: 1px solid var(--line); border-radius: 14px; box-shadow: 0 10px 40px #24194530; }
.omr-chat-panel header { display: flex; align-items: center; justify-content: space-between; padding: .55rem .72rem; border-bottom: 1px solid var(--line); }
.omr-chat-panel h2 { font-size: .95rem; }
.omr-chat-history { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: .45rem; padding: .65rem; }
.omr-chat-history p { font-size: .83rem; white-space: pre-wrap; overflow-wrap: anywhere; background: var(--pale); border-radius: 8px; padding: .5rem .65rem; }
.omr-chat-history [data-role="user"] { align-self: end; background: #f1eaf9; }
.omr-chat-form { display: grid; gap: .45rem; padding: .65rem; border-top: 1px solid var(--line); font-size: .82rem; }
.omr-chat-form label { display: flex; align-items: center; justify-content: space-between; }
.omr-chat-range { display: flex; flex-wrap: wrap; gap: .4rem .8rem; }
.omr-chat-range label { gap: .35rem; }
.omr-chat-range input { width: 4rem; }
.omr-chat-form textarea { display: block; width: 100%; max-height: 25dvh; resize: vertical; font: inherit; border: 1px solid var(--line); border-radius: 7px; padding: .45rem; }
.omr-chat-form button { justify-self: end; }
.omr-chat-review, .omr-chat-error { background: white; border: 1px solid var(--line); border-radius: 10px; padding: .45rem; display: flex; gap: .4rem; }
.omr-chat-error { max-width: min(26rem, 85vw); font-size: .8rem; color: #a33d35; }
</style>
