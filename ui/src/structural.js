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
  const fosImprovementPct =
    typeof fosBefore === 'number' &&
    typeof fosAfter === 'number' &&
    fosBefore > 0
      ? ((fosAfter - fosBefore) / fosBefore) * 100
      : null

  return {
    compatible: true,
    fosBefore,
    fosAfter,
    fosImprovementPct,
    residualBefore: before.residualCapacity,
    residualAfter: after.residualCapacity,
    dispBeforeCm: before.maxDisplacementCm,
    dispAfterCm: after.maxDisplacementCm,
    criticalBefore: before.riskCounts?.RED ?? null,
    criticalAfter: after.riskCounts?.RED ?? null,
    appliedLoadN: after.appliedLoadN ?? before.appliedLoadN ?? null,
    warnings: after.warnings || [],
  }
}
