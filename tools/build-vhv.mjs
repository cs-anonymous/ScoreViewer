import { cp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'
import { Liquid } from 'liquidjs'

const root = fileURLToPath(new URL('../', import.meta.url))
const output = join(root, 'build/vhv')
const liquidOptions = {
  root: [join(root, '_includes'), root],
  dynamicPartials: false,
  jekyllInclude: true,
}
const liquid = new Liquid(liquidOptions)
const context = { site: { local: 'true', scoreviewer: true } }

function mountAssetUrls(content) {
  return content.replace(/(['"])\/(?=(?:scripts|styles|images)\/)/g, '$1/vhv/')
}

async function renderSource(path, destination = path) {
  const source = await readFile(join(root, path), 'utf-8')
  const frontMatter = source.match(/^---\r?\n([\s\S]*?)^---\r?\n/m)
  const metadata = Object.fromEntries(Array.from((frontMatter?.[1] ?? '').matchAll(/^(\w+):[ \t]*(.+)$/gm),
    ([, name, value]) => [name, value.trim()]))
  const body = frontMatter ? source.slice(frontMatter[0].length) : source
  const pageContext = { ...context, page: metadata }
  const pageSource = body.replaceAll('{% include_relative ', '{% include ')
  const pageLiquid = new Liquid({
    ...liquidOptions,
    partials: [join(root, '_includes'), join(root, '_includes/scripts/options'), dirname(join(root, path)), root],
  })
  const content = await pageLiquid.parseAndRender(pageSource, pageContext)
  const rendered = metadata.layout
    ? await liquid.renderFile(join('_layouts', metadata.layout + '.html'), { ...pageContext, content })
    : content
  await writeFile(join(output, destination), mountAssetUrls(rendered))
}

async function renderScripts(directory) {
  for (const entry of await readdir(join(root, directory), { withFileTypes: true })) {
    const path = join(directory, entry.name)
    if (entry.isDirectory()) await renderScripts(path)
    else if (entry.name.endsWith('.js')) {
      const source = await readFile(join(root, path), 'utf-8')
      if (source.startsWith('---\n') || path === 'scripts/local/humdrum-notation-plugin-worker.js') {
        await renderSource(path)
      }
    }
  }
}

await rm(output, { recursive: true, force: true })
await mkdir(output, { recursive: true })
await Promise.all(['images', 'scripts', 'styles', 'favicon.ico', 'wildwebmidi.data'].map(path =>
  cp(join(root, path), join(output, path), { recursive: true }),
))
await Promise.all([
  renderSource('index.md', 'index.html'),
  renderSource('toolbar-popout.md', 'toolbar-popout.html'),
  renderScripts('scripts'),
  cp(join(import.meta.dirname, 'node_modules/@fortawesome/fontawesome-free/css/all.min.css'),
    join(output, 'styles/fontawesome/all.min.css')),
  cp(join(import.meta.dirname, 'node_modules/@fortawesome/fontawesome-free/webfonts'),
    join(output, 'styles/webfonts'), { recursive: true }),
  build({
    entryPoints: [join(import.meta.dirname, 'vhv-toolkit.mjs')],
    outfile: join(output, 'scripts/local/scoreviewer-verovio.js'),
    bundle: true,
    platform: 'browser',
    format: 'iife',
    external: ['node:module'],
  }),
])
console.log('VHV compiled to build/vhv')
