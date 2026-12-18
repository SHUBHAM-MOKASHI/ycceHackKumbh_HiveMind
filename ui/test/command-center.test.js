import test from 'node:test'
import assert from 'node:assert/strict'
import {
  CNN_MODEL_LIFECYCLE,
  CNN_PREDICTION_STATUS,
  normalizeCnnDefectResponse,
  validateDefectImageFile,
} from '../src/cnn.js'
import {
  ROUTE_DISPLAY_STATUS,
  calculateRescueLoads,
  mapRouteDisplayStatus,
} from '../src/routing.js'
import { ROUTE_STATUS_ENUM } from '../src/contracts.js'
import { buildOverviewMetrics } from '../src/panels/overview.js'

test('calculateRescueLoads computes entry and return masses and forces accurately', () => {
  const res = calculateRescueLoads({
    rescuerCount: 2,
    rescuerWeightKg: 80,
    equipmentWeightKg: 25,
    victimWeightKg: 75,
    stretcherWeightKg: 15,
  })
  assert.equal(res.valid, true)
  assert.equal(res.entryMassKg, 185)
  assert.equal(res.returnMassKg, 275)
  assert.ok(Math.abs(res.entryForceN - 185 * 9.81) < 0.05)
  assert.ok(Math.abs(res.returnForceN - 275 * 9.81) < 0.05)

  assert.equal(calculateRescueLoads({ rescuerCount: 0 }).valid, false)
  assert.equal(calculateRescueLoads({ victimWeightKg: -10 }).valid, false)
})

test('mapRouteDisplayStatus distinguishes all five safety/feasibility statuses', () => {
  assert.equal(
    mapRouteDisplayStatus({ status: ROUTE_STATUS_ENUM.OK, canRenderPath: true, minFos: 2.3 }),
    ROUTE_DISPLAY_STATUS.CANDIDATE_REVIEW,
  )
  assert.equal(
    mapRouteDisplayStatus({ status: ROUTE_STATUS_ENUM.OK, canRenderPath: true, minFos: 1.4 }),
    ROUTE_DISPLAY_STATUS.INSUFFICIENT_MARGIN,
  )
  assert.equal(
    mapRouteDisplayStatus({ status: ROUTE_STATUS_ENUM.NO_FEASIBLE_ROUTE, canRenderPath: false }),
    ROUTE_DISPLAY_STATUS.NO_FEASIBLE_ROUTE,
  )
  assert.equal(
    mapRouteDisplayStatus({ status: ROUTE_STATUS_ENUM.BREACH_REQUIRED, canRenderPath: false }),
    ROUTE_DISPLAY_STATUS.BREACH_REQUIRED,
  )
  assert.equal(mapRouteDisplayStatus(null), ROUTE_DISPLAY_STATUS.NOT_COMPUTABLE)
})

test('CNN defect readiness aligns with API_CONTRACT.md statuses and lifecycle', () => {
  assert.equal(validateDefectImageFile({ name: 'slab.jpg', size: 1024 }).valid, true)
  assert.equal(validateDefectImageFile({ name: 'slab.txt', size: 1024 }).valid, false)
  assert.equal(validateDefectImageFile({ name: 'empty.png', size: 0 }).valid, false)

  const okReal = normalizeCnnDefectResponse({
    model_version: 'defect-cnn-0.1.0',
    prediction_status: CNN_PREDICTION_STATUS.OK,
    status_reason: 'All classes outside uncertain bands',
    predicted_labels: ['crack'],
    class_decisions: { crack: 'DETECTED', spalling: 'NOT_DETECTED' },
    model_scores_uncalibrated: { crack: 0.88, spalling: 0.12 },
    thresholds: { crack: 0.5, spalling: 0.5 },
    uncertain_bands: { crack: [0.4, 0.6], spalling: [0.4, 0.6] },
    input_warnings: [],
    model_limitations: ['Visible surface observation only.'],
    execution_mode: { device: 'cpu', network: 'none' },
    data_provenance: { checkpoint_sha256: 'abc', dataset_name: 'verified-concrete', synthetic_smoke: false },
    structural_use: 'VISIBLE_OBSERVATION_ONLY',
  })
  assert.equal(okReal.valid, true)
  assert.equal(okReal.predictionStatus, CNN_PREDICTION_STATUS.OK)
  assert.equal(okReal.lifecycleState, CNN_MODEL_LIFECYCLE.REAL_WORLD_VALIDATED)
  assert.equal(okReal.slabBearingCapacity, 'NOT_COMPUTABLE')
  assert.equal(okReal.classes.length, 2)

  const uncalSmoke = normalizeCnnDefectResponse({
    model_version: 'defect-cnn-0.1.0',
    prediction_status: CNN_PREDICTION_STATUS.UNCALIBRATED,
    status_reason: 'No validation-tuned thresholds',
    predicted_labels: null,
    class_decisions: { crack: 'DETECTED' },
    model_scores_uncalibrated: { crack: 0.72 },
    thresholds: null,
    data_provenance: { synthetic_smoke: true, dataset_name: 'synthetic-smoke' },
  })
  assert.equal(uncalSmoke.isSyntheticSmoke, true)
  assert.equal(uncalSmoke.lifecycleState, CNN_MODEL_LIFECYCLE.SYNTHETIC_SMOKE_TRAINED)
  assert.equal(uncalSmoke.predictedLabels, null)
  assert.equal(uncalSmoke.classes[0].decision, null)

  const unknown = normalizeCnnDefectResponse({
    prediction_status: CNN_PREDICTION_STATUS.UNKNOWN,
    status_reason: 'Checkpoint missing',
  })
  assert.equal(unknown.lifecycleState, CNN_MODEL_LIFECYCLE.UNAVAILABLE)
  assert.match(unknown.statusHeadline, /Model unavailable/i)

  const uncertain = normalizeCnnDefectResponse({
    prediction_status: CNN_PREDICTION_STATUS.UNCERTAIN,
    status_reason: 'Score inside uncertain band',
  })
  assert.match(uncertain.statusHeadline, /Never interpret as no defect/i)

  const notComp = normalizeCnnDefectResponse({
    prediction_status: CNN_PREDICTION_STATUS.NOT_COMPUTABLE,
    status_reason: 'Corrupt image header',
  })
  assert.equal(notComp.statusHeadline, 'Corrupt image header')
})

test('buildOverviewMetrics never fabricates metrics when engines have not executed', () => {
  const cards = buildOverviewMetrics({ blockCount: 5 })
  const byLabel = Object.fromEntries(cards.map((c) => [c.label, c.value]))
  assert.equal(byLabel['Possible survivor candidates'], 'NOT EXECUTED')
  assert.equal(byLabel['Available sensors'], 'NOT COMPUTABLE')
  assert.equal(byLabel['Min modeled FoS'], 'NOT COMPUTABLE')
  assert.equal(byLabel['Last analysis'], 'NOT EXECUTED')
})
