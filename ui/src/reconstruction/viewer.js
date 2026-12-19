// Three.js viewport for the Photo-to-3D Disaster Digital Twin workspace.
// Owns the RGB/depth point cloud (with soft circular sprites & density control),
// AI-estimated photo-textured visible-surface mesh, and semi-transparent structural overlays.
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { TransformControls } from 'three/examples/jsm/controls/TransformControls.js'

const PROVENANCE_COLOUR = {
  AI_ESTIMATED: 0xa78bfa,
  OPERATOR_DEFINED: 0x22d3ee,
  VERIFIED_MEASUREMENT: 0x14b8a6,
  SYNTHETIC_BENCHMARK: 0x64748b,
}
const UNKNOWN_COLOUR = 0x64748b

const VIEW_DIRECTIONS = {
  iso: [0.45, -1.25, 0.42],
  top: [0, 0.001, 1],
  front: [0, -1, 0.001],
  side: [1, 0.001, 0.001],
}

function depthColour(t, out, i) {
  const near = [0xf5 / 255, 0xaa / 255, 0x1c / 255]
  const far = [0x38 / 255, 0xbd / 255, 0xf8 / 255]
  out[i] = near[0] + (far[0] - near[0]) * t
  out[i + 1] = near[1] + (far[1] - near[1]) * t
  out[i + 2] = near[2] + (far[2] - near[2]) * t
}

function createSoftSpriteTexture() {
  if (typeof document === 'undefined') return null
  const canvas = document.createElement('canvas')
  canvas.width = 64
  canvas.height = 64
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  const grad = ctx.createRadialGradient(32, 32, 2, 32, 32, 30)
  grad.addColorStop(0, 'rgba(255,255,255,1)')
  grad.addColorStop(0.65, 'rgba(255,255,255,0.92)')
  grad.addColorStop(1, 'rgba(255,255,255,0)')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, 64, 64)
  const tex = new THREE.CanvasTexture(canvas)
  tex.needsUpdate = true
  return tex
}

