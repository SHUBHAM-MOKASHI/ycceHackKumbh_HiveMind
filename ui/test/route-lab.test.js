import test from 'node:test'
import assert from 'node:assert/strict'
import { cumulativeLengths, extentOf, pointAlongRoute, routeRequestProblems } from '../src/reconstruction/route-lab.js'

test('arc-length interpolation follows the actual polyline', () => {
  const pts = [[0, 0, 0], [3, 0, 0], [3, 4, 0]] // lengths 3 then 4, total 7
  assert.deepEqual(cumulativeLengths(pts), [0, 3, 7])
  const mid = pointAlongRoute(pts, 3 / 7)
  assert.ok(Math.abs(mid[0] - 3) < 1e-9 && Math.abs(mid[1]) < 1e-9)
  const end = pointAlongRoute(pts, 1)
  assert.deepEqual(end, [3, 4, 0])
  assert.deepEqual(pointAlongRoute(pts, 0), [0, 0, 0])
  assert.equal(pointAlongRoute([], 0.5), null)
})

test('clamps out-of-range playback fractions', () => {
  const pts = [[0, 0, 0], [10, 0, 0]]
  assert.deepEqual(pointAlongRoute(pts, -1), [0, 0, 0])
  assert.deepEqual(pointAlongRoute(pts, 5), [10, 0, 0])
})

test('extent covers oriented objects and regions with margin', () => {
  const ext = extentOf(
    [{ position: [1, 1, 1], dimensions: [2, 2, 2] }],
    [{ min: [-3, 0, 0], max: [0, 1, 1] }],
    0.5,
  )
  assert.deepEqual(ext.min, [-3.5, -0.5, -0.5])
  assert.deepEqual(ext.max, [2.5, 2.5, 2.5])
  assert.equal(extentOf([], []), null)
})

test('client guard reports every problem and blocks relative mode', () => {
  const problems = routeRequestProblems({
    start: [0, 0], target: [1, 1, 1], resolution: 0, bounds: { min: [0, 0, 0], max: [0, 1, 1] },
    mode: 'RELATIVE_VISUAL_RECONSTRUCTION',
  })
  assert.equal(problems.length, 4)
  assert.deepEqual(
    routeRequestProblems({ start: [0, 0, 0], target: [1, 1, 1], resolution: 0.1, bounds: { min: [0, 0, 0], max: [2, 2, 2] }, mode: 'SYNTHETIC_BENCHMARK' }),
    [],
  )
})
