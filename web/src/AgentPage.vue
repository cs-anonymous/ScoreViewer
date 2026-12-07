<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, Plus, Trash2 } from '@lucide/vue'
import AssistantChat from './AssistantChat.vue'
import { agentApi } from './agentApi.js'
import { contextLink, inAppClick } from './agentContext.js'
import { lineChanges } from './kernReview.js'

const props = defineProps({ threadId: String, scores: Array })
const emit = defineEmits(['select', 'workspace', 'open-score'])
const scopes = { general: 'General', score: 'Score', omr: 'OMR project', library: 'Library' }
const threads = ref([])
const filter = ref('')
const problem = ref('')
const loading = ref(true)
const newScope = ref('general')
const newResource = ref('')
const newTitle = ref('')
const projectList = ref([])
const page = ref(1)
const project = ref(null)
const pageDetail = ref(null)
const state = ref(null)
const renaming = ref(false)
const title = ref('')
const creating = ref(false)
const deleting = ref(false)
const current = computed(() => threads.value.find(thread => thread.id === props.threadId))
const listed = computed(() => threads.value.filter(thread => !filter.value || thread.scope === filter.value))
const endpoint = computed(() => {
  if (!current.value) return null
  const { scope, resource, id, context_available } = current.value
  if (context_available === false || (scope === 'omr' && !project.value?.total_pages)) {
    return '/api/agent/threads/' + encodeURIComponent(id)
  }
  if (scope === 'score') return '/api/scores/' + encodeURIComponent(resource) + '/chat'
  if (scope === 'omr') return '/api/omr/' + encodeURIComponent(resource) + '/pages/' + page.value + '/chat'
  return '/api/assistant/' + scope
})
const activeContext = computed(() => current.value && contextLink(current.value, page.value))
const mode = computed(() => current.value?.scope === 'score' ? 'reader' : current.value?.scope)
const local = computed(() => current.value?.scope === 'score' && current.value.resource.startsWith('local-'))
const ready = computed(() => !local.value && (current.value?.scope !== 'omr' || Boolean(pageDetail.value?.text)))
const reviewDiff = computed(() => {
  const proposal = pageDetail.value?.project_suggestion ?? state.value?.suggestion
  if (!proposal) return null
  return lineChanges(proposal.base, proposal.kern)
})
let projectRequest
let pageRequest

function upsert(thread) {
  const { id, scope, resource, title, created_at, updated_at, context_title, context_available, context_page } = thread
  const updated = { id, scope, resource, title, created_at, updated_at, context_title, context_available, context_page }
  threads.value = [updated, ...threads.value.filter(entry => id !== entry.id)]
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
}

async function load() {
  try {
    threads.value = await agentApi('/api/agent/threads')
    if (!props.threadId && threads.value.length) emit('select', threads.value[0].id, true)
    else if (props.threadId && !current.value) problem.value = 'This conversation is unavailable.'
  } catch (error) {
    problem.value = error.message
  } finally {
    loading.value = false
  }
}

async function loadProject() {
  projectRequest?.abort()
  const request = new AbortController()
  projectRequest = request
  if (current.value?.scope !== 'omr' || current.value.context_available === false) return
  try {
    const result = await agentApi('/api/omr/' + encodeURIComponent(current.value.resource), { signal: request.signal })
    if (!request.signal.aborted) {
      page.value = Math.min(page.value, result.total_pages || 1)
      project.value = result
    }
  } catch (error) {
    if (!request.signal.aborted) problem.value = error.message
  }
}

async function loadPage() {
  pageRequest?.abort()
  pageDetail.value = null
  if (current.value?.scope !== 'omr' || !project.value?.total_pages) return
  const request = new AbortController()
  pageRequest = request
  try {
    const result = await agentApi('/api/omr/' + encodeURIComponent(current.value.resource) + '/pages/' + page.value, { signal: request.signal })
    if (!request.signal.aborted) pageDetail.value = result
  } catch (error) {
    if (!request.signal.aborted) problem.value = error.message
  }
}

function updateState(info) {
  state.value = info
  upsert(info)
}

