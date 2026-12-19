import test from 'node:test'
import assert from 'node:assert/strict'

import {
  suggestEntryAndTarget,
  backendTargetSource,
  entryHolesFromVoids,
  riskCounts,
  riskMapFromKeystones,
  sceneFromPayload,
  syntheticTargetFromVoids,
} from '../src/scene-source.js'

const block = (id, extra = {}) => ({ id, dims: [1, 1, 1], pos: [0, 0, 0.5], quat: [0, 0, 0, 1], ...extra })

test('valid backend scene becomes blocks labelled SIMULATION-DERIVED', () => {
  const s = sceneFromPayload({
    scene_id: 'v_shape-seed42',
    collapse_type: 'v_shape',
    settle: { status: 'CONVERGED' },
    blocks: [block('wall_left', { fixed: true, risk: 'RED' }), block('slab_left', { risk: 'BOGUS' })],
  })
  assert.equal(s.valid, true)
  assert.equal(s.blocks.length, 2)
  assert.equal(s.blocks[0].risk, 'RED')
  assert.equal(s.blocks[1].risk, 'UNKNOWN') // unknown risk values are never upgraded
  assert.match(s.label, /^SIMULATION-DERIVED/)
  assert.deepEqual(s.warnings, [])
})

test('malformed scenes are rejected whole', () => {
  assert.equal(sceneFromPayload(null).valid, false)
  assert.equal(sceneFromPayload({ scene_id: 's', blocks: [] }).valid, false)
  assert.equal(sceneFromPayload({ scene_id: 's', blocks: [block('a'), block('a')] }).valid, false)
  assert.equal(sceneFromPayload({ scene_id: 's', blocks: [block('a', { dims: [1, 0, 1] })] }).valid, false)
  assert.equal(sceneFromPayload({ scene_id: 's', blocks: [block('a', { quat: [0, 0, 1] })] }).valid, false)
})

test('unsettled scene carries a warning', () => {
  const s = sceneFromPayload({ scene_id: 's', settle: { status: 'NOT_SETTLED' }, blocks: [block('a')] })
  assert.equal(s.valid, true)
  assert.equal(s.warnings.length, 1)
})

test('openings with approach points become entry holes', () => {
  const holes = entryHolesFromVoids({
    openings: [
      { id: 'o1', approach_point: [1, 2, 0.5], width_m: 2, height_m: 2.5, status: 'PASSABLE', max_inscribed_radius_conservative_m: 0.6 },
      { id: 'o2', approach_point: [1, 2, 0.5], status: 'TOO_NARROW' },
      { id: 'o3', centroid: [0, 0, 0] },
    ],
  })
  assert.equal(holes.length, 2)
  assert.deepEqual(holes[0].pos, [1, 2, 0.5])
  assert.equal(holes[0].clearance_m, 0.6)
  assert.equal(holes[1].warnings.length, 1)
  assert.deepEqual(entryHolesFromVoids(null), [])
})

test('synthetic target sits at crawl height in the largest cavity', () => {
  const t = syntheticTargetFromVoids({
    cavities: [
      { volume_m3: 1, centroid: [9, 9, 9], bbox: [[0, 0, 0], [1, 1, 1]] },
      { volume_m3: 10, centroid: [-2.05, 0.01, 1.0], bbox: [[-2.9, -1.9, 0.05], [-0.3, 1.9, 2.8]] },
    ],
  })
  assert.deepEqual(t, [-2.05, 0.01, 0.55])
  assert.equal(syntheticTargetFromVoids({ cavities: [] }), null)
})

test('target source mapping and risk helpers', () => {
  assert.equal(backendTargetSource('MANUAL_SYNTHETIC'), 'SYNTHETIC')
  assert.equal(backendTargetSource('DETECTED_SOURCE'), 'PART_A')
  assert.deepEqual(riskCounts([{ risk: 'RED' }, { demoRisk: 'GREEN' }, {}]), { RED: 1, AMBER: 0, GREEN: 1, UNKNOWN: 1 })
  assert.deepEqual(
    riskMapFromKeystones({ blocks: [{ removed_block_id: 'w', risk: 'RED' }, { removed_block_id: 'x', risk: 'MAYBE' }] }),
    { w: 'RED' },
  )
})

test('imported scenes are labelled IMPORTED, not synthetic', () => {
  const s = sceneFromPayload({ scene_id: 'import-table-1', source: 'imported', settle: { status: 'CONVERGED' }, blocks: [block('a')] })
  assert.match(s.label, /^IMPORTED/)
  assert.doesNotMatch(s.label, /synthetic/)
})

test('suggested entry is a passable, enterable opening and the target sits in its cavity', () => {
  const voids = {
    cavities: [
      { id: 'cavity_0', centroid: [-2, 0, 1.2], bbox: [[-3, -2, 0.05], [-1, 2, 3]], volume_m3: 16 },
      { id: 'cavity_1', centroid: [2, 0, 1.2], bbox: [[1, -2, 0.05], [3, 2, 3]], volume_m3: 20 },
    ],
    openings: [
      { id: 'cavity_1_o0', cavity: 'cavity_1', status: 'TOO_NARROW', enterable: false, approach_point: [2, 2.2, 0.55], reachable_depth_m: null },
      { id: 'cavity_0_o0', cavity: 'cavity_0', status: 'PASSABLE', enterable: true, approach_point: [-2, 2.2, 0.55], reachable_depth_m: 3.1 },
      { id: 'cavity_0_o1', cavity: 'cavity_0', status: 'PASSABLE', enterable: true, approach_point: [-2, -2.2, 0.55], reachable_depth_m: 4.2 },
    ],
  }
  const s = suggestEntryAndTarget(voids)
  assert.equal(s.entryId, 'cavity_0_o1')
  assert.equal(s.cavityId, 'cavity_0')
  assert.deepEqual(s.target, [-2, 0, 0.55])
  assert.equal(suggestEntryAndTarget({ cavities: voids.cavities, openings: [voids.openings[0]] }), null)
})
