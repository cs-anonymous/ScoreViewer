<script setup>
import { computed, ref, watch } from 'vue'
import { BookOpen, CircleX, FileMusic, FilePlus, FolderTree, Search, Tag, Trash2 } from '@lucide/vue'
import TreeList from './TreeList.vue'
import { LIBRARY_COLLECTIONS as collections } from './panelSettings.js'

const props = defineProps({
  scores: { type: Array, required: true },
  tabs: { type: Array, required: true },
  loading: Boolean,
  busy: Boolean,
  settings: Object,
})
defineEmits(['open', 'import', 'delete'])

const defaultCollection = computed(() => collections.find(item => item.id === props.settings?.collection)?.id ?? 'public')
const expandFolders = computed(() => props.settings?.expandFolders === true)
const collection = ref(defaultCollection.value)
const query = ref('')
const selectedFormats = ref({})
const formatLabels = { kern: 'Kern', transcoda: 'Transcoda' }
const tags = ref([])
const expanded = ref(new Set())
const name = computed(() => collections.find(item => item.id === collection.value).name)
const counts = computed(() => {
  const result = { public: 0, my: 0 }
  for (const score of props.scores) result[score.collection]++
  return result
})
const collectionScores = computed(() => props.scores.filter(score => score.collection === collection.value))
const availableTags = computed(() => {
  const byName = new Map()
  for (const score of collectionScores.value) {
    for (const label of score.tags) {
      const key = label.toLocaleLowerCase()
      const item = byName.get(key) ?? { key, label, count: 0 }
      item.count++
      byName.set(key, item)
    }
  }
  return [...byName.values()].sort((a, b) => a.label.localeCompare(b.label))
})
const filtered = computed(() => {
  const terms = query.value.trim().toLocaleLowerCase().split(/\s+/)
  return collectionScores.value.filter(score => {
    const labels = score.tags.map(label => label.toLocaleLowerCase())
    const text = [score.title, score.composer, score.style, ...labels].join(' ').toLocaleLowerCase()
    return tags.value.every(label => labels.includes(label)) && terms.every(term => text.includes(term))
  })
})
const folderIds = computed(() => {
  const ids = new Set()
  for (const score of filtered.value) score.folders.forEach((_, index) => ids.add(JSON.stringify(score.folders.slice(0, index + 1))))
  return ids
})
const tree = computed(() => {
  const root = []
  const folders = new Map()
  for (const score of filtered.value) {
    let branch = root
    score.folders.forEach((folder, index) => {
      const id = JSON.stringify(score.folders.slice(0, index + 1))
      if (!folders.has(id)) {
        const node = { id, name: folder, children: [], count: 0 }
        folders.set(id, node)
        branch.push(node)
      }
      const node = folders.get(id)
      node.count++
      branch = node.children
    })
    branch.push({ id: score.work_id || score.id, score })
  }
  return root
})
const opened = computed(() => new Set(props.tabs.map(tab => tab.id)))
const scoreId = score => selectedFormats.value[score.work_id] || score.id
const isOpen = score => score.formats?.some(variant => opened.value.has(variant.id)) ?? opened.value.has(score.id)
const filtering = computed(() => Boolean(query.value.trim() || tags.value.length))

watch(filtered, () => {
  if (filtering.value && filtered.value.length <= 250) expanded.value = new Set(folderIds.value)
})
watch(defaultCollection, choose)
watch([expandFolders, () => props.loading], ([expand, loading]) => {
  if (!loading) expanded.value = expand || (filtering.value && filtered.value.length <= 250) ? new Set(folderIds.value) : new Set()
}, { immediate: true })

function choose(id) {
  if (collection.value === id) return
  collection.value = id
  tags.value = []
  expanded.value = expandFolders.value ? new Set(folderIds.value) : new Set()
}
function toggleFolder(id) {
  if (expanded.value.has(id)) expanded.value.delete(id)
  else expanded.value.add(id)
}
function toggleTag(key) {
  tags.value = tags.value.includes(key) ? tags.value.filter(tag => tag !== key) : [...tags.value, key]
}
</script>

