<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { BookOpen, LibraryBig, Search, Settings2, X } from '@lucide/vue'
import PlaybackControls from './PlaybackControls.vue'
import { createMelodyScene } from './melodyScene.js'
import {
  CAMERA_ELEVATION, CAMERA_FIELD_OF_VIEW, CAMERA_PRESETS, DEFAULT_CAMERA_VIEW,
  LIGHT_BRIGHTNESS, LIGHT_TEMPERATURE, SCORE_TILT,
} from './melodyView.js'
import { loadRecording, recordingUrl } from './recordingPlayback.js'
import { usePlayback } from './usePlayback.js'

const props = defineProps({
  scoreId: String, scores: { type: Array, required: true }, loadingLibrary: Boolean,
  soundFont: Object, rate: { type: Number, default: 1 },
})
const emit = defineEmits(['navigate', 'rate'])

const editor = ref(null)
const stage = ref(null)
const scorePicker = ref(null)
const recordingPicker = ref(null)
const score = shallowRef(null)
const engraving = shallowRef(null)
const layout = ref(localStorage.getItem('scoreviewer-melody-layout') === 'line' ? 'line' : 'pages')
const page = ref(1)
const viewControls = [
  { key: 'elevation', label: 'View angle', range: CAMERA_ELEVATION, unit: '°', step: 1 },
  { key: 'fieldOfView', label: 'Field of view', range: CAMERA_FIELD_OF_VIEW, unit: '°', step: 1 },
  { key: 'scoreTilt', label: 'Score tilt', range: SCORE_TILT, unit: '°', step: 1 },
  { key: 'lightBrightness', label: 'Brightness', range: LIGHT_BRIGHTNESS, unit: '%', step: 1 },
  { key: 'lightTemperature', label: 'Color temperature', range: LIGHT_TEMPERATURE, unit: ' K', step: 100 },
]
const view = ref(readView())
const position = ref(0)
const renderProblem = ref('')
const sceneProblem = ref('')
const recordingProblem = ref('')
const loadingScore = ref(false)
const engravingScore = ref(false)
const scoreDuration = ref(0)
const loadingRecordings = ref(false)
const aligning = ref(false)
const recordings = shallowRef([])
const performance = shallowRef(null)
const scoreQuery = ref('')
const recordingQuery = ref('')
let scene
let requestingScore
let requestingPerformance
let engravingVersion = 0
let scoreTimemap = []
let viewerReady = false
let viewerTimer
let viewerTimedOut = false

const currentRecording = computed(() => performance.value?.recording ?? null)
const duration = computed(() => performance.value?.duration
  || (performance.value ? audio.state.duration : scoreDuration.value)
  || audio.state.duration)
const scoreMatches = computed(() => {
  const terms = scoreQuery.value.trim().toLocaleLowerCase().split(/\s+/)
  return props.scores.filter(item => {
    const text = [item.title, item.composer, item.style, ...item.tags].join(' ').toLocaleLowerCase()
    return terms.every(term => text.includes(term))
  })
})
const recordingMatches = computed(() => {
  const query = recordingQuery.value.trim().toLocaleLowerCase()
  return recordings.value.filter(item => [item.label, item.performer, item.dataset].join(' ').toLocaleLowerCase().includes(query))
})

function readView() {
  const settings = { ...DEFAULT_CAMERA_VIEW }
  try {
    const saved = JSON.parse(localStorage.getItem('scoreviewer-melody-view'))
    for (const { key, range } of viewControls) {
      const value = saved?.[key]
      if (Number.isFinite(value)) settings[key] = Math.min(range.max, Math.max(range.min, value))
    }
    if (saved?.backgroundLight === 'overhead') settings.backgroundLight = 'overhead'
  } catch {
    // Use the original defaults if the stored settings are malformed.
  }
  return settings
}

function setView(options) {
  view.value = { ...view.value, ...options }
  scene?.setView(view.value)
  localStorage.setItem('scoreviewer-melody-view', JSON.stringify(view.value))
}

function viewer() {
  return editor.value?.contentWindow?.ScoreViewer
}

