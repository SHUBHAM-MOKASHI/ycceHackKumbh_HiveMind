// Converts Part B backend scene / voids payloads into the console's block and entry formats.
// Pure functions (no DOM, no Three.js) so they can be unit tested with node --test.
//
// Backend scenes are SIMULATION-DERIVED: generated synthetically and settled in PyBullet.
// They are never presented as surveyed or sensor-derived geometry.

import { isValidCoord3 } from './contracts.js'

export const BACKEND_SCENE_PROVENANCE = 'SIMULATION-DERIVED'
const RISKS = new Set(['RED', 'AMBER', 'GREEN', 'UNKNOWN'])

function isQuat(q) {
  return Array.isArray(q) && q.length === 4 && q.every((n) => typeof n === 'number' && Number.isFinite(n))
}

/**
 * Validates GET /api/scenes/{id} (or POST /api/scenes/generate) and returns renderable blocks.
 * Rejects the whole scene on any malformed block rather than drawing a partial scene.
 */
export function sceneFromPayload(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return { valid: false, error: 'Invalid scene response: expected JSON object.', blocks: [] }
  }
  if (typeof payload.scene_id !== 'string' || !payload.scene_id) {
    return { valid: false, error: 'Scene response has no scene_id.', blocks: [] }
  }
  if (!Array.isArray(payload.blocks) || payload.blocks.length === 0) {
    return { valid: false, error: `Scene ${payload.scene_id} has no blocks.`, blocks: [] }
  }
  const blocks = []
  const seen = new Set()
  for (const b of payload.blocks) {
    if (!b || typeof b.id !== 'string' || !b.id) return { valid: false, error: 'Scene block without id.', blocks: [] }
    if (seen.has(b.id)) return { valid: false, error: `Duplicate block id ${b.id}.`, blocks: [] }
    if (!isValidCoord3(b.dims) || b.dims.some((d) => d <= 0)) {
      return { valid: false, error: `Block ${b.id}: dims must be three positive numbers.`, blocks: [] }
    }
    if (!isValidCoord3(b.pos)) return { valid: false, error: `Block ${b.id}: invalid pos.`, blocks: [] }
    if (!isQuat(b.quat)) return { valid: false, error: `Block ${b.id}: invalid quat [x, y, z, w].`, blocks: [] }
    seen.add(b.id)
    blocks.push({
      id: b.id,
      dims: [...b.dims],
      pos: [...b.pos],
      quat: [...b.quat],
      risk: RISKS.has(b.risk) ? b.risk : 'UNKNOWN',
      role: typeof b.role === 'string' ? b.role : null,
      fixed: Boolean(b.fixed),
      massKg: typeof b.mass_kg === 'number' ? b.mass_kg : null,
    })
  }
  const settle = payload.settle?.status ?? 'UNKNOWN'
  const kind = payload.collapse_type ? payload.collapse_type.replace('_', '-') : 'generated'
  return {
    valid: true,
    error: null,
    sceneId: payload.scene_id,
    blocks,
    settleStatus: settle,
    label:
      payload.source === 'imported'
        ? `IMPORTED · ${payload.scene_id}, parts approximated by boxes (settle ${settle})`
        : `${BACKEND_SCENE_PROVENANCE} · synthetic ${kind} scene ${payload.scene_id} (settle ${settle})`,
    warnings: settle === 'CONVERGED' ? [] : [`Scene settle status is ${settle}; results may be unreliable.`],
  }
}

/** Openings from POST /api/scenes/{id}/extract-voids as route-panel entry holes. */
export function entryHolesFromVoids(voids) {
  if (!voids || !Array.isArray(voids.openings)) return []
  return voids.openings
    .filter((o) => o && typeof o.id === 'string' && isValidCoord3(o.approach_point))
    .map((o) => ({
      id: o.id,
      pos: [...o.approach_point],
      dims: isValidCoord3([o.width_m, o.height_m, 0]) ? [o.width_m, o.height_m, 0] : null,
      clearance_m:
        typeof o.max_inscribed_radius_conservative_m === 'number' ? o.max_inscribed_radius_conservative_m : null,
      status: o.status ?? 'UNKNOWN',
      cavity: o.cavity ?? null,
      enterable: typeof o.enterable === 'boolean' ? o.enterable : null,
      crawlDepthM: typeof o.reachable_depth_m === 'number' ? o.reachable_depth_m : null,
      warnings: o.status === 'PASSABLE' ? [] : [`Opening status ${o.status ?? 'UNKNOWN'}`],
    }))
}

/**
 * Suggests a route entry and a SYNTHETIC target in the same cavity: the PASSABLE, enterable opening
 * with the deepest reachable crawl; target at crawl height under that cavity's centroid.
 * Returns null when no opening is enterable for the rescuer radius used by the backend.
 */
export function suggestEntryAndTarget(voids, crawlHeightM = 0.5) {
  const holes = entryHolesFromVoids(voids).filter((h) => h.status === 'PASSABLE' && h.enterable !== false)
  if (!holes.length) return null
  const best = holes.sort((a, b) => (b.crawlDepthM ?? 0) - (a.crawlDepthM ?? 0))[0]
  const cav = (voids.cavities || []).find((c) => c.id === best.cavity)
  if (!cav || !isValidCoord3(cav.centroid) || !Array.isArray(cav.bbox) || !isValidCoord3(cav.bbox[0])) return null
  const round = (n) => Math.round(n * 100) / 100
  return {
    entryId: best.id,
    cavityId: cav.id,
    crawlDepthM: best.crawlDepthM,
    target: [round(cav.centroid[0]), round(cav.centroid[1]), round(cav.bbox[0][2] + crawlHeightM)],
  }
}

/**
 * A synthetic evaluation target at crawl height in the largest cavity. Always labelled synthetic;
 * it is a placeholder until Part A supplies a detection.
 */
export function syntheticTargetFromVoids(voids, crawlHeightM = 0.5) {
  const cavities = Array.isArray(voids?.cavities) ? voids.cavities : []
  const best = cavities
    .filter((c) => isValidCoord3(c?.centroid) && Array.isArray(c?.bbox) && isValidCoord3(c.bbox[0]))
    .sort((a, b) => (b.volume_m3 ?? 0) - (a.volume_m3 ?? 0))[0]
  if (!best) return null
  const round = (n) => Math.round(n * 100) / 100
  return [round(best.centroid[0]), round(best.centroid[1]), round(best.bbox[0][2] + crawlHeightM)]
}

/** Maps the console's target source to the backend destination contract source. */
export function backendTargetSource(sourceType) {
  return { DETECTED_SOURCE: 'PART_A', MANUAL_SYNTHETIC: 'SYNTHETIC', BACKEND_TARGET: 'MANUAL' }[sourceType] ?? 'MANUAL'
}

export function riskCounts(blocks) {
  const counts = { RED: 0, AMBER: 0, GREEN: 0, UNKNOWN: 0 }
  for (const b of blocks || []) counts[RISKS.has(b.risk ?? b.demoRisk) ? (b.risk ?? b.demoRisk) : 'UNKNOWN'] += 1
  return counts
}

/** Keystone report rows -> {blockId: risk}. Only rows with a known risk are applied. */
export function riskMapFromKeystones(report) {
  const map = {}
  for (const r of report?.blocks || []) {
    if (typeof r?.removed_block_id === 'string' && RISKS.has(r.risk)) map[r.removed_block_id] = r.risk
  }
  return map
}
