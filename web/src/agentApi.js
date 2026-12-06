export async function agentApi(url, { method = 'GET', data, signal } = {}) {
  const response = await fetch(url, {
    method, signal,
    ...(data === undefined ? {} : {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  })
  const result = await response.json().catch(() => null)
  if (response.ok) return result
  throw new Error(typeof result?.detail === 'string' ? result.detail :
    result?.detail?.[0]?.msg ?? `MuseAgent request failed (HTTP ${response.status}).`)
}
