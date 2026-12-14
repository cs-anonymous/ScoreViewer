<script setup>
import { computed, defineAsyncComponent, h, nextTick, onBeforeUnmount, onMounted, provide, reactive, ref, watch } from 'vue'
import {
  BookOpen, CodeXml, FileMusic, FilePlus, LibraryBig,
  AudioLines, Columns2, History, Maximize, MessageCircle, Minimize, Moon, Music2, Plus, Rows2, Save, ScanLine, Search, SquarePen, Sun, Tag, UserRound, X,
} from '@lucide/vue'
import LibraryPage from './LibraryPage.vue'
import OmrPage from './OmrPage.vue'
import KernRhythmIssues from './KernRhythmIssues.vue'
import PlaybackControls from './PlaybackControls.vue'
import AccountPage from './AccountPage.vue'
import AssistantChat from './AssistantChat.vue'
import AgentPage from './AgentPage.vue'
import { contextLink } from './agentContext.js'
import VersionHistory from './VersionHistory.vue'
import { kernChanges, sourceHash } from './kernReview.js'
import BrandLink from './BrandLink.vue'
import HomePage from './HomePage.vue'
import HomeLanguage from './HomeLanguage.vue'
import PanelSettings from './PanelSettings.vue'
import SettingsDropdown from './SettingsDropdown.vue'
import TreeList from './TreeList.vue'
import { READER_DEFAULTS } from './panelSettings.js'
import { useAccount } from './useAccount.js'
import { usePlayback } from './usePlayback'
import { loadRecording, recordingUrl } from './recordingPlayback'

const MelodyPage = defineAsyncComponent({
  loader: () => import('./MelodyPage.vue'),
  errorComponent: () => h('div', { class: 'melody-load-error', role: 'alert' }, [
    h('p', 'Melody could not load. Refresh to get the latest version.'),
    h('button', { class: 'secondary', onClick: () => location.reload() }, 'Refresh page'),
  ]),
})
const ReaderAnnotations = defineAsyncComponent(() => import('./ReaderAnnotations.vue'))

const editor = ref(null)
const annotationEditor = ref(null)
const annotationsOpen = ref(false)
const annotationSettings = ref(null)
const annotationComposer = ref(null)
const annotationReview = ref(null)
const annotationChatOpen = ref(false)
const readerStackQuery = matchMedia('(max-width: 720px)')
const readerStacked = ref(readerStackQuery.matches)
const readerSplitDraft = ref(null)
const readerSplitMin = 20
const readerSplitMax = 65
let readerDrag
const assistantDock = ref(null)
const scoreAssistant = ref(null)
const assistantOpen = ref(false)
const assistantExpanded = ref(false)
const assistantWidth = ref(25)
const assistantDragging = ref(false)
const assistantThread = ref(null)
const scoreAgentState = ref(null)
const assistantPage = ref(1)
const versionHistory = ref(null)
const workspace = ref(null)
const omr = ref(null)
const filePicker = ref(null)
const dialog = ref(null)
const tagsDialog = ref(null)
const recordingsDialog = ref(null)
const scores = ref([])
const tabs = ref([])
const activeKey = ref(null)
const route = ref(location.pathname)
function readPreference(key) {
  try { return localStorage.getItem(key) } catch { return null }
}
function writePreference(key, value) {
  try { localStorage.setItem(key, value) } catch {}
}
const language = ref(readPreference('inspire-language') === 'en' ? 'en' : 'zh')
const theme = ref(readPreference('inspire-theme') === 'light' ? 'light' : 'dark')
provide('language', language)
provide('theme', theme)
watch(theme, selected => {
  document.documentElement.dataset.theme = selected
  document.documentElement.style.colorScheme = selected
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content',
    selected === 'dark' ? '#101421' : '#f5f3f8')
  writePreference('inspire-theme', selected)
}, { immediate: true })
const zh = computed(() => language.value === 'zh')
const localized = computed(() => zh.value ? {
  home: 'INSPIRE 首页', navigation: '工作区导航', reader: '读谱', library: '曲库', agent: '助手', omr: '识谱',
  account: '账户设置', switchTheme: '切换为浅色主题',
} : {
  home: 'INSPIRE home', navigation: 'Main navigation', reader: 'Reader', library: 'Library', agent: 'Agent', omr: 'OMR',
  account: 'Account settings', switchTheme: 'Switch to light theme',
})
const ui = computed(() => language.value === 'zh' ? {
  showScore: '显示乐谱', showMelody: '显示 Melody', kernEditor: 'Kern 编辑器', fullscreen: '全屏',
  annotations: '谱面标注', editTags: '编辑标签', horizontalPaging: '横向翻页', verticalScroll: '纵向滚动',
  save: '保存', saveToLibrary: '保存到曲库', versionHistory: '版本历史', dismiss: '关闭提示',
  openSource: '打开源码', resizeEditor: '调整编辑器宽度', openScores: '已打开的乐谱', unsaved: '有未保存的改动',
  closeScore: title => '关闭 ' + title, openAnotherScore: '打开其他乐谱', startingReader: '正在启动读谱器…',
  reopeningScores: '正在重新打开乐谱…', openScore: '打开一份乐谱', browseLibrary: '浏览曲库', openFile: '打开文件',
  exitFullscreen: '退出全屏', annotate: '标注', backToChat: '返回对话', resizeMuseAgent: '调整 MuseAgent 宽度',
  scoreEngine: 'Humdrum 乐谱编辑器', scoreLabel: '乐谱', saved: '已保存', unsavedChanges: '未保存改动',
} : {
  showScore: 'Show score notation', showMelody: 'Show Melody', kernEditor: 'Kern editor', fullscreen: 'Fullscreen',
  annotations: 'Annotations', editTags: 'Edit tags', horizontalPaging: 'Horizontal paging', verticalScroll: 'Vertical scroll',
  save: 'Save', saveToLibrary: 'Save to library', versionHistory: 'Version history', dismiss: 'Dismiss message',
  openSource: 'Open source', resizeEditor: 'Resize editor', openScores: 'Open scores', unsaved: 'Unsaved changes',
  closeScore: title => 'Close ' + title, openAnotherScore: 'Open another score', startingReader: 'Starting the reader…',
  reopeningScores: 'Reopening scores…', openScore: 'Open a score', browseLibrary: 'Browse library', openFile: 'Open file',
  exitFullscreen: 'Exit fullscreen', annotate: 'Annotate', backToChat: 'Back to chat', resizeMuseAgent: 'Resize MuseAgent',
  scoreEngine: 'Humdrum score editor', scoreLabel: 'Score', saved: 'Saved', unsavedChanges: 'Unsaved changes',
})
watch(language, selected => {
  writePreference('inspire-language', selected)
  document.documentElement.lang = selected === 'zh' ? 'zh-CN' : 'en'
  document.title = selected === 'zh' ? 'INSPIRE · 从乐谱到有表现力的演奏'
    : 'INSPIRE — From score to expressive performance'
}, { immediate: true })
let routeLocation = location.pathname + location.search
const homeSessionProblem = ref('')
const sessionLoading = ref(true)
let postAuthRoute
const loadingLibrary = ref(true)
const ready = ref(false)
let pendingScore
let tabSequence = 0
const restoringReader = ref(false)
let readerRestoreRequest
let readerWorkspaceOwner
let readerWorkspaceTimer
let lastReaderWorkspace
const starting = ref(true)
const busy = ref(false)
const focus = ref(false)
const feedback = ref('')
const problem = ref('')
const renderProblem = ref('')
const rhythmIssues = ref([])
const rendered = ref(false)
const page = ref(0)
const pages = ref(0)
const dialogProblem = ref('')
const metadata = ref({ title: '', composer: '', style: '' })
const tagsInput = ref('')
const recordings = ref([])
const recordingsLoading = ref(false)
const recordingsError = ref('')
const recordingQuery = ref('')
const expandedRecordingSources = ref(new Set())
const recordingNotice = ref('')
const performance = ref(null)
const performanceLoading = ref(false)
const synthesisJobs = reactive(new Map())
const currentSynthesis = computed(() => [...synthesisJobs.values()].filter(job => job.key === current.value?.key))
const recordingDate = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'medium' })
const matchingRecordings = computed(() => {
  const query = recordingQuery.value.trim().toLocaleLowerCase()
  if (!query) return recordings.value
  const terms = query.split(/\s+/)
  return recordings.value.filter(recording => {
    const text = [recording.label, recording.performer, recording.dataset, recordingSource(recording)].join(' ').toLocaleLowerCase()
    return terms.every(term => text.includes(term))
  })
})
const recordingFolders = computed(() => {
  const bySource = new Map()
  for (const recording of matchingRecordings.value) {
    const name = recordingSource(recording)
    if (!bySource.has(name)) bySource.set(name, { id: name, name, children: [], count: 0 })
    const folder = bySource.get(name)
    folder.children.push({ id: recording.id, recording })
    folder.count++
  }
  return [...bySource.values()].sort((a, b) => a.name.localeCompare(b.name))
})
const visibleRecordingSources = computed(() => recordingFolders.value.map(folder => folder.id))
const recordingSourcesExpanded = computed(() => visibleRecordingSources.value.some(id => expandedRecordingSources.value.has(id)))
watch(visibleRecordingSources, sources => {
  if (recordingQuery.value.trim()) expandedRecordingSources.value = new Set(sources)
})
const {
  account, globalSettings, saveSettings, pageSettings, soundFont, refreshAccount,
  changeSession, saveProfile, fontInfo, uploadSoundFont, removeSoundFont,
} = useAccount()
const preferences = computed(() => ({ ...READER_DEFAULTS, ...pageSettings.value.reader }))
const rate = ref(globalSettings.value.rate)
const current = computed(() => tabs.value.find(tab => tab.key === activeKey.value))
const kernSaveStatus = computed(() => {
  const tab = current.value
  if (!tab) return ''
  const text = tab.agentPreview ? tab.agentPreviewText : tab.text
  return !tab.id || text !== tab.baseline ? 'Unsaved changes' : 'Saved'
})
const annotationSaveStatus = computed(() => annotationEditor.value?.saveStatus)
const annotationsPane = computed(() => Boolean(!melodyRoute.value && !focus.value && annotationsOpen.value &&
  current.value && !current.value.agentPreview))