<template>
  <main class="library-page content-page">
    <div class="page-heading">
      <div><h1>Library</h1><p>Browse scores by collection, style and composer.</p></div>
      <button class="primary" type="button" @click="$emit('import')"><FilePlus :size="17" /> Import score</button>
    </div>
    <div class="library-grid">
      <aside class="library-sidebar" aria-label="Collections and tags">
        <h2>Collections</h2>
        <button v-for="item in collections" :key="item.id" class="collection-button" :class="{ selected: collection === item.id }" type="button" :aria-pressed="collection === item.id" @click="choose(item.id)">
          <BookOpen v-if="item.id === 'my'" :size="17" /><FolderTree v-else :size="17" />
          {{ item.name }} <span>{{ counts[item.id].toLocaleString() }}</span>
        </button>
        <section v-if="availableTags.length" class="library-tags" aria-label="Filter by tags">
          <h2><Tag :size="14" /> Tags <button v-if="tags.length" type="button" class="text-button" @click="tags = []">Clear</button></h2>
          <div class="tag-wrap">
            <button v-for="tag in availableTags" :key="tag.key" type="button" class="tag-chip" :aria-pressed="tags.includes(tag.key)" @click="toggleTag(tag.key)">{{ tag.label }}</button>
          </div>
        </section>
      </aside>
      <section class="library-panel" :aria-label="name">
        <div class="library-panel-heading">
          <div><h2>{{ name }}</h2><p>{{ collections.find(item => item.id === collection).description }}</p></div>
          <label class="search-field">
            <Search :size="17" /><input v-model="query" type="search" placeholder="Search scores" aria-label="Search scores" />
          </label>
        </div>
        <div class="tree-toolbar">
          <span>{{ loading ? 'Loading…' : filtered.length.toLocaleString() + (filtered.length === 1 ? ' score' : ' scores') }}</span>
          <button v-if="folderIds.size" class="text-button" type="button" @click="expanded = expanded.size ? new Set() : new Set(folderIds)">{{ expanded.size ? 'Collapse all' : 'Expand all' }}</button>
        </div>
        <TreeList v-if="tree.length" :nodes="tree" :expanded="expanded" @toggle="toggleFolder">
          <template #file="{ node: { score } }">
            <div class="library-file-row">
            <button class="tree-row file-row" type="button" @click="$emit('open', scoreId(score))">
              <FileMusic :size="17" />
              <span class="tree-title">{{ score.title }}</span>
              <span v-if="score.tags.length" class="tree-tags" :title="score.tags.join(', ')">
                {{ score.tags.join(' · ') }}
              </span>
              <span v-if="isOpen(score)" class="opened-marker" aria-label="Open in reader" title="Open in reader"></span>
            </button>
            <select v-if="score.formats?.length > 1" class="library-format" :value="scoreId(score)"
              :aria-label="'Format for ' + score.title" @change="selectedFormats[score.work_id] = $event.target.value">
              <option v-for="variant in score.formats" :key="variant.id" :value="variant.id">{{ formatLabels[variant.format] }}</option>
            </select>
            <small v-else-if="score.formats" class="library-format">{{ formatLabels[score.format] }}</small>
            <button v-if="score.writable" type="button" class="icon-button agent-delete"
              :title="'Delete ' + score.title" :aria-label="'Delete ' + score.title" :disabled="busy"
              @click="$emit('delete', score)"><Trash2 :size="16" /></button>
            </div>
          </template>
        </TreeList>
        <div v-else-if="!loading" class="empty-state"><CircleX :size="22" /><span>{{ filtering ? 'No scores match these filters.' : 'This collection is empty.' }}</span></div>
      </section>
    </div>

  </main>
</template>
