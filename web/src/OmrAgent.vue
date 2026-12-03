<script>
let loadingChatKit

function loadChatKit() {
  if (customElements.get('openai-chatkit')) return Promise.resolve()
  return loadingChatKit ??= new Promise((resolve, reject) => {
    const script = document.createElement('script')
    script.src = 'https://cdn.platform.openai.com/deployments/chatkit/chatkit.js'
    script.onload = () => customElements.whenDefined('openai-chatkit').then(resolve)
    script.onerror = () => {
      loadingChatKit = null
      script.remove()
      reject(new Error('Could not load ChatKit.'))
    }
    document.head.append(script)
  })
}
</script>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { MessageCircle, X } from '@lucide/vue'

const props = defineProps({
  endpoint: String, pageNumber: Number, text: String, ready: Boolean, busy: Boolean,
  automatic: Boolean, preview: Object,
})
const emit = defineEmits(['preview', 'decide', 'locate'])
const open = ref(false)
const chat = ref(null)
const launcher = ref(null)
const state = ref(null)
const reviewing = ref(false)
const deciding = ref(false)
const problem = ref('')
const available = computed(() => state.value?.available === true)
const stale = computed(() => state.value?.suggestion && !props.preview && props.text !== state.value.suggestion.base)
let disposed = false
let retryTimer

async function chatFetch(resource, init) {
  const request = new Request(resource, init)
  if (request.url !== new URL(props.endpoint, location.origin).href) throw new Error('Invalid score conversation endpoint.')
  const event = await request.clone().json()
  if (['threads.add_user_message', 'threads.retry_after_item'].includes(event.type)) {
    event.params.thread_id = state.value.thread
  }
  const carriesKern = ['threads.create', 'threads.add_user_message', 'threads.retry_after_item'].includes(event.type)
  return fetch(new Request(request, {
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ event, kern: carriesKern ? props.text : null }),
  }))
}

async function loadState(runAutomatic = false) {
  try {
    const response = await fetch(props.endpoint)
    if (!response.ok) throw new Error('Could not open the score conversation.')
    const result = await response.json()
    if (disposed) return
    state.value = result
    if (result.suggestion && result.suggestion.base === props.text && props.preview?.id !== result.suggestion.id) {
      emit('preview', result.suggestion)
    }
    if (runAutomatic && available.value && !result.reviewed && !reviewing.value) void reviewPage()
  } catch (error) {
    if (!disposed) problem.value = error.message
  }
}

async function reviewPage() {
  reviewing.value = true
  problem.value = ''
  try {
    const response = await fetch(props.endpoint, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ automatic: true, kern: props.text }),
    })
    if (response.status === 409) {
      if (!disposed) retryTimer = setTimeout(() => void loadState(true), 1200)
      return
    }
    if (!response.ok) throw new Error('Could not start the automatic score review.')
    const body = await response.text()
    for (const line of body.split('\n')) {
      if (!line.startsWith('data: ')) continue
      const event = JSON.parse(line.slice(6))
      if (event.type === 'error') throw new Error(event.message || 'The automatic review failed.')
    }
    if (!disposed) await loadState()
  } catch (error) {
    if (!disposed) problem.value = error.message
  } finally {
    if (!disposed) reviewing.value = false
  }
}

async function decide(accept) {
  const review = props.preview ?? state.value?.suggestion
  if (!review || props.busy || deciding.value) return
  deciding.value = true
  try {
    const response = await fetch(props.endpoint + '/suggestion', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: review.id }),
    })
    if (!response.ok) throw new Error('Could not update this suggestion.')
    if (disposed) return
    state.value.suggestion = null
    if (props.preview?.id === review.id) emit('decide', accept)
  } catch (error) {
    if (!disposed) problem.value = error.message
  } finally {
    if (!disposed) deciding.value = false
  }
}

function close() {
  open.value = false
  launcher.value?.focus()
}

function reportError({ detail }) {
  problem.value = detail.error?.message || 'ChatKit could not open the conversation.'
}

function locate({ detail }) {
  if (detail.name !== 'kern') return
  const { line, field, note, signature } = detail.data ?? {}
  if (/^[1-9]\d*$/.test(line) && /^\d+$/.test(field) && /^\d+$/.test(note) && /^[a-f0-9]{16}$/.test(signature)) {
    emit('locate', { line: Number(line), field: Number(field), note: Number(note), signature })
  }
}

