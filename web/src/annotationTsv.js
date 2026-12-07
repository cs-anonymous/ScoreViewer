export const ANNOTATION_TYPES = {
  fingering: { label: 'Fingering', color: '#2457A7', fields: ['target', 'digit', 'hand'] },
  warning: { label: 'Practice note', color: '#C62B37', fields: ['target', 'circle', 'accidental'] },
  text: { label: 'Text or chord', color: '#7546A3', fields: ['target', 'text', 'placement', 'staff', 'offset'] },
  melody_trace: { label: 'Melody trace', color: '#EBC746', fields: ['target'] },
  box: { label: 'Box', color: '#138A8E', fields: ['target'] },
}

const errorAt = (line, column, text) => new Error(`Line ${line}, column ${column} · ${text}`)
const numberedGroup = /^\[((\w+)-([1-9]\d*))\]$/
const hexColor = /^#[0-9a-f]{6}$/i
const positiveInteger = /^[1-9]\d*$/
const fractionPattern = /^\d{1,8}(?:\/[1-9]\d{0,7})?$/
const datePattern = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/
const fixedHeaders = ['!annotations', '!score_revision', '!kern_sha256']
const itemDefaults = { placement: 'above', circle: false }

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

export function annotationTsvLines(text, names) {
  let group = '', column = 0, quoted = false, startOfField = true
  return text.split('\n').map(line => {
    let heading = ''
    if (!quoted) {
      const numbered = /^("?)\[(\w+-[1-9]\d*)\]\1\t/.exec(line)
      if (numbered) {
        heading = numbered[2]
        group = names?.get(heading) ?? ''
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
    return { group, header: Boolean(heading), heading, fields }
  })
}

function validateItem(group, item, row, layer, checkPage) {
  const target = layer.targets[item.target]
  if (!target) throw errorAt(row, 1, 'This address is missing from the current score version.')
  if (checkPage && target.page !== group.page) throw errorAt(row, 1, `This address belongs to page ${target.page}.`)
  if (group.type === 'text') {
    if (!item.text.trim() || item.text.length > 2000) throw errorAt(row, 2, 'Enter 1–2000 characters.')
    if (!['above', 'below'].includes(item.placement)) throw errorAt(row, 3, 'Use above or below.')
    if (target.kind === 'measure') {
      const length = target.staves[item.staff]
      if (!length) throw errorAt(row, 4, 'Choose a staff in this measure.')
      if (!fractionPattern.test(item.offset) || beatNumber(item.offset) >= beatNumber(length)) {
        throw errorAt(row, 5, 'Enter a beat offset within this measure.')
      }
    } else if (item.staff || item.offset) throw errorAt(row, 4, 'Leave staff and beat empty for this address.')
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

export function parseAnnotationTsv(text, layer, names = new Map(), checkPage = true) {
  const rows = tsvRows(text)
  const required = ['2', layer.score_revision, layer.kern_sha256]
  for (const [i, header] of fixedHeaders.entries()) {
    const row = rows[i]
    if (!row || row.fields.length !== 2 || row.fields[0] !== header || row.fields[1] !== required[i]) {
      throw errorAt(row?.line ?? i + 1, 1, `Expected ${header} for this score version.`)
    }
  }
  const groups = [], ids = new Set()
  let group, start, defaultRole
  for (const { line, fields } of rows.slice(3)) {
    if (fields[0].startsWith('[')) {
      if (group && !group.items.length) throw errorAt(start, 1, 'Add at least one entry to this group.')
      const heading = numberedGroup.exec(fields[0])
      if (!heading || fields.length !== 6) {
        throw errorAt(line, 1, 'Expected a heading such as [text-1] and five more columns.')
      }
      const [, name, kind, ordinal] = heading
      const number = Number(ordinal)
      const type = kind === 'chord' ? 'text' : kind
      const id = names.get(name) ?? crypto.randomUUID()
      if (!Object.hasOwn(ANNOTATION_TYPES, type) || !Number.isSafeInteger(number) || ids.has(id)) {
        throw errorAt(line, 1, 'Use a known annotation type and a unique group number.')
      }
      const [, page, color, updatedAt, source, description] = fields
      if (!positiveInteger.test(page) || !Number.isSafeInteger(Number(page))) throw errorAt(line, 2, 'Enter a positive page number.')
      if (!hexColor.test(color)) throw errorAt(line, 3, 'Use a hex color such as #2457A7.')
      if (updatedAt && (!datePattern.test(updatedAt) || !Number.isFinite(Date.parse(updatedAt)))) throw errorAt(line, 4, 'Use a timestamp with time zone.')
      if (!['manual', 'assistant'].includes(source)) throw errorAt(line, 5, 'Use manual or assistant.')
      if (description.length > 2000) throw errorAt(line, 6, 'Use at most 2000 characters.')
      names.set(name, id)
      defaultRole = kind
      ids.add(id)
      group = { type, id, number, page: Number(page), color, updated_at: updatedAt || null, source, description, items: [] }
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
      item.role = defaultRole
      if (item.staff && !positiveInteger.test(item.staff)) throw errorAt(line, 4, 'Enter a staff number.')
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

export function formatAnnotationTsv(layer, groups, names = new Map()) {
  const header = [['!annotations', '2'], ['!score_revision', layer.score_revision], ['!kern_sha256', layer.kern_sha256]]
  const byId = new Map()
  const nextNumber = new Map()
  for (const [name, id] of names) {
    const [type, number] = name.split('-')
    byId.set(type + ':' + id, name)
    nextNumber.set(type, Math.max(nextNumber.get(type) ?? 1, Number(number) + 1))
  }
  const typeOf = group => group.type === 'text' && group.items.every(item => item.role === 'chord') ? 'chord' : group.type
  for (const group of groups) {
    if (!group.number) continue
    const type = typeOf(group)
    const name = type + '-' + group.number
    if (!names.has(name) || names.get(name) === group.id) {
      names.set(name, group.id)
      byId.set(type + ':' + group.id, name)
    }
    nextNumber.set(type, Math.max(nextNumber.get(type) ?? 1, group.number + 1))
  }
  const blocks = groups.map(group => {
    const fields = ANNOTATION_TYPES[group.type].fields
    const type = typeOf(group)
    if (type === 'text' && group.items.some(item => item.role === 'chord')) throw new Error('Put chord labels in a separate group.')
    const key = type + ':' + group.id
    let name = byId.get(key)
    if (!name) {
      let number = nextNumber.get(type) ?? 1
      if (!Number.isSafeInteger(number)) number = 1
      while (names.has(type + '-' + number)) number++
      name = type + '-' + number
      names.set(name, group.id)
      nextNumber.set(type, number + 1)
    }
    return [
      row([`[${name}]`, group.page, group.color, group.updated_at, group.source, group.description]),
      ...group.items.map(item => row(fields.map(field => item[field] ?? itemDefaults[field]))),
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