async function read(url, signal) {
  const response = await fetch(url, { signal })
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new Error(typeof payload?.detail === 'string' ? payload.detail : 'Could not load this score.')
  }
  return response
}

function follow(immediate = false) {
  if (!engraving.value) return
  const match = performance.value?.timeline?.atPerformanceTime(position.value)
  if (performance.value && !match) return
  scene?.setPosition({
    milliseconds: match?.milliseconds ?? position.value * 1000,
    seconds: position.value, ids: match?.ids, anchor: match?.anchor, playing: audio.state.playing,
  }, immediate)
}

const audio = usePlayback({
  async getMidi() {
    if (currentRecording.value) {
      return (await read(recordingUrl(score.value.id, currentRecording.value, 'midi'))).arrayBuffer()
    }
    return viewer().getMidi()
  },
  getStartTime: () => position.value,
  onTime(seconds, playing) {
    if (playing) position.value = seconds
    follow()
  },
})

watch(() => props.rate, rate => audio.setRate(rate), { immediate: true })
watch(() => props.soundFont, file => audio.setSoundFont(file), { immediate: true })

async function engrave() {
  const bridge = viewer()
  const current = score.value
  if (!current || !viewerReady || !bridge) return
  requestingPerformance?.abort()
  const request = new AbortController()
  requestingPerformance = request
  aligning.value = false
  const version = ++engravingVersion
  engravingScore.value = true
  renderProblem.value = ''
  try {
    const mode = layout.value
    const result = await bridge.getMelodyScore(current.text, mode)
    if (version !== engravingVersion) return
    scoreTimemap = result.timemap
    scoreDuration.value = (scoreTimemap.at(-1)?.tstamp || 0) / 1000
    if (currentRecording.value) {
      const next = await loadRecording(currentRecording.value, current.id, bridge, scoreTimemap, request.signal)
      if (version !== engravingVersion) return
      performance.value = next
    }
    page.value = 1
    sceneProblem.value = ''
    scene?.setScore(result)
    const timeline = performance.value?.timeline
    if (timeline) scene?.setPerformance(timeline.notes, timeline.atScoreTime)
    engraving.value = result
    follow(true)
  } catch (error) {
    if (version === engravingVersion) {
      engraving.value = null
      audio.pause()
      renderProblem.value = error.message
    }
  } finally {
    if (version === engravingVersion) engravingScore.value = false
  }
}

watch(layout, mode => {
  localStorage.setItem('scoreviewer-melody-layout', mode)
  void engrave()
})

async function loadScore(id) {
  requestingScore?.abort()
  requestingPerformance?.abort()
  const request = new AbortController()
  requestingScore = request
  engravingVersion++
  audio.reset()
  scene?.setScore(null)
  page.value = 1
  score.value = null
  engraving.value = null
  scoreTimemap = []
  scoreDuration.value = 0
  position.value = 0
  recordings.value = []
  performance.value = null
  renderProblem.value = !viewerReady && viewerTimedOut && id ? 'The engraving engine could not start. Reload to try again.' : ''
  recordingProblem.value = ''
  aligning.value = false
  engravingScore.value = false
  loadingScore.value = false
  loadingRecordings.value = false
  if (!id) return
  const url = '/api/scores/' + encodeURIComponent(id)
  loadingScore.value = true
  loadingRecordings.value = true
  read(url + '/recordings', request.signal).then(response => response.json()).then(items => {
    if (!request.signal.aborted) recordings.value = items
  }).catch(error => {
    if (!request.signal.aborted) recordingProblem.value = error.message
  }).finally(() => {
    if (!request.signal.aborted) loadingRecordings.value = false
  })
  try {
    const result = await (await read(url, request.signal)).json()
    if (request.signal.aborted) return
    score.value = result
    await engrave()
  } catch (error) {
    if (!request.signal.aborted) renderProblem.value = error.message
  } finally {
    if (!request.signal.aborted) loadingScore.value = false
  }
}

watch(() => props.scoreId, loadScore, { immediate: true })

function setupViewer() {
  if (viewerReady || !viewer()?.getMelodyScore) return
  viewerReady = true
  clearTimeout(viewerTimer)
  void engrave()
}

