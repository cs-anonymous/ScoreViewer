<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { X } from '@lucide/vue'
import { createMelodyScene } from './melodyScene.js'
import {
  CAMERA_ELEVATION, CAMERA_FIELD_OF_VIEW, CAMERA_PRESETS, DEFAULT_CAMERA_VIEW,
  LIGHT_BRIGHTNESS, LIGHT_TEMPERATURE, SCORE_TILT,
} from './melodyView.js'

const props = defineProps({
  text: { type: String, default: '' },
  settings: { type: Object, default: () => ({}) },
  active: { type: Boolean, default: true },
  position: { type: Number, default: 0 },
  playing: Boolean,
  timeline: Object,
  recordingSelected: Boolean,
})
const emit = defineEmits(['settings', 'page'])

const editor = ref(null)
const stage = ref(null)
const settingsDialog = ref(null)
const renderProblem = ref('')
const sceneProblem = ref('')
const loading = ref(false)
const viewControls = [
  { key: 'elevation', label: 'View angle', range: CAMERA_ELEVATION, unit: '°', step: 1 },
  { key: 'fieldOfView', label: 'Field of view', range: CAMERA_FIELD_OF_VIEW, unit: '°', step: 1 },
  { key: 'scoreTilt', label: 'Score tilt', range: SCORE_TILT, unit: '°', step: 1 },
  { key: 'lightBrightness', label: 'Brightness', range: LIGHT_BRIGHTNESS, unit: '%', step: 1 },
  { key: 'lightTemperature', label: 'Color temperature', range: LIGHT_TEMPERATURE, unit: ' K', step: 100 },
]
const layout = computed(() => props.settings.layout === 'line' ? 'line' : 'pages')
const view = computed(() => {
  const result = { ...DEFAULT_CAMERA_VIEW }
  for (const { key, range } of viewControls) {
    const value = props.settings[key]
    if (Number.isFinite(value)) result[key] = Math.min(range.max, Math.max(range.min, value))
  }
  if (props.settings.backgroundLight === 'overhead') result.backgroundLight = 'overhead'
  return result
})

let scene
let engraving
let engravingVersion = 0
let viewerReady = false
let viewerTimer

function updateSettings(options) {
  emit('settings', { ...props.settings, ...view.value, layout: layout.value, ...options })
}

function openSettings() {
  if (settingsDialog.value && !settingsDialog.value.open) settingsDialog.value.showModal()
}

defineExpose({ openSettings })

function viewer() {
  return editor.value?.contentWindow?.ScoreViewer
}

function follow(immediate = false) {
  if (!engraving) return
  const match = props.timeline?.atPerformanceTime(props.position)
  const stationary = props.recordingSelected && !match
  const seconds = stationary ? 0 : props.position
  scene?.setPosition({
    milliseconds: match?.milliseconds ?? seconds * 1000,
    seconds,
    ids: match?.ids,
    anchor: match?.anchor,
    playing: props.playing && !stationary,
  }, immediate)
}

function applyTimeline() {
  scene?.setPerformance(props.timeline?.notes, props.timeline?.atScoreTime)
  follow(true)
}

async function engrave() {
  const version = ++engravingVersion
  engraving = null
  renderProblem.value = ''
  loading.value = Boolean(props.text && props.active)
  emit('page', { page: 0, pages: 0 })
  scene?.setScore(null)
  if (!loading.value || !viewerReady || !scene) return

  try {
    const mode = layout.value
    const result = await viewer().getMelodyScore(props.text, mode)
    if (version !== engravingVersion) return
    engraving = result
    sceneProblem.value = ''
    scene.setScore(result)
    applyTimeline()
  } catch (error) {
    if (version === engravingVersion) renderProblem.value = error.message
  } finally {
    if (version === engravingVersion) loading.value = false
  }
}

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

watch(view, settings => scene?.setView(settings))
watch([() => props.active, () => props.text, layout], () => void engrave())
watch([() => props.timeline, () => props.recordingSelected], applyTimeline)
watch([() => props.position, () => props.playing], ([position, playing], [before]) => {
  follow(Math.abs(position - before) > .8 || (!playing && position !== before))
})

onMounted(() => {
  window.addEventListener('message', receive)
  try {
    scene = createMelodyScene(stage.value, {
      onError: error => { sceneProblem.value = error?.message || String(error) },
      onPageChange: page => {
        if (engraving) emit('page', { page, pages: engraving.mode === 'pages' ? engraving.pageCount : 0 })
      },
    })
    scene.setView(view.value)
  } catch (error) {
    sceneProblem.value = error.message
  }
  loading.value = Boolean(props.text && props.active)
  viewerTimer = setTimeout(() => {
    if (props.text && !viewerReady) renderProblem.value = 'The engraving engine could not start. Reload to try again.'
  }, 15000)
  setupViewer()
})

