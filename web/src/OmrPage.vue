<script setup>
import { computed, inject, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  ArrowLeft, ArrowUpRight, Check, ChevronLeft, ChevronRight, CodeXml, Download,
  FileMusic, History, Image, Play, RotateCcw, Save, Square, UploadCloud, ZoomIn,
} from '@lucide/vue'
import { OMR_HISTORY_OPTIONS as historyOptions } from './panelSettings.js'
import AssistantChat from './AssistantChat.vue'
import KernRhythmIssues from './KernRhythmIssues.vue'
import PageProgress from './PageProgress.vue'
import PlaybackSpeed from './PlaybackSpeed.vue'
import PlaybackTimeline from './PlaybackTimeline.vue'
import VersionHistory from './VersionHistory.vue'
import { kernChanges, sourceHash } from './kernReview.js'
import { usePlayback } from './usePlayback.js'

const props = defineProps({
  taskId: String, settings: Object, soundFont: Object, rate: { type: Number, required: true },
  assistantDock: Object, assistantOpen: Boolean, assistantExpanded: Boolean, assistantThread: String, initialPage: Number,
})
const emit = defineEmits(['navigate', 'open-score', 'rate', 'assistant-toggle', 'assistant-expand', 'open-agent', 'deleted'])
const language = inject('language')
const zh = computed(() => language.value === 'zh')

const statuses = computed(() => zh.value
  ? { queued: '排队中', running: '识谱中', ready: '已识谱', failed: '需处理' }
  : { queued: 'Queued', running: 'Recognizing', ready: 'Recognized', failed: 'Needs attention' })
const blankPage = '**kern\t**kern\n*clefF4\t*clefG2\n=1\t=1\n1r\t1r\n==\t==\n*-\t*-\n'
const defaultReviewPrompt = `请逐页对照原谱校订现有的 Humdrum Kern。
1. 补全原谱中的力度、渐强渐弱、重音、连音线、延音线和高低八度等音乐记号，并对齐到对应的音符、声部和起止位置。
2. 识别原谱印出的标题、作者或作曲者、以及谱内的文字标注。将标题和作曲者写入相应的元信息字段，其他署名和标注按原谱放在对应位置。
3. 核对转录中的音高和升、降、还原记号。修正能从原谱确认的错误，保留正确的音符、节奏、小节和声部。
请用标准 Humdrum 记法返回完整的校订页，简述修改的位置，并指出看不清或跨页无法确认的地方。`
const knownTypes = '.pdf,.png,.jpg,.jpeg,.webp'
const tasks = ref([])
const task = ref(null)
const selectedPage = ref(1)
const page = ref(null)
const text = ref('')
const baseline = ref('')
const reviewed = ref(false)
const saved = ref('')
const previewReady = ref(false)
const renderError = ref('')
const rhythmIssues = ref([])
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
const resultPane = ref(null)
const defaultKernWidth = 100 / 3
const kernWidth = ref(defaultKernWidth)
const assistant = ref(null)
const versionHistory = ref(null)
const agentPreview = ref(null)
const projectProblem = ref('')
const exportNotice = ref('')
const drafts = ref(new Map())
const exportDialog = ref(null)
const metadata = ref({ title: '', composer: '', style: '' })
const exportRange = ref({ start_page: 1, end_page: 1 })

let pollTimer
let taskRequest
let pageRequest
let dragDepth = 0
let previewErrorTimer

const taskUrl = computed(() => '/api/omr/' + encodeURIComponent(props.taskId))
const pageUrl = computed(() => taskUrl.value + '/pages/' + selectedPage.value)
const historyFilter = computed(() => historyOptions.find(item => item.id === props.settings?.historyFilter)?.id ?? 'all')
const visibleTasks = computed(() => {
  if (historyFilter.value === 'all') return tasks.value
  return tasks.value.filter(task => Boolean(task.library_id) === (historyFilter.value === 'exported'))
})
const summary = computed(() => task.value?.pages?.find(item => item.number === selectedPage.value))
const reviewedCount = computed(() => task.value?.pages.filter(item => item.reviewed).length ?? 0)
const running = computed(() => ['queued', 'running'].includes(task.value?.status))
const projectReview = computed(() => task.value?.project_review)
const projectActive = computed(() => ['queued', 'running'].includes(projectReview.value?.status))
const projectPages = computed(() => new Map(projectReview.value?.pages.map(item => [item.number, item])))
const projectPage = computed(() => projectPages.value.get(selectedPage.value))
const projectChanges = computed(() => projectReview.value?.pages.filter(item => item.status === 'changed').length ?? 0)
const projectPaused = computed(() => ['failed', 'stopped'].includes(projectReview.value?.status))
const legacyReview = computed(() => projectReview.value && !projectReview.value.auto_apply)
const canApplyReview = computed(() => projectChanges.value > 0 && !projectActive.value && !projectDirty.value && !pendingAction.value)
const projectFailure = computed(() => projectPage.value?.status === 'failed' ? projectPage.value :
  projectReview.value?.pages.find(item => item.status === 'failed'))
const reviewNotes = computed(() => page.value?.review_notes ?? [])
const savedProofreadingNote = computed(() => {
  const note = page.value?.proofreading_note
  return reviewNotes.value.includes(note) ? '' : note
})
const pendingProofreadingNote = computed(() => {
  const projectNote = legacyReview.value && projectPage.value?.message
  const note = projectNote || agentPreview.value?.message || drafts.value.get(selectedPage.value)?.proofreading_note
  return reviewNotes.value.includes(note) ? '' : note
})
const projectPageLabels = computed(() => zh.value
  ? { queued: '等待校订', running: '校订中', changed: '等待核验', unchanged: '无修改', applied: '已应用', reverted: '已撤销', failed: '校订失败', stopped: '已停止' }
  : { queued: 'Waiting for review', running: 'Reviewing', changed: 'Awaiting verification', unchanged: 'No changes',
    applied: 'Review applied', reverted: 'Review reverted', failed: 'Review needs attention', stopped: 'Review stopped' })
const dirty = computed(() => text.value !== baseline.value)
const kernUnsaved = computed(() => (agentPreview.value?.editorText ?? text.value) !== baseline.value)
const kernSaveStatus = computed(() => kernUnsaved.value
  ? (zh.value ? '未保存' : 'Unsaved changes') : page.value?.text ? (zh.value ? '已保存' : 'Saved') : '')
const projectDirty = computed(() => drafts.value.size > 0 || dirty.value)
const reviewable = computed(() => Boolean(page.value && renderable.value && (page.value.text || dirty.value)))
const canExport = computed(() => Boolean(!pendingAction.value && task.value?.pages.some(item => item.status === 'ready')))
const validExportRange = computed(() => {
  const { start_page: start, end_page: end } = exportRange.value
  return Number.isInteger(start) && Number.isInteger(end) && start >= 1 && end >= start && end <= task.value?.total_pages &&
    task.value.pages.slice(start - 1, end).every(item => item.status === 'ready' && !drafts.value.has(item.number))
})
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const playbackLabel = computed(() => zh.value
  ? audio.state.loading ? '取消播放' : audio.state.playing ? '停止播放' : '播放本页'
  : audio.state.loading ? 'Cancel playback' : audio.state.playing ? 'Stop playback' : 'Play page')
