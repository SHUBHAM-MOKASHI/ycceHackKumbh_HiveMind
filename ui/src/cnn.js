// CNN Concrete Defect Inspection Adapter aligned with models/defect_cnn/API_CONTRACT.md (v1.0).
// Does not implement scientific CNN inference in JavaScript.
// Never derives probabilities or slab bearing capacity from uncalibrated model scores.

export const ALLOWED_IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png']
export const MAX_IMAGE_BYTES = 20 * 1024 * 1024 // 20 MB

export const CNN_PREDICTION_STATUS = Object.freeze({
  OK: 'OK',
  UNCERTAIN: 'UNCERTAIN',
  UNCALIBRATED: 'UNCALIBRATED',
  UNKNOWN: 'UNKNOWN',
  NOT_COMPUTABLE: 'NOT_COMPUTABLE',
})

// Kept for backward compatibility
export const CNN_INFERENCE_STATUS = CNN_PREDICTION_STATUS

export const CNN_MODEL_LIFECYCLE = Object.freeze({
  ARCHITECTURE_IMPLEMENTED: 'Model architecture implemented',
  SYNTHETIC_SMOKE_TRAINED: 'Model trained on synthetic smoke data',
  REAL_WORLD_TRAINED: 'Real-world model trained',
  REAL_WORLD_VALIDATED: 'Evaluated on a held-out dataset test split (not field-validated)',
  UNAVAILABLE: 'Model unavailable (no verified structural defect dataset)',
})

const VALID_STATUSES = new Set(Object.values(CNN_PREDICTION_STATUS))

export function validateDefectImageFile(file) {
  if (!file) return { valid: false, error: 'No image file selected.' }
  const lower = String(file.name || '').toLowerCase()
  if (!ALLOWED_IMAGE_EXTENSIONS.some((ext) => lower.endsWith(ext))) {
    return {
      valid: false,
      error: `Unsupported image format "${file.name}". Allowed: ${ALLOWED_IMAGE_EXTENSIONS.join(', ')}`,
    }
  }
  if (file.size === 0) return { valid: false, error: 'Selected image file is empty.' }
  if (file.size > MAX_IMAGE_BYTES) {
    return { valid: false, error: 'Image file exceeds 20 MB limit.' }
  }
  return { valid: true, error: null }
}

/**
 * Classifies model readiness/lifecycle state from data_provenance and prediction_status.
 */
export function classifyCnnLifecycle(payload) {
  if (!payload || payload.prediction_status === CNN_PREDICTION_STATUS.UNKNOWN) {
    return CNN_MODEL_LIFECYCLE.UNAVAILABLE
  }
  const prov = payload.data_provenance
  if (prov && prov.synthetic_smoke === true) {
    return CNN_MODEL_LIFECYCLE.SYNTHETIC_SMOKE_TRAINED
  }
  if (prov && prov.synthetic_smoke === false && prov.checkpoint_sha256) {
    return payload.prediction_status === CNN_PREDICTION_STATUS.OK && payload.thresholds
      ? CNN_MODEL_LIFECYCLE.REAL_WORLD_VALIDATED
      : CNN_MODEL_LIFECYCLE.REAL_WORLD_TRAINED
  }
  return CNN_MODEL_LIFECYCLE.ARCHITECTURE_IMPLEMENTED
}

/**
 * Normalizes a models.defect_cnn.inference.infer_image response strictly per API_CONTRACT.md.
 */
