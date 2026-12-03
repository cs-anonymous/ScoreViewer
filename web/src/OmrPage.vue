<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ArrowLeft, ArrowUpRight, Check, ChevronLeft, ChevronRight, CodeXml, Download,
  FileMusic, Image, Music2, RotateCcw, UploadCloud, X, ZoomIn,
} from '@lucide/vue'

const props = defineProps({ taskId: String, settings: Object })
const emit = defineEmits(['navigate', 'open-score', 'settings'])

const statuses = { queued: 'Queued', running: 'Recognizing', ready: 'Recognized', failed: 'Needs attention' }
const historyOptions = [
  { id: 'all', label: 'All conversions' },
  { id: 'pending', label: 'Awaiting export' },
  { id: 'exported', label: 'Exported to Library' },
]
const blankPage = '**kern\t**kern\n*clefF4\t*clefG2\n=1\t=1\n1r\t1r\n==\t==\n*-\t*-\n'
const knownTypes = '.pdf,.png,.jpg,.jpeg,.webp'
const tasks = ref([])
const task = ref(null)
const selectedPage = ref(1)
const page = ref(null)
const text = ref('')
const baseline = ref('')
const reviewed = ref(false)
const saved = ref('')
const viewerMode = ref('score')
const previewReady = ref(false)
const renderError = ref('')
const renderable = ref(false)
const originalExpanded = ref(false)
const sourceImageError = ref(false)
const loading = ref(true)
const loadingPage = ref(false)
const uploading = ref(false)
const pendingAction = ref(null)
const dragging = ref(false)
const routeProblem = ref('')
const pageProblem = ref('')
const exportProblem = ref('')
const picker = ref(null)
const editor = ref(null)
const exportDialog = ref(null)
const settingsDialog = ref(null)
const metadata = ref({ title: '', composer: '', style: '' })

let pollTimer
let taskRequest
let pageRequest
let dragDepth = 0
let previewErrorTimer

const taskUrl = computed(() => '/api/omr/' + encodeURIComponent(props.taskId))
const pageUrl = computed(() => taskUrl.value + '/pages/' + selectedPage.value)
const defaultViewerMode = computed(() => props.settings?.viewerMode === 'source' ? 'source' : 'score')
const historyFilter = computed(() => historyOptions.find(item => item.id === props.settings?.historyFilter)?.id ?? 'all')
const visibleTasks = computed(() => {
  if (historyFilter.value === 'all') return tasks.value
  return tasks.value.filter(task => Boolean(task.library_id) === (historyFilter.value === 'exported'))
})
const summary = computed(() => task.value?.pages?.find(item => item.number === selectedPage.value))
const reviewedCount = computed(() => task.value?.pages.filter(item => item.reviewed).length ?? 0)
const running = computed(() => ['queued', 'running'].includes(task.value?.status))
const dirty = computed(() => text.value !== baseline.value)
const reviewable = computed(() => Boolean(page.value && renderable.value && (page.value.text || dirty.value)))
const canExport = computed(() => Boolean(task.value?.total_pages && !running.value &&
  !dirty.value && !loadingPage.value && !pendingAction.value &&
  task.value.pages.every(item => item.status === 'ready')))
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

async function request(url, options) {
  const response = await fetch(url, options)
  if (response.ok) return response.json()
  const data = await response.json().catch(() => null)
  const detail = data?.detail
  throw new Error(typeof detail === 'string' ? detail : detail?.[0]?.msg || 'The OMR request could not be completed.')
}

function json(method, data) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

function timeLabel(value) {
  const date = new Date(value)
  return value && !Number.isNaN(date.getTime()) ? dateFormat.format(date) : ''
}

function syncSource() {
  if (!page.value || !previewReady.value) return
  const current = editor.value?.contentWindow?.ScoreViewer?.getText()
  if (typeof current === 'string') text.value = current
}

function canLeave() {
  syncSource()
  return !dirty.value || window.confirm('Leave this OMR page and discard unsaved changes?')
}

function openSettings() {
  settingsDialog.value?.showModal()
}

