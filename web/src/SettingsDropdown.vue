<script setup>
import { computed, inject, onBeforeUnmount, ref, useId, watch } from 'vue'
import { Settings2 } from '@lucide/vue'

const props = defineProps({
  title: { type: String, required: true },
  routeKey: String,
})
const language = inject('language', computed(() => document.documentElement.lang === 'zh-CN' ? 'zh' : 'en'))
const chinese = computed(() => language.value === 'zh')
const titleLabels = {
  'Reader settings': '读谱设置',
  'Melody settings': 'Melody 3D 设置',
  'Library settings': '曲库设置',
  'OMR settings': '识谱设置',
}
const displayTitle = computed(() => chinese.value ? titleLabels[props.title] ?? props.title : props.title)
const root = ref(null)
const trigger = ref(null)
const open = ref(false)
const panelId = useId()
const headingId = useId()
let listeners

function close() {
  listeners?.abort()
  listeners = undefined
  open.value = false
}

function closeOutside(event) {
  if (!event.composedPath().includes(root.value)) close()
}

function dismissWithEscape(event) {
  if (event.key !== 'Escape') return
  event.preventDefault()
  close()
  trigger.value?.focus()
}

function listenInFrame(frame) {
  const frameDocument = frame.contentDocument
  if (!frameDocument || !listeners) return
  const options = { capture: true, signal: listeners.signal }
  frameDocument.addEventListener('pointerdown', closeOutside, options)
  frameDocument.addEventListener('keydown', dismissWithEscape, options)
}

function frameLoaded(event) {
  if (event.target instanceof HTMLIFrameElement) listenInFrame(event.target)
}

function toggle() {
  if (open.value) {
    close()
    return
  }
  open.value = true
  listeners = new AbortController()
  const options = { capture: true, signal: listeners.signal }
  document.addEventListener('pointerdown', closeOutside, options)
  document.addEventListener('keydown', dismissWithEscape, options)
  document.addEventListener('load', frameLoaded, options)
  document.querySelectorAll('iframe').forEach(listenInFrame)
}

watch(() => props.routeKey, close)
onBeforeUnmount(close)
</script>

<template>
  <div ref="root" class="settings-anchor" :class="{ 'settings-open': open }">
    <button ref="trigger" type="button" class="icon-button" :title="displayTitle" :aria-label="displayTitle"
      :aria-expanded="open" :aria-controls="panelId" @click="toggle">
      <Settings2 :size="20" />
    </button>
    <section v-if="open" :id="panelId" class="settings-dropdown" :aria-labelledby="headingId">
      <h2 :id="headingId">{{ displayTitle }}</h2>
      <slot :close="close" />
    </section>
  </div>
</template>

<style scoped>
.settings-anchor { position: relative; }
.settings-anchor > button[aria-expanded=true] { background: var(--pale); color: var(--brand); }
.settings-dropdown {
  position: absolute; right: 0; top: calc(100% + .45rem);
  width: min(23rem, calc(100vw - 2rem)); max-height: calc(100dvh - 5rem);
  overflow: auto; overscroll-behavior: contain; padding: .8rem 1rem .9rem;
  color: var(--text); background: var(--paper); border: 1px solid var(--line); border-radius: 14px;
  box-shadow: var(--shadow);
}
.settings-dropdown h2 { margin-bottom: .55rem; font-size: .94rem; font-weight: 690; }
.settings-dropdown :deep(.setting-row) { min-height: 44px; font-size: .84rem; }
.settings-dropdown :deep(.setting-row select) { padding: .35rem .45rem; }
:global(.app-header:has(.settings-open)) { z-index: 4; }
@media (max-width: 600px) {
  .settings-anchor { position: static; }
  .settings-dropdown { top: calc(100% + .25rem); right: .7rem; }
}
</style>
