import * as THREE from 'three'

const PAGE_WIDTH = 28
const TILE_WIDTH = 24
const NOTE_COLOR = new THREE.Color(0x69eee7)
const PAPER_COLOR = 0xfff2dd

function eventAt(events, time) {
  let left = 0
  let right = events.length
  while (left < right) {
    const middle = (left + right) >>> 1
    if (events[middle].tstamp <= time) left = middle + 1
    else right = middle
  }
  return events[Math.max(0, left - 1)]
}

function paperMaterial() {
  const material = new THREE.MeshBasicMaterial({ color: PAPER_COLOR })
  // Use score coordinates for the lighting gradient, so tiled engravings have no seams.
  const focus = { value: new THREE.Vector2() }
  material.onBeforeCompile = shader => {
    shader.uniforms.scoreFocus = focus
    shader.vertexShader = 'varying vec2 scorePosition;\n' + shader.vertexShader
    shader.vertexShader = shader.vertexShader.replace('#include <worldpos_vertex>',
      '#include <worldpos_vertex>\nscorePosition = (modelMatrix * vec4(transformed, 1.0)).xy;')
    shader.fragmentShader = 'uniform vec2 scoreFocus;\nvarying vec2 scorePosition;\n' + shader.fragmentShader
    shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
      vec2 displacement = (scorePosition - scoreFocus) / vec2(14.0, 10.0);
      float pool = exp(-dot(displacement, displacement));
      outgoingLight *= 0.22 + 0.78 * pool;
      #include <opaque_fragment>
    `)
  }
  return { material, focus }
}

function croppedTexture(page, left, right, maxSize) {
  const width = right - left
  const density = Math.min(2, maxSize / Math.max(width, page.height))
  const pixelWidth = Math.max(1, Math.round(width * density))
  const pixelHeight = Math.max(1, Math.round(page.height * density))
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  const bounds = page.viewBox
  svg.setAttribute('viewBox', [bounds.x + left, bounds.y, width, page.height].join(' '))
  svg.setAttribute('width', pixelWidth)
  svg.setAttribute('height', pixelHeight)
  svg.setAttribute('preserveAspectRatio', 'none')
  const engraving = page.template.cloneNode(true)
  // Preserve Verovio's full viewport inside each crop so its nested SVG keeps its original scale.
  engraving.setAttribute('x', bounds.x)
  engraving.setAttribute('y', bounds.y)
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
      context.fillStyle = '#fff'
      context.fillRect(0, 0, pixelWidth, pixelHeight)
      context.drawImage(image, 0, 0)
    } finally {
      URL.revokeObjectURL(url)
    }
    const texture = new THREE.CanvasTexture(canvas)
    texture.colorSpace = THREE.SRGBColorSpace
    return texture
  }
}

function haloTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 64
  const context = canvas.getContext('2d')
  const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32)
  gradient.addColorStop(0, 'rgba(255, 255, 255, 0.95)')
  gradient.addColorStop(.16, 'rgba(255, 255, 255, 0.55)')
  gradient.addColorStop(.43, 'rgba(255, 255, 255, 0.17)')
  gradient.addColorStop(1, 'rgba(255, 255, 255, 0)')
  context.fillStyle = gradient
  context.fillRect(0, 0, 64, 64)
  return new THREE.CanvasTexture(canvas)
}

export function createMelodyScene(host, { onError = () => {} } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
  const canvas = renderer.domElement
  canvas.setAttribute('role', 'img')
  canvas.setAttribute('aria-label', 'Three-dimensional sheet music')
  canvas.className = 'melody-canvas'
  Object.assign(canvas.style, { display: 'block', width: '100%', height: '100%' })
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.6))
  host.appendChild(canvas)

  const scene = new THREE.Scene()
  scene.background = new THREE.Color(0x0d1420)
  const camera = new THREE.PerspectiveCamera(38, 1, .1, 260)
  camera.up.set(0, 1, 0)
  const geometry = new THREE.PlaneGeometry(1, 1)
  const { material: blankPaper, focus } = paperMaterial()
  const halo = haloTexture()
  const pointGeometry = new THREE.SphereGeometry(1, 14, 10)
  const pointMaterial = new THREE.MeshBasicMaterial({ color: 0xdffefa })
  const comet = new THREE.Mesh(pointGeometry, pointMaterial)
  const cometHalo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: halo, color: NOTE_COLOR, transparent: true, opacity: .82, depthWrite: false,
    blending: THREE.AdditiveBlending,
  }))
  const tail = Array.from({ length: 9 }, (_, index) => {
    const dot = new THREE.Mesh(pointGeometry, new THREE.MeshBasicMaterial({
      color: NOTE_COLOR, transparent: true, opacity: .65 * (1 - index / 9), depthWrite: false,
    }))
    dot.scale.setScalar(.069 * (1 - index / 10))
    return dot
  })
  scene.add(comet, cometHalo, ...tail)

  const noteLights = []
  const target = new THREE.Vector3()
  const aim = new THREE.Vector3()
  const cameraOffset = new THREE.Vector3()
  const resting = new THREE.Vector3()
  const jumpStart = new THREE.Vector3()
  const jumpEnd = new THREE.Vector3()
  const nextLanding = new THREE.Vector3()
  const wanted = new Map()
  const loading = new Map()
  const pages = new Map()
  const maxTextureSize = Math.min(2048, renderer.capabilities.maxTextureSize)
  const anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy())
  const coarse = matchMedia('(prefers-reduced-motion: reduce)')
  let score
  let position
  let event
  let page
  let version = 0
  let playing = false
  let follow = true
  let snap = true
  let frame = 0
  let previousFrame = 0
  let startedAt = 0
  let duration = 0
  let disposed = false
  let incomingPage

  function resize() {
    const width = Math.max(1, host.clientWidth)
    const height = Math.max(1, host.clientHeight)
    renderer.setSize(width, height, false)
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    invalidate()
  }

  const observer = new ResizeObserver(resize)
  observer.observe(host)
  resize()

  function invalidate() {
    if (!frame && !disposed) frame = requestAnimationFrame(draw)
  }

  function draw(now) {
    frame = 0
    const delta = Math.min(.075, (now - previousFrame) / 1000 || .016)
    previousFrame = now
    const ease = coarse.matches ? 1 : 1 - Math.exp(-delta * 6.5)
    if (snap || !page) {
      aim.copy(target)
      snap = false
    } else if (follow) {
      aim.lerp(target, ease)
    }
    focus.value.copy(aim)
    const distance = score?.mode === 'line' ? 22 : camera.aspect < .85 ? 21 : 15
    cameraOffset.set(-distance * .13, -distance * .6, distance)
    camera.position.copy(aim).add(cameraOffset)
    camera.lookAt(aim)

    const showComet = playing && follow && duration > 0 && now - startedAt < duration
    comet.visible = cometHalo.visible = showComet
    for (const dot of tail) dot.visible = showComet && !coarse.matches
    if (showComet) {
      const phase = THREE.MathUtils.clamp((now - startedAt) / duration, 0, 1)
      fly(comet.position, phase)
      comet.scale.setScalar(.108)
      cometHalo.position.copy(comet.position)
      cometHalo.scale.setScalar(.83)
      tail.forEach((dot, index) => fly(dot.position, Math.max(0, phase - (index + 1) * .048)))
    }

    renderer.render(scene, camera)
    if (showComet || (follow && aim.distanceToSquared(target) > .0001)) invalidate()
  }

  function fly(point, phase) {
    point.copy(jumpStart).lerp(jumpEnd, phase)
    point.z += Math.sin(Math.PI * phase) * 1.35
  }

  function removeTiles(current) {
    for (const tile of current.tiles.values()) {
      scene.remove(tile.mesh)
      tile.texture?.dispose()
      tile.material?.dispose()
    }
    current.tiles.clear()
  }

  function clearPages() {
    for (const current of pages.values()) removeTiles(current)
    pages.clear()
    wanted.clear()
    loading.clear()
    page = undefined
  }

  async function loadPage(number) {
    if (pages.has(number)) return pages.get(number)
    if (loading.has(number)) return loading.get(number)
    const currentScore = score
    const request = Promise.resolve().then(() => currentScore.getPage(number)).then(input => {
      if (score !== currentScore || disposed || !wanted.has(number)) return
      const template = new DOMParser().parseFromString(input.svg, 'image/svg+xml').documentElement
      if (template.localName !== 'svg' || !Number.isFinite(input.width) || !Number.isFinite(input.height) ||
        input.width <= 0 || input.height <= 0) throw new Error('Melody could not read this engraving.')
      const viewBox = template.viewBox.baseVal
      const scale = score.mode === 'line'
        ? 13 / input.height
        : PAGE_WIDTH / input.width
      const current = { ...input, number, template, viewBox, scale, tiles: new Map() }
      pages.set(number, current)
      return current
    }).catch(error => {
      if (score === currentScore && wanted.has(number) && number === (event?.page ?? 1)) onError(error)
    }).finally(() => {
      if (loading.get(number) === request) loading.delete(number)
    })
    loading.set(number, request)
    return request
  }

  function scoreTile(current, number, left, right) {
    const scale = current.scale
    const mesh = new THREE.Mesh(geometry, blankPaper)
    mesh.scale.set((right - left) * scale, current.height * scale, 1)
    mesh.position.set((left + right - current.width) * scale / 2,
      current.y - current.height * scale / 2, 0)
    const tile = { mesh }
    current.tiles.set(number, tile)
    scene.add(mesh)
    croppedTexture(current, left, right, maxTextureSize).then(texture => {
      if (disposed || current.tiles.get(number) !== tile) {
        texture.dispose()
        return
      }
      texture.anisotropy = anisotropy
      tile.texture = texture
      tile.material = blankPaper.clone()
      tile.material.onBeforeCompile = blankPaper.onBeforeCompile
      tile.material.customProgramCacheKey = blankPaper.customProgramCacheKey
      tile.material.map = texture
      tile.mesh.material = tile.material
      invalidate()
    }).catch(error => {
      if (page === current && current.tiles.get(number) === tile) onError(error)
    })
  }

  function updateTiles(current, x) {
    const step = score.mode === 'line' ? TILE_WIDTH / current.scale : current.width
    const middle = Math.floor(x / step)
    const first = Math.max(0, middle - 1)
    const last = Math.min(Math.ceil(current.width / step) - 1, middle + 1)
    for (const [number, tile] of current.tiles) {
      if (number < first || number > last) {
        scene.remove(tile.mesh)
        tile.texture?.dispose()
        tile.material?.dispose()
        current.tiles.delete(number)
      }
    }
    for (let number = first; number <= last; number++) {
      if (!current.tiles.has(number)) {
        const left = number * step
        scoreTile(current, number, left, Math.min(current.width, left + step))
      }
    }
  }

  function worldPoint(current, point, output, height = .035) {
    return output.set((point.x - current.width / 2) * current.scale,
      current.y - point.y * current.scale, height)
  }

  function updateLights(ids) {
    const points = playing ? ids.map(id => page.anchors[id]).filter(Boolean) : []
    while (noteLights.length < points.length) {
      const ring = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({
        map: halo, color: NOTE_COLOR, transparent: true, opacity: .87, depthWrite: false,
        blending: THREE.AdditiveBlending,
      }))
      ring.scale.set(.78, .78, 1)
      ring.renderOrder = 1
      scene.add(ring)
      noteLights.push(ring)
    }
    noteLights.forEach((light, index) => {
      light.visible = index < points.length
      if (light.visible) worldPoint(page, points[index], light.position)
    })
  }

  function placeFrame(immediate) {
    if (!page) return
    const ids = position.ids ?? event?.active ?? []
    const anchor = page.anchors[position.anchor] ?? page.anchors[event?.anchor] ??
      ids.map(id => page.anchors[id]).find(Boolean) ?? page.anchors[event?.measureOn]
    const point = anchor ?? (event ? null : Object.values(page.anchors)[0])
    if (point) {
      worldPoint(page, point, target, 0)
      if (score.mode === 'line') target.y = page.y - page.height * page.scale / 2
      else if (Number.isFinite(point.systemY)) target.y = page.y - point.systemY * page.scale
      updateTiles(page, point.x)
    } else if (snap || immediate || !page.tiles.size) {
      worldPoint(page, { x: page.width / 2, y: page.height / 2 }, target, 0)
      updateTiles(page, page.width / 2)
    }
    updateLights(ids)

    if (immediate || !playing || !point) {
      duration = 0
      if (point) worldPoint(page, point, resting, .11)
      if (immediate) snap = true
    } else {
      worldPoint(page, point, nextLanding, .11)
      if (resting.distanceToSquared(nextLanding) > .008) {
        const now = performance.now()
        const progress = duration ? (now - startedAt) / duration : 1
        if (progress < 1) fly(jumpStart, progress)
        else jumpStart.copy(resting)
        const displacement = jumpStart.distanceTo(nextLanding)
        if (displacement > 9) {
          jumpStart.copy(nextLanding)
          jumpStart.x -= 2.2
          jumpStart.y -= .5
        }
        jumpEnd.copy(nextLanding)
        resting.copy(jumpEnd)
        startedAt = now
        duration = coarse.matches ? 0 : 150
      }
    }
    invalidate()
  }

  function showPage(number, immediate) {
    incomingPage = number
    const request = ++version
    wanted.clear()
    for (const value of [number, number - 1, number + 1]) {
      if (value >= 1 && value <= score.pageCount) wanted.set(value, true)
    }
    for (const [value, current] of pages) {
      if (!wanted.has(value)) {
        removeTiles(current)
        pages.delete(value)
      }
    }
    loadPage(number).then(current => {
      if (request !== version || disposed) return
      incomingPage = undefined
      if (!current) return
      const previous = page
      page = current
      page.y ??= previous
        ? previous.y + (number < previous.number ? page.height * page.scale + 2.2 : -previous.height * previous.scale - 2.2)
        : 0
      for (const tile of page.tiles.values()) tile.mesh.position.y = page.y - page.height * page.scale / 2
      canvas.dataset.page = number
      placeFrame(immediate || !previous || Math.abs(previous.number - number) > 1)
      if (score.mode !== 'line') preloadNeighbors()
    })
  }

  function preloadNeighbors() {
    const center = page
    for (const number of [center.number - 1, center.number + 1]) {
      if (!wanted.has(number)) continue
      loadPage(number).then(current => {
        if (!current || page !== center || disposed) return
        current.y ??= center.y + (number < center.number ? current.height * current.scale + 2.2 : -center.height * center.scale - 2.2)
        updateTiles(current, current.width / 2)
        invalidate()
      })
    }
  }

  function contextLost(event) {
    event.preventDefault()
    onError(new Error('The browser paused the 3D graphics context.'))
  }
  canvas.addEventListener('webglcontextlost', contextLost)

  function setPosition(next, immediate = false) {
    if (!score) return
    const previous = position
    const nextEvent = eventAt(score.events, next.milliseconds)
    position = next
    playing = !!next.playing
    follow = next.follow !== false
    const changed = immediate || !previous || nextEvent !== event || playing !== !!previous.playing ||
      follow !== (previous.follow !== false) || next.anchor !== previous.anchor ||
      next.ids?.join(' ') !== previous.ids?.join(' ')
    event = nextEvent
    const number = event?.page ?? 1
    if (!changed) return
    if (incomingPage !== undefined && number !== incomingPage) {
      // A seek may return to the already shown page while another render is pending.
      version++
      incomingPage = undefined
    }
    if (number === page?.number) {
      placeFrame(immediate)
    } else if (number !== incomingPage) {
      showPage(number, immediate)
    }
  }

  return {
    setScore(next) {
      version++
      clearPages()
      event = undefined
      position = undefined
      incomingPage = undefined
      score = next
      snap = true
      duration = 0
      playing = false
      resting.set(0, 0, 0)
      for (const light of noteLights) light.visible = false
      delete canvas.dataset.page
      if (score?.pageCount) setPosition({ milliseconds: 0 }, true)
      else invalidate()
    },
    setPosition,
    dispose() {
      disposed = true
      version++
      cancelAnimationFrame(frame)
      observer.disconnect()
      canvas.removeEventListener('webglcontextlost', contextLost)
      clearPages()
      for (const light of noteLights) light.material.dispose()
      for (const dot of tail) dot.material.dispose()
      cometHalo.material.dispose()
      pointMaterial.dispose()
      pointGeometry.dispose()
      geometry.dispose()
      blankPaper.dispose()
      halo.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      canvas.remove()
    },
  }
}