const kernPane = computed(() => Boolean(!melodyRoute.value && current.value && (current.value.agentPreview ||
  (!focus.value && !annotationsPane.value && (current.value.agentSource || preferences.value.showSource)))))
const readerPanelOpen = computed(() => kernPane.value || annotationsPane.value)
const readerSplit = computed(() => readerSplitDraft.value ?? clampReaderSplit(preferences.value.editorSplit))
watch(() => current.value?.key, () => { annotationChatOpen.value = false })

const readerWorkspace = computed(() => {
  const opened = tabs.value.filter(tab => tab.id).map(tab => ({ id: tab.id, page: tab.readingPage }))
  const previous = pageSettings.value.reader?.workspace?.active
  const active = current.value?.id || (opened.some(tab => tab.id === previous) ? previous : opened.at(-1)?.id) || null
  return { active, tabs: opened }
})
const omrRoute = computed(() => route.value === '/omr' || route.value.startsWith('/omr/'))
const omrTask = computed(() => route.value.split('/')[2] || null)
const melodyRoute = computed(() => route.value === '/melody' || route.value.startsWith('/melody/'))
const accountRoute = computed(() => route.value === '/account')
const agentRoute = computed(() => route.value === '/agent' || route.value.startsWith('/agent/'))
const agentThreadId = computed(() => route.value.split('/')[2])
const scoreAssistantResource = computed(() => current.value &&
  (current.value.id || 'local-' + (current.value.fingerprint || current.value.key)))
const scoreAgentThread = computed(() => assistantThread.value?.scope === 'score' &&
  assistantThread.value.resource === scoreAssistantResource.value ? assistantThread.value.id : undefined)
const omrAgentThread = computed(() => assistantThread.value?.scope === 'omr' &&
  assistantThread.value.resource === omrTask.value ? assistantThread.value.id : undefined)
const workspaceAgentThread = computed(() => assistantThread.value &&
  (route.value === '/library' ? assistantThread.value.scope === 'library' : assistantThread.value.scope === 'general') ?
  assistantThread.value.id : undefined)
const readerRoute = computed(() => route.value === '/reader' || route.value.startsWith('/reader/'))
const linkedScore = computed(() => readerRoute.value ? route.value.split('/')[2] : undefined)
const reader = computed(() => readerRoute.value || melodyRoute.value)
const scoreAssistantMode = computed(() => melodyRoute.value ? 'melody' : 'reader')
const generalAssistantMode = computed(() => reader.value ? scoreAssistantMode.value :
  route.value === '/library' ? 'library' : accountRoute.value ? 'account' : omrRoute.value ? 'omr' : 'home')
const scoreAssistantEndpoint = computed(() => {
  if (!current.value) return null
  return '/api/scores/' + encodeURIComponent(scoreAssistantResource.value) +
    '/chat' + (melodyRoute.value ? '?view=melody' : '')
})
const scoreHistoryEndpoint = computed(() => current.value?.writable ?
  '/api/scores/' + encodeURIComponent(current.value.id) + '/history' : undefined)
const melodyPage = ref({ page: 0, pages: 0 })
const settingsSection = computed(() => melodyRoute.value ? 'melody' : omrRoute.value ? 'omr' : route.value === '/library' ? 'library' : 'reader')
const settingsTitle = computed(() => {
  const names = language.value === 'zh'
    ? { melody: 'Melody', omr: '识谱', library: '曲库', reader: '读谱' }
    : { melody: 'Melody', omr: 'OMR', library: 'Library', reader: 'Reader' }
  return language.value === 'zh' ? names[settingsSection.value] + '设置' : names[settingsSection.value] + ' settings'
})
const currentTags = computed(() => current.value ? tagsFrom(current.value.text, current.value.tags) : [])

let startupTimer
const spread = ref(1)
const firstVisiblePage = computed(() => page.value && Math.floor((page.value - 1) / spread.value) * spread.value + 1)
const lastVisiblePage = computed(() => Math.min(pages.value, firstVisiblePage.value + spread.value - 1))
const position = ref(0)
const scoreDuration = ref(0)
let scoreTimemap = []
const zoomIndicator = ref(null)
const duration = computed(() => performance.value
  ? performance.value.duration || audio.state.duration
  : scoreDuration.value || audio.state.duration)
let zoomTimer
let timeMapVersion = 0
let lastFollowTime = -Infinity
let seekingFromViewport = false
let recordingsRequest
let performanceRequest
let libraryRequest
let openingScore
function setReader(change) {
  setPageSettings('reader', change)
}

function setPageSettings(scope, settings) {
  return saveSettings(scope, settings).catch(error => { problem.value = error.message })
}

function changePanelSettings(change) {
  if (settingsSection.value === 'reader' && current.value && Object.hasOwn(change, 'showSource')) {
    toggleSource(change.showSource)
    return
  }
  setPageSettings(settingsSection.value, change)
}

function tagsFrom(text, fallback = []) {
  const labels = [...text.matchAll(/^!!!LAB:[ \t]*(.*)$/gm)]
  if (!labels.length) return fallback
  const unique = new Map()
  for (const [, row] of labels) {
    for (const field of row.split(',')) {
      const label = field.trim()
      if (label && !unique.has(label.toLocaleLowerCase())) unique.set(label.toLocaleLowerCase(), label)
    }
  }
  return [...unique.values()]
}

function bridge() {
  return editor.value?.contentWindow?.ScoreViewer
}

function applyPreferences() {
  if (ready.value && reader.value && !melodyRoute.value) bridge()?.setOptions?.({
    showSource: kernPane.value,
    readerSplit: readerPanelOpen.value ? readerSplit.value : 0, readerStacked: readerStacked.value,
    compactSource: preferences.value.compactSource,
    breaks: preferences.value.breaks, zoom: preferences.value.zoom,
    readingMode: preferences.value.readingMode, pagesPerRow: preferences.value.pagesPerRow, paper: 'light',
  })
}

async function getMidi(signal) {
  if (performance.value) {
    const response = await fetch(recordingUrl(current.value.id, performance.value.recording, 'midi'), { signal })
    if (!response.ok) throw new Error('The performance MIDI could not be loaded.')
    return response.arrayBuffer()
  }
  const viewer = bridge()
  if (!viewer || !current.value) throw new Error('Open a score first.')
  return viewer.getMidi()
}

async function loadScoreDuration() {
  const viewer = bridge()
  if (!viewer) return
  const version = ++timeMapVersion
  try {
    const events = await viewer.getTimemap()
    if (version === timeMapVersion && Array.isArray(events)) {
      scoreTimemap = events
      const last = events.at(-1)?.tstamp
      if (Number.isFinite(last)) scoreDuration.value = last / 1000
    }
  } catch {
    // A new render will request the timeline after the source is repaired.
  }
}

function resetPlayback() {
  audio.reset()
  timeMapVersion++
  position.value = 0
  scoreDuration.value = 0
  scoreTimemap = []
  lastFollowTime = -Infinity
}

function followPosition(force = false, anchor) {
  if (melodyRoute.value) return
  const match = performance.value?.timeline?.atPerformanceTime(position.value)
  if (performance.value && !match) return
  const milliseconds = match?.milliseconds ?? position.value * 1000
  const playbackTime = position.value * 1000
  if (!force && Math.abs(playbackTime - lastFollowTime) < 32) return
  lastFollowTime = playbackTime
  bridge()?.followTime?.(milliseconds, { force, playing: audio.state.playing, ids: match?.ids, anchor })
}

function onPlaybackTime(seconds, playing) {
  if (!playing) {
    bridge()?.setPlaybackFollowing?.(false)
    lastFollowTime = -Infinity
    bridge()?.setPlayingNotes?.([])
    return
  }
  if (seekingFromViewport) return
  position.value = Math.min(duration.value || seconds, seconds)
  followPosition()
}

const audio = usePlayback({ getMidi, getStartTime: () => position.value, onTime: onPlaybackTime })
watch(rate, value => audio.setRate(value), { immediate: true })
watch(() => globalSettings.value.rate, value => { rate.value = value })
watch(soundFont, file => audio.setSoundFont(file))
watch([kernPane, annotationsPane, readerSplit, readerStacked,
  () => preferences.value.compactSource, () => preferences.value.breaks, () => preferences.value.zoom,
  () => preferences.value.readingMode, () => preferences.value.pagesPerRow,
], applyPreferences)

function movePosition(seconds, moveScore = false, anchor) {
  position.value = Math.max(0, Math.min(duration.value, seconds))
  seekingFromViewport = true
  try {
    audio.seek(position.value)
  } finally {
    seekingFromViewport = false
  }
  if (moveScore) followPosition(true, anchor)
}

async function togglePlayback() {
  if (audio.state.playing || audio.state.loading) {
    audio.pause()
    return
  }
  if (!rendered.value || performanceLoading.value) return
  if (duration.value && position.value >= duration.value - 0.02) movePosition(0, true)
  await audio.play()
}

function clearRecordings() {
  recordingsRequest?.abort()
  performanceRequest?.abort()
  recordings.value = []
  recordingsLoading.value = false
  recordingsError.value = ''
  recordingNotice.value = ''
  performance.value = null
  performanceLoading.value = false
  recordingQuery.value = ''
  expandedRecordingSources.value.clear()
  recordingsDialog.value?.close()
}

async function loadRecordings() {
  if (!current.value?.id) return
  recordingsRequest?.abort()
  const request = new AbortController()
  recordingsRequest = request
  recordingsLoading.value = true
  try {
    const result = await api('/scores/' + encodeURIComponent(current.value.id) + '/recordings', { signal: request.signal })
    if (!request.signal.aborted) recordings.value = result
  } catch (error) {
    if (!request.signal.aborted) recordingsError.value = error.message
  } finally {
    if (!request.signal.aborted) recordingsLoading.value = false
  }
}