async function create() {
  if (creating.value || (['score', 'omr'].includes(newScope.value) && !newResource.value)) return
  problem.value = ''
  creating.value = true
  try {
    const thread = await agentApi('/api/agent/threads', { method: 'POST', data: {
      scope: newScope.value, resource: newResource.value, title: newTitle.value.trim() || undefined,
    } })
    upsert(thread)
    filter.value = ''
    emit('select', thread.id)
    newTitle.value = ''
  } catch (error) {
    problem.value = error.message
  } finally {
    creating.value = false
  }
}

async function rename() {
  if (!current.value || !title.value.trim()) return
  try {
    const thread = await agentApi('/api/agent/threads/' + encodeURIComponent(current.value.id), {
      method: 'PATCH', data: { title: title.value.trim() },
    })
    upsert(thread)
    renaming.value = false
  } catch (error) {
    problem.value = error.message
  }
}

function openContext(event, thread, number) {
  if (!inAppClick(event)) return
  event.preventDefault()
  emit('workspace', thread, number)
}

async function remove() {
  const thread = current.value
  if (!thread || deleting.value || !window.confirm(`Delete “${thread.title}” and its messages?`)) return
  deleting.value = true
  try {
    await agentApi('/api/agent/threads/' + encodeURIComponent(thread.id), { method: 'DELETE' })
    threads.value = threads.value.filter(item => item.id !== thread.id)
    if (props.threadId === thread.id) emit('select', listed.value[0]?.id || '', true)
  } catch (error) {
    problem.value = error.message
  } finally {
    deleting.value = false
  }
}

watch(newScope, async scope => {
  newResource.value = ''
  if (scope === 'omr' && !projectList.value.length) {
    try { projectList.value = await agentApi('/api/omr') }
    catch (error) { problem.value = error.message }
  }
})
watch(() => current.value?.id, () => {
  page.value = current.value?.context_page || 1
  project.value = null
  state.value = null
  renaming.value = false
  problem.value = ''
  void loadProject()
})
watch([page, () => project.value?.total_pages, () => state.value?.project_review?.pages?.map(item => item.status).join(',')], loadPage)
onBeforeUnmount(() => {
  projectRequest?.abort()
  pageRequest?.abort()
})
void load()
</script>

<template>
  <main class="agent-page" aria-label="Agent workspace">
    <aside class="agent-sessions" aria-label="Conversations">
      <h1>Agent</h1>
      <form class="agent-session-form" @submit.prevent="create">
        <label>Conversation type
          <select v-model="newScope">
            <option v-for="(label, key) in scopes" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label v-if="newScope === 'score'">Score
          <select v-model="newResource" required>
            <option disabled value="">Choose a score</option>
            <option v-for="score in scores" :key="score.id" :value="score.id">{{ score.title }}</option>
          </select>
        </label>
        <label v-if="newScope === 'omr'">Project
          <select v-model="newResource" required>
            <option disabled value="">Choose a project</option>
            <option v-for="item in projectList" :key="item.id" :value="item.id">{{ item.score_title || item.title || item.filename }}</option>
          </select>
        </label>
        <label>Title <input v-model="newTitle" maxlength="120" placeholder="Optional" /></label>
        <button type="submit" class="secondary" :disabled="creating"><Plus :size="16" /> New conversation</button>
      </form>
      <label class="agent-filter">Show
        <select v-model="filter">
          <option value="">All conversations</option>
          <option v-for="(label, key) in scopes" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <div class="agent-session-list">
        <p v-if="!listed.length">{{ loading ? 'Loading conversations…' : 'No conversations here yet.' }}</p>
        <div v-for="thread in listed" :key="thread.id" class="agent-session-entry">
          <a :href="'/agent/' + thread.id" :aria-current="thread.id === threadId ? 'page' : undefined"
            @click="inAppClick($event) && ($event.preventDefault(), emit('select', thread.id))">
            <strong>{{ thread.title }}</strong>
          </a>
          <a v-if="contextLink(thread)" class="agent-context-link" :href="contextLink(thread)"
            @click="openContext($event, thread)">{{ thread.context_title }} <ArrowUpRight :size="12" /></a>
          <small v-else>{{ thread.context_title }} · Unavailable</small>
        </div>
      </div>
    </aside>
    <div class="agent-page-chat">
      <p v-if="problem" class="agent-page-error" role="alert">{{ problem }}</p>
      <template v-if="current">
        <div class="agent-resource-bar">
          <a v-if="activeContext" class="secondary" :href="activeContext"
            @click="openContext($event, current, page)">{{ current.context_title }} <ArrowUpRight :size="15" /></a>
          <span v-else>{{ current.context_title }} · Unavailable</span>
          <button type="button" class="icon-button agent-delete" aria-label="Delete conversation" title="Delete conversation"
            :disabled="deleting || state?.run?.state === 'running'" @click="remove"><Trash2 :size="17" /></button>
          <label v-if="project?.total_pages">Page
            <select v-model.number="page" aria-label="OMR page">
              <option v-for="item in project.pages" :key="item.number" :value="item.number">{{ item.number }}</option>
            </select>
          </label>
          <form v-if="renaming" class="agent-rename" @submit.prevent="rename">
            <input v-model="title" maxlength="120" aria-label="Conversation title" required />
            <button type="submit" class="text-button">Save title</button>
            <button type="button" class="text-button" @click="renaming = false">Cancel</button>
          </form>
          <button v-else type="button" class="text-button" @click="renaming = true; title = current.title">Rename</button>
          <details v-if="reviewDiff?.length" class="agent-page-diff">
            <summary>View Kern changes</summary>
            <pre><template v-for="(change, index) in reviewDiff" :key="index"><span :data-change="change.added ? 'add' : change.removed ? 'remove' : ''">{{ change.value }}</span></template></pre>
          </details>
        </div>
        <AssistantChat v-if="endpoint"
          :key="current.id" standalone :endpoint="endpoint" :mode="mode" :selected-thread="current.id"
          :ready="ready" :page-number="page" :guidance="current.title"
          @thread="updateState" @select-page="page = $event" @open-score="emit('open-score', $event)" />
      </template>
      <p v-else-if="!loading" class="agent-page-empty">Select a conversation or create one to get started.</p>
    </div>
  </main>
