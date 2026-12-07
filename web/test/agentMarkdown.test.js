import assert from 'node:assert/strict'
import test from 'node:test'
import { renderAgentMarkdown } from '../src/agentMarkdown.js'

test('renders chat formatting and keeps NotaDance score links actionable', () => {
  const html = renderAgentMarkdown('## Form\n\n**ABA**\n\n| Part | Bars |\n| --- | --- |\n| A | 1–8 |\n\n[Open](notadance-link://score?id=test)')
  assert.match(html, /<h2>Form<\/h2>/)
  assert.match(html, /<strong>ABA<\/strong>/)
  assert.match(html, /<table>/)
  assert.match(html, /data-agent-link="notadance-link:\/\/score\?id=test"/)
})

test('escapes raw HTML and leaves unsafe links and remote images inactive', () => {
  const html = renderAgentMarkdown('<img src=x onerror=alert(1)>\n\n[bad](javascript:alert(1))\n\n![score](https://example.org/score.png)')
  assert.match(html, /&lt;img/)
  assert.doesNotMatch(html, /<img|href="javascript:/)
})
