<script setup>
import { computed, inject } from 'vue'
import { CAMERA_CONTROLS, CAMERA_PRESETS, DEFAULT_CAMERA_VIEW, cameraView } from './melodyView.js'
import { LIBRARY_COLLECTIONS, OMR_HISTORY_OPTIONS, READER_DEFAULTS } from './panelSettings.js'

const props = defineProps({
  section: { type: String, required: true },
  settings: { type: Object, default: () => ({}) },
})
const language = inject('language', computed(() => document.documentElement.lang === 'zh-CN' ? 'zh' : 'en'))
const chinese = computed(() => language.value === 'zh')
const emit = defineEmits(['change'])
const reader = computed(() => ({ ...READER_DEFAULTS, ...props.settings }))
const layout = computed(() => props.settings.layout === 'line' ? 'line' : 'pages')
const view = computed(() => cameraView(props.settings))
const collection = computed(() => LIBRARY_COLLECTIONS.find(item => item.id === props.settings.collection)?.id ?? 'public')
const historyFilter = computed(() => OMR_HISTORY_OPTIONS.find(item => item.id === props.settings.historyFilter)?.id ?? 'all')
const labels = computed(() => chinese.value ? {
  source: '显示 Humdrum 源码', compact: '紧凑显示 Kern 乐谱', pageLayout: '页面布局',
  original: '保留原谱分页', automatic: '自动分页', systems: '按谱表分页', continuous: '连续排版',
  direction: '阅读方向', vertical: '纵向滚动', horizontal: '横向翻页', pagesPerRow: '每行页数',
  scoreLayout: '乐谱布局', originalPages: '原始分页', singleLine: '单行模式', presets: '视角预设',
  background: '背景光源', overhead: '顶部方向光', camera: '聚焦点光源', reset: '恢复默认视角',
  collection: '默认曲库', folders: '打开曲库时展开目录', collapsed: '折叠', expanded: '展开',
  history: '转换历史筛选',
} : {
  source: 'Show Humdrum source', compact: 'Compact Kern notation', pageLayout: 'Page layout',
  original: 'Original when available', automatic: 'Automatic', systems: 'System breaks', continuous: 'Continuous',
  direction: 'Reading direction', vertical: 'Vertical scroll', horizontal: 'Horizontal paging', pagesPerRow: 'Pages per row',
  scoreLayout: 'Score layout', originalPages: 'Original pages', singleLine: 'Single line', presets: 'Camera presets',
  background: 'Background light', overhead: 'Overhead directional light', camera: 'Focus point light', reset: 'Reset view',
  collection: 'Default collection', folders: 'Folders on opening a collection', collapsed: 'Collapsed', expanded: 'Expanded',
  history: 'Show in conversion history',
})
const cameraLabels = computed(() => chinese.value
  ? ['视角 1', '视角 2']
  : ['Preset 1', 'Preset 2'])
const controlLabels = computed(() => chinese.value
  ? ['俯仰角', '视野范围', '乐谱倾角', '光线亮度', '色温']
  : CAMERA_CONTROLS.map(control => control.label))

function collectionName(item) {
  return chinese.value ? item.nameZh : item.name
}

function historyLabel(item) {
  return chinese.value ? item.labelZh : item.label
}

function change(patch) {
  emit('change', patch)
}
</script>