function recordingSource(recording) {
  if (recording.dataset === 'INSPIRE') return recording.dataset
  return recording.source?.trim() || recording.dataset?.trim() || 'Unknown source'
}

function toggleRecordingSource(id) {
  if (expandedRecordingSources.value.has(id)) expandedRecordingSources.value.delete(id)
  else expandedRecordingSources.value.add(id)
}

function openRecordings() {
  if (recordingsError.value && !recordings.value.length && !recordingsLoading.value) {
    recordingsError.value = ''
    void loadRecordings()
  }
  if (performance.value) expandedRecordingSources.value.add(recordingSource(performance.value.recording))
  if (!recordingsDialog.value.open) recordingsDialog.value.showModal()
}

async function chooseRecording(recording) {
  if ((performance.value?.recording.id ?? null) === (recording?.id ?? null) && !performanceLoading.value) {
    recordingsDialog.value.close()
    return
  }
  performanceRequest?.abort()
  const request = new AbortController()
  performanceRequest = request
  recordingsError.value = ''
  performanceLoading.value = true
  try {
    const oldScoreTime = (performance.value?.timeline?.atPerformanceTime(position.value).milliseconds ?? (performance.value ? 0 : position.value * 1000)) / 1000
    const next = await loadRecording(recording, current.value.id, rendered.value ? bridge() : null, scoreTimemap, request.signal)
    if (request.signal.aborted) return
    audio.reset()
    performance.value = next
    lastFollowTime = -Infinity
    position.value = Math.min(duration.value, next ? next.timeline?.atScoreTime(oldScoreTime * 1000) ?? 0 : oldScoreTime)
    followPosition(true)
    feedback.value = next?.warning || ''
    recordingsDialog.value.close()
  } catch (error) {
    if (!request.signal.aborted) recordingsError.value = error.message
  } finally {
    if (!request.signal.aborted) performanceLoading.value = false
  }
}

function navigate(path, leavingChecked = false) {
  if (!leavingChecked && route.value !== path.split('?')[0] && omr.value?.canLeave?.() === false) return
  if (location.pathname + location.search !== path) history.pushState(null, '', path)
  setRoute()
}

function toggleAssistant(open = !assistantOpen.value) {
  assistantOpen.value = open
  if (!open) {
    assistantExpanded.value = false
    annotationChatOpen.value = false
  }
}

function clampReaderSplit(value) {
  return Number.isFinite(value)
    ? Math.min(readerSplitMax, Math.max(readerSplitMin, Math.round(value)))
    : READER_DEFAULTS.editorSplit
}

function updateReaderStack(event) {
  readerStacked.value = event.matches
}

function startReaderResize(event) {
  if (event.button !== 0) return
  const frame = editor.value.getBoundingClientRect()
  readerDrag = readerStacked.value
    ? { start: event.clientY, size: frame.height }
    : { start: event.clientX, size: frame.width }
  readerDrag.ratio = readerSplit.value
  readerSplitDraft.value = readerSplit.value
  event.currentTarget.setPointerCapture(event.pointerId)
}

function resizeReader(event) {
  if (!readerDrag?.size || !event.currentTarget.hasPointerCapture(event.pointerId)) return
  const coordinate = readerStacked.value ? event.clientY : event.clientX
  readerSplitDraft.value = clampReaderSplit(readerDrag.ratio + (coordinate - readerDrag.start) / readerDrag.size * 100)
}

function finishReaderResize() {
  if (readerSplitDraft.value !== null && readerSplitDraft.value !== readerDrag.ratio) {
    setReader({ editorSplit: readerSplitDraft.value })
  }
  readerSplitDraft.value = null
  readerDrag = null
}

function resizeReaderWithKeyboard(event) {
  const [decrease, increase] = readerStacked.value ? ['ArrowUp', 'ArrowDown'] : ['ArrowLeft', 'ArrowRight']
  const sizes = { [decrease]: readerSplit.value - 3, [increase]: readerSplit.value + 3, Home: readerSplitMin, End: readerSplitMax }
  if (!Object.hasOwn(sizes, event.key)) return
  event.preventDefault()
  setReader({ editorSplit: clampReaderSplit(sizes[event.key]) })
}

function startAssistantResize(event) {
  if (event.button !== 0) return
  event.currentTarget.setPointerCapture(event.pointerId)
  assistantDragging.value = true
}

function resizeAssistant(event) {
  if (!event.currentTarget.hasPointerCapture(event.pointerId)) return
  const bounds = event.currentTarget.parentElement.getBoundingClientRect()
  assistantWidth.value = Math.max(20, Math.min(60, (bounds.right - event.clientX) / bounds.width * 100))
}

function resizeAssistantWithKeyboard(event) {
  const widths = { ArrowLeft: assistantWidth.value + 3, ArrowRight: assistantWidth.value - 3, Home: 20, End: 60 }
  if (!Object.hasOwn(widths, event.key)) return
  event.preventDefault()
  assistantWidth.value = Math.max(20, Math.min(60, widths[event.key]))
}

function selectAgentThread(id, replace = false) {
  const path = id ? '/agent/' + encodeURIComponent(id) : '/agent'
  if (replace) {
    history.replaceState(null, '', path)
    setRoute()
  } else navigate(path)
}

function openAgentWorkspace(thread, requestedPage) {
  const path = contextLink(thread, requestedPage ?? thread.context_page)
  if (path) navigate(path)
}

function clearDeletedThread(id) {
  if (assistantThread.value?.id !== id) return
  const url = new URL(location.href)
  url.searchParams.delete('thread')
  history.replaceState(null, '', url)
  assistantThread.value = null
  routeLocation = location.pathname + location.search
}

function handleScoreAgentState(state) {
  if (state.resource === scoreAssistantResource.value) scoreAgentState.value = state
}

function trackAnnotationRun(run) {
  scoreAssistant.value?.track(run)
  void scoreAssistant.value?.readState()
}

watch(scoreAssistantResource, () => {
  scoreAgentState.value = null
  annotationChatOpen.value = false
})

function goHome() {
  navigate('/')
  if (route.value !== '/') return
  if (location.hash || location.search) history.pushState(null, '', '/')
  void nextTick(() => window.scrollTo(0, 0))
}

function updateRoute() {
  if (route.value !== location.pathname && omr.value?.canLeave?.() === false) {
    history.pushState(null, '', routeLocation)
    return
  }
  setRoute()
}

function setRoute() {
  const previous = route.value
  let destination = location.pathname === '/settings' ? '/account' : location.pathname
  if (!account.value && destination !== '/') {
    postAuthRoute = destination + location.search
    destination = '/'
  }
  if (location.pathname !== destination) history.replaceState(null, '', destination)
  route.value = destination
  routeLocation = destination + location.search
  const query = new URLSearchParams(location.search)
  const thread = query.get('thread')
  if (account.value && thread && !agentRoute.value) {
    const resource = linkedScore.value || omrTask.value || ''
    const scope = linkedScore.value ? 'score' : omrTask.value ? 'omr' : destination === '/library' ? 'library' : 'general'
    assistantThread.value = { id: thread, scope, resource }
    assistantPage.value = /^\d{1,3}$/.test(query.get('page') || '') ? Math.max(1, Number(query.get('page'))) : 1
    assistantExpanded.value = false
    toggleAssistant(true)
  } else if (!thread) assistantThread.value = null
  if (previous !== route.value && (previous === '/library' || !reader.value)) focus.value = false
  if (!reader.value) audio.pause()
  else if (melodyRoute.value) {
    const id = route.value.split('/')[2]
    if (id && id !== current.value?.id) void openScore(id, true)
  } else {
    const id = linkedScore.value
    if (id?.startsWith('local-')) {
      const tab = tabs.value.find(item => 'local-' + (item.fingerprint || item.key) === id)
      if (tab && current.value !== tab) activate(tab)
      else if (!tab) feedback.value = 'Open the local score file in Reader to continue its conversation.'
    } else if (id && id !== current.value?.id) void openScore(id)
    void nextTick(() => {
      applyPreferences()
      followPosition(true)
    })
  }
}

function toggleMelody() {
  if (melodyRoute.value) {
    navigate('/reader')
    return
  }
  syncText()
  bridge()?.setPlaybackFollowing?.(false)
  melodyPage.value = { page: 0, pages: 0 }
  navigate(current.value?.id ? '/melody/' + current.value.id : '/melody')
}

function toggleSource(show = !kernPane.value) {
  if (!current.value || current.value.agentPreview) return
  annotationsOpen.value = false
  current.value.agentSource = false
  setReader({ showSource: show })
}

function locateRhythmIssue(line) {
  if (!kernPane.value) toggleSource(true)
  bridge()?.goToSourceLine(line)
}

function openAnnotations() {
  if (!current.value || current.value.agentPreview) return
  current.value.agentSource = false
  if (preferences.value.showSource) setReader({ showSource: false })
  annotationsOpen.value = true
}

async function revealKernSource(line) {
  if (!Number.isInteger(line) || line < 1 || !current.value || melodyRoute.value) return
  if (!kernPane.value) toggleSource(true)
  await nextTick()
  bridge()?.goToSourceLine(line)
}

function openAnnotationChat() {
  annotationChatOpen.value = true
  void annotationEditor.value?.openAssistant()
}

async function toggleFullscreen() {
  if (focus.value) {
    focus.value = false
    if (document.fullscreenElement === workspace.value) await document.exitFullscreen()
    return
  }
  focus.value = true
  try { await workspace.value.requestFullscreen?.() }
  catch { /* Keep the workspace in reading mode when fullscreen is unavailable. */ }
}

function fullscreenChanged() {
  if (!document.fullscreenElement) focus.value = false
}

async function openOmrScore(id) {
  if (omr.value?.canLeave?.() === false) return
  if (/^[0-9a-f]{32}$/.test(id) && !scores.value.some(score => score.id === id)) void loadLibrary()
  navigate('/reader', true)
  await openScore(id)
}

