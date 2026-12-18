// Centralized API client for SUB-SURFACE.
// Uses only documented endpoints from docs/IMPLEMENTATION_PLAN_v3.md §4.6 and ISH.md.
// Never invents undocumented endpoints or fabricates scientific outputs.

export const API_ENDPOINTS = Object.freeze({
  HEALTH: '/api/health',
  NETCHECK: '/api/netcheck',
  DEFECTS: '/api/defects',
  DETECT: '/api/detect',
  REMOVE: '/api/remove',
  STRUCTURAL: '/api/structural',
  SHORING: '/api/shoring',
  ROUTE: '/api/route',
  SCENES: '/api/scenes',
  SCENES_GENERATE: '/api/scenes/generate',
  SCENES_IMPORT: '/api/scenes/import',
  SYSTEM_STATUS: '/api/system/status',
})

// Simulation-backed calls run PyBullet in a local subprocess and take seconds to minutes.
export const LONG_TIMEOUTS_MS = Object.freeze({
  REMOVE: 60000,
  STRUCTURAL: 60000,
  SHORING: 180000,
  ROUTE: 120000,
  GENERATE: 120000,
  VOIDS: 120000,
  KEYSTONES: 600000,
})

export const NETCHECK_STATES = Object.freeze({
  OFFLINE_ISOLATED: 'OFFLINE_ISOLATED',
  NETWORK_DETECTED: 'NETWORK_DETECTED',
  NETWORK_STATUS_UNKNOWN: 'NETWORK_STATUS_UNKNOWN',
  BACKEND_UNAVAILABLE: 'BACKEND_UNAVAILABLE',
  CHECKING: 'CHECKING',
})

export const NETCHECK_LABELS = Object.freeze({
  [NETCHECK_STATES.OFFLINE_ISOLATED]: 'OFFLINE — ISOLATED',
  [NETCHECK_STATES.NETWORK_DETECTED]: 'NETWORK DETECTED',
  [NETCHECK_STATES.NETWORK_STATUS_UNKNOWN]: 'NETWORK STATUS UNKNOWN',
  [NETCHECK_STATES.BACKEND_UNAVAILABLE]: 'BACKEND UNAVAILABLE',
  [NETCHECK_STATES.CHECKING]: 'CHECKING NETWORK STATUS',
})

export const EXECUTION_MODES = Object.freeze({
  LIVE: 'LIVE COMPUTATION',
  FIXTURE_REPLAY: 'FIXTURE REPLAY',
  NOT_EXECUTED: 'NOT EXECUTED',
})

export const INPUT_PROVENANCE = Object.freeze({
  SYNTHETIC_BENCH: 'SYNTHETIC-BENCH',
  JUDGE_UPLOAD: 'JUDGE UPLOAD',
  TEAM_BENCHMARK: 'TEAM BENCHMARK',
  LIVE_SENSOR_INPUT: 'LIVE SENSOR INPUT',
  UNKNOWN: 'UNKNOWN',
})

// Kept for backward compatibility with Step F imports
export const OPERATING_MODES = EXECUTION_MODES

export function isMockMode(search = typeof window !== 'undefined' ? window.location?.search : '') {
  try {
    return new URLSearchParams(search || '').get('mock') === '1'
  } catch {
    return false
  }
}

export class BackendError extends Error {
  constructor(kind, message, status = null, payload = null) {
    super(message)
    this.name = 'BackendError'
    this.kind = kind // 'BACKEND_UNAVAILABLE' | 'NOT_COMPUTABLE' | 'TIMEOUT' | 'INVALID_RESPONSE' | 'HTTP_ERROR'
    this.status = status
    this.payload = payload
  }
}

async function fetchWithTimeout(url, options = {}, timeoutMs = 10000) {
  const controller = new AbortController()
  const externalSignal = options.signal
  let timedOut = false

  const onExternalAbort = () => controller.abort()
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort()
    else externalSignal.addEventListener('abort', onExternalAbort, { once: true })
  }

  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)

  try {
    return await fetch(url, { ...options, signal: controller.signal })
  } catch (err) {
    if (timedOut) {
      throw new BackendError('TIMEOUT', `Request to ${url} timed out after ${timeoutMs} ms.`)
    }
    throw err
  } finally {
    clearTimeout(timer)
    if (externalSignal) externalSignal.removeEventListener('abort', onExternalAbort)
  }
}

