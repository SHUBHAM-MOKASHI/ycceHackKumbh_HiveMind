// Playback over the actual frames returned by the Rapier removal run. No motion is invented:
// between two recorded frames, positions are linearly interpolated and orientations normalised-linearly
// interpolated (nlerp) purely for display. Objects that exist only in the settled frame are visible at that
// frame only, because the removal is applied immediately after settling.

export function createPlayback(frames) {
  if (!Array.isArray(frames) || frames.length < 2) throw new Error('Playback needs at least two recorded frames.')
  for (let i = 1; i < frames.length; i++) {
    if (!(frames[i].t_s > frames[i - 1].t_s)) throw new Error('Frame times must be strictly increasing.')
  }
  const duration = frames[frames.length - 1].t_s
  const idsOf = (f) => Object.keys(f.poses)

  function poseSetAt(t) {
    const tt = Math.min(Math.max(t, 0), duration)
    let i = 0
    while (i < frames.length - 2 && frames[i + 1].t_s <= tt) i++
    const a = frames[i]
    const b = frames[i + 1]
    const alpha = (tt - a.t_s) / (b.t_s - a.t_s)
    const out = {}
    for (const id of idsOf(a)) {
      const pa = a.poses[id]
      const pb = b.poses[id]
      if (!pb) {
        // Present in the settled frame only: the removal happened at the start of the removal phase.
        if (alpha === 0) out[id] = { ...pa, visible: true }
        continue
      }
      out[id] = {
        position: pa.position.map((v, k) => v + (pb.position[k] - v) * alpha),
        quat: nlerp(pa.quat, pb.quat, alpha),
        visible: true,
      }
    }
    return out
  }

  return { frames, duration, poseSetAt, frameCount: frames.length }
}

export function nlerp(qa, qb, t) {
  let dot = qa[0] * qb[0] + qa[1] * qb[1] + qa[2] * qb[2] + qa[3] * qb[3]
  const sign = dot < 0 ? -1 : 1
  const q = [0, 1, 2, 3].map((k) => qa[k] + (sign * qb[k] - qa[k]) * t)
  const n = Math.hypot(...q) || 1
  return q.map((v) => v / n)
}

/**
 * Transport controller. tick(dtMs) advances while playing. All state changes go through this object,
 * so the UI only reflects it. Speeds are multipliers of real simulation time.
 */
export function createPlaybackController(playback, { onUpdate = () => {}, speed = 1 } = {}) {
  let t = 0
  let playing = false
  let rate = speed
  const emit = () => onUpdate({ t, playing, speed: rate, poses: playback.poseSetAt(t), progress: t / playback.duration })
  emit()
  return {
    get state() {
      return { t, playing, speed: rate, progress: t / playback.duration }
    },
    play() {
      if (t >= playback.duration) t = 0
      playing = true
      emit()
    },
    pause() {
      playing = false
      emit()
    },
    toggle() {
      return playing ? this.pause() : this.play()
    },
    replay() {
      t = 0
      playing = true
      emit()
    },
    scrub(fraction) {
      t = Math.min(Math.max(fraction, 0), 1) * playback.duration
      emit()
    },
    setSpeed(s) {
      if (!(s > 0 && s <= 4)) throw new Error('Speed must be in (0, 4].')
      rate = s
      emit()
    },
    reset() {
      t = 0
      playing = false
      emit()
    },
    tick(dtMs) {
      if (!playing) return
      t += (dtMs / 1000) * rate
      if (t >= playback.duration) {
        t = playback.duration
        playing = false
      }
      emit()
    },
  }
}
