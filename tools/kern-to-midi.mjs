import { readFileSync, writeFileSync } from 'node:fs'
import createVerovio from 'verovio/wasm-hum'
import { VerovioToolkit } from 'verovio/esm'

const toolkit = new VerovioToolkit(await createVerovio())
try {
  if (!toolkit.loadData(readFileSync(0, 'utf8'))) throw new Error('Invalid Humdrum score')
  const midi = Buffer.from(toolkit.renderToMIDI(), 'base64')
  if (midi.subarray(0, 4).toString() !== 'MThd') throw new Error('Verovio did not produce MIDI')
  const notationPath = process.argv[2]
  if (notationPath) {
    const timeline = toolkit.renderToTimemap({ includeMeasures: true, includeRests: true }).map(event => {
      for (const field of ['on', 'restsOn']) {
        if (event[field]) event[field] = event[field].map(id => toolkit.getNotatedIdForElement(id) || id)
      }
      if (event.measureOn) event.measureOn = toolkit.getNotatedIdForElement(event.measureOn) || event.measureOn
      return event
    })
    writeFileSync(notationPath, JSON.stringify({ mei: toolkit.getMEI(), timeline }))
  }
  process.stdout.write(midi)
} finally {
  toolkit.destroy()
}