const pagePosition = ref(0)
const scoreDuration = ref(0)
let timelineVersion = 0
const audio = usePlayback({
  getMidi: () => editor.value.contentWindow.ScoreViewer.getMidi(),
  getStartTime: () => pagePosition.value,
  onTime: seconds => { pagePosition.value = seconds },
})
const pageDuration = computed(() => audio.state.duration || scoreDuration.value)
watch(() => props.soundFont, font => audio.setSoundFont(font), { immediate: true })
watch(() => props.rate, rate => audio.setRate(rate), { immediate: true })

function resetPagePlayback() {
  timelineVersion++
  audio.reset()
  pagePosition.value = 0
  scoreDuration.value = 0
}

async function loadPageDuration() {
  const version = ++timelineVersion
  try {
    const events = await editor.value.contentWindow.ScoreViewer.getTimemap()
    const end = events.at(-1)?.tstamp
    if (version === timelineVersion && Number.isFinite(end)) scoreDuration.value = end / 1000
  } catch {
    // The rendered audio supplies the duration if the score timemap is unavailable.
  }
}

function seekPage(seconds) {
  pagePosition.value = seconds
  audio.seek(seconds)
}

function togglePagePlayback() {
  if (audio.state.loading || audio.state.playing) audio.stop()
  else if (renderable.value) {
    if (pageDuration.value > 0 && pagePosition.value >= pageDuration.value - .02) seekPage(0)
    void audio.play()
  }
}

async function request(url, options) {
  const response = await fetch(url, options)
  if (response.ok) return response.status === 204 ? null : response.json()
  const data = await response.json().catch(() => null)
  const detail = data?.detail
  const fallback = zh.value
    ? response.status === 413 ? '文件超过服务器允许的大小。' : `识谱请求失败（HTTP ${response.status}）。`
    : response.status === 413 ? 'The upload exceeds the server’s file size limit.' : `The OMR request failed (HTTP ${response.status}).`
  throw new Error(typeof detail === 'string' ? detail : detail?.[0]?.msg || fallback)
}

function json(method, data) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

function timeLabel(value) {
  const date = new Date(value)
  return value && !Number.isNaN(date.getTime()) ? dateFormat.format(date) : ''
}

function projectTitle(project) {
  return project.score_title || project.title || project.filename
}

function syncSource() {
  if (!page.value || !previewReady.value || agentPreview.value) return
  const current = editor.value?.contentWindow?.ScoreViewer?.getText()
  if (typeof current === 'string') text.value = current
  rememberDraft()
}

function rememberDraft(note = drafts.value.get(selectedPage.value)?.proofreading_note) {
  if (!page.value || agentPreview.value) return
  if (dirty.value) {
    const previous = drafts.value.get(selectedPage.value)
    drafts.value.set(selectedPage.value, {
      text: text.value, revision: previous?.revision ?? page.value.revision, proofreading_note: note,
    })
  } else {
    drafts.value.delete(selectedPage.value)
  }
}

function canLeave() {
  syncSource()
  return !projectDirty.value || window.confirm(zh.value ? '离开此识谱项目并放弃未保存的草稿？' : 'Leave this OMR project and discard unsaved drafts?')
}

defineExpose({ canLeave })

