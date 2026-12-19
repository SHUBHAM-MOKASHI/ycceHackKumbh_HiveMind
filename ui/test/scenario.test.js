import test from 'node:test'
import assert from 'node:assert/strict'

import { buildScenarioExplanation, initialSteps, summarizeDefects, SCENARIO_STEPS } from '../src/scenario.js'

test('summarizeDefects reports thresholded labels and uncertain classes only', () => {
  assert.equal(summarizeDefects(null), 'No defect result.')
  const s = summarizeDefects({
    prediction_status: 'UNCERTAIN',
    predicted_labels: [],
    class_decisions: { crack: 'UNCERTAIN', spalling: 'NOT_DETECTED', exposed_reinforcement: 'UNCERTAIN' },
  })
  assert.match(s, /status UNCERTAIN/)
  assert.match(s, /no defect above its threshold/)
  assert.match(s, /uncertain: crack, exposed reinforcement/)
  assert.match(summarizeDefects({ prediction_status: 'OK', predicted_labels: ['corrosion'] }), /detected: corrosion/)
})

test('initial steps cover the whole chain and start pending', () => {
  const steps = initialSteps()
  assert.deepEqual(steps.map((s) => s.key), SCENARIO_STEPS.map((s) => s.key))
  assert.ok(steps.every((s) => s.status === 'pending'))
})

test('explanation uses only supplied results and never invents route numbers', () => {
  const none = buildScenarioExplanation({ pattern: 'v_shape', blocks: 4 })
  const text = none.map((s) => s.body.join(' ')).join(' ')
  assert.match(text, /No photo was supplied/)
  assert.match(text, /Keystone test not run/)
  assert.match(text, /No opening is enterable/)
  assert.match(text, /No route was produced/)
  assert.doesNotMatch(text, /\d+\.\d+ m long/)

  const full = buildScenarioExplanation({
    pattern: 'a_frame',
    photoName: 'collapse.jpg',
    defects: { prediction_status: 'OK', predicted_labels: ['spalling'] },
    blocks: 3,
    keystones: { blocks: [{ removed_block_id: 'support_center', label: 'KEYSTONE', max_displacement_m: 3.45 }] },
    voids: {
      cavities: [{ id: 'cavity_1', volume_m3: 13.8, accessible_fraction: 0.27, access_status: 'PARTLY_ACCESSIBLE' },
        { id: 'cavity_0', volume_m3: 0.04, accessible_fraction: 0, access_status: 'NOT_ENTERABLE_AT_RADIUS' }],
      openings: [{ id: 'cavity_1_o0', status: 'PASSABLE', enterable: true }],
    },
    suggestion: { entryId: 'cavity_1_o0', cavityId: 'cavity_1', crawlDepthM: 3.99 },
    route: { selectedIndex: 0, candidates: [{ lengthM: 2.4, minClearanceM: 0.55, collisions: 0, unknownRegions: 0 }] },
  })
  const t2 = full.map((s) => s.body.join(' ')).join(' ')
  assert.match(t2, /support_center \(removing it moves the rest 3\.45 m\)/)
  assert.match(t2, /2\.40 m long, minimum clearance 0\.55 m, 0 collisions/)
  assert.match(t2, /SYNTHETIC placeholder/)
  assert.match(t2, /1 tiny slivers/)
  assert.doesNotMatch(t2, /cavity_0: /)
  assert.match(t2, /NOT ASSESSABLE/)
})
