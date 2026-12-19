// Operator-estimated metric hypothesis built from one photo. Pure functions, no DOM.
// Uses the existing scene model (makeObject, validateObject, missingProperties) so the scene editor's
// rules are the single source of truth. Nothing here fills in a missing property.
import { makeObject, missingProperties, validateObject } from '../reconstruction/scene-model.js'

export const HYPOTHESIS_SCALE_REASON =
  'Operator two-point calibration on a single photograph. The scale is OPERATOR-ESTIMATED from a measured distance the operator entered. It is not a verified measured scene, and the photographed structure has not been measured.'

/** Relative-unit distance between two picked cloud points, scaled by the operator's measured distance. */
export function calibrateScale({ pointA, pointB, measuredM }) {
  const m = Number(measuredM)
  if (!pointA || !pointB) return { ok: false, message: 'Pick two points on the 3D view first.' }
  if (!Number.isFinite(m) || m <= 0) return { ok: false, message: 'Enter the measured real-world distance between the two points, in metres (greater than 0).' }
  const d = Math.hypot(pointA[0] - pointB[0], pointA[1] - pointB[1], pointA[2] - pointB[2])
  if (!(d > 1e-9)) return { ok: false, message: 'The two picked points are the same point. Pick two different points.' }
  return { ok: true, metresPerUnit: m / d, relativeDistance: d, measuredM: m, message: '' }
}

/** Converts a point from relative cloud units into scene metres. */
export function toMetres(p, metresPerUnit) {
  return [p[0] * metresPerUnit, p[1] * metresPerUnit, p[2] * metresPerUnit]
}

/** Converts a scene-metre point back into relative cloud units for display over the cloud. */
export function toRelative(p, metresPerUnit) {
  return [p[0] / metresPerUnit, p[1] / metresPerUnit, p[2] / metresPerUnit]
}

/**
 * Operator block record -> scene object. Dimensions are metres; position is the scene-metre centre.
 * Missing values stay null. `supportedBy` names the object this block bears on (or 'ground').
 */
export function blockToObject(block, metresPerUnit) {
  return makeObject({
    id: block.id,
    type: block.type,
    position: block.centreM ? [...block.centreM] : [0, 0, 0],
    rotation: [0, 0, 0, 1],
    dimensions: block.dimensionsM ?? [0, 0, 0],
    provenance: 'OPERATOR_DEFINED',
    verification_status: 'UNVERIFIED',
    material: block.material || null,
    fixed: block.fixed === true,
    friction: block.friction ?? null,
    mass_kg: block.mass_kg ?? null,
    density_kg_m3: block.density_kg_m3 ?? null,
    support_conditions: block.support_conditions ? [...block.support_conditions] : [],
    notes: block.notes || '',
  })
}

/** Everything the engines need for this block that the operator has not supplied yet. */
export function blockProblems(block) {
  if (!block.centreM) return ['centre (pick on the 3D view)']
  const obj = blockToObject(block, 1)
  const problems = [...validateObject(obj)]
  const missing = missingProperties(obj)
  // Fixed supports need no mass, but the backend requires declared friction for every body in contact.
  const out = block.fixed ? missing.filter((m) => m !== 'mass_or_density') : [...missing]
  if (block.friction == null) out.push('friction')
  if (!block.fixed && block.compressive_limit_N == null) out.push('compressive_limit (declared for the contact it bears on)')
  return problems.concat(out)
}

/** Readiness of the whole hypothesis. Ready only when scale is calibrated and every block is complete. */
export function hypothesisReadiness({ scale, blocks }) {
  const problems = []
  if (!scale) problems.push('Calibrate the scale first (two points and a measured distance).')
  if (!blocks.length) problems.push('Annotate at least one block (slab, column, beam, rubble block or support).')
  for (const b of blocks) {
    const p = blockProblems(b)
    if (p.length) problems.push(`${b.id}: missing ${p.join(', ')}.`)
  }
  for (const issue of contactIssues(blocks)) problems.push(`Invalid contact: ${issue.message}`)
  return { ready: problems.length === 0, problems }
}

/** Scene contract the backend accepts as OPERATOR_METRIC_HYPOTHESIS. */
export function buildHypothesisScene({ blocks, metresPerUnit, sourceSha256 = null, sceneId = 'OPERATOR-HYPOTHESIS' }) {
  return {
    contract: 'SUBSURFACE.structural_scene',
    contract_version: '1.0',
    scene_id: sceneId,
    scene_revision: 0,
    scale: { status: 'OPERATOR_ESTIMATED', reason: HYPOTHESIS_SCALE_REASON },
    source_cloud_sha256: sourceSha256,
    analysis_mode: 'OPERATOR_METRIC_HYPOTHESIS',
    units: 'm',
    regions: [],
    evidence: [],
    objects: blocks.map((b) => blockToObject(b, metresPerUnit)),
    scientific_results: 'NOT_COMPUTED',
    limitations: ['Operator-estimated hypothesis from one photograph; not the photographed structure.'],
  }
}

/** Declared contact compressive limits: one per block that bears on another object. Nothing is inferred. */
export function contactLimitsFrom(blocks) {
  return blocks
    .filter((b) => b.supportedBy && b.compressive_limit_N != null)
    .map((b) => ({ objects: [b.id, b.supportedBy], max_normal_N: Number(b.compressive_limit_N) }))
}

/** Load target: the top centre of the chosen block, in scene metres. */
export function loadTargetFor(block) {
  const c = block.centreM
  const dz = block.dimensionsM[2]
  return { block_id: block.id, position_m: [c[0], c[1], c[2] + dz / 2] }
}

/** Geometric pre-check of each declared support contact, in metres. Tolerance is the allowed vertical gap. */
export const CONTACT_TOLERANCE_M = 0.05
export function contactIssues(blocks) {
  const byId = new Map(blocks.map((b) => [b.id, b]))
  const issues = []
  for (const upper of blocks) {
    if (!upper.supportedBy || upper.supportedBy === 'ground' || !upper.centreM) continue
    const lower = byId.get(upper.supportedBy)
    if (!lower || !lower.centreM) {
      issues.push({ upper: upper.id, lower: upper.supportedBy, message: `${upper.id} bears on ${upper.supportedBy}, which is not placed yet.` })
      continue
    }
    const gap = Math.abs((upper.centreM[2] - upper.dimensionsM[2] / 2) - (lower.centreM[2] + lower.dimensionsM[2] / 2))
    const ox = Math.min(upper.centreM[0] + upper.dimensionsM[0] / 2, lower.centreM[0] + lower.dimensionsM[0] / 2)
      - Math.max(upper.centreM[0] - upper.dimensionsM[0] / 2, lower.centreM[0] - lower.dimensionsM[0] / 2)
    const oy = Math.min(upper.centreM[1] + upper.dimensionsM[1] / 2, lower.centreM[1] + lower.dimensionsM[1] / 2)
      - Math.max(upper.centreM[1] - upper.dimensionsM[1] / 2, lower.centreM[1] - lower.dimensionsM[1] / 2)
    if (gap > CONTACT_TOLERANCE_M) {
      issues.push({ upper: upper.id, lower: lower.id, message: `${upper.id} does not touch ${lower.id}: vertical gap ${gap.toFixed(2)} m (tolerance ${CONTACT_TOLERANCE_M} m).` })
    } else if (ox <= 0 || oy <= 0) {
      issues.push({ upper: upper.id, lower: lower.id, message: `${upper.id} and ${lower.id} do not overlap in plan; no contact.` })
    }
  }
  return issues
}
