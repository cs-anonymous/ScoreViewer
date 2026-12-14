const { readFileSync } = require('node:fs')
const { runInNewContext } = require('node:vm')
const { resolve } = require('node:path')
const validateKernRhythm = require('../scripts/local/kern-rhythm.js')

const adapter = readFileSync(resolve(__dirname, '../_includes/scripts/scoreviewer-transcoda.js'), 'utf8')
const { prepareHumdrum, expandNotation } = runInNewContext(adapter + '\nScoreViewerTranscoda')
const { text, lineMap } = prepareHumdrum(readFileSync(0, 'utf8').replace(/\r\n?/g, '\n'))
const issues = validateKernRhythm(expandNotation(text)).map(issue => ({
  ...issue,
  line: (lineMap[issue.line - 1] ?? issue.line - 1) + 1,
  measureStart: issue.measureStart ? (lineMap[issue.measureStart - 1] ?? issue.measureStart - 1) + 1 : 0,
}))
process.stdout.write(JSON.stringify(issues))
