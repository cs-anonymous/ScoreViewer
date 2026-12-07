export const ANNOTATION_TYPES = {
  fingering: { label: 'Fingering', color: '#2457A7', fields: ['target', 'digit', 'hand'] },
  warning: { label: 'Practice note', color: '#C62B37', fields: ['target', 'circle', 'accidental'] },
  text: { label: 'Text or chord', color: '#7546A3', fields: ['target', 'role', 'text', 'placement', 'staff', 'offset'] },
  melody_trace: { label: 'Melody trace', color: '#EBC746', fields: ['target'] },
  box: { label: 'Box', color: '#138A8E', fields: ['target'] },
}

const errorAt = (line, column, text) => new Error(`Line ${line}, column ${column} · ${text}`)
const groupPattern = /^\[(\w+)\]$/
const hexColor = /^#[0-9a-f]{6}$/i
const positiveInteger = /^[1-9]\d*$/
const fractionPattern = /^\d{1,8}(?:\/[1-9]\d{0,7})?$/
const datePattern = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/
const fixedHeaders = ['!annotations', '!score_revision', '!kern_sha256']
const itemDefaults = { role: 'text', placement: 'above', circle: false }

export function beatNumber(value = '') {
  const [numerator, denominator = 1] = String(value).split('/').map(Number)
  return numerator / denominator
}

function tsvRows(text) {
  const input = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
  const rows = []
  let row = [], value = '', quoted = false, afterQuote = false
  let line = 1, firstLine = 1
  for (let i = 0; i <= input.length; i++) {
    const char = input[i] ?? '\n'
    if (quoted) {
      if (i === input.length) throw errorAt(firstLine, row.length + 1, 'Close the quoted field.')
      if (char === '"' && input[i + 1] === '"') { value += '"'; i++; continue }
      if (char === '"') { quoted = false; afterQuote = true; continue }
      if (char === '\n') line++
      value += char
    } else if (char === '\t' || char === '\n') {
      row.push(value)
      value = ''
      afterQuote = false
      if (char === '\n') {
        if (row.length > 1 || row[0].trim()) rows.push({ line: firstLine, fields: row })
        row = []
        firstLine = ++line
      }
    } else if (char === '"' && !value && !afterQuote) {
      quoted = true
    } else if (afterQuote || char === '"') {
      throw errorAt(line, row.length + 1, 'Quote the entire field and double inner quotation marks.')
    } else value += char
  }
  return rows
}

export function annotationTsvLines(text) {
  let group = '', column = 0, quoted = false, startOfField = true
  return text.split('\n').map(line => {
    let header = false
    if (!quoted) {
      const heading = /^("?)\[(\w+)\]\1\t("?)([A-Za-z0-9][\w.-]*)\3\t/.exec(line)
      if (heading && Object.hasOwn(ANNOTATION_TYPES, heading[2])) {
        group = heading[4]
        header = true
      } else if (!line.trim() || line.startsWith('!')) group = ''
      column = 0
      startOfField = true
    }
    const fields = []
    let start = 0
    for (let i = 0; i < line.length; i++) {
      const char = line[i]
      if (quoted && char === '"') {
        if (line[i + 1] === '"') i++
        else quoted = false
      } else if (!quoted && char === '\t') {
        fields.push({ column: column++, value: line.slice(start, i + 1) })
        start = i + 1
        startOfField = true
        continue
      } else if (startOfField && char === '"') quoted = true
      startOfField = false
    }
    fields.push({ column, value: line.slice(start) })
    return { group, header, fields }
  })
}

function validateItem(group, item, row, layer, checkPage) {
  const target = layer.targets[item.target]
  if (!target) throw errorAt(row, 1, 'This address is missing from the current score version.')
  if (checkPage && target.page !== group.page) throw errorAt(row, 1, `This address belongs to page ${target.page}.`)
  if (group.type === 'text') {
    if (!['chord', 'text'].includes(item.role)) throw errorAt(row, 2, 'Use chord or text.')
    if (!item.text.trim() || item.text.length > 2000) throw errorAt(row, 3, 'Enter 1–2000 characters.')
    if (!['above', 'below'].includes(item.placement)) throw errorAt(row, 4, 'Use above or below.')
    if (target.kind === 'measure') {
      const length = target.staves[item.staff]
      if (!length) throw errorAt(row, 5, 'Choose a staff in this measure.')
      if (!fractionPattern.test(item.offset) || beatNumber(item.offset) >= beatNumber(length)) {
        throw errorAt(row, 6, 'Enter a beat offset within this measure.')
      }
    } else if (item.staff || item.offset) throw errorAt(row, 5, 'Leave staff and beat empty for this address.')
  } else if (target.kind !== 'note') {
    throw errorAt(row, 1, 'Choose an individual note.')
  }
  if (group.type === 'warning' && (!['', '♯', '♭', '♮'].includes(item.accidental) || (!item.circle && !item.accidental))) {
    throw errorAt(row, 3, 'Enter ♯, ♭ or ♮, or enable the circle.')
  }
  if (group.type === 'fingering' && !['left', 'right', ''].includes(item.hand)) {
    throw errorAt(row, 3, 'Use left or right, or leave the hand empty.')
  }
  const key = value => [value.target, value.staff, value.offset].join('|')
  if (group.items.some(existing => key(existing) === key(item))) throw errorAt(row, 1, 'This address is already in the group.')
  if (group.type === 'melody_trace' && group.items.length) {
    const prior = layer.targets[group.items.at(-1).target]
    if (prior.measure > target.measure || (prior.measure === target.measure && beatNumber(prior.beat) > beatNumber(target.beat))) {
      throw errorAt(row, 1, 'Put melody notes in written order.')
    }
  }
}

