// Raised print adapted from Melody by Manh Ng under the MIT license.
import { Shape, ShapeUtils, Vector2 } from 'three'
import { SVGLoader } from 'three/addons/loaders/SVGLoader.js'
import { extrude } from './extrude.js'
import { INK } from './ink.js'

const SVG_NS = 'http://www.w3.org/2000/svg'
const XLINK_NS = 'http://www.w3.org/1999/xlink'
const DRAWING = 'path, rect, line, circle, ellipse, polygon, polyline, use'
const BLACK = /^(?:#000(?:000)?|black|currentColor|rgb\(0, ?0, ?0\))$/i
const BEVEL = 0.02
const MITRE = 2

/**
 * Map Verovio's nested SVG viewport to score pixels before applying Melody's ink relief.
 * The original positions of anything reserved for SVG rasterization are preserved in textSvg.
 */
export function createMelodyEngraving(source, width, height) {
  const svg = new DOMParser().parseFromString(source, 'image/svg+xml').documentElement
  if (svg.localName !== 'svg') throw new Error('Could not read the score geometry.')
  const drawing = svg.querySelector('svg.definition-scale')
  const view = drawing?.viewBox.baseVal
  const factor = view?.width ? Math.min(width / view.width, height / view.height) : 1
  const [left, top] = view?.width
    ? [(width - view.width * factor) / 2 - view.x * factor, (height - view.height * factor) / 2 - view.y * factor]
    : [0, 0]
  const text = svg.cloneNode(true)
  const drawNodes = [...svg.querySelectorAll(DRAWING)]
  const textNodes = [...text.querySelectorAll(DRAWING)]

  drawNodes.forEach((node, index) => {
    const definition = node.closest('defs')
    if (!definition) {
      if (node.closest('.placeholder')) {
        node.remove()
        textNodes[index].remove()
        return
      }
      if (keepFlat(node)) {
        node.remove()
        return
      }
      textNodes[index].remove()
    }
    // Verovio applies stroke:currentColor via stylesheet, including visible open paths.
    if (node.hasAttribute('stroke-width') && !node.hasAttribute('stroke')) node.setAttribute('stroke', 'black')
    for (const attribute of ['fill', 'stroke']) {
      if (node.getAttribute(attribute) === 'currentColor') node.setAttribute(attribute, 'black')
    }
    if (node.localName === 'use' && !node.hasAttributeNS(XLINK_NS, 'href') && node.hasAttribute('href')) {
      node.setAttributeNS(XLINK_NS, 'xlink:href', node.getAttribute('href'))
    }
  })
  if (drawing && view.width) {
    // SVGLoader applies transforms but ignores nested viewBox. Keep glyph definitions in the root viewport.
    const group = svg.ownerDocument.createElementNS(SVG_NS, 'g')
    group.setAttribute('transform', `matrix(${factor}, 0, 0, ${factor}, ${left}, ${top})`)
    while (drawing.firstChild) group.appendChild(drawing.firstChild)
    drawing.replaceWith(group)
  }
  const serializer = new XMLSerializer()
  const shapes = []
  const staffPositions = new Map()
  for (const path of new SVGLoader().parse(serializer.serializeToString(svg)).paths) {
    const { style, node } = path.userData
    if (style.visibility === 'hidden' || style.opacity === 0) continue
    const stroke = style.stroke && style.stroke !== 'none' ? style.strokeWidth : 0
    const print = style.fill !== 'none' && style.fillOpacity !== 0 ? path.toShapes() : []
    const filled = print.filter(shape => Math.abs(ShapeUtils.area(shape.getPoints(4))) > 1e-6)
    const detail = node.closest('.grpSym, .slur, .tie') ? 16 : 4
    if (filled.length) {
      for (const shape of filled) {
        const contour = shape.getPoints(detail)
        add(stroke ? grown(contour, stroke / 2) : contour, shape.holes.map(hole => hole.getPoints(detail)), false)
      }
    } else if (stroke && style.strokeOpacity !== 0) {
      const staff = node.parentElement?.classList.contains('staff') ? node.parentElement : null
      const ledger = node.parentElement?.classList.contains('ledgerLines')
      for (const sub of path.subPaths) {
        const points = sub.getPoints(detail)
        const staffLine = Boolean(staff && points.length === 2 && Math.abs(points[0].y - points[1].y) < 1e-6)
        if (staffLine) {
          if (!staffPositions.has(staff)) staffPositions.set(staff, [])
          staffPositions.get(staff).push(points[0].y)
        }
        add(band(points, stroke), [], Boolean(staff || ledger), staffLine)
      }
    }
  }
  const spacings = []
  for (const positions of staffPositions.values()) {
    positions.sort((a, b) => a - b)
    for (let i = 1; i < positions.length; i++) {
      const spacing = positions[i] - positions[i - 1]
      if (spacing > 0.1) spacings.push(spacing)
    }
  }
  spacings.sort((a, b) => a - b)
  const staffSpace = spacings[Math.floor(spacings.length / 2)] ?? 180 * factor

  // Long lines keep SVG paths in memory, while only the nearby part is triangulated and sent to WebGL.
  return {
    staffSpace,
    textSvg: serializer.serializeToString(text),
    geometry(tileLeft, tileRight, scale) {
      const print = []
      const staff = []
      const middle = (tileLeft + tileRight) / 2
      const mapPoints = (points, clip = false) => points.map(({ x, y }) => {
        if (clip) x = Math.max(tileLeft, Math.min(tileRight, x))
        return new Vector2((x - middle) * scale, (y - height / 2) * scale)
      })
      const inkHeight = INK * staffSpace * scale
      for (const item of shapes) {
        // A single-line staff can span the entire score. Draw the portion of each straight staff line in this tile.
        if (item.staffLine ? item.max <= tileLeft || item.min >= tileRight : item.center < tileLeft || item.center >= tileRight) continue
        const shape = new Shape(mapPoints(item.points, item.staffLine))
        shape.holes = item.holes.map(hole => new Shape(mapPoints(hole)))
        if (item.staff) staff.push({ shape, height: inkHeight / 2 })
        else print.push({ shape, height: inkHeight })
      }
      return extrude([print, staff], BEVEL * staffSpace * scale)
    },
  }

  function add(points, holes, staff, staffLine = false) {
    points = distinct(points, true)
    if (points.length < 3) return
    let min = Infinity
    let max = -Infinity
    for (const point of points) {
      min = Math.min(min, point.x)
      max = Math.max(max, point.x)
    }
    const center = Math.max(0, Math.min(width - .001, (min + max) / 2))
    shapes.push({ points, holes: holes.map(hole => distinct(hole, true)).filter(hole => hole.length >= 3), center, staff, staffLine, min, max })
  }
}

function keepFlat(node) {
  if (node.hasAttribute('stroke-dasharray') || node.hasAttribute('filter') || node.hasAttribute('clip-path')) return true
  for (let parent = node; parent; parent = parent.parentElement) {
    for (const attribute of ['fill', 'stroke', 'color']) {
      const value = parent.style?.getPropertyValue(attribute) || parent.getAttribute(attribute)
      if (value && value !== 'none' && !BLACK.test(value)) return true
    }
  }
  return false
}

// Outward stroke offsets use the same miter limits as the original Melody ink.
function grown(points, by) {
  const deduped = distinct(points, true)
  if (deduped.length < 3) return points
  const [outer, inner] = [offset(deduped, by, true), offset(deduped, -by, true)]
  return Math.abs(ShapeUtils.area(outer)) > Math.abs(ShapeUtils.area(inner)) ? outer : inner
}

function band(points, width) {
  const deduped = distinct(points, false)
  if (deduped.length < 2) return []
  const end = (at, inward) => deduped[at].clone().addScaledVector(deduped[at].clone().sub(deduped[inward]).normalize(), width / 2)
  const last = deduped.length - 1
  const start = end(0, 1)
  deduped[last] = end(last, last - 1)
  deduped[0] = start
  return [...offset(deduped, width / 2, false), ...offset(deduped, -width / 2, false).reverse()]
}

function distinct(points, closed) {
  const result = points.filter((point, index) => index === 0 || point.distanceToSquared(points[index - 1]) > 1e-12)
  if (closed && result.length > 1 && result[0].distanceToSquared(result.at(-1)) <= 1e-12) result.pop()
  return result
}

function offset(points, by, closed) {
  const count = points.length
  const normal = (a, b) => new Vector2(a.y - b.y, b.x - a.x).normalize()
  return points.map((point, i) => {
    const incoming = closed || i > 0 ? normal(points[(i - 1 + count) % count], point) : null
    const outgoing = closed || i < count - 1 ? normal(point, points[(i + 1) % count]) : null
    const both = incoming && outgoing ? incoming.clone().add(outgoing) : null
    const mid = both?.lengthSq() > 1e-6 ? both.normalize() : incoming || outgoing
    const reach = both ? Math.min(1 / Math.max(mid.dot(incoming), 1e-3), MITRE) : 1
    return point.clone().addScaledVector(mid, by * reach)
  })
}