async function requestJson(url, options = {}, timeoutMs = 15000) {
  let response
  try {
    response = await fetchWithTimeout(url, options, timeoutMs)
  } catch (err) {
    if (err instanceof BackendError) throw err
    throw new BackendError(
      'BACKEND_UNAVAILABLE',
      `Local backend unreachable at ${url}: ${err instanceof Error ? err.message : String(err)}`,
    )
  }

  let payload = null
  const contentType = response.headers?.get?.('content-type') || ''
  if (contentType.includes('application/json')) {
    try {
      payload = await response.json()
    } catch {
      throw new BackendError('INVALID_RESPONSE', `Invalid JSON returned by ${url}.`, response.status)
    }
  } else {
    const text = typeof response.text === 'function' ? await response.text().catch(() => '') : ''
    if (text) {
      try {
        payload = JSON.parse(text)
      } catch {
        payload = { reason: text.slice(0, 300) }
      }
    }
  }

  if (response.status === 422 || payload?.status === 'NOT_COMPUTABLE' || payload?.decision === 'NOT COMPUTABLE') {
    throw new BackendError(
      'NOT_COMPUTABLE',
      payload?.reason || `Backend returned NOT COMPUTABLE (HTTP ${response.status})`,
      response.status,
      payload,
    )
  }

  if (response.status === 404 || response.status === 502 || response.status === 503) {
    throw new BackendError(
      'BACKEND_UNAVAILABLE',
      payload?.reason || `Backend endpoint ${url} unavailable (HTTP ${response.status})`,
      response.status,
      payload,
    )
  }

  if (!response.ok) {
    throw new BackendError(
      'HTTP_ERROR',
      payload?.reason || `Request to ${url} failed with HTTP ${response.status}`,
      response.status,
      payload,
    )
  }

  return payload
}

/**
 * Polls /api/netcheck.
 * Never returns OFFLINE_ISOLATED on failure or timeout, and never makes live requests in mock mode.
 */
export async function checkNetworkIsolation({ signal, timeoutMs = 3000, mockMode = isMockMode() } = {}) {
  if (mockMode) {
    return {
      state: NETCHECK_STATES.NETWORK_STATUS_UNKNOWN,
      label: NETCHECK_LABELS[NETCHECK_STATES.NETWORK_STATUS_UNKNOWN],
      reachable: false,
      isolated: null,
      dnsOk: null,
      outboundOk: null,
      mockSkipped: true,
      checkedAt: null,
      reason: 'Mock mode (?mock=1) active — live backend requests disabled.',
    }
  }

  try {
    const data = await requestJson(API_ENDPOINTS.NETCHECK, { method: 'GET', signal }, timeoutMs)
    if (!data || typeof data !== 'object' || typeof data.isolated !== 'boolean') {
      return {
        state: NETCHECK_STATES.NETWORK_STATUS_UNKNOWN,
        label: NETCHECK_LABELS[NETCHECK_STATES.NETWORK_STATUS_UNKNOWN],
        reachable: true,
        isolated: null,
        dnsOk: null,
        outboundOk: null,
        checkedAt: null,
        reason: 'Malformed /api/netcheck response: missing boolean "isolated" field.',
      }
    }

    const dnsOk = typeof data.dns_ok === 'boolean' ? data.dns_ok : null
    const outboundOk = typeof data.outbound_ok === 'boolean' ? data.outbound_ok : null

    // Validate consistency between isolated, dns_ok, and outbound_ok when supplied.
    // Per SHUB.md §2: isolated = not dns_ok and not outbound_ok.
    const contradictory =
      (data.isolated === true && (dnsOk === true || outboundOk === true)) ||
      (data.isolated === false && dnsOk === false && outboundOk === false)

    if (contradictory) {
      return {
        state: NETCHECK_STATES.NETWORK_STATUS_UNKNOWN,
        label: NETCHECK_LABELS[NETCHECK_STATES.NETWORK_STATUS_UNKNOWN],
        reachable: true,
        isolated: null,
        dnsOk,
        outboundOk,
        checkedAt: null,
        reason: `Contradictory /api/netcheck payload: isolated=${data.isolated}, dns_ok=${dnsOk}, outbound_ok=${outboundOk}.`,
      }
    }

    const state = data.isolated
      ? NETCHECK_STATES.OFFLINE_ISOLATED
      : NETCHECK_STATES.NETWORK_DETECTED

    return {
      state,
      label: NETCHECK_LABELS[state],
      reachable: true,
      isolated: data.isolated,
      dnsOk,
      outboundOk,
      gitHash: typeof data.git_hash === 'string' ? data.git_hash : null,
      runId: typeof data.run_id === 'string' ? data.run_id : null,
      checkedAt: new Date().toISOString(),
      raw: data,
      reason: null,
    }
  } catch (err) {
    if (err instanceof BackendError && (err.kind === 'TIMEOUT' || err.kind === 'INVALID_RESPONSE')) {
      return {
        state: NETCHECK_STATES.NETWORK_STATUS_UNKNOWN,
        label: NETCHECK_LABELS[NETCHECK_STATES.NETWORK_STATUS_UNKNOWN],
        reachable: false,
        isolated: null,
        dnsOk: null,
        outboundOk: null,
        checkedAt: null,
        reason: err.message,
      }
    }

    return {
      state: NETCHECK_STATES.BACKEND_UNAVAILABLE,
      label: NETCHECK_LABELS[NETCHECK_STATES.BACKEND_UNAVAILABLE],
      reachable: false,
      isolated: null,
      dnsOk: null,
      outboundOk: null,
      checkedAt: null,
      reason: err instanceof Error ? err.message : String(err),
    }
  }
}