onBeforeUnmount(() => {
  window.removeEventListener('message', receive)
  clearTimeout(viewerTimer)
  engravingVersion++
  scene?.dispose()
})
</script>

<template>
  <div class="melody-page">
    <div class="melody-stage" ref="stage" aria-label="3D score visualization"></div>
    <iframe ref="editor" class="melody-engine" src="/vhv/?scoreviewer=1&workspace=melody"
      title="Melody engraving engine" tabindex="-1" aria-hidden="true" @load="setupViewer" />

    <div v-if="renderProblem || sceneProblem || loading" class="melody-status">
      <p v-if="renderProblem || sceneProblem" role="alert">{{ renderProblem || sceneProblem }}</p>
      <p v-else role="status">Engraving score…</p>
    </div>

    <dialog ref="settingsDialog" class="melody-settings" aria-labelledby="melody-settings-title">
      <header class="recordings-heading">
        <h2 id="melody-settings-title">Melody settings</h2>
        <button class="icon-button" type="button" aria-label="Close Melody settings" @click="settingsDialog.close()"><X :size="18" /></button>
      </header>
      <div class="melody-options" role="group" aria-label="Score layout">
        <button type="button" :aria-pressed="layout === 'pages'" @click="updateSettings({ layout: 'pages' })">Original pages</button>
        <button type="button" :aria-pressed="layout === 'line'" @click="updateSettings({ layout: 'line' })">Single line</button>
      </div>
      <div class="melody-options" role="group" aria-label="Camera presets">
        <button v-for="preset in CAMERA_PRESETS" :key="preset.label" type="button"
          :aria-pressed="Object.entries(preset.view).every(([key, value]) => view[key] === value)"
          @click="updateSettings(preset.view)">{{ preset.label }}</button>
      </div>
      <div v-for="{ key, label, range, unit, step } in viewControls" :key="key" class="melody-setting">
        <label :for="'melody-' + key">{{ label }}</label>
        <output :for="'melody-' + key">{{ view[key] }}{{ unit }}</output>
        <input :id="'melody-' + key" type="range" :min="range.min" :max="range.max" :step="step" :value="view[key]"
          @input="updateSettings({ [key]: $event.target.valueAsNumber })" />
      </div>
      <label class="melody-light">
        Background light
        <select :value="view.backgroundLight" @change="updateSettings({ backgroundLight: $event.target.value })">
          <option value="overhead">Overhead directional light</option>
          <option value="camera">Focus point light</option>
        </select>
      </label>
      <footer class="melody-settings-footer">
        <button class="text-button" type="button" @click="updateSettings(DEFAULT_CAMERA_VIEW)">Reset view</button>
      </footer>
    </dialog>
  </div>
</template>

<style scoped>
.melody-page { flex: 1; position: relative; isolation: isolate; min-width: 0; min-height: 0; overflow: hidden; background: #000; }
.melody-stage { position: absolute; z-index: -1; inset: 0; }
.melody-stage :deep(canvas) { display: block; width: 100%; height: 100%; }
.melody-page .melody-engine { position: absolute; overflow: hidden; width: 1024px; height: 740px; top: 0; left: 0; border: 0; visibility: hidden; pointer-events: none; }
.melody-settings { width: min(23rem, calc(100% - 1.6rem)); max-height: calc(100dvh - 2rem); overflow: auto; padding: .8rem 1rem; }
.melody-settings h2 { font-size: 1rem; }
.melody-options { display: flex; gap: .18rem; margin: .45rem 0 .62rem; padding: .15rem; background: #eff3f8; border-radius: 8px; }
.melody-options button { flex: 1; padding: .45rem .25rem; border: 0; border-radius: 6px; background: transparent; color: var(--muted); font-size: .8rem; white-space: nowrap; }
.melody-options button[aria-pressed=true] { color: var(--brand); background: #fff; box-shadow: 0 1px 4px #122b4a25; }
.melody-setting { display: grid; grid-template-columns: 1fr auto; gap: .18rem .45rem; margin-block: .55rem; font-size: .82rem; }
.melody-setting input { grid-column: 1 / -1; width: 100%; margin: 0; padding: 0; border: 0; background: transparent; }
.melody-setting output { color: var(--muted); font-variant-numeric: tabular-nums; }
.melody-light { display: grid; gap: .3rem; margin-top: .65rem; font-size: .82rem; }
.melody-light select { width: 100%; padding: .32rem; color: inherit; background: #fff; border: 1px solid var(--line); border-radius: 6px; }
.melody-settings-footer { margin-top: .45rem; }
.melody-status { position: absolute; top: 46%; left: 50%; transform: translate(-50%, -50%); text-align: center; width: min(88%, 30rem); color: #ded9d3; }
</style>
