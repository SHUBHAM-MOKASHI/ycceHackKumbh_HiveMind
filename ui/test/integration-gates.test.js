import test from 'node:test'
import assert from 'node:assert/strict'
import { metricBlockReason } from '../src/reconstruction/route-lab.js'
import { buildEvidenceReport } from '../src/reconstruction/report.js'

// ---- scale and mode gate: relative photographic geometry must never reach a metric engine ----

test('relative visual mode is refused for metric engines', () => {
  assert.match(metricBlockReason({ mode: 'RELATIVE_VISUAL_RECONSTRUCTION', scaleStatus: 'OPERATOR_ESTIMATED' }), /relative visual/)
})

test('RELATIVE_ONLY photographic scale is refused even in a metric mode', () => {
  const reason = metricBlockReason({ mode: 'OPERATOR_METRIC_HYPOTHESIS', scaleStatus: 'RELATIVE_ONLY' })
  assert.match(reason, /RELATIVE_ONLY/)
  assert.match(reason, /Not computable/)
})

test('missing or insufficient scale is refused', () => {
  assert.ok(metricBlockReason({ mode: 'OPERATOR_METRIC_HYPOTHESIS', scaleStatus: null }))
  assert.ok(metricBlockReason({ mode: 'OPERATOR_METRIC_HYPOTHESIS', scaleStatus: 'INSUFFICIENT_INFORMATION' }))
})

test('operator-estimated scale in a metric hypothesis is allowed', () => {
  assert.equal(metricBlockReason({ mode: 'OPERATOR_METRIC_HYPOTHESIS', scaleStatus: 'OPERATOR_ESTIMATED' }), null)
})

test('synthetic benchmark with declared metre scale is allowed', () => {
  assert.equal(metricBlockReason({ mode: 'SYNTHETIC_BENCHMARK', scaleStatus: 'OPERATOR_ESTIMATED' }), null)
})

// ---- evidence report: only results for the current scene revision may appear ----

const contract = {
  scene_id: 'SYNTH-PASSAGE-1.0M',
  scene_revision: 7,
  analysis_mode: 'SYNTHETIC_BENCHMARK',
  units: 'm',
  scale: { status: 'OPERATOR_ESTIMATED', reason: 'synthetic benchmark' },
  objects: [{
    id: 'SLAB', type: 'slab', provenance: 'SYNTHETIC_BENCHMARK', verification_status: 'UNVERIFIED',
    dimensions: [2, 1.5, 0.2], missing_properties: ['material'],
  }],
}

const staleRoute = { status: 'GEOMETRIC_CANDIDATE', scene_revision: 6, candidates: [{ length_m: 3.2, min_clearance_m: 0.4, collision_check: { ok: true }, explored: 900 }] }
const staleRemoval = { status: 'OK', scene_revision: 6, removed_id: 'SLAB', classification: 'POTENTIALLY_CRITICAL' }

test('stale route and removal results are reported as NOT_COMPUTED, never as current', () => {
  const md = buildEvidenceReport({ contract, route: staleRoute, removal: staleRemoval, generatedAt: '2026-12-18T00:00:00Z' })
  assert.doesNotMatch(md, /GEOMETRIC_CANDIDATE/)
  assert.doesNotMatch(md, /POTENTIALLY_CRITICAL/)
  assert.equal((md.match(/NOT_COMPUTED for the current scene revision/g) || []).length, 3)
})

test('current-revision results are included with their evidence and limitations', () => {
  const route = { ...staleRoute, scene_revision: 7 }
  const removal = { ...staleRemoval, scene_revision: 7, max_displacement_cm: 38.5, displacement_threshold_m: 0.05,
    affected_object_ids: ['PIER-R'], initially_unstable: false, engine: 'rapier3d-compat', engine_version: '0.21.0',
    gravity_z_m_s2: -9.81, timestep_s: 1 / 240, ground_friction: 0.6 }
  const md = buildEvidenceReport({ contract, route, removal, generatedAt: 'x' })
  assert.match(md, /GEOMETRIC_CANDIDATE \(scene revision 7\)/)
  assert.match(md, /38\.50 cm/)
  assert.match(md, /not a certification/)
  assert.match(md, /Structural assessment of routes: NOT_COMPUTABLE/)
  assert.match(md, /Structural equilibrium, factor of safety, bearing capacity: NOT_COMPUTABLE/)
})

test('report never claims a slab or route is safe', () => {
  const md = buildEvidenceReport({ contract, route: { ...staleRoute, scene_revision: 7 }, generatedAt: 'x' })
  assert.doesNotMatch(md, /safe to remove|certified safe|is safe/i)
})

test('report lists unverified hypotheses with their missing information', () => {
  const md = buildEvidenceReport({ contract, generatedAt: 'x' })
  assert.match(md, /\| SLAB \| slab \| SYNTHETIC_BENCHMARK \| UNVERIFIED/)
  assert.match(md, /material/)
})

test('pipe characters in object identifiers cannot break the table', () => {
  const bad = { ...contract, objects: [{ ...contract.objects[0], id: 'A|B' }] }
  const md = buildEvidenceReport({ contract: bad, generatedAt: 'x' })
  assert.match(md, /A\\\|B/)
})
