import test from 'node:test'
import assert from 'node:assert/strict'
import * as THREE from 'three'
import { RISK_COLOURS, TRANSPARENT_OPACITY, createBlockSet } from '../src/blocks.js'
import { DEMO_BLOCKS } from '../src/demo-scene.js'
import { buildBlockInspectionModel } from '../src/panels/block.js'
import { LAYER_IDS, layerControlState, layerGroupVisible } from '../src/layers.js'
import { NETCHECK_STATES } from '../src/api.js'
import { createStatusController } from '../src/panels/status.js'

// Same camera as scene3d.js (fov 45, z-up, initial position and target).
function makeCamera(aspect = 856 / 789) {
  const camera = new THREE.PerspectiveCamera(45, aspect, 0.1, 200)
  camera.up.set(0, 0, 1)
  camera.position.set(8, -10, 8)
  camera.lookAt(0, -0.2, 0.8)
  camera.updateMatrixWorld()
  return camera
}

// NDC of a block's centre, which is what ndcFromEvent would produce for a click on it.
function ndcOf(id, camera = makeCamera()) {
  const block = DEMO_BLOCKS.find((b) => b.id === id)
  return new THREE.Vector3(...block.pos).project(camera)
}

function setup() {
  const scene = new THREE.Scene()
  const set = createBlockSet(scene, DEMO_BLOCKS)
  const camera = makeCamera()
  // The app renders every frame, which refreshes matrixWorld before any click. Do the same here.
  scene.updateMatrixWorld(true)
  return { scene, set, camera }
}

function materialOf(set, scene, id) {
  const mesh = scene.children.find((c) => c.userData.id === id)
  return { mesh, material: mesh.material }
}

// --- Block selection state -------------------------------------------------------------

test('block selection: a click on a block picks it and updates the shared selection state', () => {
  const { set, camera, scene } = setup()
  const id = set.pick(ndcOf('DEMO-K01', camera), camera)
  assert.equal(id, 'DEMO-K01')
  set.select(id)
  assert.equal(set.getSelectedId(), 'DEMO-K01')
  assert.equal(set.getSelectedBlock().id, 'DEMO-K01')
  // The highlight is an outline attached to the selected mesh only.
  assert.equal(materialOf(set, scene, 'DEMO-K01').mesh.children.length, 1)
  assert.equal(materialOf(set, scene, 'DEMO-K02').mesh.children.length, 0)
  set.dispose()
})

test('block selection: selecting another block moves the highlight and the state', () => {
  const { set, camera, scene } = setup()
  set.select('DEMO-K01')
  set.select('DEMO-K03')
  assert.equal(set.getSelectedId(), 'DEMO-K03')
  assert.equal(materialOf(set, scene, 'DEMO-K01').mesh.children.length, 0)
  assert.equal(materialOf(set, scene, 'DEMO-K03').mesh.children.length, 1)
  assert.equal(set.pick(ndcOf('DEMO-K03', camera), camera), 'DEMO-K03')
  set.dispose()
})

test('block selection: empty space picks nothing and select(null) clears the selection', () => {
  const { set, camera } = setup()
  set.select('DEMO-K02')
  assert.equal(set.pick({ x: 0.99, y: 0.99 }, camera), null)
  set.select(null)
  assert.equal(set.getSelectedId(), null)
  assert.equal(set.getSelectedBlock(), null)
  set.dispose()
})

test('block selection: hidden blocks are never picked or selectable', () => {
  const { set, camera } = setup()
  set.select('DEMO-K01')
  set.setVisible(false)
  assert.equal(set.getSelectedId(), null, 'hiding the rubble clears the selection')
  assert.equal(set.pick(ndcOf('DEMO-K01', camera), camera), null)
  set.select('DEMO-K01')
  assert.equal(set.getSelectedId(), null, 'a hidden block cannot become the selection')
  assert.equal(set.visibleCount(), 0)
  set.dispose()
})

