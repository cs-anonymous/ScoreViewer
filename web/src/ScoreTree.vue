<script setup>
import { ChevronRight, FileMusic, Folder } from '@lucide/vue'

defineProps({ nodes: { type: Array, required: true }, expanded: { type: Object, required: true }, opened: { type: Object, required: true } })
const emit = defineEmits(['open', 'toggle'])
</script>

<template>
  <ul class="tree">
    <li v-for="node in nodes" :key="node.id">
      <template v-if="node.children">
        <button type="button" class="tree-row folder-row" :aria-expanded="expanded.has(node.id)" @click="emit('toggle', node.id)">
          <ChevronRight class="branch-arrow" :class="{ expanded: expanded.has(node.id) }" :size="15" />
          <Folder :size="17" />
          <span class="tree-title">{{ node.name }}</span>
          <span class="folder-count">{{ node.count }}</span>
        </button>
        <ScoreTree v-if="expanded.has(node.id)" :nodes="node.children" :expanded="expanded" :opened="opened" @open="emit('open', $event)" @toggle="emit('toggle', $event)" />
      </template>
      <button v-else class="tree-row file-row" type="button" @click="emit('open', node.score.id)">
        <FileMusic :size="17" />
        <span class="tree-title">{{ node.score.title }}</span>
        <span v-if="node.score.tags.length" class="tree-tags" :title="node.score.tags.join(', ')">
          {{ node.score.tags.join(' · ') }}
        </span>
        <span v-if="opened.has(node.score.id)" class="opened-marker" aria-label="Open in reader" title="Open in reader"></span>
      </button>
    </li>
  </ul>
</template>
