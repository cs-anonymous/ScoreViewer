<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { createMelodyScene } from './melodyScene.js'
import { cameraView } from './melodyView.js'

const props = defineProps({
  text: { type: String, default: '' },
  settings: { type: Object, default: () => ({}) },
  active: { type: Boolean, default: true },
  position: { type: Number, default: 0 },
  playing: Boolean,
  timeline: Object,
  recordingSelected: Boolean,
})
const emit = defineEmits(['page'])

const editor = ref(null)
const stage = ref(null)
const renderProblem = ref('')
const sceneProblem = ref('')
const loading = ref(false)
const layout = computed(() => props.settings.layout === 'line' ? 'line' : 'pages')
const view = computed(() => cameraView(props.settings))

let scene
let engraving
let engravingVersion = 0
let viewerReady = false
let viewerTimer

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

  </div>
</template>

<style scoped>
.melody-page { flex: 1; position: relative; isolation: isolate; min-width: 0; min-height: 0; overflow: hidden; background: #000; }
.melody-stage { position: absolute; z-index: -1; inset: 0; }
.melody-stage :deep(canvas) { display: block; width: 100%; height: 100%; }
.melody-page .melody-engine { position: absolute; overflow: hidden; width: 1024px; height: 740px; top: 0; left: 0; border: 0; visibility: hidden; pointer-events: none; }
.melody-status { position: absolute; top: 46%; left: 50%; transform: translate(-50%, -50%); text-align: center; width: min(88%, 30rem); color: #ded9d3; }
</style>