test('block selection: a block removed by a simulation is no longer selectable', () => {
  const { set, camera } = setup()
  set.setBlockOpacity('DEMO-K01', 0)
  assert.equal(set.pick(ndcOf('DEMO-K01', camera), camera), null)
  set.select('DEMO-K01')
  assert.equal(set.getSelectedId(), null)
  assert.equal(set.visibleCount(), 4)
  set.dispose()
})

// --- Visible count ---------------------------------------------------------------------

test('visible block count follows visibility, removal and reset', () => {
  const { set } = setup()
  assert.equal(set.count, 5)
  assert.equal(set.visibleCount(), 5)
  set.setVisible(false)
  assert.equal(set.visibleCount(), 0)
  set.setVisible(true)
  assert.equal(set.visibleCount(), 5)
  set.setBlockOpacity('DEMO-K02', 0)
  assert.equal(set.visibleCount(), 4)
  // Hiding the rubble while a block is removed must not bring the removed block back.
  set.setVisible(false)
  set.setVisible(true)
  assert.equal(set.visibleCount(), 4)
  set.resetAll()
  assert.equal(set.visibleCount(), 5)
  set.dispose()
})

// --- Transparency and risk colours -------------------------------------------------------

test('transparency: on applies 30% opacity, off restores the original opaque material', () => {
  const { set, scene } = setup()
  const { material } = materialOf(set, scene, 'DEMO-K01')
  assert.equal(material.transparent, false)
  assert.equal(material.opacity, 1)

  set.setTransparent(true)
  assert.equal(material.transparent, true)
  assert.equal(material.opacity, TRANSPARENT_OPACITY)
  assert.equal(material.depthWrite, false)

  set.setTransparent(false)
  assert.equal(material.transparent, false)
  assert.equal(material.opacity, 1)
  assert.equal(material.depthWrite, true)
  set.dispose()
})

test('transparency keeps risk colours and leaves the selection highlight in place', () => {
  const { set, scene } = setup()
  set.select('DEMO-K02')
  set.setTransparent(true)
  for (const block of DEMO_BLOCKS) {
    const { material } = materialOf(set, scene, block.id)
    assert.equal(material.color.getHexString(), RISK_COLOURS[block.demoRisk].slice(1).toLowerCase())
  }
  assert.equal(materialOf(set, scene, 'DEMO-K02').mesh.children.length, 1)
  set.dispose()
})

test('transparency also reaches a block faded by a removal animation, and restores its fade', () => {
  const { set, scene } = setup()
  set.setBlockOpacity('DEMO-K02', 0.5)
  const { material: fade } = materialOf(set, scene, 'DEMO-K02')
  assert.equal(fade.opacity, 0.5)

  set.setTransparent(true)
  assert.equal(fade.opacity, Math.min(0.5, TRANSPARENT_OPACITY))

  set.setTransparent(false)
  assert.equal(fade.opacity, 0.5, 'turning transparency off restores the removal fade, not full opacity')
  assert.equal(fade.transparent, true)

  set.setBlockOpacity('DEMO-K02', 1)
  assert.equal(fade.opacity, 1)
  assert.equal(fade.transparent, false)
  set.dispose()
})

test('risk recolouring survives transparency toggles and resetAll restores the original risk', () => {
  const { set, scene } = setup()
  set.applyRisks(new Map([['DEMO-K02', 'RED']]))
  set.setTransparent(true)
  assert.equal(materialOf(set, scene, 'DEMO-K02').material.color.getHexString(), RISK_COLOURS.RED.slice(1).toLowerCase())
  set.resetAll()
  set.setTransparent(false)
  assert.equal(materialOf(set, scene, 'DEMO-K02').material.color.getHexString(), RISK_COLOURS.AMBER.slice(1).toLowerCase())
  set.dispose()
})

// --- Inspector model -------------------------------------------------------------------

test('inspector model: missing scientific values are NOT COMPUTABLE, never invented', () => {
  const model = buildBlockInspectionModel({ id: 'DEMO-K01', dims: [1, 1, 1], pos: [0, 0, 0], quat: [0, 0, 0, 1], demoRisk: 'RED' })
  assert.equal(model.id, 'DEMO-K01')
  assert.equal(model.risk, 'RED')
  for (const key of ['type', 'material', 'massKg', 'defect', 'observations', 'residualCapacity', 'factorOfSafety', 'margin', 'removalDisplacement', 'lambdaWithout', 'limitations']) {
    assert.equal(model[key], 'NOT COMPUTABLE', `${key} should be NOT COMPUTABLE`)
  }
})

