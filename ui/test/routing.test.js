import test from 'node:test'
import assert from 'node:assert/strict'
import * as THREE from 'three'
import {
  SEGMENT_RISK_LEVELS,
  TARGET_SOURCE_TYPES,
  buildRouteComparison,
  computeRouteBindingKey,
  normalizeRouteResponse,
  sampleRouteTraversal,
  validateEntryPoint,
  validateRouteTarget,
} from '../src/routing.js'
import { createRouteLayer } from '../src/route3d.js'
import { DECISION_ENUM, ROUTE_STATUS_ENUM } from '../src/contracts.js'
import { postRoute } from '../src/api.js'

test('1-2. Entry-point validation accepts valid coords and rejects invalid coords', () => {
  const ok = validateEntryPoint({ id: 'E-01', pos: [-3, -2, 1], clearance_m: 0.5 })
  assert.equal(ok.valid, true)
  assert.equal(ok.entry.id, 'E-01')

  assert.equal(validateEntryPoint(null).valid, false)
  assert.equal(validateEntryPoint({ id: 'E-BAD', pos: [1, NaN, 0] }).valid, false)
})

test('3-6. Target selection supports detected/manual targets and blocks decoys or NO SOURCE', () => {
  const validDet = validateRouteTarget({
    sourceType: TARGET_SOURCE_TYPES.DETECTED_SOURCE,
    detectionState: {
      decisionInfo: { decision: DECISION_ENUM.SURVIVOR_CANDIDATE },
      estimate: { pos: [1, 1, -2], ellipsoidAxes: [0.3, 0.3, 0.8] },
      provenance: 'LIVE',
    },
  })
  assert.equal(validDet.valid, true)

  const decoy = validateRouteTarget({
    sourceType: TARGET_SOURCE_TYPES.DETECTED_SOURCE,
    detectionState: {
      decisionInfo: { decision: DECISION_ENUM.DECOY_REJECTED },
      estimate: null,
    },
  })
  assert.equal(decoy.valid, false)
  assert.match(decoy.error, /rejected decoy/i)

  const noSrc = validateRouteTarget({
    sourceType: TARGET_SOURCE_TYPES.DETECTED_SOURCE,
    detectionState: { decisionInfo: { decision: DECISION_ENUM.NO_SOURCE }, estimate: null },
  })
  assert.equal(noSrc.valid, false)

  const manual = validateRouteTarget({
    sourceType: TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC,
    manualPos: [0.5, -0.5, -1.5],
  })
  assert.equal(manual.valid, true)
  assert.equal(manual.target.provenance, 'MANUAL_SYNTHETIC_TARGET')
})

test('7-10, 14-17, 22. normalizeRouteResponse handles valid, failed, empty, missing collision, and alternatives', () => {
  const valid = normalizeRouteResponse({
    status: ROUTE_STATUS_ENUM.OK,
    path: [
      [-3, -2, 1],
      [-1, -1, 0],
      [0.5, -0.5, -1.5],
    ],
    length_m: 4.85,
    min_clearance_m: 0.42,
    segments: [
      { risk: SEGMENT_RISK_LEVELS.LOWER },
      { risk: SEGMENT_RISK_LEVELS.UNKNOWN },
    ],
    alternatives: [
      {
        id: 'ALT-1',
        status: ROUTE_STATUS_ENUM.OK,
        path: [
          [-3, -2, 1],
          [0.5, -0.5, -1.5],
        ],
        length_m: 4.3,
        min_clearance_m: 0.31,
        collisions: 0,
      },
    ],
  })
  assert.equal(valid.valid, true)
  assert.equal(valid.canRenderPath, true)
  assert.equal(valid.candidates.length, 2)
  assert.equal(valid.candidates[0].collisions, null) // Never fabricates 0 collisions
  assert.equal(valid.candidates[1].collisions, 0)

  const breach = normalizeRouteResponse({
    status: ROUTE_STATUS_ENUM.BREACH_REQUIRED,
    reason: 'Disconnected void components',
  })
  assert.equal(breach.canRenderPath, false)

  const empty = normalizeRouteResponse({ status: ROUTE_STATUS_ENUM.OK, path: [] })
  assert.equal(empty.canRenderPath, false)

  const invalid = normalizeRouteResponse(null)
  assert.equal(invalid.valid, false)
})

test('11-13, 21. Route 3D layer renders waypoints, toggles visibility, previews traversal, and clears', () => {
  const scene = new THREE.Scene()
  const layer = createRouteLayer(scene)
  const norm = normalizeRouteResponse({
    status: ROUTE_STATUS_ENUM.OK,
    path: [
      [0, 0, 0],
      [2, 0, 0],
      [2, 2, 0],
    ],
  })
  layer.setCandidateRoute(norm.candidates[0], {
    entry: { id: 'E-1', pos: [0, 0, 0] },
    target: { pos: [2, 2, 0] },
  })
  assert.equal(layer.hasRoute(), true)
  assert.equal(layer.waypointCount(), 3)

  const mid = sampleRouteTraversal(norm.candidates[0].path, 0.5)
  assert.ok(Math.abs(mid[0] - 2) < 1e-6)
  assert.ok(Math.abs(mid[1] - 0) < 1e-6)

  layer.setPreviewProgress(0.5, true)
  layer.setVisible(false)
  layer.clear()
  assert.equal(layer.hasRoute(), false)
  layer.dispose()
})

test('18-19. Route binding key invalidates on scene/shoring change and compares before vs after', () => {
  const k1 = computeRouteBindingKey({
    sceneId: 's1',
    sceneRevision: 1,
    entryPos: [0, 0, 0],
    targetPos: [1, 1, -1],
    shoringRevision: 0,
  })
  const k2 = computeRouteBindingKey({
    sceneId: 's1',
    sceneRevision: 1,
    entryPos: [0, 0, 0],
    targetPos: [1, 1, -1],
    shoringRevision: 1,
  })
  assert.notEqual(k1, k2)

  const before = normalizeRouteResponse({
    status: ROUTE_STATUS_ENUM.OK,
    path: [[0, 0, 0], [1, 0, 0]],
    length_m: 1.0,
    min_clearance_m: 0.35,
  })
  const after = normalizeRouteResponse({
    status: ROUTE_STATUS_ENUM.OK,
    path: [[0, 0, 0], [1, 1, 0]],
    length_m: 1.41,
    min_clearance_m: 0.55,
  })
  const cmp = buildRouteComparison(before, after)
  assert.equal(cmp.clearanceBeforeM, 0.35)
  assert.equal(cmp.clearanceAfterM, 0.55)
})

test('25. postRoute handles backend unavailable cleanly', async () => {
  const orig = globalThis.fetch
  try {
    globalThis.fetch = async () => {
      throw new TypeError('connection refused')
    }
    await assert.rejects(
      () => postRoute({ scene_id: 'demo', entry: [0, 0, 0], target: [1, 1, -1] }),
      (err) => err.kind === 'BACKEND_UNAVAILABLE',
    )
  } finally {
    globalThis.fetch = orig
  }
})
