import { performanceTimeline } from './performanceTimeline.js'

export function recordingUrl(scoreKey, recording, resource) {
  return `/api/scores/${encodeURIComponent(scoreKey)}/recordings/${encodeURIComponent(recording.id)}/${resource}`
}

export async function loadRecording(recording, scoreKey, viewer, scoreTimemap = [], signal) {
  if (!recording) return null
  const selection = { recording, timeline: null, duration: recording.duration, kind: null }
  if (!recording.aligned || !viewer) return selection

  try {
    const response = await fetch(recordingUrl(scoreKey, recording, 'alignment'), { signal })
    if (!response.ok) {
      return { ...selection, warning: 'The alignment is unavailable. The MIDI can still play.' }
    }
    const [alignment, timemap, scoreNotes] = await Promise.all([
      response.json(),
      scoreTimemap.length ? scoreTimemap : viewer.getTimemap(),
      viewer.getPerformanceScoreNotes(),
    ])
    signal?.throwIfAborted()

    const timeline = performanceTimeline(alignment, timemap, scoreNotes)
    const duration = alignment.duration || recording.duration || timeline.duration
    if (alignment.kind !== 'beat' && timeline.coverage < 0.55) {
      return {
        ...selection,
        duration,
        warning: 'This score edition differs substantially from the recording. MIDI playback is available.',
      }
    }
    return { ...selection, duration, timeline, kind: alignment.kind }
  } catch (error) {
    signal?.throwIfAborted()
    return { ...selection, warning: error.message || 'The alignment is unavailable. The MIDI can still play.' }
  }
}
