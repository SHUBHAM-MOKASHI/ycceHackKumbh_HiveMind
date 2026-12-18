// Pure structural analysis, rescuer load conversion, FoS benchmark evaluation,
// and shoring comparison helpers. Decoupled from Three.js/DOM for Node unit testing.

import { isValidCoord3 } from './contracts.js'

export const GRAVITY_M_S2 = 9.81
export const DEFAULT_RESCUER_MASS_KG = 200
export const DEFAULT_RESCUER_LOAD_N = DEFAULT_RESCUER_MASS_KG * GRAVITY_M_S2 // 1962 N
export const FOS_BENCHMARK_TARGET = 2.0

export const FOS_EVAL_STATUS = Object.freeze({
  MET: 'BENCHMARK TARGET MET',
  NOT_MET: 'BENCHMARK TARGET NOT MET',
  NOT_COMPUTABLE: 'NOT COMPUTABLE',
  NOT_EVALUATED: 'NOT EVALUATED',
  NOT_ASSESSABLE: 'NOT ASSESSABLE',
})

const VALID_RISKS = new Set(['RED', 'AMBER', 'GREEN', 'UNKNOWN'])

/**
 * Validates rescuer mass (kg) and converts to force (N) using g = 9.81 m/s^2.
 * Never invents an allowable maximum load; enforces positive finite input.
 */
export function validateRescuerMassKg(massKg, { maxKg = null } = {}) {
  const num = typeof massKg === 'string' ? Number(massKg.trim()) : Number(massKg)
  if (!Number.isFinite(num) || num <= 0) {
    return { valid: false, error: 'Rescuer mass (kg) must be a positive finite number.', massKg: null, forceN: null }
  }
  if (maxKg !== null && Number.isFinite(maxKg) && num > maxKg) {
    return { valid: false, error: `Rescuer mass exceeds backend limit (${maxKg} kg).`, massKg: null, forceN: null }
  }
  return {
    valid: true,
    error: null,
    massKg: num,
    forceN: Math.round(num * GRAVITY_M_S2 * 100) / 100,
    gravityAssumption: `g = ${GRAVITY_M_S2} m/s²`,
  }
}

/**
 * Evaluates Factor of Safety against the hackathon benchmark criterion (FoS >= 2.0).
 * Meeting the benchmark does not certify real-world structural safety.
 */
export function evaluateFosBenchmark(lambdaMax, { evaluated = true } = {}) {
  if (!evaluated) {
    return {
      status: FOS_EVAL_STATUS.NOT_EVALUATED,
      note: 'Benchmark criterion not yet evaluated. Engineer review required.',
    }
  }
  if (typeof lambdaMax !== 'number' || !Number.isFinite(lambdaMax) || lambdaMax < 0) {
    return {
      status: FOS_EVAL_STATUS.NOT_COMPUTABLE,
      note: 'Factor of Safety unavailable. Engineer review required.',
    }
  }
  if (lambdaMax >= FOS_BENCHMARK_TARGET) {
    return {
      status: FOS_EVAL_STATUS.MET,
      note: `FoS ${lambdaMax.toFixed(2)} >= ${FOS_BENCHMARK_TARGET.toFixed(1)} benchmark target (not certified real-world safety). Engineer review required.`,
    }
  }
  return {
    status: FOS_EVAL_STATUS.NOT_MET,
    note: `FoS ${lambdaMax.toFixed(2)} < ${FOS_BENCHMARK_TARGET.toFixed(1)} benchmark target. Shoring or exclusion required. Engineer review required.`,
  }
}

/**
 * Uses the backend's per-mode target status when present (Part B engine). The governing FoS is the
 * minimum over failure modes; a mode without sourced inputs makes the target NOT ASSESSABLE even if
 * the rigid-equilibrium factor is large. Falls back to the lambda benchmark for legacy payloads.
 */
export function evaluateFosTarget(norm) {
  if (norm && typeof norm.targetStatus === 'string') {
    const reason = norm.targetReason || norm.targetStatus
    const missing = (norm.fosModes || []).filter((m) => m.status !== 'ASSESSED').map((m) => `${m.mode}: ${m.status}`)
    if (norm.targetStatus === 'TARGET_MET') {
      return {
        status: FOS_EVAL_STATUS.MET,
        note: `${reason}; FoS >= ${FOS_BENCHMARK_TARGET.toFixed(1)} in every assessed mode (not certified real-world safety). Engineer review required.`,
      }
    }
    if (norm.targetStatus === 'TARGET_NOT_MET') {
      return {
        status: FOS_EVAL_STATUS.NOT_MET,
        note: `${reason}. Shoring or exclusion required. Engineer review required.`,
      }
    }
    if (norm.targetStatus === 'NOT_ASSESSABLE') {
      const cond = norm.conditionalStatus ? ` If the stated assumptions held: ${norm.conditionalStatus}.` : ''
      const miss = missing.length ? ` Not assessed: ${missing.join('; ')}.` : ''
      return {
        status: FOS_EVAL_STATUS.NOT_ASSESSABLE,
        note: `${reason}.${miss}${cond} Engineer review required.`,
      }
    }
    return { status: FOS_EVAL_STATUS.NOT_COMPUTABLE, note: `${reason}. Engineer review required.` }
  }
  return evaluateFosBenchmark(norm?.lambdaMax ?? norm?.lambdaAfter)
}

