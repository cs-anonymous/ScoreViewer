<script setup>
import { ref, watch } from 'vue'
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
      <h1>Account</h1>
      <button class="secondary" type="button" :disabled="working" @click="run(signOut)">Sign out</button>
    </header>
    <p v-if="problem" class="account-problem" role="alert">{{ problem }}</p>
    <section class="setting-group" aria-labelledby="account-profile-heading">
      <h2 id="account-profile-heading">Profile</h2>
      <div class="setting-row">
        <span>Username</span><span>{{ user.username }}</span>
      </div>
      <form class="setting-row profile-form" @submit.prevent="run(() => saveProfile(displayName.trim()))">
        <label for="account-display-name">Display name</label>
        <div class="profile-fields">
          <input id="account-display-name" v-model="displayName" maxlength="80" autocomplete="nickname" :disabled="working" />
          <button class="secondary" type="submit" :disabled="working || displayName.trim() === user.displayName">Save profile</button>
        </div>
      </form>
    </section>
    <section class="setting-group" aria-labelledby="account-global-heading">
      <h2 id="account-global-heading">Global settings</h2>
      <div class="setting-row">
        <label for="account-default-rate">Default playback speed</label>
        <div class="inline-control account-speed">
          <input id="account-default-rate" v-model.number="defaultRate" type="range" min="0.5" max="2" step="0.05"
            :disabled="working" @change="updateRate" />
          <output for="account-default-rate">{{ Number(defaultRate.toFixed(2)) }}×</output>
        </div>
      </div>
      <div class="setting-row">
        <span>SoundFont <small>{{ fontInfo?.name || 'TimGM6mb' }}</small></span>
        <div class="font-actions">
          <label class="secondary file-button">Upload SoundFont<input type="file" accept=".sf2,.sf3" :disabled="working" @change="chooseFont" /></label>
          <button v-if="fontInfo" class="text-button" type="button" :disabled="working" @click="run(removeSoundFont)">Use built-in SoundFont</button>
        </div>
      </div>
    </section>
    <section class="setting-group" aria-labelledby="account-agent-heading">
      <h2 id="account-agent-heading">MuseAgent settings</h2>
      <form class="setting-row" @submit.prevent="run(() => saveSettings('agent', { contextWindow }))">
        <label for="account-context-window">Context window <small>tokens</small></label>
        <div class="profile-fields">
          <input id="account-context-window" v-model.number="contextWindow" type="number" min="1" step="1" required
            :disabled="working" aria-describedby="account-context-help" />
          <button class="secondary" type="submit" :disabled="working || contextWindow === pageSettings.agent?.contextWindow">Save</button>
        </div>
      </form>
      <p id="account-context-help" class="setting-help">MuseAgent compacts earlier context as it approaches the window.</p>
    </section>
    <section class="setting-group" aria-labelledby="account-reader-heading">
      <h2 id="account-reader-heading">Reader settings</h2>
      <PanelSettings section="reader" :settings="pageSettings.reader" @change="updateSettings('reader', $event)" />
    </section>
    <section class="setting-group" aria-labelledby="account-melody-heading">
      <h2 id="account-melody-heading">Melody settings</h2>
      <PanelSettings section="melody" :settings="pageSettings.melody" @change="updateSettings('melody', $event)" />
    </section>
    <section class="setting-group" aria-labelledby="account-library-heading">
      <h2 id="account-library-heading">Library settings</h2>
      <PanelSettings section="library" :settings="pageSettings.library" @change="updateSettings('library', $event)" />
    </section>
    <section class="setting-group" aria-labelledby="account-omr-heading">
      <h2 id="account-omr-heading">OMR settings</h2>
      <PanelSettings section="omr" :settings="pageSettings.omr" @change="updateSettings('omr', $event)" />
    </section>
  </main>
</template>

<style scoped>
.account-page { max-width: 48rem; }
.account-problem { margin-bottom: .9rem; color: #853b20; font-size: .86rem; }
.account-speed output { min-width: 2.8em; text-align: right; font-variant-numeric: tabular-nums; }
.setting-help { margin: .1rem 0 .6rem; color: var(--muted); font-size: .82rem; }
.profile-fields, .font-actions { display: flex; align-items: center; gap: .55rem; flex-wrap: wrap; }
.profile-fields input { width: min(14rem, 100%); background: #f7f9fd; border: 1px solid #d9e2ef; border-radius: 8px; color: #273c59; padding: .5rem .55rem; }
.font-actions .file-button:focus-within { outline: 2px solid var(--accent); outline-offset: 2px; }
</style>
