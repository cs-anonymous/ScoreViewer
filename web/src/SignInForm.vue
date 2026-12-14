<script setup>
import { ref } from 'vue'

const props = defineProps({
  changeSession: { type: Function, required: true },
  copy: { type: Object, default: null },
})

const registering = ref(false)
const username = ref('')
const password = ref('')
const working = ref(false)
const problem = ref('')

async function authenticate() {
  working.value = true
  problem.value = ''
  try {
    await props.changeSession(registering.value ? 'register' : 'login', {
      username: username.value.trim(),
      password: password.value,
    })
  } catch (error) {
    problem.value = props.copy?.authErrors[error.message] || props.copy?.authError || error.message
  } finally {
    working.value = false
  }
}

function changeMode() {
  registering.value = !registering.value
  password.value = ''
  problem.value = ''
}
</script>

<template>
  <form class="sign-in-form" @submit.prevent="authenticate">
    <label><span>{{ copy?.username || 'Username' }}</span>
      <input v-model="username" required minlength="3" maxlength="40" autocomplete="username" autocapitalize="none"
        :spellcheck="false" :disabled="working" :aria-description="copy?.usernamePattern" />
    </label>
    <label><span>{{ copy?.password || 'Password' }}</span>
      <input v-model="password" type="password" required :minlength="registering ? 8 : 1" maxlength="128"
        :autocomplete="registering ? 'new-password' : 'current-password'" :disabled="working" />
    </label>
    <p v-if="problem" role="alert">{{ problem }}</p>
    <button class="primary" type="submit" :disabled="working">{{ registering ? (copy?.register || 'Register') : (copy?.signIn || 'Sign in') }}</button>
    <button class="text-button" type="button" :disabled="working" @click="changeMode">{{ registering ? (copy?.back || 'Back to sign in') : (copy?.create || 'Create account') }}</button>
  </form>
</template>

<style scoped>
.sign-in-form { display: grid; gap: .9rem; width: 100%; }
.sign-in-form label { font-size: .86rem; font-weight: 600; }
.sign-in-form input { display: block; width: 100%; margin-top: .35rem; padding: .6rem; color: inherit; background: #f7f9fd; border: 1px solid #d9e2ef; border-radius: 8px; }
.sign-in-form p[role=alert] { font-size: .86rem; color: #853b20; }
.sign-in-form .text-button { justify-self: center; }
</style>
