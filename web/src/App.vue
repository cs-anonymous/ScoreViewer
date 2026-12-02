<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  BookOpen, CodeXml, FilePlus, Headphones, LibraryBig,
  Columns2, Maximize, Minimize, Music2, Pause, Play, Plus, Rows2, Save, ScanLine, Search, Settings2, Tag, X,
} from '@lucide/vue'
import LibraryPage from './LibraryPage.vue'
import OmrPage from './OmrPage.vue'
import { usePlayback } from './usePlayback'
import { performanceTimeline } from './performanceTimeline'

const editor = ref(null)
const omr = ref(null)
const filePicker = ref(null)
const dialog = ref(null)
const tagsDialog = ref(null)
const recordingsDialog = ref(null)
const scores = ref([])
const tabs = ref([])
const activeKey = ref(null)
const route = ref(location.pathname)
const loadingLibrary = ref(true)
const ready = ref(false)
let pendingScore
const starting = ref(true)
const busy = ref(false)
const focus = ref(false)
const feedback = ref('')
const problem = ref('')
const renderProblem = ref('')
const rendered = ref(false)
const page = ref(0)
const pages = ref(0)
const dialogProblem = ref('')
const metadata = ref({ title: '', composer: '', style: '' })
const tagsInput = ref('')
const soundFontName = ref('TimGM6mb')
const recordings = ref([])
const recordingsLoading = ref(false)
const recordingsError = ref('')
const recordingQuery = ref('')
const performance = ref(null)
const performanceLoading = ref(false)
const matchingRecordings = computed(() => {
  const query = recordingQuery.value.trim().toLocaleLowerCase()
  return recordings.value.filter(item => `${item.label} ${item.performer || ''} ${item.dataset || ''}`.toLocaleLowerCase().includes(query))
})
const defaults = { showSource: false, breaks: 'source', zoom: 42, rate: 1, readingMode: 'scroll', pagesPerRow: 1 }
const preferences = ref(readPreferences())
const current = computed(() => tabs.value.find(tab => tab.key === activeKey.value))
const omrRoute = computed(() => route.value === '/omr' || route.value.startsWith('/omr/'))
const omrTask = computed(() => route.value.split('/')[2] || null)
const reader = computed(() => !omrRoute.value && route.value !== '/library' && route.value !== '/settings')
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
const progress = computed(() => duration.value ? Math.min(100, 100 * position.value / duration.value) : 0)
let zoomTimer
let timeMapVersion = 0
let lastFollowTime = -Infinity
let seekingFromViewport = false
let recordingsRequest
let performanceRequest

function readPreferences() {
  try {
    return { ...defaults, ...JSON.parse(localStorage.getItem('scoreviewer-preferences') || '{}') }
  } catch {
    return { ...defaults }
  }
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
  if (ready.value && reader.value) bridge()?.setOptions?.({
    showSource: preferences.value.showSource && !focus.value,
    breaks: preferences.value.breaks, zoom: preferences.value.zoom,
    readingMode: preferences.value.readingMode, pagesPerRow: preferences.value.pagesPerRow, paper: 'light',
  })
}

