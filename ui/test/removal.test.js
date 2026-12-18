import test from 'node:test'
import assert from 'node:assert/strict'
import * as THREE from 'three'
import { createBlockSet } from '../src/blocks.js'
import { DEMO_BLOCKS } from '../src/demo-scene.js'
import { buildBlockInspectionModel } from '../src/panels/block.js'
import {
  REMOVAL_FADE_MS,
  createRemovalAnimator,
  lerpVec3,
  sampleRemovalFrames,
  slerpQuat,
  validateRemovalResponse,
} from '../src/removal.js'
import { postRemove, loadLocalFixture, checkNetworkIsolation } from '../src/api.js'
import { evaluateScenarioReadiness } from '../src/lab/view.js'

test('1-3. Block selection, inspection model, and missing structural metrics return NOT COMPUTABLE', () => {
  const scene = new THREE.Scene()
  const set = createBlockSet(scene, DEMO_BLOCKS)
  set.select('DEMO-K01')
  const selected = set.getSelectedBlock()
  assert.equal(selected.id, 'DEMO-K01')

  const model = buildBlockInspectionModel(selected)
  assert.equal(model.risk, 'RED')
  assert.equal(model.material, 'NOT COMPUTABLE')
  assert.equal(model.residualCapacity, 'NOT COMPUTABLE')
  assert.equal(model.margin, 'NOT COMPUTABLE')
  assert.equal(model.removalDisplacement, 'NOT COMPUTABLE')
  assert.equal(model.lambdaWithout, 'NOT COMPUTABLE')
  set.dispose()
})

test('4-6. validateRemovalResponse handles valid, invalid, and missing-frames responses', () => {
  const valid = validateRemovalResponse({
    removed_block_id: 'DEMO-K01',
    max_displacement_cm: 7.4,
    moved_blocks: ['DEMO-K02'],
    structural: { blocks: [{ id: 'DEMO-K02', risk: 'RED' }] },
    frames: [
      { t_s: 0.0, poses: { 'DEMO-K02': { pos: [0, -1.8, 0.5], quat: [0, 0, 0, 1] } } },
      { t_s: 0.5, poses: { 'DEMO-K02': { pos: [0, -1.8, 0.42], quat: [0, 0, 0.1, 0.995] } } },
    ],
  })
  assert.equal(valid.valid, true)
  assert.equal(valid.maxDisplacementCm, 7.4)
  assert.equal(valid.updatedRisks.get('DEMO-K02'), 'RED')
  assert.equal(valid.frames.length, 2)

  const invalid = validateRemovalResponse({ status: 'NOT_COMPUTABLE', reason: 'Solver failed' })
  assert.equal(invalid.valid, false)
  assert.match(invalid.error, /Solver failed/)

  const noFrames = validateRemovalResponse({
    removed_block_id: 'DEMO-K01',
    max_displacement_cm: 2.1,
    frames: [],
  })
  assert.equal(noFrames.valid, true)
  assert.equal(noFrames.frames.length, 0)
  assert.match(noFrames.frameWarning, /No animation frames/)
})

test('7-8. Position lerp and quaternion slerp interpolate accurately', () => {
  assert.deepEqual(lerpVec3([0, 0, 1], [2, 4, 3], 0.5), [1, 2, 2])

  const q0 = [0, 0, 0, 1]
  const q1 = [0, 0, Math.sin(Math.PI / 4), Math.cos(Math.PI / 4)]
  const mid = slerpQuat(q0, q1, 0.5)
  const expectedZ = Math.sin(Math.PI / 8)
  const expectedW = Math.cos(Math.PI / 8)
  assert.ok(Math.abs(mid[2] - expectedZ) < 1e-6)
  assert.ok(Math.abs(mid[3] - expectedW) < 1e-6)

  const frames = [
    { timeMs: 0, poses: new Map([['B1', { pos: [0, 0, 0], quat: q0 }]]) },
    { timeMs: 100, poses: new Map([['B1', { pos: [1, 0, 0], quat: q1 }]]) },
  ]
  const sampled = sampleRemovalFrames(frames, 50)
  assert.ok(Math.abs(sampled.poses.get('B1').pos[0] - 0.5) < 1e-6)
})