<template>
  <div class="panel-settings">
    <template v-if="section === 'reader'">
      <label class="setting-row">
        <span>{{ labels.source }}</span>
        <input :checked="reader.showSource" class="switch" type="checkbox" @change="change({ showSource: $event.target.checked })" />
      </label>
      <label class="setting-row">
        <span>{{ labels.compact }}</span>
        <input :checked="reader.compactSource" class="switch" type="checkbox" @change="change({ compactSource: $event.target.checked })" />
      </label>
      <label class="setting-row">
        <span>{{ labels.pageLayout }}</span>
        <select :value="reader.breaks" @change="change({ breaks: $event.target.value })">
          <option value="source">{{ labels.original }}</option>
          <option value="auto">{{ labels.automatic }}</option>
          <option value="line">{{ labels.systems }}</option>
          <option value="none">{{ labels.continuous }}</option>
        </select>
      </label>
      <label class="setting-row">
        <span>{{ labels.direction }}</span>
        <select :value="reader.readingMode" @change="change({ readingMode: $event.target.value })">
          <option value="scroll">{{ labels.vertical }}</option>
          <option value="page">{{ labels.horizontal }}</option>
        </select>
      </label>
      <label class="setting-row">
        <span>{{ labels.pagesPerRow }}</span>
        <select :value="reader.pagesPerRow" @change="change({ pagesPerRow: Number($event.target.value) })">
          <option v-for="count in 4" :key="count" :value="count">{{ count }}</option>
        </select>
      </label>
    </template>

    <template v-else-if="section === 'melody'">
      <label class="setting-row">
        <span>{{ labels.scoreLayout }}</span>
        <select :value="layout" @change="change({ layout: $event.target.value })">
          <option value="pages">{{ labels.originalPages }}</option>
          <option value="line">{{ labels.singleLine }}</option>
        </select>
      </label>
      <div class="melody-options" role="group" :aria-label="labels.presets">
        <button v-for="preset in CAMERA_PRESETS" :key="preset.label" type="button"
          :aria-pressed="Object.entries(preset.view).every(([key, value]) => view[key] === value)"
          @click="change(preset.view)">{{ cameraLabels[CAMERA_PRESETS.indexOf(preset)] }}</button>
      </div>
      <label v-for="({ key, range, unit, step }, index) in CAMERA_CONTROLS" :key="key" class="melody-setting">
        <span>{{ controlLabels[index] }}</span>
        <span class="melody-value" aria-hidden="true">{{ view[key] }}{{ unit }}</span>
        <input type="range" :min="range.min" :max="range.max" :step="step" :value="view[key]" :aria-label="controlLabels[index]"
          :aria-valuetext="view[key] + unit" @input="change({ [key]: $event.target.valueAsNumber })" />
      </label>
      <label class="setting-row">
        <span>{{ labels.background }}</span>
        <select :value="view.backgroundLight" @change="change({ backgroundLight: $event.target.value })">
          <option value="overhead">{{ labels.overhead }}</option>
          <option value="camera">{{ labels.camera }}</option>
        </select>
      </label>
      <button class="text-button" type="button" @click="change(DEFAULT_CAMERA_VIEW)">{{ labels.reset }}</button>
    </template>

    <template v-else-if="section === 'library'">
      <label class="setting-row">
        <span>{{ labels.collection }}</span>
        <select :value="collection" @change="change({ collection: $event.target.value })">
          <option v-for="item in LIBRARY_COLLECTIONS" :key="item.id" :value="item.id">{{ collectionName(item) }}</option>
        </select>
      </label>
      <label class="setting-row">
        <span>{{ labels.folders }}</span>
        <select :value="settings.expandFolders ? 'expanded' : 'collapsed'" @change="change({ expandFolders: $event.target.value === 'expanded' })">
          <option value="collapsed">{{ labels.collapsed }}</option>
          <option value="expanded">{{ labels.expanded }}</option>
        </select>
      </label>
    </template>

    <template v-else-if="section === 'omr'">
      <label class="setting-row">
        <span>{{ labels.history }}</span>
        <select :value="historyFilter" @change="change({ historyFilter: $event.target.value })">
          <option v-for="item in OMR_HISTORY_OPTIONS" :key="item.id" :value="item.id">{{ historyLabel(item) }}</option>
        </select>
      </label>
    </template>
    <slot />
  </div>
</template>

<style scoped>
.panel-settings select { max-width: 100%; }
.melody-options { display: flex; gap: .18rem; margin: .45rem 0 .62rem; padding: .2rem; background: var(--surface); border-radius: 8px; }
.melody-options button { flex: 1; padding: .45rem .25rem; border: 0; border-radius: 6px; background: transparent; color: var(--muted); font-size: .8rem; }
.melody-options button[aria-pressed=true] { color: var(--brand); background: var(--paper); box-shadow: var(--shadow); }
.melody-setting { display: grid; grid-template-columns: 1fr auto; gap: .18rem .45rem; margin-block: .65rem; font-size: .85rem; }
.melody-setting input { grid-column: 1 / -1; width: 100%; margin: 0; accent-color: var(--accent); }
.melody-value { color: var(--muted); font-variant-numeric: tabular-nums; }
</style>
