<script setup>
import { computed } from 'vue'

const props = defineProps({
  position: { type: Number, required: true },
  duration: { type: Number, required: true },
  rate: { type: Number, default: 1 },
  page: Number,
  firstPage: Number,
  lastPage: Number,
  pages: Number,
  inline: Boolean,
})
const emit = defineEmits(['seek'])
const progress = computed(() => props.duration ? Math.min(100, 100 * props.position / props.duration) : 0)
const time = computed(() => clock(props.position / props.rate))
const total = computed(() => clock(props.duration / props.rate))
const timeDescription = computed(() => time.value + ' of ' + total.value +
  (props.pages ? ', page ' + props.page + ' of ' + props.pages : ''))

function clock(seconds) {
  if (props.inline && props.duration > 0 && props.duration / props.rate < 1) {
    return '0:' + seconds.toFixed(1).padStart(4, '0')
  }
  const value = Math.floor(seconds || 0)
  return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0')
}
</script>

<template>
  <div class="edge-timeline" :class="{ 'inline-timeline': inline }" :style="{ '--progress': progress + '%' }">
    <div class="timeline-labels">
      <output class="time-display" aria-label="Playback time">{{ time }} / {{ total }}</output>
      <output v-if="pages" class="page-display" aria-label="Visible pages">{{ firstPage ?? page }}<template v-if="lastPage > firstPage">–{{ lastPage }}</template> / {{ pages }}</output>
    </div>
    <input type="range" aria-label="Playback position" :aria-valuetext="timeDescription"
      :value="position / rate" :max="duration / rate || 1" step="0.01" :disabled="!duration"
      @input="emit('seek', Number($event.target.value) * rate)" />
  </div>
</template>
