<script setup>
import { computed } from 'vue'
import { CAMERA_CONTROLS, CAMERA_PRESETS, DEFAULT_CAMERA_VIEW, cameraView } from './melodyView.js'
import { LIBRARY_COLLECTIONS, OMR_HISTORY_OPTIONS, READER_DEFAULTS } from './panelSettings.js'

const props = defineProps({
  section: { type: String, required: true },
  settings: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['change'])
const reader = computed(() => ({ ...READER_DEFAULTS, ...props.settings }))
const layout = computed(() => props.settings.layout === 'line' ? 'line' : 'pages')
const view = computed(() => cameraView(props.settings))
const collection = computed(() => LIBRARY_COLLECTIONS.find(item => item.id === props.settings.collection)?.id ?? 'full')
const historyFilter = computed(() => OMR_HISTORY_OPTIONS.find(item => item.id === props.settings.historyFilter)?.id ?? 'all')

function change(patch) {
  emit('change', patch)
}
</script>

<template>
  <div class="panel-settings">
    <template v-if="section === 'reader'">
      <label class="setting-row">
        <span>Show Humdrum source</span>
        <input :checked="reader.showSource" class="switch" type="checkbox" @change="change({ showSource: $event.target.checked })" />
      </label>
      <label class="setting-row">
        <span>Compact Kern notation</span>
        <input :checked="reader.compactSource" class="switch" type="checkbox" @change="change({ compactSource: $event.target.checked })" />
      </label>
      <label class="setting-row">
        <span>Page layout</span>
        <select :value="reader.breaks" @change="change({ breaks: $event.target.value })">
          <option value="source">Original when available</option>
          <option value="auto">Automatic</option>
          <option value="line">System breaks</option>
          <option value="none">Continuous</option>
        </select>
      </label>
      <label class="setting-row">
        <span>Reading direction</span>
        <select :value="reader.readingMode" @change="change({ readingMode: $event.target.value })">
          <option value="scroll">Vertical scroll</option>
          <option value="page">Horizontal paging</option>
        </select>
      </label>
      <label class="setting-row">
        <span>Pages per row</span>
        <select :value="reader.pagesPerRow" @change="change({ pagesPerRow: Number($event.target.value) })">
          <option v-for="count in 4" :key="count" :value="count">{{ count }}</option>
        </select>
      </label>
    </template>

    <template v-else-if="section === 'melody'">
      <label class="setting-row">
        <span>Show Humdrum source</span>
        <input :checked="settings.showSource === true" class="switch" type="checkbox" @change="change({ showSource: $event.target.checked })" />
      </label>
      <label class="setting-row">
        <span>Score layout</span>
        <select :value="layout" @change="change({ layout: $event.target.value })">
          <option value="pages">Original pages</option>
          <option value="line">Single line</option>
        </select>
      </label>
      <div class="melody-options" role="group" aria-label="Camera presets">
        <button v-for="preset in CAMERA_PRESETS" :key="preset.label" type="button"
          :aria-pressed="Object.entries(preset.view).every(([key, value]) => view[key] === value)"
          @click="change(preset.view)">{{ preset.label }}</button>
      </div>
      <label v-for="{ key, label, range, unit, step } in CAMERA_CONTROLS" :key="key" class="melody-setting">
        <span>{{ label }}</span>
        <span class="melody-value" aria-hidden="true">{{ view[key] }}{{ unit }}</span>
        <input type="range" :min="range.min" :max="range.max" :step="step" :value="view[key]" :aria-label="label"
          :aria-valuetext="view[key] + unit" @input="change({ [key]: $event.target.valueAsNumber })" />
      </label>
      <label class="setting-row">
        <span>Background light</span>
        <select :value="view.backgroundLight" @change="change({ backgroundLight: $event.target.value })">
          <option value="overhead">Overhead directional light</option>
          <option value="camera">Focus point light</option>
        </select>
      </label>
      <button class="text-button" type="button" @click="change(DEFAULT_CAMERA_VIEW)">Reset view</button>
    </template>

    <template v-else-if="section === 'library'">
      <label class="setting-row">
        <span>Default collection</span>
        <select :value="collection" @change="change({ collection: $event.target.value })">
          <option v-for="item in LIBRARY_COLLECTIONS" :key="item.id" :value="item.id">{{ item.name }}</option>
        </select>
      </label>
      <label class="setting-row">
        <span>Folders on opening a collection</span>
        <select :value="settings.expandFolders ? 'expanded' : 'collapsed'" @change="change({ expandFolders: $event.target.value === 'expanded' })">
          <option value="collapsed">Collapsed</option>
          <option value="expanded">Expanded</option>
        </select>
      </label>
    </template>

    <template v-else-if="section === 'omr'">
      <label class="setting-row">
        <span>Default review view</span>
        <select :value="settings.viewerMode === 'source' ? 'source' : 'score'" @change="change({ viewerMode: $event.target.value })">
          <option value="score">Score</option>
          <option value="source">Kern</option>
        </select>
      </label>
      <label class="setting-row">
        <span>Show in conversion history</span>
        <select :value="historyFilter" @change="change({ historyFilter: $event.target.value })">
          <option v-for="item in OMR_HISTORY_OPTIONS" :key="item.id" :value="item.id">{{ item.label }}</option>
        </select>
      </label>
    </template>
    <slot />
  </div>
</template>

<style scoped>
.panel-settings select { max-width: 100%; }
.melody-options { display: flex; gap: .18rem; margin: .45rem 0 .62rem; padding: .15rem; background: #eff3f8; border-radius: 8px; }
.melody-options button { flex: 1; padding: .45rem .25rem; border: 0; border-radius: 6px; background: transparent; color: var(--muted); font-size: .8rem; }
.melody-options button[aria-pressed=true] { color: var(--brand); background: #fff; box-shadow: 0 1px 4px #122b4a25; }
.melody-setting { display: grid; grid-template-columns: 1fr auto; gap: .18rem .45rem; margin-block: .65rem; font-size: .85rem; }
.melody-setting input { grid-column: 1 / -1; width: 100%; margin: 0; accent-color: var(--accent); }
.melody-value { color: var(--muted); font-variant-numeric: tabular-nums; }
</style>
