import test from 'node:test'
import assert from 'node:assert/strict'
import {
  blockProblems,
  buildHypothesisScene,
  calibrateScale,
  contactIssues,
  contactLimitsFrom,
  hypothesisReadiness,
  loadTargetFor,
  toMetres,
} from '../src/rescue/hypothesis.js'
import { capacityForSource, classifyBlocks, deriveCapacity, NOT_COMPUTABLE } from '../src/rescue/rescue-model.js'
import { parseSceneContract } from '../src/reconstruction/scene-model.js'

// Geometrically consistent pair in metres: column 0.4 x 0.4 x 1.0 standing on the ground at z 0..1.0,
// slab 1.5 x 1.0 x 0.2 resting on the column top (z = 1.0), centred over it in plan.
const column = {
  id: 'COL-1', type: 'column', centreM: [0, 0, 0.5], dimensionsM: [0.4, 0.4, 1.0], material: 'concrete (declared by operator)',
  mass_kg: 2000, friction: 0.6, support_conditions: ['on ground'], supportedBy: 'ground', compressive_limit_N: 80000,
}
const slab = {
  id: 'SLAB-1', type: 'slab', centreM: [0, 0, 1.1], dimensionsM: [1.5, 1.0, 0.2], material: 'concrete (declared by operator)',
  mass_kg: 1500, friction: 0.6, support_conditions: ['bears on column'], supportedBy: 'COL-1', compressive_limit_N: 50000,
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
  const bare = { id: 'R-1', type: 'rubble_block', centreM: [1, 1, 0.5], dimensionsM: [1, 1, 1] }
  const p = blockProblems(bare)
  assert.ok(p.includes('material'))
  assert.ok(p.includes('mass_or_density'))
  assert.ok(p.includes('friction'))
  assert.ok(p.includes('support_conditions'))
  assert.equal(bare.mass_kg, undefined)
  assert.equal(bare.friction, undefined)
})

test('a block without a picked centre is reported as missing, not placed at the origin', () => {
  const unplaced = { id: 'U-1', type: 'slab', dimensionsM: [1, 1, 0.2], material: 'x', mass_kg: 10, friction: 0.5, support_conditions: ['y'] }
  assert.ok(blockProblems(unplaced).some((m) => /centre/.test(m)))
})

test('a fixed support needs no mass, but friction and material are still required (backend requires friction for contacts)', () => {
  const sup = { id: 'S-1', type: 'proposed_support', fixed: true, centreM: [0, 0, 0.5], dimensionsM: [0.2, 0.2, 1] }
  const p = blockProblems(sup)
  assert.ok(!p.includes('mass_or_density'))
  assert.ok(p.includes('friction'))
  assert.ok(p.includes('material'))
})

test('a geometrically consistent slab-on-column pair has no contact issues', () => {
  assert.deepEqual(contactIssues([column, slab]), [])
  const ready = hypothesisReadiness({ scale: { metresPerUnit: 4 }, blocks: [slab, column] })
  assert.equal(ready.ready, true, ready.problems.join(' | '))
})

test('a slab floating above its declared support is an invalid contact and blocks readiness', () => {
  const floating = { ...slab, centreM: [0, 0, 1.6] } // bottom at 1.5 m, column top at 1.0 m
  const issues = contactIssues([column, floating])
  assert.equal(issues.length, 1)
  assert.match(issues[0].message, /does not touch COL-1/)
  const ready = hypothesisReadiness({ scale: { metresPerUnit: 4 }, blocks: [column, floating] })
  assert.equal(ready.ready, false)
  assert.ok(ready.problems.some((m) => m.startsWith('Invalid contact')))
})

test('a slab that touches vertically but is off the column in plan has no contact', () => {
  const off = { ...slab, centreM: [5, 0, 1.1] }
  const issues = contactIssues([column, off])
  assert.equal(issues.length, 1)
  assert.match(issues[0].message, /do not overlap in plan/)
})

test('a declared support that has not been placed is reported, not ignored', () => {
  const issues = contactIssues([slab])
  assert.equal(issues.length, 1)
  assert.match(issues[0].message, /not placed yet/)
})

test('hypothesis readiness lists every gap and is ready only when every block is complete and consistent', () => {
  assert.equal(hypothesisReadiness({ scale: null, blocks: [] }).ready, false)
  const notReady = hypothesisReadiness({ scale: { metresPerUnit: 4 }, blocks: [slab, { ...column, mass_kg: null }] })
  assert.equal(notReady.ready, false)
  assert.ok(notReady.problems.some((m) => /COL-1: missing mass_or_density/.test(m)))
})

test('scene contract is OPERATOR_METRIC_HYPOTHESIS with operator-estimated scale and metre units', () => {
  const scene = buildHypothesisScene({ blocks: [slab, column], metresPerUnit: 4, sourceSha256: 'abc' })
  assert.equal(scene.analysis_mode, 'OPERATOR_METRIC_HYPOTHESIS')
  assert.equal(scene.scale.status, 'OPERATOR_ESTIMATED')
  assert.match(scene.scale.reason, /not a verified measured scene/)
  assert.equal(scene.units, 'm')
  assert.equal(scene.objects.every((o) => o.provenance === 'OPERATOR_DEFINED'), true)
  const parsed = parseSceneContract(scene)
  assert.equal(parsed.ok, true, (parsed.errors || []).join(' | '))
  assert.deepEqual(scene.objects.find((o) => o.id === 'COL-1').position, [0, 0, 0.5])
})

test('contact limits are only the ones the operator declared, one per supported block', () => {
  const lim = contactLimitsFrom([slab, column, { id: 'X', supportedBy: 'COL-1', compressive_limit_N: null }])
  assert.deepEqual(lim, [
    { objects: ['SLAB-1', 'COL-1'], max_normal_N: 50000 },
    { objects: ['COL-1', 'ground'], max_normal_N: 80000 },
  ])
})

test('load target is the top centre of the chosen block in metres', () => {
  const t = loadTargetFor(slab).position_m
  assert.deepEqual(t.map((v) => Math.round(v * 1e9) / 1e9), [0, 0, 1.2])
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
  assert.equal(capacityForSource({ source: 'PHOTO', response, proposedKg: 200 }).state, NOT_COMPUTABLE)
  assert.equal(deriveCapacity({ response: null, proposedKg: 200 }).state, NOT_COMPUTABLE)
  const risk = classifyBlocks({ objects: [{ id: 'SLAB-1' }, { id: 'COL-1' }], response, capacity: c })
  assert.equal(risk.get('SLAB-1').state, 'RED')
})
