// Keystone removal validation, frame interpolation, and animation controller.
// Pure math/validation functions are decoupled from Three.js/DOM so they can be
// unit-tested directly in Node. Three.js only renders the returned poses.

import { isValidCoord3 } from './contracts.js'

export const REMOVAL_FADE_MS = 300
export const DEFAULT_FRAME_STEP_MS = 1000 / 30

const VALID_RISKS = new Set(['RED', 'AMBER', 'GREEN', 'UNKNOWN'])

export function isValidQuat4(value) {
  return (
    Array.isArray(value) &&
    value.length === 4 &&
    value.every((n) => typeof n === 'number' && Number.isFinite(n))
  )
}

export function lerpVec3(a, b, alpha) {
  const t = Math.max(0, Math.min(1, alpha))
  return [
    a[0] + (b[0] - a[0]) * t,
    a[1] + (b[1] - a[1]) * t,
    a[2] + (b[2] - a[2]) * t,
  ]
}

/**
 * Shortest-path unit quaternion spherical linear interpolation (x, y, z, w).
 */
export function slerpQuat(qa, qb, alpha) {
  const t = Math.max(0, Math.min(1, alpha))
  let [ax, ay, az, aw] = qa
  let [bx, by, bz, bw] = qb

  let dot = ax * bx + ay * by + az * bz + aw * bw
  if (dot < 0) {
    dot = -dot
    bx = -bx
    by = -by
    bz = -bz
    bw = -bw
  }

  if (dot > 0.9995) {
    const x = ax + (bx - ax) * t
    const y = ay + (by - ay) * t
    const z = az + (bz - az) * t
    const w = aw + (bw - aw) * t
    const len = Math.hypot(x, y, z, w) || 1
    return [x / len, y / len, z / len, w / len]
  }

  const theta0 = Math.acos(Math.min(1, Math.max(-1, dot)))
  const theta = theta0 * t
  const sinTheta = Math.sin(theta)
  const sinTheta0 = Math.sin(theta0) || 1

  const s0 = Math.cos(theta) - (dot * sinTheta) / sinTheta0
  const s1 = sinTheta / sinTheta0
  return [
    s0 * ax + s1 * bx,
    s0 * ay + s1 * by,
    s0 * az + s1 * bz,
    s0 * aw + s1 * bw,
  ]
}

function normalizeFramePoses(rawFrame) {
  const poses = new Map()
  if (!rawFrame || typeof rawFrame !== 'object') return poses

  // Support either { poses: { [id]: { pos, quat } } } or { blocks: [{ id, pos, quat }] }
  if (rawFrame.poses && typeof rawFrame.poses === 'object' && !Array.isArray(rawFrame.poses)) {
    for (const [id, pose] of Object.entries(rawFrame.poses)) {
      if (pose && isValidCoord3(pose.pos) && isValidQuat4(pose.quat)) {
        poses.set(id, { pos: [...pose.pos], quat: [...pose.quat] })
      }
    }
  } else if (Array.isArray(rawFrame.blocks)) {
    for (const b of rawFrame.blocks) {
      if (b && typeof b.id === 'string' && isValidCoord3(b.pos) && isValidQuat4(b.quat)) {
        poses.set(b.id, { pos: [...b.pos], quat: [...b.quat] })
      }
    }
  }

  return poses
}

/**
 * Validates a POST /api/remove or fixtures/removal.json payload.
 * Returns { valid, error, frameWarning, removedBlockId, maxDisplacementCm, movedBlocks, updatedRisks, frames, warnings, provenance }.
 */
export function validateRemovalResponse(payload, fallbackRemovedBlockId = null) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return { valid: false, error: 'Invalid removal response: expected JSON object.' }
  }

  if (payload.status === 'NOT_COMPUTABLE') {
    return {
      valid: false,
      error: payload.reason || 'Removal simulation returned NOT_COMPUTABLE.',
    }
  }

  const maxDisp = payload.max_displacement_cm
  if (maxDisp !== undefined && maxDisp !== null && (typeof maxDisp !== 'number' || !Number.isFinite(maxDisp) || maxDisp < 0)) {
    return { valid: false, error: 'Invalid removal response: max_displacement_cm must be a non-negative number.' }
  }

  const removedBlockId =
    typeof payload.removed_block_id === 'string' && payload.removed_block_id.length > 0
      ? payload.removed_block_id
      : fallbackRemovedBlockId

  if (!removedBlockId) {
    return { valid: false, error: 'Invalid removal response: missing removed_block_id.' }
  }

  const updatedRisks = new Map()
  const structBlocks = payload.structural?.blocks || payload.blocks || []
  if (Array.isArray(structBlocks)) {
    for (const b of structBlocks) {
      if (b && typeof b.id === 'string' && VALID_RISKS.has(b.risk)) {
        updatedRisks.set(b.id, b.risk)
      }
    }
  }

  const rawFrames = payload.frames
  const frames = []
  let frameWarning = null

  if (!Array.isArray(rawFrames) || rawFrames.length === 0) {
    frameWarning = 'No animation frames returned; structural classifications applied without collapse motion.'
  } else {
    let malformedCount = 0
    for (let i = 0; i < rawFrames.length; i++) {
      const f = rawFrames[i]
      const poses = normalizeFramePoses(f)
      if (poses.size === 0) {
        malformedCount += 1
        continue
      }
      const rawTimeSec =
        typeof f.t_s === 'number' && Number.isFinite(f.t_s)
          ? f.t_s
          : typeof f.time_s === 'number' && Number.isFinite(f.time_s)
            ? f.time_s
            : typeof f.t === 'number' && Number.isFinite(f.t)
              ? f.t
              : null

      const timeMs =
        typeof f.t_ms === 'number' && Number.isFinite(f.t_ms)
          ? Math.max(0, f.t_ms)
          : rawTimeSec !== null
            ? Math.max(0, rawTimeSec * 1000)
            : i * DEFAULT_FRAME_STEP_MS

      frames.push({ timeMs, poses })
    }
    frames.sort((a, b) => a.timeMs - b.timeMs)
    if (frames.length === 0) {
      frameWarning = 'Returned animation frames were malformed or empty; collapse motion skipped.'
    } else if (malformedCount > 0) {
      frameWarning = `${malformedCount} malformed animation frame(s) skipped.`
    }
  }

  const movedSet = new Set()
  if (Array.isArray(payload.moved_blocks)) {
    for (const id of payload.moved_blocks) {
      if (typeof id === 'string' && id.length > 0) movedSet.add(id)
    }
  } else {
    for (const f of frames) {
      for (const id of f.poses.keys()) {
        if (id !== removedBlockId) movedSet.add(id)
      }
    }
  }

  const warnings = Array.isArray(payload.warnings)
    ? payload.warnings.filter((w) => typeof w === 'string')
    : []

  return {
    valid: true,
    error: null,
    frameWarning,
    removedBlockId,
    maxDisplacementCm: maxDisp ?? null,
    movedBlocks: [...movedSet],
    updatedRisks,
    frames,
    warnings,
    provenance: payload.provenance?.tag || payload.provenance || 'LIVE',
  }
}