/**
 * Probes whether a local static fixture JSON exists in ui/public/fixtures/.
 * Never fabricates missing fixtures.
 */
export async function loadLocalFixture(path, signal) {
  try {
    const response = await fetchWithTimeout(path, { method: 'GET', cache: 'no-store', signal }, 5000)
    if (!response.ok) {
      return { available: false, reason: `Fixture not found (${response.status}): ${path}`, data: null }
    }
    const contentType = response.headers?.get?.('content-type') || ''
    if (!contentType.includes('application/json')) {
      return { available: false, reason: `Fixture is not JSON: ${path}`, data: null }
    }
    const data = await response.json()
    return { available: true, reason: null, data }
  } catch (err) {
    return {
      available: false,
      reason: `Failed to read fixture ${path}: ${err instanceof Error ? err.message : String(err)}`,
      data: null,
    }
  }
}

export async function postDetect(formData, signal) {
  return requestJson(API_ENDPOINTS.DETECT, { method: 'POST', body: formData, signal })
}

export async function postRemove(body, signal) {
  return requestJson(API_ENDPOINTS.REMOVE, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }, LONG_TIMEOUTS_MS.REMOVE)
}

export async function postStructural(body, signal) {
  return requestJson(API_ENDPOINTS.STRUCTURAL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }, LONG_TIMEOUTS_MS.STRUCTURAL)
}

export async function postShoring(body, signal) {
  return requestJson(API_ENDPOINTS.SHORING, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }, LONG_TIMEOUTS_MS.SHORING)
}

export async function postRoute(body, signal) {
  return requestJson(API_ENDPOINTS.ROUTE, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  }, LONG_TIMEOUTS_MS.ROUTE)
}

export async function getHealth(signal) {
  return requestJson(API_ENDPOINTS.HEALTH, { method: 'GET', signal }, 3000)
}

/**
 * Uploads a single concrete surface image to POST /api/defects using field `image`.
 * Preserves HTTP 422 / 413 structured NOT_COMPUTABLE payloads without throwing away reasons.
 */
export async function postDefectImage(file, signal) {
  const formData = new FormData()
  formData.append('image', file)
  try {
    return await requestJson(API_ENDPOINTS.DEFECTS, { method: 'POST', body: formData, signal }, 20000)
  } catch (err) {
    if (err instanceof BackendError && err.kind === 'NOT_COMPUTABLE' && err.payload) {
      return err.payload
    }
    throw err
  }
}

function sceneUrl(sceneId, suffix = '') {
  return `${API_ENDPOINTS.SCENES}/${encodeURIComponent(sceneId)}${suffix}`
}

function postJson(url, body, timeoutMs, signal) {
  return requestJson(
    url,
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}), signal },
    timeoutMs,
  )
}

/** Lists scenes stored by the local backend (data/scenes). */
export async function getScenes(signal) {
  return requestJson(API_ENDPOINTS.SCENES, { method: 'GET', signal }, 5000)
}

export async function getScene(sceneId, signal) {
  return requestJson(sceneUrl(sceneId), { method: 'GET', signal }, 10000)
}

/** Generates a synthetic collapse scene and settles it in PyBullet (SIMULATION-DERIVED). */
export async function generateScene(body, signal) {
  return postJson(API_ENDPOINTS.SCENES_GENERATE, body, LONG_TIMEOUTS_MS.GENERATE, signal)
}

export async function postExtractVoids(sceneId, body, signal) {
  return postJson(sceneUrl(sceneId, '/extract-voids'), body, LONG_TIMEOUTS_MS.VOIDS, signal)
}

export async function postKeystones(sceneId, signal) {
  return postJson(sceneUrl(sceneId, '/keystones'), {}, LONG_TIMEOUTS_MS.KEYSTONES, signal)
}

export async function getSystemStatus(signal) {
  return requestJson(API_ENDPOINTS.SYSTEM_STATUS, { method: 'GET', signal }, 5000)
}

/**
 * Uploads block JSON, OBJ/STL/PLY meshes or XYZ/CSV/PLY point clouds; the backend approximates
 * each part by a box and settles the scene (IMPORTED provenance).
 */
export async function importScene(file, { upAxis = 'z', fixedIds = '', fixGroundContact = false } = {}, signal) {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('up_axis', upAxis)
  formData.append('fixed_ids', fixedIds)
  formData.append('fix_ground_contact', String(Boolean(fixGroundContact)))
  return requestJson(API_ENDPOINTS.SCENES_IMPORT, { method: 'POST', body: formData, signal }, LONG_TIMEOUTS_MS.GENERATE)
}
