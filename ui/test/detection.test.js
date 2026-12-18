import test from 'node:test'
import assert from 'node:assert/strict'
import * as THREE from 'three'
import { downsampleWaveform, normalizeAcousticLocalizationResponse, normalizeDetectionResponse } from '../src/detection.js'
import { createSensorLayer } from '../src/sensors3d.js'
import { createDetectionLayer } from '../src/cloud.js'
import { DECISION_ENUM } from '../src/contracts.js'
import { postDetect } from '../src/api.js'

test('normalizeDetectionResponse parses SURVIVOR CANDIDATE, cloud, ellipsoid, rules, and error', () => {
  const res = normalizeDetectionResponse(
    {
      decision: DECISION_ENUM.SURVIVOR_CANDIDATE,
      reason: 'Impulsive tapping + R1-R5 pass',
      snr_db: -5.0,
      rules: { R1: true, R2: true, R3: true, R4: true, R5: true },
      estimate: {
        pos: [1.0, 2.0, -2.0],
        ellipsoid_axes: [0.3, 0.3, 0.8],
        ellipsoid_quat: [0, 0, 0, 1],
        surface_z: 0.0,
      },
      cloud: [
        { pos: [1.0, 2.0, -2.0], weight: 0.9 },
        [1.1, 2.0, -2.1, 0.6],
      ],
      sensors: [
        { sensor_id: 'S-01', pos: [0, 0, 0], availability: 'active' },
        { sensor_id: 'S-02', pos: [2, 0, 0], availability: 'active' },
      ],
      waveform_preview: {
        fs: 48000,
        channels: [
          { sensor_id: 'S-01', samples: [0, 0.5, -0.5, 0.1] },
          { sensor_id: 'S-02', samples: [] },
        ],
      },
      arrivals: [{ sensor_id: 'S-01', t_s: 0.0042 }],
    },
    { groundTruthPos: [1.0, 2.0, -2.3], processingTimeMs: 42 },
  )

  assert.equal(res.valid, true)
  assert.equal(res.decisionInfo.headline, 'Possible buried source')
  assert.equal(res.estimate.pos[2], -2.0)
  assert.equal(res.cloud.length, 2)
  assert.equal(res.rules.length, 5)
  assert.ok(Math.abs(res.metrics.euclideanErrorM - 0.3) < 1e-6)
  assert.equal(res.metrics.estimatedDepthM, 2.0)
  assert.equal(res.channels[0].arrivalS, 0.0042)
  assert.equal(res.channels[1].empty, true)
})

test('normalizeDetectionResponse clears estimate and cloud for DECOY REJECTED and NO SOURCE', () => {
  const decoy = normalizeDetectionResponse({
    decision: DECISION_ENUM.DECOY_REJECTED,
    reason: 'Harmonic comb at 50 Hz',
    estimate: { pos: [0, 0, -1], ellipsoid_axes: [0.5, 0.5, 0.5] },
    cloud: [{ pos: [0, 0, -1], weight: 1 }],
  })
  assert.equal(decoy.estimate, null)
  assert.equal(decoy.cloud.length, 0)
  assert.equal(decoy.metrics.decoyRejected, true)

  const noSrc = normalizeDetectionResponse({
    decision: DECISION_ENUM.NO_SOURCE,
    estimate: { pos: [0, 0, -1] },
  })
  assert.equal(noSrc.estimate, null)
  assert.equal(noSrc.metrics.euclideanErrorM, null)
})

test('normalizeDetectionResponse does not treat Z as depth without surface_z', () => {
  const res = normalizeDetectionResponse({
    decision: DECISION_ENUM.SURVIVOR_CANDIDATE,
    estimate: { pos: [0, 0, -3.5] },
  })
  assert.equal(res.metrics.estimatedDepthM, null)
})

test('createSensorLayer excludes unreachable, unknown, and unvalidated sensors from 3D markers', () => {
  const scene = new THREE.Scene()
  const layer = createSensorLayer(scene)
  const norm = normalizeDetectionResponse({
    decision: DECISION_ENUM.NO_SOURCE,
    sensors: [
      { sensor_id: 'PORT-01', pos: [0, 0, 1], availability: 'active', deployment_type: 'portable' },
      { sensor_id: 'BLDG-01', original_pos: [1, 1, 1], availability: 'unreachable', deployment_type: 'pre_installed' },
      { sensor_id: 'BLDG-02', pos: [2, 2, 1], pos_valid: false, availability: 'active' },
      { sensor_id: 'PORT-02', pos: [3, 0, 1], availability: 'degraded', position_uncertainty_m: 0.4 },
    ],
  })

  layer.setSensors(norm.sensors)
  assert.equal(layer.plottedCount(), 2)
  layer.clear()
  assert.equal(layer.plottedCount(), 0)
  layer.dispose()
})

