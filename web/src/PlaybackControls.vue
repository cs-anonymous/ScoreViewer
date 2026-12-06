<script setup>
import { Headphones, Pause, Play } from '@lucide/vue'
import PlaybackSpeed from './PlaybackSpeed.vue'
import PlaybackTimeline from './PlaybackTimeline.vue'

defineProps({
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
</script>

<template>
  <div class="reader-controls">
    <div class="transport" aria-label="Playback controls">
      <button type="button" class="play-button" :disabled="disabled"
        :title="loading ? 'Cancel rendering' : playing ? 'Pause' : 'Play'"
        :aria-label="loading ? 'Cancel audio rendering' : playing ? 'Pause' : 'Play'" @click="emit('toggle')">
        <span v-if="loading" class="spinner"></span><Pause v-else-if="playing" :size="18" /><Play v-else :size="18" />
      </button>
      <PlaybackSpeed :rate="rate" @rate="emit('rate', $event)" />
      <button type="button" class="icon-button recording-button" :class="{ 'has-recording': recording }"
        :title="'Choose recording · ' + (recording || 'Score MIDI')" :disabled="recordingsDisabled" aria-label="Choose recording" @click="emit('recordings')">
        <Headphones :size="17" />
      </button>
      <slot />
    </div>
  </div>

  <PlaybackTimeline :position="position" :duration="duration" :rate="rate" :page="page" :first-page="firstPage"
    :last-page="lastPage" :pages="pages" @seek="emit('seek', $event)" />
</template>
