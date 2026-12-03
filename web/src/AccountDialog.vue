<script setup>
import { ref, watch } from 'vue'
import { X } from '@lucide/vue'

const props = defineProps({
  user: Object,
  globalSettings: { type: Object, required: true },
  fontInfo: Object,
  changeSession: { type: Function, required: true },
  saveProfile: { type: Function, required: true },
  saveGlobal: { type: Function, required: true },
  uploadSoundFont: { type: Function, required: true },
  removeSoundFont: { type: Function, required: true },
})

const panel = ref(null)
const registering = ref(false)
const username = ref('')
const password = ref('')
const displayName = ref('')
const working = ref(false)
const problem = ref('')

watch(() => props.user, user => { displayName.value = user?.displayName || '' })

function open() {
  problem.value = ''
  password.value = ''
  panel.value.showModal()
}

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

function authenticate() {
  const credentials = { username: username.value.trim(), password: password.value }
  if (registering.value) credentials.displayName = displayName.value.trim()
  return run(async () => {
    await props.changeSession(registering.value ? 'register' : 'login', credentials)
    password.value = ''
  })
}

function signOut() {
  return run(async () => {
    await props.changeSession('logout')
    registering.value = false
    username.value = ''
    password.value = ''
  })
}

function chooseFont(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (file) void run(() => props.uploadSoundFont(file))
}

function changeMode() {
  registering.value = !registering.value
  problem.value = ''
}

defineExpose({ open })
</script>

<template>
  <dialog ref="panel" class="account-dialog" aria-labelledby="account-heading" @cancel.prevent="!working && panel.close()">
    <header class="recordings-heading">
      <h2 id="account-heading">{{ user ? 'Account' : registering ? 'Create an account' : 'Sign in' }}</h2>
      <button class="icon-button" type="button" aria-label="Close account" :disabled="working" @click="panel.close()"><X :size="18" /></button>
    </header>

    <form v-if="!user" @submit.prevent="authenticate">
      <label>Username<input v-model="username" required minlength="3" maxlength="40" autocomplete="username" /></label>
      <label v-if="registering">Display name<input v-model="displayName" maxlength="80" autocomplete="nickname" /></label>
      <label>Password<input v-model="password" type="password" required :minlength="registering ? 8 : 1" maxlength="128"
        :autocomplete="registering ? 'new-password' : 'current-password'" /></label>
      <p v-if="problem" role="alert">{{ problem }}</p>
      <div class="dialog-actions">
        <button class="text-button" type="button" :disabled="working" @click="changeMode">{{ registering ? 'Back to sign in' : 'Create account' }}</button>
        <button class="primary" type="submit" :disabled="working">{{ registering ? 'Register' : 'Sign in' }}</button>
      </div>
    </form>

    <template v-else>
      <form @submit.prevent="run(() => saveProfile(displayName.trim()))">
        <p>{{ user.username }}</p>
        <label>Display name<input v-model="displayName" maxlength="80" autocomplete="nickname" /></label>
        <button class="secondary" type="submit" :disabled="working || displayName === user.displayName">Save profile</button>
      </form>
      <section class="account-playback" aria-labelledby="account-playback-heading">
        <h3 id="account-playback-heading">Playback defaults</h3>
        <label class="setting-row account-speed">
          <span>Default speed</span>
          <input type="range" min="0.5" max="2" step="0.05" :value="globalSettings.rate" :disabled="working"
            @change="run(() => saveGlobal({ rate: Number($event.target.value) }))" />
          <output>{{ Number(globalSettings.rate.toFixed(2)) }}×</output>
        </label>
        <div class="setting-row">
          <span>SoundFont <small>{{ fontInfo?.name || 'TimGM6mb' }}</small></span>
          <label class="secondary file-button">Upload SoundFont<input type="file" accept=".sf2,.sf3" :disabled="working" @change="chooseFont" /></label>
        </div>
        <button v-if="fontInfo" class="text-button" type="button" :disabled="working" @click="run(removeSoundFont)">Use built-in SoundFont</button>
      </section>
      <p v-if="problem" role="alert">{{ problem }}</p>
      <div class="dialog-actions"><button class="secondary" type="button" :disabled="working" @click="signOut">Sign out</button></div>
    </template>
  </dialog>
</template>

<style scoped>
.account-dialog[open] { display: grid; gap: .85rem; }
.account-dialog form > button { justify-self: start; }
.account-playback h3 { margin: 0 0 .45rem; font-size: .95rem; }
.account-speed input { flex: 1; width: auto; min-width: 0; }
.account-speed output { min-width: 2.8em; text-align: right; }
.file-button { min-height: 34px; }
</style>
