// WebGL scene adapted from Melody by Manh Ng. See /melody-LICENSE.txt.
import * as THREE from 'three'
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js'
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js'
import { BokehPass } from 'three/addons/postprocessing/BokehPass.js'
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js'
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js'
import { createMelodyEngraving } from './melody/engraving.js'
import { createPaper } from './melody/paper.js'
import { createLights } from './melody/lights.js'
import { createPulse, noteLooks } from './melody/looks.js'
import { DEFAULT_CAMERA_VIEW } from './melodyView.js'

const CAMERA_AZIMUTH = new THREE.Vector2(-20, -22).normalize()
const CAMERA_DISTANCE = Math.hypot(20, 22, 6)
const FILL_AT = new THREE.Vector3(-3, 0, 10)
const FILL_POWER = 30
const BLOOM = .25
const TILE_WIDTH = 55
const LIGHT_SEGMENT = 24
const LIGHT_HISTORY = 14
const NO_LIGHTS = () => 0

function upperBound(events, time, key) {
  let left = 0
  let right = events.length
  while (left < right) {
    const middle = (left + right) >>> 1
    if (events[middle][key] <= time) left = middle + 1
    else right = middle
  }
  return left
}

function eventAt(events, time) {
  return events[Math.max(0, upperBound(events, time, 'tstamp') - 1)]
}

/** Tanner Helland's approximation of black-body colour in sRGB. */
function setLightTemperature(color, kelvin) {
  const temperature = kelvin / 100
  const red = temperature <= 66 ? 255 : 329.698727446 * (temperature - 60) ** -.1332047592
  const green = temperature <= 66
    ? 99.4708025861 * Math.log(temperature) - 161.1195681661
    : 288.1221695283 * (temperature - 60) ** -.0755148492
  const blue = temperature >= 66 ? 255 : 138.5177312231 * Math.log(temperature - 10) - 305.0447927307
  const channel = value => THREE.MathUtils.clamp(value / 255, 0, 1)
  color.setRGB(channel(red), channel(green), channel(blue), THREE.SRGBColorSpace)
}

function croppedTexture(page, left, right, maxSize) {
  const width = right - left
  const density = Math.min(2, maxSize / Math.max(width, page.height))
  const pixelWidth = Math.max(1, Math.round(width * density))
  const pixelHeight = Math.max(1, Math.round(page.height * density))
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('viewBox', [left, 0, width, page.height].join(' '))
  svg.setAttribute('width', pixelWidth)
  svg.setAttribute('height', pixelHeight)
  svg.setAttribute('preserveAspectRatio', 'none')
  const engraving = page.template.cloneNode(true)
  // Preserve Verovio's full viewport inside each crop so its nested SVG keeps its original scale.
  engraving.setAttribute('width', page.width)
  engraving.setAttribute('height', page.height)
  svg.append(engraving)
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(svg)], { type: 'image/svg+xml' }))
  const image = new Image()
  return image.decode ? loadImage() : new Promise((resolve, reject) => {
    image.onload = () => resolve(makeTexture())
    image.onerror = () => {
      URL.revokeObjectURL(url)
      reject(new Error('Could not draw the score in Melody.'))
    }
    image.src = url
  })

  async function loadImage() {
    try {
      image.src = url
      await image.decode()
    } catch {
      URL.revokeObjectURL(url)
      throw new Error('Could not draw the score in Melody.')
    }
    return makeTexture()
  }

  function makeTexture() {
    const canvas = document.createElement('canvas')
    canvas.width = pixelWidth
    canvas.height = pixelHeight
    const context = canvas.getContext('2d')
    try {
      context.drawImage(image, 0, 0)
    } finally {
      URL.revokeObjectURL(url)
    }
    const texture = new THREE.CanvasTexture(canvas)
    texture.colorSpace = THREE.SRGBColorSpace
    return texture
  }
}

