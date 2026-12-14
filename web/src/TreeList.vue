<script setup>
import { ChevronRight, Folder, FolderOpen, UserRound } from '@lucide/vue'

defineProps({ nodes: { type: Array, required: true }, expanded: { type: Set, required: true } })
const emit = defineEmits(['toggle'])
</script>

<template>
  <ul class="tree">
    <li v-for="node in nodes" :key="node.id">
      <template v-if="node.children">
        <button type="button" class="tree-row folder-row" :aria-expanded="expanded.has(node.id)" @click="emit('toggle', node.id)">
          <ChevronRight class="branch-arrow" :class="{ expanded: expanded.has(node.id) }" :size="15" />
          <span class="folder-symbol">
            <UserRound v-if="node.composer" :size="16" />
            <FolderOpen v-else-if="expanded.has(node.id)" :size="18" />
            <Folder v-else :size="18" />
          </span>
          <span class="tree-title">{{ node.name }}</span>
          <span class="folder-count">{{ node.count.toLocaleString() }}</span>
        </button>
        <TreeList v-if="expanded.has(node.id)" :nodes="node.children" :expanded="expanded" @toggle="emit('toggle', $event)">
          <template #file="{ node: file }"><slot name="file" :node="file" /></template>
        </TreeList>
      </template>
      <slot v-else name="file" :node="node" />
    </li>
  </ul>
</template>