function beforeUnload(event) {
  syncSource()
  if (projectDirty.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}

function resetPage() {
  pageRequest?.abort()
  resetPagePlayback()
  editor.value?.contentWindow?.ScoreViewer?.clearReview()
  agentPreview.value = null
  page.value = null
  text.value = ''
  baseline.value = ''
  reviewed.value = false
  saved.value = ''
  sourceImageError.value = false
  loadingPage.value = false
  renderable.value = false
  renderError.value = ''
  rhythmIssues.value = []
  pageProblem.value = ''
}

async function getPage(savedBase) {
  pageRequest?.abort()
  const controller = new AbortController()
  pageRequest = controller
  const url = pageUrl.value
  loadingPage.value = true
  pageProblem.value = ''
  try {
    const result = await request(url, { signal: controller.signal })
    if (controller.signal.aborted) return
    syncSource()
    if (savedBase !== undefined && text.value === savedBase) drafts.value.delete(selectedPage.value)
    baseline.value = result.text
    text.value = drafts.value.get(selectedPage.value)?.text ?? baseline.value
    reviewed.value = result.reviewed
    page.value = result
    renderCurrent()
    showProjectSuggestion()
  } catch (error) {
    if (!controller.signal.aborted) pageProblem.value = error.message
  } finally {
    if (!controller.signal.aborted) loadingPage.value = false
  }
}

async function loadAgentEdit(event) {
  if (selectedPage.value !== event.page || !page.value || agentPreview.value) return
  const url = pageUrl.value
  syncSource()
  const snapshot = text.value
  const sameDraft = await sourceHash(snapshot) === event.base_hash
  if (url !== pageUrl.value || !page.value || agentPreview.value || page.value.revision === event.revision) return
  await getPage(sameDraft ? snapshot : undefined)
}

function selectPage(number) {
  if (!Number.isInteger(number) || number < 1 || number > task.value.total_pages ||
    number === selectedPage.value || pendingAction.value) return
  syncSource()
  resetPage()
  selectedPage.value = number
  originalExpanded.value = false
  if (['ready', 'failed'].includes(summary.value?.status)) void getPage()
}

function schedulePoll() {
  clearTimeout(pollTimer)
  const active = props.taskId ? running.value || projectActive.value : tasks.value.some(item => ['queued', 'running'].includes(item.status))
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
      const previousReview = projectReview.value?.id
      const previousStatus = projectPage.value?.status
      syncSource()
      task.value = result
      if (result.total_pages && selectedPage.value > result.total_pages) selectPage(result.total_pages)
      if (!page.value && !loadingPage.value && ['ready', 'failed'].includes(summary.value?.status)) {
        void getPage()
      } else if (!dirty.value && !pendingAction.value && !loadingPage.value &&
          (projectPage.value?.status !== previousStatus || projectReview.value?.id !== previousReview) &&
          (['changed', 'unchanged'].includes(projectPage.value?.status) || previousStatus === 'changed')) {
        if (agentPreview.value?.project) resetPage()
        if (!agentPreview.value) void getPage()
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

watch(() => props.initialPage, number => {
  if (task.value && props.assistantThread) selectPage(Math.min(number, task.value.total_pages))
})

watch(() => props.taskId, () => {
  clearTimeout(pollTimer)
  task.value = null
  projectProblem.value = ''
  exportNotice.value = ''
  drafts.value.clear()
  resetPage()
  selectedPage.value = props.assistantThread ? (props.initialPage || 1) : 1
  originalExpanded.value = false
  kernWidth.value = defaultKernWidth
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
    showSource: true,
    breaks: 'source', zoom: 42, pagesPerRow: 1,
  })
  viewer.setOmrKernWidth?.(kernWidth.value)
}

function resizeKern(event) {
  const bounds = resultPane.value?.getBoundingClientRect()
  if (!bounds?.width) return
  const width = (event.clientX - bounds.left) / bounds.width * 100
  kernWidth.value = width < 4 ? 0 : Math.min(70, width)
}

function startKernResize(event) {
  if (event.button === 0) event.currentTarget.setPointerCapture(event.pointerId)
}

function moveKernResize(event) {
  if (event.currentTarget.hasPointerCapture(event.pointerId)) resizeKern(event)
}

function resizeKernWithKeyboard(event) {
  const widths = {
    ArrowLeft: kernWidth.value - 5, ArrowRight: kernWidth.value + 5, Home: 0, End: 70,
  }
  if (!Object.hasOwn(widths, event.key)) return
  event.preventDefault()
  kernWidth.value = Math.max(0, Math.min(70, widths[event.key]))
}

watch(kernWidth, width => {
  editor.value?.contentWindow?.ScoreViewer?.setOmrKernWidth?.(width)
})

function checkViewer() {
  if (!editor.value?.contentWindow?.ScoreViewer || previewReady.value) return
  previewReady.value = true
  clearTimeout(previewErrorTimer)
  configureViewer()
  renderCurrent()
  showProjectSuggestion()
}

function renderCurrent() {
  const viewer = editor.value?.contentWindow?.ScoreViewer
  if (!viewer || !previewReady.value || !page.value) return
  resetPagePlayback()
  renderable.value = false
  renderError.value = ''
  const prior = text.value
  try {
    baseline.value = viewer.normalizeSource(baseline.value)
    const normalized = viewer.open(prior)
    text.value = normalized
  } catch (error) {
    renderError.value = error.message
    viewer.open(prior, { normalize: false })
  }
}

function receive(event) {
  if (event.origin !== location.origin || event.source !== editor.value?.contentWindow) return
  switch (event.data?.type) {
    case 'scoreviewer:ready':
      checkViewer()
      break
    case 'scoreviewer:change':
      resetPagePlayback()
      syncSource()
      renderable.value = false
      rhythmIssues.value = []
      saved.value = ''
      break
    case 'scoreviewer:rhythm':
      rhythmIssues.value = event.data.issues
      break
    case 'scoreviewer:rendered':
      renderable.value = Boolean(event.data.pages > 0 && text.value.trim())
      if (renderable.value) {
        renderError.value = ''
        void loadPageDuration()
      }
      break
    case 'scoreviewer:error':
      resetPagePlayback()
      renderable.value = false
      renderError.value = event.data.message
      rhythmIssues.value = []
      break
    case 'scoreviewer:save':
      void savePage(false)
      break
  }
}

function locateRhythmIssue(line) {
  if (!kernWidth.value) kernWidth.value = defaultKernWidth
  editor.value?.contentWindow?.ScoreViewer?.goToSourceLine(line)
}

async function savePage(markReviewed) {
  syncSource()
  if (!page.value || agentPreview.value || pendingAction.value || (markReviewed ? !reviewable.value : !dirty.value && !reviewable.value)) return
  const savingPage = page.value
  const draft = drafts.value.get(selectedPage.value)
  const url = pageUrl.value
  const snapshot = text.value
  pendingAction.value = markReviewed ? 'review' : 'save'
  saved.value = ''
  pageProblem.value = ''
  try {
    const result = await request(url, json('PUT', {
      text: snapshot, reviewed: markReviewed, revision: draft?.revision ?? savingPage.revision,
      proofreading_note: draft?.proofreading_note,
    }))
    if (page.value !== savingPage) return
    page.value = result
    baseline.value = result.text
    reviewed.value = result.reviewed
    drafts.value.delete(selectedPage.value)
    rememberDraft()
    if (summary.value) summary.value.reviewed = result.reviewed
    saved.value = zh.value ? result.reviewed ? '校阅已保存' : '草稿已保存' : result.reviewed ? 'Review saved' : 'Draft saved'
    void refresh(true)
  } catch (error) {
    if (page.value === savingPage) pageProblem.value = error.message
  } finally {
    pendingAction.value = null
  }
}

async function saveAllDrafts() {
  syncSource()
  if (!drafts.value.size || pendingAction.value) return
  pendingAction.value = 'drafts'
  projectProblem.value = ''
  const url = taskUrl.value
  const submitted = [...drafts.value].map(([number, draft]) => ({ number, ...draft }))
  try {
    const result = await request(url + '/drafts', json('PUT', { pages: submitted }))
    if (url !== taskUrl.value) return
    for (const draft of submitted) {
      const stored = result.pages[draft.number]
      const current = drafts.value.get(draft.number)
      if (current?.text === draft.text) drafts.value.delete(draft.number)
      else if (current) current.revision = stored.revision
      if (draft.number === selectedPage.value) {
        page.value = stored
        baseline.value = stored.text
        reviewed.value = stored.reviewed
      }
    }
    saved.value = zh.value ? '项目草稿已保存' : 'Project drafts saved'
    void refresh(true)
  } catch (error) {
    if (url === taskUrl.value) projectProblem.value = error.message
  } finally {
    pendingAction.value = null
  }
}

function startCorrection() {
  text.value = blankPage
  renderCurrent()
  rememberDraft()
}

function restoreSavedPage() {
  syncSource()
  if (!dirty.value || !window.confirm(zh.value ? '放弃未保存的修改并恢复此页最近一次保存的内容？' : 'Discard unsaved changes and restore the last saved content for this page?')) return
  text.value = baseline.value
  saved.value = ''
  renderCurrent()
  rememberDraft()
}

function previewAgentDraft(review) {
  syncSource()
  if (!previewReady.value || pendingAction.value || text.value !== review.base || agentPreview.value?.project) return
  const viewer = editor.value.contentWindow.ScoreViewer
  resetPagePlayback()
  renderable.value = false
  if (!kernWidth.value) kernWidth.value = defaultKernWidth
  agentPreview.value = { ...review, editorText: viewer.open(review.kern) }
  viewer.showReview(kernChanges(review.base, review.kern))
}

function showProjectSuggestion() {
  const suggestion = page.value?.project_suggestion
  if (!suggestion || suggestion.revision !== page.value.revision || dirty.value || agentPreview.value) return
  const viewer = editor.value?.contentWindow?.ScoreViewer
  if (viewer) previewAgentDraft({ ...suggestion, base: viewer.normalizeSource(suggestion.base), project: true })
}

async function decideProjectPage(accepted) {
  const review = agentPreview.value
  if (!review?.project || pendingAction.value) return
  const url = taskUrl.value
  const params = new URLSearchParams({ review: review.id, accepted })
  pendingAction.value = 'project'
  projectProblem.value = ''
  try {
    const result = await request(url + '/review/pages/' + selectedPage.value + '?' + params, { method: 'POST' })
    if (url !== taskUrl.value) return
    task.value = result
    resetPage()
    await getPage()
    if (accepted) saved.value = zh.value ? '已应用校订' : 'Review applied'
    schedulePoll()
  } catch (error) {
    if (url === taskUrl.value) projectProblem.value = error.message
  } finally {
    pendingAction.value = null
    showProjectSuggestion()
  }
}

async function updateProject(action) {
  syncSource()
  if (pendingAction.value || (projectDirty.value && action === 'apply')) return
  pendingAction.value = 'project'
  projectProblem.value = ''
  const url = taskUrl.value
  try {
    if (action === 'stop') {
      await request('/api/agent/runs/' + encodeURIComponent(projectReview.value.agent_run) + '/cancel', { method: 'POST' })
    }
    const result = action === 'stop'
      ? await request(url)
      : await request(url + '/review/' + action, { method: 'POST' })
    if (url !== taskUrl.value) return
    task.value = result
    if (action === 'apply' || action === 'discard' || action === 'stop') {
      if (!dirty.value) {
        resetPage()
        await getPage()
        if (action === 'apply') saved.value = zh.value ? '项目修改已保存' : 'Project edits saved'
      }
    } else if (projectPage.value?.status === 'changed' && !agentPreview.value && !dirty.value) {
      await getPage()
    }
    schedulePoll()
  } catch (error) {
    if (url === taskUrl.value) projectProblem.value = error.message
  } finally {
    pendingAction.value = null
    showProjectSuggestion()
  }
}

function decideAgentDraft(accept) {
  const review = agentPreview.value
  if (!review) return
  agentPreview.value = null
  text.value = accept ? review.kern : review.base
  saved.value = ''
  renderCurrent()
  rememberDraft(accept ? review.message : undefined)
}

async function commitPageSuggestion(review, thread) {
  const savingPage = page.value
  if (!savingPage || agentPreview.value?.id !== review.id || pendingAction.value) {
    throw new Error(zh.value ? '此建议已关闭。' : 'This suggestion is no longer open.')
  }
  pendingAction.value = 'apply'
  const url = pageUrl.value + '/chat/suggestion'
  try {
    const result = await request(url, json('POST', { id: review.id, thread, accepted: true }))
    if (page.value !== savingPage) return
    page.value = result
    agentPreview.value = null
    drafts.value.delete(selectedPage.value)
    baseline.value = text.value = result.text
    reviewed.value = result.reviewed
    if (summary.value) summary.value.reviewed = result.reviewed
    renderCurrent()
    saved.value = zh.value ? '已应用建议并保存到历史记录' : 'Suggestion applied and saved to history'
  } finally {
    pendingAction.value = null
  }
  void refresh(true)
}

async function restoreProjectVersion(version, head) {
  syncSource()
  if (projectDirty.value || agentPreview.value || projectReview.value?.blocks_new_review || running.value || pendingAction.value) {
    throw new Error(zh.value ? '恢复前请先保存草稿并完成当前校订。' : 'Save your drafts and resolve the open review before restoring.')
  }
  pendingAction.value = 'restore'
  const url = taskUrl.value
  try {
    const result = await request(url + '/history/restore', json('POST', { version, head }))
    if (url !== taskUrl.value) return
    task.value = result
    resetPage()
    await getPage()
    saved.value = zh.value ? '版本已恢复并保存到历史记录' : 'Version restored and saved to history'
  } finally {
    pendingAction.value = null
  }
}

function pageColor(item) {
  if (drafts.value.has(item.number) || (legacyReview.value && projectPages.value.get(item.number)?.status === 'changed') ||
      (item.number === selectedPage.value && (dirty.value || agentPreview.value))) return 'changed'
  if (item.reviewed) return 'reviewed'
  return item.status === 'ready' ? 'ready' : 'pending'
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
  syncSource()
  const pages = task.value.pages
  const ready = item => item?.status === 'ready' && !drafts.value.has(item.number)
  let start = ready(summary.value) ? selectedPage.value : pages.find(item => ready(item))?.number ?? 1
  let end = start
  while (ready(pages[start - 2])) start--
  while (ready(pages[end])) end++
  exportRange.value = { start_page: start, end_page: end }
  metadata.value = {
    title: projectTitle(task.value),
    composer: task.value.score_composer || task.value.composer || '',
    style: task.value.style || '',
  }
  exportProblem.value = ''
  exportDialog.value.showModal()
}

async function exportScore() {
  if (!canExport.value || !validExportRange.value) return
  pendingAction.value = 'export'
  exportProblem.value = ''
  const url = taskUrl.value
  try {
    const result = await request(url + '/export', json('POST', { ...metadata.value, ...exportRange.value }))
    if (url !== taskUrl.value) return
    task.value.library_id = result.id
    exportDialog.value.close()
    exportNotice.value = zh.value ? '已导出到曲库。' : 'Exported to Library.'
    void refresh(true)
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
        renderError.value = zh.value ? '乐谱编辑器未能启动，请刷新页面重试。' : 'The score editor did not start. Reload this page to try again.'
      }, 15000)
    }
  }
})