function scoreAttacks(events, pitches) {
  const held = new Map()
  const byPage = new Map()
  const pitchesAtTime = new Map()
  for (const [, pitch, milliseconds, id] of pitches) {
    pitchesAtTime.set(id + ':' + milliseconds, pitch)
  }
  for (const event of events) {
    const seconds = event.tstamp / 1000
    for (const id of event.off ?? []) {
      const note = held.get(id)
      if (note) note.end = Math.max(note.start + .01, seconds)
      held.delete(id)
    }
    for (const id of event.on ?? []) {
      const note = {
        id, start: seconds, end: seconds + .25,
        pitch: pitchesAtTime.get(id + ':' + event.tstamp) ?? 60,
        velocity: 80,
      }
      if (!byPage.has(event.page)) byPage.set(event.page, [])
      byPage.get(event.page).push(note)
      held.set(id, note)
    }
  }
  return byPage
}

// Match chord members to the preceding chord on the same staff, as in Melody's flight planner.
function prepareFlights(current, source, looksByNote) {
  const notes = []
  const flights = []
  const looks = []
  const staffs = new Map()
  for (const note of source) {
    const point = current.anchors[note.id]
    if (!point) continue
    const index = notes.length
    notes.push(note)
    looks.push(looksByNote.get(note))
    const staff = (point.systemY ?? 0) + ':' + (point.staff ?? (point.y > point.systemY ? 2 : 1))
    if (!staffs.has(staff)) staffs.set(staff, new Map())
    const chords = staffs.get(staff)
    // Expressive performances spread a notated chord across several milliseconds.
    const onset = note.milliseconds ?? note.start * 1000
    if (!chords.has(onset)) chords.set(onset, [])
    chords.get(onset).push(index)
  }
  for (const chords of staffs.values()) {
    let before = []
    const orderedChords = [...chords.values()].sort((a, b) => notes[a[0]].start - notes[b[0]].start)
    for (const chord of orderedChords) {
      chord.sort((a, b) => notes[a].pitch - notes[b].pitch)
      chord.forEach((index, order) => {
        const note = notes[index]
        const point = current.anchors[note.id]
        const [x, y] = pagePoint(current, point)
        const previous = notes[before[Math.round(order * (before.length - 1) / Math.max(chord.length - 1, 1))]]
        const origin = previous && previous.start < note.start
          ? pagePoint(current, current.anchors[previous.id])
          : null
        const close = origin && Math.abs(origin[0] - x) <= 15 && Math.abs(origin[1] - y) <= 12
        const launch = close ? Math.max(note.start - .45, previous.start) : note.start - .45
        const [fromX, fromY] = close ? origin : [x - 12, y + 6]
        flights.push([index, launch, note.start, fromX, fromY, x, y])
      })
      before = chord
    }
  }
  flights.sort((left, right) => left[2] - right[2])
  return { flights, looks }
}

function pagePoint(current, point) {
  return [(point.x - current.width / 2) * current.scale, current.y - point.y * current.scale]
}

