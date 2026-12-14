<script setup>
import { computed, inject } from 'vue'
import { Headphones, Pause, Play } from '@lucide/vue'
import PlaybackSpeed from './PlaybackSpeed.vue'
import PlaybackTimeline from './PlaybackTimeline.vue'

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
const language = inject('language')
const zh = computed(() => language?.value === 'zh')
const playLabel = computed(() => props.loading ? (zh.value ? '取消渲染' : 'Cancel audio rendering')
  : props.playing ? (zh.value ? '暂停' : 'Pause') : (zh.value ? '播放' : 'Play'))
const recordingsLabel = computed(() => zh.value ? '选择录音' : 'Choose recording')
const recordingTitle = computed(() => props.recording || (zh.value ? '乐谱 MIDI' : 'Score MIDI'))
</script>

<template>
  <div class="reader-controls">
    <div class="transport" :aria-label="zh ? '播放控制' : 'Playback controls'">
      <button type="button" class="play-button" :disabled="disabled"
        :title="playLabel" :aria-label="playLabel" @click="emit('toggle')">
        <span v-if="loading" class="spinner"></span><Pause v-else-if="playing" :size="18" /><Play v-else :size="18" />
      </button>
      <PlaybackSpeed :rate="rate" @rate="emit('rate', $event)" />
      <button type="button" class="icon-button recording-button" :class="{ 'has-recording': recording }"
        :title="recordingsLabel + ' · ' + recordingTitle" :disabled="recordingsDisabled" :aria-label="recordingsLabel" @click="emit('recordings')">
        <Headphones :size="17" />
      </button>
      <slot />
    </div>
  </div>

  <PlaybackTimeline :position="position" :duration="duration" :rate="rate" :page="page" :first-page="firstPage"
    :last-page="lastPage" :pages="pages" @seek="emit('seek', $event)" />
</template>
