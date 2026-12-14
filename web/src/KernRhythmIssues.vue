<script setup>
import { computed, inject } from 'vue'
defineProps({ issues: { type: Array, required: true } })
const emit = defineEmits(['locate'])
const language = inject('language')
const zh = computed(() => language?.value === 'zh')
</script>

<template>
  <details v-if="issues.length" class="kern-rhythm-issues" open>
    <summary role="status">{{ zh ? '节奏校验 · ' : 'Kern rhythm · ' }}{{ issues.length }} {{ zh ? '处问题' : issues.length === 1 ? 'error' : 'errors' }}</summary>
    <ul>
      <li v-for="(issue, index) in issues" :key="index">
        <button type="button" class="text-button" @click="emit('locate', issue.line)">{{ zh ? '第 ' : 'Line ' }}{{ issue.line }}{{ zh ? ' 行' : '' }}</button>
        <span v-if="issue.measure"> · {{ zh ? '第 ' : 'Measure ' }}{{ issue.measure }}{{ zh ? ' 小节' : '' }}</span>
        <span v-else-if="issue.measureStart"> · {{ zh ? '小节从第 ' : 'Measure starts on line ' }}{{ issue.measureStart }}{{ zh ? ' 行开始' : '' }}</span>
        <span> · {{ issue.message }}</span>
      </li>
    </ul>
  </details>
</template>

<style scoped>
.kern-rhythm-issues {
  border-bottom: 1px solid color-mix(in srgb, var(--warning) 32%, var(--line));
  padding: .38rem .65rem;
  background: color-mix(in srgb, var(--warning) 11%, var(--paper));
  color: var(--text);
  font-size: .8rem;
  overflow-wrap: anywhere;
}
summary { cursor: pointer; font-weight: 650; }
ul { list-style: none; margin: .2rem 0 0; padding: 0; max-height: 8rem; overflow-y: auto; }
li + li { margin-top: .2rem; }
.text-button { font-size: inherit; padding: 0; }
li::marker { color: var(--warning); }
</style>
