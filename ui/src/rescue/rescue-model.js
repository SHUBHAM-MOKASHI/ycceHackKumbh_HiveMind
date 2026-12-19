// Rescue Mode decision rules. Pure functions only (no DOM, no fetch), so every rule that decides what a
// rescuer sees is unit-tested in Node. Inputs are backend responses; nothing here invents a number.

export const DEFAULT_RESCUE_LOAD_KG = 200
export const GRAVITY_M_S2 = 9.81 // matches the backend equilibrium engine (GRAVITY_M_S2)
export const MAX_RESCUE_LOAD_KG = 10000 // input sanity bound only, not a structural limit

export const PROVENANCE = Object.freeze({
  SYNTHETIC: 'SYNTHETIC BENCHMARK',
  PHOTO: 'PHOTO-DERIVED · RELATIVE · NOT METRIC',
  OPERATOR: 'OPERATOR-ESTIMATED HYPOTHESIS',
  MEASURED: 'MEASURED SITE DATA',
})

export const NOT_COMPUTABLE = 'NOT COMPUTABLE'
export const NOT_ASSESSED = 'NOT ASSESSED'

export const ROUTE_CAPTION =
  'Candidate Rescue Route. Geometric path only: not certified safe. Field verification required before any entry.'

/** Validates the proposed rescue load typed by the operator. */
export function validateRescueLoad(raw) {
  const text = String(raw ?? '').trim()
  if (text === '') return { ok: false, kg: null, message: 'Enter the proposed rescue load in kg.' }
  const kg = Number(text)
  if (!Number.isFinite(kg)) return { ok: false, kg: null, message: 'The rescue load must be a number.' }
  if (kg <= 0) return { ok: false, kg: null, message: 'The rescue load must be greater than 0 kg.' }
  if (kg > MAX_RESCUE_LOAD_KG) {
    return { ok: false, kg: null, message: `The rescue load is above the ${MAX_RESCUE_LOAD_KG} kg input limit.` }
  }
  return { ok: true, kg, message: '' }
}

const notComputable = (reason, extra = {}) => ({ state: NOT_COMPUTABLE, reason, additional_kg: null, limiting_kg: null, lambda: null, ...extra })

/**
 * Modelled additional capacity for the proposed rescue load.
 *
 * Only reported when the rigid-block load assessment is OK, the entry configuration is bounded, and the
 * operator (or a synthetic benchmark) declared contact compressive limits. Without a declared limit the
 * model is unbounded and no capacity is shown. The result is a modelled rigid-block value, never a
 * material, slab or bearing capacity.
 */
export function deriveCapacity({ response, proposedKg }) {
  if (!response) return notComputable('No load assessment has been run for this scene.')
  if (response.status !== 'OK') {
    return notComputable(response.reason || `Load assessment status: ${response.status}.`, { missing: response.missing_inputs ?? {} })
  }
  const entry = response.entry
  if (!entry || entry.status !== 'OK') {
    return notComputable(entry?.reason || entry?.solver?.message || 'The modelled multiplier is not bounded.')
  }
  if (!entry.bearing_capacity?.compressive_strength_declared) {
    return notComputable('No support compressive strength was declared, so the modelled limit is unbounded. No capacity is reported.')
  }
  const configuredKg = (entry.configuration_loads ?? []).reduce((sum, ld) => sum + Number(ld.mass_kg || 0), 0)
  if (Math.abs(configuredKg - proposedKg) > 0.5) {
    return { ...notComputable(`The assessment was run for ${round1(configuredKg)} kg. Recalculate for the current ${round1(proposedKg)} kg load.`), state: 'STALE' }
  }
  const lambda = Number(entry.multiplier)
  if (!Number.isFinite(lambda) || lambda <= 0) return notComputable('The modelled multiplier is not a positive number.')
  const limitingKg = lambda * proposedKg
  return {
    state: 'COMPUTED',
    reason: 'Rigid-block model with declared contact compressive limits. Not a material, slab or bearing capacity.',
    lambda,
    limiting_kg: limitingKg,
    additional_kg: Math.max(0, limitingKg - proposedKg),
    below_proposed: lambda < 1,
    limiting_mode: entry.limiting_mode ?? null,
    missing: [],
  }
}

