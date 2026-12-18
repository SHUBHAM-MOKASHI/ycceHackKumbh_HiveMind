// Backward-compatible frontend contract helpers for SUB-SURFACE.
//
// Uses only fields and enums defined in docs/IMPLEMENTATION_PLAN_v3.md and ISH.md.
// Future hybrid-sensor fields (see docs/FUTURE_SENSOR_ARCHITECTURE.md) are read
// optionally when present and never assumed or fabricated when absent.

export const DECISION_ENUM = Object.freeze({
  SURVIVOR_CANDIDATE: 'SURVIVOR CANDIDATE',
  DECOY_REJECTED: 'DECOY REJECTED',
  NO_SOURCE: 'NO SOURCE',
  NOT_COMPUTABLE: 'NOT COMPUTABLE',
})

export const ROUTE_STATUS_ENUM = Object.freeze({
  OK: 'OK',
  NO_FEASIBLE_ROUTE: 'NO_FEASIBLE_ROUTE',
  BREACH_REQUIRED: 'BREACH_REQUIRED',
  NOT_COMPUTABLE: 'NOT_COMPUTABLE',
})

export const SENSOR_AVAILABILITY = Object.freeze({
  ACTIVE: 'active',
  UNREACHABLE: 'unreachable',
  DEGRADED: 'degraded',
  UNKNOWN: 'unknown',
})

const VALID_AVAILABILITIES = new Set(Object.values(SENSOR_AVAILABILITY))

export function isValidCoord3(value) {
  return (
    Array.isArray(value) &&
    value.length === 3 &&
    value.every((n) => typeof n === 'number' && Number.isFinite(n))
  )
}

/**
 * Normalizes a sensor entry from either the current MVP `sensors` array
 * (which may be `[x, y, z]` triples) or an extended sensor object.
 *
 * Safety invariants:
 * - Never substitutes `original_pos` for `currentPos` without validation.
 * - Never classifies an unreachable sensor as physically destroyed.
 */
export function normalizeSensor(entry, index = 0) {
  const fallbackId = `S-${String(index + 1).padStart(2, '0')}`

  if (isValidCoord3(entry)) {
    return {
      id: fallbackId,
      currentPos: [...entry],
      originalPos: null,
      posValid: true,
      positionUncertaintyM: null,
      availability: SENSOR_AVAILABILITY.ACTIVE,
      deploymentType: 'unspecified',
      statusReason: null,
    }
  }

  if (!entry || typeof entry !== 'object') {
    return {
      id: fallbackId,
      currentPos: null,
      originalPos: null,
      posValid: false,
      positionUncertaintyM: null,
      availability: SENSOR_AVAILABILITY.UNKNOWN,
      deploymentType: 'unspecified',
      statusReason: 'Invalid or missing sensor record',
    }
  }

  const id =
    typeof entry.sensor_id === 'string' && entry.sensor_id.length > 0
      ? entry.sensor_id
      : typeof entry.id === 'string' && entry.id.length > 0
        ? entry.id
        : fallbackId

  const rawCurrent = isValidCoord3(entry.pos) ? [...entry.pos] : null
  const rawOriginal = isValidCoord3(entry.original_pos) ? [...entry.original_pos] : null

  // Do not treat original installation coordinates as current coordinates without validation.
  const posValid = rawCurrent !== null && entry.pos_valid !== false

  const availability = VALID_AVAILABILITIES.has(entry.availability)
    ? entry.availability
    : posValid
      ? SENSOR_AVAILABILITY.ACTIVE
      : SENSOR_AVAILABILITY.UNKNOWN

  const positionUncertaintyM =
    typeof entry.position_uncertainty_m === 'number' &&
    Number.isFinite(entry.position_uncertainty_m) &&
    entry.position_uncertainty_m >= 0
      ? entry.position_uncertainty_m
      : null

  const deploymentType =
    entry.deployment_type === 'portable' || entry.deployment_type === 'pre_installed'
      ? entry.deployment_type
      : 'unspecified'

  return {
    id,
    currentPos: rawCurrent,
    originalPos: rawOriginal,
    posValid,
    positionUncertaintyM,
    availability,
    deploymentType,
    statusReason: typeof entry.status_reason === 'string' ? entry.status_reason : null,
  }
}

/**
 * Returns true only when a sensor has a validated current 3D position and may be
 * rendered as a 3D marker. Unknown or unvalidated positions must not be plotted.
 */
