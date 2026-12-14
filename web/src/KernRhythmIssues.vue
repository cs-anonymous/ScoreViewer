<script setup>
defineProps({ issues: { type: Array, required: true } })
const emit = defineEmits(['locate'])
</script>

<template>
  <details v-if="issues.length" class="kern-rhythm-issues" open>
    <summary role="status">Kern rhythm · {{ issues.length }} {{ issues.length === 1 ? 'error' : 'errors' }}</summary>
    <ul>
      <li v-for="(issue, index) in issues" :key="index">
        <button type="button" class="text-button" @click="emit('locate', issue.line)">Line {{ issue.line }}</button>
        <span v-if="issue.measure"> · Measure {{ issue.measure }}</span>
        <span v-else-if="issue.measureStart"> · Measure starts on line {{ issue.measureStart }}</span>
        <span> · {{ issue.message }}</span>
      </li>
    </ul>
  </details>
</template>

<style scoped>
.kern-rhythm-issues {
  padding: .38rem .65rem;
  background: #fff4e3;
  color: #784921;
  font-size: .8rem;
  overflow-wrap: anywhere;
}
summary { cursor: pointer; font-weight: 600; }
ul { list-style: none; margin: .2rem 0 0; padding: 0; max-height: 8rem; overflow-y: auto; }
li + li { margin-top: .2rem; }
.text-button { font-size: inherit; padding: 0; }
</style>
