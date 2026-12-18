import test from 'node:test'
import assert from 'node:assert/strict'
import {
  CONTRACT,
  createSceneStore,
  makeObject,
  missingProperties,
  parseSceneContract,
  validateObject,
} from '../src/reconstruction/scene-model.js'
import { cloudToArrays } from '../src/reconstruction/api.js'

const slab = (id = 'S1', extra = {}) =>
  makeObject({ id, type: 'slab', position: [0, 1, 0.5], dimensions: [2, 1.5, 0.2], ...extra })

test('valid object passes; each invalid field is reported', () => {
  assert.deepEqual(validateObject(slab()), [])
  assert.ok(validateObject(slab('A', { type: 'pillar' })).some((e) => e.includes('type must be one of')))
  assert.ok(validateObject(slab('A', { dimensions: [0, 1, 1] })).length > 0)
  assert.ok(validateObject(slab('A', { position: [NaN, 0, 0] })).length > 0)
  assert.ok(validateObject(slab('A', { rotation: [0, 0, 0, 2] })).some((e) => e.includes('unit quaternion')))
  assert.ok(validateObject(slab('A', { mass_kg: -3 })).length > 0)
})

test('AI-estimated geometry cannot be marked verified', () => {
  const bad = slab('A', { provenance: 'AI_ESTIMATED', verification_status: 'VERIFIED_MEASUREMENT' })
  assert.ok(validateObject(bad).some((e) => e.includes('cannot be verified')))
  assert.deepEqual(validateObject(slab('A', { provenance: 'AI_ESTIMATED' })), [])
})

test('missing structural properties are listed, never invented', () => {
  assert.deepEqual(missingProperties(slab()), ['material', 'mass_or_density', 'support_conditions'])
  const full = slab('B', { material: 'concrete', mass_kg: 900, support_conditions: ['ground contact'] })
  assert.deepEqual(missingProperties(full), [])
})

test('every mutation advances the revision and undo/redo restore earlier states exactly', () => {
  const store = createSceneStore({ sceneId: 't' })
  assert.equal(store.state.scene_revision, 0)
  store.add(slab('A'))
  store.update('A', { material: 'concrete' })
  store.update('A', { position: [5, 5, 5] })
  assert.equal(store.state.scene_revision, 3)
  store.undo()
  assert.equal(store.state.objects[0].position[0], 0)
  assert.equal(store.state.objects[0].material, 'concrete')
  store.undo()
  assert.equal(store.state.objects[0].material, null)
  store.redo()
  assert.equal(store.state.objects[0].material, 'concrete')
  assert.equal(store.canRedo, true)
  store.add(slab('B'))
  assert.equal(store.canRedo, false, 'a new edit clears the redo branch')
})

test('a no-op update (same values) does not create a revision', () => {
  const store = createSceneStore()
  store.add(slab('A'))
  const rev = store.state.scene_revision
  store.update('A', { position: [0, 1, 0.5] })
  store.update('A', { material: null })
  assert.equal(store.state.scene_revision, rev)
  store.update('A', { material: 'brick' })
  assert.equal(store.state.scene_revision, rev + 1)
})

test('invalid edits are rejected and leave the scene untouched', () => {
  const store = createSceneStore()
  store.add(slab('A'))
  const before = store.state.scene_revision
  assert.throws(() => store.update('A', { dimensions: [-1, 1, 1] }))
  assert.throws(() => store.add(slab('A')), /already exists/)
  assert.throws(() => store.remove('missing'), /Unknown object/)
  assert.equal(store.state.scene_revision, before)
})

test('duplicate and delete behave as specified', () => {
  const store = createSceneStore()
  store.add(slab('A'))
  store.duplicate('A', 'A2')
  assert.equal(store.state.objects.length, 2)
  assert.equal(store.state.objects[1].position[0], 0.5)
  store.remove('A')
  assert.deepEqual(store.state.objects.map((o) => o.id), ['A2'])
})

test('analysis mode changes are explicit revisions and gated', () => {
  const store = createSceneStore({ sceneId: 'mode-test' })
  assert.equal(store.analysisMode, 'RELATIVE_VISUAL_RECONSTRUCTION')
  const r0 = store.state.scene_revision
  store.setAnalysisMode('OPERATOR_METRIC_HYPOTHESIS')
  assert.equal(store.state.scene_revision, r0 + 1)
  assert.equal(store.units, 'm')
  assert.throws(() => store.setAnalysisMode('VERIFIED_MEASURED_SCENE'), /measurement evidence/)
  assert.throws(() => store.setAnalysisMode('SYNTHETIC_BENCHMARK', { unitsOverride: 'relative' }), /Units/)
  assert.equal(store.analysisMode, 'OPERATOR_METRIC_HYPOTHESIS')
  assert.equal(store.toContract().analysis_mode, 'OPERATOR_METRIC_HYPOTHESIS')
})

test('AI-estimated geometry is refused in a metric mode', () => {
  const store = createSceneStore()
  store.add(slab('AI-1', { provenance: 'AI_ESTIMATED' }))
  assert.throws(() => store.setAnalysisMode('OPERATOR_METRIC_HYPOTHESIS'), /cannot be used in a metric mode/)
  assert.equal(store.analysisMode, 'RELATIVE_VISUAL_RECONSTRUCTION')
})

