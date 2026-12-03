<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { AudioLines, BookOpen, Headphones, LibraryBig, Pause, Play, Search, X } from '@lucide/vue'
import { createMelodyScene } from './melodyScene.js'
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
    ids: match?.ids, anchor: match?.anchor, playing: audio.state.playing,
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
    scene?.setScore(result)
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

function clock(seconds) {
  const value = Math.floor(seconds || 0)
  return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0')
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
    scene = createMelodyScene(stage.value, { onError: error => { sceneProblem.value = error?.message || String(error) } })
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

    <header class="melody-toolbar">
      <button class="melody-button" type="button" @click="openScorePicker"><LibraryBig :size="17" /> Choose score</button>
      <div v-if="score" class="melody-layout" role="group" aria-label="Score layout">
        <button type="button" :aria-pressed="layout === 'pages'" @click="layout = 'pages'">Original pages</button>
        <button type="button" :aria-pressed="layout === 'line'" @click="layout = 'line'">Single line</button>
      </div>
    </header>

    <div v-if="!score || !engraving || engravingScore || sceneProblem" class="melody-empty">
      <p v-if="renderProblem || sceneProblem" role="alert">{{ renderProblem || sceneProblem }}</p>
      <p v-else-if="loadingScore || engravingScore || score" role="status">Engraving score…</p>
      <template v-else>
        <AudioLines :size="39" :stroke-width="1.2" />
        <h1>Melody</h1>
        <button type="button" class="melody-button" @click="openScorePicker"><BookOpen :size="17" /> Browse Library</button>
      </template>
    </div>

    <section v-if="score" class="melody-bottom">
      <div class="melody-title">
        <h1>{{ score.title }}</h1>
        <p v-if="score.composer">{{ score.composer }}</p>
      </div>
      <p v-if="audio.state.error || performance?.warning || (performance && !performance.timeline)"
        class="melody-feedback" role="status">{{ audio.state.error || performance?.warning || 'This MIDI has no synchronization data for the score.' }}</p>
      <div class="melody-player" aria-label="Melody playback">
        <button type="button" class="melody-play" :disabled="(!engraving || aligning || engravingScore) && !audio.state.playing && !audio.state.loading"
          :aria-label="audio.state.loading ? 'Cancel audio rendering' : audio.state.playing ? 'Pause' : 'Play'" @click="togglePlayback">
          <span v-if="audio.state.loading" class="spinner"></span>
          <Pause v-else-if="audio.state.playing" :size="18" /><Play v-else :size="18" />
        </button>
        <button type="button" class="melody-button melody-recording" :disabled="!engraving || engravingScore"
          aria-label="Choose recording" @click="openRecordingPicker"><Headphones :size="16" /><span>{{ currentRecording?.label || 'Score MIDI' }}</span></button>
        <label class="melody-speed"><span class="sr-only">Playback speed</span>
          <select :value="rate" @change="emit('rate', Number($event.target.value))">
            <option v-for="speed in [...new Set([.5, .75, 1, 1.25, 1.5, 2, rate])].sort((a, b) => a - b)" :key="speed" :value="speed">{{ speed }}×</option>
          </select>
        </label>
        <label class="melody-position"><span class="sr-only">Playback position</span>
          <input type="range" :value="position / rate" :max="duration / rate || 1" min="0" step=".01" :disabled="!engraving || !duration" @input="seek(Number($event.target.value) * rate)" />
        </label>
        <output>{{ clock(position / rate) }} / {{ clock(duration / rate) }}</output>
      </div>
    </section>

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
.melody-page { flex: 1; position: relative; isolation: isolate; display: flex; flex-direction: column; min-height: 0; overflow: hidden; background: #0d111a; color: #f5f2eb; }
.melody-stage { position: absolute; z-index: -1; inset: 0; }
.melody-stage :deep(canvas) { display: block; width: 100%; height: 100%; }
.melody-engine { position: absolute; overflow: hidden; width: 1024px; height: 740px; top: 0; left: 0; border: 0; visibility: hidden; pointer-events: none; }
.melody-toolbar { display: flex; justify-content: space-between; align-items: center; gap: .65rem; margin: clamp(.7rem, 2.6vw, 2rem); }
.melody-button, .melody-layout, .melody-player { background: rgb(21 27 40 / .86); border: 1px solid #a7b4ce36; border-radius: 9px; backdrop-filter: blur(14px); }
.melody-button { min-height: 37px; padding: .42rem .67rem; display: inline-flex; align-items: center; justify-content: center; gap: .45rem; color: #edeff5; font-size: .82rem; font-weight: 620; white-space: nowrap; }
.melody-layout { display: flex; gap: .15rem; padding: .2rem; white-space: nowrap; }
.melody-layout button { background: transparent; border: 0; border-radius: 6px; padding: .42rem .61rem; color: #b9c1d2; font-size: .8rem; }
.melody-layout button[aria-pressed=true] { color: #fff; background: #334158; }
.melody-button:hover, .melody-layout button:hover { border-color: #a4b7d6; color: #fff; }
.melody-empty { position: absolute; top: 46%; left: 50%; transform: translate(-50%, -50%); display: grid; justify-items: center; gap: .85rem; text-align: center; width: min(88%, 30rem); color: #ded9d3; }
.melody-empty h1 { font-weight: 640; font-size: clamp(1.8rem, 5vw, 3rem); letter-spacing: -.035em; }
.melody-empty > svg { color: #99b5e5; }
.melody-bottom { margin-top: auto; padding: 2.5rem clamp(.65rem, 3vw, 2.65rem) clamp(.65rem, 2vw, 1.35rem); pointer-events: none; background: linear-gradient(transparent, #0a0e17db); }
.melody-title { margin-bottom: .8rem; max-width: min(90%, 60rem); }
.melody-title h1 { font-size: clamp(1.08rem, 2.25vw, 2rem); line-height: 1.18; font-weight: 660; letter-spacing: -.025em; }
.melody-title p, .melody-feedback { margin-top: .26rem; color: #bfcbdd; font-size: .82rem; }
.melody-feedback { margin-bottom: .55rem; }
.melody-player { display: flex; align-items: center; flex-wrap: wrap; gap: .65rem; width: min(58rem,100%); padding: .4rem .7rem .4rem .4rem; pointer-events: auto; }
.melody-play { flex: 0 0 38px; height: 38px; display: grid; place-items: center; border: 0; border-radius: 7px; color: #122038; background: #d0dfff; }
.melody-recording { max-width: min(18rem,36vw); min-height: 33px; }
.melody-recording svg { flex: 0 0 auto; }
.melody-recording span { overflow: hidden; text-overflow: ellipsis; }
.melody-speed select { padding: .35rem; border: 1px solid #a7b4ce36; border-radius: 6px; background: #171e2b; color: #edeff5; font-size: .8rem; }
.melody-position { flex: 1 1 8rem; min-width: 0; display: flex; }
.melody-position input { width: 100%; accent-color: #a4c6ff; cursor: pointer; }
.melody-player output { color: #c8d2e3; font-size: .75rem; white-space: nowrap; font-variant-numeric: tabular-nums; }
.recordings-dialog { color: #162337; }
@media (max-width: 500px) {
  .melody-toolbar { margin: .5rem; gap: .2rem; }
  .melody-button, .melody-layout button { padding-inline: .4rem; }
  .melody-position { order: 2; flex-basis: 100%; }
  .melody-player output { margin-left: auto; }
}
</style>
