import test from 'node:test'
import assert from 'node:assert/strict'
import * as THREE from 'three'
import {
  DEFAULT_RESCUER_LOAD_N,
  DEFAULT_RESCUER_MASS_KG,
  FOS_EVAL_STATUS,
  buildShoringComparison,
  evaluateFosBenchmark,
  normalizeStructuralResponse,
  validateRescuerMassKg,
} from '../src/structural.js'
import { createForceLayer } from '../src/forces3d.js'
import { createShoringLayer } from '../src/shoring.js'
import { postShoring, postStructural } from '../src/api.js'
import { buildBlockInspectionModel } from '../src/panels/block.js'

test('1-2, 4. normalizeStructuralResponse validates response, missing metrics, and defects', () => {
  const res = normalizeStructuralResponse(
    {
      scene_id: 'scene-42',
      lambda_max: 1.45,
      residual_capacity: 42000,
      blocks: [
        { id: 'B1', risk: 'RED', defect: 'crack', defect_factor: 0.7 },
        { id: 'B2', risk: 'GREEN', defect: 'none' },
      ],
      forces: [
        { id: 'F1', pos: [0, 0, 1], dir: [0, 0, -1], magnitude_n: 1962 },
        { id: 'F2', magnitude_n: 500 },
      ],
      shoring: {
        lambda_before: 1.45,
        lambda_after: 2.35,
        achieved: true,
        props: [{ id: 'P1', base: [0, 0, 0], top: [0, 0, 1.2], block_id: 'B1', capacity_N: 15000 }],
      },
    },
    { sceneId: 'scene-42', sceneRevision: 1, rescuerLoadN: 1962 },
  )

  assert.equal(res.valid, true)
  assert.equal(res.riskCounts.RED, 1)
  assert.equal(res.riskCounts.GREEN, 1)
  assert.equal(res.forces.length, 2)
  assert.equal(res.forces[0].hasVector, true)
  assert.equal(res.forces[1].hasVector, false)
  assert.equal(res.props.length, 1)

  const blkModel = buildBlockInspectionModel({
    id: 'B1',
    dims: [1, 1, 1],
    pos: [0, 0, 1],
    quat: [0, 0, 0, 1],
    risk: 'RED',
    defect: 'crack',
    defect_factor: 0.7,
  })
  assert.match(blkModel.defect, /crack \(factor 0\.7\)/)

  const invalid = normalizeStructuralResponse({ status: 'NOT_COMPUTABLE', reason: 'LP infeasible' })
  assert.equal(invalid.valid, false)
})

test('5-7. Force layer plots directed vectors only, skips scalar-only forces, and toggles visibility', () => {
  const scene = new THREE.Scene()
  const layer = createForceLayer(scene)
  layer.setForces([
    { id: 'F1', pos: [0, 0, 1], dir: [0, 0, -1], magnitude_n: 1962, hasVector: true },
    { id: 'F2', pos: null, dir: null, magnitude_n: 800, hasVector: false },
  ])
  assert.equal(layer.plottedCount(), 1)
  layer.setVisible(false)
  layer.clear()
  assert.equal(layer.plottedCount(), 0)
  layer.dispose()
})

test('8-10. Rescuer load validation & kg-to-N unit consistency', () => {
  const def = validateRescuerMassKg(DEFAULT_RESCUER_MASS_KG)
  assert.equal(def.valid, true)
  assert.equal(def.forceN, DEFAULT_RESCUER_LOAD_N)

  assert.equal(validateRescuerMassKg(-5).valid, false)
  assert.equal(validateRescuerMassKg('abc').valid, false)
  assert.equal(validateRescuerMassKg(500, { maxKg: 300 }).valid, false)
})

test('11-12. Shoring layer renders props from base to top and toggles visibility', () => {
  const scene = new THREE.Scene()
  const layer = createShoringLayer(scene)
  layer.setProps([{ id: 'P1', base: [1, 0, 0], top: [1, 0, 1.5], status: 'recommended' }])
  assert.equal(layer.plottedCount(), 1)
  layer.setVisible(false)
  layer.clear()
  assert.equal(layer.plottedCount(), 0)
  layer.dispose()
})

