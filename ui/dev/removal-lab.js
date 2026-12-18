// Development harness: Block Removal Lab panel, displacement layer, route layer and the scene store,
// on a standalone WebGL viewport. Every number displayed comes from the scientific API.
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { createSceneStore, parseSceneContract } from '../src/reconstruction/scene-model.js'
import { createRouteLayer } from '../src/reconstruction/route-layer.js'
import { createRemovalLayer } from '../src/reconstruction/removal-layer.js'
import { mountRemovalLab } from '../src/reconstruction/removal-lab.js'

const viewport = document.getElementById('viewport')
const renderer = new THREE.WebGLRenderer({ antialias: true })
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
viewport.appendChild(renderer.domElement)
const scene3d = new THREE.Scene()
scene3d.background = new THREE.Color('#0B1120')
scene3d.add(new THREE.AmbientLight('#ffffff', 0.9))
const sun = new THREE.DirectionalLight('#ffffff', 0.6)
sun.position.set(4, -6, 10)
scene3d.add(sun)
const camera = new THREE.PerspectiveCamera(45, 1, 0.01, 500)
camera.up.set(0, 0, 1)
camera.position.set(8, -9, 6)
const controls = new OrbitControls(camera, renderer.domElement)
controls.target.set(0, 0, 1)
const grid = new THREE.GridHelper(12, 24, '#3a4454', '#252c38')
grid.rotateX(Math.PI / 2)
scene3d.add(grid)
const objectGroup = new THREE.Group()
scene3d.add(objectGroup)
const displacement = createRemovalLayer()
scene3d.add(displacement.group)
const routesBefore = createRouteLayer()
const routesAfter = createRouteLayer()
scene3d.add(routesBefore.group, routesAfter.group)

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
let meshes = new Map()

function rebuildMeshes(state) {
  objectGroup.clear()
  meshes = new Map()
  for (const o of state.objects) {
    const mesh = new THREE.Mesh(
      new THREE.BoxGeometry(...o.dimensions),
      new THREE.MeshStandardMaterial({ color: o.fixed ? 0x475569 : 0xa78bfa, transparent: true, opacity: 0.85 }),
    )
    mesh.name = o.id
    mesh.userData.contract = { position: [...o.position], quat: [...o.rotation] }
    mesh.position.set(...o.position)
    mesh.quaternion.set(...o.rotation)
    objectGroup.add(mesh)
    meshes.set(o.id, mesh)
  }
}

/** Shows poses from the playback (null = scene as declared). A body absent from a frame is hidden. */
function applyPoses(poses) {
  for (const [id, mesh] of meshes) {
    if (!poses) {
      mesh.visible = true
      mesh.position.set(...mesh.userData.contract.position)
      mesh.quaternion.set(...mesh.userData.contract.quat)
      continue
    }
    const p = poses[id]
    if (!p) {
      mesh.visible = false // absent from this recorded frame: removed (or not yet present)
      continue
    }
    mesh.visible = true
    mesh.position.set(...p.position)
    mesh.quaternion.set(...p.quat)
  }
}

function drawRoutes(res) {
  routesBefore.clear()
  routesAfter.clear()
  if (!res) return
  const c = res.reassessment
  routesBefore.setRoutes({ candidates: c.before.routes, selectedIndex: 0, bounds: null })
  routesAfter.setRoutes({ candidates: c.after.routes, selectedIndex: 0, bounds: null })
}

const panel = mountRemovalLab(document.getElementById('removal-panel'), {
  getContract: () => store.toContract(),
  getRevision: () => store.state.scene_revision,
  getObjects: () => store.state.objects,
  getMode: () => store.analysisMode,
  onPoses: (poses) => applyPoses(poses),
  onDisplacement: (res) => displacement.setDisplacement(res),
  onReassessment: (res) => drawRoutes(res),
  onReset: () => load(currentFixture),
  log: (msg) => { document.getElementById('load-status').textContent = msg },
})

store.subscribe((state) => {
  rebuildMeshes(state)
  applyPoses(null)
  panel.sceneChanged(state.scene_revision)
})

let currentFixture = 'physics-slab-on-piers.json'
const originals = {}

async function load(name) {
  const status = document.getElementById('load-status')
  try {
    currentFixture = name
    const payload = originals[name] ?? (originals[name] = await (await fetch(`/dev/fixtures/${name}`)).json())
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

document.getElementById('load-critical').addEventListener('click', () => load('physics-slab-on-piers.json'))
document.getElementById('load-chair').addEventListener('click', () => load('physics-slab-with-chair.json'))
document.getElementById('edit-pier').addEventListener('click', () => {
  const pier = store.state.objects.find((o) => o.id === 'PIER-R')
  if (!pier) return
  store.update('PIER-R', { position: [pier.position[0] + 0.05, pier.position[1], pier.position[2]] })
})

window.__removalLab = { store, panel, displacement, routesBefore, routesAfter, meshes: () => meshes }
load('physics-slab-on-piers.json')