async function api(endpoint, options, useConflictDetail = false) {
  const response = await fetch('/api' + endpoint, options)
  const payload = await response.json().catch(() => null)
  if (response.ok) return payload
  if (response.status === 409 && !useConflictDetail) throw new Error('This score changed in another session. Save a copy to keep your edits.')
  throw new Error(typeof payload?.detail === 'string' ? payload.detail : 'Score library request failed.')
}

async function generatePerformance(signature, model = 'published', agentThread, confirmed = false) {
  syncText()
  const tab = current.value
  if (!tab || tab.agentPreview || busy.value) return
  const snapshot = tab.text
  const owner = account.value?.id
  const source = tab.id || 'local-' + (tab.fingerprint || tab.key)
  if (signature && await sourceHash(snapshot) !== signature) {
    throw new Error('This synthesis request refers to an earlier version of the score.')
  }
  if (current.value !== tab || tab.text !== snapshot || account.value?.id !== owner) return
  const fromRecordings = model === 'v1'
  const label = fromRecordings ? 'INSPIRE V1' : 'INSPIRE'
  if (!fromRecordings && !confirmed) {
    const message = tab.writable && !tab.dirty
      ? 'Synthesize this score with INSPIRE and save the recording in My Library?'
      : 'Synthesize this score with INSPIRE and save the recording with a private copy in My Library?'
    if (!window.confirm(message)) return
  }
  recordingsError.value = ''
  recordingNotice.value = ''
  const synthesisId = Symbol()
  if (!agentThread) synthesisJobs.set(synthesisId, { key: tab.key, status: `Queuing ${label} performance…` })
  try {
    const job = await api('/scores/' + encodeURIComponent(source) + '/inspire', request('POST', {
      title: tab.title, composer: tab.composer || '', style: tab.style || '', text: snapshot, revision: tab.revision, model, agent_thread: agentThread,
    }), true)
    if (agentThread) return job.run
    let result
    do {
      await new Promise(resolve => setTimeout(resolve, 1500))
      if (account.value?.id !== owner) return
      result = await api('/inspire/' + job.id)
      synthesisJobs.get(synthesisId).status = result.status === 'running' ? `${label} is rendering this score…` : `${label} request queued…`
    } while (result.status === 'queued' || result.status === 'running')
    if (result.status !== 'ready') throw new Error(result.error || 'INSPIRE could not render this score.')
    await loadLibrary()
    if (account.value?.id !== owner) return
    syncText()
    if (current.value === tab && reader.value && tab.text === snapshot && !tab.agentPreview && !busy.value) {
      const showResult = fromRecordings && recordingsDialog.value?.open
      if (tab.id !== result.score_id) await openScore(result.score_id, melodyRoute.value)
      if (current.value?.id === result.score_id && reader.value) {
        recordingQuery.value = ''
        if (showResult) openRecordings()
        await loadRecordings()
        if (current.value?.id === result.score_id && recordings.value.some(item => item.id === result.recording_id)) {
          recordingNotice.value = zh.value ? '录音已保存。选择录音后即可在读谱页播放。' : 'Recording saved. Select it below, then press Play in Reader.'
        }
      }
    }
    if (account.value?.id === owner) feedback.value = `${label} performance saved in My Library. Open Recordings to play it.`
  } catch (error) {
    if (fromRecordings) {
      if (account.value?.id === owner) {
        if (current.value === tab && recordingsDialog.value?.open) recordingsError.value = error.message
        else problem.value = error.message
      }
    } else {
      if (account.value?.id === owner) problem.value = error.message
      throw error
    }
  } finally {
    synthesisJobs.delete(synthesisId)
  }
}

async function loadLibrary() {
  libraryRequest?.abort()
  const request = new AbortController()
  libraryRequest = request
  loadingLibrary.value = true
  try {
    const result = await api('/library', { signal: request.signal })
    if (!request.signal.aborted) scores.value = result
  } catch (error) {
    if (!request.signal.aborted) problem.value = error.message
  } finally {
    if (!request.signal.aborted) loadingLibrary.value = false
  }
}

async function signOut() {
  if (busy.value) throw new Error('Wait for the score operation to finish.')
  if (omr.value?.canLeave?.() === false) return
  syncText()
  if (tabs.value.some(tab => tab.dirty || Object.keys(tab.annotationDrafts ?? {}).length) && !window.confirm('Sign out and discard unsaved score or annotation changes?')) return
  saveReaderWorkspace()
  readerRestoreRequest?.abort()
  await changeSession('logout')
  openingScore?.abort()
  libraryRequest?.abort()
  pendingScore = undefined
  readerWorkspaceOwner = undefined
  lastReaderWorkspace = undefined
  postAuthRoute = undefined
  activeKey.value = null
  tabs.value = []
  scores.value = []
  clearRecordings()
  resetPlayback()
  ready.value = false
  starting.value = true
  rendered.value = false
  page.value = 0
  pages.value = 0
  renderProblem.value = ''
  problem.value = ''
  feedback.value = ''
  focus.value = false
  assistantThread.value = null
  scoreAgentState.value = null
  toggleAssistant(false)
  navigate('/', true)
}

async function homeSession(action, credentials) {
  homeSessionProblem.value = ''
  await changeSession(action, credentials)
  const destination = postAuthRoute || '/reader'
  postAuthRoute = undefined
  navigate(destination, true)
  void loadLibrary()
}

function request(method, data) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

function syncText() {
  const tab = current.value
  if (tab?.agentPreview) return false
  const text = bridge()?.getText()
  if (!tab || typeof text !== 'string' || text === tab.text) return false
  tab.text = text
  tab.dirty = !tab.id || text !== tab.baseline
  return true
}

function renderAgentText(tab, source) {
  clearRecordings()
  resetPlayback()
  rendered.value = false
  renderProblem.value = ''
  rhythmIssues.value = []
  const viewer = bridge()
  applyPreferences()
  const text = viewer.open(source)
  if (tab.agentPreview) {
    tab.agentPreviewText = text
    viewer.showReview(kernChanges(viewer.formatSourceForEditor(tab.agentPreview.base), viewer.getSourceText()))
  } else {
    syncText()
    void loadRecordings()
  }
}

function previewScoreDraft(review) {
  syncText()
  const tab = current.value
  if (!tab || busy.value || tab.text !== review.base) return
  tab.agentPreview = review
  renderAgentText(tab, review.kern)
}

function decideScoreDraft(accept) {
  const tab = current.value
  const review = tab?.agentPreview
  if (!review) return
  tab.agentPreview = null
  if (accept) tab.agentSource = true
  renderAgentText(tab, accept ? review.kern : review.base)
}

function storedScore(tab, stored, migrateAnnotations = true) {
  if (migrateAnnotations && tab.id && tab.id === stored.id && tab.revision !== stored.revision) {
    tab.annotationMigration = tab.revision
  } else tab.annotationMigration = null
  const { text, ...summary } = stored
  const index = scores.value.findIndex(score => score.id === summary.id)
  if (index < 0) scores.value.push(summary)
  else scores.value.splice(index, 1, summary)
  Object.assign(tab, summary, { baseline: text, dirty: tab.text !== text })
}

async function commitScoreSuggestion(review) {
  const tab = current.value
  if (!tab || tab.agentPreview?.id !== review.id || busy.value) throw new Error('This suggestion is no longer open.')
  busy.value = true
  try {
    const copy = !tab.writable
    const change = { text: bridge().getText(), base: review.base, action: 'apply' }
    const endpoint = copy ? '/scores' : '/scores/' + encodeURIComponent(tab.id)
    const data = copy
      ? { ...change, title: tab.title, composer: tab.composer || '', style: tab.style || '',
        source_id: tab.id, source_revision: tab.id ? review.revision : undefined }
      : { ...change, revision: tab.revision }
    const stored = await api(endpoint, request(copy ? 'POST' : 'PUT', data))
    if (current.value !== tab) return
    storedScore(tab, stored)
    tab.agentPreview = null
    tab.agentSource = true
    tab.text = stored.text
    tab.dirty = false
    renderAgentText(tab, stored.text)
    feedback.value = copy ? 'Suggestion saved as a private copy in My Library.' : 'Suggestion applied and saved to history.'
  } finally {
    busy.value = false
  }
}

async function restoreScoreVersion(version, head) {
  syncText()
  const tab = current.value
  if (!tab?.writable || tab.dirty || tab.agentPreview || busy.value) {
    throw new Error('Save your edits and resolve the open suggestion before restoring.')
  }
  busy.value = true
  try {
    const stored = await api('/scores/' + encodeURIComponent(tab.id) + '/history/restore',
      request('POST', { version, head }))
    if (current.value !== tab) return
    tab.text = stored.text
    storedScore(tab, stored, false)
    renderAgentText(tab, stored.text)
    tab.baseline = tab.text
    tab.dirty = false
    feedback.value = 'Version restored and saved to history.'
  } finally {
    busy.value = false
  }
}

async function locateScoreReference({ line, field, note, signature }) {
  const tab = current.value
  if (!tab) return
  const source = bridge()?.getText()
  const row = source?.split('\n')[line - 1]
  if (row === undefined) return
  const hash = await sourceHash(row)
  if (current.value !== tab) return
  if (hash?.slice(0, 16) !== signature || source !== bridge()?.getText()) {
    feedback.value = 'This reference is from an earlier version of the score.'
    return
  }
  tab.agentSource = true
  annotationsOpen.value = false
  applyPreferences()
  await bridge()?.locate(line, field, note)
}

