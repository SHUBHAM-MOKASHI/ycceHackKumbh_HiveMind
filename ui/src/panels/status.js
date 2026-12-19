import {
  EXECUTION_MODES,
  INPUT_PROVENANCE,
  NETCHECK_LABELS,
  NETCHECK_STATES,
  checkNetworkIsolation,
} from '../api.js'

export const HEALTH_STATUS = Object.freeze({
  READY: 'READY',
  UNAVAILABLE: 'UNAVAILABLE',
  UNKNOWN: 'UNKNOWN',
  NOT_TESTED: 'NOT TESTED',
  NOT_VERIFIED: 'NOT VERIFIED',
})

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

function badgeClassForState(state) {
  if (state === NETCHECK_STATES.OFFLINE_ISOLATED) return 'netcheck-isolated'
  if (state === NETCHECK_STATES.NETWORK_DETECTED) return 'netcheck-online'
  return 'netcheck-unknown'
}

/**
 * Pure helper computing the System Health summary rows from verifiable state.
 * Never fabricates engine readiness or build metadata.
 */
export function buildHealthSummary({
  netcheck,
  executionMode,
  operatingMode,
  inputProvenance,
  sceneAvailable,
  availableDatasets = 0,
  totalDatasets = 6,
  detectionEngineReady = null,
  structuralEngineReady = null,
  routingEngineReady = null,
  lastAttemptedCheckAt = null,
  lastSuccessfulCheckAt = null,
  gitHash = null,
  runId = null,
}) {
  const backendReachable = Boolean(netcheck?.reachable)
  const backendStatus = netcheck?.mockSkipped
    ? HEALTH_STATUS.NOT_TESTED
    : backendReachable
      ? HEALTH_STATUS.READY
      : HEALTH_STATUS.UNAVAILABLE

  const engineStatus = (flag) => {
    if (netcheck?.mockSkipped) return HEALTH_STATUS.NOT_TESTED
    if (!backendReachable) return HEALTH_STATUS.UNAVAILABLE
    if (flag === true) return HEALTH_STATUS.READY
    if (flag === false) return HEALTH_STATUS.UNAVAILABLE
    return HEALTH_STATUS.NOT_VERIFIED
  }

  return [
    { label: 'Frontend status', value: HEALTH_STATUS.READY },
    { label: 'Backend connectivity', value: backendStatus },
    { label: 'Network isolation', value: netcheck?.label || NETCHECK_LABELS[NETCHECK_STATES.NETWORK_STATUS_UNKNOWN] },
    { label: 'Execution mode', value: executionMode || operatingMode || EXECUTION_MODES.NOT_EXECUTED },
    { label: 'Input provenance', value: inputProvenance || INPUT_PROVENANCE.UNKNOWN },
    { label: 'Scene availability', value: sceneAvailable ? HEALTH_STATUS.READY : HEALTH_STATUS.UNAVAILABLE },
    { label: 'Test datasets', value: `${availableDatasets} / ${totalDatasets} READY` },
    { label: 'Detection engine', value: engineStatus(detectionEngineReady) },
    { label: 'Structural engine', value: engineStatus(structuralEngineReady) },
    { label: 'Routing engine', value: engineStatus(routingEngineReady) },
    { label: 'Last attempted check', value: lastAttemptedCheckAt || 'Never' },
    { label: 'Last successful check', value: lastSuccessfulCheckAt || 'Never' },
    { label: 'Build / Git hash', value: gitHash || HEALTH_STATUS.UNKNOWN },
    { label: 'Current run ID', value: runId || HEALTH_STATUS.NOT_TESTED },
  ]
}

/**
 * Owns /api/netcheck polling (10 s interval), prevents overlapping requests,
 * updates the topbar badge, and renders the System Health panel.
 */