watch(chat, async (element, _, onCleanup) => {
  if (!element) return
  let active = true
  onCleanup(() => { active = false })
  try {
    await loadChatKit()
    if (!active) return
    element.addEventListener('chatkit.response.end', () => void loadState())
    element.addEventListener('chatkit.deeplink', locate)
    element.addEventListener('chatkit.error', reportError)
    element.setOptions({
      api: { url: new URL(props.endpoint, location.origin).href, domainKey: state.value.domain_key, fetch: chatFetch },
      frameTitle: 'Score assistant conversation',
      initialThread: state.value.thread,
      history: { enabled: false },
      composer: { placeholder: props.automatic ? 'Ask about this page' : 'Ask about this score' },
    })
  } catch (error) {
    if (active) problem.value = error.message
  }
})

watch(() => props.ready, ready => {
  if (ready) void loadState(props.automatic)
}, { immediate: true })

function toggle() {
  if (open.value) return close()
  open.value = true
  if (props.ready && !state.value && !reviewing.value) void loadState(props.automatic)
}

onBeforeUnmount(() => {
  disposed = true
  clearTimeout(retryTimer)
})
</script>

<template>
  <div class="omr-agent" @keydown.esc.stop="open && close()">
    <div v-if="preview || stale" class="agent-suggestion">
      <template v-if="preview">
        <span>Review suggested Kern</span>
        <button type="button" class="primary" :disabled="busy || deciding" @click="decide(true)">Apply to editor</button>
        <button type="button" class="secondary" :disabled="busy || deciding" @click="decide(false)">Revert</button>
      </template>
      <template v-else>
        <span>Kern changed during review.</span>
        <button type="button" class="secondary" :disabled="deciding" @click="decide(false)">Dismiss suggestion</button>
      </template>
    </div>
    <section v-if="open" id="score-assistant" class="agent-panel" aria-labelledby="agent-title">
      <header>
        <div><h2 id="agent-title">{{ automatic ? 'OMR assistant' : 'Score assistant' }}</h2><p v-if="automatic">Original and current Kern · page {{ pageNumber }}</p></div>
        <button type="button" class="icon-button" aria-label="Close assistant" @click="close"><X :size="18" /></button>
      </header>
      <p v-if="!ready" class="agent-status">Open a page with editable Kern to start.</p>
      <p v-else-if="reviewing" class="agent-status" role="status">Comparing the original and Kern…</p>
      <p v-else-if="state && !available" class="agent-status">Connect a model on the server to use the assistant.</p>
      <openai-chatkit v-else-if="available" ref="chat"></openai-chatkit>
      <button v-if="automatic && problem && available && !state.reviewed && !reviewing" type="button" class="text-button agent-status" @click="reviewPage">Retry automatic review</button>
    </section>
    <p v-if="problem" class="agent-status agent-error" role="alert">{{ problem }}</p>
    <button ref="launcher" type="button" class="agent-launcher" :aria-label="automatic ? 'OMR assistant' : 'Score assistant'" :aria-expanded="open"
      :aria-controls="open ? 'score-assistant' : undefined" @click="toggle"><MessageCircle :size="23" /></button>
  </div>
</template>

<style scoped>
.omr-agent { position: fixed; z-index: 5; right: max(1rem, env(safe-area-inset-right)); bottom: max(1rem, env(safe-area-inset-bottom)); display: grid; justify-items: end; gap: .65rem; }
.agent-launcher { width: 50px; height: 50px; display: grid; place-items: center; border: 0; border-radius: 50%; background: #301d52; color: white; box-shadow: 0 4px 18px #21133b35; }
.agent-panel { width: min(26rem, calc(100vw - 2.5rem)); height: min(34rem, calc(100dvh - 6rem)); display: flex; flex-direction: column; overflow: hidden; background: white; border: 1px solid var(--line); border-radius: 14px; box-shadow: 0 10px 40px #24194530; }
.agent-panel header { display: flex; align-items: center; justify-content: space-between; gap: .5rem; padding: .72rem .8rem; border-bottom: 1px solid var(--line); }
.agent-panel h2 { font-size: .95rem; }
.agent-panel header p, .agent-status, .agent-suggestion p { color: var(--muted); font-size: .79rem; }
.agent-panel header p { margin-top: .2rem; }
openai-chatkit { display: block; flex: 1; min-height: 0; }
.agent-status, .agent-suggestion { padding: .65rem .76rem; }
.agent-error { color: #883a2e; background: #fff4e6; border-radius: 8px; max-width: 25rem; }
.agent-suggestion { display: flex; align-items: center; flex-wrap: wrap; gap: .45rem; max-width: calc(100vw - 2rem); background: white; border: 1px solid var(--line); border-radius: 10px; box-shadow: 0 4px 18px #21133b20; font-size: .8rem; }
</style>