</template>

<style scoped>
.agent-page { display: grid; grid-template-columns: minmax(15rem, 25%) minmax(0, 1fr); min-height: 0; flex: 1; background: white; }
.agent-sessions { display: flex; flex-direction: column; gap: .75rem; min-height: 0; padding: 1rem; border-right: 1px solid var(--line); }
.agent-sessions h1 { font-size: 1.35rem; }
.agent-session-form { display: grid; gap: .45rem; }
.agent-session-form label, .agent-filter { display: grid; gap: .3rem; font-size: .82rem; }
.agent-session-form select, .agent-session-form input, .agent-filter select { width: 100%; min-width: 0; }
.agent-session-list { flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: .2rem; }
.agent-session-entry { display: grid; gap: .1rem; border-radius: 8px; overflow-wrap: anywhere; }
.agent-session-entry:has(a[aria-current]), .agent-session-entry:hover { background: var(--pale); }
.agent-session-entry > a:first-child { padding: .42rem .6rem .1rem; font-size: .87rem; }
.agent-session-entry small, .agent-context-link { padding: 0 .6rem .4rem; font-size: .78rem; }
.agent-context-link { color: var(--brand); }
.agent-context-link svg { vertical-align: middle; }
.agent-session-list small, .agent-session-list p, .agent-page-empty { color: var(--muted); }
.agent-page-chat { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.agent-page-chat :deep(.agent-chat) { flex: 1; }
.agent-resource-bar { display: flex; align-items: center; flex-wrap: wrap; gap: .65rem; padding: .5rem .75rem; border-bottom: 1px solid var(--line); }
.agent-resource-bar label, .agent-rename { display: flex; align-items: center; gap: .3rem; font-size: .82rem; }
.agent-page-error, .agent-page-empty { padding: 1rem; }
.agent-page-error { color: #a33d35; }
.agent-page-diff { flex-basis: 100%; font-size: .85rem; }
.agent-page-diff pre { max-height: 10rem; overflow: auto; }
.agent-page-diff [data-change="add"] { background: #d8f5de; }
.agent-page-diff [data-change="remove"] { background: #fce0de; }
@media (max-width: 730px) {
  .agent-page { grid-template-columns: 1fr; grid-template-rows: minmax(0, 34%) minmax(0, 1fr); }
  .agent-sessions { padding: .55rem; overflow: auto; border-right: 0; border-bottom: 1px solid var(--line); }
  .agent-session-form { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .agent-session-list { flex: none; }
}
</style>