defineExpose({ canLeave, openSettings })

function updateSettings(change) {
  emit('settings', { viewerMode: defaultViewerMode.value, historyFilter: historyFilter.value, ...change })
}

function beforeUnload(event) {
  syncSource()
  if (dirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

function resetPage() {
  pageRequest?.abort()
  page.value = null
  text.value = ''
  baseline.value = ''
  reviewed.value = false
  saved.value = ''
  sourceImageError.value = false
  loadingPage.value = false
  renderable.value = false
  renderError.value = ''
  pageProblem.value = ''
}

async function getPage() {
  pageRequest?.abort()
  const controller = new AbortController()
  pageRequest = controller
  const url = pageUrl.value
  loadingPage.value = true
  pageProblem.value = ''
  try {
    const result = await request(url, { signal: controller.signal })
    if (controller.signal.aborted) return
    baseline.value = result.text || result.generated || ''
    text.value = baseline.value
    reviewed.value = result.reviewed
    page.value = result
    renderCurrent()
  } catch (error) {
    if (!controller.signal.aborted) pageProblem.value = error.message
  } finally {
    if (!controller.signal.aborted) loadingPage.value = false
  }
}

function selectPage(number) {
  if (!Number.isInteger(number) || number < 1 || number > task.value.total_pages ||
    number === selectedPage.value || pendingAction.value || !canLeave()) return
  resetPage()
  selectedPage.value = number
  originalExpanded.value = false
  if (['ready', 'failed'].includes(summary.value?.status)) void getPage()
}

function schedulePoll() {
  clearTimeout(pollTimer)
  const active = props.taskId ? running.value : tasks.value.some(item => ['queued', 'running'].includes(item.status))
  if (active) pollTimer = setTimeout(() => void refresh(true), 1700)
}

async function refresh(background = false) {
  taskRequest?.abort()
  const controller = new AbortController()
  taskRequest = controller
  const taskId = props.taskId
  if (!background) {
    loading.value = true
    routeProblem.value = ''
  }
  try {
    const result = await request(taskId ? taskUrl.value : '/api/omr', { signal: controller.signal })
    if (controller.signal.aborted) return
    routeProblem.value = ''
    if (!taskId) {
      tasks.value = result
    } else {
      task.value = result
      if (!page.value && !loadingPage.value && ['ready', 'failed'].includes(summary.value?.status)) {
        void getPage()
      }
    }
    schedulePoll()
  } catch (error) {
    if (controller.signal.aborted) return
    routeProblem.value = error.message
    schedulePoll()
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

watch(() => props.taskId, () => {
  clearTimeout(pollTimer)
  task.value = null
  resetPage()
  selectedPage.value = 1
  viewerMode.value = defaultViewerMode.value
  originalExpanded.value = false
  void refresh()
}, { immediate: true })

async function upload(file) {
  if (!file || uploading.value) return
  uploading.value = true
  routeProblem.value = ''
  const body = new FormData()
  body.append('file', file)
  const fromTask = props.taskId
  try {
    const created = await request('/api/omr', { method: 'POST', body })
    if (props.taskId === fromTask) emit('navigate', '/omr/' + created.id)
  } catch (error) {
    if (props.taskId === fromTask) routeProblem.value = error.message
  } finally {
    uploading.value = false
  }
}

function selectFile(event) {
  const file = event.target.files[0]
  event.target.value = ''
  void upload(file)
}

function dragEnter(event) {
  if (!event.dataTransfer.types.includes('Files')) return
  dragDepth++
  dragging.value = true
}

function dragLeave() {
  if (dragDepth > 0) dragDepth--
  dragging.value = dragDepth > 0
}

function dropFile(event) {
  dragDepth = 0
  dragging.value = false
  void upload(event.dataTransfer.files[0])
}

function configureViewer() {
  const viewer = editor.value?.contentWindow?.ScoreViewer
  if (!viewer) return
  viewer.setOptions({
    showSource: viewerMode.value === 'source', sourceOnly: viewerMode.value === 'source',
    breaks: 'source', zoom: 42, pagesPerRow: 1, paper: 'light',
  })
}

function checkViewer() {
  if (!editor.value?.contentWindow?.ScoreViewer || previewReady.value) return
  previewReady.value = true
  clearTimeout(previewErrorTimer)
  configureViewer()
  renderCurrent()
}

function renderCurrent() {
  const viewer = editor.value?.contentWindow?.ScoreViewer
  if (!viewer || !previewReady.value || !page.value) return
  renderable.value = false
  renderError.value = ''
  const prior = text.value
  try {
    const normalized = viewer.open(prior)
    if (baseline.value === prior) baseline.value = normalized
    text.value = normalized
  } catch (error) {
    renderError.value = error.message
    viewerMode.value = 'source'
    viewer.open(prior, { normalize: false })
  }
}

watch(viewerMode, configureViewer)
watch(defaultViewerMode, mode => { viewerMode.value = mode })

function receive(event) {
  if (event.origin !== location.origin || event.source !== editor.value?.contentWindow) return
  switch (event.data?.type) {
    case 'scoreviewer:ready':
      checkViewer()
      break
    case 'scoreviewer:change':
      syncSource()
      renderable.value = false
      saved.value = ''
      break
    case 'scoreviewer:rendered':
      renderable.value = Boolean(event.data.pages > 0 && text.value.trim())
      if (renderable.value) renderError.value = ''
      break
    case 'scoreviewer:error':
      renderable.value = false
      renderError.value = event.data.message
      if (page.value?.text && !dirty.value && !page.value.reviewed) viewerMode.value = 'source'
      break
    case 'scoreviewer:save':
      void savePage(false)
      break
  }
}

async function savePage(markReviewed) {
  syncSource()
  if (!page.value || pendingAction.value || (markReviewed ? !reviewable.value : !dirty.value)) return
  const savingPage = page.value
  const url = pageUrl.value
  const snapshot = text.value
  pendingAction.value = markReviewed ? 'review' : 'save'
  saved.value = ''
  pageProblem.value = ''
  try {
    const result = await request(url, json('PUT', {
      text: snapshot, reviewed: markReviewed || (!dirty.value && reviewed.value), revision: savingPage.revision,
    }))
    if (page.value !== savingPage) return
    page.value = result
    baseline.value = result.text
    reviewed.value = result.reviewed
    if (summary.value) summary.value.reviewed = result.reviewed
    saved.value = result.reviewed ? 'Review saved' : 'Draft saved'
    void refresh(true)
  } catch (error) {
    if (page.value === savingPage) pageProblem.value = error.message
  } finally {
    pendingAction.value = null
  }
}

function startCorrection() {
  text.value = blankPage
  viewerMode.value = 'source'
  renderCurrent()
}

function restoreRecognition() {
  if (!page.value?.generated || !window.confirm('Replace the editor text with the original Transcoda recognition?')) return
  text.value = page.value.generated
  viewerMode.value = 'source'
  saved.value = ''
  renderCurrent()
}

async function retry() {
  if (pendingAction.value || !canLeave()) return
  pendingAction.value = 'retry'
  const url = taskUrl.value
  routeProblem.value = ''
  try {
    const result = await request(url + '/retry', { method: 'POST' })
    if (url !== taskUrl.value) return
    task.value = result
    if (!['ready', 'failed'].includes(summary.value?.status)) resetPage()
    schedulePoll()
  } catch (error) {
    if (url === taskUrl.value) routeProblem.value = error.message
  } finally {
    pendingAction.value = null
  }
}

function openExport() {
  if (!canExport.value) return
  metadata.value = {
    title: task.value.title || task.value.filename.replace(/\.[^.]+$/, ''),
    composer: task.value.composer || '',
    style: task.value.style || '',
  }
  exportProblem.value = ''
  exportDialog.value.showModal()
}

async function exportScore() {
  if (!canExport.value) return
  pendingAction.value = 'export'
  exportProblem.value = ''
  const url = taskUrl.value
  try {
    const result = await request(url + '/export', json('POST', metadata.value))
    if (url !== taskUrl.value) return
    task.value.library_id = result.id
    exportDialog.value.close()
    emit('open-score', result.id)
  } catch (error) {
    if (url === taskUrl.value) exportProblem.value = error.message
  } finally {
    pendingAction.value = null
  }
}

onMounted(() => {
  addEventListener('message', receive)
  addEventListener('beforeunload', beforeUnload)
})

watch(editor, iframe => {
  previewReady.value = false
  clearTimeout(previewErrorTimer)
  if (iframe) {
    checkViewer()
    if (!previewReady.value) {
      previewErrorTimer = setTimeout(() => {
        renderError.value = 'The score editor did not start. Reload this page to try again.'
      }, 15000)
    }
  }
})

onBeforeUnmount(() => {
  removeEventListener('message', receive)
  removeEventListener('beforeunload', beforeUnload)
  taskRequest?.abort()
  pageRequest?.abort()
  clearTimeout(pollTimer)
  clearTimeout(previewErrorTimer)
})
</script>

<template>
  <main v-if="!taskId" class="content-page omr-home">
    <div class="page-heading">
      <div>
        <h1>Optical music recognition</h1>
        <p>Convert sheet music to editable Humdrum with Transcoda.</p>
      </div>
    </div>

    <div class="omr-home-grid">
      <section class="omr-upload" :class="{ dragging }" aria-label="Upload sheet music" @dragenter.prevent="dragEnter" @dragleave.prevent="dragLeave" @dragover.prevent @drop.prevent="dropFile">
        <div class="omr-upload-icon"><UploadCloud :size="24" :stroke-width="1.6" /></div>
        <h2>New conversion</h2>
        <p>Drop a score PDF or a PNG, JPG, or WebP image here.</p>
        <input ref="picker" type="file" :accept="knownTypes" hidden @change="selectFile" />
        <button class="primary" :disabled="uploading" type="button" @click="picker.click()">
          <UploadCloud v-if="!uploading" :size="17" /><span v-else class="spinner"></span>
          {{ uploading ? 'Uploading…' : 'Choose file' }}
        </button>
        <p v-if="routeProblem && !loading" class="omr-problem" role="alert">{{ routeProblem }}</p>
      </section>

      <section class="omr-history" aria-labelledby="omr-history-heading">
        <header><h2 id="omr-history-heading">Conversions</h2></header>
        <p v-if="loading" class="omr-empty">Loading conversions…</p>
        <p v-else-if="!tasks.length" class="omr-empty">Uploaded scores will appear here.</p>
        <p v-else-if="!visibleTasks.length" class="omr-empty">No conversions match your history filter.</p>
        <ul v-else>
          <li v-for="item in visibleTasks" :key="item.id">
            <a :href="'/omr/' + item.id" class="omr-task-link" @click.exact.prevent="emit('navigate', '/omr/' + item.id)">
              <span class="omr-file-icon"><FileMusic :size="20" :stroke-width="1.6" /></span>
              <span class="omr-task-name">
                <strong>{{ item.filename }}</strong>
                <small>{{ timeLabel(item.created_at) }}<template v-if="item.total_pages"> · <template v-if="item.status === 'running'">{{ item.completed_pages }} / </template>{{ item.total_pages }} {{ item.total_pages === 1 ? 'page' : 'pages' }}</template></small>
              </span>
              <span class="omr-status" :data-status="item.status">{{ item.library_id ? 'In Library' : statuses[item.status] }}</span>
              <ChevronRight :size="16" class="omr-task-chevron" />
            </a>
          </li>
        </ul>
      </section>
    </div>
  </main>

  <main v-else class="omr-review">
    <a href="/omr" class="omr-back" @click.exact.prevent="emit('navigate', '/omr')"><ArrowLeft :size="15" /> Conversions</a>
    <p v-if="!task && loading" class="omr-empty">Loading conversion…</p>
    <p v-if="routeProblem" class="omr-problem" role="alert">{{ routeProblem }}</p>

    <template v-if="task">
      <header class="omr-review-heading">
        <div>
          <h1>{{ task.filename }}</h1>
          <div class="omr-review-meta">
            <span class="omr-status" :data-status="task.status">{{ statuses[task.status] }}</span>
            <span v-if="task.total_pages">{{ task.completed_pages }} / {{ task.total_pages }} pages processed</span>
            <span v-if="reviewedCount">{{ reviewedCount }} reviewed</span>
          </div>
        </div>
        <div class="omr-tools">
          <a class="secondary omr-download" :href="taskUrl + '/source'" download><Download :size="16" /> Original file</a>
          <button v-if="task.status === 'failed'" type="button" class="secondary" :disabled="Boolean(pendingAction)" @click="retry">
            <RotateCcw :size="16" /> Retry recognition
          </button>
          <button v-if="task.library_id" type="button" class="secondary" @click="emit('open-score', task.library_id)">
            Open in Reader <ArrowUpRight :size="16" />
          </button>
          <button type="button" class="primary" :disabled="!canExport" :title="dirty ? 'Save corrections before exporting' : undefined" @click="openExport">
            {{ task.library_id ? 'Export another copy' : 'Export to Library' }} <ArrowUpRight :size="16" />
          </button>
        </div>
      </header>

      <progress v-if="running && task.total_pages" class="omr-progress" :value="task.completed_pages" :max="task.total_pages" aria-label="Recognition progress"></progress>
      <p v-if="task.error" class="omr-problem" role="alert">{{ task.error }}</p>
      <p v-if="!task.total_pages" class="omr-empty">{{ task.status === 'failed' ? 'The original pages could not be opened.' : 'Preparing the original pages…' }}</p>

      <template v-if="task.total_pages">
        <nav class="omr-pages" aria-label="Original pages">
          <button type="button" class="icon-button" aria-label="Previous page" :disabled="selectedPage === 1 || Boolean(pendingAction)" @click="selectPage(selectedPage - 1)"><ChevronLeft :size="18" /></button>
          <div class="omr-page-list">
            <button v-for="item in task.pages" :key="item.number" type="button" class="omr-page" :data-status="item.status"
              :aria-label="'Page ' + item.number + ', ' + (item.reviewed ? 'reviewed' : statuses[item.status] || item.status)"
              :aria-current="item.number === selectedPage ? 'page' : undefined" :disabled="Boolean(pendingAction)" @click="selectPage(item.number)">
              {{ item.number }}<Check v-if="item.reviewed" :size="13" /><i v-else aria-hidden="true"></i>
            </button>
          </div>
          <button type="button" class="icon-button" aria-label="Next page" :disabled="selectedPage === task.total_pages || Boolean(pendingAction)" @click="selectPage(selectedPage + 1)"><ChevronRight :size="18" /></button>
        </nav>

        <div class="omr-comparison">
          <section class="omr-pane" aria-labelledby="omr-original-heading">
            <header class="omr-pane-heading">
              <h2 id="omr-original-heading"><Image :size="16" /> Original · page {{ selectedPage }}</h2>
              <button type="button" class="icon-button" :aria-pressed="originalExpanded" aria-label="View original at full size" title="View original at full size" @click="originalExpanded = !originalExpanded">
                <ZoomIn :size="18" />
              </button>
            </header>
            <div class="omr-pane-body omr-original" :class="{ expanded: originalExpanded }">
              <img v-if="!sourceImageError" :key="pageUrl" :src="pageUrl + '/image'" :alt="'Original sheet music, page ' + selectedPage" @error="sourceImageError = true" />
              <p v-else class="omr-empty">The original page preview could not be loaded.</p>
            </div>
          </section>

          <section class="omr-pane" aria-labelledby="omr-result-heading">
            <header class="omr-pane-heading">
              <h2 id="omr-result-heading"><Music2 :size="16" /> Result</h2>
              <div v-if="page && (page.text || text)" class="omr-switch" aria-label="Result view">
                <button type="button" :aria-pressed="viewerMode === 'score'" @click="viewerMode = 'score'">Score</button>
                <button type="button" :aria-pressed="viewerMode === 'source'" @click="viewerMode = 'source'"><CodeXml :size="15" /> Kern</button>
              </div>
            </header>
            <p v-if="summary?.error" class="omr-pane-notice">{{ summary.error }}</p>
            <p v-if="page?.generated?.startsWith('!! Transcoda stopped before completing this page.')" class="omr-pane-notice">
              Recognition stopped before the end of this page. Check it against the original.
            </p>
            <p v-if="renderError" class="omr-pane-notice" role="alert">{{ renderError }}</p>
            <div class="omr-pane-body omr-result">
              <iframe v-if="page" v-show="page.text || text" ref="editor" src="/vhv/?scoreviewer=1&workspace=omr" title="Recognition score and kern editor" @load="checkViewer" />
              <div v-if="!page || (!page.text && !text)" class="omr-result-empty">
                <p>{{ loadingPage ? 'Loading result…' : summary?.status === 'failed' ? 'Recognition did not produce a result.' : 'Waiting for recognition…' }}</p>
                <button v-if="page && !text" type="button" class="text-button" @click="startCorrection">Start a manual correction</button>
                <button v-if="pageProblem" type="button" class="text-button" @click="getPage">Reload page result</button>
              </div>
            </div>
            <footer v-if="page || pageProblem" class="omr-pane-footer">
              <div class="omr-save-message" aria-live="polite">
                <p v-if="pageProblem" class="omr-problem">{{ pageProblem }}</p>
                <span v-else-if="dirty">Unsaved changes</span>
                <span v-else-if="saved">{{ saved }}</span>
                <span v-else-if="reviewed"><Check :size="15" /> Reviewed</span>
              </div>
              <div v-if="page" class="omr-tools">
                <button v-if="page.generated && (dirty || page.text !== page.generated)" type="button" class="icon-button" aria-label="Restore recognition" title="Restore recognition" :disabled="Boolean(pendingAction) || !previewReady" @click="restoreRecognition"><RotateCcw :size="16" /></button>
                <button type="button" class="secondary" :disabled="!dirty || Boolean(pendingAction)" @click="savePage(false)">Save draft</button>
                <button type="button" class="primary" :disabled="!reviewable || (reviewed && !dirty) || Boolean(pendingAction)" @click="savePage(true)"><Check :size="15" /> Mark reviewed</button>
              </div>
            </footer>
          </section>
        </div>
      </template>

      <dialog ref="exportDialog" aria-labelledby="omr-export-heading">
        <form @submit.prevent="exportScore">
          <h2 id="omr-export-heading">{{ task.library_id ? 'Export another copy' : 'Export to Library' }}</h2>
          <label>Title <input v-model.trim="metadata.title" required maxlength="250" autofocus /></label>
          <label>Composer <input v-model.trim="metadata.composer" maxlength="250" /></label>
          <label>Style <input v-model.trim="metadata.style" maxlength="250" /></label>
          <p v-if="exportProblem" role="alert">{{ exportProblem }}</p>
          <div class="dialog-actions">
            <button type="button" class="secondary" @click="exportDialog.close()">Cancel</button>
            <button type="submit" class="primary" :disabled="Boolean(pendingAction)">Export score</button>
          </div>
        </form>
      </dialog>
    </template>
  </main>

  <dialog ref="settingsDialog" aria-labelledby="omr-settings-heading">
    <header class="recordings-heading">
      <h2 id="omr-settings-heading">OMR settings</h2>
      <button type="button" class="icon-button" aria-label="Close OMR settings" @click="settingsDialog.close()"><X :size="18" /></button>
    </header>
    <label class="setting-row">
      <span>Default review view</span>
      <select :value="defaultViewerMode" @change="updateSettings({ viewerMode: $event.target.value })">
        <option value="score">Score</option>
        <option value="source">Kern</option>
      </select>
    </label>
    <label class="setting-row">
      <span>Show in conversion history</span>
      <select :value="historyFilter" @change="updateSettings({ historyFilter: $event.target.value })">
        <option v-for="item in historyOptions" :key="item.id" :value="item.id">{{ item.label }}</option>
      </select>
    </label>
  </dialog>
</template>

<style scoped>
.omr-home-grid {
  display: grid; grid-template-columns: minmax(230px, 1fr) minmax(0, 2fr); align-items: start; gap: 1.1rem;
}
.omr-upload, .omr-history, .omr-pane {
  background: white; border: 1px solid var(--line); border-radius: 14px; overflow: hidden;
}
.omr-upload {
  padding: clamp(1.1rem, 3vw, 2rem); text-align: center; border: 1.5px dashed #bacbe4;
  transition: background .18s, border-color .18s;
}
.omr-upload.dragging { background: var(--pale); border-color: var(--accent); }
.omr-upload-icon, .omr-file-icon {
  display: grid; place-items: center; background: var(--pale); color: var(--brand); flex: 0 0 auto;
}
.omr-upload-icon { width: 48px; height: 48px; border-radius: 13px; margin: 0 auto .8rem; }
.omr-upload h2, .omr-history h2 { font-size: 1rem; font-weight: 690; }
.omr-upload p { color: var(--muted); margin: .38rem 0 .9rem; font-size: .85rem; line-height: 1.45; }
.omr-upload .primary { min-width: 8rem; }
.omr-history header { padding: 1rem 1.05rem; border-bottom: 1px solid var(--line); }
.omr-history ul { list-style: none; padding: 0; margin: 0; }
.omr-history li + li { border-top: 1px solid #eef1f6; }
.omr-task-link { display: flex; align-items: center; gap: .7rem; padding: .65rem .9rem; }
.omr-task-link:hover { background: #f7faff; }
.omr-file-icon { width: 38px; height: 38px; border-radius: 9px; }
.omr-task-name { display: grid; gap: .18rem; flex: 1; min-width: 0; }
.omr-task-name strong { font-size: .88rem; font-weight: 660; overflow-wrap: anywhere; }
.omr-task-name small, .omr-task-chevron { color: var(--muted); }
.omr-task-name small { font-size: .75rem; }
.omr-task-chevron { flex: 0 0 auto; }
.omr-status {
  display: inline-flex; align-items: center; border-radius: 20px; padding: .27rem .52rem;
  background: #eef2f7; color: #44576f; font-size: .72rem; font-weight: 650; line-height: 1.1; white-space: nowrap;
}
.omr-status[data-status="running"] { background: #e5efff; color: #124ab3; }
.omr-status[data-status="ready"] { background: #e4f5ec; color: #25624b; }
.omr-status[data-status="failed"] { background: #fff0dc; color: #824713; }
.omr-empty { padding: 1rem; color: var(--muted); font-size: .87rem; }
.omr-problem, .omr-upload .omr-problem { color: #883a2e; font-size: .83rem; overflow-wrap: anywhere; }

.omr-review {
  width: 100%; max-width: 1700px; margin: 0 auto; padding: .85rem clamp(.72rem, 2vw, 1.8rem) 1.6rem;
}
.omr-back { display: inline-flex; align-items: center; gap: .32rem; font-size: .82rem; color: var(--brand); font-weight: 630; margin-bottom: .66rem; }
.omr-review-heading { display: flex; justify-content: space-between; align-items: center; gap: .9rem; margin-bottom: .75rem; }
.omr-review-heading h1 { font-size: clamp(1.35rem, 3vw, 2.02rem); letter-spacing: -.04em; overflow-wrap: anywhere; }
.omr-review-meta { display: flex; align-items: center; flex-wrap: wrap; gap: .42rem .66rem; color: var(--muted); font-size: .8rem; margin-top: .36rem; }
.omr-tools { display: flex; flex: 0 0 auto; align-items: center; gap: .42rem; flex-wrap: wrap; }
.omr-tools .primary, .omr-tools .secondary { min-height: 36px; padding: .32rem .57rem; font-size: .78rem; }
.omr-progress { display: block; width: 100%; height: 5px; accent-color: var(--accent); margin: 0 0 .55rem; border: 0; }
.omr-review > .omr-problem { padding: .52rem 0; }
.omr-pages {
  display: flex; align-items: center; justify-content: space-between; gap: .52rem; background: white;
  border: 1px solid var(--line); border-radius: 10px; margin: .65rem 0 .7rem; padding: .17rem .22rem;
}
.omr-pages > .icon-button { align-self: stretch; }
.omr-page-list { display: flex; flex: 1; gap: .25rem; min-width: 0; padding: .2rem; overflow: auto; }
.omr-page {
  display: inline-flex; flex: 0 0 auto; gap: .28rem; align-items: center; justify-content: center; min-width: 38px;
  min-height: 29px; padding: .2rem .36rem; border: 1px solid transparent; border-radius: 6px;
  background: #f4f6fa; color: #34445b; font-size: .8rem; font-variant-numeric: tabular-nums;
}
.omr-page[aria-current] { background: var(--pale); color: var(--brand); border-color: #abc4ef; font-weight: 680; }
.omr-page i { width: 6px; height: 6px; background: #a5aebd; border-radius: 50%; }
.omr-page[data-status="ready"] i, .omr-page svg { color: #267253; background: transparent; }
.omr-page[data-status="ready"] i { background: #428c6b; }
.omr-page[data-status="running"] i { background: var(--accent); }
.omr-page[data-status="failed"] i { background: #ba7137; }

.omr-comparison { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); align-items: start; gap: .78rem; }
.omr-pane { min-width: 0; display: flex; flex-direction: column; }
.omr-pane-heading {
  display: flex; gap: .5rem; justify-content: space-between; align-items: center; min-height: 44px;
  padding: .2rem .64rem; border-bottom: 1px solid var(--line);
}
.omr-pane-heading h2 { font-size: .85rem; font-weight: 670; display: flex; align-items: center; gap: .36rem; }
.omr-pane-heading h2 svg { color: var(--muted); }
.omr-pane-heading .icon-button { min-height: 32px; min-width: 32px; }
.omr-pane-body { flex: 1 1 auto; position: relative; height: max(430px, calc(100dvh - 295px)); }
.omr-original { overflow: auto; background: #f0f3f7; }
.omr-original img { display: block; min-width: 0; width: 100%; height: auto; margin: 0 auto; }
.omr-original.expanded img { width: auto; }
.omr-switch { display: flex; gap: .13rem; padding: .16rem; background: #eff3f8; border-radius: 7px; }
.omr-switch button {
  display: flex; gap: .24rem; align-items: center; padding: .23rem .45rem;
  border: 0; border-radius: 5px; background: transparent; color: var(--muted); font-size: .78rem; font-weight: 630;
}
.omr-switch button[aria-pressed="true"] { background: white; color: var(--brand); box-shadow: 0 1px 3px #2034581a; }
.omr-result iframe { position: absolute; inset: 0; display: block; width: 100%; height: 100%; border: 0; }
.omr-result-empty { position: absolute; inset: 0; display: grid; place-content: center; gap: .4rem; text-align: center; color: var(--muted); font-size: .85rem; background: #fbfcfe; }
.omr-pane-notice { background: #fff4e3; color: #784921; padding: .42rem .62rem; font-size: .78rem; overflow-wrap: anywhere; }
.omr-pane-footer { display: flex; align-items: center; justify-content: space-between; gap: .5rem; padding: .4rem .48rem; border-top: 1px solid var(--line); }
.omr-save-message { color: var(--muted); font-size: .77rem; }
.omr-save-message span { display: inline-flex; align-items: center; gap: .23rem; }
@media (max-width: 860px) {
  .omr-review-heading { align-items: flex-start; flex-direction: column; }
}
@media (max-width: 680px) {
  .omr-home-grid, .omr-comparison { grid-template-columns: 1fr; }
  .omr-pane-body { height: min(58dvh, 31rem); }
  .omr-task-link { padding-inline: .55rem; gap: .4rem; }
  .omr-task-chevron { display: none; }
  .omr-pane-footer { flex-wrap: wrap; }
}
</style>
