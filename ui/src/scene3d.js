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

  scene.add(new THREE.AmbientLight('#ffffff', 0.6))
  const sun = new THREE.DirectionalLight('#ffffff', 0.9)
  sun.position.set(5, -6, 10)
  scene.add(sun)

  // Ground grid lies in the XY plane for z-up data.
  const grid = new THREE.GridHelper(20, 20, '#3a4454', '#252c38')
  grid.rotateX(Math.PI / 2)
  scene.add(grid)

  // Axes: red = x, green = y, blue = z (up).
  const axes = new THREE.AxesHelper(3)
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

  /**
   * Lands the controls exactly on the position just set. With damping on, update() keeps
   * decaying any orbit or pan velocity left by a drag, so a preset would drift after the click.
   * One update with damping off clears that residual velocity.
   */
  function snapControls() {
    controls.enableDamping = false
    controls.update()
    controls.enableDamping = true
  }

  function resetCamera() {
    camera.position.set(...INITIAL_CAMERA.position)
    controls.target.set(...INITIAL_CAMERA.target)
    snapControls()
  }

  function setCameraView(preset) {
    const t = INITIAL_CAMERA.target
    controls.target.set(t[0], t[1], t[2])
    if (preset === 'top') {
      camera.position.set(t[0], t[1] - 0.01, 14)
    } else if (preset === 'front') {
      camera.position.set(t[0], -14, t[2] + 1)
    } else if (preset === 'side') {
      camera.position.set(14, t[1], t[2] + 1)
    } else {
      camera.position.set(...INITIAL_CAMERA.position)
    }
    snapControls()
  }

  function dispose() {
    resizeObserver.disconnect()
    controls.dispose()
    grid.geometry.dispose()
    grid.material.dispose()
    axes.geometry.dispose()
    axes.material.dispose()
    renderer.dispose()
    renderer.domElement.remove()
  }

  return { renderer, scene, camera, controls, canvas: renderer.domElement, resetCamera, setCameraView, dispose }
}
