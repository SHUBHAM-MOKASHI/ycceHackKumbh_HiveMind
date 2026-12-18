// Pure helpers for the Rescue Route Lab. No DOM access, so they can be unit-tested in Node.

/** Cumulative arc lengths along a polyline of [x, y, z] points. */
export function cumulativeLengths(points) {
  const out = [0]
  for (let i = 1; i < points.length; i++) {
    const a = points[i - 1]
    const b = points[i]
    out.push(out[i - 1] + Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]))
  }
  return out
}

/** Point at fraction t (0..1) of the total arc length. Returns null for an empty route. */
export function pointAlongRoute(points, t) {
  if (!points || points.length === 0) return null
  if (points.length === 1) return [...points[0]]
  const lengths = cumulativeLengths(points)
  const total = lengths[lengths.length - 1]
  if (total === 0) return [...points[0]]
  const target = Math.min(1, Math.max(0, t)) * total
  let i = 1
  while (i < lengths.length - 1 && lengths[i] < target) i++
  const seg = lengths[i] - lengths[i - 1]
  const f = seg === 0 ? 0 : (target - lengths[i - 1]) / seg
  const a = points[i - 1]
  const b = points[i]
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f]
}

/** Default search bounds: the object and region extent plus a margin (metres). */
export function extentOf(objects, regions, margin = 0.5) {
  const lo = [Infinity, Infinity, Infinity]
  const hi = [-Infinity, -Infinity, -Infinity]
  const add = (min, max) => {
    for (let i = 0; i < 3; i++) {
      lo[i] = Math.min(lo[i], min[i])
      hi[i] = Math.max(hi[i], max[i])
    }
  }
  for (const o of objects) {
    const h = o.dimensions.map((d) => d / 2)
    add(o.position.map((p, i) => p - h[i]), o.position.map((p, i) => p + h[i]))
  }
  for (const r of regions) add(r.min, r.max)
  if (!Number.isFinite(lo[0])) return null
  return { min: lo.map((v) => v - margin), max: hi.map((v) => v + margin) }
}

/**
 * Why a metric scientific computation must not run for this scene, or null when it may run.
 * Relative-only photographic geometry is refused here so the metric engines never see it as metric.
 * This mirrors the server's mode gates and adds the scale check the server does not perform.
 */
export function metricBlockReason({ mode, scaleStatus }) {
  if (mode === 'RELATIVE_VISUAL_RECONSTRUCTION') {
    return 'Analysis mode is relative visual reconstruction. Switch to an operator metric hypothesis or a synthetic benchmark.'
  }
  if (!scaleStatus || scaleStatus === 'RELATIVE_ONLY' || scaleStatus === 'INSUFFICIENT_INFORMATION') {
    return 'Scale is RELATIVE_ONLY: depth from a photograph is not metric. Record an operator scale reference, or use a synthetic benchmark. Not computable on relative geometry.'
  }
  return null
}

/** Client-side guard before calling the API. Mirrors the server gates for faster feedback. */
export function routeRequestProblems({ start, target, resolution, bounds, mode }) {
  const problems = []
  const vec = (v) => Array.isArray(v) && v.length === 3 && v.every((c) => Number.isFinite(c))
  if (!vec(start)) problems.push('Entry point needs three numbers (x, y, z in metres).')
  if (!vec(target)) problems.push('Target point needs three numbers (x, y, z in metres).')
  if (!(Number.isFinite(resolution) && resolution > 0 && resolution <= 2)) problems.push('Resolution must be between 0 and 2 m.')
  if (!bounds || !vec(bounds.min) || !vec(bounds.max) || bounds.min.some((v, i) => v >= bounds.max[i])) {
    problems.push('Search bounds need min < max on every axis.')
  }
  if (mode === 'RELATIVE_VISUAL_RECONSTRUCTION') {
    problems.push('Routing is disabled in relative visual mode. Choose an operator metric hypothesis or synthetic benchmark.')
  }
  return problems
}
