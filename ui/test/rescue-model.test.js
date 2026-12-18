import test from 'node:test'
import assert from 'node:assert/strict'
import {
  capacityForSource,
  classifyBlocks,
  DEFAULT_RESCUE_LOAD_KG,
  deriveCapacity,
  missingInformation,
  NOT_COMPUTABLE,
  PHOTO_CAPACITY_REASON,
  ROUTE_CAPTION,
  routeSummary,
  validateRescueLoad,
} from '../src/rescue/rescue-model.js'
import { buildLoadRequest, buildRouteRequest, DEMO_SITE } from '../src/rescue/rescue-site.js'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const here = dirname(fileURLToPath(import.meta.url))
const fixture = (name) => JSON.parse(readFileSync(join(here, '..', 'public', 'fixtures', 'benchmarks', `${name}.json`), 'utf8'))

// A backend-shaped load-assessment response (field names follow reconstruction/scientific/router.py).
const okResponse = ({ mass = 200, multiplier = 4.5, declared = true, active = ['compressive_limit[PIER-L|SLAB]'], status = 'OK', entryStatus = 'OK' } = {}) => ({
  status: 'OK',
  scene_revision: 0,
  hypothetical: false,
  entry: {
    status: entryStatus,
    configuration_loads: [{ id: 'rescuer-1', mass_kg: mass }],
    multiplier: entryStatus === 'OK' ? multiplier : null,
    limiting_mode: 'COMPRESSIVE_CONTACT_LIMIT',
    active_constraints: active,
    bearing_capacity: { compressive_strength_declared: declared },
    reason: entryStatus === 'OK' ? 'ok' : 'The problem is unbounded.',
  },
  return: { status: 'OK', multiplier: 3 },
  ...(status === 'OK' ? {} : { status }),
})

test('rescue load must be a positive number within the input bound', () => {
  assert.equal(DEFAULT_RESCUE_LOAD_KG, 200)
  assert.equal(validateRescueLoad('').ok, false)
  assert.equal(validateRescueLoad('abc').ok, false)
  assert.equal(validateRescueLoad(0).ok, false)
  assert.equal(validateRescueLoad(-5).ok, false)
  assert.equal(validateRescueLoad('200').kg, 200)
  assert.equal(validateRescueLoad(10001).ok, false)
})

test('no capacity without an assessment', () => {
  const c = deriveCapacity({ response: null, proposedKg: 200 })
  assert.equal(c.state, NOT_COMPUTABLE)
  assert.equal(c.additional_kg, null)
})

test('unbounded or undeclared models never report a capacity number', () => {
  const unbounded = deriveCapacity({ response: okResponse({ entryStatus: 'UNBOUNDED' }), proposedKg: 200 })
  assert.equal(unbounded.state, NOT_COMPUTABLE)
  assert.equal(unbounded.additional_kg, null)
  assert.match(unbounded.reason, /unbounded/)

  const undeclared = deriveCapacity({ response: okResponse({ declared: false }), proposedKg: 200 })
  assert.equal(undeclared.state, NOT_COMPUTABLE)
  assert.equal(undeclared.additional_kg, null)
  assert.match(undeclared.reason, /No support compressive strength/)
})

test('refused assessment is NOT COMPUTABLE with the backend reason', () => {
  const c = deriveCapacity({ response: { status: 'NOT_COMPUTABLE', reason: 'Required physical inputs are missing.' }, proposedKg: 200 })
  assert.equal(c.state, NOT_COMPUTABLE)
  assert.equal(c.reason, 'Required physical inputs are missing.')
})

test('a computed capacity is the modelled limit beyond the proposed load', () => {
  const c = deriveCapacity({ response: okResponse({ mass: 200, multiplier: 4.5 }), proposedKg: 200 })
  assert.equal(c.state, 'COMPUTED')
  assert.equal(c.lambda, 4.5)
  assert.equal(c.limiting_kg, 900)
  assert.equal(c.additional_kg, 700)
  assert.equal(c.below_proposed, false)
  assert.match(c.reason, /Not a material, slab or bearing capacity/)
})

test('multiplier below 1 reports zero additional capacity and says so', () => {
  const c = deriveCapacity({ response: okResponse({ mass: 200, multiplier: 0.6 }), proposedKg: 200 })
  assert.equal(c.state, 'COMPUTED')
  assert.equal(c.additional_kg, 0)
  assert.equal(c.below_proposed, true)
})

test('editing the load without recalculating makes the result STALE, not reused', () => {
  const c = deriveCapacity({ response: okResponse({ mass: 200 }), proposedKg: 250 })
  assert.equal(c.state, 'STALE')
  assert.equal(c.additional_kg, null)
})

test('photo-only sites never get a capacity, even if a response exists', () => {
  const c = capacityForSource({ source: 'PHOTO', response: okResponse(), proposedKg: 200 })
  assert.equal(c.state, NOT_COMPUTABLE)
  assert.equal(c.reason, PHOTO_CAPACITY_REASON)
  assert.equal(c.additional_kg, null)
})

