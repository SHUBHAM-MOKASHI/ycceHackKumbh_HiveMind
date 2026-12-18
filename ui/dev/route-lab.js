// Development harness: real route panel + route layer + scene model, on a standalone WebGL viewport.
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { createSceneStore, parseSceneContract } from '../src/reconstruction/scene-model.js'
import { createRouteLayer } from '../src/reconstruction/route-layer.js'
import { mountRoutePanel } from '../src/reconstruction/route-panel.js'
import { extentOf } from '../src/reconstruction/route-lab.js'

const viewport = document.getElementById('viewport')
const renderer = new THREE.WebGLRenderer({ antialias: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
viewport.appendChild(renderer.domElement)
const scene3d = new THREE.Scene()
scene3d.background = new THREE.Color('#0B1120')
scene3d.add(new THREE.AmbientLight('#ffffff', 0.8))
const camera = new THREE.PerspectiveCamera(45, 1, 0.01, 500)
camera.up.set(0, 0, 1)
camera.position.set(9, -7, 9)
const controls = new OrbitControls(camera, renderer.domElement)
controls.target.set(3, 2, 1)
const grid = new THREE.GridHelper(12, 24, '#3a4454', '#252c38')
grid.rotateX(Math.PI / 2)
scene3d.add(grid)
const routeLayer = createRouteLayer()
scene3d.add(routeLayer.group)
const objectGroup = new THREE.Group()
scene3d.add(objectGroup)

function resize() {
  const w = viewport.clientWidth
  const h = viewport.clientHeight
  renderer.setSize(w, h, false)
  camera.aspect = w / h
  camera.updateProjectionMatrix()
}
new ResizeObserver(resize).observe(viewport)
resize()
renderer.setAnimationLoop(() => {
  controls.update()
  renderer.render(scene3d, camera)
})

const store = createSceneStore({ sceneId: 'harness' })

function drawObjects(state) {
  objectGroup.clear()
  for (const o of state.objects) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(...o.dimensions), new THREE.MeshStandardMaterial({ color: o.type === 'unknown_region' ? 0x64748b : 0x94a3b8, transparent: true, opacity: 0.7 }))
    mesh.position.set(...o.position)
    mesh.quaternion.set(...o.rotation)
    objectGroup.add(mesh)
  }
}

const panel = mountRoutePanel(document.getElementById('route-panel'), {
  getContract: () => store.toContract(),
  getRevision: () => store.state.scene_revision,
  getMode: () => store.analysisMode,
  getExtent: () => extentOf(store.state.objects, store.state.regions),
  onRoutes: (payload) => routeLayer.setRoutes(payload),
  onCursor: (point) => routeLayer.setCursor(point),
  log: (msg) => { document.getElementById('load-status').textContent = msg },
})

store.subscribe((state) => {
  drawObjects(state)
  panel.sceneChanged(state.scene_revision)
})

async function load(name) {
  const status = document.getElementById('load-status')
  try {
    const payload = await (await fetch(`/dev/fixtures/${name}`)).json()
    const parsed = parseSceneContract(payload)
    if (!parsed.ok) {
      status.textContent = `Import refused: ${parsed.errors.join('; ')}`
      return
    }
    store.loadContract(parsed)
    status.textContent = `Loaded ${payload.scene_id} (${store.analysisMode}, revision ${store.state.scene_revision})`
  } catch (err) {
    status.textContent = `Load failed: ${err.message}`
  }
}

document.getElementById('load-passage').addEventListener('click', () => load('synthetic-passage.json'))
document.getElementById('load-blocked').addEventListener('click', () => load('synthetic-blocked.json'))
document.getElementById('load-photo').addEventListener('click', () => load('relative-photo.json'))
document.getElementById('edit-wall').addEventListener('click', () => {
  const wall = store.state.objects.find((o) => o.id === 'WALL-R')
  if (!wall) return
  store.update('WALL-R', { position: [wall.position[0] + 0.05, wall.position[1], wall.position[2]] })
})
window.__routeLab = { store, panel, routeLayer }
load('synthetic-passage.json')
