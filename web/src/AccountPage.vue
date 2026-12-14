<script setup>
import { computed, inject, ref, watch } from 'vue'
import { AudioLines, BookOpen, Check, CloudUpload, SlidersHorizontal, Sparkles, UserRound, Volume2 } from '@lucide/vue'
import PanelSettings from './PanelSettings.vue'

const props = defineProps({
  user: { type: Object, required: true },
  pageSettings: { type: Object, required: true },
  globalSettings: { type: Object, required: true },
  fontInfo: Object,
  saveProfile: { type: Function, required: true },
  saveSettings: { type: Function, required: true },
  uploadSoundFont: { type: Function, required: true },
  removeSoundFont: { type: Function, required: true },
  signOut: { type: Function, required: true },
})

const displayName = ref('')
const defaultRate = ref(1)
const contextWindow = ref(256000)
const working = ref(false)
const problem = ref('')
const language = inject('language', computed(() => document.documentElement.lang === 'zh-CN' ? 'zh' : 'en'))
const chinese = computed(() => language.value === 'zh')

const copy = computed(() => chinese.value ? {
  heading: '账户设置', signOut: '退出登录', profile: '个人资料', username: '用户名', displayName: '显示名称',
  saveProfile: '保存资料', save: '保存', playback: '全局设置', playbackSpeed: '默认播放速度', soundFont: '音色库',
  uploadFont: '上传音色库', builtinFont: '使用内置音色库', agent: 'MuseAgent', contextWindow: '上下文窗口',
  tokens: '令牌', contextHelp: '接近窗口上限时，MuseAgent 会压缩较早的对话内容。',
  reader: '读谱设置', melody: 'Melody 3D 设置', library: '曲库设置', omr: '识谱设置',
} : {
  heading: 'Account settings', signOut: 'Sign out', profile: 'Profile', username: 'Username', displayName: 'Display name',
  saveProfile: 'Save profile', save: 'Save', playback: 'Global settings', playbackSpeed: 'Default playback speed', soundFont: 'SoundFont',
  uploadFont: 'Upload SoundFont', builtinFont: 'Use built-in SoundFont', agent: 'MuseAgent', contextWindow: 'Context window',
  tokens: 'tokens', contextHelp: 'MuseAgent compacts earlier context as it approaches the window.',
  reader: 'Reader settings', melody: 'Melody 3D settings', library: 'Library settings', omr: 'OMR settings',
})

watch(() => props.user.displayName, value => { displayName.value = value || '' }, { immediate: true })
watch(() => props.globalSettings.rate, value => { defaultRate.value = value }, { immediate: true })
watch(() => props.pageSettings.agent?.contextWindow, value => { contextWindow.value = value ?? 256000 }, { immediate: true })

async function run(action) {
  working.value = true
  problem.value = ''
  try {
    await action()
  } catch (error) {
    problem.value = error.message
  } finally {
    working.value = false
  }
}

function updateRate() {
  return run(() => props.saveSettings('global', { rate: defaultRate.value }))
}

async function updateSettings(section, change) {
  problem.value = ''
  try {
    await props.saveSettings(section, change)
  } catch (error) {
    problem.value = error.message
  }
}

function chooseFont(event) {
  const [file] = event.target.files
  event.target.value = ''
  if (file) void run(() => props.uploadSoundFont(file))
}
</script>

