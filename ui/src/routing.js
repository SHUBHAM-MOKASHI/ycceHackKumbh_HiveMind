// Pure routing contract normalization, target/entry validation, traversal sampling,
// and shoring-aware comparison helpers. Decoupled from Three.js/DOM for Node unit testing.

import {
  DECISION_ENUM,
  ROUTE_STATUS_ENUM,
  evaluateRouteSafety,
  isValidCoord3,
} from './contracts.js'

export const TARGET_SOURCE_TYPES = Object.freeze({
  DETECTED_SOURCE: 'DETECTED_SOURCE',
  BACKEND_TARGET: 'BACKEND_TARGET',
  MANUAL_SYNTHETIC: 'MANUAL_SYNTHETIC',
})

export const SEGMENT_RISK_LEVELS = Object.freeze({
  LOWER: 'LOWER_ASSESSED_RISK',
  ELEVATED: 'ELEVATED_RISK',
  CRITICAL: 'POTENTIALLY_CRITICAL',
  UNKNOWN: 'UNKNOWN_RISK',
  SHORING_REQUIRED: 'SHORING_REQUIRED',
})

/**
 * Validates an entry point (either selected from scene entry holes or manually entered).
 */
export function validateEntryPoint(entry) {
  if (!entry || typeof entry !== 'object') {
    return { valid: false, error: 'Entry point is required.', entry: null }
  }
  if (!isValidCoord3(entry.pos)) {
    return { valid: false, error: 'Entry point requires finite [x, y, z] coordinates.', entry: null }
  }
  return {
    valid: true,
    error: null,
    entry: {
      id: typeof entry.id === 'string' && entry.id ? entry.id : 'ENTRY-MANUAL',
      pos: [...entry.pos],
      dims: isValidCoord3(entry.dims) ? [...entry.dims] : null,
      clearanceM:
        typeof entry.clearance_m === 'number' && Number.isFinite(entry.clearance_m)
          ? entry.clearance_m
          : null,
      warnings: Array.isArray(entry.warnings) ? entry.warnings : [],
      manual: Boolean(entry.manual),
    },
  }
}

/**
 * Validates route target selection.
 * Never allows routing toward a rejected decoy, and never auto-routes when
 * detection returned NO SOURCE or NOT COMPUTABLE unless user explicitly supplies a manual target.
 */
export function validateRouteTarget({
  sourceType,
  detectionState = null,
  backendTarget = null,
  manualPos = null,
}) {
  if (sourceType === TARGET_SOURCE_TYPES.DETECTED_SOURCE) {
    const decision = detectionState?.decisionInfo?.decision
    if (decision === DECISION_ENUM.DECOY_REJECTED) {
      return {
        valid: false,
        error: 'Cannot auto-route toward a rejected decoy. Select a separate valid target if needed.',
        target: null,
      }
    }
    if (
      !detectionState ||
      decision !== DECISION_ENUM.SURVIVOR_CANDIDATE ||
      !detectionState.estimate ||
      !isValidCoord3(detectionState.estimate.pos)
    ) {
      return {
        valid: false,
        error: 'No valid possible buried-source estimate available (NO SOURCE / NOT COMPUTABLE).',
        target: null,
      }
    }
    return {
      valid: true,
      error: null,
      target: {
        pos: [...detectionState.estimate.pos],
        sourceType: TARGET_SOURCE_TYPES.DETECTED_SOURCE,
        provenance: detectionState.provenance || 'LIVE',
        uncertainty: detectionState.estimate.ellipsoidAxes || null,
      },
    }
  }

  if (sourceType === TARGET_SOURCE_TYPES.BACKEND_TARGET) {
    if (!isValidCoord3(backendTarget)) {
      return { valid: false, error: 'Backend-provided target coordinates are unavailable.', target: null }
    }
    return {
      valid: true,
      error: null,
      target: {
        pos: [...backendTarget],
        sourceType: TARGET_SOURCE_TYPES.BACKEND_TARGET,
        provenance: 'BACKEND_TARGET',
        uncertainty: null,
      },
    }
  }

  if (sourceType === TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC) {
    if (!isValidCoord3(manualPos)) {
      return { valid: false, error: 'Manual target requires finite [x, y, z] coordinates.', target: null }
    }
    return {
      valid: true,
      error: null,
      target: {
        pos: [...manualPos],
        sourceType: TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC,
        provenance: 'MANUAL_SYNTHETIC_TARGET',
        uncertainty: null,
      },
    }
  }

  return { valid: false, error: 'Unsupported target source type.', target: null }
}

