<script setup>
import { computed, inject } from 'vue'

const props = defineProps({
  pages: { type: Array, required: true },
  operation: { type: String, required: true },
  runningLabel: { type: String, required: true },
})
const language = inject('language')
const zh = computed(() => language?.value === 'zh')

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
  { label: zh.value ? '已完成' : 'Done', states: ['completed', 'changed', 'unchanged', 'applied', 'reverted'], color: 'done' },
  { label: props.runningLabel, states: ['running'], color: 'running' },
  { label: zh.value ? '排队中' : 'Queued', states: ['queued'], color: 'queued' },
  { label: zh.value ? '失败' : 'Failed', states: ['failed'], color: 'failed' },
  { label: zh.value ? '已停止' : 'Stopped', states: ['stopped'], color: 'queued' },
].map(row => {
  const numbers = props.pages.filter(page => row.states.includes(page.status)).map(page => page.number)
  return { ...row, count: numbers.length, ranges: pageRanges(numbers) }
}))
</script>

<template>
  <div v-if="pages.length" class="page-progress" role="status" :aria-label="operation">
    <p><strong>{{ rows[0].count }} / {{ pages.length }} {{ zh ? '页已完成' : 'pages done' }}</strong>
      <span v-if="pages.length > 1"> · {{ zh ? '第' : 'Pages' }} {{ pages[0].number }}–{{ pages.at(-1).number }}{{ zh ? '页' : '' }}</span>
      <span v-else> · {{ zh ? '第' : 'Page' }} {{ pages[0].number }}{{ zh ? '页' : '' }}</span>
    </p>
    <div class="page-progress-states">
      <span v-for="row in rows.filter(item => item.count)" :key="row.label" :data-state="row.color">
        <strong>{{ row.label }}</strong> {{ row.ranges }}
      </span>
    </div>
  </div>
</template>

<style scoped>
.page-progress { display: grid; gap: .3rem; min-width: 0; font-size: .78rem; }
.page-progress p { margin: 0; }
.page-progress p span { color: var(--muted); }
.page-progress-states { display: flex; flex-wrap: wrap; gap: .24rem .75rem; font-variant-numeric: tabular-nums; }
.page-progress-states > span { overflow-wrap: anywhere; }
[data-state="done"] { color: var(--success); }
[data-state="running"] { color: var(--brand); }
[data-state="queued"] { color: var(--muted); }
[data-state="failed"] { color: var(--danger); }
</style>
