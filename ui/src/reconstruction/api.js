// Frontend adapters for the reconstruction router (reconstruction/router.py).
// Every call is same-origin (/api, proxied by Vite in development). No external hosts.

export const RECON_ENDPOINTS = Object.freeze({
  STATUS: '/api/reconstruction/status',
  DEPTH: '/api/reconstruction/depth',
  POINTCLOUD: '/api/reconstruction/pointcloud',
  SCENE_VALIDATE: '/api/reconstruction/scene/validate',
})

export class ReconstructionError extends Error {
  constructor(message, { status = null, code = 'REQUEST_FAILED' } = {}) {
    super(message)
    this.name = 'ReconstructionError'
    this.status = status
    this.code = code
  }
}

async function readError(response) {
  let detail = null
  try {
    const body = await response.json()
    detail = body?.detail ?? body
  } catch {
    detail = null
  }
  const reason = detail?.reason || detail?.message || `HTTP ${response.status}`
  const code = detail?.status || (response.status === 503 ? 'MODEL_UNAVAILABLE' : 'REQUEST_FAILED')
  return new ReconstructionError(reason, { status: response.status, code })
}

async function postFile(url, file, query = {}) {
  const qs = new URLSearchParams(query).toString()
  const fd = new FormData()
  fd.append('file', file, file.name)
  let response
  try {
    response = await fetch(qs ? `${url}?${qs}` : url, { method: 'POST', body: fd })
  } catch (err) {
    throw new ReconstructionError(
      'Local reconstruction service is not reachable. Start the backend (see README).',
      { code: 'BACKEND_UNAVAILABLE' },
    )
  }
  if (!response.ok) throw await readError(response)
  return response
}

export async function fetchStatus() {
  const response = await fetch(RECON_ENDPOINTS.STATUS, { cache: 'no-store' })
  if (!response.ok) throw await readError(response)
  return response.json()
}

/** Returns { image, depth } where depth.preview_png_base64 is display-only relative inverse depth. */
export async function runDepth(file) {
  const response = await postFile(RECON_ENDPOINTS.DEPTH, file)
  return response.json()
}

/** Returns the full JSON cloud: { metadata, positions: [[x,y,z]...], colors: [[r,g,b]...] }. */
export async function runPointCloud(file, { maxPoints = 150000, horizontalFovDeg = 60 } = {}) {
  const response = await postFile(RECON_ENDPOINTS.POINTCLOUD, file, {
    format: 'json',
    max_points: String(maxPoints),
    horizontal_fov_deg: String(horizontalFovDeg),
  })
  return response.json()
}

export async function validateSceneContract(scene) {
  const response = await fetch(RECON_ENDPOINTS.SCENE_VALIDATE, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ scene }),
  })
  if (!response.ok) throw await readError(response)
  return response.json()
}

/** Flattens the JSON cloud into typed arrays ready for BufferGeometry (no per-point objects). */
export function cloudToArrays(payload) {
  const n = payload.positions.length
  const positions = new Float32Array(n * 3)
  const colors = new Uint8Array(n * 3)
  for (let i = 0; i < n; i++) {
    const p = payload.positions[i]
    const c = payload.colors[i]
    positions[i * 3] = p[0]
    positions[i * 3 + 1] = p[1]
    positions[i * 3 + 2] = p[2]
    colors[i * 3] = c[0]
    colors[i * 3 + 1] = c[1]
    colors[i * 3 + 2] = c[2]
  }
  return { positions, colors, count: n }
}

export const SCIENTIFIC_ENDPOINTS = Object.freeze({
  STATUS: '/api/reconstruction/scientific/status',
  ROUTE: '/api/reconstruction/scientific/route',
  REMOVAL: '/api/reconstruction/scientific/removal',
  BENCHMARKS: '/api/reconstruction/scientific/benchmarks',
  EQUILIBRIUM: '/api/reconstruction/scientific/equilibrium',
  LOAD_ASSESSMENT: '/api/reconstruction/scientific/load-assessment',
  ROUTE_STRUCTURE: '/api/reconstruction/scientific/route-structure',
  REASSESS_STRUCTURAL: '/api/reconstruction/scientific/removal/reassess-structural',
  SHORING_EVALUATION: '/api/reconstruction/scientific/shoring-evaluation',
  ACOUSTIC_LOCALIZE: '/api/reconstruction/scientific/acoustic/localize',
})

/** POST JSON to a scientific endpoint. Structured errors (gates, stale revisions) become ReconstructionError. */
export async function postScientific(url, body) {
  let response
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      cache: 'no-store',
    })
  } catch {
    throw new ReconstructionError('Local scientific service is not reachable.', { code: 'BACKEND_UNAVAILABLE' })
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail ?? {}
    throw new ReconstructionError(detail.message || `HTTP ${response.status}`, {
      status: response.status,
      code: detail.code || detail.status || 'REQUEST_FAILED',
    })
  }
  return data
}

export function computeRoutes(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.ROUTE, body)
}

export function computeRouteStructure(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.ROUTE_STRUCTURE, body)
}

export function computeShoringEvaluation(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.SHORING_EVALUATION, body)
}

export function computeRemovalReassessStructural(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.REASSESS_STRUCTURAL, body)
}

export function computeLoadAssessment(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.LOAD_ASSESSMENT, body)
}

export function computeEquilibrium(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.EQUILIBRIUM, body)
}

export function localizeAcoustic(body) {
  return postScientific(SCIENTIFIC_ENDPOINTS.ACOUSTIC_LOCALIZE, body)
}

/** Engine readiness reported by the local backend (physics, route planner, equilibrium, shoring...). */
export async function fetchScientificStatus() {
  const response = await fetch(SCIENTIFIC_ENDPOINTS.STATUS, { cache: 'no-store' })
  if (!response.ok) throw await readError(response)
  return response.json()
}