function receive(event) {
  if (event.origin !== location.origin || event.source !== editor.value?.contentWindow) return
  if (event.data?.type === 'scoreviewer:ready') setupViewer()
}

async function chooseRecording(recording) {
  if (currentRecording.value?.id === recording?.id) {
    recordingPicker.value.close()
    return
  }
  requestingPerformance?.abort()
  const request = new AbortController()
  requestingPerformance = request
  aligning.value = true
  recordingProblem.value = ''
  try {
    const next = await loadRecording(recording, score.value.id, viewer(), scoreTimemap, request.signal)
    if (request.signal.aborted) return
    const reference = performance.value?.timeline?.atPerformanceTime(position.value).milliseconds
      ?? (performance.value ? 0 : position.value * 1000)
    const wasPlaying = audio.state.playing
    audio.reset()
    performance.value = next
    scene?.setPerformance(next?.timeline?.notes, next?.timeline?.atScoreTime)
    position.value = Math.min(duration.value, next ? next.timeline?.atScoreTime(reference) ?? 0 : reference / 1000)
    follow(true)
    recordingPicker.value.close()
    if (wasPlaying) void audio.play()
  } catch (error) {
    if (!request.signal.aborted) recordingProblem.value = error.message
  } finally {
    if (!request.signal.aborted) aligning.value = false
  }
}

function seek(seconds) {
  position.value = Math.max(0, Math.min(duration.value, seconds))
  audio.seek(position.value)
  follow(true)
}

function togglePlayback() {
  if (audio.state.playing || audio.state.loading) {
    audio.pause()
    return
  }
  if (!engraving.value || engravingScore.value || aligning.value) return
  if (duration.value && position.value >= duration.value - .02) seek(0)
  void audio.play()
}

function openScorePicker() {
  scoreQuery.value = ''
  scorePicker.value.showModal()
}

function pickScore(item) {
  scorePicker.value.close()
  emit('navigate', '/melody/' + item.id)
}

function openRecordingPicker() {
  recordingQuery.value = ''
  recordingPicker.value.showModal()
}

onMounted(() => {
  window.addEventListener('message', receive)
  viewerTimer = setTimeout(() => {
    viewerTimedOut = true
    if (props.scoreId && !viewerReady) renderProblem.value = 'The engraving engine could not start. Reload to try again.'
  }, 15000)
  try {
    scene = createMelodyScene(stage.value, {
      onError: error => { sceneProblem.value = error?.message || String(error) },
      onPageChange: number => { page.value = number },
    })
    scene.setView(view.value)
  } catch (error) {
    sceneProblem.value = error.message
  }
  setupViewer()
})

onBeforeUnmount(() => {
  window.removeEventListener('message', receive)
  clearTimeout(viewerTimer)
  requestingScore?.abort()
  requestingPerformance?.abort()
  engravingVersion++
  audio.dispose()
  scene?.dispose()
})
</script>