export function createStatusController({
  badgeEl,
  healthRootEl,
  intervalMs = 10000,
  mockMode = false,
  checkFn = checkNetworkIsolation,
  getContext = () => ({}),
  onReachabilityChange = null,
}) {
  let inFlight = false
  let disposed = false
  let activeAbort = null
  let lastAttemptedCheckAt = null
  let lastSuccessfulCheckAt = null
  let lastResult = {
    state: NETCHECK_STATES.CHECKING,
    label: NETCHECK_LABELS[NETCHECK_STATES.CHECKING],
    reachable: false,
    isolated: null,
    mockSkipped: mockMode,
  }

  function applyBadge(state, label) {
    if (!badgeEl) return
    badgeEl.classList.remove('netcheck-isolated', 'netcheck-online', 'netcheck-unknown')
    badgeEl.classList.add(badgeClassForState(state))
    badgeEl.textContent = label
  }

  function renderHealth() {
    if (!healthRootEl) return
    healthRootEl.replaceChildren()

    const ctx = getContext()
    const rows = buildHealthSummary({
      netcheck: lastResult,
      executionMode: ctx.executionMode,
      operatingMode: ctx.operatingMode,
      inputProvenance: ctx.inputProvenance,
      sceneAvailable: ctx.sceneAvailable,
      availableDatasets: ctx.availableDatasets,
      totalDatasets: ctx.totalDatasets,
      detectionEngineReady: ctx.detectionEngineReady,
      structuralEngineReady: ctx.structuralEngineReady,
      routingEngineReady: ctx.routingEngineReady,
      lastAttemptedCheckAt,
      lastSuccessfulCheckAt,
      gitHash: lastResult?.gitHash || ctx.gitHash || null,
      runId: lastResult?.runId || ctx.runId || null,
    })

    const kv = el('dl', 'kv small')
    for (const row of rows) {
      const ddClass =
        row.value === HEALTH_STATUS.READY || row.value === NETCHECK_LABELS[NETCHECK_STATES.OFFLINE_ISOLATED]
          ? 'status-ok'
          : row.value === NETCHECK_LABELS[NETCHECK_STATES.NETWORK_DETECTED]
            ? 'status-warn'
            : null
      kv.append(el('dt', null, row.label), el('dd', ddClass, row.value))
    }
    healthRootEl.append(kv)

    if (lastResult?.reason) {
      healthRootEl.append(el('p', 'small muted health-reason', lastResult.reason))
    }

    const retryBtn = el('button', 'button', inFlight ? 'Checking...' : 'Retry network check')
    retryBtn.type = 'button'
    retryBtn.disabled = inFlight
    retryBtn.addEventListener('click', () => {
      runCheck()
    })
    healthRootEl.append(retryBtn)
  }

  let consecutiveFailures = 0

  async function runCheck() {
    if (disposed || inFlight) return lastResult
    inFlight = true
    activeAbort = new AbortController()
    lastAttemptedCheckAt = new Date().toISOString()

    applyBadge(NETCHECK_STATES.CHECKING, NETCHECK_LABELS[NETCHECK_STATES.CHECKING])
    renderHealth()

    try {
      let res = await checkFn({ signal: activeAbort.signal, mockMode })
      if (disposed) return res
      const wasReachable = Boolean(lastResult?.reachable)
      // A busy backend (e.g. a running simulation) can miss one health check. Keep it reachable
      // until two checks in a row fail, so panels do not flip to "unavailable" mid-run.
      if (!res?.reachable && wasReachable && !mockMode) {
        consecutiveFailures += 1
        if (consecutiveFailures < 2) {
          res = { ...res, reachable: true, reason: `${res?.reason || 'Health check failed'} (one missed check; still treated as reachable)` }
        }
      } else if (res?.reachable) {
        consecutiveFailures = 0
      }
      lastResult = res
      if (onReachabilityChange && Boolean(res?.reachable) !== wasReachable) {
        queueMicrotask(() => {
          if (!disposed) onReachabilityChange(Boolean(res?.reachable))
        })
      }
      if (res.reachable && res.checkedAt && res.state !== NETCHECK_STATES.NETWORK_STATUS_UNKNOWN) {
        lastSuccessfulCheckAt = res.checkedAt
      }
      applyBadge(res.state, res.label)
      return res
    } finally {
      inFlight = false
      activeAbort = null
      if (!disposed) renderHealth()
    }
  }

  const timerId = mockMode ? null : setInterval(runCheck, intervalMs)
  runCheck()

  return {
    refresh: runCheck,
    renderHealth,
    getState: () => lastResult,
    dispose() {
      disposed = true
      if (timerId !== null) clearInterval(timerId)
      if (activeAbort) activeAbort.abort()
    },
  }
}