onBeforeUnmount(() => {
  removeEventListener('message', receive)
  removeEventListener('beforeunload', beforeUnload)
  taskRequest?.abort()
  pageRequest?.abort()
  audio.dispose()
  clearTimeout(pollTimer)
  clearTimeout(previewErrorTimer)
})
</script>

<template>
  <main v-if="!taskId" class="content-page omr-home">
    <div class="page-heading">
      <div>
        <h1>{{ zh ? '乐谱识别' : 'Optical music recognition' }}</h1>
        <p>{{ zh ? '使用 Transcoda 将乐谱转换为可编辑的 Humdrum。' : 'Convert sheet music to editable Humdrum with Transcoda.' }}</p>
      </div>
    </div>

    <div class="omr-home-grid">
      <section class="omr-upload" :class="{ dragging }" :aria-label="zh ? '上传乐谱' : 'Upload sheet music'" @dragenter.prevent="dragEnter" @dragleave.prevent="dragLeave" @dragover.prevent @drop.prevent="dropFile">
        <div class="omr-upload-icon"><UploadCloud :size="24" :stroke-width="1.6" /></div>
        <h2>{{ zh ? '新建识谱任务' : 'New conversion' }}</h2>
        <p>{{ zh ? '拖入乐谱 PDF 或 PNG、JPG、WebP 图片。' : 'Drop a score PDF or a PNG, JPG, or WebP image here.' }}</p>
        <input ref="picker" type="file" :accept="knownTypes" hidden @change="selectFile" />
        <button class="primary" :disabled="uploading" type="button" @click="picker.click()">
          <UploadCloud v-if="!uploading" :size="17" /><span v-else class="spinner"></span>
          {{ uploading ? (zh ? '正在上传…' : 'Uploading…') : (zh ? '选择文件' : 'Choose file') }}
        </button>
        <p v-if="routeProblem && !loading" class="omr-problem" role="alert">{{ routeProblem }}</p>
      </section>

      <section class="omr-history" aria-labelledby="omr-history-heading">
        <header><h2 id="omr-history-heading">{{ zh ? '识谱记录' : 'Conversions' }}</h2></header>
        <p v-if="loading" class="omr-empty">{{ zh ? '正在加载识谱记录…' : 'Loading conversions…' }}</p>
        <p v-else-if="!tasks.length" class="omr-empty">{{ zh ? '上传的乐谱会显示在这里。' : 'Uploaded scores will appear here.' }}</p>
        <p v-else-if="!visibleTasks.length" class="omr-empty">{{ zh ? '没有符合筛选条件的记录。' : 'No conversions match your history filter.' }}</p>
        <ul v-else>
          <li v-for="item in visibleTasks" :key="item.id">
            <a :href="'/omr/' + item.id" class="omr-task-link" @click.exact.prevent="emit('navigate', '/omr/' + item.id)">
              <span class="omr-file-icon"><FileMusic :size="20" :stroke-width="1.6" /></span>
              <span class="omr-task-name">
                <strong>{{ projectTitle(item) }}</strong>
                <small><template v-if="item.score_composer || item.composer">{{ item.score_composer || item.composer }} · </template>{{ item.filename }}</small>
                <small>{{ timeLabel(item.created_at) }}<template v-if="item.total_pages"> · <template v-if="item.status === 'running'">{{ item.completed_pages }} / </template>{{ item.total_pages }} {{ zh ? '页' : item.total_pages === 1 ? 'page' : 'pages' }}</template></small>
              </span>
              <span class="omr-status" :data-status="item.status">{{ item.library_id ? (zh ? '已入曲库' : 'In Library') : statuses[item.status] }}</span>
              <ChevronRight :size="16" class="omr-task-chevron" />
            </a>
          </li>
        </ul>
      </section>
    </div>
  </main>

  <main v-else class="omr-review">
    <a href="/omr" class="omr-back" @click.exact.prevent="emit('navigate', '/omr')"><ArrowLeft :size="15" />{{ zh ? '识谱记录' : 'Conversions' }}</a>
    <p v-if="!task && loading" class="omr-empty">{{ zh ? '正在加载识谱任务…' : 'Loading conversion…' }}</p>
    <p v-if="routeProblem" class="omr-problem" role="alert">{{ routeProblem }}</p>

    <template v-if="task">
      <header class="omr-review-heading">
        <div>
          <h1>{{ projectTitle(task) }}</h1>
          <div class="omr-review-meta">
            <span v-if="task.score_composer || task.composer">{{ task.score_composer || task.composer }}</span>
            <span>{{ task.filename }}</span>
            <span class="omr-status" :data-status="task.status">{{ statuses[task.status] }}</span>
            <span v-if="task.total_pages">{{ task.completed_pages }} / {{ task.total_pages }} {{ zh ? '页已处理' : 'pages processed' }}</span>
            <span v-if="reviewedCount">{{ reviewedCount }} {{ zh ? '页已校阅' : 'reviewed' }}</span>
          </div>
        </div>
        <div class="omr-tools">
          <button type="button" class="secondary" @click="versionHistory?.open()"><History :size="16" />{{ zh ? '版本历史' : 'History' }}</button>
          <a class="secondary omr-download" :href="taskUrl + '/source'" download><Download :size="16" />{{ zh ? '原始文件' : 'Original file' }}</a>
          <button v-if="task.assistant_available && !projectReview?.blocks_new_review" type="button" class="secondary"
            :disabled="Boolean(pendingAction) || !task.ready_pages" @click="assistant?.openReview()">{{ zh ? '校订页面' : 'Review pages' }}</button>
          <button v-if="projectDirty" type="button" class="primary" :disabled="Boolean(pendingAction)"
            @click="saveAllDrafts">{{ zh ? '保存全部草稿' : 'Save all drafts' }}</button>
          <button v-if="task.status === 'failed'" type="button" class="secondary" :disabled="Boolean(pendingAction)" @click="retry">
            <RotateCcw :size="16" />{{ zh ? '重新识谱' : 'Retry recognition' }}
          </button>
          <button v-if="task.library_id" type="button" class="secondary" @click="emit('open-score', task.library_id)">
            {{ zh ? '在 Reader 中打开' : 'Open in Reader' }} <ArrowUpRight :size="16" />
          </button>
          <button type="button" class="primary" :disabled="!canExport" :title="dirty ? (zh ? '导出前请先保存修改' : 'Save corrections before exporting') : undefined" @click="openExport">
            {{ zh ? (task.library_id ? '再次导出' : '导出到曲库') : task.library_id ? 'Export another copy' : 'Export to Library' }} <ArrowUpRight :size="16" />
          </button>
        </div>
      </header>

      <progress v-if="running && task.total_pages" class="omr-progress" :value="task.completed_pages" :max="task.total_pages" :aria-label="zh ? '识谱进度' : 'Recognition progress'"></progress>
      <p v-if="task.error" class="omr-problem" role="alert">{{ task.error }}</p>
      <p v-if="projectProblem" class="omr-problem" role="alert">{{ projectProblem }}</p>
      <p v-if="exportNotice" class="omr-review-note" role="status">{{ exportNotice }}</p>
      <section v-if="projectReview" class="omr-project-review" :aria-label="zh ? '全曲校订' : 'Project review'">
        <div>
          <strong>{{ zh ? '全曲校订' : 'Project review' }}</strong>
          <PageProgress :pages="projectReview.pages" :operation="zh ? '校订进度' : 'Review progress'" :running-label="zh ? '校订中' : 'Reviewing'" />
          <p v-if="projectFailure" class="omr-problem" role="alert">{{ zh ? '第 ' : 'Page ' }}{{ projectFailure.number }} · {{ projectFailure.message }}</p>
        </div>
        <div class="omr-tools">
          <button v-if="projectPaused" type="button" class="secondary" :disabled="Boolean(pendingAction)" @click="updateProject('retry')">{{ zh ? '继续校订' : 'Resume review' }}</button>
          <button v-if="projectActive" type="button" class="secondary" :disabled="Boolean(pendingAction)" @click="updateProject('stop')">{{ zh ? '停止校订' : 'Stop review' }}</button>
          <button v-else type="button" class="secondary" :disabled="Boolean(pendingAction)" @click="updateProject('discard')">{{ zh ? legacyReview && projectChanges ? '放弃校订' : '清除进度' : legacyReview && projectChanges ? 'Discard review' : 'Dismiss progress' }}</button>
          <button v-if="legacyReview && projectChanges" type="button" class="primary" :disabled="!canApplyReview" @click="updateProject('apply')">
            {{ zh ? (projectPaused ? '应用已完成页面并结束校订' : '应用到项目') : projectPaused ? 'Apply completed pages and end review' : 'Apply to project' }}
          </button>
        </div>
      </section>
      <p v-if="!task.total_pages" class="omr-empty">{{ zh ? (task.status === 'failed' ? '无法打开原始页面。' : '正在准备原始页面…') : (task.status === 'failed' ? 'The original pages could not be opened.' : 'Preparing the original pages…') }}</p>

      <template v-if="task.total_pages">
        <nav class="omr-pages" :aria-label="zh ? '原始乐谱页码' : 'Original pages'">
          <button type="button" class="icon-button" :title="zh ? '上一页' : 'Previous page'" :aria-label="zh ? '上一页' : 'Previous page'" :disabled="selectedPage === 1 || Boolean(pendingAction)" @click="selectPage(selectedPage - 1)"><ChevronLeft :size="18" /></button>
          <div class="omr-page-list">
            <button v-for="item in task.pages" :key="item.number" type="button" class="omr-page" :data-page-color="pageColor(item)"
              :aria-label="(zh ? '第 ' : 'Page ') + item.number + (zh ? ' 页，' : ', ') + (pageColor(item) === 'changed' ? (zh ? '有修改' : 'Changes available') : (projectPageLabels[projectPages.get(item.number)?.status] || (item.reviewed ? (zh ? '已校阅' : 'reviewed') : statuses[item.status]) || item.status))"
              :aria-current="item.number === selectedPage ? 'page' : undefined" :disabled="Boolean(pendingAction)" @click="selectPage(item.number)">
              {{ item.number }}<i aria-hidden="true"></i>
            </button>
          </div>
          <button type="button" class="icon-button" :title="zh ? '下一页' : 'Next page'" :aria-label="zh ? '下一页' : 'Next page'" :disabled="selectedPage === task.total_pages || Boolean(pendingAction)" @click="selectPage(selectedPage + 1)"><ChevronRight :size="18" /></button>
        </nav>

        <section v-if="reviewNotes.length || savedProofreadingNote || pendingProofreadingNote"
          class="omr-review-note omr-page-note" :aria-label="zh ? '页面校订说明' : 'Page proofreading notes'">
          <strong>{{ zh ? '第 ' + selectedPage + ' 页 · 校订说明' : 'Page ' + selectedPage + ' · Proofreading notes' }}</strong>
          <ol v-if="reviewNotes.length">
            <li v-for="(note, index) in reviewNotes" :key="index">{{ note }}</li>
          </ol>
          <p v-if="savedProofreadingNote">{{ savedProofreadingNote }}</p>
          <p v-if="pendingProofreadingNote" :role="projectPage?.status === 'failed' ? 'alert' : undefined">{{ pendingProofreadingNote }}</p>
        </section>

        <div class="omr-comparison">
          <section class="omr-pane" aria-labelledby="omr-original-heading">
            <header class="omr-pane-heading">
              <h2 id="omr-original-heading"><Image :size="16" />{{ zh ? '原始扫描 · 第 ' : 'Original · page ' }}{{ selectedPage }}{{ zh ? ' 页' : '' }}</h2>
              <div class="omr-original-tools">
                <button type="button" class="icon-button" :aria-pressed="originalExpanded" :aria-label="zh ? '原始页面放大显示' : 'View original at full size'" :title="zh ? '原始页面放大显示' : 'View original at full size'" @click="originalExpanded = !originalExpanded">
                  <ZoomIn :size="18" />
                </button>
              </div>
            </header>
            <div class="omr-pane-body omr-original" :class="{ expanded: originalExpanded }">
              <img v-if="!sourceImageError" :key="pageUrl" :src="pageUrl + '/image'" :alt="(zh ? '原始乐谱扫描，第 ' : 'Original sheet music, page ') + selectedPage" @error="sourceImageError = true" />
              <p v-else class="omr-empty">{{ zh ? '无法加载原始乐谱预览。' : 'The original page preview could not be loaded.' }}</p>
            </div>
          </section>

          <section class="omr-pane omr-output-pane" :style="{ '--omr-kern-width': kernWidth + '%' }"
            :aria-label="zh ? '识谱结果' : 'Rendered score'">
            <header class="omr-pane-heading omr-render-heading">
              <div v-if="page" class="omr-page-actions" :aria-label="zh ? '页面编辑操作' : 'Page editing actions'">
                <button type="button" class="icon-button" :aria-label="zh ? '恢复已保存页面' : 'Restore saved page'" :title="zh ? '恢复已保存页面' : 'Restore saved page'"
                  :disabled="!dirty || Boolean(pendingAction || agentPreview) || !previewReady" @click="restoreSavedPage"><RotateCcw :size="16" /></button>
                <button type="button" class="icon-button" :aria-label="zh ? '保存草稿' : 'Save draft'" :title="zh ? '保存草稿' : 'Save draft'"
                  :disabled="(!dirty && !reviewable) || Boolean(pendingAction || agentPreview)" @click="savePage(false)"><Save :size="16" /></button>
                <button type="button" class="icon-button" :aria-label="zh ? '标记已校阅' : 'Mark reviewed'" :title="zh ? '标记已校阅' : 'Mark reviewed'" :aria-pressed="reviewed"
                  :disabled="!reviewable || (reviewed && !dirty) || Boolean(pendingAction || agentPreview)" @click="savePage(true)"><Check :size="17" /></button>
              </div>
              <div class="omr-render-actions">
                <template v-if="agentPreview?.project">
                  <button type="button" class="primary" :disabled="Boolean(pendingAction)" @click="decideProjectPage(true)">{{ zh ? '应用' : 'Apply' }}</button>
                  <button type="button" class="secondary" :disabled="Boolean(pendingAction)" @click="decideProjectPage(false)">{{ zh ? '撤销' : 'Revert' }}</button>
                </template>
                <button type="button" class="icon-button" :title="kernSaveStatus ? (zh ? 'Kern 编辑器 · ' : 'Kern editor · ') + kernSaveStatus : (zh ? 'Kern 编辑器' : 'Kern editor')"
                  :aria-label="zh ? 'Kern 编辑器' : 'Kern editor'" :aria-description="kernSaveStatus || undefined" :aria-pressed="Boolean(kernWidth)"
                  @click="kernWidth = kernWidth ? 0 : defaultKernWidth"><CodeXml :size="16" />
                  <span v-if="kernSaveStatus" class="editor-save-dot" :data-save-status="kernUnsaved ? 'Unsaved changes' : 'Saved'" aria-hidden="true"></span>
                </button>
                <button type="button" class="icon-button" :disabled="!renderable" :title="playbackLabel" :aria-label="playbackLabel" @click="togglePagePlayback">
                  <Square v-if="audio.state.loading || audio.state.playing" :size="15" />
                  <Play v-else :size="15" />
                </button>
                <PlaybackSpeed :rate="rate" @rate="emit('rate', $event)" />
              </div>
            </header>
            <div v-if="pageProblem || dirty || saved" class="omr-save-message" aria-live="polite">
              <p v-if="pageProblem" class="omr-problem">{{ pageProblem }}</p>
              <span v-else>{{ dirty ? (zh ? '有未保存的修改' : 'Unsaved changes') : saved }}</span>
            </div>
            <PlaybackTimeline v-if="page" inline :position="pagePosition" :duration="pageDuration" :rate="rate" @seek="seekPage" />
            <p v-if="summary?.error" class="omr-pane-notice">{{ summary.error }}</p>
              <p v-if="page?.generated?.startsWith('!! Transcoda stopped before completing this page.')" class="omr-pane-notice">
              {{ zh ? '识谱未完成此页，请对照原稿检查。' : 'Recognition stopped before the end of this page. Check it against the original.' }}
            </p>
            <p v-if="renderError" class="omr-pane-notice" role="alert">{{ renderError }}</p>
            <KernRhythmIssues :issues="rhythmIssues" @locate="locateRhythmIssue" />
            <p v-if="audio.state.loading" class="omr-pane-notice" role="status">{{ zh ? '正在准备本页音频…' : 'Preparing page audio…' }}</p>
            <p v-if="audio.state.error" class="omr-pane-notice" role="alert">{{ audio.state.error }}</p>
            <div ref="resultPane" class="omr-pane-body omr-result">
              <iframe v-if="page" v-show="page.text || text" ref="editor" src="/vhv/?scoreviewer=1&workspace=omr" :title="zh ? '识谱乐谱和 Kern 编辑器' : 'Recognition score and kern editor'" @load="checkViewer" />
              <div v-if="page && (page.text || text)" class="omr-kern-divider" :class="{ collapsed: !kernWidth }"
                role="separator" tabindex="0" :aria-label="zh ? '调整 Kern 编辑器宽度' : 'Resize Kern editor'" aria-orientation="vertical"
                :aria-valuemin="0" :aria-valuemax="70" :aria-valuenow="Math.round(kernWidth)"
                @pointerdown="startKernResize" @pointermove="moveKernResize" @keydown="resizeKernWithKeyboard" />
              <div v-if="!page || (!page.text && !text)" class="omr-result-empty">
                <p>{{ zh ? (loadingPage ? '正在加载识谱结果…' : summary?.status === 'failed' ? '未能生成识谱结果。' : '等待识谱完成…') : loadingPage ? 'Loading result…' : summary?.status === 'failed' ? 'Recognition did not produce a result.' : 'Waiting for recognition…' }}</p>
                <button v-if="page && !text" type="button" class="text-button" @click="startCorrection">{{ zh ? '开始手动校订' : 'Start a manual correction' }}</button>
                <button v-if="pageProblem" type="button" class="text-button" @click="getPage">{{ zh ? '重新加载本页结果' : 'Reload page result' }}</button>
              </div>
            </div>
          </section>
        </div>
        <AssistantChat ref="assistant" :key="taskId" :endpoint="pageUrl + '/chat'" :guidance="projectTitle(task)" :page-number="selectedPage" :total-pages="task.total_pages"
          :text="text" :revision="page?.revision" :ready="Boolean(page && previewReady && text.trim())" :busy="Boolean(pendingAction)"
          :dock="assistantDock" :open="assistantOpen" :expanded="assistantExpanded" :selected-thread="assistantThread"
          :resource-title="projectTitle(task)" @toggle="emit('assistant-toggle', $event)" @expand="emit('assistant-expand')"
          @open-agent="emit('open-agent', $event)" @deleted="emit('deleted', $event)"
          :prompt="defaultReviewPrompt" :dirty="projectDirty" :review="projectReview" :retry-recognition="task.status === 'failed'"
          :preview="agentPreview?.project ? null : agentPreview" @preview="previewAgentDraft" @decide="decideAgentDraft"
          :commit-suggestion="commitPageSuggestion" @response="refresh(true)" @page-saved="loadAgentEdit" @select-page="selectPage" />
      </template>

      <VersionHistory ref="versionHistory" :key="taskId" :endpoint="taskUrl + '/history'" :title="projectTitle(task)" paged
          :restore="restoreProjectVersion" :restore-disabled="projectDirty || Boolean(pendingAction || projectReview?.blocks_new_review || agentPreview) || running"
        empty-message="History appears after recognition or the first saved correction." />

      <dialog ref="exportDialog" aria-labelledby="omr-export-heading">
        <form @submit.prevent="exportScore">
          <h2 id="omr-export-heading">{{ zh ? (task.library_id ? '再次导出乐谱' : '导出到曲库') : task.library_id ? 'Export another copy' : 'Export to Library' }}</h2>
          <label>{{ zh ? '起始页' : 'From page' }} <input v-model.number="exportRange.start_page" type="number" min="1" :max="task.total_pages" required /></label>
          <label>{{ zh ? '结束页' : 'Through page' }} <input v-model.number="exportRange.end_page" type="number" min="1" :max="task.total_pages" required /></label>
          <p v-if="!validExportRange" class="omr-problem">{{ zh ? '请选择已识谱的页面，并先保存所选范围内的草稿。' : 'Choose a range of recognized pages and save any drafts in that range.' }}</p>
          <label>{{ zh ? '曲名' : 'Title' }} <input v-model.trim="metadata.title" required maxlength="250" autofocus /></label>
          <label>{{ zh ? '作曲家' : 'Composer' }} <input v-model.trim="metadata.composer" maxlength="250" /></label>
          <label>{{ zh ? '风格' : 'Style' }} <input v-model.trim="metadata.style" maxlength="250" /></label>
          <p v-if="exportProblem" role="alert">{{ exportProblem }}</p>
          <div class="dialog-actions">
            <button type="button" class="secondary" @click="exportDialog.close()">{{ zh ? '取消' : 'Cancel' }}</button>
            <button type="submit" class="primary" :disabled="Boolean(pendingAction) || !validExportRange">{{ zh ? '导出乐谱' : 'Export score' }}</button>
          </div>
        </form>
      </dialog>
    </template>
  </main>

