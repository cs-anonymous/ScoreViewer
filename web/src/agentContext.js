export function contextLink(thread, page = thread.context_page) {
  if (thread.context_available === false) return null
  const query = new URLSearchParams({ thread: thread.id })
  if (thread.scope === 'omr' && page > 0) query.set('page', page)
  const resource = encodeURIComponent(thread.resource)
  const path = { score: '/reader/' + resource, omr: '/omr/' + resource, library: '/library', general: '/' }[thread.scope]
  return path ? path + '?' + query : null
}

export function inAppClick(event) {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey
}

export function submitOnEnter(event) {
  if (event.isComposing || event.keyCode === 229 || event.shiftKey || event.altKey || event.ctrlKey || event.metaKey) return
  event.preventDefault()
  if (!event.repeat) event.currentTarget.form.requestSubmit()
}
