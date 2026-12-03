<script setup>
import { computed, ref, watch } from 'vue'
import { BookOpen, CircleX, FilePlus, FolderTree, Search, Tag, X } from '@lucide/vue'
import ScoreTree from './ScoreTree.vue'

const props = defineProps({
  scores: { type: Array, required: true },
  tabs: { type: Array, required: true },
  loading: Boolean,
  settings: Object,
})
const emit = defineEmits(['open', 'import', 'settings'])

const collections = [
  { id: 'full', name: 'Full scores', description: 'Standard Humdrum with notation and layout' },
  { id: 'compact', name: 'Compact scores', description: 'Transcoda transcriptions' },
  { id: 'my', name: 'My scores', description: 'Imported scores and saved copies' },
]
const defaultCollection = computed(() => collections.find(item => item.id === props.settings?.collection)?.id ?? 'full')
const expandFolders = computed(() => props.settings?.expandFolders === true)
const collection = ref(defaultCollection.value)
const query = ref('')
const tags = ref([])
const expanded = ref(new Set())
const settingsDialog = ref(null)
const name = computed(() => collections.find(item => item.id === collection.value).name)
const counts = computed(() => {
  const result = { full: 0, compact: 0, my: 0 }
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
    branch.push({ id: score.id, score })
  }
  return root
})
const opened = computed(() => new Set(props.tabs.map(tab => tab.id)))
const filtering = computed(() => Boolean(query.value.trim() || tags.value.length))

function openSettings() {
  settingsDialog.value?.showModal()
}

defineExpose({ openSettings })

function updateSettings(change) {
  emit('settings', { collection: defaultCollection.value, expandFolders: expandFolders.value, ...change })
}

watch(filtered, () => {
  if (filtering.value && filtered.value.length <= 250) expanded.value = new Set(folderIds.value)
})
watch(defaultCollection, choose)
watch([expandFolders, () => props.loading], ([expand, loading]) => {
  if (!loading) expanded.value = expand ? new Set(folderIds.value) : new Set()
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
        <ScoreTree v-if="tree.length" :nodes="tree" :expanded="expanded" :opened="opened" @open="$emit('open', $event)" @toggle="toggleFolder" />
        <div v-else-if="!loading" class="empty-state"><CircleX :size="22" /><span>{{ filtering ? 'No scores match these filters.' : 'This collection is empty.' }}</span></div>
      </section>
    </div>

    <dialog ref="settingsDialog" aria-labelledby="library-settings-heading">
      <header class="recordings-heading">
        <h2 id="library-settings-heading">Library settings</h2>
        <button type="button" class="icon-button" aria-label="Close Library settings" @click="settingsDialog.close()"><X :size="18" /></button>
      </header>
      <label class="setting-row">
        <span>Default collection</span>
        <select :value="defaultCollection" @change="updateSettings({ collection: $event.target.value })">
          <option v-for="item in collections" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <label class="setting-row">
        <span>Folders on opening a collection</span>
        <select :value="expandFolders ? 'expanded' : 'collapsed'" @change="updateSettings({ expandFolders: $event.target.value === 'expanded' })">
          <option value="collapsed">Collapsed</option>
          <option value="expanded">Expanded</option>
        </select>
      </label>
    </dialog>
  </main>
</template>