</template>

<style scoped>
.omr-home-grid {
  display: grid; grid-template-columns: minmax(230px, 1fr) minmax(0, 2fr); align-items: start; gap: 1.1rem;
}
.omr-upload, .omr-history, .omr-comparison {
  background: var(--paper); border: 1px solid var(--line); border-radius: 14px; overflow: hidden;
}
.omr-upload {
  padding: clamp(1.1rem, 3vw, 2rem); text-align: center; border: 1.5px dashed var(--line);
  border-radius: 16px; background: radial-gradient(ellipse at 50% 0, var(--pale), transparent 68%);
  transition: background .2s, border-color .2s, transform .2s;
}
.omr-upload:hover { transform: translateY(-2px); border-color: var(--brand); }
.omr-upload.dragging { background: var(--pale); border-color: var(--accent); }
.omr-upload-icon, .omr-file-icon {
  display: grid; place-items: center; background: var(--pale); color: var(--brand); flex: 0 0 auto;
}
.omr-upload-icon { width: 48px; height: 48px; border-radius: 15px; margin: 0 auto .8rem; animation: upload-float 3.2s ease-in-out infinite; }
@keyframes upload-float { 50% { transform: translateY(-4px); } }
.omr-upload h2, .omr-history h2 { font-size: 1rem; font-weight: 690; }
.omr-upload p { color: var(--muted); margin: .38rem 0 .9rem; font-size: .85rem; line-height: 1.45; }
.omr-upload .primary { min-width: 8rem; }
.omr-history header { padding: 1rem 1.05rem; border-bottom: 1px solid var(--line); }
.omr-history ul { list-style: none; padding: 0; margin: 0; }
.omr-history li + li { border-top: 1px solid var(--line); }
.omr-task-link { display: flex; align-items: center; gap: .7rem; padding: .65rem .9rem; }
.omr-task-link:hover { background: var(--surface); }
.omr-file-icon { width: 38px; height: 38px; border-radius: 9px; }
.omr-task-name { display: grid; gap: .18rem; flex: 1; min-width: 0; }
.omr-task-name strong { font-size: .88rem; font-weight: 660; overflow-wrap: anywhere; }
.omr-task-name small, .omr-task-chevron { color: var(--muted); }
.omr-task-name small { font-size: .75rem; }
.omr-task-chevron { flex: 0 0 auto; }
.omr-status {
  display: inline-flex; align-items: center; border-radius: 20px; padding: .27rem .52rem;
  background: var(--surface); color: var(--muted); font-size: .72rem; font-weight: 650; line-height: 1.1; white-space: nowrap;
}
.omr-status[data-status="running"] { background: var(--pale); color: var(--brand); }
.omr-status[data-status="ready"] { background: color-mix(in srgb, var(--success) 15%, var(--paper)); color: var(--success); }
.omr-status[data-status="failed"] { background: color-mix(in srgb, var(--warning) 15%, var(--paper)); color: var(--warning); }
.omr-empty { padding: 1rem; color: var(--muted); font-size: .87rem; }
.omr-problem, .omr-upload .omr-problem { color: var(--danger); font-size: .83rem; overflow-wrap: anywhere; }

