import test from 'node:test'
import assert from 'node:assert/strict'
import {
  DECISION_ENUM,
  ROUTE_STATUS_ENUM,
  SENSOR_AVAILABILITY,
  describeDetectionDecision,
  evaluateRouteSafety,
  hasValidatedCurrentPosition,
  normalizeSensor,
} from '../src/contracts.js'

test('normalizeSensor supports MVP [x, y, z] coordinate triples', () => {
  const sensor = normalizeSensor([1.5, -2.0, 0.25], 0)
  assert.equal(sensor.id, 'S-01')
  assert.deepEqual(sensor.currentPos, [1.5, -2.0, 0.25])
  assert.equal(sensor.availability, SENSOR_AVAILABILITY.ACTIVE)
  assert.equal(hasValidatedCurrentPosition(sensor), true)
})

test('normalizeSensor never substitutes original_pos for missing current pos', () => {
  const sensor = normalizeSensor(
    {
      sensor_id: 'BLDG-01',
      original_pos: [2.0, 3.0, 1.5],
      availability: 'unreachable',
      deployment_type: 'pre_installed',
    },
    0,
  )
  assert.equal(sensor.id, 'BLDG-01')
  assert.equal(sensor.currentPos, null)
  assert.deepEqual(sensor.originalPos, [2.0, 3.0, 1.5])
  assert.equal(sensor.availability, SENSOR_AVAILABILITY.UNREACHABLE)
  assert.equal(hasValidatedCurrentPosition(sensor), false)
})

test('hasValidatedCurrentPosition rejects unvalidated current coordinates', () => {
  const sensor = normalizeSensor({
    sensor_id: 'BLDG-02',
    pos: [1.0, 1.0, 1.0],
    pos_valid: false,
    position_uncertainty_m: 1.8,
  })
  assert.equal(hasValidatedCurrentPosition(sensor), false)
})

test('describeDetectionDecision preserves API enum and never equates NO SOURCE to no survivors', () => {
  const noSource = describeDetectionDecision({ decision: DECISION_ENUM.NO_SOURCE })
  assert.equal(noSource.decision, DECISION_ENUM.NO_SOURCE)
  assert.equal(noSource.furtherSearchRequired, true)
  assert.match(noSource.reviewNote, /never be interpreted as no survivors/i)

  const candidate = describeDetectionDecision({ decision: DECISION_ENUM.SURVIVOR_CANDIDATE })
  assert.equal(candidate.headline, 'Possible buried source')

  const notComputable = describeDetectionDecision({
    decision: DECISION_ENUM.NOT_COMPUTABLE,
    reason: 'Uncertain sensor positions',
  })
  assert.equal(notComputable.reason, 'Uncertain sensor positions')
})

test('evaluateRouteSafety blocks rendering on failure and labels valid paths as candidate only', () => {
  const failed = evaluateRouteSafety({
    status: ROUTE_STATUS_ENUM.NO_FEASIBLE_ROUTE,
    path: [
      [0, 0, 0],
      [1, 1, 1],
    ],
    reason: 'Minimum clearance below 0.3 m',
  })
  assert.equal(failed.canRenderPath, false)

  const valid = evaluateRouteSafety({
    status: ROUTE_STATUS_ENUM.OK,
    path: [
      [0, 0, 0],
      [1, 0, 0.5],
    ],
  })
  assert.equal(valid.canRenderPath, true)
  assert.match(valid.headline, /Candidate extraction route/i)
  assert.match(valid.unknownGeometryNote, /not a guaranteed safe route/i)
})
