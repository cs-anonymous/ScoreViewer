import { computed, ref, shallowRef } from 'vue'

function stored(key, fallback = {}) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback
  } catch {
    return fallback
  }
}

function guestPreferences() {
  const saved = stored('scoreviewer-guest-settings', null)
  if (saved) return saved
  const { rate, ...reader } = stored('scoreviewer-preferences')
  return {
    global: { rate },
    reader,
    melody: { ...stored('scoreviewer-melody-view'), layout: localStorage.getItem('scoreviewer-melody-layout') },
  }
}

export function useAccount() {
  const account = shallowRef(null)
  const pageSettings = ref(guestPreferences())
  const globalSettings = computed(() => {
    const rate = pageSettings.value.global?.rate
    return { rate: Number.isFinite(rate) && rate >= .5 && rate <= 2 ? rate : 1 }
  })
  const fontInfo = shallowRef(null)
  const soundFont = computed(() => {
    const owner = account.value?.id
    const revision = fontInfo.value?.revision
    if (!owner || !revision) return null
    return {
      async arrayBuffer() {
        const response = await fetch('/api/account/soundfont?revision=' + encodeURIComponent(revision))
        if (!response.ok || account.value?.id !== owner) throw new Error('Could not load the uploaded SoundFont.')
        return response.arrayBuffer()
      },
    }
  })
  let settingsQueue = Promise.resolve()

  async function accountRequest(path = '', method = 'GET', data) {
    const options = { method }
    if (data instanceof FormData) options.body = data
    else if (data) {
      options.headers = { 'Content-Type': 'application/json' }
      options.body = JSON.stringify(data)
    }
    const response = await fetch('/api/account' + path, options)
    const snapshot = await response.json().catch(() => null)
    if (response.ok) return snapshot
    const detail = snapshot?.detail
    if (typeof detail === 'string') throw new Error(detail)
    throw new Error(detail?.[0]?.msg || 'The account request failed.')
  }

  function applyAccount(snapshot) {
    account.value = snapshot.user
    if (fontInfo.value?.revision !== snapshot.soundFont?.revision) fontInfo.value = snapshot.soundFont
    pageSettings.value = account.value ? snapshot.settings : guestPreferences()
  }

  async function refreshAccount() {
    applyAccount(await accountRequest())
  }

  async function changeSession(action, data) {
    await settingsQueue
    applyAccount(await accountRequest('/' + action, 'POST', data))
  }

  async function saveSettings(section, settings) {
    pageSettings.value = { ...pageSettings.value, [section]: settings }
    const owner = account.value?.id
    if (!owner) {
      localStorage.setItem('scoreviewer-guest-settings', JSON.stringify(pageSettings.value))
      return
    }
    const saved = settingsQueue.then(() =>
      account.value?.id === owner ? accountRequest('/settings/' + section, 'PATCH', settings) : null)
    settingsQueue = saved.catch(() => {})
    await saved
  }

  async function saveProfile(displayName) {
    const snapshot = await accountRequest('/profile', 'PATCH', { displayName })
    account.value = snapshot.user
  }

  async function uploadSoundFont(file) {
    const data = new FormData()
    data.set('file', file)
    const snapshot = await accountRequest('/soundfont', 'PUT', data)
    fontInfo.value = snapshot.soundFont
  }

  async function removeSoundFont() {
    await accountRequest('/soundfont', 'DELETE')
    fontInfo.value = null
  }

  return {
    account, pageSettings, globalSettings, fontInfo, soundFont,
    refreshAccount, changeSession, saveSettings, saveProfile, uploadSoundFont, removeSoundFont,
  }
}