function activate(tab, showMelody = false, keepWorkspace = false) {
  if (!ready.value) return
  const resource = tab.id || 'local-' + (tab.fingerprint || tab.key)
  const isLinked = !showMelody && linkedScore.value === resource
  if (current.value?.key === tab.key) {
    if (!showMelody && !isLinked && !keepWorkspace) navigate('/reader')
    return
  }
  syncText()
  if (current.value) {
    const milliseconds = performance.value?.timeline?.atPerformanceTime(position.value).milliseconds
    current.value.lastPosition = { seconds: milliseconds === undefined ? (performance.value ? 0 : position.value) : milliseconds / 1000, page: page.value }
  }
  clearRecordings()
  resetPlayback()
  renderProblem.value = ''
  rhythmIssues.value = []
  rendered.value = false
  page.value = 0
  pages.value = 0
  melodyPage.value = { page: 0, pages: 0 }
  activeKey.value = tab.key
  if (!isLinked && !keepWorkspace) navigate(showMelody ? (tab.id ? '/melody/' + tab.id : '/melody') : '/reader')
  try {
    const viewer = bridge()
    viewer.open(tab.text)
    const text = viewer.getText()
    if (tab.baseline === undefined) tab.baseline = text
    tab.text = text
    tab.dirty = !tab.id || text !== tab.baseline
    applyPreferences()
    if (tab.agentPreview) renderAgentText(tab, tab.agentPreview.kern)
    else void loadRecordings()
  } catch (error) {
    renderProblem.value = error.message
  }
}

function scoreTab(score, readingPage = 1) {
  return {
    ...score, key: score.id ? `${score.id}:${++tabSequence}` : crypto.randomUUID(), baseline: undefined, dirty: !score.id,
    readingPage, lastPosition: { page: readingPage },
  }
}

function saveReaderWorkspace() {
  clearTimeout(readerWorkspaceTimer)
  const owner = account.value?.id
  if (!owner || readerWorkspaceOwner !== owner) return
  const workspace = readerWorkspace.value
  const serialized = JSON.stringify(workspace)
  if (serialized === lastReaderWorkspace) return
  lastReaderWorkspace = serialized
  void saveSettings('reader', { workspace }, { keepalive: true }).catch(() => {
    if (account.value?.id === owner && lastReaderWorkspace === serialized) lastReaderWorkspace = undefined
  })
}

watch(() => JSON.stringify(readerWorkspace.value), () => {
  clearTimeout(readerWorkspaceTimer)
  readerWorkspaceTimer = setTimeout(saveReaderWorkspace, 300)
})

function flushReaderWorkspace() {
  if (document.visibilityState === 'hidden') saveReaderWorkspace()
}

watch([ready, route, () => account.value?.id], async ([viewerReady, path, owner], _, onCleanup) => {
  if (!viewerReady || path !== '/reader' || !owner || owner === readerWorkspaceOwner ||
      pendingScore || openingScore || tabs.value.length) return
  const saved = pageSettings.value.reader?.workspace
  const entries = new Map()
  if (Array.isArray(saved?.tabs)) {
    for (const tab of saved.tabs) {
      if (typeof tab?.id === 'string' && /^(?:[a-f0-9]{32}|(?:sample|library|compact)-[a-f0-9]{64})$/.test(tab.id)) {
        entries.set(tab.id, tab.page)
      }
    }
  }
  if (!entries.size) {
    readerWorkspaceOwner = owner
    lastReaderWorkspace = JSON.stringify(readerWorkspace.value)
    return
  }
  const controller = new AbortController()
  readerRestoreRequest = controller
  restoringReader.value = true
  onCleanup(() => controller.abort())
  try {
    const restored = await Promise.all([...entries].map(async ([id, number]) => {
      const response = await fetch('/api/scores/' + encodeURIComponent(id), { signal: controller.signal })
      if ([404, 413, 422].includes(response.status)) return null
      if (!response.ok) throw new Error('Could not reopen the Reader workspace.')
      const score = await response.json()
      return scoreTab(score, Number.isSafeInteger(number) && number > 0 ? number : 1)
    }))
    if (controller.signal.aborted || route.value !== path || account.value?.id !== owner) return
    tabs.value = restored.filter(Boolean)
    const active = tabs.value.find(tab => tab.id === saved.active) ?? tabs.value.at(-1)
    if (active) activate(active)
    readerWorkspaceOwner = owner
    lastReaderWorkspace = JSON.stringify(saved)
    saveReaderWorkspace()
  } catch (error) {
    if (!controller.signal.aborted) problem.value = error.message
  } finally {
    if (readerRestoreRequest === controller) {
      readerRestoreRequest = null
      restoringReader.value = false
    }
  }
}, { flush: 'post' })

function addTab(score, showMelody = false) {
  readerRestoreRequest?.abort()
  readerWorkspaceOwner = account.value?.id
  tabs.value.push(scoreTab(score))
  activate(tabs.value.at(-1), showMelody)
}

async function openScore(id, showMelody = false) {
  readerRestoreRequest?.abort()
  if (!ready.value) {
    pendingScore = { id, showMelody }
    return
  }
  const existing = tabs.value.find(tab => tab.id === id)
  if (existing) {
    activate(existing, showMelody)
    return
  }
  if (busy.value && !openingScore) return
  openingScore?.abort()
  const controller = new AbortController()
  openingScore = controller
  busy.value = true
  problem.value = ''
  feedback.value = ''
  try {
    const pathname = route.value
    const score = await api('/scores/' + encodeURIComponent(id), { signal: controller.signal })
    if (!controller.signal.aborted && route.value === pathname) addTab(score, showMelody)
  } catch (error) {
    if (!controller.signal.aborted) problem.value = error.message
  } finally {
    if (openingScore === controller) {
      openingScore = null
      busy.value = false
    }
  }
}

async function deleteLibraryScore(score) {
  if (!score.writable || busy.value) return
  const tab = tabs.value.find(item => item.id === score.id)
  if (tab === current.value) syncText()
  const hasDraft = tab && (tab.dirty || Object.keys(tab.annotationDrafts ?? {}).length)
  const warning = hasDraft ? ' The open score has unsaved changes.' : ''
  if (!window.confirm(`Delete “${score.title}” from My Library?${warning}`)) return
  busy.value = true
  problem.value = ''
  feedback.value = ''
  try {
    await api('/scores/' + encodeURIComponent(score.id), { method: 'DELETE' }, true)
    scores.value = scores.value.filter(item => item.id !== score.id)
    if (tab) removeTab(tab, false)
    feedback.value = 'Score deleted from My Library.'
  } catch (error) {
    problem.value = error.message
  } finally {
    busy.value = false
  }
}

function closeTab(tab) {
  if (busy.value) return
  if (current.value?.key === tab.key) syncText()
  if ((tab.dirty || Object.keys(tab.annotationDrafts ?? {}).length) && !window.confirm('Close this score and discard its unsaved changes?')) return
  removeTab(tab)
}

function removeTab(tab, openNext = true) {
  const index = tabs.value.indexOf(tab)
  if (index < 0) return
  const wasCurrent = activeKey.value === tab.key
  tabs.value.splice(index, 1)
  if (!wasCurrent) return
  activeKey.value = null
  if (tabs.value.length) activate(tabs.value[Math.min(index, tabs.value.length - 1)], melodyRoute.value, !openNext)
  else {
    clearRecordings()
    resetPlayback()
    bridge()?.open('')
    page.value = 0
    pages.value = 0
    rendered.value = false
    renderProblem.value = ''
    if (melodyRoute.value) navigate('/melody')
  }
}

async function importFile(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file || !ready.value) return
  problem.value = ''
  feedback.value = ''
  try {
    const text = (await file.text()).replace(/^\uFEFF/, '')
    if (!/^(?:\*\*kern|\*clef)/m.test(text)) throw new Error('Choose a Humdrum or Transcoda .krn file.')
    const title = text.match(/^!!!OTL:[ \t]*(.+)$/m)?.[1].trim() || file.name.replace(/\.[^.]+$/, '')
    const composer = text.match(/^!!!COM:[ \t]*(.+)$/m)?.[1].trim() || ''
    const fingerprint = await sourceHash(text)
    addTab({ text, title, composer, fingerprint, tags: tagsFrom(text, ['Humdrum']) })
  } catch (error) {
    problem.value = error.message
  }
}

function showSaveDialog() {
  const tab = current.value
  if (!tab) return
  metadata.value = { title: tab.title, composer: tab.composer || '', style: tab.style || '' }
  dialogProblem.value = ''
  dialog.value.showModal()
}

async function save(copy = false) {
  if (!current.value || current.value.agentPreview || busy.value || (!copy && dialog.value.open)) return
  const tab = current.value
  syncText()
  if (!copy && !tab.writable) {
    showSaveDialog()
    return
  }
  if (copy && !/^!!!LAB:/m.test(tab.text)) {
    bridge()?.setTags?.(tagsFrom(tab.text, tab.tags?.length ? tab.tags : ['Humdrum']))
    syncText()
  }
  busy.value = true
  problem.value = ''
  dialogProblem.value = ''
  try {
    const saved = copy
      ? await api('/scores', request('POST', { ...metadata.value, text: tab.text, source_id: tab.id, base: tab.id ? undefined : tab.baseline }))
      : await api('/scores/' + encodeURIComponent(tab.id), request('PUT', { text: tab.text, revision: tab.revision }))
    storedScore(tab, saved)
    if (copy && !recordings.value.length) void loadRecordings()
    if (copy) dialog.value.close()
    feedback.value = zh.value ? '已保存到我的曲库。' : 'Saved to your library.'
  } catch (error) {
    if (copy) dialogProblem.value = error.message
    else problem.value = error.message
  } finally {
    busy.value = false
  }
}

function editTags() {
  if (current.value?.agentPreview) return
  tagsInput.value = currentTags.value.join(', ')
  tagsDialog.value.showModal()
}

function updateTags() {
  if (current.value?.agentPreview) return
  bridge()?.setTags?.(tagsInput.value.split(',').map(tag => tag.trim()).filter(Boolean))
  syncText()
  tagsDialog.value.close()
}

async function goToPage(number) {
  if (!Number.isInteger(number) || number < 1 || number > pages.value) return
  try {
    await bridge()?.goToPage?.(number)
  } catch (error) {
    renderProblem.value = error.message
  }
}

function showZoom(value) {
  if (!Number.isFinite(value)) return
  const zoom = Math.max(20, Math.min(100, value))
  setReader({ zoom })
  zoomIndicator.value = Math.round(zoom)
  clearTimeout(zoomTimer)
  zoomTimer = setTimeout(() => { zoomIndicator.value = null }, 760)
}