export function parseAnnotationTsv(text, layer, checkPage = true) {
  const rows = tsvRows(text)
  const required = ['1', layer.score_revision, layer.kern_sha256]
  for (const [i, header] of fixedHeaders.entries()) {
    const row = rows[i]
    if (!row || row.fields.length !== 2 || row.fields[0] !== header || row.fields[1] !== required[i]) {
      throw errorAt(row?.line ?? i + 1, 1, `Expected ${header} for this score version.`)
    }
  }
  const groups = [], ids = new Set()
  let group, start
  for (const { line, fields } of rows.slice(3)) {
    if (groupPattern.test(fields[0])) {
      if (group && !group.items.length) throw errorAt(start, 1, 'Add at least one entry to this group.')
      const [heading, id, page, color, updatedAt, source, description] = fields
      const type = groupPattern.exec(heading)[1]
      if (!Object.hasOwn(ANNOTATION_TYPES, type) || fields.length !== 7) throw errorAt(line, 1, 'Expected a group type and six fields.')
      if (!/^[\w][\w.-]{0,95}$/.test(id) || id.startsWith('_') || ids.has(id)) throw errorAt(line, 2, 'Use a unique group ID.')
      if (!positiveInteger.test(page) || !Number.isSafeInteger(Number(page))) throw errorAt(line, 3, 'Enter a positive page number.')
      if (!hexColor.test(color)) throw errorAt(line, 4, 'Use a hex color such as #2457A7.')
      if (updatedAt && (!datePattern.test(updatedAt) || !Number.isFinite(Date.parse(updatedAt)))) throw errorAt(line, 5, 'Use a timestamp with time zone.')
      if (!['manual', 'assistant'].includes(source)) throw errorAt(line, 6, 'Use manual or assistant.')
      if (description.length > 2000) throw errorAt(line, 7, 'Use at most 2000 characters.')
      ids.add(id)
      group = { type, id, page: Number(page), color, updated_at: updatedAt || null, source, description, items: [] }
      start = line
      groups.push(group)
      continue
    }
    if (!group) throw errorAt(line, 1, 'Start a group before adding entries.')
    const columns = ANNOTATION_TYPES[group.type].fields
    if (fields.length !== columns.length) throw errorAt(line, 1, 'Expected ' + columns.join(', ') + '.')
    const item = Object.fromEntries(columns.map((name, i) => [name, fields[i]]))
    if (group.type === 'fingering') {
      if (!/^[1-5]$/.test(item.digit)) throw errorAt(line, 2, 'Use a finger number from 1 to 5.')
      item.digit = Number(item.digit)
    } else if (group.type === 'warning') {
      if (!/^[01]$/.test(item.circle)) throw errorAt(line, 2, 'Use 1 or 0 for the circle.')
      item.circle = item.circle === '1'
    } else if (group.type === 'text') {
      if (item.staff && !positiveInteger.test(item.staff)) throw errorAt(line, 5, 'Enter a staff number.')
      item.staff = item.staff ? Number(item.staff) : null
      item.offset ||= null
    }
    validateItem(group, item, line, layer, checkPage)
    group.items.push(item)
  }
  if (group && !group.items.length) throw errorAt(start, 1, 'Add at least one entry to this group.')
  return groups
}

function row(fields) {
  return fields.map(field => {
    if (field === true) return '1'
    if (field === false) return '0'
    const text = String(field ?? '')
    return !text || /[\t\n\r"]/.test(text) ? '"' + text.replaceAll('"', '""') + '"' : text
  }).join('\t')
}

export function formatAnnotationTsv(layer, groups) {
  const header = [['!annotations', '1'], ['!score_revision', layer.score_revision], ['!kern_sha256', layer.kern_sha256]]
  const blocks = groups.map(group => {
    const fields = ANNOTATION_TYPES[group.type].fields
    return [
      row([`[${group.type}]`, group.id, group.page, group.color, group.updated_at, group.source, group.description]),
      ...group.items.map(item => row(fields.map(name => item[name] ?? itemDefaults[name]))),
    ].join('\n')
  })
  return [header.map(row).join('\n'), ...blocks].join('\n\n') + '\n'
}

export function byScoreOrder(index, a, b) {
  const first = index[a.target], second = index[b.target]
  const location = target => target.match(/\d+/g).map(Number)
  const [lineA, fieldA, noteA = 0] = location(a.target)
  const [lineB, fieldB, noteB = 0] = location(b.target)
  return first.measure - second.measure || beatNumber(first.beat) - beatNumber(second.beat) ||
    lineA - lineB || fieldA - fieldB || noteA - noteB
}

export function splitAnnotationGroup(group, index) {
  const pages = new Map()
  for (const item of group.items) {
    const page = index[item.target]?.page
    if (!page) throw new Error('Unknown note address.')
    if (!pages.has(page)) pages.set(page, [])
    pages.get(page).push(item)
  }
  return Array.from(pages, ([page, items], i) => ({
    ...group, id: pages.size === 1 ? group.id : `${group.id}.${i + 1}`, page, items,
  }))
}