<template>
  <main class="melody-page">
    <div class="melody-stage" ref="stage" aria-label="3D score visualization"></div>
    <iframe ref="editor" class="melody-engine" src="/vhv/?scoreviewer=1&workspace=melody"
      title="Melody engraving engine" tabindex="-1" aria-hidden="true" @load="setupViewer" />

    <Teleport to="#melody-actions">
      <button class="icon-button" type="button" :title="score?.title || 'Choose score'" aria-label="Choose score"
        @click="openScorePicker"><LibraryBig :size="19" /></button>
      <button class="icon-button" type="button" title="Melody settings" aria-label="Melody settings"
        popovertarget="melody-settings"><Settings2 :size="20" /></button>
    </Teleport>

    <section id="melody-settings" class="melody-settings" popover aria-labelledby="melody-settings-title">
      <header class="recordings-heading">
        <h2 id="melody-settings-title">Melody settings</h2>
        <button class="icon-button" type="button" aria-label="Close Melody settings"
          popovertarget="melody-settings" popovertargetaction="hide"><X :size="18" /></button>
      </header>
      <div class="melody-options" role="group" aria-label="Score layout">
        <button type="button" :aria-pressed="layout === 'pages'" @click="layout = 'pages'">Original pages</button>
        <button type="button" :aria-pressed="layout === 'line'" @click="layout = 'line'">Single line</button>
      </div>
      <div class="melody-options" role="group" aria-label="Camera presets">
        <button v-for="preset in CAMERA_PRESETS" :key="preset.label" type="button"
          :aria-pressed="Object.entries(preset.view).every(([key, value]) => view[key] === value)"
          @click="setView(preset.view)">{{ preset.label }}</button>
      </div>
      <div v-for="{ key, label, range, unit, step } in viewControls" :key="key" class="melody-setting">
        <label :for="'melody-' + key">{{ label }}</label>
        <output :for="'melody-' + key">{{ view[key] }}{{ unit }}</output>
        <input :id="'melody-' + key" type="range" :min="range.min" :max="range.max" :step="step" :value="view[key]"
          @input="setView({ [key]: $event.target.valueAsNumber })" />
      </div>
      <label class="melody-light">
        Background light
        <select :value="view.backgroundLight" @change="setView({ backgroundLight: $event.target.value })">
          <option value="overhead">Overhead directional light</option>
          <option value="camera">Focus point light</option>
        </select>
      </label>
      <footer class="melody-settings-footer">
        <button class="text-button" type="button" @click="setView(DEFAULT_CAMERA_VIEW)">Reset view</button>
        <a class="text-button" href="/settings" @click.prevent="emit('navigate', '/settings')">App settings</a>
      </footer>
    </section>

    <div v-if="!score || !engraving || engravingScore || sceneProblem" class="melody-empty">
      <p v-if="renderProblem || sceneProblem" role="alert">{{ renderProblem || sceneProblem }}</p>
      <p v-else-if="loadingScore || engravingScore || score" role="status">Engraving score…</p>
      <button v-else type="button" class="secondary" @click="openScorePicker"><BookOpen :size="17" /> Browse Library</button>
    </div>

    <p v-if="score && (audio.state.error || performance?.warning || (performance && !performance.timeline))"
      class="melody-feedback" role="status">{{ audio.state.error || performance?.warning || 'This MIDI has no synchronization data for the score.' }}</p>
    <PlaybackControls v-if="score" :playing="audio.state.playing" :loading="audio.state.loading"
      :disabled="(!engraving || aligning || engravingScore) && !audio.state.playing && !audio.state.loading"
      :recordings-disabled="!engraving || engravingScore" :recording="currentRecording?.label"
      :rate="rate" :position="position" :duration="duration" :page="page"
      :pages="engraving?.mode === 'pages' ? engraving.pageCount : 0"
      @toggle="togglePlayback" @recordings="openRecordingPicker" @rate="emit('rate', $event)" @seek="seek" />

    <dialog ref="scorePicker" class="recordings-dialog" aria-label="Choose a Library score">
      <div class="recordings-heading"><h2>Choose a Library score</h2><button type="button" class="icon-button" aria-label="Close score picker" @click="scorePicker.close()"><X :size="18" /></button></div>
      <label class="search-field"><Search :size="17" /><input v-model="scoreQuery" type="search" placeholder="Search title or composer" aria-label="Search Library scores" autofocus /></label>
      <p v-if="loadingLibrary" role="status">Loading Library…</p>
      <p v-else-if="!scoreMatches.length">No matching scores.</p>
      <p v-else-if="scoreMatches.length > 100">{{ scoreMatches.length.toLocaleString() }} scores. Search to narrow the results.</p>
      <ul class="recording-list">
        <li v-for="item in scoreMatches.slice(0, 100)" :key="item.id">
          <button class="recording-choice" type="button" :aria-pressed="item.id === scoreId" @click="pickScore(item)">
            <span>{{ item.title }}</span><small>{{ [item.composer, item.style, item.collection === 'my' ? 'My scores' : item.format === 'transcoda' ? 'Transcoda' : ''].filter(Boolean).join(' · ') }}</small>
          </button>
        </li>
      </ul>
    </dialog>

    <dialog ref="recordingPicker" class="recordings-dialog" aria-label="Choose recording">
      <div class="recordings-heading"><h2>Recordings</h2><button type="button" class="icon-button" aria-label="Close recordings" @click="recordingPicker.close()"><X :size="18" /></button></div>
      <button class="recording-choice" type="button" :aria-pressed="!currentRecording" :disabled="aligning" @click="chooseRecording(null)">Score MIDI</button>
      <label v-if="recordings.length" class="search-field"><Search :size="17" /><input v-model="recordingQuery" type="search" placeholder="Search recordings" aria-label="Search recordings" autofocus /></label>
      <p v-if="recordingProblem" role="alert">{{ recordingProblem }}</p>
      <p v-else-if="loadingRecordings || aligning" role="status">{{ aligning ? 'Aligning recording…' : 'Loading recordings…' }}</p>
      <p v-else-if="!recordings.length">No linked performances for this score.</p>
      <p v-else-if="!recordingMatches.length">No matching recordings.</p>
      <ul class="recording-list">
        <li v-for="item in recordingMatches" :key="item.id">
          <button class="recording-choice" type="button" :aria-pressed="currentRecording?.id === item.id" :disabled="aligning" @click="chooseRecording(item)">
            <span>{{ item.label }}</span><small>{{ item.source || item.dataset }} · {{ item.alignmentKind === 'note' ? 'Note alignment' : item.aligned ? 'Beat alignment available' : 'MIDI only' }}</small>
          </button>
        </li>
      </ul>
    </dialog>
  </main>