export const PHOTO_CAPACITY_REASON =
  'Single-photo geometry is relative, not metric. A capacity needs a measured scale, confirmed blocks and declared support strength.'

/** Capacity for the active site source. A photo-only site never gets a capacity value. */
export function capacityForSource({ source, response, proposedKg }) {
  // Photo-only geometry has no metric scale. An operator hypothesis or synthetic benchmark may be computed,
  // and the caller labels which one it is.
  if (source !== 'SYNTHETIC' && source !== 'HYPOTHESIS') return notComputable(PHOTO_CAPACITY_REASON)
  return deriveCapacity({ response, proposedKg })
}

/**
 * Block risk colours for the dashboard. Red = object appears in the limiting constraint set of the modelled
 * entry configuration. Green = object is in a solved model but not in that set ("lower modelled risk" only
 * within this model). Gray = not assessed. Amber is used by the caller for objects with an operator caution
 * note and is never produced by a computed result here.
 */
export function classifyBlocks({ objects = [], response, capacity }) {
  const out = new Map()
  const solved = capacity?.state === 'COMPUTED'
  const limiting = new Set()
  if (solved) {
    for (const constraint of response.entry.active_constraints ?? []) {
      for (const token of String(constraint).split(/[\[\]|#\s,()]+/)) limiting.add(token)
    }
  }
  for (const obj of objects) {
    if (!solved) {
      out.set(obj.id, { state: 'GRAY', label: 'Not assessed', reason: capacity?.reason ?? 'No modelled result.' })
    } else if (limiting.has(obj.id)) {
      out.set(obj.id, { state: 'RED', label: 'Critical (modelled)', reason: 'Appears in the limiting constraint set of the modelled entry configuration.' })
    } else {
      out.set(obj.id, { state: 'GREEN', label: 'Lower modelled risk', reason: 'Not in the limiting constraint set of this model only. Not a safety statement.' })
    }
  }
  return out
}

/** Summarises a route response into what the dashboard may say about it. */
export function routeSummary(response) {
  if (!response) return { state: NOT_ASSESSED, title: 'Candidate Rescue Route', text: 'No route has been computed for this scene.' }
  if (response.status === 'GEOMETRIC_CANDIDATE' && response.candidates?.length) {
    const best = response.candidates[0]
    return {
      state: 'CANDIDATE',
      title: 'Candidate Rescue Route',
      text: ROUTE_CAPTION,
      length_m: best.length_m,
      min_clearance_m: best.min_clearance_m,
      waypoints: best.waypoints_m ?? [],
      count: response.candidates.length,
    }
  }
  return {
    state: NOT_COMPUTABLE,
    title: 'Candidate Rescue Route',
    text: response.reason || `No route: ${response.status}.`,
    waypoints: [],
  }
}

/** Plain-language missing-information indicators shown on the dashboard. Every item is a real gap. */
export function missingInformation({ source, hasDeclaredLimits, hasAcoustic, hasOperatorSupports, hasConfirmedBlocks, cnnAvailable }) {
  const items = []
  if (source === 'PHOTO') {
    items.push('Scale: no measured reference. Photo distances are relative, so no metric result is shown.')
    items.push('Blocks: none confirmed by an operator. Structural load paths are not analysed.')
  }
  if (!hasDeclaredLimits) items.push('Support strength: no declared contact compressive limits. Capacity is not reported.')
  if (!hasAcoustic) items.push('Acoustic: no sensor recording. Survivor location is not assessed.')
  if (!hasOperatorSupports) items.push('Shoring: no operator-defined supports. Shoring is not evaluated here.')
  if (!cnnAvailable) items.push('Concrete defects: no validated CNN checkpoint. Defect inspection is unavailable.')
  items.push('Unobserved space (behind rubble or outside the photo) is UNKNOWN, not free space.')
  if (!hasConfirmedBlocks && source !== 'PHOTO') items.push('Blocks: confirmation status unknown.')
  return items
}

/** Stable short label for a provenance key. Unknown keys fall back to an explicit "unverified" label. */
export function provenanceLabel(key) {
  return PROVENANCE[key] ?? 'UNVERIFIED'
}

function round1(v) {
  return Math.round(Number(v) * 10) / 10
}