function receive(event) {
  if (event.origin !== location.origin || event.source !== editor.value?.contentWindow) return
  switch (event.data?.type) {
    case 'scoreviewer:ready':
      clearTimeout(startupTimer)
      ready.value = true
      starting.value = false
      applyPreferences()
      if (pendingScore) {
        const { id, showMelody } = pendingScore
        pendingScore = undefined
        void openScore(id, showMelody)
      }
      break
    case 'scoreviewer:change':
      if (syncText()) {
        rhythmIssues.value = []
        performanceRequest?.abort()
        performance.value = null
        performanceLoading.value = false
        resetPlayback()
      }
      break
    case 'scoreviewer:rhythm':
      rhythmIssues.value = event.data.issues
      break
    case 'scoreviewer:annotation-pick':
      annotationEditor.value?.pick(event.data.ids, event.data.toggle)
      break
    case 'scoreviewer:annotation-group':
      annotationEditor.value?.selectGroup(event.data.id)
      break
    case 'scoreviewer:source-line':
      void revealKernSource(event.data.line)
      break
    case 'scoreviewer:save':
      if (!melodyRoute.value) void save()
      break
    case 'scoreviewer:play':
      void togglePlayback()
      break
    case 'scoreviewer:rendered': {
      if (!current.value) break
      renderProblem.value = ''
      rendered.value = true
      page.value = event.data.page
      pages.value = event.data.pages
      spread.value = event.data.spread || 1
      const last = current.value.lastPosition
      current.value.lastPosition = null
      if (last?.seconds > 0) {
        position.value = last.seconds
        followPosition(true)
      } else if (last?.page > 1 && last.page <= pages.value) {
        void goToPage(last.page)
      } else if (!current.value.agentPreview) {
        current.value.readingPage = page.value
      }
      if (!scoreDuration.value) void loadScoreDuration()
      break
    }
    case 'scoreviewer:position':
      if (!current.value) break
      page.value = event.data.page
      pages.value = event.data.pages
      spread.value = event.data.spread || 1
      if (rendered.value && !current.value.lastPosition && !current.value.agentPreview) current.value.readingPage = page.value
      if (melodyRoute.value || audio.state.playing || audio.state.loading) break
      if (Number.isFinite(event.data.milliseconds)) {
        if (performance.value && !performance.value.timeline) break
        const seconds = performance.value?.timeline?.atScoreTime(event.data.milliseconds, position.value) ?? event.data.milliseconds / 1000
        if (duration.value) movePosition(seconds)
        else position.value = Math.max(0, seconds)
      }
      break
    case 'scoreviewer:source-position': {
      const { milliseconds, anchor } = event.data
      if (!current.value || melodyRoute.value || !Number.isFinite(milliseconds)) break
      if (performance.value && !performance.value.timeline) break
      const seconds = performance.value?.timeline?.atScoreTime(milliseconds, position.value) ?? milliseconds / 1000
      movePosition(seconds, true, anchor)
      break
    }
    case 'scoreviewer:viewport':
      if (!current.value) break
      page.value = event.data.page
      pages.value = event.data.pages
      spread.value = event.data.spread || 1
      if (rendered.value && !current.value.lastPosition && !current.value.agentPreview) current.value.readingPage = page.value
      break
    case 'scoreviewer:zoom':
      if (!melodyRoute.value) showZoom(event.data.zoom)
      break
    case 'scoreviewer:error':
      if (!current.value) break
      rendered.value = false
      audio.pause()
      renderProblem.value = event.data.message
      rhythmIssues.value = []
      break
  }
}

function keydown(event) {
  if (document.querySelector('dialog[open]')) return
  if (reader.value && !melodyRoute.value && (event.ctrlKey || event.metaKey) && event.code === 'KeyS') {
    event.preventDefault()
    void save()
  } else if (event.key === 'Escape' && focus.value) {
    void toggleFullscreen()
  } else if (reader.value && event.target === document.body) {
    if (!melodyRoute.value && preferences.value.readingMode === 'page') {
      if (event.key === 'ArrowLeft') void goToPage(firstVisiblePage.value - spread.value)
      if (event.key === 'ArrowRight') void goToPage(lastVisiblePage.value + 1)
    }
    if (event.code === 'Space') {
      event.preventDefault()
      void togglePlayback()
    }
  }
}

function beforeUnload(event) {
  syncText()
  if (tabs.value.some(tab => tab.dirty || Object.keys(tab.annotationDrafts ?? {}).length)) event.preventDefault()
}

watch(editor, frame => {
  clearTimeout(startupTimer)
  if (!frame || ready.value) return
  startupTimer = setTimeout(() => {
    if (ready.value) return
    starting.value = false
    problem.value = 'The score editor could not start. Reload the page to try again.'
  }, 15000)
})

onMounted(async () => {
  readerStackQuery.addEventListener('change', updateReaderStack)
  addEventListener('message', receive)
  addEventListener('popstate', updateRoute)
  addEventListener('keydown', keydown)
  addEventListener('beforeunload', beforeUnload)
  addEventListener('pagehide', saveReaderWorkspace)
  document.addEventListener('visibilitychange', flushReaderWorkspace)
  document.addEventListener('fullscreenchange', fullscreenChanged)
  try { await refreshAccount() }
  catch (error) { homeSessionProblem.value = error.message }
  sessionLoading.value = false
  setRoute()
  if (account.value) void loadLibrary()
})

onBeforeUnmount(() => {
  readerStackQuery.removeEventListener('change', updateReaderStack)
  clearTimeout(startupTimer)
  clearTimeout(zoomTimer)
  clearTimeout(readerWorkspaceTimer)
  readerRestoreRequest?.abort()
  recordingsRequest?.abort()
  performanceRequest?.abort()
  libraryRequest?.abort()
  openingScore?.abort()
  removeEventListener('message', receive)
  removeEventListener('popstate', updateRoute)
  removeEventListener('keydown', keydown)
  removeEventListener('beforeunload', beforeUnload)
  removeEventListener('pagehide', saveReaderWorkspace)
  document.removeEventListener('visibilitychange', flushReaderWorkspace)
  document.removeEventListener('fullscreenchange', fullscreenChanged)
  audio.dispose()
})
</script>

