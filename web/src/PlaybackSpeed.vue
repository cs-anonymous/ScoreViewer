<script setup>
defineProps({ rate: { type: Number, required: true } })
const emit = defineEmits(['rate'])
</script>

<template>
  <label class="floating-speed">
    <input :value="rate" type="range" min="0.5" max="2" step="0.05" aria-label="Playback speed"
      @input="emit('rate', Number($event.target.value))" />
    <output>{{ rate.toFixed(2).replace(/0$/, '').replace(/\.$/, '') }}×</output>
  </label>
</template>