function normalizeCandidate(raw, idx) {
  const safety = evaluateRouteSafety(raw)
  const path = safety.canRenderPath ? raw.path.map((p) => [...p]) : []
  const segments = Array.isArray(raw?.segments) ? raw.segments : null
  return {
    id: typeof raw?.id === 'string' && raw.id ? raw.id : `ROUTE-${idx + 1}`,
    safety,
    status: safety.status,
    canRenderPath: safety.canRenderPath,
    reason: safety.reason,
    path,
    waypointCount: path.length,
    lengthM: typeof raw?.length_m === 'number' && Number.isFinite(raw.length_m) ? raw.length_m : null,
    minClearanceM:
      typeof raw?.min_clearance_m === 'number' && Number.isFinite(raw.min_clearance_m)
        ? raw.min_clearance_m
        : null,
    collisions:
      typeof raw?.collisions === 'number' && Number.isFinite(raw.collisions) ? raw.collisions : null,
    requiredShoring: Array.isArray(raw?.required_shoring) ? raw.required_shoring : [],
    structuralRisk: typeof raw?.structural_risk === 'string' ? raw.structural_risk : null,
    segments,
    warnings: Array.isArray(raw?.warnings) ? raw.warnings.filter((w) => typeof w === 'string') : [],
  }
}

/**
 * Normalizes a POST /api/route or fixtures/route.json response.
 * Never fabricates fallback straight-line routes or zero-collision counts.
 */
export function normalizeRouteResponse(
  payload,
  { bindingKey = null, processingTimeMs = null, targetUncertainty = null } = {},
) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return {
      valid: false,
      error: 'Invalid route response: expected JSON object.',
      canRenderPath: false,
      candidates: [],
      selectedIndex: 0,
    }
  }

  const primary = normalizeCandidate(payload, 0)
  const alternatives = Array.isArray(payload.alternatives)
    ? payload.alternatives.map((alt, i) => normalizeCandidate(alt, i + 1))
    : []
  const candidates = [primary, ...alternatives]

  return {
    valid: true,
    error: null,
    bindingKey,
    status: primary.status,
    canRenderPath: primary.canRenderPath,
    reason: primary.reason,
    candidates,
    selectedIndex: 0,
    processingTimeMs,
    targetUncertainty,
    provenance: payload.provenance?.tag || payload.provenance || 'LIVE',
  }
}

/**
 * Computes a deterministic binding key so any change in scene, revision, entry,
 * target, structural state, shoring, or rescuer load invalidates stale routes.
 */
export function computeRouteBindingKey({
  sceneId,
  sceneRevision,
  entryPos,
  targetPos,
  structuralRevision = 0,
  shoringRevision = 0,
  rescuerLoadN = 1962,
  minClearanceM = 0.3,
}) {
  return JSON.stringify({
    sceneId,
    sceneRevision,
    entryPos: entryPos || null,
    targetPos: targetPos || null,
    structuralRevision,
    shoringRevision,
    rescuerLoadN,
    minClearanceM,
  })
}

/**
 * Samples a neutral marker position along ordered waypoints for route preview visualization.
 * Does not modify the validated route geometry.
 */
export function sampleRouteTraversal(path, progress01) {
  if (!Array.isArray(path) || path.length === 0) return null
  if (path.length === 1) return [...path[0]]
  const t = Math.max(0, Math.min(1, progress01))
  const segLengths = []
  let total = 0
  for (let i = 0; i < path.length - 1; i++) {
    const a = path[i]
    const b = path[i + 1]
    const d = Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2])
    segLengths.push(d)
    total += d
  }
  if (total <= 0) return [...path[0]]

  const targetDist = t * total
  let acc = 0
  for (let i = 0; i < segLengths.length; i++) {
    const len = segLengths[i]
    if (acc + len >= targetDist || i === segLengths.length - 1) {
      const local = len > 0 ? (targetDist - acc) / len : 0
      const a = path[i]
      const b = path[i + 1]
      return [
        a[0] + (b[0] - a[0]) * local,
        a[1] + (b[1] - a[1]) * local,
        a[2] + (b[2] - a[2]) * local,
      ]
    }
    acc += len
  }
  return [...path[path.length - 1]]
}

/**
 * Compares candidate routes before vs. after simulated shoring.
 */
export function buildRouteComparison(beforeRoute, afterRoute) {
  if (!beforeRoute || !afterRoute) return null
  const b = beforeRoute.candidates?.[beforeRoute.selectedIndex]
  const a = afterRoute.candidates?.[afterRoute.selectedIndex]
  if (!b || !a) return null

  return {
    lengthBeforeM: b.lengthM,
    lengthAfterM: a.lengthM,
    clearanceBeforeM: b.minClearanceM,
    clearanceAfterM: a.minClearanceM,
    collisionsBefore: b.collisions,
    collisionsAfter: a.collisions,
    riskBefore: b.structuralRisk || 'NOT COMPUTABLE',
    riskAfter: a.structuralRisk || 'NOT COMPUTABLE',
    shoringBeforeCount: b.requiredShoring.length,
    shoringAfterCount: a.requiredShoring.length,
  }
}
