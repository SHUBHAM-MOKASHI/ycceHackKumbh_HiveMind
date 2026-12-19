import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

// Data is z-up (ISH.md §3). Camera and grid follow that convention.
export const INITIAL_CAMERA = {
  position: [8, -10, 8],
  target: [0, -0.2, 0.8],
}

export class WebGLInitError extends Error {
  constructor(cause) {
    super(
      'The 3D view could not start because WebGL is not available in this browser. ' +
        'Enable hardware acceleration, or open the page in a current Chrome, Edge or Firefox. ' +
        `Details: ${cause && cause.message ? cause.message : String(cause)}`,
    )
    this.name = 'WebGLInitError'
    this.cause = cause
  }
}

/**
 * Creates the renderer, camera, controls, lights, ground grid and axes inside `container`.
 * Throws WebGLInitError if a WebGL context cannot be created. Other errors are not caught.
 */
export function createScene(container) {
  let renderer
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true })
  } catch (err) {
    throw new WebGLInitError(err)
  }

  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  container.appendChild(renderer.domElement)

  const scene = new THREE.Scene()
  scene.background = new THREE.Color('#0B1120')
  scene.fog = new THREE.Fog('#0B1120', 22, 48)

  const camera = new THREE.PerspectiveCamera(45, 1, 0.1, 200)
  camera.up.set(0, 0, 1)
  camera.position.set(...INITIAL_CAMERA.position)

  const controls = new OrbitControls(camera, renderer.domElement)
  controls.target.set(...INITIAL_CAMERA.target)
  controls.enableDamping = true
  controls.dampingFactor = 0.08
  controls.mouseButtons = {
    LEFT: THREE.MOUSE.ROTATE,
    MIDDLE: THREE.MOUSE.DOLLY,
    RIGHT: THREE.MOUSE.PAN,
  }
  controls.update()

  const hemi = new THREE.HemisphereLight('#cbd5e1', '#1e293b', 0.85)
  hemi.position.set(0, 0, 10)
  scene.add(hemi)
  scene.add(new THREE.AmbientLight('#ffffff', 0.25))
  const sun = new THREE.DirectionalLight('#ffffff', 1.0)
  sun.position.set(6, -8, 12)
  scene.add(sun)
  const fill = new THREE.DirectionalLight('#93c5fd', 0.35)
  fill.position.set(-8, 6, 5)
  scene.add(fill)

  // Ground slab and grid in the XY plane (z-up data). The slab sits just below z = 0.
  const ground = new THREE.Mesh(
    new THREE.CircleGeometry(16, 64),
    new THREE.MeshStandardMaterial({ color: '#111a2e', roughness: 1, metalness: 0 }),
  )
  ground.position.z = -0.005
  ground.raycast = () => {}
  scene.add(ground)
  const grid = new THREE.GridHelper(24, 24, '#334155', '#1e293b')
  grid.rotateX(Math.PI / 2)
  scene.add(grid)

  // Axes: red = x, green = y, blue = z (up).
  const axes = new THREE.AxesHelper(1)
  axes.position.set(-9, -9, 0.01)
  scene.add(axes)

  function resize() {
    const width = container.clientWidth
    const height = container.clientHeight
    if (width === 0 || height === 0) return
    renderer.setSize(width, height, false)
    camera.aspect = width / height
    camera.updateProjectionMatrix()
  }

  const resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(container)
  resize()

  // Current framing: target and distance; updated by frameBounds() when a scene loads.
  let frame = { target: [...INITIAL_CAMERA.target], dist: 14, home: [...INITIAL_CAMERA.position] }

  function resetCamera() {
    camera.position.set(...frame.home)
    controls.target.set(...frame.target)
    controls.update()
  }

  /** Points the camera at an axis-aligned box [min, max] so the whole scene fills the view. */
  function frameBounds(min, max) {
    if (!Array.isArray(min) || !Array.isArray(max)) return
    const c = [0, 1, 2].map((i) => (min[i] + max[i]) / 2)
    const r = Math.max(1.5, Math.hypot(max[0] - min[0], max[1] - min[1], max[2] - min[2]) / 2)
    const dist = r / Math.sin((camera.fov * Math.PI) / 360) * 1.05
    const dir = new THREE.Vector3(0.55, -0.7, 0.45).normalize()
    frame = { target: c, dist, home: [c[0] + dir.x * dist, c[1] + dir.y * dist, c[2] + dir.z * dist] }
    resetCamera()
  }

  /**
   * Three-quarter view of a route: from behind and to one side of the entry, from above, so the
   * path is seen running into the opening rather than end-on or hidden behind a slab.
   */
  function frameRoute(path) {
    if (!Array.isArray(path) || path.length < 2) return
    const a = new THREE.Vector3(...path[0])
    const b = new THREE.Vector3(...path[path.length - 1])
    const mid = a.clone().add(b).multiplyScalar(0.5)
    const d = b.clone().sub(a)
    d.z = 0
    if (d.lengthSq() < 1e-6) d.set(1, 0, 0)
    d.normalize()
    const side = new THREE.Vector3(d.y, -d.x, 0) // horizontal, perpendicular to the route
    if (side.y > 0) side.negate() // prefer looking from the -y half, like the default view
    // Three-quarter view from behind the entry: looks into the opening and along the path.
    const dir = d.clone().multiplyScalar(-0.75).add(side.multiplyScalar(0.55)).add(new THREE.Vector3(0, 0, 0.7)).normalize()
    const dist = Math.max(7, frame.dist * 0.95)
    controls.target.copy(mid)
    camera.position.copy(mid.clone().add(dir.multiplyScalar(dist)))
    controls.update()
  }

  function setCameraView(preset) {
    const t = frame.target
    const d = frame.dist
    controls.target.set(t[0], t[1], t[2])
    if (preset === 'top') {
      camera.position.set(t[0], t[1] - 0.01, t[2] + d)
    } else if (preset === 'front') {
      camera.position.set(t[0], t[1] - d, t[2] + 0.3)
    } else if (preset === 'side') {
      camera.position.set(t[0] + d, t[1], t[2] + 0.3)
    } else {
      camera.position.set(...frame.home)
    }
    controls.update()
  }

  function dispose() {
    resizeObserver.disconnect()
    controls.dispose()
    ground.geometry.dispose()
    ground.material.dispose()
    grid.geometry.dispose()
    grid.material.dispose()
    axes.geometry.dispose()
    axes.material.dispose()
    renderer.dispose()
    renderer.domElement.remove()
  }

  return { renderer, scene, camera, controls, canvas: renderer.domElement, resetCamera, setCameraView, frameBounds, frameRoute, dispose }
}