export function createMelodyScene(host, { onError = () => {}, onPageChange = () => {} } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance' })
  const canvas = renderer.domElement
  canvas.setAttribute('role', 'img')
  canvas.setAttribute('aria-label', 'Three-dimensional sheet music')
  canvas.className = 'melody-canvas'
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  renderer.toneMapping = THREE.AgXToneMapping
  host.appendChild(canvas)

  const scene = new THREE.Scene()
  scene.background = new THREE.Color(0, 0, 0)
  const overlay = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(30, 1, .5, 3000)
  const fill = new THREE.PointLight(new THREE.Color(.9, .92, 1), FILL_POWER, 0, 2)
  const scoreLight = new THREE.DirectionalLight(0xffffff, 0)
  const focusLight = new THREE.PointLight(0xffffff, 0)
  scoreLight.position.set(0, 0, 1)
  scene.add(fill, scoreLight, scoreLight.target, focusLight)
  const anisotropy = renderer.capabilities.getMaxAnisotropy()
  const paper = createPaper(anisotropy)
  scene.add(paper.mesh)
  const inkMaterials = [
    new THREE.MeshStandardMaterial({ color: new THREE.Color(.006, .006, .006), roughness: .3 }),
    new THREE.MeshStandardMaterial({ color: new THREE.Color(.015, .015, .015), roughness: .6 }),
  ]
  const textPlane = new THREE.PlaneGeometry(1, 1)

  const target = new THREE.WebGLRenderTarget(1, 1, { type: THREE.HalfFloatType })
  const composer = new EffectComposer(renderer, target)
  composer.readBuffer.samples = 4
  composer.addPass(new RenderPass(scene, camera))
  const focus = new BokehPass(scene, camera, { focus: 30, aperture: .00025, maxblur: .004 })
  composer.addPass(focus)
  const effects = new RenderPass(overlay, camera)
  effects.clear = false
  composer.addPass(effects)
  const bloom = new UnrealBloomPass(new THREE.Vector2(1, 1), BLOOM, 0, 1.2)
  bloom.compositeMaterial.uniforms.bloomFactors.value = [1, .45, .08, .01, 0]
  composer.addPass(bloom)
  const output = new OutputPass()
  composer.addPass(output)

  const buffer = new THREE.Vector2()
  const aim = new THREE.Vector3()
  const destination = new THREE.Vector3()
  const right = new THREE.Vector3(-CAMERA_AZIMUTH.y, CAMERA_AZIMUTH.x, 0)
  const up = new THREE.Vector3()
  const backward = new THREE.Vector3()
  const orientation = new THREE.Matrix4()
  const pages = new Map()
  const pending = new Map()
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)')
  const maxTextureSize = Math.min(2048, renderer.capabilities.maxTextureSize)
  let score
  let current
  let events = []
  let attacks = new Map()
  let aligned = null
  let looks = new Map()
  let view = DEFAULT_CAMERA_VIEW
  let lights
  let pulse = NO_LIGHTS
  let currentFlights = []
  let currentLooks = []
  let lightSegment = null
  let position
  let event
  let targetPage
  let frame
  let lastFrame
  let cameraBack = 1
  let snap = true
  let disposed = false

  function updateProjection() {
    const halfAngle = THREE.MathUtils.degToRad(view.fieldOfView / 2)
    camera.fov = THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(halfAngle) / camera.aspect))
    camera.updateProjectionMatrix()
  }

  function resize() {
    const { clientWidth: width, clientHeight: height } = host
    if (!width || !height) return
    renderer.setSize(width, height, false)
    composer.setSize(width, height)
    camera.aspect = width / height
    updateProjection()
    lights?.setViewHeight(renderer.getDrawingBufferSize(buffer).y)
    invalidate()
  }

  function setView(next) {
    view = { ...DEFAULT_CAMERA_VIEW, ...next }
    updateProjection()
    scoreLight.intensity = view.backgroundLight === 'overhead' ? view.lightBrightness / 100 : 0
    focusLight.intensity = 0
    setLightTemperature(scoreLight.color, view.lightTemperature)
    focusLight.color.copy(scoreLight.color)
    invalidate()
  }

  function invalidate() {
    if (!frame && !disposed) frame = requestAnimationFrame(draw)
  }

  function draw(now) {
    frame = null
    if (!current) {
      renderer.setRenderTarget(null)
      renderer.clear()
      return
    }
    const delta = Math.min(.075, (now - (lastFrame ?? now)) / 1000)
    lastFrame = now
    const seconds = position?.seconds ?? (position?.milliseconds ?? 0) / 1000
    const effectTime = position?.playing ? seconds : seconds === 0 ? -.46 : seconds
    renderLightSegment(effectTime)
    const swell = pulse(effectTime)
    const { centre, back } = frameAt(effectTime)
    if (snap || reduceMotion.matches) {
      aim.set(centre, destination.y, 0)
      cameraBack = back
    } else {
      const elapsed = Math.max(.016, delta)
      const move = 1 - Math.exp(-elapsed * 6.5)
      aim.x = THREE.MathUtils.lerp(aim.x, centre, move)
      aim.y = THREE.MathUtils.lerp(aim.y, destination.y, move)
      cameraBack = THREE.MathUtils.lerp(cameraBack, back, 1 - Math.exp(-elapsed * 4))
    }
    snap = false
    let distance = CAMERA_DISTANCE * cameraBack
    if (camera.aspect < .7) distance *= 1.15
    const elevation = THREE.MathUtils.degToRad(view.elevation)
    const height = Math.sin(elevation)
    const horizontal = view.elevation === 90 ? 0 : Math.cos(elevation)
    backward.set(CAMERA_AZIMUTH.x * horizontal, CAMERA_AZIMUTH.y * horizontal, height)
    camera.position.copy(aim).addScaledVector(backward, distance)
    up.crossVectors(backward, right)
    camera.quaternion.setFromRotationMatrix(orientation.makeBasis(right, up, backward))
    const projectedTilt = Math.atan2(-CAMERA_AZIMUTH.x * height, -CAMERA_AZIMUTH.y)
    camera.rotateZ(projectedTilt - THREE.MathUtils.degToRad(view.scoreTilt))

    if (view.backgroundLight === 'camera') {
      focusLight.position.set(aim.x, aim.y, distance)
      focusLight.intensity = view.lightBrightness / 100 * distance ** 2
    }
    const spread = cameraBack ** .6
    fill.position.copy(aim).addScaledVector(FILL_AT, spread)
    fill.intensity = FILL_POWER * spread ** 2 * (1 + .4 * swell)
    focus.uniforms.focus.value = distance
    bloom.strength = BLOOM + .3 * swell
    if (reduceMotion.matches) effects.enabled = false
    else effects.enabled = true
    lights?.setTime(effectTime)
    composer.render()
    if (position?.playing || Math.abs(aim.x - centre) + Math.abs(aim.y - destination.y) > .01 ||
      Math.abs(cameraBack - back) > .01) invalidate()
  }

  function disposeTile(tile) {
    scene.remove(tile.mesh)
    tile.mesh.geometry.dispose()
    if (tile.text) {
      scene.remove(tile.text)
      tile.text.material.map.dispose()
      tile.text.material.dispose()
    }
  }

  function removePage(page) {
    for (const tile of page.tiles.values()) disposeTile(tile)
    page.tiles.clear()
  }

  function replaceLights() {
    removeLights()
    currentFlights = []
    currentLooks = []
    pulse = NO_LIGHTS
    lightSegment = null
    if (!current) return
    const source = (aligned ?? attacks).get(current.number) ?? []
    if (!source.length) return
    const { flights, looks: preparedLooks } = prepareFlights(current, source, looks)
    currentFlights = flights
    currentLooks = preparedLooks
    pulse = createPulse({ flights }, preparedLooks)
  }

  function removeLights() {
    if (lights) {
      scene.remove(lights.paper)
      overlay.remove(lights.overlay)
      lights.dispose()
      lights = null
    }
  }

  function renderLightSegment(seconds) {
    const segment = Math.floor(seconds / LIGHT_SEGMENT)
    if (segment === lightSegment || !currentFlights.length) return
    lightSegment = segment
    removeLights()
    const first = Math.max(0, upperBound(currentFlights, segment * LIGHT_SEGMENT - LIGHT_HISTORY, 2) - 1)
    const last = upperBound(currentFlights, (segment + 1) * LIGHT_SEGMENT + 1, 2)
    const flights = currentFlights.slice(first, last)
    if (!flights.length) return
    lights = createLights({ flights, held: [], ties: [], settings: { fps: 60, arc: .35, maxArc: 4 } }, currentLooks)
    lights.setViewHeight(renderer.getDrawingBufferSize(buffer).y)
    scene.add(lights.paper)
    overlay.add(lights.overlay)
  }

  function frameAt(seconds) {
    let left = destination.x
    let right = destination.x
    let vertical = 0
    const first = upperBound(currentFlights, seconds - .4, 2)
    const last = upperBound(currentFlights, seconds + .45, 2)
    // Frame the nearby flight paths, with a little lookahead. Score breaks belong to separate shots.
    for (let index = first; index < last; index++) {
      const [, launch, , fromX, fromY, x, y] = currentFlights[index]
      if (launch > seconds + .15 || Math.abs(y - destination.y) > 18) continue
      left = Math.min(left, fromX, x)
      right = Math.max(right, fromX, x)
      vertical = Math.max(vertical, Math.abs(y - destination.y), Math.abs(fromY - destination.y))
    }
    const centre = position?.playing ? (left + right) / 2 - 1.75 : destination.x
    const radius = Math.max(right - centre, centre - left, vertical * .9)
    return { centre, back: THREE.MathUtils.clamp((radius + 4) / 17, 1, 1.75) }
  }

  function setPerformance(notes, timeForScore) {
    aligned = null
    if (notes?.length || timeForScore) {
      aligned = new Map()
      if (notes?.length) {
        for (const note of notes) {
          const number = eventAt(events, note.milliseconds)?.page ?? 1
          if (!aligned.has(number)) aligned.set(number, [])
          aligned.get(number).push(note)
        }
      } else {
        for (const [number, pageNotes] of attacks) {
          aligned.set(number, pageNotes.map(note => ({
            ...note,
            start: timeForScore(note.start * 1000),
            end: timeForScore(note.end * 1000),
          })))
        }
      }
    }
    const allNotes = [...(aligned ?? attacks).values()].flat()
    const values = noteLooks({ notes: allNotes.map(note => [
      note.pitch ?? 60, note.velocity ?? 80, Math.max(.01, note.end - note.start),
    ]) })
    looks = new Map(allNotes.map((note, index) => [note, values[index]]))
    replaceLights()
    invalidate()
  }

  function loadPage(number) {
    if (pages.has(number)) return Promise.resolve(pages.get(number))
    if (pending.has(number)) return pending.get(number)
    const selection = score
    const request = Promise.resolve().then(() => selection.getPage(number)).then(data => {
      if (disposed || score !== selection || Math.abs(number - targetPage) > 1) return
      const engraving = createMelodyEngraving(data.svg, data.width, data.height)
      const template = new DOMParser().parseFromString(engraving.textSvg, 'image/svg+xml').documentElement
      const page = { ...data, engraving, template, number, scale: 1 / engraving.staffSpace, tiles: new Map() }
      pages.set(number, page)
      return page
    }).catch(error => {
      if (score === selection && number === targetPage && error.name !== 'AbortError') onError(error)
    }).finally(() => {
      if (pending.get(number) === request) pending.delete(number)
    })
    pending.set(number, request)
    return request
  }

  function drawTile(page, index, left, right) {
    const scale = page.scale
    const x = (left + right - page.width) * scale / 2
    const y = page.y - page.height * scale / 2
    const mesh = new THREE.Mesh(page.engraving.geometry(left, right, scale), inkMaterials)
    mesh.position.set(x, y, 0)
    scene.add(mesh)
    const tile = { mesh }
    page.tiles.set(index, tile)
    croppedTexture(page, left, right, maxTextureSize).then(texture => {
      if (disposed || page.tiles.get(index) !== tile) {
        texture.dispose()
        return
      }
      texture.anisotropy = anisotropy
      const material = new THREE.MeshStandardMaterial({
        map: texture, transparent: true, alphaTest: .08, depthWrite: false, roughness: .6,
      })
      tile.text = new THREE.Mesh(textPlane, material)
      tile.text.position.set(x, y, .007)
      tile.text.scale.set((right - left) * scale, page.height * scale, 1)
      scene.add(tile.text)
      invalidate()
    }).catch(error => {
      if (current === page && page.tiles.get(index) === tile) onError(error)
    })
  }

  function updateTiles(page, x) {
    const step = score.mode === 'line' ? TILE_WIDTH / page.scale : page.width
    const index = Math.floor(x / step)
    const first = Math.max(0, index - 1)
    const last = Math.min(Math.ceil(page.width / step) - 1, index + 1)
    for (const [number, tile] of page.tiles) {
      if (number >= first && number <= last) continue
      disposeTile(tile)
      page.tiles.delete(number)
    }
    for (let number = first; number <= last; number++) {
      if (!page.tiles.has(number)) drawTile(page, number, number * step, Math.min(page.width, (number + 1) * step))
    }
  }

  function placeFrame(immediate = false) {
    if (!current) return
    const { anchors, width, height, scale } = current
    const point = anchors[position?.anchor] ?? anchors[event?.anchor] ?? anchors[event?.measureOn]
      ?? (position?.ids ?? event?.active ?? []).map(id => anchors[id]).find(Boolean)
      ?? Object.values(anchors)[0] ?? { x: width / 2, y: height / 2 }
    const [x, y] = pagePoint(current, { ...point, y: point.systemY ?? point.y })
    destination.set(x - 1.75, y, 0)
    updateTiles(current, point.x)
    if (immediate) snap = true
    invalidate()
  }

  function nextPage(number, immediate) {
    targetPage = number
    for (const [key, page] of pages) {
      if (Math.abs(key - number) <= 1) continue
      removePage(page)
      pages.delete(key)
    }
    loadPage(number).then(page => {
      if (!page || disposed || targetPage !== number || pages.get(number) !== page || current === page) return
      const previous = current
      current = page
      current.y ??= previous
        ? previous.y + (number < previous.number ? page.height * page.scale + 4 : -previous.height * previous.scale - 4)
        : 0
      const length = page.width * page.scale
      const height = page.height * page.scale
      paper.fit(length, Math.max(320, height + 160), 0, page.y - height / 2)
      canvas.dataset.page = number
      onPageChange(number)
      replaceLights()
      placeFrame(immediate || !previous || Math.abs(previous.number - number) > 1)

      for (const candidate of [number - 1, number + 1]) {
        if (candidate < 1 || candidate > score.pageCount) continue
        loadPage(candidate).then(neighbor => {
          if (!neighbor || current !== page) return
          neighbor.y ??= page.y + (candidate < number
            ? neighbor.height * neighbor.scale + 4
            : -page.height * page.scale - 4)
          updateTiles(neighbor, neighbor.width / 2)
          invalidate()
        })
      }
    }).catch(error => {
      if (number === targetPage && !disposed) onError(error)
    })
  }

  function setPosition(next, immediate = false) {
    if (!score) return
    const before = event
    const previous = position
    position = next
    event = eventAt(events, next.milliseconds)
    const number = event?.page ?? 1
    if (number !== targetPage) nextPage(number, immediate)
    else if (number === current?.number && (immediate || before !== event || previous?.anchor !== next.anchor)) placeFrame(immediate)
    invalidate()
  }

  function clearPages() {
    for (const page of pages.values()) removePage(page)
    pages.clear()
    pending.clear()
    current = null
    targetPage = null
    replaceLights()
  }

  function contextLost(event) {
    event.preventDefault()
    onError(new Error('The browser paused the 3D graphics context.'))
  }

  const observer = new ResizeObserver(resize)
  observer.observe(host)
  canvas.addEventListener('webglcontextlost', contextLost)
  setView(view)
  resize()

  return {
    setView,
    setScore(next) {
      clearPages()
      score = next
      events = score?.events ?? []
      attacks = scoreAttacks(events, [])
      event = null
      position = null
      delete canvas.dataset.page
      setPerformance(null)
      if (score?.pageCount) {
        setPosition({ milliseconds: 0 }, true)
        const selection = score
        Promise.resolve(score.getPerformanceScoreNotes?.()).then(notes => {
          if (!notes?.length || disposed || score !== selection) return
          attacks = scoreAttacks(events, notes)
          if (!aligned) setPerformance(null)
        }).catch(error => {
          if (score === selection && error.name !== 'AbortError') onError(error)
        })
      }
      invalidate()
    },
    setPerformance,
    setPosition,
    dispose() {
      disposed = true
      cancelAnimationFrame(frame)
      observer.disconnect()
      canvas.removeEventListener('webglcontextlost', contextLost)
      clearPages()
      paper.dispose()
      for (const material of inkMaterials) material.dispose()
      textPlane.dispose()
      focus.dispose()
      bloom.dispose()
      output.dispose()
      composer.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      canvas.remove()
    },
  }
}