test('createDetectionLayer renders and clears source, ellipsoid, and cloud cleanly', () => {
  const scene = new THREE.Scene()
  const layer = createDetectionLayer(scene)
  const norm = normalizeDetectionResponse({
    decision: DECISION_ENUM.SURVIVOR_CANDIDATE,
    estimate: { pos: [1, 1, -2], ellipsoid_axes: [0.4, 0.4, 0.9] },
    cloud: [
      { pos: [1, 1, -2], weight: 1 },
      { pos: [1.1, 1, -2.2], weight: 0.5 },
    ],
  })

  layer.setDetection(norm)
  assert.equal(layer.hasEstimate(), true)
  assert.equal(layer.hasEllipsoid(), true)
  assert.equal(layer.hasCloud(), true)

  layer.clear()
  assert.equal(layer.hasEstimate(), false)
  assert.equal(layer.hasEllipsoid(), false)
  assert.equal(layer.hasCloud(), false)
  layer.dispose()
})

test('downsampleWaveform preserves original array and handles large or empty channels', () => {
  const large = Array.from({ length: 2000 }, (_, i) => Math.sin(i * 0.05))
  const down = downsampleWaveform(large, 256)
  assert.equal(down.length, 256)
  assert.equal(large.length, 2000)
  assert.deepEqual(downsampleWaveform([]), [])
})

test('postDetect handles backend unavailable and NOT_COMPUTABLE cleanly', async () => {
  const orig = globalThis.fetch
  try {
    globalThis.fetch = async () => {
      throw new TypeError('fetch failed')
    }
    await assert.rejects(
      () => postDetect(new FormData()),
      (err) => err.kind === 'BACKEND_UNAVAILABLE',
    )

    globalThis.fetch = async () =>
      new Response(JSON.stringify({ decision: 'NOT COMPUTABLE', reason: 'Insufficient aperture' }), {
        status: 422,
        headers: { 'content-type': 'application/json' },
      })
    await assert.rejects(
      () => postDetect(new FormData()),
      (err) => err.kind === 'NOT_COMPUTABLE',
    )
  } finally {
    globalThis.fetch = orig
  }
})

test('normalizeAcousticLocalizationResponse maps SURVIVOR CANDIDATE, cloud, uncertainty, and eligibility', () => {
  const res = normalizeAcousticLocalizationResponse({
    status: 'OK',
    decision: 'SURVIVOR CANDIDATE',
    reason_code: 'CANDIDATE_CONSISTENT',
    reason: 'Coherent TDOA evidence.',
    claim: 'Sound-producing source candidate for human review.',
    estimate: { x_m: 3.0, y_m: 2.0, z_m: 0.5, sigma_m: { x: 0.1, y: 0.1, z: 0.2 }, residual_rms_m: 0.01, residual_rms_s: 0.00001 },
    cloud: [{ x_m: 3.0, y_m: 2.0, z_m: 0.5, likelihood: 1.0 }],
    rules: { R1_residual: { passed: true }, R2_buried_inside_volume: { passed: true }, R3_leave_one_sensor_out: { passed: true } },
    tdoa: { valid_pairs: 10, total_pairs: 10 },
    route_target_eligibility: { eligible: true, reasons: [] },
  })
  assert.equal(res.decision, 'SURVIVOR CANDIDATE')
  assert.deepEqual(res.estimate.pos, [3.0, 2.0, 0.5])
  assert.deepEqual(res.estimate.ellipsoidAxes, [0.1, 0.1, 0.2])
  assert.equal(res.cloud.length, 1)
  assert.equal(res.routeTargetEligibility.eligible, true)
})

test('normalizeAcousticLocalizationResponse clears estimate/cloud on DECOY REJECTED, NO SOURCE, and MIRROR_AMBIGUITY', () => {
  for (const [decision, code] of [['DECOY REJECTED', 'RULES_FAILED'], ['NO SOURCE', 'NO_COHERENT_EVENT'], ['NOT COMPUTABLE', 'MIRROR_AMBIGUITY']]) {
    const res = normalizeAcousticLocalizationResponse({
      status: decision === 'NOT COMPUTABLE' ? 'NOT_COMPUTABLE' : 'OK',
      decision,
      reason_code: code,
      estimate: { x_m: 1, y_m: 1, z_m: 1 },
      cloud: [{ x_m: 1, y_m: 1, z_m: 1, likelihood: 1 }],
      route_target_eligibility: { eligible: false, reasons: ['not SURVIVOR CANDIDATE'] },
    })
    assert.equal(res.estimate, null)
    assert.equal(res.cloud.length, 0)
    assert.equal(res.reasonCode, code)
    assert.equal(res.routeTargetEligibility.eligible, false)
  }
})