<template>
  <main class="content-page account-page">
    <header class="page-heading">
      <h1>{{ copy.heading }}</h1>
      <button class="secondary" type="button" :disabled="working" @click="run(signOut)">{{ copy.signOut }}</button>
    </header>
    <p v-if="problem" class="account-problem" role="alert">{{ problem }}</p>
    <section class="setting-group" aria-labelledby="account-profile-heading">
      <h2 id="account-profile-heading"><UserRound :size="17" /> {{ copy.profile }}</h2>
      <div class="setting-row">
        <span>{{ copy.username }}</span><span class="account-value">{{ user.username }}</span>
      </div>
      <form class="setting-row profile-form" @submit.prevent="run(() => saveProfile(displayName.trim()))">
        <label for="account-display-name">{{ copy.displayName }}</label>
        <div class="profile-fields">
          <input id="account-display-name" v-model="displayName" maxlength="80" autocomplete="nickname" :disabled="working" />
          <button class="secondary" type="submit" :disabled="working || displayName.trim() === user.displayName">
            <Check :size="15" /> {{ copy.saveProfile }}
          </button>
        </div>
      </form>
    </section>
    <section class="setting-group" aria-labelledby="account-global-heading">
      <h2 id="account-global-heading"><SlidersHorizontal :size="17" /> {{ copy.playback }}</h2>
      <div class="setting-row">
        <label for="account-default-rate">{{ copy.playbackSpeed }}</label>
        <div class="inline-control account-speed">
          <input id="account-default-rate" v-model.number="defaultRate" type="range" min="0.5" max="2" step="0.05"
            :disabled="working" @change="updateRate" />
          <output for="account-default-rate">{{ Number(defaultRate.toFixed(2)) }}×</output>
        </div>
      </div>
      <div class="setting-row">
        <span>{{ copy.soundFont }} <small>{{ fontInfo?.name || 'TimGM6mb' }}</small></span>
        <div class="font-actions">
          <label class="secondary file-button"><CloudUpload :size="16" /> {{ copy.uploadFont }}<input type="file" accept=".sf2,.sf3" :disabled="working" @change="chooseFont" /></label>
          <button v-if="fontInfo" class="text-button" type="button" :disabled="working" @click="run(removeSoundFont)">{{ copy.builtinFont }}</button>
        </div>
      </div>
    </section>
    <section class="setting-group" aria-labelledby="account-agent-heading">
      <h2 id="account-agent-heading"><Sparkles :size="17" /> {{ copy.agent }}</h2>
      <form class="setting-row" @submit.prevent="run(() => saveSettings('agent', { contextWindow }))">
        <label for="account-context-window">{{ copy.contextWindow }} <small>{{ copy.tokens }}</small></label>
        <div class="profile-fields">
          <input id="account-context-window" v-model.number="contextWindow" type="number" min="1" step="1" required
            :disabled="working" aria-describedby="account-context-help" />
          <button class="secondary" type="submit" :disabled="working || contextWindow === pageSettings.agent?.contextWindow">{{ copy.save }}</button>
        </div>
      </form>
      <p id="account-context-help" class="setting-help">{{ copy.contextHelp }}</p>
    </section>
    <section class="setting-group" aria-labelledby="account-reader-heading">
      <h2 id="account-reader-heading"><BookOpen :size="17" /> {{ copy.reader }}</h2>
      <PanelSettings section="reader" :settings="pageSettings.reader" @change="updateSettings('reader', $event)" />
    </section>
    <section class="setting-group" aria-labelledby="account-melody-heading">
      <h2 id="account-melody-heading"><AudioLines :size="17" /> {{ copy.melody }}</h2>
      <PanelSettings section="melody" :settings="pageSettings.melody" @change="updateSettings('melody', $event)" />
    </section>
    <section class="setting-group" aria-labelledby="account-library-heading">
      <h2 id="account-library-heading"><BookOpen :size="17" /> {{ copy.library }}</h2>
      <PanelSettings section="library" :settings="pageSettings.library" @change="updateSettings('library', $event)" />
    </section>
    <section class="setting-group" aria-labelledby="account-omr-heading">
      <h2 id="account-omr-heading"><Volume2 :size="17" /> {{ copy.omr }}</h2>
      <PanelSettings section="omr" :settings="pageSettings.omr" @change="updateSettings('omr', $event)" />
    </section>
  </main>
</template>

<style scoped>
.account-page { max-width: 48rem; }
.account-problem { margin-bottom: .9rem; color: var(--danger, #e47772); font-size: .86rem; }
.account-speed output { min-width: 2.8em; text-align: right; font-variant-numeric: tabular-nums; }
.account-value { color: var(--muted); font-variant-numeric: tabular-nums; }
.setting-help { margin: .1rem 0 .6rem; color: var(--muted); font-size: .82rem; }
.profile-fields, .font-actions { display: flex; align-items: center; gap: .55rem; flex-wrap: wrap; }
.profile-fields input { width: min(14rem, 100%); background: var(--surface); border: 1px solid var(--line); border-radius: 8px; color: var(--text); padding: .5rem .55rem; }
.profile-fields .secondary { display: inline-flex; align-items: center; gap: .4rem; }
.profile-fields button.secondary:hover { color: var(--brand); }
.font-actions .file-button { display: inline-flex; align-items: center; gap: .4rem; padding: .45rem .65rem; min-height: 36px; font-size: .81rem; }
.font-actions .file-button:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
@media (max-width: 560px) {
  .account-page .page-heading { align-items: center; }
  .account-page .setting-group { padding-inline: .9rem; }
  .account-page .setting-row:has(.account-speed) { align-items: flex-start; }
}
</style>
