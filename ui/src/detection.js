// Pure detection response normalization, waveform downsampling, and evaluation helpers.
// Decoupled from Three.js/DOM so all logic can be unit-tested in Node.
// Source detection state is strictly independent from structural removal state.

import {
  DECISION_ENUM,
  describeDetectionDecision,
  isValidCoord3,
  normalizeSensor,
} from './contracts.js'
import { computeEuclideanError } from './lab/validation.js'

export function isValidQuat4(value) {
  return (
    Array.isArray(value) &&
    value.length === 4 &&
    value.every((n) => typeof n === 'number' && Number.isFinite(n))
  )
}

/**
 * Downsamples a numeric waveform array for display only (min-max envelope or stride)
 * without mutating the original input array.
 */
export function downsampleWaveform(samples, maxPoints = 512) {
  if (!Array.isArray(samples) || samples.length === 0) return []
  const clean = samples.filter((v) => typeof v === 'number' && Number.isFinite(v))
  if (clean.length === 0) return []
  if (clean.length <= maxPoints) return clean

  const step = clean.length / maxPoints
  const out = new Array(maxPoints)
  for (let i = 0; i < maxPoints; i++) {
    out[i] = clean[Math.floor(i * step)]
  }
  return out
}

function normalizeCloudPoints(rawCloud) {
  if (!Array.isArray(rawCloud)) return []
  const points = []
  for (const pt of rawCloud) {
    if (Array.isArray(pt) && pt.length >= 3 && isValidCoord3(pt.slice(0, 3))) {
      const weight = typeof pt[3] === 'number' && Number.isFinite(pt[3]) ? pt[3] : 1
      points.push({ pos: [pt[0], pt[1], pt[2]], weight })
    } else if (pt && typeof pt === 'object' && isValidCoord3(pt.pos)) {
      const weight = typeof pt.weight === 'number' && Number.isFinite(pt.weight) ? pt.weight : 1
      points.push({ pos: [...pt.pos], weight })
    }
  }
  return points
}

function normalizeRules(rawRules) {
  if (!rawRules || typeof rawRules !== 'object') return []
  const out = []
  for (const [key, val] of Object.entries(rawRules)) {
    if (typeof val === 'boolean') {
      out.push({ id: key, passed: val, label: key })
    } else if (val && typeof val === 'object') {
      out.push({
        id: key,
        passed: Boolean(val.passed ?? val.pass ?? val.ok),
        label: val.label || val.name || key,
        detail: typeof val.reason === 'string' ? val.reason : null,
      })
    }
  }
  return out
}

/**
 * Normalizes a POST /api/reconstruction/scientific/acoustic/localize response
 * into the 3D detection layer shape while preserving all scientific metadata,
 * decoy rules, TDOA summaries, MIRROR_AMBIGUITY codes, and route_target_eligibility.
 * Never fabricates coordinates or labels a candidate as a confirmed survivor.
 */
export function normalizeAcousticLocalizationResponse(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return {
      valid: false,
      error: 'Invalid acoustic localization response.',
      status: 'NOT_COMPUTABLE',
      decision: 'NOT COMPUTABLE',
      reasonCode: 'INVALID_RESPONSE',
      reason: 'Expected JSON object.',
      estimate: null,
      cloud: [],
      rules: [],
      tdoa: null,
      routeTargetEligibility: { eligible: false, reasons: ['Invalid response'] },
      assumptions: [],
      limitations: [],
    }
  }
  const decision = payload.decision || 'NOT COMPUTABLE'
  const reasonCode = payload.reason_code || null
  const isCandidate = decision === 'SURVIVOR CANDIDATE'
  const estRaw = isCandidate && payload.estimate ? payload.estimate : null
  const estimate = estRaw
    ? {
        pos: [estRaw.x_m, estRaw.y_m, estRaw.z_m],
        ellipsoidAxes: estRaw.sigma_m ? [estRaw.sigma_m.x, estRaw.sigma_m.y, estRaw.sigma_m.z] : null,
        ellipsoidQuat: [0, 0, 0, 1],
        residualRmsS: estRaw.residual_rms_s ?? null,
        residualRmsM: estRaw.residual_rms_m ?? null,
        depthBelowSensorsM: estRaw.depth_below_sensor_plane_m ?? null,
        looMaxDevM: estRaw.loo_max_deviation_m ?? null,
      }
    : null
  const cloud = isCandidate && Array.isArray(payload.cloud)
    ? payload.cloud
        .filter((p) => p && Number.isFinite(p.x_m) && Number.isFinite(p.y_m) && Number.isFinite(p.z_m))
        .map((p) => ({ pos: [p.x_m, p.y_m, p.z_m], weight: Number.isFinite(p.likelihood) ? p.likelihood : 0 }))
    : []
  return {
    valid: true,
    status: payload.status || 'NOT_COMPUTABLE',
    decision,
    reasonCode,
    reason: payload.reason || '',
    claim: payload.claim || null,
    frame: payload.frame || null,
    units: payload.units || 'm',
    assumedSpeedMS: payload.assumed_speed_m_s ?? null,
    estimate,
    cloud,
    rules: normalizeRules(payload.rules),
    tdoa: payload.tdoa || null,
    routeTargetEligibility: payload.route_target_eligibility || { eligible: false, reasons: ['Eligibility not supplied'] },
    assumptions: Array.isArray(payload.assumptions) ? payload.assumptions : [],
    limitations: Array.isArray(payload.limitations) ? payload.limitations : [],
  }
}

/**
 * Normalizes a POST /api/detect or fixtures/detection.json response.
 * Never fabricates source coordinates, confidence scores, or arrival markers.
 */
