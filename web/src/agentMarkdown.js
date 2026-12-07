import MarkdownIt from 'markdown-it'

const markdown = new MarkdownIt({ html: false, breaks: true, linkify: true })
const actionPattern = /^(?:notadance|chatkit)-link:\/\/(?:score|kern|inspire)\?[^\s]+$/i

markdown.validateLink = url => /^(?:https?:\/\/|mailto:)/i.test(url) || actionPattern.test(url)
markdown.renderer.rules.image = (tokens, index) => markdown.utils.escapeHtml(tokens[index].content)

markdown.renderer.rules.link_open = (tokens, index, options, env, renderer) => {
  const token = tokens[index]
  const href = token.attrGet('href')
  if (actionPattern.test(href)) {
    token.attrs = [['href', '#'], ['data-agent-link', href]]
  } else {
    token.attrSet('target', '_blank')
    token.attrSet('rel', 'noopener noreferrer')
  }
  return renderer.renderToken(tokens, index, options)
}

export function renderAgentMarkdown(text) {
  return markdown.render(text)
}