export function normalizeCnnDefectResponse(payload) {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    return {
      valid: false,
      error: 'Invalid CNN defect response: expected JSON object.',
      predictionStatus: CNN_PREDICTION_STATUS.NOT_COMPUTABLE,
      statusHeadline: 'Input missing or invalid image.',
      statusReason: 'Malformed inference payload.',
      modelVersion: 'UNAVAILABLE',
      lifecycleState: CNN_MODEL_LIFECYCLE.UNAVAILABLE,
      isSyntheticSmoke: false,
      classes: [],
      predictedLabels: null,
      inputWarnings: [],
      modelLimitations: ['Visible observation only. Cannot infer slab bearing capacity.'],
      executionMode: null,
      dataProvenance: null,
      structuralUse: 'VISIBLE_OBSERVATION_ONLY',
      slabBearingCapacity: 'NOT_COMPUTABLE',
    }
  }

  const status = VALID_STATUSES.has(payload.prediction_status)
    ? payload.prediction_status
    : CNN_PREDICTION_STATUS.NOT_COMPUTABLE

  const statusReason =
    typeof payload.status_reason === 'string' && payload.status_reason.trim()
      ? payload.status_reason.trim()
      : 'No status reason provided.'

  const statusHeadlineMap = {
    [CNN_PREDICTION_STATUS.OK]: 'Visible observations — engineer review required.',
    [CNN_PREDICTION_STATUS.UNCERTAIN]: 'Uncertain. Engineer review required. Never interpret as no defect.',
    [CNN_PREDICTION_STATUS.UNCALIBRATED]: 'Uncalibrated scores only — no thresholded labels.',
    [CNN_PREDICTION_STATUS.UNKNOWN]: 'Model unavailable. No prediction.',
    [CNN_PREDICTION_STATUS.NOT_COMPUTABLE]: statusReason,
  }

  const scores = payload.model_scores_uncalibrated || null
  const decisions = payload.class_decisions || null
  const thresholds = payload.thresholds || null
  const bands = payload.uncertain_bands || null

  const classNames = new Set([
    ...Object.keys(scores || {}),
    ...Object.keys(decisions || {}),
    ...Object.keys(thresholds || {}),
  ])

  const classes = []
  for (const name of classNames) {
    const rawScore = scores && typeof scores[name] === 'number' && Number.isFinite(scores[name]) ? scores[name] : null
    const rawThresh = thresholds && typeof thresholds[name] === 'number' && Number.isFinite(thresholds[name]) ? thresholds[name] : null
    const rawBand = Array.isArray(bands?.[name]) && bands[name].length === 2 ? bands[name] : null
    // Per contract: UNCALIBRATED and UNKNOWN must not display thresholded labels
    const decision =
      status === CNN_PREDICTION_STATUS.UNCALIBRATED || status === CNN_PREDICTION_STATUS.UNKNOWN
        ? null
        : decisions?.[name] ?? null

    classes.push({
      name,
      scoreUncalibrated: rawScore,
      threshold: rawThresh,
      uncertainBand: rawBand,
      decision,
    })
  }

  const predictedLabels =
    status === CNN_PREDICTION_STATUS.OK || status === CNN_PREDICTION_STATUS.UNCERTAIN
      ? Array.isArray(payload.predicted_labels)
        ? payload.predicted_labels
        : null
      : null

  const dataProvenance = payload.data_provenance && typeof payload.data_provenance === 'object' ? payload.data_provenance : null
  const isSyntheticSmoke = Boolean(dataProvenance?.synthetic_smoke)

  return {
    valid: true,
    error: null,
    imageIdentifier: payload.image_identifier || null,
    modelVersion: typeof payload.model_version === 'string' ? payload.model_version : 'UNKNOWN',
    predictionStatus: status,
    statusHeadline: statusHeadlineMap[status],
    statusReason,
    lifecycleState: classifyCnnLifecycle(payload),
    isSyntheticSmoke,
    classes,
    predictedLabels,
    inputWarnings: Array.isArray(payload.input_warnings) ? payload.input_warnings : [],
    modelLimitations: Array.isArray(payload.model_limitations)
      ? payload.model_limitations
      : ['Visible observation only. Cannot infer slab bearing capacity.'],
    executionMode: payload.execution_mode && typeof payload.execution_mode === 'object' ? payload.execution_mode : null,
    dataProvenance,
    structuralUse: payload.structural_use || 'VISIBLE_OBSERVATION_ONLY',
    slabBearingCapacity: 'NOT_COMPUTABLE',
  }
}
