import test from 'node:test'
import assert from 'node:assert/strict'
import {
  blockProblems,
  buildHypothesisScene,
  calibrateScale,
  contactLimitsFrom,
  hypothesisReadiness,
  loadTargetFor,
  toMetres,
} from '../src/rescue/hypothesis.js'
import { capacityForSource, classifyBlocks, deriveCapacity, NOT_COMPUTABLE } from '../src/rescue/rescue-model.js'
import { parseSceneContract } from '../src/reconstruction/scene-model.js'

const completeSlab = {
  id: 'SLAB-1', type: 'slab', centreRel: [0, 0, 0.5], dimensionsM: [4, 2, 0.3], material: 'concrete (declared by operator)',
  mass_kg: 1500, friction: 0.6, support_conditions: ['bears on two columns'], supportedBy: 'COL-1', compressive_limit_N: 50000,
}
const completeColumn = {
  id: 'COL-1', type: 'column', centreRel: [0, 0, 0], dimensionsM: [0.4, 0.4, 1.0], material: 'concrete (declared by operator)',
  mass_kg: 2000, friction: 0.6, support_conditions: ['on ground'], supportedBy: 'ground', compressive_limit_N: 80000,
}

test('calibration needs two distinct picks and a positive measured distance; no default scale', () => {
  assert.equal(calibrateScale({ pointA: null, pointB: [1, 0, 0], measuredM: 2 }).ok, false)
  assert.equal(calibrateScale({ pointA: [0, 0, 0], pointB: [1, 0, 0], measuredM: 0 }).ok, false)
  assert.equal(calibrateScale({ pointA: [0, 0, 0], pointB: [1, 0, 0], measuredM: '' }).ok, false)
  assert.equal(calibrateScale({ pointA: [0, 0, 0], pointB: [0, 0, 0], measuredM: 2 }).ok, false)
  const c = calibrateScale({ pointA: [0, 0, 0], pointB: [0.5, 0, 0], measuredM: 2 })
  assert.equal(c.ok, true)
  assert.equal(c.metresPerUnit, 4)
  assert.deepEqual(toMetres([0.5, 0, 0], c.metresPerUnit), [2, 0, 0])
})

test('a block with no declared mass, friction, material or support is never completed silently', () => {
  const bare = { id: 'R-1', type: 'rubble_block', centreRel: [1, 1, 0], dimensionsM: [1, 1, 1] }
  const p = blockProblems(bare)
  assert.ok(p.includes('material'))
  assert.ok(p.includes('mass_or_density'))
  assert.ok(p.includes('friction'))
  assert.ok(p.includes('support_conditions'))
  assert.equal(bare.mass_kg, undefined)
  assert.equal(bare.friction, undefined)
})

test('a fixed support needs no mass or friction, but still needs material and conditions', () => {
  const sup = { id: 'S-1', type: 'proposed_support', fixed: true, centreRel: [0, 0, 0], dimensionsM: [0.2, 0.2, 1] }
  const p = blockProblems(sup)
  assert.ok(!p.includes('mass_or_density'))
  assert.ok(!p.includes('friction'))
  assert.ok(p.includes('material'))
})

test('hypothesis readiness lists every gap, and is ready only when every block is complete', () => {
  assert.equal(hypothesisReadiness({ scale: null, blocks: [] }).ready, false)
  const notReady = hypothesisReadiness({ scale: { metresPerUnit: 4 }, blocks: [completeSlab, { ...completeColumn, mass_kg: null }] })
  assert.equal(notReady.ready, false)
  assert.ok(notReady.problems.some((m) => /COL-1: missing mass_or_density/.test(m)))
  const ready = hypothesisReadiness({ scale: { metresPerUnit: 4 }, blocks: [completeSlab, completeColumn] })
  assert.equal(ready.ready, true, ready.problems.join(' | '))
})

test('scene contract is OPERATOR_METRIC_HYPOTHESIS with operator-estimated scale and metre units', () => {
  const scene = buildHypothesisScene({ blocks: [completeSlab, completeColumn], metresPerUnit: 4, sourceSha256: 'abc' })
  assert.equal(scene.analysis_mode, 'OPERATOR_METRIC_HYPOTHESIS')
  assert.equal(scene.scale.status, 'OPERATOR_ESTIMATED')
  assert.match(scene.scale.reason, /not a verified measured scene/)
  assert.equal(scene.units, 'm')
  assert.equal(scene.objects.every((o) => o.provenance === 'OPERATOR_DEFINED'), true)
  const parsed = parseSceneContract(scene)
  assert.equal(parsed.ok, true, (parsed.errors || []).join(' | '))
  assert.deepEqual(scene.objects.find((o) => o.id === 'COL-1').position, [0, 0, 0])
})

test('contact limits are only the ones the operator declared, one per supported block', () => {
  const lim = contactLimitsFrom([completeSlab, completeColumn, { id: 'X', supportedBy: 'COL-1', compressive_limit_N: null }])
  assert.deepEqual(lim, [
    { objects: ['SLAB-1', 'COL-1'], max_normal_N: 50000 },
    { objects: ['COL-1', 'ground'], max_normal_N: 80000 },
  ])
})

test('load target is the top centre of the chosen block in metres', () => {
  const t = loadTargetFor(completeSlab, 4)
  assert.equal(t.block_id, 'SLAB-1')
  // centre z = 0.5 relative * 4 m/unit = 2.0 m; slab thickness 0.3 m, so the top face is at 2.15 m.
  assert.deepEqual(t.position_m, [0, 0, 2.15])
})

test('capacity for an operator hypothesis is computed only when the backend returns a bounded multiplier', () => {
  const response = {
    status: 'OK', hypothetical: true,
    entry: {
      status: 'OK', multiplier: 3, active_constraints: ['compressive_limit[SLAB-1|COL-1]'],
      configuration_loads: [{ mass_kg: 200 }], bearing_capacity: { compressive_strength_declared: true },
      limiting_mode: 'COMPRESSIVE_CONTACT_LIMIT',
    },
  }
  const c = capacityForSource({ source: 'HYPOTHESIS', response, proposedKg: 200 })
  assert.equal(c.state, 'COMPUTED')
  assert.equal(c.additional_kg, 400)
  const unbounded = capacityForSource({ source: 'HYPOTHESIS', response: { ...response, entry: { ...response.entry, status: 'UNBOUNDED', multiplier: null, reason: 'unbounded' } }, proposedKg: 200 })
  assert.equal(unbounded.state, NOT_COMPUTABLE)
  assert.equal(unbounded.additional_kg, null)
  // Photo-only geometry is still refused even if a response were supplied.
  assert.equal(capacityForSource({ source: 'PHOTO', response, proposedKg: 200 }).state, NOT_COMPUTABLE)
  assert.equal(deriveCapacity({ response: null, proposedKg: 200 }).state, NOT_COMPUTABLE)
  const risk = classifyBlocks({ objects: [{ id: 'SLAB-1' }, { id: 'COL-1' }], response, capacity: c })
  assert.equal(risk.get('SLAB-1').state, 'RED')
})