<template>
  <HomePage v-if="!account" :change-session="homeSession" :checking="sessionLoading" :language="language" :theme="theme"
    :session-problem="homeSessionProblem" @home="goHome" @update:language="language = $event" @update:theme="theme = $event" />

  <div v-if="account" ref="workspace" class="app" :class="{ 'focus-mode': focus && reader && current, 'reader-app': reader, 'agent-app': agentRoute }">
    <header class="site-header app-header">
      <div class="header-navigation">
      <BrandLink :label="localized.home" @click.exact.prevent="goHome" />
      <nav :aria-label="localized.navigation">
        <a href="/reader" :aria-current="reader ? 'page' : undefined" @click.prevent="navigate('/reader')"><BookOpen :size="17" /> {{ localized.reader }}</a>
        <a href="/library" :aria-current="route === '/library' ? 'page' : undefined" @click.prevent="navigate('/library')"><LibraryBig :size="17" /> {{ localized.library }}</a>
        <a href="/agent" :aria-current="agentRoute ? 'page' : undefined" @click.prevent="navigate('/agent')"><MessageCircle :size="17" /> {{ localized.agent }}</a>
        <a href="/omr" :aria-current="omrRoute ? 'page' : undefined" @click.prevent="navigate('/omr')"><ScanLine :size="17" /> {{ localized.omr }}</a>
      </nav>
      </div>
      <div class="top-actions">
        <HomeLanguage :language="language" @change="language = $event" />
        <button type="button" class="icon-button theme-toggle" :aria-pressed="theme === 'dark'"
          :aria-label="theme === 'dark' ? localized.switchTheme : (language === 'zh' ? '切换为暗色主题' : 'Switch to dark theme')"
          :title="theme === 'dark' ? localized.switchTheme : (language === 'zh' ? '切换为暗色主题' : 'Switch to dark theme')"
          @click="theme = theme === 'dark' ? 'light' : 'dark'"><Sun v-if="theme === 'dark'" :size="17" /><Moon v-else :size="17" /></button>
        <button v-if="!agentRoute" type="button" class="icon-button" aria-label="MuseAgent" title="MuseAgent"
          :aria-pressed="assistantOpen" @click="toggleAssistant()"><MessageCircle :size="18" /></button>
        <button v-if="reader" type="button" class="icon-button view-toggle" :aria-pressed="melodyRoute"
          :aria-label="melodyRoute ? ui.showScore : ui.showMelody" :title="melodyRoute ? ui.showScore : ui.showMelody" @click="toggleMelody">
          <BookOpen v-if="melodyRoute" :size="18" /><AudioLines v-else :size="18" /><span>{{ melodyRoute ? ui.scoreLabel : 'Melody' }}</span>
        </button>
        <template v-if="reader && current">
          <button v-if="!melodyRoute" type="button" class="icon-button" :aria-pressed="kernPane" :aria-label="ui.kernEditor"
            :aria-description="kernSaveStatus === 'Saved' ? ui.saved : ui.unsavedChanges" :title="ui.kernEditor + ' · ' + (kernSaveStatus === 'Saved' ? ui.saved : ui.unsavedChanges)" :disabled="Boolean(current.agentPreview)"
            @click="toggleSource()"><CodeXml :size="19" /><span class="editor-save-dot" :data-save-status="kernSaveStatus" aria-hidden="true"></span></button>
          <button type="button" class="icon-button" :title="ui.fullscreen" :aria-label="ui.fullscreen" @click="toggleFullscreen"><Maximize :size="17" /></button>
          <template v-if="!melodyRoute">
            <button type="button" class="icon-button" :aria-label="ui.annotations" :aria-pressed="annotationsPane"
              :aria-description="annotationSaveStatus ? annotationSaveStatus === 'Saved' ? ui.saved : ui.unsavedChanges : undefined"
              :title="annotationSaveStatus ? ui.annotations + ' · ' + (annotationSaveStatus === 'Saved' ? ui.saved : ui.unsavedChanges) : ui.annotations" :disabled="Boolean(current.agentPreview)"
              @click="annotationsPane ? annotationsOpen = false : openAnnotations()"><SquarePen :size="18" />
              <span v-if="annotationSaveStatus" class="editor-save-dot" :data-save-status="annotationSaveStatus" aria-hidden="true"></span>
            </button>
            <button type="button" class="icon-button score-shortcut" :title="ui.editTags" :aria-label="ui.editTags" :disabled="Boolean(current.agentPreview)" @click="editTags"><Tag :size="18" /></button>
            <button type="button" class="icon-button score-shortcut" :aria-label="preferences.readingMode === 'scroll' ? ui.horizontalPaging : ui.verticalScroll" :title="preferences.readingMode === 'scroll' ? ui.horizontalPaging : ui.verticalScroll" @click="setReader({ readingMode: preferences.readingMode === 'scroll' ? 'page' : 'scroll' })">
              <Columns2 v-if="preferences.readingMode === 'scroll'" :size="17" /><Rows2 v-else :size="17" />
            </button>
            <button type="button" class="icon-button" :title="current.writable ? ui.save : ui.saveToLibrary" :aria-label="current.writable ? ui.save : ui.saveToLibrary" :disabled="Boolean(current.agentPreview) || busy" @click="save()"><Save :size="19" /></button>
            <button type="button" class="icon-button" :title="ui.versionHistory" :aria-label="ui.versionHistory" @click="versionHistory?.open()"><History :size="18" /></button>
          </template>
        </template>
        <SettingsDropdown v-if="!accountRoute && route !== '/'" :title="settingsTitle" :route-key="route">
          <template #default="{ close }">
            <PanelSettings :section="settingsSection" :settings="pageSettings[settingsSection]" @change="changePanelSettings" />
            <details v-if="current && reader && settingsSection === 'reader'" class="reader-annotation-settings">
              <summary>{{ language === 'zh' ? '标注外观' : 'Annotation appearance' }}</summary>
              <div ref="annotationSettings"></div>
            </details>
            <button v-if="current && settingsSection === 'reader'" class="text-button" type="button" @click="close(); editTags()">{{ language === 'zh' ? '编辑乐谱标签' : 'Edit score tags' }}</button>
          </template>
        </SettingsDropdown>
        <a class="icon-button" href="/account" :aria-label="localized.account" :aria-current="accountRoute ? 'page' : undefined"
          :title="localized.account" @click.prevent="navigate('/account')"><UserRound :size="19" /></a>
      </div>
      <input ref="filePicker" type="file" hidden accept=".krn,.kern,.hum,.thum" @change="importFile" />
    </header>

    <div v-if="problem || feedback" class="notice workspace-notice" :class="{ warning: problem }" :role="problem ? 'alert' : 'status'">
      <span>{{ problem || feedback }}</span>
        <button type="button" class="icon-button" :title="ui.dismiss" :aria-label="ui.dismiss" @click="problem = ''; feedback = ''"><X :size="17" /></button>
    </div>

    <div class="workspace-grid" :class="{ 'assistant-layout': !agentRoute && assistantOpen, 'assistant-expanded': !agentRoute && assistantExpanded, 'assistant-resizing': assistantDragging }"
      :style="{ '--assistant-width': assistantWidth + '%' }">
    <div class="workspace-content">
    <HomePage v-if="route === '/'" :user="account" :change-session="homeSession" :language="language" :theme="theme"
      @enter="navigate('/reader')" @update:language="language = $event" @update:theme="theme = $event" />

    <AgentPage v-if="agentRoute" :thread-id="agentThreadId" :scores="scores"
      @select="selectAgentThread" @workspace="openAgentWorkspace" @open-score="openOmrScore" />

    <AccountPage v-if="accountRoute" :user="account" :page-settings="pageSettings" :global-settings="globalSettings" :font-info="fontInfo"
      :save-profile="saveProfile" :save-settings="saveSettings"
      :upload-sound-font="uploadSoundFont" :remove-sound-font="removeSoundFont" :sign-out="signOut" />

    <LibraryPage v-if="route === '/library'" :scores="scores" :tabs="tabs" :loading="loadingLibrary"
      :settings="pageSettings.library" :busy="busy" @open="openScore" @import="filePicker.click()" @delete="deleteLibraryScore" />

    <OmrPage v-if="omrRoute" ref="omr" :task-id="omrTask" :sound-font="soundFont"
      :settings="pageSettings.omr" :rate="rate" :assistant-dock="assistantDock" :assistant-open="assistantOpen"
      :assistant-expanded="assistantExpanded" :assistant-thread="omrAgentThread" :initial-page="assistantPage"
      @assistant-toggle="toggleAssistant" @assistant-expand="assistantExpanded = !assistantExpanded"
      @open-agent="selectAgentThread" @deleted="clearDeletedThread"
      @rate="rate = $event" @navigate="navigate" @open-score="openOmrScore" />

    <AssistantChat v-if="!agentRoute && !linkedScore && !(omrRoute && omrTask) && !(reader && current)"
      :key="generalAssistantMode" :mode="generalAssistantMode === 'library' ? 'library' : 'general'"
      :endpoint="'/api/assistant/' + generalAssistantMode" :selected-thread="workspaceAgentThread" :dock="assistantDock"
      :open="assistantOpen" :expanded="assistantExpanded" @toggle="toggleAssistant" @expand="assistantExpanded = !assistantExpanded"
      :guidance="generalAssistantMode === 'library' ? 'Search the scores and metadata in your library.' : undefined"
      @open-score="openScore" @open-agent="selectAgentThread" @deleted="clearDeletedThread" />

    <main v-show="reader" class="reader">
      <div class="score-stage" :class="{
        'empty-stage': !current, 'melody-mode': melodyRoute, 'reader-split': readerPanelOpen,
        'reader-stacked': readerStacked, 'reader-resizing': readerSplitDraft !== null,
      }" :style="{ '--reader-split-size': readerSplit + '%' }">
      <div v-if="current && ((!melodyRoute && renderProblem) || audio.state.error)" class="notice warning reader-notice" role="alert">
        <span>{{ audio.state.error || renderProblem }}</span>
        <button v-if="!melodyRoute && renderProblem && !kernPane" class="text-button" type="button" @click="toggleSource(true)">{{ ui.openSource }}</button>
      </div>
      <KernRhythmIssues v-if="current && !melodyRoute" :issues="rhythmIssues" @locate="locateRhythmIssue" />

        <ReaderAnnotations v-if="current && !melodyRoute" :key="current.key" ref="annotationEditor"
          :score="current" :viewer="ready ? bridge() : null" :rendered="rendered" :current-page="page"
          :open="annotationsPane" :settings="annotationSettings" :composer="annotationComposer" :review="annotationReview"
          :font="preferences.annotationFont" :size="preferences.annotationSize" :fingering-size="preferences.fingeringSize"
          @display-change="setReader"
          :blocked="current.dirty || Boolean(current.agentPreview)" :agent-state="scoreAgentState"
          @agent-run="trackAnnotationRun" @agent-refresh="scoreAssistant?.readState()"
          @agent-stop="scoreAssistant?.stop()" @inspect-group="openAnnotations" />
        <iframe ref="editor" class="reader-engine" :class="{ 'reader-engine-background': melodyRoute }"
          src="/vhv/?scoreviewer=1&workspace=reader" :title="ui.scoreEngine" allow="autoplay" :aria-hidden="!current || melodyRoute" :tabindex="melodyRoute ? -1 : undefined" />
        <div v-if="readerPanelOpen" class="reader-divider" role="separator" tabindex="0" :aria-label="ui.resizeEditor"
          :aria-orientation="readerStacked ? 'horizontal' : 'vertical'" :aria-valuemin="readerSplitMin"
          :aria-valuemax="readerSplitMax" :aria-valuenow="readerSplit"
          @pointerdown="startReaderResize" @pointermove="resizeReader" @lostpointercapture="finishReaderResize"
          @keydown="resizeReaderWithKeyboard"></div>
        <div v-if="melodyRoute && current" class="melody-workspace">
          <MelodyPage :text="current?.text" :settings="pageSettings.melody" :position="position"
            :playing="audio.state.playing" :timeline="performance?.timeline" :recording-selected="Boolean(performance)"
            @page="melodyPage = $event" />
        </div>
        <div v-if="tabs.length" class="tab-strip" :aria-label="ui.openScores">
          <div v-for="tab in tabs" :key="tab.key" class="score-tab" :class="{ active: activeKey === tab.key }">
            <button type="button" class="tab-label" :aria-current="activeKey === tab.key ? 'true' : undefined" :title="tab.title" @click="activate(tab, melodyRoute)">
              <Music2 :size="14" /><span>{{ tab.title }}</span><span v-if="tab.dirty" class="unsaved-dot" :title="ui.unsaved"><span class="sr-only">{{ ui.unsaved }}</span></span>
            </button>
            <button class="tab-close icon-button" type="button" :title="ui.closeScore(tab.title)" :aria-label="ui.closeScore(tab.title)" @click="closeTab(tab)"><X :size="15" /></button>
          </div>
          <a class="icon-button add-tab" href="/library" :title="ui.openAnotherScore" :aria-label="ui.openAnotherScore" @click.prevent="navigate('/library')"><Plus :size="18" /></a>
        </div>
        <div v-if="!current" class="reader-empty">
          <span class="empty-icon"><BookOpen :size="33" :stroke-width="1.5" /></span>
          <h1>{{ starting ? ui.startingReader : restoringReader ? ui.reopeningScores : ui.openScore }}</h1>
        <div v-if="!starting && !restoringReader" class="empty-actions"><a class="primary" href="/library" @click.prevent="navigate('/library')"><LibraryBig :size="17" /> {{ ui.browseLibrary }}</a><button class="secondary" :disabled="!ready" type="button" @click="filePicker.click()"><FilePlus :size="17" /> {{ ui.openFile }}</button></div>
        </div>
        <Transition><output v-if="!melodyRoute && zoomIndicator !== null" class="zoom-indicator" aria-live="polite">{{ zoomIndicator }}%</output></Transition>

        <PlaybackControls v-if="current" :playing="audio.state.playing" :loading="audio.state.loading"
          :disabled="performanceLoading || (!rendered && !audio.state.loading && !audio.state.playing)"
          :recording="performance?.recording.label" :rate="rate" :position="position" :duration="duration"
          :page="melodyRoute ? melodyPage.page : page" :first-page="melodyRoute ? undefined : firstVisiblePage"
          :last-page="melodyRoute ? undefined : lastVisiblePage" :pages="melodyRoute ? melodyPage.pages : pages"
          @toggle="togglePlayback" @recordings="openRecordings" @rate="rate = $event" @seek="movePosition($event, true)">
          <button v-if="focus" class="icon-button" type="button" :title="ui.exitFullscreen" :aria-label="ui.exitFullscreen" @click="toggleFullscreen"><Minimize :size="18" /></button>
        </PlaybackControls>
        <AssistantChat v-if="reader && current && (!linkedScore || linkedScore === scoreAssistantResource)" ref="scoreAssistant" :key="scoreAssistantResource"
          :mode="scoreAssistantMode" :endpoint="scoreAssistantEndpoint" :guidance="current.title"
          :text="current.text" :revision="current.revision" :ready="ready" :dirty="current.dirty" :busy="busy"
          :dock="assistantDock" :open="assistantOpen" :expanded="assistantExpanded" :selected-thread="scoreAgentThread"
          :resource-title="current.title"
          :preview="melodyRoute ? null : current.agentPreview" :commit-suggestion="commitScoreSuggestion"
          :render-performance="(signature, thread, confirmed) => generatePerformance(signature, 'published', thread, confirmed)"
          @toggle="toggleAssistant" @expand="assistantExpanded = !assistantExpanded" @thread="handleScoreAgentState"
          @open-agent="selectAgentThread" @deleted="clearDeletedThread"
          :custom-composer="!melodyRoute && annotationChatOpen"
          @preview="previewScoreDraft" @decide="decideScoreDraft" @locate="locateScoreReference" @open-score="openOmrScore">
          <template v-if="!melodyRoute" #actions>
            <button type="button" class="text-button" :disabled="busy || !rendered || Boolean(current.agentPreview)" @click="openAnnotationChat">{{ ui.annotate }}</button>
          </template>
          <template v-if="!melodyRoute" #review-actions>
            <div ref="annotationReview"></div>
          </template>
          <template v-if="!melodyRoute" #composer>
            <div class="annotation-composer-bar">
              <strong>{{ ui.annotate }}</strong>
              <button type="button" class="text-button" @click="annotationChatOpen = false">{{ ui.backToChat }}</button>
            </div>
            <div ref="annotationComposer"></div>
          </template>
        </AssistantChat>
      </div>
    </main>

    </div>
    <div v-if="!agentRoute && assistantOpen && !assistantExpanded" class="assistant-divider" role="separator"
      tabindex="0" :aria-label="ui.resizeMuseAgent" aria-orientation="vertical" aria-valuemin="20" aria-valuemax="60"
      :aria-valuenow="Math.round(assistantWidth)" @keydown="resizeAssistantWithKeyboard"
      @pointerdown="startAssistantResize" @pointermove="resizeAssistant" @lostpointercapture="assistantDragging = false"></div>
    <div v-show="!agentRoute && assistantOpen" ref="assistantDock" class="assistant-dock"></div>
    </div>

    <VersionHistory v-if="readerRoute && current" ref="versionHistory" :key="current.key"
      :endpoint="scoreHistoryEndpoint" :title="current.title" :restore="restoreScoreVersion"
      :restore-disabled="busy || current.dirty || Boolean(current.agentPreview)"
      empty-message="Save this score to My Library to start its version history." />

    <dialog ref="recordingsDialog" class="recordings-dialog" aria-labelledby="recordings-title">
      <div class="recordings-heading">
        <h2 id="recordings-title">{{ zh ? '录音与演奏' : 'Recordings' }}</h2>
        <button class="icon-button" type="button" :aria-label="zh ? '关闭录音面板' : 'Close recordings'" @click="recordingsDialog.close()"><X :size="18" /></button>
      </div>
      <div v-if="readerRoute && current" class="recording-synthesis">
        <button type="button" class="secondary" :disabled="!rendered || busy || Boolean(current.agentPreview)"
          @click="generatePerformance(undefined, 'v1')"><AudioLines :size="17" /> {{ zh ? '使用 INSPIRE V1 合成演奏' : 'Synthesize with INSPIRE V1' }}</button>
        <p v-if="currentSynthesis.length > 1" role="status">{{ zh ? '正在合成 ' + currentSynthesis.length + ' 份演奏…' : currentSynthesis.length + ' synthesis requests in progress…' }}</p>
        <p v-else-if="currentSynthesis.length" role="status">{{ currentSynthesis[0].status }}</p>
        <p v-else-if="recordingNotice" role="status">{{ recordingNotice }}</p>
        <p v-else-if="current.writable && !current.dirty">{{ zh ? '新录音将保存到我的曲库，与这份乐谱关联。' : 'Saves a new recording with this score in My Library.' }}</p>
        <p v-else>{{ zh ? '录音与当前乐谱的个人副本将一起保存到我的曲库。' : 'Saves the recording with a private copy of the current score in My Library.' }}</p>
      </div>
      <button class="recording-choice" type="button" :aria-pressed="!performance" :disabled="performanceLoading" @click="chooseRecording(null)">
        <span>Score MIDI</span><small>{{ zh ? '从当前乐谱生成' : 'Generated from the current score' }}</small>
      </button>
      <label v-if="recordings.length" class="search-field">
        <Search :size="17" /><input v-model="recordingQuery" type="search" :placeholder="zh ? '搜索录音' : 'Search recordings'" :aria-label="zh ? '搜索录音' : 'Search recordings'" />
      </label>
      <p v-if="recordingsError" role="alert">{{ recordingsError }}</p>
      <p v-else-if="recordingsLoading" role="status">{{ zh ? '正在加载录音…' : 'Loading recordings…' }}</p>
      <p v-else-if="performanceLoading" role="status">{{ zh ? '正在加载对齐数据…' : 'Loading alignment…' }}</p>
      <p v-else-if="!recordings.length">{{ zh ? '此乐谱暂无关联演奏。' : 'No linked performances for this score.' }}</p>
      <p v-else-if="!matchingRecordings.length">{{ zh ? '没有匹配的录音。' : 'No matching recordings.' }}</p>
      <div v-if="recordingFolders.length" class="recording-tree">
        <div class="tree-toolbar">
          <span>{{ matchingRecordings.length.toLocaleString() }} {{ zh ? '份录音' : matchingRecordings.length === 1 ? 'recording' : 'recordings' }}</span>
          <button class="text-button" type="button"
            @click="expandedRecordingSources = recordingSourcesExpanded ? new Set() : new Set(visibleRecordingSources)">
            {{ recordingSourcesExpanded ? (zh ? '全部收起' : 'Collapse all') : (zh ? '全部展开' : 'Expand all') }}
          </button>
        </div>
        <TreeList :nodes="recordingFolders" :expanded="expandedRecordingSources" @toggle="toggleRecordingSource">
          <template #file="{ node: { recording } }">
            <button class="tree-row file-row recording-row" type="button" :aria-pressed="performance?.recording.id === recording.id"
              :disabled="performanceLoading" @click="chooseRecording(recording)">
              <FileMusic :size="17" />
              <span class="tree-title">
                {{ recording.label }}
                <small><template v-if="recording.createdAt">{{ recordingDate.format(new Date(recording.createdAt)) }} · </template><template v-if="recording.transcription">{{ zh ? '转录 MIDI' : 'Transcribed MIDI' }} · </template>{{ recording.alignmentKind === 'note' ? (zh ? '逐音对齐' : 'Note alignment') : recording.aligned ? (zh ? '逐拍对齐' : 'Beat alignment available') : (zh ? '仅 MIDI' : 'MIDI only') }}</small>
              </span>
            </button>
          </template>
        </TreeList>
      </div>
    </dialog>

    <dialog ref="dialog" aria-labelledby="save-score-heading">
      <form @submit.prevent="save(true)">
        <h2 id="save-score-heading">{{ zh ? '保存到我的曲库' : 'Save to My Library' }}</h2>
        <label>{{ zh ? '曲名' : 'Title' }}<input v-model.trim="metadata.title" required maxlength="250" /></label>
        <label>{{ zh ? '作曲家' : 'Composer' }}<input v-model.trim="metadata.composer" maxlength="250" /></label>
        <label>{{ zh ? '风格' : 'Style' }}<input v-model.trim="metadata.style" maxlength="250" /></label>
        <p v-if="dialogProblem" role="alert">{{ dialogProblem }}</p>
        <div class="dialog-actions"><button class="secondary" type="button" :disabled="busy" @click="dialog.close()">{{ zh ? '取消' : 'Cancel' }}</button><button class="primary" type="submit" :disabled="busy">{{ zh ? '保存乐谱' : 'Save score' }}</button></div>
      </form>
    </dialog>

    <dialog ref="tagsDialog">
      <form @submit.prevent="updateTags">
        <h2>{{ zh ? '乐谱标签' : 'Score tags' }}</h2>
        <label>{{ zh ? '标签，以逗号分隔' : 'Tags, separated by commas' }}<input v-model="tagsInput" maxlength="1000" :placeholder="zh ? '练习, 收藏' : 'Practice, Favorite'" /></label>
        <p v-if="zh">标签将写入乐谱的 <code>!!!LAB:</code> 行。</p>
        <p v-else>Tags are written to the <code>!!!LAB:</code> line in the score.</p>
        <div class="dialog-actions"><button type="button" class="secondary" @click="tagsDialog.close()">{{ zh ? '取消' : 'Cancel' }}</button><button class="primary" type="submit">{{ zh ? '应用标签' : 'Apply tags' }}</button></div>
      </form>
    </dialog>
  </div>
</template>
