import test from 'node:test'
import assert from 'node:assert/strict'
import {
  EXECUTION_MODES,
  INPUT_PROVENANCE,
  NETCHECK_LABELS,
  NETCHECK_STATES,
  checkNetworkIsolation,
  isMockMode,
} from '../src/api.js'
import { HEALTH_STATUS, buildHealthSummary } from '../src/panels/status.js'
import { evaluateScenarioReadiness } from '../src/lab/view.js'
import { DEMO_BLOCKS } from '../src/demo-scene.js'

async function withMockFetch(fn, run) {
  const original = globalThis.fetch
  globalThis.fetch = fn
  try {
    return await run()
  } finally {
    globalThis.fetch = original
  }
}

test('1. Valid offline-isolated response returns OFFLINE_ISOLATED', async () => {
  const res = await withMockFetch(
    async () =>
      new Response(JSON.stringify({ isolated: true, dns_ok: false, outbound_ok: false }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    () => checkNetworkIsolation({ mockMode: false }),
  )
  assert.equal(res.state, NETCHECK_STATES.OFFLINE_ISOLATED)
  assert.equal(res.label, NETCHECK_LABELS[NETCHECK_STATES.OFFLINE_ISOLATED])
  assert.equal(res.isolated, true)
  assert.equal(res.reachable, true)
})

test('2. Network detected response returns NETWORK_DETECTED', async () => {
  const res = await withMockFetch(
    async () =>
      new Response(JSON.stringify({ isolated: false, dns_ok: true, outbound_ok: true }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    () => checkNetworkIsolation({ mockMode: false }),
  )
  assert.equal(res.state, NETCHECK_STATES.NETWORK_DETECTED)
  assert.equal(res.label, 'NETWORK DETECTED')
  assert.equal(res.isolated, false)
})

test('3. Backend unavailable returns BACKEND_UNAVAILABLE and never OFFLINE_ISOLATED', async () => {
  const res = await withMockFetch(
    async () => {
      throw new TypeError('fetch failed')
    },
    () => checkNetworkIsolation({ mockMode: false }),
  )
  assert.equal(res.state, NETCHECK_STATES.BACKEND_UNAVAILABLE)
  assert.equal(res.label, 'BACKEND UNAVAILABLE')
  assert.notEqual(res.isolated, true)
})

test('4. Malformed response returns NETWORK_STATUS_UNKNOWN', async () => {
  const res = await withMockFetch(
    async () =>
      new Response(JSON.stringify({ status: 'ok' }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    () => checkNetworkIsolation({ mockMode: false }),
  )
  assert.equal(res.state, NETCHECK_STATES.NETWORK_STATUS_UNKNOWN)
  assert.equal(res.label, 'NETWORK STATUS UNKNOWN')
})

test('5. Request timeout returns NETWORK_STATUS_UNKNOWN without hanging', async () => {
  const res = await withMockFetch(
    (_url, opts) =>
      new Promise((_, reject) => {
        opts.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
      }),
    () => checkNetworkIsolation({ mockMode: false, timeoutMs: 25 }),
  )
  assert.equal(res.state, NETCHECK_STATES.NETWORK_STATUS_UNKNOWN)
  assert.match(res.reason, /timed out/i)
})

test('6. Backend recovery transitions from BACKEND_UNAVAILABLE to OFFLINE_ISOLATED', async () => {
  let attempt = 0
  await withMockFetch(
    async () => {
      attempt += 1
      if (attempt === 1) throw new TypeError('connection refused')
      return new Response(JSON.stringify({ isolated: true, dns_ok: false, outbound_ok: false }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      })
    },
    async () => {
      const first = await checkNetworkIsolation({ mockMode: false })
      assert.equal(first.state, NETCHECK_STATES.BACKEND_UNAVAILABLE)
      const second = await checkNetworkIsolation({ mockMode: false })
      assert.equal(second.state, NETCHECK_STATES.OFFLINE_ISOLATED)
    },
  )
})

test('7. Mock mode (?mock=1) makes zero live backend requests', async () => {
  assert.equal(isMockMode('?mock=1'), true)
  let called = false
  const res = await withMockFetch(
    async () => {
      called = true
      return new Response('{}')
    },
    () => checkNetworkIsolation({ mockMode: true }),
  )
  assert.equal(called, false)
  assert.equal(res.mockSkipped, true)
  assert.equal(res.state, NETCHECK_STATES.NETWORK_STATUS_UNKNOWN)
})

test('8. Evaluation Lab readiness blocks execution when datasets or backend are missing', () => {
  const missingDataset = evaluateScenarioReadiness({
    datasetAvailable: false,
    missingFixtures: ['/fixtures/tc01_detection_input.json'],
    backendReachable: true,
    mockMode: false,
  })
  assert.equal(missingDataset.ready, false)
  assert.match(missingDataset.missing[0], /tc01_detection_input/)

  const missingBackend = evaluateScenarioReadiness({
    datasetAvailable: true,
    datasetValid: true,
    backendReachable: false,
    mockMode: false,
  })
  assert.equal(missingBackend.ready, false)
  assert.match(missingBackend.missing[0], /Backend computation interface unavailable/)

  const unverifiedEngine = evaluateScenarioReadiness({
    datasetAvailable: true,
    datasetValid: true,
    backendReachable: true,
    engineReady: null,
    mockMode: false,
  })
  assert.equal(unverifiedEngine.ready, false)
  assert.equal(unverifiedEngine.statusLabel, 'NOT VERIFIED')
})

test('9. System health summary separates execution mode, provenance, and timestamps', () => {
  assert.equal(DEMO_BLOCKS.length, 5)
  const rows = buildHealthSummary({
    netcheck: {
      state: NETCHECK_STATES.OFFLINE_ISOLATED,
      label: 'OFFLINE — ISOLATED',
      reachable: true,
    },
    executionMode: EXECUTION_MODES.LIVE,
    inputProvenance: INPUT_PROVENANCE.SYNTHETIC_BENCH,
    sceneAvailable: true,
    availableDatasets: 0,
    totalDatasets: 6,
    lastAttemptedCheckAt: '2026-12-18T11:00:00Z',
    lastSuccessfulCheckAt: '2026-12-18T11:00:00Z',
  })
  const byLabel = Object.fromEntries(rows.map((r) => [r.label, r.value]))
  assert.equal(byLabel['Frontend status'], HEALTH_STATUS.READY)
  assert.equal(byLabel['Backend connectivity'], HEALTH_STATUS.READY)
  assert.equal(byLabel['Network isolation'], 'OFFLINE — ISOLATED')
  assert.equal(byLabel['Execution mode'], EXECUTION_MODES.LIVE)
  assert.equal(byLabel['Input provenance'], INPUT_PROVENANCE.SYNTHETIC_BENCH)
  assert.equal(byLabel['Detection engine'], HEALTH_STATUS.NOT_VERIFIED)
  assert.equal(byLabel['Last attempted check'], '2026-12-18T11:00:00Z')
  assert.equal(byLabel['Last successful check'], '2026-12-18T11:00:00Z')
})

test('10. Contradictory /api/netcheck payload returns NETWORK_STATUS_UNKNOWN', async () => {
  const res = await withMockFetch(
    async () =>
      new Response(JSON.stringify({ isolated: true, dns_ok: true, outbound_ok: false }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    () => checkNetworkIsolation({ mockMode: false }),
  )
  assert.equal(res.state, NETCHECK_STATES.NETWORK_STATUS_UNKNOWN)
  assert.match(res.reason, /Contradictory/i)
})
