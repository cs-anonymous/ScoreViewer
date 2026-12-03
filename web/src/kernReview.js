import { diffLines } from 'diff'

export async function sourceHash(text) {
  if (!crypto.subtle) return null
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
}

export function kernChanges(base, suggestion) {
  let row = 0
  return diffLines(base, suggestion, { maxEditLength: 6000 })?.flatMap(change => {
    const start = row
    if (!change.removed) row += change.count
    if (change.removed) return [{ row: start, removed: change.value.replace(/\n$/, '') }]
    if (change.added) return [{ row: start, added: change.count }]
    return []
  }) ?? [{ row: 0, removed: base }, { row: 0, added: suggestion.split('\n').length }]
}