export function createReconViewer(container, { onSelect = () => {}, onHover = () => {}, onTransformEnd = () => {} } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  renderer.localClippingEnabled = true
  container.appendChild(renderer.domElement)

  const scene = new THREE.Scene()
  scene.background = new THREE.Color('#080D16')

  const persp = new THREE.PerspectiveCamera(45, 1, 0.01, 2000)
  const ortho = new THREE.OrthographicCamera(-1, 1, 1, -1, -1000, 2000)
  let camera = persp
  camera.up.set(0, 0, 1)
  ortho.up.set(0, 0, 1)

  const controls = new OrbitControls(camera, renderer.domElement)
  controls.enableDamping = true
  controls.dampingFactor = 0.08

  const transform = new TransformControls(camera, renderer.domElement)
  transform.addEventListener('dragging-changed', (e) => {
    controls.enabled = !e.value
    const mesh = transform.object
    if (!e.value && mesh) onTransformEnd(mesh.userData.id, readMesh(mesh))
  })
  scene.add(transform.getHelper())

  scene.add(new THREE.AmbientLight('#ffffff', 0.78))
  const sun = new THREE.DirectionalLight('#ffffff', 0.85)
  sun.position.set(5, -6, 10)
  scene.add(sun)

  const layers = {
    cloud: new THREE.Group(),
    surface: new THREE.Group(),
    objects: new THREE.Group(),
    bounds: new THREE.Group(),
    grid: new THREE.Group(),
    axes: new THREE.Group(),
  }
  Object.values(layers).forEach((g) => scene.add(g))

  // Named overlay groups owned by other modules (rescue routes, removal displacement, reassessment).
  // The viewer only attaches and detaches them; it never reads their geometry.
  const overlays = new Map()

  const grid = new THREE.GridHelper(20, 20, '#26364A', '#172335')
  grid.rotateX(Math.PI / 2)
  layers.grid.add(grid)
  layers.axes.add(new THREE.AxesHelper(2))

  const spriteTex = createSoftSpriteTexture()

  let points = null
  let surfaceMesh = null
  let surfaceWire = null
  let surfaceTexture = null
  let surfaceStats = { vertices: 0, triangles: 0 }
  let boundsBox = null
  let cloudData = null
  let colorMode = 'rgb'
  let pointSizeFactor = 6
  let pointDensity = 1.0
  let useSprite = true
  let cloudDiagonal = 1
  let opacity = 1
  let surfaceOpacity = 0.96
  let textureVisible = true
  let wireframeVisible = false
  let transparentObjects = true
  let sectionZ = null
  let nearClipY = null
  let farClipY = null
  const meshes = new Map()
  let selectedId = null
  let hoveredId = null
  let transformMode = 'translate'
  let lastFrameMs = 0

  const sectionPlane = new THREE.Plane(new THREE.Vector3(0, 0, -1), 0)
  const nearPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0)
  const farPlane = new THREE.Plane(new THREE.Vector3(0, -1, 0), 0)

  function activeClippingPlanes() {
    const planes = []
    if (sectionZ != null) planes.push(sectionPlane)
    if (nearClipY != null) planes.push(nearPlane)
    if (farClipY != null) planes.push(farPlane)
    return planes
  }

  function applyClipping() {
    const planes = activeClippingPlanes()
    if (points) points.material.clippingPlanes = planes
    if (surfaceMesh) surfaceMesh.material.clippingPlanes = planes
    if (surfaceWire) surfaceWire.material.clippingPlanes = planes
    for (const m of meshes.values()) m.material.clippingPlanes = planes
  }

  function setCloud(arrays, bounds) {
    disposeCloud()
    if (!arrays || arrays.count === 0) return
    const n = arrays.count
    const depthColors = new Float32Array(n * 3)
    const ys = new Float32Array(n)
    for (let i = 0; i < n; i++) ys[i] = arrays.positions[i * 3 + 1]
    const sorted = Float32Array.from(ys).sort()
    const lo = sorted[Math.floor(n * 0.02)]
    const hi = sorted[Math.min(n - 1, Math.floor(n * 0.98))]
    const span = Math.max(hi - lo, 1e-9)
    for (let i = 0; i < n; i++) {
      const t = Math.min(1, Math.max(0, (ys[i] - lo) / span))
      depthColour(t, depthColors, i * 3)
    }
    cloudData = { positions: arrays.positions, colors: arrays.colors, depthColors, bounds, count: n }
    if (bounds) {
      cloudDiagonal = Math.max(1e-6, new THREE.Vector3(...bounds.max).distanceTo(new THREE.Vector3(...bounds.min)))
    }
    buildPoints()
    buildBounds()
  }

  function buildPoints() {
    if (points) {
      layers.cloud.remove(points)
      points.geometry.dispose()
      points.material.dispose()
      points = null
    }
    if (!cloudData) return

    const step = pointDensity >= 0.99 ? 1 : Math.max(1, Math.round(1 / Math.max(0.05, pointDensity)))
    let posAttr
    let colAttr
    if (step === 1) {
      posAttr = new THREE.BufferAttribute(cloudData.positions, 3)
      colAttr =
        colorMode === 'depth'
          ? new THREE.BufferAttribute(cloudData.depthColors, 3)
          : new THREE.BufferAttribute(cloudData.colors, 3, true)
    } else {
      const count = Math.ceil(cloudData.count / step)
      const subPos = new Float32Array(count * 3)
      const subCol = colorMode === 'depth' ? new Float32Array(count * 3) : new Uint8Array(count * 3)
      const srcCol = colorMode === 'depth' ? cloudData.depthColors : cloudData.colors
      let j = 0
      for (let i = 0; i < cloudData.count && j < count; i += step, j++) {
        subPos[j * 3] = cloudData.positions[i * 3]
        subPos[j * 3 + 1] = cloudData.positions[i * 3 + 1]
        subPos[j * 3 + 2] = cloudData.positions[i * 3 + 2]
        subCol[j * 3] = srcCol[i * 3]
        subCol[j * 3 + 1] = srcCol[i * 3 + 1]
        subCol[j * 3 + 2] = srcCol[i * 3 + 2]
      }
      posAttr = new THREE.BufferAttribute(subPos, 3)
      colAttr = new THREE.BufferAttribute(subCol, 3, colorMode !== 'depth')
    }

    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', posAttr)
    geo.setAttribute('color', colAttr)
    geo.computeBoundingSphere()

    const mat = new THREE.PointsMaterial({
      size: (pointSizeFactor * cloudDiagonal) / 1000,
      vertexColors: true,
      map: useSprite ? spriteTex : null,
      alphaTest: useSprite ? 0.15 : 0,
      transparent: opacity < 1 || useSprite,
      opacity,
      depthWrite: opacity >= 1,
      sizeAttenuation: true,
    })
    points = new THREE.Points(geo, mat)
    layers.cloud.add(points)
    applyClipping()
  }

  function disposeSurfaceMesh() {
    if (surfaceMesh) {
      layers.surface.remove(surfaceMesh)
      surfaceMesh.geometry.dispose()
      surfaceMesh.material.dispose()
      surfaceMesh = null
    }
    if (surfaceWire) {
      layers.surface.remove(surfaceWire)
      surfaceWire.geometry.dispose()
      surfaceWire.material.dispose()
      surfaceWire = null
    }
    if (surfaceTexture) {
      surfaceTexture.dispose()
      surfaceTexture = null
    }
    surfaceStats = { vertices: 0, triangles: 0 }
  }

  function setSurfaceMesh(meshData, sourceImageEl = null) {
    disposeSurfaceMesh()
    if (!meshData || meshData.triangleCount === 0) return

    const geo = new THREE.BufferGeometry()
    geo.setAttribute('position', new THREE.BufferAttribute(meshData.positions, 3))
    geo.setAttribute('uv', new THREE.BufferAttribute(meshData.uvs, 2))
    geo.setIndex(new THREE.BufferAttribute(meshData.indices, 1))

    // Depth-colored vertex attribute so DEPTH mode works on the mesh too
    const n = meshData.vertexCount
    const dCols = new Float32Array(n * 3)
    let minY = Infinity
    let maxY = -Infinity
    for (let i = 0; i < n; i++) {
      const y = meshData.positions[i * 3 + 1]
      if (y > 0) {
        if (y < minY) minY = y
        if (y > maxY) maxY = y
      }
    }
    const span = Math.max(1e-6, maxY - minY)
    for (let i = 0; i < n; i++) {
      const y = meshData.positions[i * 3 + 1]
      const t = y > 0 ? Math.min(1, Math.max(0, (y - minY) / span)) : 1
      depthColour(t, dCols, i * 3)
    }
    geo.setAttribute('color', new THREE.BufferAttribute(dCols, 3))
    geo.computeVertexNormals()
    geo.computeBoundingSphere()

    if (sourceImageEl) {
      surfaceTexture = new THREE.Texture(sourceImageEl)
      surfaceTexture.colorSpace = THREE.SRGBColorSpace
      surfaceTexture.minFilter = THREE.LinearMipmapLinearFilter
      surfaceTexture.magFilter = THREE.LinearFilter
      surfaceTexture.generateMipmaps = true
      surfaceTexture.anisotropy = Math.min(8, renderer.capabilities?.getMaxAnisotropy?.() || 1)
      surfaceTexture.needsUpdate = true
    }

    const useTex = textureVisible && colorMode !== 'depth' && surfaceTexture !== null
    const mat = new THREE.MeshStandardMaterial({
      map: useTex ? surfaceTexture : null,
      vertexColors: !useTex,
      roughness: 0.85,
      metalness: 0.02,
      side: THREE.DoubleSide,
      transparent: surfaceOpacity < 1,
      opacity: surfaceOpacity,
      depthWrite: surfaceOpacity >= 0.99,
    })

    surfaceMesh = new THREE.Mesh(geo, mat)
    layers.surface.add(surfaceMesh)

    const wireMat = new THREE.MeshBasicMaterial({
      color: 0x22d3ee,
      wireframe: true,
      transparent: true,
      opacity: 0.35,
    })
    surfaceWire = new THREE.Mesh(geo, wireMat)
    surfaceWire.visible = wireframeVisible
    layers.surface.add(surfaceWire)

    surfaceStats = { vertices: meshData.vertexCount, triangles: meshData.triangleCount }
    applyClipping()
  }

  function refreshSurfaceMaterial() {
    if (!surfaceMesh) return
    const useTex = textureVisible && colorMode !== 'depth' && surfaceTexture !== null
    surfaceMesh.material.map = useTex ? surfaceTexture : null
    surfaceMesh.material.vertexColors = !useTex
    surfaceMesh.material.opacity = surfaceOpacity
    surfaceMesh.material.transparent = surfaceOpacity < 1
    surfaceMesh.material.depthWrite = surfaceOpacity >= 0.99
    surfaceMesh.material.needsUpdate = true
    if (surfaceWire) surfaceWire.visible = wireframeVisible
  }

  function buildBounds() {
    if (boundsBox) {
      layers.bounds.remove(boundsBox)
      boundsBox.geometry.dispose()
      boundsBox.material.dispose()
      boundsBox = null
    }
    if (!cloudData?.bounds) return
    const { min, max } = cloudData.bounds
    const box = new THREE.Box3(new THREE.Vector3(...min), new THREE.Vector3(...max))
    boundsBox = new THREE.Box3Helper(box, new THREE.Color('#22D3EE'))
    layers.bounds.add(boundsBox)
  }

  function disposeCloud() {
    if (points) {
      layers.cloud.remove(points)
      points.geometry.dispose()
      points.material.dispose()
      points = null
    }
    if (boundsBox) {
      layers.bounds.remove(boundsBox)
      boundsBox.geometry.dispose()
      boundsBox.material.dispose()
      boundsBox = null
    }
    cloudData = null
  }

  function setColorMode(mode) {
    colorMode = mode === 'depth' ? 'depth' : 'rgb'
    buildPoints()
    refreshSurfaceMaterial()
  }

  function setPointSize(factor) {
    pointSizeFactor = Math.max(0.5, Math.min(16, Number(factor) || 6))
    if (points) points.material.size = (pointSizeFactor * cloudDiagonal) / 1000
  }

  function setPointDensity(density) {
    pointDensity = Math.max(0.1, Math.min(1.0, Number(density) || 1.0))
    buildPoints()
  }

  function setPointSprite(on) {
    useSprite = Boolean(on)
    buildPoints()
  }

  function setOpacity(value) {
    opacity = Math.max(0.05, Math.min(1, value))
    if (points) {
      points.material.opacity = opacity
      points.material.transparent = opacity < 1 || useSprite
      points.material.depthWrite = opacity >= 1
      points.material.needsUpdate = true
    }
  }

  function setSurfaceOptions({ opacity: sop, texture, wireframe } = {}) {
    if (sop !== undefined) surfaceOpacity = Math.max(0.1, Math.min(1, Number(sop)))
    if (texture !== undefined) textureVisible = Boolean(texture)
    if (wireframe !== undefined) wireframeVisible = Boolean(wireframe)
    refreshSurfaceMaterial()
  }

  function materialFor(obj) {
    const colour = PROVENANCE_COLOUR[obj.provenance] ?? UNKNOWN_COLOUR
    return new THREE.MeshStandardMaterial({
      color: obj.type === 'unknown_region' ? UNKNOWN_COLOUR : colour,
      roughness: 0.65,
      transparent: transparentObjects,
      opacity: transparentObjects ? 0.32 : 0.85,
      depthWrite: !transparentObjects,
    })
  }

  function setObjects(objects) {
    const wanted = new Set(objects.map((o) => o.id))
    for (const [id, mesh] of meshes) {
      if (!wanted.has(id)) {
        if (transform.object === mesh) transform.detach()
        layers.objects.remove(mesh)
        mesh.geometry.dispose()
        mesh.material.dispose()
        mesh.children[0].geometry.dispose()
        mesh.children[0].material.dispose()
        meshes.delete(id)
      }
    }
    for (const obj of objects) {
      let mesh = meshes.get(obj.id)
      if (!mesh) {
        mesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), materialFor(obj))
        mesh.userData.id = obj.id
        const edges = new THREE.LineSegments(
          new THREE.EdgesGeometry(mesh.geometry),
          new THREE.LineBasicMaterial({ color: 0x22d3ee }),
        )
        edges.name = 'edges'
        edges.visible = true
        mesh.add(edges)
        layers.objects.add(mesh)
        meshes.set(obj.id, mesh)
      }
      mesh.material.color.set(obj.type === 'unknown_region' ? UNKNOWN_COLOUR : PROVENANCE_COLOUR[obj.provenance] ?? UNKNOWN_COLOUR)
      mesh.material.transparent = transparentObjects
      mesh.material.opacity = transparentObjects ? 0.32 : 0.85
      mesh.material.depthWrite = !transparentObjects
      mesh.material.needsUpdate = true
      mesh.geometry.dispose()
      mesh.geometry = new THREE.BoxGeometry(...obj.dimensions)
      mesh.geometry.userData.dims = [...obj.dimensions]
      mesh.position.set(...obj.position)
      mesh.quaternion.set(...obj.rotation)
      mesh.userData.contract = { position: [...obj.position], rotation: [...obj.rotation] }
      mesh.visible = true
      mesh.scale.set(1, 1, 1)
      mesh.children[0].geometry.dispose()
      mesh.children[0].geometry = new THREE.EdgesGeometry(mesh.geometry)
      updateOutlineColour(mesh)
    }
    applyClipping()
    attachSelected()
  }

  function updateOutlineColour(mesh) {
    const id = mesh.userData.id
    const edgeMat = mesh.children[0].material
    if (id === selectedId) edgeMat.color.setHex(0xffffff)
    else if (id === hoveredId) edgeMat.color.setHex(0xf59e0b)
    else edgeMat.color.setHex(0x22d3ee)
  }

  function readMesh(mesh) {
    const dims = mesh.geometry.userData.dims
    const s = mesh.scale
    return {
      position: [mesh.position.x, mesh.position.y, mesh.position.z],
      rotation: [mesh.quaternion.x, mesh.quaternion.y, mesh.quaternion.z, mesh.quaternion.w],
      dimensions: [dims[0] * s.x, dims[1] * s.y, dims[2] * s.z],
    }
  }

  /**
   * Shows recorded simulation poses for the structural objects. poses = null restores the declared scene.
   * An object absent from the pose map is hidden (it was removed or is not present in that frame).
   * Poses come from the scientific API only; this function never interpolates or invents motion.
   */
  function setObjectPoses(poses) {
    for (const [id, mesh] of meshes) {
      if (!poses) {
        mesh.visible = true
        mesh.position.set(...mesh.userData.contract.position)
        mesh.quaternion.set(...mesh.userData.contract.rotation)
        continue
      }
      const p = poses[id]
      if (!p) {
        mesh.visible = false
        continue
      }
      mesh.visible = true
      mesh.position.set(...p.position)
      mesh.quaternion.set(...p.quat)
    }
  }

  /** Attaches a named overlay group (or removes it when group is null). */
  function setOverlay(name, group) {
    const prev = overlays.get(name)
    if (prev) scene.remove(prev)
    if (group) {
      scene.add(group)
      overlays.set(name, group)
    } else {
      overlays.delete(name)
    }
  }

  function setSelected(id) {
    selectedId = id
    for (const mesh of meshes.values()) updateOutlineColour(mesh)
    attachSelected()
  }

  function attachSelected() {
    const mesh = selectedId ? meshes.get(selectedId) : null
    if (mesh) {
      transform.attach(mesh)
      transform.setMode(transformMode)
      transform.visible = layers.objects.visible
    } else {
      transform.detach()
    }
  }

  function setTransformMode(mode) {
    transformMode = mode
    transform.setMode(mode === 'resize' ? 'scale' : mode)
  }

  function setTransparentObjects(on) {
    transparentObjects = Boolean(on)
    for (const mesh of meshes.values()) {
      mesh.material.transparent = transparentObjects
      mesh.material.opacity = transparentObjects ? 0.22 : 0.85
      mesh.material.depthWrite = !transparentObjects
      mesh.material.needsUpdate = true
    }
  }

  /** Nearest visible cloud point to a client-space click (within radiusPx). Returns { index, position } or null. */
  function nearestCloudPoint(clientX, clientY, radiusPx = 24) {
    if (!cloudData || !camera) return null
    const rect = renderer.domElement.getBoundingClientRect()
    const px = clientX - rect.left
    const py = clientY - rect.top
    const pos = cloudData.positions
    const v = new THREE.Vector3()
    let best = -1
    let bestD = radiusPx * radiusPx
    for (let i = 0; i < cloudData.count; i++) {
      v.set(pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2]).project(camera)
      if (v.z < -1 || v.z > 1) continue
      const sx = ((v.x + 1) / 2) * rect.width
      const sy = ((1 - v.y) / 2) * rect.height
      const d = (sx - px) * (sx - px) + (sy - py) * (sy - py)
      if (d < bestD) {
        bestD = d
        best = i
      }
    }
    if (best < 0) return null
    return { index: best, position: [pos[best * 3], pos[best * 3 + 1], pos[best * 3 + 2]] }
  }

  function screenPointOf(position) {
    const rect = renderer.domElement.getBoundingClientRect()
    const v = new THREE.Vector3(...position).project(camera)
    return { x: rect.left + ((v.x + 1) / 2) * rect.width, y: rect.top + ((1 - v.y) / 2) * rect.height }
  }

  function setLayer(name, visible) {
    if (layers[name]) layers[name].visible = Boolean(visible)
    if (name === 'objects') attachSelected()
  }

  function setBackground(hex) {
    scene.background = new THREE.Color(hex)
  }

  function setSectionHeight(z) {
    sectionZ = z == null ? null : Number(z)
    if (sectionZ != null) sectionPlane.constant = sectionZ
    applyClipping()
  }

  function setDepthClip({ nearY = null, farY = null } = {}) {
    nearClipY = nearY == null ? null : Number(nearY)
    farClipY = farY == null ? null : Number(farY)
    if (nearClipY != null) nearPlane.constant = -nearClipY
    if (farClipY != null) farPlane.constant = farClipY
    applyClipping()
  }

  function sceneCenterAndRadius() {
    if (surfaceMesh?.geometry?.boundingSphere && surfaceMesh.geometry.boundingSphere.radius > 0.05) {
      const bs = surfaceMesh.geometry.boundingSphere
      return { c: bs.center.clone(), r: Math.max(0.5, bs.radius) }
    }
    const b = cloudData?.bounds
    if (b) {
      const c = new THREE.Vector3((b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2)
      const r = Math.max(0.5, new THREE.Vector3(...b.min).distanceTo(new THREE.Vector3(...b.max)) / 2)
      return { c, r }
    }
    return { c: new THREE.Vector3(0, 0, 0), r: 3 }
  }

  function placeCamera(view = 'iso') {
    const { c, r } = sceneCenterAndRadius()
    const dir = new THREE.Vector3(...(VIEW_DIRECTIONS[view] || VIEW_DIRECTIONS.iso)).normalize()
    controls.target.copy(c)
    const dist = r * 2.15
    camera.position.copy(c).addScaledVector(dir, dist)
    if (camera === ortho) updateOrthoFrustum()
    camera.near = Math.max(0.001, dist / 1000)
    camera.far = dist * 20
    camera.updateProjectionMatrix()
    controls.update()
  }

  function updateOrthoFrustum() {
    const { r } = sceneCenterAndRadius()
    const aspect = container.clientWidth / Math.max(1, container.clientHeight)
    const half = r * 1.3
    ortho.left = -half * aspect
    ortho.right = half * aspect
    ortho.top = half
    ortho.bottom = -half
    ortho.near = -r * 20
    ortho.far = r * 20
    ortho.updateProjectionMatrix()
  }

  function setProjection(mode) {
    const next = mode === 'orthographic' ? ortho : persp
    if (next === camera) return
    const keepTarget = controls.target.clone()
    const keepDist = camera.position.distanceTo(keepTarget)
    const dirVec = camera.position.clone().sub(keepTarget).normalize()
    camera = next
    controls.object = camera
    transform.camera = camera
    controls.target.copy(keepTarget)
    camera.position.copy(keepTarget).addScaledVector(dirVec, keepDist)
    if (camera === ortho) updateOrthoFrustum()
    camera.updateProjectionMatrix()
    controls.update()
  }

  function fitView(view = 'iso') {
    placeCamera(view)
  }

  function resize() {
    const w = container.clientWidth
    const h = container.clientHeight
    if (w === 0 || h === 0) return
    renderer.setSize(w, h, false)
    persp.aspect = w / h
    persp.updateProjectionMatrix()
    if (camera === ortho) updateOrthoFrustum()
  }
  const resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(container)
  placeCamera('iso')

  const raycaster = new THREE.Raycaster()
  let downX = 0
  let downY = 0
  const pickObject = (e) => {
    const rect = renderer.domElement.getBoundingClientRect()
    const ndc = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1,
    )
    raycaster.setFromCamera(ndc, camera)
    const list = [...meshes.values()].filter(() => layers.objects.visible)
    const hit = raycaster.intersectObjects(list, false)[0]
    return hit ? hit.object.userData.id : null
  }
  const onDown = (e) => {
    downX = e.clientX
    downY = e.clientY
  }
  const onUp = (e) => {
    if (transform.dragging) return
    if (Math.hypot(e.clientX - downX, e.clientY - downY) > 4) return
    onSelect(pickObject(e))
  }
  const onMove = (e) => {
    if (transform.dragging || meshes.size === 0) return
    const nextHover = pickObject(e)
    if (nextHover !== hoveredId) {
      hoveredId = nextHover
      for (const mesh of meshes.values()) updateOutlineColour(mesh)
      onHover(hoveredId)
    }
  }
  renderer.domElement.addEventListener('pointerdown', onDown)
  renderer.domElement.addEventListener('pointerup', onUp)
  renderer.domElement.addEventListener('pointermove', onMove)

  let frameId = 0
  let active = false
  const animate = () => {
    frameId = requestAnimationFrame(animate)
    const t0 = performance.now()
    controls.update()
    renderer.render(scene, camera)
    lastFrameMs = performance.now() - t0
  }
  function setActive(on) {
    const next = Boolean(on)
    if (next === active) return
    active = next
    if (active) {
      resize()
      frameId = requestAnimationFrame(animate)
    } else {
      cancelAnimationFrame(frameId)
    }
  }
  setActive(true)

  return {
    setCloud,
    setSurfaceMesh,
    setSurfaceOptions,
    setColorMode,
    setPointSize,
    setPointDensity,
    setPointSprite,
    setOpacity,
    setObjects,
    setObjectPoses,
    setOverlay,
    setSelected,
    setTransformMode,
    setTransparentObjects,
    setLayer,
    setBackground,
    setSectionHeight,
    setDepthClip,
    setProjection,
    nearestCloudPoint,
    fitView,
    setActive,
    screenPointOf,
    setLabelsVisible(on) {
      for (const mesh of meshes.values()) mesh.children[0].visible = Boolean(on) || mesh.userData.id === selectedId
    },
    stats() {
      return {
        points: points ? points.geometry.attributes.position.count : 0,
        meshVertices: surfaceStats.vertices,
        meshTriangles: surfaceStats.triangles,
        objects: meshes.size,
        draws: renderer.info.render.calls,
        triangles: renderer.info.render.triangles,
        geometries: renderer.info.memory.geometries,
        frameMs: Math.round(lastFrameMs * 100) / 100,
      }
    },
    get projection() {
      return camera === ortho ? 'orthographic' : 'perspective'
    },
    dispose() {
      cancelAnimationFrame(frameId)
      resizeObserver.disconnect()
      renderer.domElement.removeEventListener('pointerdown', onDown)
      renderer.domElement.removeEventListener('pointerup', onUp)
      renderer.domElement.removeEventListener('pointermove', onMove)
      transform.detach()
      transform.dispose()
      controls.dispose()
      disposeCloud()
      disposeSurfaceMesh()
      if (spriteTex) spriteTex.dispose()
      for (const mesh of meshes.values()) {
        mesh.geometry.dispose()
        mesh.material.dispose()
        mesh.children[0].geometry.dispose()
        mesh.children[0].material.dispose()
      }
      meshes.clear()
      for (const g of overlays.values()) scene.remove(g)
      overlays.clear()
      grid.geometry.dispose()
      grid.material.dispose()
      renderer.dispose()
      renderer.domElement.remove()
    },
  }
}
