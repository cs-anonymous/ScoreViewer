<script setup>
import { computed, inject } from 'vue'
defineProps({ rate: { type: Number, required: true } })
const emit = defineEmits(['rate'])
const language = inject('language')
const label = computed(() => language?.value === 'zh' ? '播放速度' : 'Playback speed')
</script>

<template>
  <label class="floating-speed">
    <input :value="rate" type="range" min="0.5" max="2" step="0.05" :aria-label="label"
      @input="emit('rate', Number($event.target.value))" />
    <output>{{ rate.toFixed(2).replace(/0$/, '').replace(/\.$/, '') }}×</output>
  </label>
</template>