test('inspector model: available values are shown with their units', () => {
  const model = buildBlockInspectionModel({
    id: 'B9',
    dims: [1, 1, 1],
    pos: [0, 0, 1],
    quat: [0, 0, 0, 1],
    risk: 'AMBER',
    type: 'slab',
    material: 'concrete',
    mass_kg: 840,
    observations: ['spalling at soffit', 'exposed rebar'],
    residual_capacity: 12.5,
    factor_of_safety: 1.8,
    structural_limitations: ['no bearing data'],
  })
  assert.equal(model.type, 'slab')
  assert.equal(model.material, 'concrete')
  assert.equal(model.massKg, '840 kg')
  assert.equal(model.observations, 'spalling at soffit; exposed rebar')
  assert.equal(model.residualCapacity, '12.5')
  assert.equal(model.factorOfSafety, '1.8')
  assert.equal(model.limitations, 'no bearing data')
  assert.equal(model.risk, 'AMBER')
})

test('inspector model: no block gives no model', () => {
  assert.equal(buildBlockInspectionModel(null), null)
})

// --- Layer data rules -------------------------------------------------------------------

test('layers: a layer with no data is disabled and explains what would populate it', () => {
  const state = layerControlState({ id: LAYER_IDS.SENSORS, hasData: false })
  assert.equal(state.disabled, true)
  assert.match(state.note, /No data available/)
})

test('layers: a layer with data is enabled and has no note', () => {
  const state = layerControlState({ id: LAYER_IDS.ROUTE, hasData: true })
  assert.equal(state.disabled, false)
  assert.equal(state.note, null)
})

test('layers: every analysis layer has its own reason, and unknown ids are rejected', () => {
  const notes = Object.values(LAYER_IDS).map((id) => layerControlState({ id, hasData: false }).note)
  assert.equal(new Set(notes).size, Object.values(LAYER_IDS).length)
  assert.throws(() => layerControlState({ id: 'mystery', hasData: true }), /Unknown layer id/)
})

test('layers: group visibility follows the checkbox, never fabricated data', () => {
  assert.equal(layerGroupVisible({ checked: true }), true)
  assert.equal(layerGroupVisible({ checked: false }), false)
})

// --- Status controller regression ------------------------------------------------------

function stubNode() {
  return {
    className: '',
    textContent: '',
    disabled: false,
    hidden: false,
    type: '',
    style: {},
    append() {},
    replaceChildren() {},
    setAttribute() {},
    addEventListener() {},
  }
}

test('status controller: a failing health render cannot freeze the network check (retry and polling recover)', async () => {
  const originalDocument = globalThis.document
  const originalError = console.error
  const logged = []
  globalThis.document = { createElement: () => stubNode() }
  console.error = (...args) => logged.push(args)
  try {
    let contextCalls = 0
    let checkCalls = 0
    const controller = createStatusController({
      healthRootEl: stubNode(),
      mockMode: true,
      checkFn: async () => {
        checkCalls += 1
        return { state: NETCHECK_STATES.NETWORK_STATUS_UNKNOWN, label: 'NETWORK STATUS UNKNOWN', reachable: false, checkedAt: null }
      },
      // First render throws, as the TDZ ReferenceError did when statusController was a const.
      getContext: () => {
        contextCalls += 1
        if (contextCalls === 1) throw new ReferenceError("Cannot access 'statusController' before initialization")
        return {}
      },
    })
    await new Promise((resolve) => setTimeout(resolve, 10))
    await controller.refresh()
    assert.equal(checkCalls, 2, 'the initial check and the retry both ran')
    assert.ok(logged.length >= 1, 'the render failure was logged, not swallowed silently')
  } finally {
    globalThis.document = originalDocument
    console.error = originalError
  }
})