async function getMidi() {
  if (performance.value) {
    const response = await fetch(recordingUrl(performance.value.recording, 'midi'))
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

function followPosition(force = false) {
  const match = performance.value?.timeline?.atPerformanceTime(position.value)
  if (performance.value && !match) return
  const milliseconds = match?.milliseconds ?? position.value * 1000
  const playbackTime = position.value * 1000
  if (!force && Math.abs(playbackTime - lastFollowTime) < 32) return
  lastFollowTime = playbackTime
  bridge()?.followTime?.(milliseconds, { force, playing: audio.state.playing, ids: match?.ids, anchor: match?.anchor })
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
watch(() => preferences.value.rate, rate => audio.setRate(Number(rate)))
watch(() => [
  preferences.value.showSource, preferences.value.breaks, preferences.value.zoom,
  preferences.value.readingMode, preferences.value.pagesPerRow,
], applyPreferences)
watch(preferences, value => localStorage.setItem('scoreviewer-preferences', JSON.stringify(value)), { deep: true })
watch(focus, applyPreferences)

function movePosition(seconds, moveScore = false) {
  position.value = Math.max(0, Math.min(duration.value, seconds))
  seekingFromViewport = true
  try {
    audio.seek(position.value)
  } finally {
    seekingFromViewport = false
  }
  if (moveScore) followPosition(true)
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
  performance.value = null
  performanceLoading.value = false
  recordingQuery.value = ''
  recordingsDialog.value?.close()
}

function recordingUrl(recording, resource) {
  return `/api/scores/${encodeURIComponent(current.value.id)}/recordings/${encodeURIComponent(recording.id)}/${resource}`
}

async function loadRecordings() {
  if (!current.value?.id) return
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

function openRecordings() {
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
  const viewer = bridge()
  try {
    const oldScoreTime = (performance.value?.timeline?.atPerformanceTime(position.value).milliseconds ?? (performance.value ? 0 : position.value * 1000)) / 1000
    let next = null
    if (recording) {
      next = { recording, timeline: null, duration: recording.duration, kind: null }
      if (recording.aligned && rendered.value && viewer) {
        const response = await fetch(recordingUrl(recording, 'alignment'), { signal: request.signal })
        if (!request.signal.aborted && response.ok) {
          const [alignment, timemap, scoreNotes] = await Promise.all([
            response.json(),
            scoreTimemap.length ? scoreTimemap : viewer.getTimemap(),
            viewer.getPerformanceScoreNotes(),
          ])
          if (request.signal.aborted) return
          try {
            const timeline = performanceTimeline(alignment, timemap, scoreNotes)
            next = { recording, timeline, duration: alignment.duration || recording.duration || timeline.duration, kind: alignment.kind }
            if (alignment.kind !== 'beat' && timeline.coverage < 0.55) {
              next.timeline = null
              next.kind = null
              next.warning = 'This score edition differs substantially from the recording. MIDI playback is available.'
            }
          } catch (error) {
            next.warning = error.message
          }
        } else if (!request.signal.aborted) {
          next.warning = 'The alignment is unavailable. The MIDI can still play.'
        }
      }
    }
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
  if (!leavingChecked && route.value !== path && omr.value?.canLeave?.() === false) return
  if (route.value !== path) history.pushState(null, '', path)
  setRoute()
}

function updateRoute() {
  if (route.value !== location.pathname && omr.value?.canLeave?.() === false) {
    history.pushState(null, '', route.value)
    return
  }
  setRoute()
}

function setRoute() {
  route.value = location.pathname
  if (!reader.value) audio.pause()
  else void nextTick(applyPreferences)
}

async function openOmrScore(id) {
  if (omr.value?.canLeave?.() === false) return
  if (!scores.value.some(score => score.id === id)) {
    try {
      scores.value.push(await api('/scores/' + encodeURIComponent(id)))
    } catch (error) {
      problem.value = error.message
      return
    }
  }
  navigate('/', true)
  await openScore(id)
}

async function api(endpoint, options) {
  const response = await fetch('/api' + endpoint, options)
  const payload = await response.json().catch(() => null)
  if (response.ok) return payload
  if (response.status === 409) throw new Error('This score changed in another session. Save a copy to keep your edits.')
  throw new Error(typeof payload?.detail === 'string' ? payload.detail : 'Score library request failed.')
}

function request(method, data) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
}

function syncText() {
  const tab = current.value
  const text = bridge()?.getText()
  if (!tab || typeof text !== 'string' || text === tab.text) return false
  tab.text = text
  tab.dirty = !tab.id || text !== tab.baseline
  return true
}

function activate(tab) {
  if (!ready.value) return
  if (current.value?.key === tab.key) {
    navigate('/')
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
  rendered.value = false
  page.value = 0
  pages.value = 0
  activeKey.value = tab.key
  navigate('/')
  try {
    const viewer = bridge()
    viewer.open(tab.text)
    const text = viewer.getText()
    if (tab.baseline === undefined) tab.baseline = text
    tab.text = text
    tab.dirty = !tab.id || text !== tab.baseline
    void loadRecordings()
  } catch (error) {
    renderProblem.value = error.message
  }
}

function addTab(score) {
  tabs.value.push({
    ...score, key: score.id || crypto.randomUUID(), baseline: undefined, dirty: !score.id,
  })
  activate(tabs.value.at(-1))
}

async function openScore(id) {
  if (!ready.value) {
    pendingScore = id
    return
  }
  const existing = tabs.value.find(tab => tab.id === id)
  if (existing) {
    activate(existing)
    return
  }
  if (busy.value) return
  busy.value = true
  problem.value = ''
  feedback.value = ''
  try {
    addTab(await api('/scores/' + encodeURIComponent(id)))
  } catch (error) {
    problem.value = error.message
  } finally {
    busy.value = false
  }
}

function closeTab(tab) {
  if (busy.value) return
  if (current.value?.key === tab.key) syncText()
  if (tab.dirty && !window.confirm('Close this score and discard its unsaved changes?')) return
  const index = tabs.value.indexOf(tab)
  const wasCurrent = activeKey.value === tab.key
  tabs.value.splice(index, 1)
  if (!wasCurrent) return
  activeKey.value = null
  if (tabs.value.length) activate(tabs.value[Math.min(index, tabs.value.length - 1)])
  else {
    clearRecordings()
    resetPlayback()
    bridge()?.open('')
    page.value = 0
    pages.value = 0
    rendered.value = false
    renderProblem.value = ''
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
    addTab({ text, title, composer, tags: tagsFrom(text, ['Humdrum']) })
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
  if (!current.value || busy.value || (!copy && dialog.value.open)) return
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
      ? await api('/scores', request('POST', { ...metadata.value, text: tab.text, source_id: tab.id }))
      : await api('/scores/' + encodeURIComponent(tab.id), request('PUT', { text: tab.text, revision: tab.revision }))
    const { text, ...summary } = saved
    const index = scores.value.findIndex(score => score.id === summary.id)
    if (index < 0) scores.value.push(summary)
    else scores.value.splice(index, 1, summary)
    Object.assign(tab, summary, { baseline: text, dirty: tab.text !== text })
    if (copy && !recordings.value.length) void loadRecordings()
    if (copy) dialog.value.close()
    feedback.value = 'Saved to your library.'
  } catch (error) {
    if (copy) dialogProblem.value = error.message
    else problem.value = error.message
  } finally {
    busy.value = false
  }
}

function editTags() {
  tagsInput.value = currentTags.value.join(', ')
  tagsDialog.value.showModal()
}

function updateTags() {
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
  preferences.value.zoom = Math.max(20, Math.min(100, value))
  zoomIndicator.value = Math.round(preferences.value.zoom)
  clearTimeout(zoomTimer)
  zoomTimer = setTimeout(() => { zoomIndicator.value = null }, 760)
}

function clock(seconds) {
  const value = Math.floor(seconds || 0)
  return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0')
}

function chooseSoundFont(event) {
  const file = event.target.files[0]
  if (!file) return
  audio.setSoundFont(file)
  soundFontName.value = file.name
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
        const id = pendingScore
        pendingScore = undefined
        void openScore(id)
      }
      break
    case 'scoreviewer:change':
      if (syncText()) {
        performanceRequest?.abort()
        performance.value = null
        performanceLoading.value = false
        resetPlayback()
      }
      break
    case 'scoreviewer:save':
      void save()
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
      }
      if (!scoreDuration.value) void loadScoreDuration()
      break
    }
    case 'scoreviewer:position':
      if (!current.value) break
      page.value = event.data.page
      pages.value = event.data.pages
      spread.value = event.data.spread || 1
      if (audio.state.playing || audio.state.loading) break
      if (Number.isFinite(event.data.milliseconds)) {
        if (performance.value && !performance.value.timeline) break
        const seconds = performance.value?.timeline?.atScoreTime(event.data.milliseconds, position.value) ?? event.data.milliseconds / 1000
        if (duration.value) movePosition(seconds)
        else position.value = Math.max(0, seconds)
      }
      break
    case 'scoreviewer:viewport':
      if (!current.value) break
      page.value = event.data.page
      pages.value = event.data.pages
      spread.value = event.data.spread || 1
      break
    case 'scoreviewer:zoom':
      showZoom(event.data.zoom)
      break
    case 'scoreviewer:error':
      if (!current.value) break
      rendered.value = false
      audio.pause()
      renderProblem.value = event.data.message
      break
  }
}

function keydown(event) {
  if ((event.ctrlKey || event.metaKey) && event.code === 'KeyS') {
    event.preventDefault()
    void save()
  } else if (event.key === 'Escape' && focus.value) {
    focus.value = false
  } else if (reader.value && event.target === document.body) {
    if (preferences.value.readingMode === 'page') {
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
  if (tabs.value.some(tab => tab.dirty)) event.preventDefault()
}

onMounted(async () => {
  addEventListener('message', receive)
  addEventListener('popstate', updateRoute)
  addEventListener('keydown', keydown)
  addEventListener('beforeunload', beforeUnload)
  audio.setRate(Number(preferences.value.rate))
  startupTimer = setTimeout(() => {
    if (!ready.value) {
      starting.value = false
      problem.value = 'The score editor could not start. Reload the page to try again.'
    }
  }, 15000)
  try { scores.value = await api('/scores') }
  catch (error) { problem.value = error.message }
  finally { loadingLibrary.value = false }
})

onBeforeUnmount(() => {
  clearTimeout(startupTimer)
  clearTimeout(zoomTimer)
  recordingsRequest?.abort()
  performanceRequest?.abort()
  removeEventListener('message', receive)
  removeEventListener('popstate', updateRoute)
  removeEventListener('keydown', keydown)
  removeEventListener('beforeunload', beforeUnload)
  audio.dispose()
})
</script>

<template>
  <div class="app" :class="{ 'focus-mode': focus && reader && current, 'reader-app': reader }">
    <header class="app-header">
      <a class="brand" href="/" @click.prevent="navigate('/')"><span class="brand-icon"><Music2 :size="19" /></span>ScoreViewer</a>
      <nav aria-label="Main navigation">
        <a href="/" :aria-current="reader ? 'page' : undefined" @click.prevent="navigate('/')"><BookOpen :size="17" /> Reader</a>
        <a href="/library" :aria-current="route === '/library' ? 'page' : undefined" @click.prevent="navigate('/library')"><LibraryBig :size="17" /> Library</a>
        <a href="/omr" :aria-current="omrRoute ? 'page' : undefined" @click.prevent="navigate('/omr')"><ScanLine :size="17" /> OMR</a>
      </nav>
      <div class="top-actions">
        <template v-if="reader && current">
          <button type="button" class="icon-button" :aria-pressed="preferences.showSource" title="Toggle source" aria-label="Toggle source" @click="preferences.showSource = !preferences.showSource"><CodeXml :size="19" /></button>
          <button type="button" class="icon-button" title="Edit tags" aria-label="Edit tags" @click="editTags"><Tag :size="18" /></button>
          <button type="button" class="icon-button" title="Reading mode" aria-label="Reading mode" @click="focus = true"><Maximize :size="17" /></button>
          <button type="button" class="icon-button reading-direction" :aria-label="preferences.readingMode === 'scroll' ? 'Horizontal paging' : 'Vertical scroll'" :title="preferences.readingMode === 'scroll' ? 'Horizontal paging' : 'Vertical scroll'" @click="preferences.readingMode = preferences.readingMode === 'scroll' ? 'page' : 'scroll'">
            <Columns2 v-if="preferences.readingMode === 'scroll'" :size="17" /><Rows2 v-else :size="17" />
          </button>
          <button type="button" class="icon-button" :title="current.writable ? 'Save' : 'Save to library'" :aria-label="current.writable ? 'Save' : 'Save to library'" :disabled="busy || (current.writable && !current.dirty)" @click="save()"><Save :size="19" /></button>
        </template>
        <a class="settings-link icon-button" href="/settings" aria-label="Settings" title="Settings" :aria-current="route === '/settings' ? 'page' : undefined" @click.prevent="navigate('/settings')"><Settings2 :size="20" /></a>
      </div>
      <input ref="filePicker" type="file" hidden accept=".krn,.kern,.hum,.thum" @change="importFile" />
    </header>

    <div v-if="problem || feedback" class="notice" :class="{ warning: problem }" :role="problem ? 'alert' : 'status'">
      <span>{{ problem || feedback }}</span>
      <button type="button" class="icon-button" aria-label="Dismiss message" @click="problem = ''; feedback = ''"><X :size="17" /></button>
    </div>

    <LibraryPage v-if="route === '/library'" :scores="scores" :tabs="tabs" :loading="loadingLibrary" @open="openScore" @import="filePicker.click()" />

    <OmrPage v-if="omrRoute" ref="omr" :task-id="omrTask" @navigate="navigate" @open-score="openOmrScore" />

    <main v-if="route === '/settings'" class="settings-page content-page">
      <div class="page-heading"><div><h1>Settings</h1><p>Preferences for reading and playback.</p></div></div>
      <section class="setting-group">
        <h2>Reader</h2>
        <label class="setting-row"><span>Show Humdrum source <small>Open the editor beside the score.</small></span><input v-model="preferences.showSource" class="switch" type="checkbox" /></label>
        <label class="setting-row"><span>Page layout <small>Use encoded page breaks when the score provides them.</small></span><select v-model="preferences.breaks"><option value="source">Original when available</option><option value="auto">Automatic</option><option value="line">System breaks</option><option value="none">Continuous</option></select></label>
        <label class="setting-row"><span>Reading direction</span><select v-model="preferences.readingMode"><option value="scroll">Vertical scroll</option><option value="page">Horizontal paging</option></select></label>
        <label class="setting-row"><span id="pages-per-row-label">Pages per row</span><select v-model.number="preferences.pagesPerRow" aria-labelledby="pages-per-row-label"><option v-for="count in 4" :key="count" :value="count">{{ count }}</option></select></label>
      </section>
      <section class="setting-group">
        <h2>Playback</h2>
        <label class="setting-row"><span>Speed</span><select v-model.number="preferences.rate"><option :value="0.5">0.5×</option><option :value="0.75">0.75×</option><option :value="1">1×</option><option :value="1.25">1.25×</option><option :value="1.5">1.5×</option><option :value="2">2×</option></select></label>
        <div class="setting-row"><span>SoundFont <small>{{ soundFontName }}</small></span><span class="inline-control"><label class="secondary file-button">Choose .sf2 / .sf3<input type="file" accept=".sf2,.sf3" @change="chooseSoundFont" /></label><button v-if="soundFontName !== 'TimGM6mb'" class="text-button" type="button" @click="audio.setSoundFont(); soundFontName = 'TimGM6mb'">Use default</button></span></div>
      </section>
    </main>

    <main v-show="reader" class="reader">
      <div v-if="tabs.length" class="tab-strip" aria-label="Open scores">
        <div v-for="tab in tabs" :key="tab.key" class="score-tab" :class="{ active: activeKey === tab.key }">
          <button type="button" class="tab-label" :aria-current="activeKey === tab.key ? 'true' : undefined" :title="tab.title" @click="activate(tab)">
            <Music2 :size="14" /><span>{{ tab.title }}</span><span v-if="tab.dirty" class="unsaved-dot" title="Unsaved changes"><span class="sr-only">Unsaved changes</span></span>
          </button>
          <button class="tab-close icon-button" type="button" :aria-label="'Close ' + tab.title" @click="closeTab(tab)"><X :size="15" /></button>
        </div>
        <a class="icon-button add-tab" href="/library" title="Open a score" aria-label="Open another score" @click.prevent="navigate('/library')"><Plus :size="18" /></a>
      </div>

      <div v-if="current && (renderProblem || audio.state.error)" class="notice warning" role="alert">
        <span>{{ renderProblem || audio.state.error }}</span>
        <button v-if="renderProblem && !preferences.showSource" class="text-button" type="button" @click="focus = false; preferences.showSource = true">Open source</button>
      </div>

      <div class="score-stage" :class="{ 'empty-stage': !current }">
        <iframe ref="editor" src="/vhv/?scoreviewer=1" title="Humdrum score editor" allow="autoplay" :aria-hidden="!current" />
        <div v-if="!current" class="reader-empty">
          <span class="empty-icon"><BookOpen :size="33" :stroke-width="1.5" /></span>
          <h1>{{ starting ? 'Starting the reader…' : 'Open a score' }}</h1>
          <div v-if="!starting" class="empty-actions"><a class="primary" href="/library" @click.prevent="navigate('/library')"><LibraryBig :size="17" /> Browse library</a><button class="secondary" :disabled="!ready" type="button" @click="filePicker.click()"><FilePlus :size="17" /> Open file</button></div>
        </div>
        <Transition><output v-if="zoomIndicator !== null" class="zoom-indicator" aria-live="polite">{{ zoomIndicator }}%</output></Transition>

        <div v-if="current" class="reader-controls">
          <div class="transport" aria-label="Playback controls">
            <button type="button" class="play-button" :disabled="performanceLoading || (!rendered && !audio.state.loading && !audio.state.playing)" :title="audio.state.loading ? 'Cancel rendering' : audio.state.playing ? 'Pause' : 'Play'" :aria-label="audio.state.loading ? 'Cancel audio rendering' : audio.state.playing ? 'Pause' : 'Play'" @click="togglePlayback">
              <span v-if="audio.state.loading" class="spinner"></span><Pause v-else-if="audio.state.playing" :size="18" /><Play v-else :size="18" />
            </button>
            <label class="floating-speed">
              <span class="sr-only">Playback speed</span>
              <input v-model.number="preferences.rate" type="range" min="0.5" max="2" step="0.05" />
              <output>{{ Number(preferences.rate).toFixed(2).replace(/0$/, '').replace(/\.$/, '') }}×</output>
            </label>
            <button type="button" class="icon-button recording-button" :class="{ 'has-recording': performance }" :title="performance?.recording.label || 'Score MIDI'" aria-label="Choose recording" @click="openRecordings">
              <Headphones :size="17" />
            </button>
            <button v-if="focus" class="icon-button" type="button" title="Exit reading mode" aria-label="Exit reading mode" @click="focus = false"><Minimize :size="18" /></button>
          </div>
        </div>

        <div v-if="current" class="edge-timeline" :style="{ '--progress': progress + '%' }">
          <div class="timeline-labels">
            <output class="time-display" aria-label="Playback time">{{ clock(position / preferences.rate) }} / {{ clock(duration / preferences.rate) }}</output>
            <output class="page-display" aria-label="Visible pages">{{ firstVisiblePage }}<template v-if="lastVisiblePage > firstVisiblePage">–{{ lastVisiblePage }}</template> / {{ pages }}</output>
          </div>
          <input
            type="range" aria-label="Playback position" :aria-valuetext="clock(position / preferences.rate) + ' of ' + clock(duration / preferences.rate) + ', page ' + page + ' of ' + pages"
            :value="position / preferences.rate" :max="duration / preferences.rate || 1" step="0.01" :disabled="!duration"
            @input="movePosition(Number($event.target.value) * preferences.rate, true)"
          />
        </div>
      </div>
    </main>

    <dialog ref="recordingsDialog" class="recordings-dialog" aria-label="Choose recording">
      <div class="recordings-heading">
        <h2>Recordings</h2>
        <button class="icon-button" type="button" aria-label="Close recordings" @click="recordingsDialog.close()"><X :size="18" /></button>
      </div>
      <button class="recording-choice" type="button" :aria-pressed="!performance" :disabled="performanceLoading" @click="chooseRecording(null)">
        <span>Score MIDI</span><small>Generated from the current score</small>
      </button>
      <label v-if="recordings.length" class="search-field">
        <Search :size="17" /><input v-model="recordingQuery" type="search" placeholder="Search recordings" aria-label="Search recordings" />
      </label>
      <p v-if="recordingsError" role="alert">{{ recordingsError }}</p>
      <p v-else-if="recordingsLoading" role="status">Loading recordings…</p>
      <p v-else-if="performanceLoading" role="status">Loading alignment…</p>
      <p v-else-if="!recordings.length">No linked performances for this score.</p>
      <p v-else-if="!matchingRecordings.length">No matching recordings.</p>
      <ul v-if="matchingRecordings.length" class="recording-list">
        <li v-for="recording in matchingRecordings" :key="recording.id">
          <button class="recording-choice" type="button" :aria-pressed="performance?.recording.id === recording.id" :disabled="performanceLoading" @click="chooseRecording(recording)">
            <span>{{ recording.label }}</span><small>{{ recording.source || recording.dataset }}<template v-if="recording.transcription"> · Transcribed MIDI</template> · {{ recording.alignmentKind === 'note' ? 'Note alignment' : recording.aligned ? 'Beat alignment available' : 'MIDI only' }}</small>
          </button>
        </li>
      </ul>
    </dialog>

    <dialog ref="dialog">
      <form @submit.prevent="save(true)">
        <h2>Save to library</h2>
        <label>Title<input v-model.trim="metadata.title" required maxlength="250" /></label>
        <label>Composer<input v-model.trim="metadata.composer" maxlength="250" /></label>
        <label>Style<input v-model.trim="metadata.style" maxlength="250" /></label>
        <p v-if="dialogProblem" role="alert">{{ dialogProblem }}</p>
        <div class="dialog-actions"><button class="secondary" type="button" :disabled="busy" @click="dialog.close()">Cancel</button><button class="primary" type="submit" :disabled="busy">Save score</button></div>
      </form>
    </dialog>

    <dialog ref="tagsDialog">
      <form @submit.prevent="updateTags">
        <h2>Score tags</h2>
        <label>Tags, separated by commas<input v-model="tagsInput" maxlength="1000" placeholder="Practice, Favorite" /></label>
        <p>Tags are written to the <code>!!!LAB:</code> line in the score.</p>
        <div class="dialog-actions"><button type="button" class="secondary" @click="tagsDialog.close()">Cancel</button><button class="primary" type="submit">Apply tags</button></div>
      </form>
    </dialog>
  </div>
</template>
