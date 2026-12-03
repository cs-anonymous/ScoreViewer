// Connect a recording's dataset score MIDI to Verovio's printed notes and performed timeline.
import { matchRenderedScoreNotes } from './scoreNoteAlignment.js'

function upperBound(items, value) {
  let start = 0
  let end = items.length
  while (start < end) {
    const middle = (start + end) >> 1
    if (items[middle][0] <= value) start = middle + 1
    else end = middle
  }
  return start
}

function interpolation(points, value) {
  const right = upperBound(points, value)
  if (right === 0) return points[0][1]
  if (right >= points.length) return points.at(-1)[1]
  const [x0, y0] = points[right - 1]
  const [x1, y1] = points[right]
  return x1 === x0 ? y1 : y0 + (value - x0) * (y1 - y0) / (x1 - x0)
}

function closestPass(points, value, near) {
  const choices = []
  for (let i = 1; i < points.length; i++) {
    const [time0, score0] = points[i - 1]
    const [time1, score1] = points[i]
    if (score1 > score0 && value >= score0 && value <= score1) {
      choices.push(time0 + (value - score0) * (time1 - time0) / (score1 - score0))
    }
  }
  return choices.length ? choices.reduce((best, time) =>
    Math.abs(time - near) < Math.abs(best - near) ? time : best) : undefined
}

export function performanceTimeline(alignment, timemap, renderedNotes) {
  const scoreTime = timemap
    .filter(event => Number.isFinite(event.qstamp) && Number.isFinite(event.tstamp))
    .map(event => [event.qstamp, event.tstamp])
  if (!scoreTime.length || !alignment.anchors?.length) throw new Error('This recording has no timeline for the current score.')

  const { matches, renderBeatAt } = matchRenderedScoreNotes(alignment.scoreNotes ?? [], renderedNotes ?? [])
  const anchors = alignment.anchors
    .filter(([beat, seconds]) => Number.isFinite(beat) && Number.isFinite(seconds))
    .map(([beat, seconds]) => [seconds, interpolation(scoreTime, renderBeatAt(beat))])
    .sort((a, b) => a[0] - b[0])
  if (!anchors.length) throw new Error('This recording has no usable alignment points.')

  const notes = (alignment.notes ?? []).flatMap(([start, index, end, velocity]) => {
    const note = matches[index]
    return note && Number.isFinite(start) && Number.isFinite(end)
      ? [{ start, end, milliseconds: note[2], id: note[3], pitch: note[1], velocity }]
      : []
  }).sort((a, b) => a.start - b.start)
  const noteTimes = notes.map(note => [note.start])
  let furthestEnd = 0
  const latestEnd = notes.map(note => {
    furthestEnd = Math.max(furthestEnd, note.end)
    return furthestEnd
  })
  const inverse = [...anchors].sort((a, b) => a[1] - b[1] || a[0] - b[0]).map(([seconds, ms]) => [ms, seconds])
  const repeats = anchors.some((pair, i) => i && pair[1] < anchors[i - 1][1])
  return {
    notes,
    coverage: alignment.notes?.length ? notes.length / alignment.notes.length : 0,
    duration: Math.max(anchors.at(-1)[0], furthestEnd),
    atPerformanceTime(seconds) {
      const last = upperBound(noteTimes, seconds) - 1
      if (last < 0) return { milliseconds: interpolation(anchors, seconds), ids: alignment.kind === 'beat' ? undefined : [] }
      const active = []
      for (let i = last; i >= 0 && latestEnd[i] > seconds; i--) {
        if (notes[i].end > seconds) active.push(notes[i])
      }
      const current = active[0]
      const milliseconds = current?.milliseconds ?? (seconds - notes[last].start < 0.35
        ? notes[last].milliseconds : interpolation(anchors, seconds))
      return { milliseconds, ids: [...new Set(active.map(note => note.id))], anchor: current?.id }
    },
    atScoreTime(milliseconds, nearSeconds = 0) {
      return (repeats ? closestPass(anchors, milliseconds, nearSeconds) : undefined)
        ?? interpolation(inverse, milliseconds)
    },
  }
}
