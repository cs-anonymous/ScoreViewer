import { readFileSync } from 'node:fs'
import createVerovio from 'verovio/wasm-hum'
import { VerovioToolkit } from 'verovio/esm'

const toolkit = new VerovioToolkit(await createVerovio())
try {
  if (!toolkit.loadData(readFileSync(0, 'utf8'))) throw new Error('Invalid Humdrum score')
  const midi = Buffer.from(toolkit.renderToMIDI(), 'base64')
  if (midi.subarray(0, 4).toString() !== 'MThd') throw new Error('Verovio did not produce MIDI')
  process.stdout.write(midi)
} finally {
  toolkit.destroy()
}