export function hasValidatedCurrentPosition(sensor) {
  return Boolean(sensor && sensor.posValid === true && isValidCoord3(sensor.currentPos))
}

/**
 * Maps the backend detection `decision` enum and `reason` field to clinical UI copy.
 * Never fabricates source coordinates or confidence scores, and never interprets
 * NO SOURCE as "no survivors".
 */
export function describeDetectionDecision(detection) {
  const decision = detection && typeof detection.decision === 'string' ? detection.decision : null
  const reason =
    detection && typeof detection.reason === 'string' && detection.reason.trim().length > 0
      ? detection.reason.trim()
      : null

  switch (decision) {
    case DECISION_ENUM.SURVIVOR_CANDIDATE:
      return {
        decision,
        headline: 'Possible buried source',
        severity: 'warning',
        reason: reason ?? 'Acoustic/seismic source consistent with human tapping rules.',
        furtherSearchRequired: true,
        reviewNote: 'Relative likelihood only. Engineer review required.',
      }
    case DECISION_ENUM.DECOY_REJECTED:
      return {
        decision,
        headline: 'Decoy rejected',
        severity: 'muted',
        reason: reason ?? 'Signal matched non-human machinery or rule exclusion.',
        furtherSearchRequired: true,
        reviewNote: 'Rejection applies to this signal only. Continue search if unverified.',
      }
    case DECISION_ENUM.NO_SOURCE:
      return {
        decision,
        headline: 'No source detected',
        severity: 'caution',
        reason: reason ?? 'No acoustic/seismic source above detection threshold.',
        furtherSearchRequired: true,
        reviewNote:
          'No detection must never be interpreted as no survivors. Further search required.',
      }
    case DECISION_ENUM.NOT_COMPUTABLE:
      return {
        decision,
        headline: 'Not computable',
        severity: 'error',
        reason: reason ?? 'Insufficient sensor data or uncertain sensor positions.',
        furtherSearchRequired: true,
        reviewNote: 'Localization could not be computed. Further search required.',
      }
    default:
      return {
        decision: DECISION_ENUM.NOT_COMPUTABLE,
        headline: 'Not computable',
        severity: 'error',
        reason: reason ?? 'Unrecognized or missing detection decision.',
        furtherSearchRequired: true,
        reviewNote: 'No valid detection result. Further search required.',
      }
  }
}

/**
 * Evaluates a backend routing response for safe 3D rendering.
 * Never allows rendering a path when the backend reports failure, and always
 * frames valid paths as candidate extraction routes requiring engineer review.
 */
export function evaluateRouteSafety(route) {
  if (!route || typeof route !== 'object') {
    return {
      canRenderPath: false,
      status: ROUTE_STATUS_ENUM.NOT_COMPUTABLE,
      headline: 'Route unavailable',
      reason: 'No routing result provided.',
      unknownGeometryNote: 'Unknown geometry is not confirmed traversable space.',
      reviewNote: 'Engineer review required.',
    }
  }

  const status = typeof route.status === 'string' ? route.status : ROUTE_STATUS_ENUM.NOT_COMPUTABLE
  const reason =
    typeof route.reason === 'string' && route.reason.trim().length > 0 ? route.reason.trim() : null
  const hasValidPath =
    status === ROUTE_STATUS_ENUM.OK &&
    Array.isArray(route.path) &&
    route.path.length >= 2 &&
    route.path.every(isValidCoord3)

  if (!hasValidPath) {
    return {
      canRenderPath: false,
      status,
      headline:
        status === ROUTE_STATUS_ENUM.BREACH_REQUIRED
          ? 'Breaching required — no crawlable route'
          : status === ROUTE_STATUS_ENUM.NO_FEASIBLE_ROUTE
            ? 'No feasible route'
            : 'Route not computable',
      reason: reason ?? 'Backend did not confirm a feasible extraction path.',
      unknownGeometryNote: 'Unknown geometry is not confirmed traversable space.',
      reviewNote: 'Engineer review required.',
    }
  }

  return {
    canRenderPath: true,
    status,
    headline: 'Candidate extraction route',
    reason,
    unknownGeometryNote:
      'Candidate route only — not a guaranteed safe route. Unknown geometry is not confirmed traversable space.',
    reviewNote: 'Engineer review required before entry.',
  }
}
