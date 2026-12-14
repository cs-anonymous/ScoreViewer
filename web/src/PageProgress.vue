<script setup>
import { computed } from 'vue'

const props = defineProps({
  pages: { type: Array, required: true },
  operation: { type: String, required: true },
  runningLabel: { type: String, required: true },
})

function pageRanges(numbers) {
  const ranges = []
  for (const number of numbers) {
    const previous = ranges.at(-1)
    if (previous && previous[1] + 1 === number) previous[1] = number
    else ranges.push([number, number])
  }
  return ranges.map(([first, last]) => first === last ? first : first + '–' + last).join(', ')
}

const rows = computed(() => [
  { label: 'Done', states: ['completed', 'changed', 'unchanged', 'applied', 'reverted'], color: 'done' },
  { label: props.runningLabel, states: ['running'], color: 'running' },
  { label: 'Queued', states: ['queued'], color: 'queued' },
  { label: 'Failed', states: ['failed'], color: 'failed' },
  { label: 'Stopped', states: ['stopped'], color: 'queued' },
].map(row => {
  const numbers = props.pages.filter(page => row.states.includes(page.status)).map(page => page.number)
  return { ...row, count: numbers.length, ranges: pageRanges(numbers) }
}))
</script>

<template>
  <div v-if="pages.length" class="page-progress" role="status" :aria-label="operation">
    <p><strong>{{ rows[0].count }} / {{ pages.length }} pages done</strong>
      <span v-if="pages.length > 1"> · Pages {{ pages[0].number }}–{{ pages.at(-1).number }}</span>
      <span v-else> · Page {{ pages[0].number }}</span>
    </p>
    <div class="page-progress-states">
      <span v-for="row in rows.filter(item => item.count)" :key="row.label" :data-state="row.color">
        <strong>{{ row.label }}</strong> {{ row.ranges }}
      </span>
    </div>
  </div>
</template>

<style scoped>
.page-progress { display: grid; gap: .22rem; min-width: 0; font-size: .8rem; }
.page-progress p { margin: 0; }
.page-progress p span { color: var(--muted); }
.page-progress-states { display: flex; flex-wrap: wrap; gap: .24rem .75rem; font-variant-numeric: tabular-nums; }
.page-progress-states > span { overflow-wrap: anywhere; }
[data-state="done"] { color: #216348; }
[data-state="running"] { color: var(--brand); }
[data-state="queued"] { color: var(--muted); }
[data-state="failed"] { color: #96373b; }
</style>
