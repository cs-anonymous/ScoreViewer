<script setup>
import { computed, inject, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowUpRight, FileMusic, LibraryBig, MessagesSquare, Pencil, Plus, ScanLine, Sparkles, Trash2 } from '@lucide/vue'
import AssistantChat from './AssistantChat.vue'
import { agentApi } from './agentApi.js'
import { contextLink, inAppClick } from './agentContext.js'
import { lineChanges } from './kernReview.js'

const props = defineProps({ threadId: String, scores: Array })
const emit = defineEmits(['select', 'workspace', 'open-score'])
const language = inject('language')
const zh = computed(() => language.value === 'zh')
const scopes = computed(() => zh.value
  ? { general: '通用', score: '乐谱', omr: '识谱项目', library: '曲库' }
  : { general: 'General', score: 'Score', omr: 'OMR project', library: 'Library' })
const scopeIcons = { general: MessagesSquare, score: FileMusic, omr: ScanLine, library: LibraryBig }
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
    else if (props.threadId && !current.value) problem.value = zh.value ? '无法打开这段对话。' : 'This conversation is unavailable.'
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
  if (!thread || deleting.value) return
  if (!window.confirm(zh.value ? `删除“${thread.title}”及全部消息？` : `Delete “${thread.title}” and its messages?`)) return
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
  <main class="agent-page" :aria-label="zh ? '助手工作区' : 'Agent workspace'">
    <aside class="agent-sessions" :aria-label="zh ? '对话' : 'Conversations'">
      <h1><Sparkles :size="21" />MuseAgent</h1>
      <form class="agent-session-form" @submit.prevent="create">
        <label>{{ zh ? '对话类型' : 'Conversation type' }}
          <select v-model="newScope">
            <option v-for="(label, key) in scopes" :key="key" :value="key">{{ label }}</option>
          </select>
        </label>
        <label>{{ zh ? '标题' : 'Title' }}<input v-model="newTitle" maxlength="120" :placeholder="zh ? '可选' : 'Optional'" /></label>
        <label v-if="newScope === 'score'" class="agent-session-target">{{ zh ? '乐谱' : 'Score' }}
          <select v-model="newResource" required>
            <option disabled value="">{{ zh ? '选择乐谱' : 'Choose a score' }}</option>
            <option v-for="score in scores" :key="score.id" :value="score.id">{{ score.title }}</option>
          </select>
        </label>
        <label v-if="newScope === 'omr'" class="agent-session-target">{{ zh ? '项目' : 'Project' }}
          <select v-model="newResource" required>
            <option disabled value="">{{ zh ? '选择识谱项目' : 'Choose a project' }}</option>
            <option v-for="item in projectList" :key="item.id" :value="item.id">{{ item.score_title || item.title || item.filename }}</option>
          </select>
        </label>
        <button type="submit" class="primary" :disabled="creating"><Plus :size="17" /> {{ zh ? '新建对话' : 'New conversation' }}</button>
      </form>
      <label class="agent-filter">{{ zh ? '历史对话' : 'History' }}
        <select v-model="filter">
          <option value="">{{ zh ? '所有对话' : 'All conversations' }}</option>
          <option v-for="(label, key) in scopes" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <div class="agent-session-list">
        <p v-if="!listed.length">{{ loading ? (zh ? '正在加载对话…' : 'Loading conversations…') : (zh ? '暂无对话' : 'No conversations yet') }}</p>
        <div v-for="thread in listed" :key="thread.id" class="agent-session-entry">
          <a :href="'/agent/' + thread.id" :aria-current="thread.id === threadId ? 'page' : undefined"
            @click="inAppClick($event) && ($event.preventDefault(), emit('select', thread.id))">
            <component :is="scopeIcons[thread.scope]" :size="16" /><strong>{{ thread.title }}</strong>
          </a>
          <a v-if="contextLink(thread)" class="agent-context-link" :href="contextLink(thread)"
            @click="openContext($event, thread)">{{ thread.context_title }} <ArrowUpRight :size="12" /></a>
          <small v-else>{{ thread.context_title }} · {{ zh ? '不可用' : 'Unavailable' }}</small>
        </div>
      </div>
    </aside>
    <div class="agent-page-chat">
      <p v-if="problem" class="agent-page-error" role="alert">{{ problem }}</p>
      <template v-if="current">
        <div class="agent-resource-bar">
          <div v-if="!renaming" class="agent-resource">
            <strong :title="current.title">{{ current.title }}</strong>
            <a v-if="activeContext" :href="activeContext"
              @click="openContext($event, current, page)">{{ current.context_title }} <ArrowUpRight :size="13" /></a>
            <small v-else>{{ current.context_title }} · {{ zh ? '不可用' : 'Unavailable' }}</small>
          </div>
          <label v-if="project?.total_pages">{{ zh ? '页码' : 'Page' }}
            <select v-model.number="page" :aria-label="zh ? '识谱页码' : 'OMR page'">
              <option v-for="item in project.pages" :key="item.number" :value="item.number">{{ item.number }}</option>
            </select>
          </label>
          <form v-if="renaming" class="agent-rename" @submit.prevent="rename">
            <input v-model="title" maxlength="120" :aria-label="zh ? '对话标题' : 'Conversation title'" required />
            <button type="submit" class="text-button">{{ zh ? '保存标题' : 'Save title' }}</button>
            <button type="button" class="text-button" @click="renaming = false">{{ zh ? '取消' : 'Cancel' }}</button>
          </form>
          <button v-else type="button" class="icon-button" :title="zh ? '重命名' : 'Rename'" :aria-label="zh ? '重命名' : 'Rename'"
            @click="renaming = true; title = current.title"><Pencil :size="16" /></button>
          <button type="button" class="icon-button agent-delete" :aria-label="zh ? '删除对话' : 'Delete conversation'" :title="zh ? '删除对话' : 'Delete conversation'"
            :disabled="deleting || state?.run?.state === 'running'" @click="remove"><Trash2 :size="17" /></button>
          <details v-if="reviewDiff?.length" class="agent-page-diff">
            <summary>{{ zh ? '查看 Kern 修改' : 'View Kern changes' }}</summary>
            <pre><template v-for="(change, index) in reviewDiff" :key="index"><span :data-change="change.added ? 'add' : change.removed ? 'remove' : ''">{{ change.value }}</span></template></pre>
          </details>
        </div>
        <AssistantChat v-if="endpoint"
          :key="current.id" standalone :endpoint="endpoint" :mode="mode" :selected-thread="current.id"
          :ready="ready" :page-number="page" :guidance="current.title"
          @thread="updateState" @select-page="page = $event" @open-score="emit('open-score', $event)" />
      </template>
      <div v-else-if="!loading" class="agent-page-empty">
        <span><Sparkles :size="36" :stroke-width="1.5" /></span>
        <h2>{{ zh ? '想聊聊哪首曲子？' : 'What are you playing?' }}</h2>
        <p>{{ zh ? '新建对话，让 MuseAgent 帮你查找乐谱、分析曲式或校订识谱结果。' : 'Start a conversation to find scores, analyze a piece or check a transcription with MuseAgent.' }}</p>
      </div>
    </div>
  </main>
