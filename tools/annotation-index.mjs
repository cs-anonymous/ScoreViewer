import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import createVerovio from 'verovio/wasm-hum'
import { VerovioToolkit } from 'verovio/esm'

const adapter = name => readFileSync(new URL('../_includes/scripts/' + name, import.meta.url), 'utf8')
const context = runInNewContext(adapter('scoreviewer-transcoda.js') + '\n' +
  adapter('scoreviewer-layout.js') + '\n({ ScoreViewerTranscoda, configureScoreLayout })')
const raw = readFileSync(0, 'utf8').replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
const source = context.ScoreViewerTranscoda.expandNotation(context.ScoreViewerTranscoda.prepareHumdrum(raw).text)
const kern = source.endsWith('\n') ? source : source + '\n'
const options = {
  inputFrom: 'humdrum', adjustPageHeight: true, barLineWidth: .12, font: 'Leland',
  tupletNumHead: false, justifyVertically: false, leftMarginClef: 1.5, lyricSize: 4.5,
  minLastJustification: .5, footer: 'none', header: 'none', spacingLinear: .25,
  spacingNonLinear: .6, staffLineWidth: .12, lyricElision: 'narrow',
}
context.configureScoreLayout(options, kern, 'source', true)
const toolkit = new VerovioToolkit(await createVerovio())
try {
  toolkit.setOptions(options)
  if (!toolkit.loadData(kern) || !toolkit.getPageCount()) throw new Error('The score could not be engraved.')
  const mei = toolkit.getMEI()
  const pageCount = toolkit.getPageCount()
  const pages = Object.create(null)
  for (let page = 1; page <= pageCount; page++) {
    const svg = toolkit.renderToSVG(page)
    for (const [, id] of svg.matchAll(/ (?:id|data-id)="((?:measure|note|chord|rest|mrest)-L[\dFS]+)"/gi)) {
      pages[id] ??= page
    }
  }
  for (const [, id] of mei.matchAll(/xml:id="((?:measure|note|chord|rest|mrest)-L[\dFS]+)"/gi)) {
    // Targets omitted by the engraving can still have a Verovio page.
    pages[id] ??= toolkit.getPageWithElement(id)
  }
  process.stdout.write(JSON.stringify({
    digest: createHash('sha256').update(kern).digest('hex'), kern, mei, pages, pageCount,
  }))
} finally {
  toolkit.destroy()
}
