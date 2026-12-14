<script setup>
import { computed, inject, onBeforeUnmount, ref, watch } from 'vue'
import { History, RotateCcw, X } from '@lucide/vue'
import { lineChanges } from './kernReview.js'

const props = defineProps({
  endpoint: String, title: String, paged: Boolean, restore: Function, restoreDisabled: Boolean, emptyMessage: String,
})
const language = inject('language')
const zh = computed(() => language?.value === 'zh')
const emptyHistoryMessage = computed(() => {
  if (!zh.value) return props.emptyMessage
  return {
    'History appears after recognition or the first saved correction.': '识谱完成或首次保存校订后，版本历史会显示在这里。',
    'Save this score to My Library to start its version history.': '将乐谱保存到我的曲库后，即可查看版本历史。',
  }[props.emptyMessage] || props.emptyMessage
})
const dialog = ref(null)
const versions = ref([])
const from = ref(0)
const to = ref(0)
const part = ref(null)
const comparison = ref(null)
const view = ref('diff')
const loading = ref(false)
const comparing = ref(false)
const restoring = ref(false)
const problem = ref('')
let listRequest
let compareRequest

const labels = {
  initial: 'Starting version', recognition: 'Transcoda recognition', before: 'Before change',
  save: 'Save', save_all: 'Save all drafts', apply: 'Apply suggestion', apply_project: 'Apply project review',
  review: 'Mark reviewed', restore: 'Restore',
}
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const head = computed(() => versions.value[0]?.number || 0)
const before = computed(() => comparison.value?.before?.text ?? '')
const after = computed(() => comparison.value?.after?.text ?? '')
const changedPages = computed(() => comparison.value?.changed ?? [])
const chunks = computed(() => {
  if (view.value !== 'diff' || !comparison.value) return []
  let beforeLine = 1
  let afterLine = 1
  return lineChanges(before.value, after.value).flatMap(change => {
    const kind = change.added ? 'added' : change.removed ? 'removed' : 'context'
    const lines = change.value.replace(/\n$/, '').split('\n')
    const count = change.count ?? lines.length
    const start = { before: beforeLine, after: afterLine }
    if (!change.added) beforeLine += count
    if (!change.removed) afterLine += count
    if (!change.value) return []
    const render = (entries, offset) => ({ kind, before: change.added ? '' : start.before + offset,
      after: change.removed ? '' : start.after + offset, content: entries.join('\n') })
    if (kind !== 'context' || count <= 8) return [render(lines, 0)]
    return [render(lines.slice(0, 3), 0), { kind: 'gap', content: `${count - 6} unchanged lines` },
      render(lines.slice(-3), count - 3)]
  })
})

async function request(url, options) {
  const response = await fetch(url, options)
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : (zh.value ? '无法加载版本历史。' : 'Could not load version history.'))
  return data
}

function select(item) {
  to.value = item.number
  from.value = versions.value.find(version => version.number < item.number)?.number || 0
  part.value = null
}