test('block colours: red only for the modelled limiting set, gray when unassessed', () => {
  const objects = [{ id: 'PIER-L' }, { id: 'PIER-R' }, { id: 'SLAB' }]
  const solved = deriveCapacity({ response: okResponse({ active: ['compressive_limit[PIER-L|SLAB]'] }), proposedKg: 200 })
  const risk = classifyBlocks({ objects, response: okResponse({ active: ['compressive_limit[PIER-L|SLAB]'] }), capacity: solved })
  assert.equal(risk.get('PIER-L').state, 'RED')
  assert.equal(risk.get('SLAB').state, 'RED', 'the slab is a member of the limiting contact')
  assert.equal(risk.get('PIER-R').state, 'GREEN', 'not in the limiting set of this model only')

  const none = classifyBlocks({ objects, response: null, capacity: { state: NOT_COMPUTABLE, reason: 'x' } })
  for (const o of objects) assert.equal(none.get(o.id).state, 'GRAY')
})

test('route wording never says safe; candidates are labelled as field-verification candidates', () => {
  assert.match(ROUTE_CAPTION, /Candidate Rescue Route/)
  assert.match(ROUTE_CAPTION, /not certified safe/)
  const candidate = routeSummary({
    status: 'GEOMETRIC_CANDIDATE',
    candidates: [{ waypoints_m: [[0, 0, 0], [1, 0, 0]], length_m: 1, min_clearance_m: 0.2 }],
  })
  assert.equal(candidate.state, 'CANDIDATE')
  const refused = routeSummary({ status: 'INVALID_START', reason: 'start is in an unknown region and cannot be used.', candidates: [] })
  assert.equal(refused.state, NOT_COMPUTABLE)
  assert.equal(routeSummary(null).state, 'NOT ASSESSED')
  // "safe" may only appear inside the explicit disclaimer "not certified safe".
  assert.doesNotMatch(candidate.text.replace('not certified safe', ''), /\bsafe\b/i)
  assert.doesNotMatch(refused.text, /\bsafe\b/i)
})

test('missing-information list names real gaps for a photo and never claims unobserved space is free', () => {
  const photo = missingInformation({ source: 'PHOTO', hasDeclaredLimits: false, hasAcoustic: false, hasOperatorSupports: false, hasConfirmedBlocks: false, cnnAvailable: false })
  assert.ok(photo.some((m) => /Scale: no measured reference/.test(m)))
  assert.ok(photo.some((m) => /Acoustic: no sensor recording/.test(m)))
  assert.ok(photo.some((m) => /Unobserved space .* UNKNOWN, not free space/.test(m)))
  const synth = missingInformation({ source: 'SYNTHETIC', hasDeclaredLimits: true, hasAcoustic: false, hasOperatorSupports: false, hasConfirmedBlocks: false, cnnAvailable: false })
  assert.ok(!synth.some((m) => /Scale: no measured reference/.test(m)))
  assert.ok(!synth.some((m) => /Support strength/.test(m)))
})

test('demo load request uses the proposed load on the declared slab position and labelled demo limits', () => {
  const scene = fixture('physics-slab-on-piers')
  const req = buildLoadRequest({ scene, proposedKg: 200, returnExtraKg: 0 })
  assert.equal(req.expected_revision, scene.scene_revision)
  assert.equal(req.configurations.entry.length, 1)
  assert.equal(req.configurations.entry[0].mass_kg, 200)
  assert.deepEqual(req.configurations.entry[0].position_m, DEMO_SITE.loadTarget.position_m)
  assert.equal(req.configurations.return.length, 1, 'no casualty mass means no extra return load')
  assert.equal(req.contact_limits.length, 2)
  const withCasualty = buildLoadRequest({ scene, proposedKg: 200, returnExtraKg: 75 })
  assert.equal(withCasualty.configurations.return.length, 2)
  assert.equal(withCasualty.configurations.return[1].mass_kg, 75)
})

test('demo route request is bounded to the synthetic scene and only uses FREE space in the benchmark', () => {
  const scene = fixture('physics-slab-on-piers')
  const req = buildRouteRequest({ scene })
  assert.equal(req.default_state, 'FREE')
  assert.deepEqual(req.bounds_min, [-3, -2, 0])
  assert.equal(req.expected_revision, 0)
})

test('the demo site fixture parses as a valid synthetic scene with the declared objects', async () => {
  const { parseSceneContract } = await import('../src/reconstruction/scene-model.js')
  const parsed = parseSceneContract(fixture('physics-slab-on-piers'))
  assert.equal(parsed.ok, true)
  assert.deepEqual(parsed.objects.map((o) => o.id).sort(), ['PIER-L', 'PIER-R', 'SLAB'])
  assert.equal(parsed.analysisMode, 'SYNTHETIC_BENCHMARK')
})