test('9, 11-12. Animator fades removed block over 300ms, replays, pauses/resumes, and resets', () => {
  let fakeNow = 0
  const queue = []
  const raf = (cb) => {
    queue.push(cb)
    return queue.length
  }
  const caf = () => {
    queue.length = 0
  }

  const fades = []
  const framedPoses = []
  let completed = false

  const animator = createRemovalAnimator({
    frames: [
      { timeMs: 0, poses: new Map([['DEMO-K02', { pos: [0, 0, 1], quat: [0, 0, 0, 1] }]]) },
      { timeMs: 200, poses: new Map([['DEMO-K02', { pos: [0, 0, 0], quat: [0, 0, 0, 1] }]]) },
    ],
    fadeMs: REMOVAL_FADE_MS,
    onFade: (a) => fades.push(a),
    onFrame: (p) => framedPoses.push(p.get('DEMO-K02').pos[2]),
    onComplete: () => {
      completed = true
    },
    raf,
    caf,
    now: () => fakeNow,
  })

  animator.start()
  assert.equal(animator.isRunning(), true)

  fakeNow = 150
  queue.shift()()
  assert.ok(Math.abs(fades.at(-1) - 0.5) < 1e-6)

  animator.pause()
  assert.equal(animator.isPaused(), true)
  animator.resume()
  assert.equal(animator.isPaused(), false)

  fakeNow = 500
  queue.shift()()
  assert.equal(completed, true)
  assert.equal(framedPoses.at(-1), 0)

  // Reset cancels any active animation cleanly
  animator.start()
  animator.cancel()
  assert.equal(animator.isRunning(), false)
})

test('10. Structural recolouring and resetAll restore original scene state', () => {
  const scene = new THREE.Scene()
  const set = createBlockSet(scene, DEMO_BLOCKS)
  set.setBlockOpacity('DEMO-K01', 0)
  assert.equal(set.visibleCount(), 4)

  set.applyPoses(new Map([['DEMO-K02', { pos: [9, 9, 9], quat: [0, 0, 0, 1] }]]))
  set.applyRisks(new Map([['DEMO-K02', 'RED']]))
  set.select('DEMO-K02')
  assert.equal(set.getSelectedBlock().risk, 'RED')

  set.resetAll()
  assert.equal(set.visibleCount(), 5)
  set.select('DEMO-K02')
  assert.equal(set.getSelectedBlock().risk, 'AMBER')
  set.dispose()
})

test('13-16. Removal API error handling, missing fixture, and mock-mode isolation', async () => {
  const origFetch = globalThis.fetch
  try {
    globalThis.fetch = async () => {
      throw new TypeError('connection refused')
    }
    await assert.rejects(
      () => postRemove({ scene_id: 'demo', block_id: 'DEMO-K01' }),
      (err) => err.kind === 'BACKEND_UNAVAILABLE',
    )

    globalThis.fetch = async () => new Response('Not Found', { status: 404 })
    const missingFix = await loadLocalFixture('/fixtures/removal.json')
    assert.equal(missingFix.available, false)

    let called = false
    globalThis.fetch = async () => {
      called = true
      return new Response('{}')
    }
    const net = await checkNetworkIsolation({ mockMode: true })
    assert.equal(called, false)
    assert.equal(net.mockSkipped, true)
  } finally {
    globalThis.fetch = origFetch
  }
})

test('17-18. Evaluation Lab TC-06 readiness & existing regression intact', () => {
  const r = evaluateScenarioReadiness({
    datasetAvailable: false,
    datasetValid: false,
    backendReachable: false,
    mockMode: false,
  })
  assert.equal(r.ready, false)
  assert.equal(r.statusLabel, 'PENDING PREREQUISITES')
})
