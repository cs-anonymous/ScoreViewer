<script setup>
import { computed, inject, ref, watch } from 'vue'
import {
  BookMarked, Check, ChevronsDownUp, ChevronsUpDown, FileMusic, FilePlus, Globe2,
  ListFilter, Search, SearchX, Trash2,
} from '@lucide/vue'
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
const language = inject('language', computed(() => document.documentElement.lang === 'zh-CN' ? 'zh' : 'en'))
const chinese = computed(() => language.value === 'zh')
const current = computed(() => collections.find(item => item.id === collection.value))
const styleNames = new Map([
  ['01 Renaissance and Baroque', '文艺复兴与巴洛克'],
  ['02 Classical', '古典主义'],
  ['03 Early and Middle Romantic', '浪漫主义早期与中期'],
  ['04 Late Romantic and National Schools', '浪漫主义晚期与民族乐派'],
  ['05 Impressionism and Symbolism', '印象主义与象征主义'],
  ['06 Twentieth-century Classical', '二十世纪古典音乐'],
  ['07 Ragtime Jazz and Popular', '拉格泰姆、爵士与流行音乐'],
])

function displayLabel(label) {
  if (!chinese.value || collection.value !== 'public') return label
  return styleNames.get(label) ?? label
}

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
    const translatedStyle = score.collection === 'public' ? styleNames.get(score.style) : ''
    const text = [score.title, score.composer, score.style, translatedStyle, ...labels].join(' ').toLocaleLowerCase()
    return tags.value.every(label => labels.includes(label)) && terms.every(term => text.includes(term))
  })
})
const resultSummary = computed(() => {
  const scores = filtered.value.length
  const composers = new Set(filtered.value.map(score => score.composer).filter(Boolean)).size
  const total = scores.toLocaleString()
  const count = chinese.value ? total + ' 首乐曲' : total + (scores === 1 ? ' score' : ' scores')
  if (!composers) return count
  return count + ' · ' + (chinese.value ? composers + ' 位作曲家' : composers + (composers === 1 ? ' composer' : ' composers'))
})
const folderIds = computed(() => {
  const ids = new Set()
  for (const score of filtered.value) score.folders.forEach((_, index) => ids.add(JSON.stringify(score.folders.slice(0, index + 1))))
  return ids
})
const topFolderIds = computed(() => {
  const ids = new Set()
  for (const score of filtered.value) if (score.folders.length) ids.add(JSON.stringify(score.folders.slice(0, 1)))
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
        const node = { id, name: displayLabel(folder), composer: folder === score.composer, children: [], count: 0 }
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
watch([expandFolders, () => props.loading, collection], ([expand, loading]) => {
  if (!loading) expanded.value = expand || (filtering.value && filtered.value.length <= 250)
    ? new Set(folderIds.value) : new Set(topFolderIds.value)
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
      <h1>{{ chinese ? '乐谱库' : 'Library' }}</h1>
      <button class="primary" type="button" @click="$emit('import')">
        <FilePlus :size="17" /> {{ chinese ? '导入乐谱' : 'Import score' }}
      </button>
    </div>
    <div class="library-grid">
      <aside class="library-sidebar" :aria-label="chinese ? '曲库与标签' : 'Collections and tags'">
        <button v-for="item in collections" :key="item.id" class="collection-button" :class="{ selected: collection === item.id }" type="button" :aria-pressed="collection === item.id" @click="choose(item.id)">
          <BookMarked v-if="item.id === 'my'" :size="17" /><Globe2 v-else :size="17" />
          {{ chinese ? item.nameZh : item.name }} <span>{{ counts[item.id].toLocaleString() }}</span>
        </button>
        <section v-if="availableTags.length" class="library-tags" :aria-label="chinese ? '按标签筛选' : 'Filter by tags'">
          <h2><ListFilter :size="16" /> {{ chinese ? '筛选标签' : 'Filter by tags' }}
            <button v-if="tags.length" type="button" class="text-button" @click="tags = []">{{ chinese ? '清除' : 'Clear' }}</button>
          </h2>
          <div class="tag-wrap">
            <button v-for="tag in availableTags" :key="tag.key" type="button" class="tag-chip"
              :aria-pressed="tags.includes(tag.key)" @click="toggleTag(tag.key)">
              <span class="tag-check"><Check v-if="tags.includes(tag.key)" :size="12" :stroke-width="3" /></span>
              {{ displayLabel(tag.label) }}
              <span class="tag-count">{{ tag.count.toLocaleString() }}</span>
            </button>
          </div>
        </section>
      </aside>
      <section class="library-panel" aria-labelledby="collection-title">
        <div class="library-panel-heading">
          <h2 id="collection-title">{{ chinese ? current.nameZh : current.name }}</h2>
          <label class="search-field">
            <Search :size="17" /><input v-model="query" type="search"
              :placeholder="chinese ? '搜索曲名、作曲家或风格' : 'Title, composer or style'"
              :aria-label="chinese ? '搜索乐谱' : 'Search scores'" />
          </label>
        </div>
        <div class="tree-toolbar">
          <span role="status">{{ loading ? (chinese ? '加载中…' : 'Loading…') : resultSummary }}</span>
          <button v-if="folderIds.size" class="text-button" type="button" @click="expanded = expanded.size ? new Set() : new Set(folderIds)">
            <template v-if="expanded.size"><ChevronsDownUp :size="15" /> {{ chinese ? '全部折叠' : 'Collapse all' }}</template>
            <template v-else><ChevronsUpDown :size="15" /> {{ chinese ? '全部展开' : 'Expand all' }}</template>
          </button>
        </div>
        <TreeList v-if="tree.length" :nodes="tree" :expanded="expanded" @toggle="toggleFolder">
          <template #file="{ node: { score } }">
            <div class="library-file-row">
            <button class="tree-row file-row" type="button" @click="$emit('open', scoreId(score))">
              <FileMusic :size="17" />
              <span class="tree-title">{{ score.title }}</span>
              <span v-if="score.tags.length" class="tree-tags" :title="score.tags.join(', ')">
                {{ score.tags.map(displayLabel).join(' · ') }}
              </span>
              <span v-if="isOpen(score)" class="opened-marker" :aria-label="chinese ? '已在读谱页打开' : 'Open in reader'"
                :title="chinese ? '已在读谱页打开' : 'Open in reader'"></span>
            </button>
            <select v-if="score.formats?.length > 1" class="library-format" :value="scoreId(score)"
              :aria-label="chinese ? score.title + '的乐谱格式' : 'Format for ' + score.title"
              @change="selectedFormats[score.work_id] = $event.target.value">
              <option v-for="variant in score.formats" :key="variant.id" :value="variant.id">{{ formatLabels[variant.format] }}</option>
            </select>
            <small v-else-if="score.formats" class="library-format">{{ formatLabels[score.format] }}</small>
            <button v-if="score.writable" type="button" class="icon-button agent-delete"
              :title="(chinese ? '删除 ' : 'Delete ') + score.title" :aria-label="(chinese ? '删除 ' : 'Delete ') + score.title" :disabled="busy"
              @click="$emit('delete', score)"><Trash2 :size="16" /></button>
            </div>
          </template>
        </TreeList>
        <div v-else-if="!loading" class="empty-state">
          <template v-if="filtering">
            <SearchX :size="28" />
            <p>{{ chinese ? '没有符合条件的乐谱' : 'No scores match these filters.' }}</p>
            <button class="text-button" type="button" @click="query = ''; tags = []">
              {{ chinese ? '清除筛选条件' : 'Clear filters' }}
            </button>
          </template>
          <template v-else>
            <BookMarked :size="28" />
            <p>{{ chinese ? '这个曲库还没有乐谱' : 'This collection is empty.' }}</p>
          </template>
        </div>
      </section>
    </div>

  </main>
</template>
