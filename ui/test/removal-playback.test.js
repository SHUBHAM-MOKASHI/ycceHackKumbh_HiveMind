import test from 'node:test'
import assert from 'node:assert/strict'
import { createPlayback, createPlaybackController, nlerp } from '../src/reconstruction/removal-playback.js'

const frames = [
  { t_s: 0, poses: { SLAB: { position: [0, 0, 1], quat: [0, 0, 0, 1] }, PIER: { position: [0, 0, 0.5], quat: [0, 0, 0, 1] } } },
  // PIER is removed after the settled frame, so it is absent from every later frame (as in the Rapier run).
  { t_s: 1, poses: { SLAB: { position: [0, 0, 0.5], quat: [0, 0, 0, 1] } } },
  { t_s: 2, poses: { SLAB: { position: [0, 0, 0.2], quat: [0, 0, 0, 1] } } },
]

test('interpolates between recorded frames only, and reports the actual endpoints', () => {
  const p = createPlayback(frames)
  assert.equal(p.duration, 2)
  assert.deepEqual(p.poseSetAt(0).SLAB.position, [0, 0, 1])
  assert.deepEqual(p.poseSetAt(2).SLAB.position, [0, 0, 0.2])
})

test('a removed body is visible only at the settled frame, never during the removal phase', () => {
  const p = createPlayback(frames)
  assert.ok(p.poseSetAt(0).PIER) // settled frame
  assert.equal(p.poseSetAt(0.5).PIER, undefined)
  assert.equal(p.poseSetAt(1.5).PIER, undefined)
})

test('interpolation between frames keeps the slab on its recorded path', () => {
  const p = createPlayback(frames)
  assert.ok(Math.abs(p.poseSetAt(0.5).SLAB.position[2] - 0.75) < 1e-12)
})

test('rejects non-increasing frame times and too few frames', () => {
  assert.throws(() => createPlayback([frames[0]]))
  assert.throws(() => createPlayback([frames[1], frames[0]]))
})

test('nlerp keeps a unit quaternion', () => {
  const q = nlerp([0, 0, 0, 1], [0, 0, Math.SQRT1_2, Math.SQRT1_2], 0.37)
  assert.ok(Math.abs(Math.hypot(...q) - 1) < 1e-12)
})

test('controller plays, pauses, scrubs, replays and clamps at the end', () => {
  const p = createPlayback(frames)
  const seen = []
  const c = createPlaybackController(p, { onUpdate: (s) => seen.push(s) })
  c.play()
  c.tick(500) // 0.5 s at 1x
  assert.ok(Math.abs(c.state.t - 0.5) < 1e-12)
  c.pause()
  c.tick(5000)
  assert.ok(Math.abs(c.state.t - 0.5) < 1e-12) // paused does not advance
  c.scrub(1)
  assert.equal(c.state.t, 2)
  c.play()
  assert.equal(c.state.t, 0) // playing from the end restarts
  c.tick(10000)
  assert.equal(c.state.t, 2)
  assert.equal(c.state.playing, false)
  c.replay()
  assert.equal(c.state.playing, true)
  assert.equal(c.state.t, 0)
  assert.ok(seen.length > 5)
})

test('speed multiplies playback rate and invalid speed is refused', () => {
  const p = createPlayback(frames)
  const c = createPlaybackController(p)
  c.setSpeed(2)
  c.play()
  c.tick(500)
  assert.ok(Math.abs(c.state.t - 1) < 1e-12)
  assert.throws(() => c.setSpeed(0))
  assert.throws(() => c.setSpeed(9))
})
