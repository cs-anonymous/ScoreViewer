import { reactive } from 'vue'

const audioAssets = new URL('audio/', new URL(import.meta.env.BASE_URL, window.location.origin))
const defaultSoundFont = new URL('TimGM6mb.sf2', audioAssets)
// Eight milliseconds of silent PCM. WebKit grants playback to the audio element used in the click.
const silentWave = 'data:audio/wav;base64,UklGRmQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YUAAAACAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICAgICA'

function midiBytes(source) {
  const bytes = typeof source === 'string'
    ? Uint8Array.from(atob(source), char => char.charCodeAt(0))
    : new Uint8Array(source)
  if (bytes.length < 14 || String.fromCharCode(...bytes.subarray(0, 4)) !== 'MThd') {
    throw new Error('The score did not produce a valid MIDI file.')
  }
  return bytes
}

async function renderMidi(midi, soundFont, signal) {
  const font = soundFont ? await soundFont.arrayBuffer() : await fetch(defaultSoundFont, { signal }).then(response => {
    if (!response.ok) throw new Error('The bundled SoundFont could not be loaded.')
    return response.arrayBuffer()
  })
  signal.throwIfAborted()

  const worker = new Worker(new URL('synth-worker.js', audioAssets))
  try {
    return await new Promise((resolve, reject) => {
      signal.addEventListener('abort', () => reject(signal.reason), { once: true })
      worker.onmessage = ({ data }) => {
        if (data.error) reject(new Error(data.error))
        else resolve(data.audio)
      }
      worker.onerror = event => reject(new Error(event.message || 'FluidSynth could not start.'))
      worker.postMessage({ midi: midi.buffer, soundFont: font }, [midi.buffer, font])
    })
  } finally {
    worker.terminate()
  }
}

export function usePlayback({ getMidi, getStartTime, onTime } = {}) {
  const state = reactive({ currentTime: 0, duration: 0, rate: 1, playing: false, loading: false, error: '' })
  const audio = new Audio()
  audio.preload = 'metadata'
  audio.preservesPitch = true
  let request
  let audioUrl
  let soundFont
  let frame

  function updateTime() {
    state.currentTime = Number.isFinite(audio.currentTime) ? audio.currentTime : 0
    onTime?.(state.currentTime, state.playing)
  }

  function tick() {
    if (!state.playing) return
    updateTime()
    frame = requestAnimationFrame(tick)
  }

  function updateDuration() {
    state.duration = audioUrl && Number.isFinite(audio.duration) ? audio.duration : 0
  }

  function onEnded() {
    if (audioUrl && audio.ended) pause()
  }

  function pause() {
    request?.abort()
    request = null
    state.loading = false
    audio.pause()
    state.playing = false
    cancelAnimationFrame(frame)
    updateTime()
  }

  function seek(seconds) {
    if (!audioUrl || !state.duration || !Number.isFinite(seconds)) return
    audio.currentTime = Math.max(0, Math.min(state.duration, seconds))
    updateTime()
  }

  function stop() {
    pause()
    seek(0)
  }

  function reset() {
    stop()
    if (audioUrl) {
      audio.removeAttribute('src')
      audio.load()
      URL.revokeObjectURL(audioUrl)
      audioUrl = null
    }
    state.duration = 0
    state.currentTime = 0
    state.error = ''
  }

  async function play() {
    if (state.playing || state.loading) return
    const next = new AbortController()
    request = next
    state.error = ''
    state.loading = true
    try {
      if (!audioUrl) {
        // Request permission before loading the MIDI, SoundFont, and rendered WAV.
        audio.src = silentWave
        void audio.play().catch(() => {})
        const data = await getMidi(next.signal)
        next.signal.throwIfAborted()
        const rendered = await renderMidi(midiBytes(data), soundFont, next.signal)
        next.signal.throwIfAborted()
        audioUrl = URL.createObjectURL(rendered)
        audio.src = audioUrl
        const startTime = Number(getStartTime?.())
        if (Number.isFinite(startTime) && startTime > 0) audio.currentTime = startTime
      }
      if (audio.ended) seek(0)
      audio.playbackRate = state.rate
      await audio.play()
      next.signal.throwIfAborted()
      state.playing = true
      tick()
    } catch (error) {
      if (!next.signal.aborted) {
        state.error = error.name === 'NotAllowedError' && audioUrl
          ? 'Audio is ready. Tap Play again to start it.'
          : error.message || String(error)
      }
    } finally {
      if (request === next) {
        request = null
        state.loading = false
      }
    }
  }

  function toggle() {
    if (state.playing || state.loading) pause()
    else return play()
  }

  function setRate(rate) {
    if (!Number.isFinite(rate) || rate < 0.25 || rate > 2) return
    state.rate = rate
    audio.playbackRate = rate
  }

  function setSoundFont(file = null) {
    soundFont = file
    reset()
  }

  function dispose() {
    reset()
    audio.removeEventListener('ended', onEnded)
    audio.removeEventListener('durationchange', updateDuration)
  }

  audio.addEventListener('ended', onEnded)
  audio.addEventListener('durationchange', updateDuration)

  return { state, toggle, play, pause, seek, stop, reset, setRate, setSoundFont, dispose }
}