.omr-review {
  width: 100%; max-width: 1700px; margin: 0 auto; padding: .85rem clamp(.72rem, 2vw, 1.8rem) 1.6rem;
  color: var(--text);
}
.omr-back { display: inline-flex; align-items: center; gap: .32rem; font-size: .82rem; color: var(--brand); font-weight: 630; margin-bottom: .66rem; }
.omr-review-heading { display: flex; justify-content: space-between; align-items: center; gap: .9rem; margin-bottom: .75rem; }
.omr-review-heading h1 { font-size: clamp(1.35rem, 3vw, 2.02rem); letter-spacing: -.04em; overflow-wrap: anywhere; }
.omr-review-meta { display: flex; align-items: center; flex-wrap: wrap; gap: .42rem .66rem; color: var(--muted); font-size: .8rem; margin-top: .36rem; }
.omr-tools { display: flex; flex: 0 0 auto; align-items: center; gap: .42rem; flex-wrap: wrap; }
.omr-tools .primary, .omr-tools .secondary { min-height: 36px; padding: .32rem .57rem; font-size: .78rem; }
.omr-progress { display: block; width: 100%; height: 5px; accent-color: var(--accent); margin: 0 0 .55rem; border: 0; }
.omr-review > .omr-problem { padding: .52rem 0; }
.omr-project-review { display: flex; justify-content: space-between; gap: .75rem; flex-wrap: wrap; align-items: center; padding: .65rem .8rem; background: var(--pale); border-radius: 10px; font-size: .85rem; }
.omr-project-review p { margin: .18rem 0 0; }
.omr-review-note { padding: .4rem .65rem; background: var(--pale); color: var(--muted); font-size: .78rem; }
.omr-page-note { border-radius: 8px; overflow-wrap: anywhere; }
.omr-page-note ol { margin: .25rem 0 0; padding-inline-start: 1.4rem; }
.omr-page-note li + li { margin-top: .25rem; }
.omr-page-note p { margin: .25rem 0 0; }
.omr-page-note :is(li, p) { white-space: pre-wrap; }
.omr-pages {
  display: flex; align-items: center; justify-content: space-between; gap: .52rem; background: var(--paper);
  border: 1px solid var(--line); border-radius: 10px; margin: .65rem 0 .7rem; padding: .17rem .22rem;
}
.omr-pages > .icon-button { align-self: stretch; }
.omr-page-list { display: flex; flex: 1; gap: .25rem; min-width: 0; padding: .2rem; overflow: auto; }
.omr-page {
  display: inline-flex; flex: 0 0 auto; gap: .28rem; align-items: center; justify-content: center; min-width: 38px;
  min-height: 29px; padding: .2rem .36rem; border: 1px solid transparent; border-radius: 6px;
  background: var(--surface); color: var(--text); font-size: .8rem; font-variant-numeric: tabular-nums;
}
.omr-page[aria-current] { background: var(--pale); color: var(--brand); border-color: var(--brand); font-weight: 680; }
.omr-page i { width: 7px; height: 7px; border-radius: 50%; background: var(--danger); }
.omr-page[data-page-color="ready"] i { background: var(--accent); }
.omr-page[data-page-color="changed"] i { background: var(--warning); }
.omr-page[data-page-color="reviewed"] i { background: var(--success); }