/**
 * Samples interpolated block poses at `elapsedMs` from validated `frames`.
 */
export function sampleRemovalFrames(frames, elapsedMs) {
  if (!Array.isArray(frames) || frames.length === 0) {
    return { done: true, poses: new Map() }
  }

  const first = frames[0]
  const last = frames[frames.length - 1]
  if (elapsedMs <= first.timeMs) {
    return { done: frames.length === 1, poses: new Map(first.poses) }
  }
  if (elapsedMs >= last.timeMs) {
    return { done: true, poses: new Map(last.poses) }
  }

  let idx = 0
  while (idx < frames.length - 1 && frames[idx + 1].timeMs < elapsedMs) {
    idx += 1
  }
  const f0 = frames[idx]
  const f1 = frames[idx + 1]
  const span = f1.timeMs - f0.timeMs
  const alpha = span > 0 ? (elapsedMs - f0.timeMs) / span : 1

  const poses = new Map()
  for (const [id, p0] of f0.poses.entries()) {
    const p1 = f1.poses.get(id)
    if (!p1) {
      poses.set(id, p0)
    } else {
      poses.set(id, {
        pos: lerpVec3(p0.pos, p1.pos, alpha),
        quat: slerpQuat(p0.quat, p1.quat, alpha),
      })
    }
  }
  for (const [id, p1] of f1.poses.entries()) {
    if (!poses.has(id)) poses.set(id, p1)
  }

  return { done: false, poses }
}

/**
 * Drives the 300 ms removed-block fade followed by frame-interpolated collapse playback
 * using requestAnimationFrame. Prevents overlapping animations and supports pause/resume/cancel.
 */
export function createRemovalAnimator({
  frames,
  fadeMs = REMOVAL_FADE_MS,
  onFade,
  onFrame,
  onComplete,
  raf = globalThis.requestAnimationFrame,
  caf = globalThis.cancelAnimationFrame,
  now = () => performance.now(),
}) {
  let rafId = 0
  let running = false
  let paused = false
  let elapsedBeforePauseMs = 0
  let segmentStartMs = 0

  const totalFramesMs = frames.length > 0 ? frames[frames.length - 1].timeMs : 0
  const totalDurationMs = fadeMs + totalFramesMs

  function step() {
    if (!running || paused) return
    const elapsed = elapsedBeforePauseMs + (now() - segmentStartMs)

    if (elapsed < fadeMs) {
      const fadeAlpha = 1 - Math.max(0, Math.min(1, elapsed / fadeMs))
      if (onFade) onFade(fadeAlpha)
    } else {
      if (onFade) onFade(0)
      if (frames.length > 0) {
        const { poses } = sampleRemovalFrames(frames, elapsed - fadeMs)
        if (onFrame) onFrame(poses)
      }
    }

    if (elapsed >= totalDurationMs) {
      running = false
      paused = false
      rafId = 0
      if (onFade) onFade(0)
      if (frames.length > 0 && onFrame) {
        onFrame(sampleRemovalFrames(frames, totalFramesMs).poses)
      }
      if (onComplete) onComplete()
      return
    }

    rafId = raf(step)
  }

  return {
    start() {
      if (rafId) caf(rafId)
      running = true
      paused = false
      elapsedBeforePauseMs = 0
      segmentStartMs = now()
      rafId = raf(step)
    },
    pause() {
      if (!running || paused) return
      paused = true
      elapsedBeforePauseMs += now() - segmentStartMs
      if (rafId) {
        caf(rafId)
        rafId = 0
      }
    },
    resume() {
      if (!running || !paused) return
      paused = false
      segmentStartMs = now()
      rafId = raf(step)
    },
    cancel() {
      running = false
      paused = false
      elapsedBeforePauseMs = 0
      if (rafId) {
        caf(rafId)
        rafId = 0
      }
    },
    isRunning: () => running,
    isPaused: () => paused,
  }
}