test('14-16. Before-vs-after comparison and FoS >= 2.0 benchmark evaluation', () => {
  const before = normalizeStructuralResponse({ scene_id: 's1', lambda_max: 1.2, blocks: [{ id: 'B1', risk: 'RED' }] })
  const after = normalizeStructuralResponse({ scene_id: 's1', lambda_after: 2.4, blocks: [{ id: 'B1', risk: 'GREEN' }] })

  const cmp = buildShoringComparison(before, after)
  assert.equal(cmp.compatible, true)
  assert.equal(cmp.fosBefore, 1.2)
  assert.equal(cmp.fosAfter, 2.4)
  assert.equal(cmp.fosImprovementPct, 100)

  const mismatch = buildShoringComparison(before, normalizeStructuralResponse({ scene_id: 's2', lambda_after: 2.4 }))
  assert.equal(mismatch.compatible, false)

  assert.equal(evaluateFosBenchmark(2.4).status, FOS_EVAL_STATUS.MET)
  assert.equal(evaluateFosBenchmark(1.5).status, FOS_EVAL_STATUS.NOT_MET)
  assert.equal(evaluateFosBenchmark(null).status, FOS_EVAL_STATUS.NOT_COMPUTABLE)
  assert.equal(evaluateFosBenchmark(2.4, { evaluated: false }).status, FOS_EVAL_STATUS.NOT_EVALUATED)
})

test('13, 20. postStructural and postShoring handle backend unavailable cleanly', async () => {
  const orig = globalThis.fetch
  try {
    globalThis.fetch = async () => {
      throw new TypeError('connection refused')
    }
    await assert.rejects(
      () => postStructural({ scene_id: 'demo', rescuer_load_n: 1962 }),
      (err) => err.kind === 'BACKEND_UNAVAILABLE',
    )
    await assert.rejects(
      () => postShoring({ scene_id: 'demo', rescuer_load_n: 1962 }),
      (err) => err.kind === 'BACKEND_UNAVAILABLE',
    )
  } finally {
    globalThis.fetch = orig
  }
})

test('backend target status overrides the lambda benchmark (capped rigid FoS is not a pass)', async () => {
  const { normalizeStructuralResponse, evaluateFosTarget, FOS_EVAL_STATUS } = await import('../src/structural.js')
  const payload = {
    status: 'OK',
    scene_id: 's',
    lambda_max: 1000,
    lambda_capped: true,
    target_status: 'NOT_ASSESSABLE',
    reason: 'contact_bearing NOT_ASSESSABLE (no sourced strength)',
    conditional_status_if_assumptions_hold: 'TARGET_MET',
    fos_modes: [
      { mode: 'rigid_equilibrium (sliding + tipping, LP)', status: 'ASSESSED', fos: 1000, capped: true },
      { mode: 'contact_bearing', status: 'NOT_ASSESSABLE', fos: null },
    ],
    blocks: [],
  }
  const norm = normalizeStructuralResponse(payload)
  assert.equal(norm.lambdaCapped, true)
  assert.equal(norm.fosModes.length, 2)
  const ev = evaluateFosTarget(norm)
  assert.equal(ev.status, FOS_EVAL_STATUS.NOT_ASSESSABLE)
  assert.match(ev.note, /contact_bearing: NOT_ASSESSABLE/)
  assert.match(ev.note, /If the stated assumptions held: TARGET_MET/)

  const shoring = normalizeStructuralResponse({
    ...payload,
    target_status: undefined,
    after: { target_status: 'TARGET_NOT_MET', reason: 'governing FoS 1.40 < 2.0 (contact_bearing)', fos_modes: [] },
  })
  assert.equal(evaluateFosTarget(shoring).status, FOS_EVAL_STATUS.NOT_MET)

  // legacy payloads without target_status keep the lambda benchmark
  assert.equal(evaluateFosTarget(normalizeStructuralResponse({ lambda_max: 2.5, blocks: [] })).status, FOS_EVAL_STATUS.MET)
})

test('shoring comparison: capped FoS not compared, simulated removal displacement shown', async () => {
  const { normalizeStructuralResponse, buildShoringComparison } = await import('../src/structural.js')
  const before = normalizeStructuralResponse({ scene_id: 's', lambda_max: 1000, lambda_capped: true, blocks: [] })
  const after = normalizeStructuralResponse({
    scene_id: 's',
    lambda_after: 1000,
    after: { target_status: 'NOT_ASSESSABLE', fos_modes: [{ mode: 'rigid_equilibrium', status: 'ASSESSED', fos: 1000, capped: true }] },
    max_displacement_cm_before: 343.4,
    max_displacement_cm: 0.26,
    removal_check: [{ removed_block_id: 'wall_left', without_props_m: 3.434, with_props_m: 0.0026, label_without: 'KEYSTONE', label_with: 'SAFE_UNDER_TEST', props: ['P1'] }],
    blocks: [],
  })
  const cmp = buildShoringComparison(before, after)
  assert.equal(cmp.fosImprovementPct, null)
  assert.equal(cmp.fosBeforeCapped && cmp.fosAfterCapped, true)
  assert.equal(cmp.dispBeforeCm, 343.4)
  assert.equal(cmp.dispAfterCm, 0.26)
  assert.equal(after.removalCheck.length, 1)
})
