<script setup>
import { computed } from 'vue'
import { Headphones, Pause, Play } from '@lucide/vue'

const props = defineProps({
  playing: Boolean,
  loading: Boolean,
  disabled: Boolean,
  recordingsDisabled: Boolean,
  recording: String,
  rate: { type: Number, required: true },
  position: { type: Number, required: true },
  duration: { type: Number, required: true },
  page: Number,
  firstPage: Number,
  lastPage: Number,
  pages: Number,
})
const emit = defineEmits(['toggle', 'recordings', 'rate', 'seek'])
const progress = computed(() => props.duration ? Math.min(100, 100 * props.position / props.duration) : 0)
const time = computed(() => clock(props.position / props.rate))
const total = computed(() => clock(props.duration / props.rate))
const timeDescription = computed(() => time.value + ' of ' + total.value +
  (props.pages ? ', page ' + props.page + ' of ' + props.pages : ''))

function clock(seconds) {
  const value = Math.floor(seconds || 0)
  return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0')
}
</script>

<template>
  <div class="reader-controls">
    <div class="transport" aria-label="Playback controls">
      <button type="button" class="play-button" :disabled="disabled"
        :title="loading ? 'Cancel rendering' : playing ? 'Pause' : 'Play'"
        :aria-label="loading ? 'Cancel audio rendering' : playing ? 'Pause' : 'Play'" @click="emit('toggle')">
        <span v-if="loading" class="spinner"></span><Pause v-else-if="playing" :size="18" /><Play v-else :size="18" />
      </button>
      <label class="floating-speed">
        <span class="sr-only">Playback speed</span>
        <input :value="rate" type="range" min="0.5" max="2" step="0.05" @input="emit('rate', Number($event.target.value))" />
        <output>{{ rate.toFixed(2).replace(/0$/, '').replace(/\.$/, '') }}×</output>
      </label>
      <button type="button" class="icon-button recording-button" :class="{ 'has-recording': recording }"
        :title="recording || 'Score MIDI'" :disabled="recordingsDisabled" aria-label="Choose recording" @click="emit('recordings')">
        <Headphones :size="17" />
      </button>
      <slot />
    </div>
  </div>

  <div class="edge-timeline" :style="{ '--progress': progress + '%' }">
    <div class="timeline-labels">
      <output class="time-display" aria-label="Playback time">{{ time }} / {{ total }}</output>
      <output v-if="pages" class="page-display" aria-label="Visible pages">{{ firstPage ?? page }}<template v-if="lastPage > firstPage">–{{ lastPage }}</template> / {{ pages }}</output>
    </div>
    <input type="range" aria-label="Playback position" :aria-valuetext="timeDescription"
      :value="position / rate" :max="duration / rate || 1" step="0.01" :disabled="!duration"
      @input="emit('seek', Number($event.target.value) * rate)" />
  </div>
</template>
