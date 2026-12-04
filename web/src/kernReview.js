import { diffLines } from 'diff'

export async function sourceHash(text) {
  if (!crypto.subtle) return null
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

export function lineChanges(base, suggestion) {
  return diffLines(base, suggestion, { maxEditLength: 6000 }) ??
    [{ value: base, removed: true }, { value: suggestion, added: true }]
}

export function kernChanges(base, suggestion) {
  let row = 0
  return lineChanges(base, suggestion).flatMap(change => {
    const count = change.count ?? change.value.split('\n').length
    const start = row
    if (!change.removed) row += count
    if (change.removed) return [{ row: start, removed: change.value.replace(/\n$/, '') }]
    if (change.added) return [{ row: start, added: count }]
    return []
  })
}