.omr-comparison { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); }
.omr-output-pane { border-left: 1px solid var(--line); }
.omr-pane { min-width: 0; display: flex; flex-direction: column; }
.omr-pane-heading {
  display: flex; gap: .5rem; justify-content: space-between; align-items: center; min-height: 44px;
  padding: .2rem .64rem; border-bottom: 1px solid var(--line);
}
.omr-pane-heading h2 { font-size: .85rem; font-weight: 670; display: flex; align-items: center; gap: .36rem; }
.omr-pane-heading h2 svg { color: var(--muted); }
.omr-pane-heading .icon-button { min-height: 32px; min-width: 32px; }
.omr-original-tools { display: flex; align-items: center; gap: .15rem; }
.omr-pane-body { flex: 1 1 auto; position: relative; height: max(430px, calc(100dvh - 295px)); }
.omr-original { overflow: auto; background: var(--bg); }
.omr-original img { display: block; width: 100%; height: auto; margin: 0 auto; }
.omr-original.expanded img { width: auto; }
.omr-render-heading { flex-wrap: wrap; gap: .2rem; }
.omr-page-actions, .omr-render-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .16rem; }
.omr-render-actions { margin-left: auto; }
.omr-kern-divider {
  position: absolute; z-index: 1; top: 0; bottom: 0; left: var(--omr-kern-width); width: 10px;
  transform: translateX(-50%); cursor: col-resize; touch-action: none; user-select: none;
}
.omr-kern-divider.collapsed { transform: none; }
.omr-kern-divider:hover, .omr-kern-divider:focus-visible, .omr-kern-divider:active { background: #2873d34a; }
.omr-result iframe { position: absolute; inset: 0; display: block; width: 100%; height: 100%; border: 0; }
.omr-result-empty { position: absolute; inset: 0; display: grid; place-content: center; gap: .4rem; text-align: center; color: var(--muted); font-size: .85rem; background: var(--bg); }
.omr-pane-notice { background: color-mix(in srgb, var(--warning) 12%, var(--paper)); color: var(--warning); padding: .42rem .62rem; font-size: .78rem; overflow-wrap: anywhere; }
.omr-save-message { color: var(--muted); font-size: .77rem; padding: .3rem .62rem; border-bottom: 1px solid var(--line); }
@media (max-width: 860px) {
  .omr-review-heading { align-items: flex-start; flex-direction: column; }
}
@media (max-width: 680px) {
  .omr-home-grid, .omr-comparison { grid-template-columns: 1fr; }
  .omr-pane-body { height: min(58dvh, 31rem); }
  .omr-task-link { padding-inline: .55rem; gap: .4rem; }
  .omr-task-chevron { display: none; }
  .omr-output-pane { border-left: 0; border-top: 1px solid var(--line); }
}
</style>