test('fixed and friction fields are validated', () => {
  assert.ok(validateObject(slab('A', { friction: 3 })).length > 0)
  assert.ok(validateObject(slab('A', { friction: 0.6, fixed: true })).length === 0)
  assert.equal(makeObject({ id: 'X', type: 'slab' }).fixed, false)
})

test('contract export round-trips through strict import', () => {
  const store = createSceneStore({ sceneId: 'demo', sourceCloudSha256: 'abc' })
  store.add(slab('A', { material: 'concrete' }))
  const contract = JSON.parse(JSON.stringify(store.toContract()))
  assert.equal(contract.contract, CONTRACT)
  assert.equal(contract.scientific_results, 'NOT_COMPUTED')
  const parsed = parseSceneContract(contract)
  assert.equal(parsed.ok, true)
  assert.equal(parsed.objects[0].material, 'concrete')
})

test('import refuses foreign, wrong-version, duplicate or invalid documents without partial import', () => {
  assert.equal(parseSceneContract({ contract: 'other' }).ok, false)
  assert.equal(parseSceneContract({ contract: CONTRACT, contract_version: '9' }).ok, false)
  const dup = parseSceneContract({
    contract: CONTRACT,
    contract_version: '1.0',
    objects: [slab('A'), slab('A')],
  })
  assert.equal(dup.ok, false)
  assert.deepEqual(dup.objects, [])
  assert.ok(dup.errors.some((e) => e.includes('duplicate object id')))
})

test('cloud adapter flattens positions and colours into typed arrays', () => {
  const arrays = cloudToArrays({
    positions: [[1, 2, 3], [4, 5, 6]],
    colors: [[255, 0, 0], [0, 255, 0]],
  })
  assert.equal(arrays.count, 2)
  assert.ok(arrays.positions instanceof Float32Array)
  assert.deepEqual([...arrays.positions], [1, 2, 3, 4, 5, 6])
  assert.deepEqual([...arrays.colors], [255, 0, 0, 0, 255, 0])
})

test('declared regions are revisions and validated', () => {
  const store = createSceneStore()
  const r0 = store.state.scene_revision
  store.addRegion({ id: 'FREE-1', kind: 'observed_free', min: [0, 0, 0], max: [1, 1, 1] })
  assert.equal(store.state.scene_revision, r0 + 1)
  assert.throws(() => store.addRegion({ id: 'FREE-1', kind: 'unknown', min: [0, 0, 0], max: [1, 1, 1] }), /already exists/)
  assert.throws(() => store.addRegion({ id: 'BAD', kind: 'observed_free', min: [1, 0, 0], max: [0, 1, 1] }), /min and max/)
  assert.throws(() => store.addRegion({ id: 'BAD2', kind: 'free', min: [0, 0, 0], max: [1, 1, 1] }), /kind/)
  assert.equal(store.toContract().regions.length, 1)
  store.removeRegion('FREE-1')
  assert.equal(store.state.regions.length, 0)
})

test('loadContract restores mode, units, regions and objects in one revision', () => {
  const store = createSceneStore()
  const parsed = parseSceneContract({
    contract: CONTRACT, contract_version: '1.0', analysis_mode: 'SYNTHETIC_BENCHMARK', units: 'm',
    regions: [{ id: 'U', kind: 'unknown', min: [0, 0, 0], max: [1, 1, 1] }],
    objects: [slab('W1', { provenance: 'SYNTHETIC_BENCHMARK' })],
  })
  assert.equal(parsed.ok, true)
  const r0 = store.state.scene_revision
  store.loadContract(parsed)
  assert.equal(store.state.scene_revision, r0 + 1)
  assert.equal(store.analysisMode, 'SYNTHETIC_BENCHMARK')
  assert.equal(store.units, 'm')
  assert.equal(store.state.regions[0].kind, 'unknown')
  assert.equal(store.state.objects[0].id, 'W1')
})

test('import refuses unknown modes and malformed regions', () => {
  assert.equal(parseSceneContract({ contract: CONTRACT, contract_version: '1.0', analysis_mode: 'AUTO', objects: [] }).ok, false)
  assert.equal(parseSceneContract({ contract: CONTRACT, contract_version: '1.0', regions: [{ id: 'x', kind: 'unknown', min: [1, 1, 1], max: [0, 0, 0] }], objects: [] }).ok, false)
})

test('import restores the scene id so the server synthetic gate sees the real label', () => {
  const store = createSceneStore({ sceneId: 'harness' })
  const parsed = parseSceneContract({
    contract: CONTRACT, contract_version: '1.0', scene_id: 'SYNTH-PASSAGE-1.0M', analysis_mode: 'SYNTHETIC_BENCHMARK',
    units: 'm', objects: [slab('W1', { provenance: 'SYNTHETIC_BENCHMARK' })],
  })
  store.loadContract(parsed)
  assert.equal(store.toContract().scene_id, 'SYNTH-PASSAGE-1.0M')
})