function normalizeFosModes(raw) {
  if (!Array.isArray(raw)) return []
  return raw
    .filter((m) => m && typeof m.mode === 'string' && typeof m.status === 'string')
    .map((m) => ({
      mode: m.mode,
      status: m.status,
      fos: typeof m.fos === 'number' && Number.isFinite(m.fos) ? m.fos : null,
      capped: Boolean(m.capped),
      note: typeof m.note === 'string' ? m.note : null,
    }))
}

function normalizeProp(raw, idx) {
  if (!raw || typeof raw !== 'object') return null
  const base = isValidCoord3(raw.base) ? [...raw.base] : null
  const top = isValidCoord3(raw.top) ? [...raw.top] : null
  if (!base || !top) return null
  return {
    id: typeof raw.id === 'string' && raw.id ? raw.id : `PROP-${String(idx + 1).padStart(2, '0')}`,
    base,
    top,
    blockId: typeof raw.block_id === 'string' ? raw.block_id : null,
    capacityN:
      typeof raw.capacity_N === 'number' && Number.isFinite(raw.capacity_N)
        ? raw.capacity_N
        : typeof raw.capacity_n === 'number' && Number.isFinite(raw.capacity_n)
          ? raw.capacity_n
          : null,
    orientation: typeof raw.orientation === 'string' ? raw.orientation : 'vertical/inclined',
    dimensions: typeof raw.dimensions === 'string' ? raw.dimensions : null,
    reason: typeof raw.reason === 'string' ? raw.reason : null,
    status: raw.simulated ? 'simulated' : 'recommended',
  }
}

function normalizeForce(raw, idx) {
  if (!raw || typeof raw !== 'object') return null
  const pos = isValidCoord3(raw.pos || raw.point) ? [...(raw.pos || raw.point)] : null
  const dir = isValidCoord3(raw.dir || raw.vector) ? [...(raw.dir || raw.vector)] : null
  const magnitudeN =
    typeof raw.magnitude_n === 'number' && Number.isFinite(raw.magnitude_n)
      ? raw.magnitude_n
      : typeof raw.force_n === 'number' && Number.isFinite(raw.force_n)
        ? raw.force_n
        : null
  return {
    id: typeof raw.id === 'string' ? raw.id : `F-${idx + 1}`,
    pos,
    dir,
    magnitudeN,
    hasVector: pos !== null && dir !== null,
  }
}

/**
 * Normalizes a POST /api/structural, POST /api/shoring, or fixtures/structural.json response.
 */