export function normalizeDetectionResponse(payload, { groundTruthPos = null, processingTimeMs = null } = {}) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return {
      valid: false,
      error: 'Invalid detection response: expected JSON object.',
      decisionInfo: describeDetectionDecision({ decision: DECISION_ENUM.NOT_COMPUTABLE }),
      sensors: [],
      channels: [],
      estimate: null,
      cloud: [],
      rules: [],
      metrics: null,
    }
  }

  const decisionInfo = describeDetectionDecision(payload)
  const sensors = Array.isArray(payload.sensors)
    ? payload.sensors.map((s, idx) => normalizeSensor(s, idx))
    : []

  const arrivalsByIdx = new Map()
  const arrivalsById = new Map()
  if (Array.isArray(payload.arrivals)) {
    payload.arrivals.forEach((a, idx) => {
      if (a && typeof a === 'object') {
        const t = typeof a.t_s === 'number' && Number.isFinite(a.t_s) ? a.t_s : null
        if (typeof a.sensor_id === 'string') arrivalsById.set(a.sensor_id, t)
        arrivalsByIdx.set(typeof a.channel === 'number' ? a.channel : idx, t)
      }
    })
  }

  const preview = payload.waveform_preview || {}
  const fs =
    typeof preview.fs === 'number' && Number.isFinite(preview.fs) && preview.fs > 0
      ? preview.fs
      : typeof payload.fs === 'number' && Number.isFinite(payload.fs) && payload.fs > 0
        ? payload.fs
        : null

  const rawChannels = Array.isArray(preview.channels)
    ? preview.channels
    : Array.isArray(payload.waveform_preview)
      ? payload.waveform_preview
      : []

  const channelCount = Math.max(rawChannels.length, sensors.length)
  const channels = []
  for (let i = 0; i < channelCount; i++) {
    const sensor = sensors[i] || null
    const rawCh = rawChannels[i]
    const samples = Array.isArray(rawCh)
      ? rawCh
      : Array.isArray(rawCh?.samples)
        ? rawCh.samples
        : []
    const cleanSamples = samples.filter((v) => typeof v === 'number' && Number.isFinite(v))
    const sensorId =
      (typeof rawCh?.sensor_id === 'string' && rawCh.sensor_id) ||
      sensor?.id ||
      `CH-${String(i + 1).padStart(2, '0')}`

    const arrivalS = arrivalsById.has(sensorId)
      ? arrivalsById.get(sensorId)
      : arrivalsByIdx.has(i)
        ? arrivalsByIdx.get(i)
        : null

    channels.push({
      index: i,
      sensorId,
      samples: cleanSamples,
      empty: cleanSamples.length === 0,
      fs,
      arrivalS,
      snrDb:
        typeof rawCh?.snr_db === 'number' && Number.isFinite(rawCh.snr_db)
          ? rawCh.snr_db
          : null,
      quality: typeof rawCh?.quality === 'string' ? rawCh.quality : null,
    })
  }

  const rawEst = payload.estimate
  const estPos = rawEst && isValidCoord3(rawEst.pos || rawEst.xyz) ? [...(rawEst.pos || rawEst.xyz)] : null
  const canPlotSource = decisionInfo.decision === DECISION_ENUM.SURVIVOR_CANDIDATE && estPos !== null

  const ellipsoidAxes =
    rawEst && isValidCoord3(rawEst.ellipsoid_axes) ? [...rawEst.ellipsoid_axes] : null
  const ellipsoidQuat =
    rawEst && isValidQuat4(rawEst.ellipsoid_quat) ? [...rawEst.ellipsoid_quat] : [0, 0, 0, 1]

  const estimate = canPlotSource
    ? {
        pos: estPos,
        ellipsoidAxes,
        ellipsoidQuat,
        surfaceRefZ:
          typeof rawEst?.surface_z === 'number' && Number.isFinite(rawEst.surface_z)
            ? rawEst.surface_z
            : null,
      }
    : null

  const cloud = canPlotSource ? normalizeCloudPoints(payload.cloud) : []
  const rules = normalizeRules(payload.rules)

  const euclideanErrorM =
    estPos && isValidCoord3(groundTruthPos) ? computeEuclideanError(estPos, groundTruthPos) : null

  const estimatedDepthM =
    estimate && estimate.surfaceRefZ !== null
      ? Math.max(0, estimate.surfaceRefZ - estimate.pos[2])
      : null

  const activeSensors = sensors.filter((s) => s.availability === 'active').length
  const unavailableSensors = sensors.length - activeSensors

  return {
    valid: true,
    error: null,
    decisionInfo,
    sensors,
    channels,
    fs,
    estimate,
    cloud,
    rules,
    provenance: payload.provenance?.tag || payload.provenance || 'LIVE',
    assumptions: Array.isArray(payload.assumptions) ? payload.assumptions : [],
    metrics: {
      estimatedPos: estPos,
      groundTruthPos: isValidCoord3(groundTruthPos) ? [...groundTruthPos] : null,
      euclideanErrorM,
      estimatedDepthM,
      ellipsoidAxes,
      processingTimeMs,
      activeSensors: sensors.length > 0 ? activeSensors : null,
      unavailableSensors: sensors.length > 0 ? unavailableSensors : null,
      decision: decisionInfo.decision,
      decoyRejected: decisionInfo.decision === DECISION_ENUM.DECOY_REJECTED,
      snrDb:
        typeof payload.snr_db === 'number' && Number.isFinite(payload.snr_db)
          ? payload.snr_db
          : null,
    },
  }
}