</template>

<style scoped>
.melody-page { flex: 1; position: relative; isolation: isolate; min-height: 0; overflow: hidden; background: #000; }
.melody-stage { position: absolute; z-index: -1; inset: 0; }
.melody-stage :deep(canvas) { display: block; width: 100%; height: 100%; }
.melody-engine { position: absolute; overflow: hidden; width: 1024px; height: 740px; top: 0; left: 0; border: 0; visibility: hidden; pointer-events: none; }
.melody-settings { inset: max(55px, env(safe-area-inset-top)) clamp(.5rem, 3vw, 2.6rem) auto auto; margin: 0; width: min(21rem, calc(100% - 1rem)); max-height: calc(100dvh - 64px); overflow: auto; padding: .8rem 1rem; color: #162337; background: #fff; border: 1px solid var(--line); border-radius: 12px; box-shadow: 0 8px 28px #0e1c3940; }
.melody-settings h2 { font-size: 1rem; }
.melody-options { display: flex; gap: .18rem; margin: .45rem 0 .62rem; padding: .15rem; background: #eff3f8; border-radius: 8px; }
.melody-options button { flex: 1; padding: .45rem .25rem; border: 0; border-radius: 6px; background: transparent; color: var(--muted); font-size: .8rem; white-space: nowrap; }
.melody-options button[aria-pressed=true] { color: var(--brand); background: #fff; box-shadow: 0 1px 4px #122b4a25; }
.melody-setting { display: grid; grid-template-columns: 1fr auto; gap: .18rem .45rem; margin-block: .55rem; font-size: .82rem; }
.melody-setting input { grid-column: 1 / -1; width: 100%; margin: 0; }
.melody-setting output { color: var(--muted); font-variant-numeric: tabular-nums; }
.melody-light { display: grid; gap: .3rem; margin-top: .65rem; font-size: .82rem; }
.melody-light select { width: 100%; padding: .32rem; color: inherit; background: #fff; border: 1px solid var(--line); border-radius: 6px; }
.melody-settings-footer { display: flex; justify-content: space-between; margin-top: .45rem; }
.melody-empty { position: absolute; top: 46%; left: 50%; transform: translate(-50%, -50%); display: grid; justify-items: center; gap: .85rem; text-align: center; width: min(88%, 30rem); color: #ded9d3; }
.melody-feedback { position: absolute; bottom: 70px; left: 50%; transform: translateX(-50%); max-width: calc(100% - 1rem); padding: .36rem .65rem; border-radius: 8px; color: #fff; background: #222; font-size: .8rem; text-align: center; }
</style>