export function normalizeStructuralResponse(payload, { sceneId = null, sceneRevision = 0, rescuerLoadN = null } = {}) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return { valid: false, error: 'Invalid structural response: expected JSON object.' }
  }
  if (payload.status === 'NOT_COMPUTABLE') {
    return { valid: false, error: payload.reason || 'Structural solver returned NOT_COMPUTABLE.' }
  }

  const blocks = Array.isArray(payload.blocks) ? payload.blocks : []
  const riskCounts = { RED: 0, AMBER: 0, GREEN: 0, UNKNOWN: 0 }
  const riskMap = new Map()

  for (const b of blocks) {
    if (!b || typeof b.id !== 'string') continue
    const risk = VALID_RISKS.has(b.risk) ? b.risk : 'UNKNOWN'
    riskCounts[risk] += 1
    riskMap.set(b.id, risk)
  }

  const lambdaMax =
    typeof payload.lambda_max === 'number' && Number.isFinite(payload.lambda_max)
      ? payload.lambda_max
      : null
  const lambdaBefore =
    typeof payload.lambda_before === 'number' && Number.isFinite(payload.lambda_before)
      ? payload.lambda_before
      : typeof payload.shoring?.lambda_before === 'number' && Number.isFinite(payload.shoring.lambda_before)
        ? payload.shoring.lambda_before
        : lambdaMax
  const lambdaAfter =
    typeof payload.lambda_after === 'number' && Number.isFinite(payload.lambda_after)
      ? payload.lambda_after
      : typeof payload.shoring?.lambda_after === 'number' && Number.isFinite(payload.shoring.lambda_after)
        ? payload.shoring.lambda_after
        : null

  const rawProps = payload.shoring?.props || payload.props || []
  const props = Array.isArray(rawProps)
    ? rawProps.map((p, i) => normalizeProp(p, i)).filter(Boolean)
    : []

  const rawForces = Array.isArray(payload.forces) ? payload.forces : []
  const forces = rawForces.map((f, i) => normalizeForce(f, i)).filter(Boolean)

  const warnings = Array.isArray(payload.warnings)
    ? payload.warnings.filter((w) => typeof w === 'string')
    : []

  // Shoring responses carry the post-shoring assessment under `after`.
  const target = payload.after && typeof payload.after === 'object' ? payload.after : payload
  const fosModes = normalizeFosModes(target.fos_modes)

  const appliedLoadN =
    typeof payload.rescuer?.load_n === 'number' && Number.isFinite(payload.rescuer.load_n)
      ? payload.rescuer.load_n
      : rescuerLoadN

  return {
    valid: true,
    error: null,
    sceneId: payload.scene_id || sceneId,
    sceneRevision,
    blocks,
    riskMap,
    riskCounts,
    totalBlocks: blocks.length,
    lambdaMax,
    lambdaBefore,
    lambdaAfter,
    lambdaCapped: Boolean(payload.lambda_capped) || fosModes.some((m) => m.capped && m.mode.startsWith('rigid')),
    fosModes,
    targetStatus: typeof target.target_status === 'string' ? target.target_status : null,
    targetReason: typeof target.reason === 'string' ? target.reason : null,
    conditionalStatus:
      typeof target.conditional_status_if_assumptions_hold === 'string'
        ? target.conditional_status_if_assumptions_hold
        : null,
    residualCapacity:
      typeof payload.residual_capacity === 'number' && Number.isFinite(payload.residual_capacity)
        ? payload.residual_capacity
        : null,
    structuralMargin:
      typeof payload.structural_margin === 'number' && Number.isFinite(payload.structural_margin)
        ? payload.structural_margin
        : null,
    maxDisplacementCm:
      typeof payload.max_displacement_cm === 'number' && Number.isFinite(payload.max_displacement_cm)
        ? payload.max_displacement_cm
        : null,
    maxDisplacementCmBefore:
      typeof payload.max_displacement_cm_before === 'number' && Number.isFinite(payload.max_displacement_cm_before)
        ? payload.max_displacement_cm_before
        : null,
    removalCheck: Array.isArray(payload.removal_check) ? payload.removal_check : [],
    appliedLoadN,
    criticalContact: payload.critical_contact || null,
    forces,
    props,
    shoringAchieved: payload.shoring?.achieved ?? null,
    shoringReason: typeof payload.shoring?.reason === 'string' ? payload.shoring.reason : null,
    warnings,
    assumptions: Array.isArray(payload.assumptions) ? payload.assumptions : [],
    provenance: payload.provenance?.tag || payload.provenance || 'LIVE',
  }
}

/**
 * Builds a mathematically valid before-versus-after shoring comparison.
 * Rejects comparison if scene IDs do not match.
 */
export function buildShoringComparison(before, after) {
  if (!before || !after) return null
  if (before.sceneId && after.sceneId && before.sceneId !== after.sceneId) {
    return {
      compatible: false,
      reason: `Incompatible scenes: "${before.sceneId}" vs "${after.sceneId}".`,
    }
  }

  const fosBefore = before.lambdaBefore ?? before.lambdaMax
  const fosAfter = after.lambdaAfter ?? after.lambdaMax
  // A capped value only says "no mechanism up to the cap": two caps cannot be compared as a change.
  const fosBeforeCapped = Boolean(before.lambdaCapped)
  const fosAfterCapped = Boolean(after.lambdaCapped)
  const fosImprovementPct =
    !fosBeforeCapped &&
    !fosAfterCapped &&
    typeof fosBefore === 'number' &&
    typeof fosAfter === 'number' &&
    fosBefore > 0
      ? ((fosAfter - fosBefore) / fosBefore) * 100
      : null

  return {
    compatible: true,
    fosBefore,
    fosAfter,
    fosBeforeCapped,
    fosAfterCapped,
    fosImprovementPct,
    residualBefore: before.residualCapacity,
    residualAfter: after.residualCapacity,
    // Shoring responses carry the simulated keystone-removal displacement without and with props.
    dispBeforeCm: after.maxDisplacementCmBefore ?? before.maxDisplacementCm,
    dispAfterCm: after.maxDisplacementCm,
    criticalBefore: before.riskCounts?.RED ?? null,
    criticalAfter: after.riskCounts?.RED ?? null,
    appliedLoadN: after.appliedLoadN ?? before.appliedLoadN ?? null,
    warnings: after.warnings || [],
  }
}