async function load() {
  listRequest?.abort()
  const controller = new AbortController()
  listRequest = controller
  problem.value = ''
  versions.value = []
  to.value = 0
  comparison.value = null
  view.value = 'diff'
  if (!props.endpoint) return
  loading.value = true
  try {
    const result = await request(props.endpoint, { signal: controller.signal })
    if (controller.signal.aborted) return
    versions.value = result.versions
    if (versions.value.length) select(versions.value[0])
  } catch (error) {
    if (!controller.signal.aborted) problem.value = error.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

function open() {
  dialog.value.showModal()
  void load()
}

function close() {
  if (restoring.value) return
  dialog.value.close()
}

async function compare() {
  compareRequest?.abort()
  comparison.value = null
  if (!props.endpoint || !to.value) return
  const controller = new AbortController()
  compareRequest = controller
  const query = new URLSearchParams({ base: from.value, target: to.value })
  if (props.paged && part.value) query.set('part', part.value)
  comparing.value = true
  problem.value = ''
  try {
    const result = await request(props.endpoint + '/compare?' + query, { signal: controller.signal })
    if (!controller.signal.aborted) comparison.value = result
  } catch (error) {
    if (!controller.signal.aborted) problem.value = error.message
  } finally {
    if (!controller.signal.aborted) comparing.value = false
  }
}

async function restoreSelected() {
  if (restoring.value || props.restoreDisabled || !props.restore || !to.value || to.value === head.value) return
  const selected = to.value
  if (!window.confirm(zh.value ? `恢复到版本 v${selected}？这会创建一个新版本。` : `Restore version ${selected}? This will create a new version.`)) return
  restoring.value = true
  problem.value = ''
  try {
    await props.restore(selected, head.value)
    await load()
  } catch (error) {
    problem.value = error.message
  } finally {
    restoring.value = false
  }
}

watch([from, to, part], compare)
onBeforeUnmount(() => {
  listRequest?.abort()
  compareRequest?.abort()
})
defineExpose({ open })
</script>

<template>
  <dialog ref="dialog" class="history-dialog" :aria-label="zh ? '版本历史' : 'Version history'" @cancel="restoring && $event.preventDefault()">
    <header class="history-heading">
      <div><h2><History :size="19" /> {{ zh ? '版本历史' : 'Version history' }}</h2><p>{{ title }}</p></div>
      <button type="button" class="icon-button" :title="zh ? '关闭历史记录' : 'Close history'" :aria-label="zh ? '关闭历史记录' : 'Close history'" :disabled="restoring" @click="close"><X :size="18" /></button>
    </header>
    <p v-if="problem" class="history-message history-error" role="alert">{{ problem }}</p>
    <p v-if="loading" class="history-message" role="status">{{ zh ? '正在加载版本历史…' : 'Loading history…' }}</p>
    <p v-else-if="!versions.length && !problem" class="history-message">{{ emptyHistoryMessage }}</p>
    <div v-else-if="versions.length" class="history-content">
      <nav class="history-list" :aria-label="zh ? '版本列表' : 'Versions'">
        <button v-for="item in versions" :key="item.number" type="button" class="history-version"
          :aria-current="item.number === to ? 'true' : undefined" :disabled="restoring" @click="select(item)">
          <strong>v{{ item.number }} · {{ zh ? ({ initial: '初始版本', recognition: 'Transcoda 识谱', before: '修改前', save: '保存', save_all: '保存全部草稿', apply: '应用建议', apply_project: '应用校订', review: '标记已校阅', restore: '恢复' }[item.action] || item.action) : labels[item.action] || item.action }}<template v-if="item.restored_from"> v{{ item.restored_from }}</template></strong>
          <time :datetime="item.created_at">{{ dateFormat.format(new Date(item.created_at)) }}</time>
          <small v-if="paged">{{ item.changed.length }} {{ zh ? '页已修改' : item.changed.length === 1 ? 'page changed' : 'pages changed' }}</small>
        </button>
      </nav>
      <section class="history-detail" :aria-label="zh ? '比较版本' : 'Compare versions'">
        <div class="history-controls">
          <label>{{ zh ? '从' : 'From' }} <select v-model.number="from" :disabled="restoring" @change="part = null">
            <option :value="0">{{ zh ? '空白' : 'Empty' }}</option>
            <option v-for="item in versions" :key="item.number" :value="item.number">v{{ item.number }}</option>
          </select></label>
          <label>{{ zh ? '至' : 'To' }} <select v-model.number="to" :disabled="restoring" @change="part = null">
            <option v-for="item in versions" :key="item.number" :value="item.number">v{{ item.number }}</option>
          </select></label>
          <label v-if="paged && changedPages.length">{{ zh ? '页码' : 'Page' }} <select :value="comparison.part" :disabled="restoring" @change="part = Number($event.target.value)">
            <option v-for="number in changedPages" :key="number" :value="number">{{ number }}</option>
          </select></label>
          <div class="history-modes" :aria-label="zh ? '比较视图' : 'Comparison view'">
            <button v-for="mode in ['diff', 'before', 'after']" :key="mode" type="button" class="secondary"
              :aria-pressed="view === mode" @click="view = mode">{{ zh ? ({ diff: '差异', before: '修改前', after: '修改后' }[mode]) : { diff: 'Diff', before: 'Before', after: 'After' }[mode] }}</button>
          </div>
        </div>
        <p v-if="comparing" class="history-message" role="status">{{ zh ? '正在加载比较结果…' : 'Loading comparison…' }}</p>
        <template v-else-if="comparison">
          <div v-if="paged && comparison.part && before === after && changedPages.length" class="history-message">
            <p v-if="comparison.before?.reviewed !== comparison.after?.reviewed">
              {{ zh ? '校阅状态已更新为' : 'Review status changed to' }} {{ zh ? comparison.after?.reviewed ? '已校阅' : '未校阅' : comparison.after?.reviewed ? 'reviewed' : 'unreviewed' }}.
            </p>
            <p v-if="comparison.before?.proofreading_note !== comparison.after?.proofreading_note">
              {{ comparison.after?.proofreading_note || (zh ? '已移除校订说明。' : 'Proofreading note removed.') }}
            </p>
          </div>
          <p v-if="view === 'diff' && before === after" class="history-message">{{ zh ? '没有 Kern 修改。' : 'No Kern changes.' }}</p>
          <div v-else-if="view === 'diff'" class="history-diff" tabindex="0" :aria-label="zh ? 'Kern 修改内容' : 'Kern changes'">
            <div v-for="(chunk, index) in chunks" :key="index" class="history-hunk" :data-kind="chunk.kind">
              <span v-if="chunk.kind !== 'gap'" aria-hidden="true">{{ chunk.before }} {{ chunk.after }} {{ chunk.kind === 'added' ? '+' : chunk.kind === 'removed' ? '−' : '' }}</span>
              <pre>{{ chunk.content }}</pre>
            </div>
          </div>
          <pre v-else class="history-source" tabindex="0" :aria-label="zh ? (view === 'before' ? '修改前 Kern' : '修改后 Kern') : view === 'before' ? 'Before Kern' : 'After Kern'">{{ view === 'before' ? before : after }}</pre>
        </template>
      </section>
    </div>
    <footer v-if="versions.length" class="history-footer">
      <span v-if="restoreDisabled">{{ zh ? '恢复前请保存草稿并完成待处理的校订。' : 'Save drafts and resolve pending reviews before restoring.' }}</span>
      <button type="button" class="primary" :disabled="restoreDisabled || restoring || !to || to === head" @click="restoreSelected">
        <RotateCcw :size="16" /> {{ zh ? (restoring ? '正在恢复…' : '恢复到 v' + to) : restoring ? 'Restoring…' : 'Restore v' + to }}
      </button>
    </footer>
  </dialog>
</template>

<style scoped>
.history-dialog { width: min(74rem, calc(100vw - 2rem)); max-width: none; max-height: min(84dvh, 56rem); padding: 0; overflow: hidden; background: var(--paper); color: var(--text); border-color: var(--line); border-radius: 16px; box-shadow: var(--shadow); }
.history-dialog[open] { display: flex; flex-direction: column; }
.history-heading, .history-footer { display: flex; align-items: center; justify-content: space-between; gap: .8rem; padding: .7rem .9rem; }
.history-heading { border-bottom: 1px solid var(--line); }
.history-heading h2 { display: flex; align-items: center; gap: .45rem; font-size: 1rem; }
.history-heading p, .history-footer span { color: var(--muted); font-size: .8rem; }
.history-content { display: grid; grid-template-columns: minmax(11rem, 23%) minmax(0, 1fr); min-height: 0; }
.history-list { overflow: auto; border-right: 1px solid var(--line); background: var(--bg); }
.history-version { display: grid; width: 100%; text-align: left; gap: .18rem; padding: .7rem .8rem; border: 0; border-bottom: 1px solid var(--line); background: transparent; font-size: .83rem; }
.history-version[aria-current] { background: var(--pale); box-shadow: inset 3px 0 var(--brand); color: var(--brand); }
.history-version time, .history-version small { color: var(--muted); font-size: .72rem; }
.history-detail { min-height: min(50dvh, 27rem); display: flex; flex-direction: column; min-width: 0; overflow: hidden; }
.history-controls { display: flex; flex-wrap: wrap; gap: .45rem .7rem; align-items: center; padding: .65rem; border-bottom: 1px solid var(--line); font-size: .78rem; }
.history-controls label { display: flex; align-items: center; gap: .28rem; }
.history-controls select { padding: .25rem; }
.history-modes { display: flex; gap: .2rem; margin-left: auto; }
.history-modes .secondary { min-height: 30px; padding: .24rem .52rem; }
.history-modes [aria-pressed="true"] { color: var(--brand); background: var(--pale); }
.history-message { margin: .65rem .85rem; font-size: .85rem; color: var(--muted); }
.history-error { color: var(--danger); }
.history-diff, .history-source { margin: 0; overflow: auto; flex: 1; background: var(--bg); color: var(--text); font: .79rem/1.52 ui-monospace, monospace; tab-size: 4; }
.history-source { padding: .6rem .8rem; white-space: pre; }
.history-hunk { display: grid; grid-template-columns: 6rem max-content; min-width: max-content; }
.history-hunk pre { font: inherit; margin: 0; padding-right: .7rem; }
.history-hunk span { color: var(--muted); white-space: pre; text-align: right; padding-right: .8rem; }
.history-hunk[data-kind="added"] { background: color-mix(in srgb, var(--success) 17%, var(--bg)); color: var(--success); }
.history-hunk[data-kind="removed"] { background: color-mix(in srgb, var(--danger) 17%, var(--bg)); color: var(--danger); }
.history-hunk[data-kind="gap"] { display: block; background: var(--pale); color: var(--muted); padding-left: .8rem; }
.history-footer { justify-content: flex-end; border-top: 1px solid var(--line); }
@media (max-width: 640px) {
  .history-content { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); }
  .history-list { display: flex; border-right: 0; border-bottom: 1px solid var(--line); }
  .history-version { width: auto; white-space: nowrap; border-right: 1px solid var(--line); }
  .history-detail { min-height: 0; height: min(48dvh, 24rem); }
}
</style>