</template>

<style scoped>
.agent-page {
  display: grid;
  grid-template-columns: clamp(17rem, 24%, 21rem) minmax(0, 1fr);
  min-height: 0;
  flex: 1;
  background: var(--bg);
}
.agent-sessions {
  display: flex;
  flex-direction: column;
  gap: .75rem;
  min-height: 0;
  padding: 1.15rem 1rem .6rem;
  background: var(--paper);
  border-right: 1px solid var(--line);
  overflow: auto;
}
.agent-sessions h1 { display: flex; align-items: center; gap: .5rem; font-size: 1.15rem; letter-spacing: -.025em; }
.agent-sessions h1 svg { color: var(--brand); }
.agent-session-form {
  display: grid;
  grid-template-columns: 1.1fr 1fr;
  gap: .65rem .5rem;
  padding-block: .35rem 1rem;
  border-bottom: 1px solid var(--line);
}
.agent-session-form label { display: grid; min-width: 0; gap: .35rem; font-size: .78rem; color: var(--muted); }
.agent-session-target, .agent-session-form .primary { grid-column: 1 / -1; }
.agent-session-form select, .agent-session-form input, .agent-rename input {
  width: 100%; min-width: 0; height: 36px; border: 1px solid var(--line); border-radius: 8px;
  padding: .38rem .48rem; background: var(--surface); color: var(--text); font: inherit; font-size: .82rem;
}
.agent-filter { display: flex; align-items: center; justify-content: space-between; gap: .4rem; font-weight: 600; font-size: .81rem; }
.agent-filter select { border: 0; background-color: var(--paper); color: var(--muted); font-size: .77rem; font-weight: 500; padding: .28rem; }
.agent-session-list { flex: 1 0 5rem; overflow: auto; display: flex; flex-direction: column; gap: .25rem; }
.agent-session-list p { margin: .6rem auto; font-size: .8rem; color: var(--muted); }
.agent-session-entry { display: grid; gap: .23rem; border-radius: 10px; transition: background .18s; }
.agent-session-entry:hover { background: var(--surface); }
.agent-session-entry:has(a[aria-current]) { background: var(--pale); color: var(--brand); }
.agent-session-entry > a:first-child { display: flex; align-items: center; gap: .52rem; min-width: 0; padding: .62rem .68rem 0; font-size: .86rem; }
.agent-session-entry > a svg { flex-shrink: 0; }
.agent-session-entry strong { font-weight: 610; }
.agent-session-entry :is(strong, small, .agent-context-link), .agent-resource > * { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.agent-session-entry small, .agent-context-link { padding: 0 .65rem .6rem 2.2rem; color: var(--muted); font-size: .75rem; }
.agent-context-link:hover, .agent-resource a:hover { color: var(--brand); text-decoration: underline; }
.agent-context-link svg, .agent-resource svg { vertical-align: middle; }
.agent-page-chat { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
.agent-page-chat :deep(.agent-chat) { flex: 1; }
.agent-resource-bar {
  display: flex; align-items: center; flex-wrap: wrap; gap: .3rem; padding: .67rem 1rem;
  border-bottom: 1px solid var(--line); background: var(--paper);
}
.agent-resource { display: grid; flex: 1; min-width: 0; gap: .2rem; font-size: .92rem; }
.agent-resource a { width: fit-content; max-width: 100%; color: var(--brand); font-size: .77rem; }
.agent-resource small { color: var(--muted); }
.agent-resource-bar label, .agent-rename { display: flex; align-items: center; gap: .5rem; font-size: .82rem; }
.agent-rename { flex: 1; min-width: 0; }
.agent-rename button { white-space: nowrap; }
.agent-page-empty {
  flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: safe center; gap: .65rem;
  overflow: auto; padding: 1rem; text-align: center;
  background: radial-gradient(ellipse at 50% 40%, color-mix(in srgb, var(--accent) 10%, transparent), transparent 58%);
}
.agent-page-empty span {
  display: grid; place-items: center; flex: 0 0 4.5rem; width: 4.5rem; border-radius: 23px;
  background: var(--pale); color: var(--brand); box-shadow: var(--shadow);
  border: 1px solid color-mix(in srgb, var(--brand) 24%, transparent); margin-bottom: .65rem;
}
.agent-page-empty h2 { font-size: clamp(1.3rem, 2.2vw, 2rem); letter-spacing: -.035em; }
.agent-page-empty p { max-width: 25rem; font-size: .92rem; line-height: 1.75; color: var(--muted); text-wrap: balance; }
.agent-page-error { padding: 1rem; color: var(--danger); }
.agent-page-diff { flex-basis: 100%; min-width: 0; font-size: .85rem; }
.agent-page-diff summary { cursor: pointer; }
.agent-page-diff pre { max-height: 10rem; overflow: auto; }
.agent-page-diff [data-change="add"] { background: color-mix(in srgb, var(--success) 18%, transparent); }
.agent-page-diff [data-change="remove"] { background: color-mix(in srgb, var(--danger) 18%, transparent); }
@media (max-width: 730px) {
  .agent-page { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
  .agent-sessions { padding: .45rem .65rem; gap: .42rem; border-right: 0; border-bottom: 1px solid var(--line); max-height: 36dvh; }
  .agent-sessions h1 { display: none; }
  .agent-session-form { grid-template-columns: 1.1fr 1fr auto; align-items: end; padding: 0; gap: .45rem; border: 0; }
  .agent-session-form .primary { grid-column: 3; grid-row: 1; min-height: 36px; padding: .4rem; font-size: .78rem; }
  .agent-session-target { grid-column: 1 / -1; }
  .agent-session-list { flex: none; flex-direction: row; }
  .agent-session-entry { flex: 0 0 auto; max-width: 14rem; }
  .agent-session-list p { margin: .1rem auto; }
  .agent-resource-bar { padding: .35rem .7rem; }
}
</style>
