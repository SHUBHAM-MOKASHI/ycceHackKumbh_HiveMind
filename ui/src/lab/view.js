import {
  BackendError,
  EXECUTION_MODES,
  INPUT_PROVENANCE,
  loadLocalFixture,
  postDetect,
  postRemove,
  postShoring,
} from '../api.js'
import { describeDetectionDecision, evaluateRouteSafety, normalizeSensor } from '../contracts.js'
import { PRELOADED_SCENARIOS, TEST_EXECUTION_STATUS } from './scenarios.js'
import {
  computeEuclideanError,
  exportEvalReportMarkdown,
  exportMetricsCsv,
  exportResultsJson,
  validateCustomUpload,
  validateManualScenario,
} from './validation.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

function downloadText(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function formatMetric(value, suffix = '') {
  if (value === null || value === undefined || value === '') return 'NOT COMPUTABLE'
  return `${value}${suffix}`
}

function extractMetricsFromResponse(response, groundTruth = null, elapsedMs = null) {
  const desc = describeDetectionDecision(response || {})
  const est = response?.estimate?.pos || response?.estimate?.xyz || null
  const err = computeEuclideanError(est, groundTruth)

  const sensors = Array.isArray(response?.sensors)
    ? response.sensors.map((s, i) => normalizeSensor(s, i))
    : []
  const activeSensors = sensors.length
    ? sensors.filter((s) => s.availability === 'active').length
    : null
  const unavailableSensors = sensors.length
    ? sensors.filter((s) => s.availability !== 'active').length
    : null

  const routeEval = response?.route ? evaluateRouteSafety(response.route) : null

  return {
    decision: desc.decision,
    headline: desc.headline,
    reason: desc.reason,
    estimatedPos: est,
    groundTruthPos: groundTruth,
    euclideanErrorM: err,
    uncertainty: response?.estimate?.ellipsoid_axes || response?.estimate?.uncertainty || null,
    decoyRejected: desc.decision === 'DECOY REJECTED' ? 'YES' : 'NO',
    processingTimeMs: elapsedMs,
    activeSensors,
    unavailableSensors,
    maxDisplacementCm: response?.max_displacement_cm ?? null,
    keystoneClassification: response?.keystone_label ?? null,
    residualBearingCapacity: response?.residual_capacity ?? null,
    lambdaBefore: response?.lambda_before ?? response?.structural?.lambda_max ?? null,
    lambdaAfter: response?.lambda_after ?? response?.shoring?.lambda_after ?? null,
    routeLengthM: response?.route?.length_m ?? null,
    routeClearanceM: response?.route?.min_clearance_m ?? null,
    collisionCount: response?.route?.collisions ?? null,
    routeStatus: routeEval ? routeEval.status : null,
  }
}

function evaluateScenarioPass(scenario, metrics) {
  if (scenario.id === 'TC-04') {
    if (metrics.decision === 'DECOY REJECTED' || metrics.decision === 'NO SOURCE') return 'PASSED'
    if (metrics.decision === 'SURVIVOR CANDIDATE') return 'FAILED'
    return 'NOT EVALUATED'
  }
  if (scenario.id === 'TC-06') {
    const hasDisp = metrics.maxDisplacementCm !== null && metrics.maxDisplacementCm !== undefined
    const hasFos = metrics.lambdaAfter !== null && metrics.lambdaAfter !== undefined
    if (!hasDisp || !hasFos) return 'NOT EVALUATED'
    return metrics.lambdaAfter >= 2.0 ? 'PASSED' : 'FAILED'
  }
  if (scenario.parameters?.target_max_error_m !== undefined) {
    if (metrics.euclideanErrorM === null) return 'NOT EVALUATED'
    return metrics.euclideanErrorM <= scenario.parameters.target_max_error_m ? 'PASSED' : 'FAILED'
  }
  return metrics.decision && metrics.decision !== 'NOT COMPUTABLE' ? 'COMPLETED' : 'NOT EVALUATED'
}

/**
 * Evaluates whether a preloaded scenario has all prerequisites satisfied:
 * - Required local datasets exist & pass basic contract validity
 * - Required computation endpoint/engine readiness is explicitly verified (not inferred from /api/netcheck alone)
 * - Input contract compatibility is satisfied
 */
export function evaluateScenarioReadiness({
  datasetAvailable,
  datasetValid = false,
  missingFixtures = [],
  backendReachable,
  engineReady = null,
  contractCompatible = true,
  mockMode,
}) {
  const missing = []
  if (!datasetAvailable) {
    missing.push(...(missingFixtures.length > 0 ? missingFixtures : ['Required local fixture dataset missing']))
  } else if (!datasetValid) {
    missing.push('Local dataset failed contract validity check')
  }

  if (!contractCompatible) {
    missing.push('Input contract incompatible with current scenario requirements')
  }

  if (mockMode) {
    missing.push('Mock mode (?mock=1) active — live backend computation disabled')
  } else if (!backendReachable) {
    missing.push('Backend computation interface unavailable (/api/*)')
  } else if (engineReady !== true) {
    missing.push('Computation engine readiness NOT VERIFIED (backend reachable, engine unverified)')
  }

  const statusLabel =
    missing.length === 0
      ? 'READY'
      : backendReachable && datasetAvailable && engineReady !== true
        ? 'NOT VERIFIED'
        : 'PENDING PREREQUISITES'

  return {
    ready: missing.length === 0,
    statusLabel,
    missing,
  }
}

/**
 * Mounts the Offline Test & Evaluation Lab inside `root`.
 */
export function mountEvaluationLab(
  root,
  { getNetworkLabel, isBackendReachable = () => false, isMock = () => false, onDatasetsChecked, onInspectResult } = {},
) {
  root.replaceChildren()

  const state = {
    mode: 'preloaded', // 'preloaded' | 'upload' | 'builder'
    isRunning: false,
    batchCancelled: false,
    batchProgress: null,
    fixtureAvailability: new Map(),
    runs: [],
    latestRun: null,
    batchSummary: null,
    builder: {
      sourcePresent: true,
      sourceX: 0.5,
      sourceY: -0.5,
      sourceZ: -2.0,
      depthM: 2.0,
      snrDb: -5,
      noiseType: 'ambient_rubble',
      seed: 42,
      rescuerLoadN: 1962,
      removeBlockId: 'DEMO-K01',
      shoringEnabled: true,
      entryPos: [-3.0, -2.0, 1.0],
      minClearanceM: 0.3,
      sensors: [
        { id: 'S-01', pos: [-2, -2, 1.2], availability: 'active', uncertaintyM: 0.0 },
        { id: 'S-02', pos: [2, -2, 1.2], availability: 'active', uncertaintyM: 0.0 },
        { id: 'S-03', pos: [2, 2, 1.2], availability: 'active', uncertaintyM: 0.0 },
        { id: 'S-04', pos: [-2, 2, 1.2], availability: 'active', uncertaintyM: 0.0 },
        { id: 'S-05', pos: [0, -2.5, 1.0], availability: 'active', uncertaintyM: 0.0 },
        { id: 'S-06', pos: [0, 2.5, 1.0], availability: 'active', uncertaintyM: 0.0 },
      ],
    },
  }

  const header = el('div', 'lab-header')
  const titleWrap = el('div')
  titleWrap.append(
    el('h2', 'lab-title', 'Offline Test & Evaluation Lab'),
    el(
      'p',
      'muted small',
      'Execute preloaded evaluation scenarios, validate unseen judge files, or configure synthetic inputs locally.',
    ),
  )

  const modeTabs = el('div', 'lab-tabs')
  modeTabs.setAttribute('role', 'tablist')
  const tabDefs = [
    { id: 'preloaded', label: '1. Preloaded Test Cases' },
    { id: 'upload', label: '2. Upload Custom Test' },
    { id: 'builder', label: '3. Manual Synthetic Builder' },
  ]
  const tabButtons = new Map()
  for (const tab of tabDefs) {
    const btn = el('button', 'lab-tab', tab.label)
    btn.type = 'button'
    btn.setAttribute('role', 'tab')
    btn.addEventListener('click', () => {
      state.mode = tab.id
      render()
    })
    tabButtons.set(tab.id, btn)
    modeTabs.append(btn)
  }

  header.append(titleWrap, modeTabs)

  const body = el('div', 'lab-body')
  const mainCol = el('div', 'lab-main')
  const sideCol = el('aside', 'lab-side')
  body.append(mainCol, sideCol)
  root.append(header, body)

  async function probeFixtures() {
    let availableCount = 0
    for (const scenario of PRELOADED_SCENARIOS) {
      const checks = await Promise.all(
        scenario.requiredFixtures.map((path) => loadLocalFixture(path)),
      )
      const missing = checks.filter((c) => !c.available).map((c) => c.reason)
      const available = missing.length === 0
      const datasetValid =
        available && checks.every((c) => c.data && typeof c.data === 'object' && !Array.isArray(c.data))
      if (available && datasetValid) availableCount += 1
      state.fixtureAvailability.set(scenario.id, {
        available,
        datasetValid,
        missing,
        fixtures: checks.map((c) => c.data),
      })
    }
    if (onDatasetsChecked) onDatasetsChecked(availableCount, PRELOADED_SCENARIOS.length)
    render()
  }

  async function executePreloadedScenario(scenario) {
    const avail = state.fixtureAvailability.get(scenario.id)
    const timestamp = new Date().toISOString()

    if (!avail || !avail.available) {
      const run = {
        testId: scenario.id,
        name: scenario.name,
        provenance: scenario.provenance,
        timestamp,
        parameters: scenario.parameters,
        expectedBehaviour: scenario.expectedBehaviour,
        status: TEST_EXECUTION_STATUS.DATASET_UNAVAILABLE,
        outcome: 'SKIPPED',
        reason: avail?.missing?.join('; ') || 'Required fixture dataset not present in ui/public/fixtures/.',
        metrics: { decision: 'NOT COMPUTABLE', processingTimeMs: 0 },
      }
      state.latestRun = run
      state.runs.unshift(run)
      return run
    }

    const t0 = performance.now()
    try {
      let response
      if (scenario.id === 'TC-06') {
        const scene = avail.fixtures[0]
        const firstBlockId = scene?.blocks?.[0]?.id || 'B01'
        const removalRes = await postRemove({ scene_id: scene?.scene_id || 'demo', block_id: firstBlockId })
        const shoringRes = await postShoring({
          scene_id: scene?.scene_id || 'demo',
          rescuer_load_n: scenario.parameters.rescuer_load_n,
        })
        response = {
          decision: 'NOT COMPUTABLE',
          max_displacement_cm: removalRes?.max_displacement_cm ?? null,
          removed_block_id: removalRes?.removed_block_id ?? firstBlockId,
          moved_blocks: removalRes?.moved_blocks ?? [],
          lambda_before: shoringRes?.lambda_before ?? null,
          lambda_after: shoringRes?.lambda_after ?? shoringRes?.lambda_max ?? null,
          structural: shoringRes,
          removal: removalRes,
          scene,
        }
      } else {
        const inputPayload = avail.fixtures[0]
        const formData = new FormData()
        formData.append(
          'waveform_meta',
          new Blob([JSON.stringify(inputPayload)], { type: 'application/json' }),
          `${scenario.id}.json`,
        )
        response = await postDetect(formData)
      }

      const elapsed = Math.round(performance.now() - t0)
      const truth = avail.fixtures[0]?.truth?.source_pos || null
      const metrics = extractMetricsFromResponse(response, truth, elapsed)
      const outcome = evaluateScenarioPass(scenario, metrics)

      const run = {
        testId: scenario.id,
        name: scenario.name,
        provenance: scenario.provenance,
        timestamp,
        parameters: scenario.parameters,
        expectedBehaviour: scenario.expectedBehaviour,
        status: TEST_EXECUTION_STATUS.COMPLETED,
        outcome,
        metrics,
        rawResponse: response,
      }
      state.latestRun = run
      state.runs.unshift(run)
      return run
    } catch (err) {
      const elapsed = Math.round(performance.now() - t0)
      const status =
        err instanceof BackendError && err.kind === 'NOT_COMPUTABLE'
          ? TEST_EXECUTION_STATUS.NOT_COMPUTABLE
          : err instanceof BackendError && err.kind === 'BACKEND_UNAVAILABLE'
            ? TEST_EXECUTION_STATUS.BACKEND_UNAVAILABLE
            : TEST_EXECUTION_STATUS.FAILED

      const run = {
        testId: scenario.id,
        name: scenario.name,
        provenance: scenario.provenance,
        timestamp,
        parameters: scenario.parameters,
        expectedBehaviour: scenario.expectedBehaviour,
        status,
        outcome: status === TEST_EXECUTION_STATUS.NOT_COMPUTABLE ? 'NOT COMPUTABLE' : 'FAILED',
        reason: err instanceof Error ? err.message : String(err),
        metrics: {
          decision: 'NOT COMPUTABLE',
          reason: err instanceof Error ? err.message : String(err),
          processingTimeMs: elapsed,
        },
      }
      state.latestRun = run
      state.runs.unshift(run)
      return run
    }
  }

  async function runAllPreloaded() {
    if (state.isRunning) return
    state.isRunning = true
    state.batchCancelled = false
    const t0 = performance.now()
    const summary = {
      completed: 0,
      passed: 0,
      failed: 0,
      notComputable: 0,
      notEvaluated: 0,
      skipped: 0,
      cancelled: false,
      totalMs: 0,
    }
    state.batchProgress = { currentId: null, index: 0, total: PRELOADED_SCENARIOS.length }
    render()

    for (let i = 0; i < PRELOADED_SCENARIOS.length; i++) {
      if (state.batchCancelled) {
        summary.cancelled = true
        break
      }
      const scenario = PRELOADED_SCENARIOS[i]
      state.batchProgress = { currentId: scenario.id, index: i + 1, total: PRELOADED_SCENARIOS.length }
      render()

      const run = await executePreloadedScenario(scenario)
      summary.completed += 1
      if (run.status === TEST_EXECUTION_STATUS.DATASET_UNAVAILABLE) summary.skipped += 1
      else if (run.outcome === 'PASSED') summary.passed += 1
      else if (run.outcome === 'FAILED') summary.failed += 1
      else if (run.status === TEST_EXECUTION_STATUS.NOT_COMPUTABLE) summary.notComputable += 1
      else summary.notEvaluated += 1
      render()
    }

    summary.totalMs = Math.round(performance.now() - t0)
    state.batchSummary = summary
    state.batchProgress = null
    state.isRunning = false
    render()
  }

  function renderPreloadedMode() {
    const bar = el('div', 'lab-toolbar')
    const runAllBtn = el('button', 'button lab-primary', state.isRunning ? 'Running...' : 'Run All Tests')
    runAllBtn.type = 'button'
    runAllBtn.disabled = state.isRunning
    runAllBtn.addEventListener('click', runAllPreloaded)

    const refreshBtn = el('button', 'button', 'Re-check Local Datasets')
    refreshBtn.type = 'button'
    refreshBtn.disabled = state.isRunning
    refreshBtn.addEventListener('click', probeFixtures)

    const cancelBtn = el('button', 'button', 'Cancel Remaining')
    cancelBtn.type = 'button'
    cancelBtn.disabled = !state.isRunning
    cancelBtn.addEventListener('click', () => {
      state.batchCancelled = true
    })

    bar.append(
      el('span', 'muted small', 'Evaluation cases (kept separate from demonstration scene).'),
      el('div', 'lab-actions', null),
    )
    bar.lastChild.append(refreshBtn, runAllBtn, cancelBtn)
    mainCol.append(bar)

    if (state.batchProgress) {
      mainCol.append(
        el(
          'p',
          'small status-warn',
          `Batch running: ${state.batchProgress.currentId} (${state.batchProgress.index} / ${state.batchProgress.total})`,
        ),
      )
    }

    if (state.batchSummary) {
      const s = state.batchSummary
      const sumCard = el('div', 'card lab-summary')
      sumCard.append(
        el('h3', null, 'Batch Execution Summary'),
        el(
          'p',
          'small',
          `Completed: ${s.completed} · Passed: ${s.passed} · Failed: ${s.failed} · Not computable: ${s.notComputable} · Not evaluated: ${s.notEvaluated} · Skipped: ${s.skipped}${s.cancelled ? ' (Cancelled)' : ''} · Total time: ${s.totalMs} ms`,
        ),
      )
      mainCol.append(sumCard)
    }

    const grid = el('div', 'lab-grid')
    for (const scenario of PRELOADED_SCENARIOS) {
      const avail = state.fixtureAvailability.get(scenario.id)
      const readiness = evaluateScenarioReadiness({
        datasetAvailable: Boolean(avail?.available),
        datasetValid: Boolean(avail?.datasetValid),
        missingFixtures: avail?.missing || [],
        backendReachable: Boolean(isBackendReachable()),
        engineReady: null,
        contractCompatible: true,
        mockMode: Boolean(isMock()),
      })
      const lastRun = state.runs.find((r) => r.testId === scenario.id)
      const card = el('article', 'card lab-card')

      const top = el('div', 'lab-card-top')
      top.append(el('span', 'lab-id', scenario.id), el('span', 'lab-prov', scenario.provenance))
      card.append(top, el('h3', null, scenario.name), el('p', 'small muted', scenario.description))

      const meta = el('dl', 'kv small')
      meta.append(
        el('dt', null, 'Dataset'),
        el('dd', avail?.available ? 'status-ok' : 'status-warn', avail === undefined ? 'NOT CHECKED' : avail.available ? 'AVAILABLE' : 'DATASET UNAVAILABLE'),
        el('dt', null, 'Readiness'),
        el('dd', readiness.ready ? 'status-ok' : 'status-warn', readiness.statusLabel),
        el('dt', null, 'Execution mode'),
        el('dd', null, isMock() ? EXECUTION_MODES.FIXTURE_REPLAY : isBackendReachable() ? EXECUTION_MODES.LIVE : EXECUTION_MODES.NOT_EXECUTED),
        el('dt', null, 'Endpoint'),
        el('dd', null, scenario.endpoint),
        el('dt', null, 'Status'),
        el('dd', null, lastRun ? `${lastRun.status} (${lastRun.outcome})` : TEST_EXECUTION_STATUS.IDLE),
      )
      card.append(meta)

      card.append(
        el('p', 'small', `Parameters: ${JSON.stringify(scenario.parameters)}`),
        el('p', 'small muted', `Expected: ${scenario.expectedBehaviour}`),
      )

      if (!readiness.ready) {
        card.append(el('p', 'small status-warn', `Missing: ${readiness.missing[0]}`))
      }
      if (lastRun?.reason) {
        card.append(el('p', 'small status-warn', `Note: ${lastRun.reason}`))
      }

      const cardActions = el('div', 'removal-controls')
      const btn = el('button', 'button', state.isRunning ? 'Running...' : 'Run Test')
      btn.type = 'button'
      btn.disabled = state.isRunning || !readiness.ready
      btn.addEventListener('click', async () => {
        if (state.isRunning) return
        state.isRunning = true
        render()
        await executePreloadedScenario(scenario)
        state.isRunning = false
        render()
      })

      const exportRunBtn = el('button', 'button', 'Export Result')
      exportRunBtn.type = 'button'
      exportRunBtn.disabled = !lastRun
      exportRunBtn.addEventListener('click', () => {
        if (!lastRun) return
        downloadText(`${scenario.id}-result.json`, exportResultsJson([lastRun], {}), 'application/json')
      })

      const inspectCardBtn = el('button', 'button', 'Inspect in 3D Console')
      inspectCardBtn.type = 'button'
      inspectCardBtn.disabled = !lastRun?.rawResponse
      inspectCardBtn.addEventListener('click', () => {
        if (lastRun?.rawResponse && onInspectResult) onInspectResult(lastRun.rawResponse)
      })

      cardActions.append(btn, exportRunBtn, inspectCardBtn)
      card.append(cardActions)
      grid.append(card)
    }
    mainCol.append(grid)
  }

  function renderUploadMode() {
    const card = el('section', 'card')
    card.append(
      el('h3', null, 'Upload Custom Unseen Judge Files'),
      el(
        'p',
        'small muted',
        'Files are validated locally in your browser and sent only to the local FastAPI backend. Unseen files are never modified.',
      ),
    )

    const form = el('form', 'lab-form')

    const makeFileField = (labelText, accept, multiple = false) => {
      const wrap = el('label', 'lab-field')
      wrap.append(el('span', 'small', labelText))
      const input = document.createElement('input')
      input.type = 'file'
      input.accept = accept
      input.multiple = multiple
      const meta = el('span', 'small muted', 'No file selected')
      const clearBtn = el('button', 'button small', 'Remove')
      clearBtn.type = 'button'
      clearBtn.hidden = true
      const updateMeta = () => {
        const files = Array.from(input.files || [])
        if (files.length === 0) {
          meta.textContent = 'No file selected'
          clearBtn.hidden = true
        } else {
          const totalKb = (files.reduce((s, f) => s + f.size, 0) / 1024).toFixed(1)
          meta.textContent = `${files.map((f) => f.name).join(', ')} (${totalKb} KB)`
          clearBtn.hidden = false
        }
      }
      input.addEventListener('change', updateMeta)
      clearBtn.addEventListener('click', (e) => {
        e.preventDefault()
        input.value = ''
        updateMeta()
      })
      wrap.append(input, meta, clearBtn)
      return { wrap, input, updateMeta }
    }

    const waveField = makeFileField('Waveforms (.wav, .csv, .npy, .npz)', '.wav,.csv,.npy,.npz', true)
    const posField = makeFileField('Sensor positions (.json, .csv)', '.json,.csv')
    const sceneField = makeFileField('Rubble scene geometry (.obj, .ply, .pcd, .json)', '.obj,.ply,.pcd,.json')
    const structField = makeFileField('Optional structural/defect data (.json)', '.json')
    const truthField = makeFileField('Optional ground-truth coordinates (.json, .csv)', '.json,.csv')

    const fsWrap = el('label', 'lab-field')
    fsWrap.append(el('span', 'small', 'Optional sample rate override (Hz)'))
    const fsInput = document.createElement('input')
    fsInput.type = 'number'
    fsInput.min = '1'
    fsInput.placeholder = 'e.g. 48000'
    fsWrap.append(fsInput)

    const msgBox = el('div', 'lab-messages')
    const submitBtn = el('button', 'button lab-primary', 'Validate & Run via POST /api/detect')
    submitBtn.type = 'submit'

    const resetFormBtn = el('button', 'button', 'Reset form')
    resetFormBtn.type = 'button'
    resetFormBtn.addEventListener('click', () => {
      form.reset()
      msgBox.replaceChildren()
      for (const f of [waveField, posField, sceneField, structField, truthField]) {
        f.updateMeta()
      }
    })

    form.append(
      waveField.wrap,
      posField.wrap,
      sceneField.wrap,
      structField.wrap,
      truthField.wrap,
      fsWrap,
      msgBox,
      submitBtn,
      resetFormBtn,
    )

    form.addEventListener('submit', async (event) => {
      event.preventDefault()
      if (state.isRunning) return
      msgBox.replaceChildren()

      const validation = await validateCustomUpload({
        waveformFiles: waveField.input.files,
        positionFile: posField.input.files[0] || null,
        sceneFile: sceneField.input.files[0] || null,
        structuralFile: structField.input.files[0] || null,
        groundTruthFile: truthField.input.files[0] || null,
        sampleRateHz: fsInput.value,
      })

      for (const w of validation.warnings) {
        msgBox.append(el('p', 'small status-warn', `Warning: ${w}`))
      }
      if (!validation.valid) {
        for (const e of validation.errors) {
          msgBox.append(el('p', 'small status-err', `Validation error: ${e}`))
        }
        return
      }

      state.isRunning = true
      submitBtn.disabled = true
      const t0 = performance.now()
      try {
        const fd = new FormData()
        for (const f of waveField.input.files) fd.append('waveforms', f)
        if (posField.input.files[0]) fd.append('positions', posField.input.files[0])
        if (sceneField.input.files[0]) fd.append('scene', sceneField.input.files[0])
        if (structField.input.files[0]) fd.append('structural', structField.input.files[0])
        if (fsInput.value) fd.append('fs', fsInput.value)

        const response = await postDetect(fd)
        const elapsed = Math.round(performance.now() - t0)
        const metrics = extractMetricsFromResponse(response, validation.groundTruth, elapsed)
        const run = {
          testId: `CUSTOM-${state.runs.length + 1}`,
          name: 'Custom Judge Upload',
          executionMode: EXECUTION_MODES.LIVE,
          provenance: INPUT_PROVENANCE.JUDGE_UPLOAD,
          timestamp: new Date().toISOString(),
          parameters: {
            waveformCount: waveField.input.files.length,
            sampleRateHz: fsInput.value || 'from_file_or_default',
          },
          expectedBehaviour: 'Evaluated against uploaded inputs.',
          status: TEST_EXECUTION_STATUS.COMPLETED,
          outcome: metrics.euclideanErrorM !== null ? 'COMPLETED' : 'NOT EVALUATED',
          metrics,
          rawResponse: response,
        }
        state.latestRun = run
        state.runs.unshift(run)
        render()
      } catch (err) {
        const elapsed = Math.round(performance.now() - t0)
        const status =
          err instanceof BackendError && err.kind === 'NOT_COMPUTABLE'
            ? TEST_EXECUTION_STATUS.NOT_COMPUTABLE
            : err instanceof BackendError && err.kind === 'BACKEND_UNAVAILABLE'
              ? TEST_EXECUTION_STATUS.BACKEND_UNAVAILABLE
              : TEST_EXECUTION_STATUS.FAILED
        const run = {
          testId: `CUSTOM-${state.runs.length + 1}`,
          name: 'Custom Judge Upload',
          executionMode: EXECUTION_MODES.LIVE,
          provenance: INPUT_PROVENANCE.JUDGE_UPLOAD,
          timestamp: new Date().toISOString(),
          parameters: {},
          expectedBehaviour: 'Evaluated against uploaded inputs.',
          status,
          outcome: status,
          reason: err instanceof Error ? err.message : String(err),
          metrics: { decision: 'NOT COMPUTABLE', reason: err.message, processingTimeMs: elapsed },
        }
        state.latestRun = run
        state.runs.unshift(run)
        render()
      } finally {
        state.isRunning = false
        submitBtn.disabled = false
      }
    })

    card.append(form)
    mainCol.append(card)
  }

  function renderBuilderMode() {
    const b = state.builder
    const card = el('section', 'card')
    const top = el('div', 'lab-card-top')
    top.append(el('h3', null, 'Manual Synthetic Scenario Builder'), el('span', 'lab-prov', 'SYNTHETIC-BENCH'))
    card.append(
      top,
      el(
        'p',
        'small status-warn',
        'BACKEND GENERATOR UNAVAILABLE: No /api/synth endpoint exists in the shared contract yet (see docs/EVALUATION_LAB.md). Execution is disabled; no fake results are generated in JavaScript.',
      ),
    )

    const validation = validateManualScenario(b)
    if (!validation.valid) {
      for (const err of validation.errors) {
        card.append(el('p', 'small status-err', err))
      }
    }

    const grid = el('div', 'lab-builder-grid')
    const addNum = (label, key, step = '0.1') => {
      const wrap = el('label', 'lab-field')
      wrap.append(el('span', 'small', label))
      const inp = document.createElement('input')
      inp.type = 'number'
      inp.step = step
      inp.value = String(b[key])
      inp.addEventListener('change', () => {
        b[key] = key === 'seed' ? parseInt(inp.value, 10) : parseFloat(inp.value)
        render()
      })
      wrap.append(inp)
      grid.append(wrap)
    }

    const srcCheckWrap = el('label', 'toggle')
    const srcCheck = document.createElement('input')
    srcCheck.type = 'checkbox'
    srcCheck.checked = b.sourcePresent
    srcCheck.addEventListener('change', () => {
      b.sourcePresent = srcCheck.checked
      render()
    })
    srcCheckWrap.append(srcCheck, el('span', null, 'Buried source present'))
    grid.append(srcCheckWrap)

    addNum('Source X (m)', 'sourceX')
    addNum('Source Y (m)', 'sourceY')
    addNum('Source Z (m)', 'sourceZ')
    addNum('Depth (m)', 'depthM')
    addNum('SNR (dB)', 'snrDb', '1')
    addNum('Random seed', 'seed', '1')
    addNum('Rescuer load (N)', 'rescuerLoadN', '10')
    addNum('Route clearance (m)', 'minClearanceM', '0.05')

    const shoringChkWrap = el('label', 'toggle')
    const shoringChk = document.createElement('input')
    shoringChk.type = 'checkbox'
    shoringChk.checked = b.shoringEnabled
    shoringChk.addEventListener('change', () => {
      b.shoringEnabled = shoringChk.checked
    })
    shoringChkWrap.append(shoringChk, el('span', null, 'Include shoring configuration'))
    grid.append(shoringChkWrap)

    const noiseWrap = el('label', 'lab-field')
    noiseWrap.append(el('span', 'small', 'Background noise'))
    const noiseSel = document.createElement('select')
    for (const opt of ['ambient_rubble', 'floodwater', 'generator_comb']) {
      const o = document.createElement('option')
      o.value = opt
      o.textContent = opt
      o.selected = b.noiseType === opt
      noiseSel.append(o)
    }
    noiseSel.addEventListener('change', () => {
      b.noiseType = noiseSel.value
    })
    noiseWrap.append(noiseSel)
    grid.append(noiseWrap)

    const countWrap = el('label', 'lab-field')
    countWrap.append(el('span', 'small', 'Sensor count (4–12)'))
    const countInp = document.createElement('input')
    countInp.type = 'number'
    countInp.min = '4'
    countInp.max = '12'
    countInp.value = String(b.sensors.length)
    countInp.addEventListener('change', () => {
      const next = Math.max(4, Math.min(12, parseInt(countInp.value, 10) || 4))
      while (b.sensors.length < next) {
        const idx = b.sensors.length + 1
        b.sensors.push({ id: `S-${String(idx).padStart(2, '0')}`, pos: [0, 0, 1], availability: 'active' })
      }
      if (b.sensors.length > next) b.sensors.length = next
      render()
    })
    countWrap.append(countInp)
    grid.append(countWrap)

    card.append(grid)

    const sensorTable = el('div', 'lab-sensor-list')
    sensorTable.append(el('h3', null, 'Sensor Array Configuration'))
    for (const s of b.sensors) {
      const row = el('div', 'lab-sensor-row')
      row.append(el('span', 'small', s.id))
      for (let axis = 0; axis < 3; axis++) {
        const coord = document.createElement('input')
        coord.type = 'number'
        coord.step = '0.1'
        coord.value = String(s.pos[axis])
        coord.addEventListener('change', () => {
          s.pos[axis] = parseFloat(coord.value)
          render()
        })
        row.append(coord)
      }
      const availSel = document.createElement('select')
      for (const av of ['active', 'unreachable', 'degraded', 'unknown']) {
        const o = document.createElement('option')
        o.value = av
        o.textContent = av
        o.selected = s.availability === av
        availSel.append(o)
      }
      availSel.addEventListener('change', () => {
        s.availability = availSel.value
        render()
      })
      row.append(availSel)
      sensorTable.append(row)
    }
    card.append(sensorTable)

    const runBtn = el('button', 'button lab-primary', 'Generate & Run Synthetic Scenario (Blocked — No Backend Generator)')
    runBtn.type = 'button'
    runBtn.disabled = true
    card.append(runBtn)
    mainCol.append(card)
  }

  function renderResultsSidebar() {
    sideCol.replaceChildren()

    const exportCard = el('section', 'card')
    exportCard.append(el('h2', null, 'Offline Export'))
    const exportMeta = () => ({
      networkStatus: getNetworkLabel ? getNetworkLabel() : 'Unknown',
    })

    const btnJson = el('button', 'button', 'Export JSON Results')
    btnJson.type = 'button'
    btnJson.disabled = state.runs.length === 0
    btnJson.addEventListener('click', () => {
      downloadText('subsurface-eval-results.json', exportResultsJson(state.runs, exportMeta()), 'application/json')
    })

    const btnCsv = el('button', 'button', 'Export CSV Metrics')
    btnCsv.type = 'button'
    btnCsv.disabled = state.runs.length === 0
    btnCsv.addEventListener('click', () => {
      downloadText('subsurface-eval-metrics.csv', exportMetricsCsv(state.runs), 'text/csv')
    })

    const btnMd = el('button', 'button', 'Export EVAL_REPORT.md')
    btnMd.type = 'button'
    btnMd.disabled = state.runs.length === 0
    btnMd.addEventListener('click', () => {
      downloadText('EVAL_REPORT.md', exportEvalReportMarkdown(state.runs, exportMeta()), 'text/markdown')
    })

    exportCard.append(btnJson, btnCsv, btnMd)
    sideCol.append(exportCard)

    const detailCard = el('section', 'card')
    detailCard.append(el('h2', null, 'Latest Run Metrics'))
    const run = state.latestRun
    if (!run) {
      detailCard.append(el('p', 'small muted', 'No test executed yet.'))
    } else {
      const m = run.metrics || {}
      const kv = el('dl', 'kv small')
      const addRow = (k, v) => kv.append(el('dt', null, k), el('dd', null, v))
      addRow('Test ID', `${run.testId} (${run.provenance})`)
      addRow('Status', run.status)
      addRow('Decision', m.decision || 'NOT COMPUTABLE')
      addRow('Reason', m.reason || run.reason || '—')
      addRow('Estimated XYZ', m.estimatedPos ? m.estimatedPos.map((n) => n.toFixed(2)).join(', ') : 'NOT COMPUTABLE')
      addRow('Ground Truth XYZ', m.groundTruthPos ? m.groundTruthPos.map((n) => n.toFixed(2)).join(', ') : 'NOT EVALUATED')
      addRow('Euclidean Error', m.euclideanErrorM !== null && m.euclideanErrorM !== undefined ? `${m.euclideanErrorM.toFixed(3)} m` : 'NOT EVALUATED')
      addRow('Decoy Rejected', formatMetric(m.decoyRejected))
      addRow('Processing Time', formatMetric(m.processingTimeMs, ' ms'))
      addRow('Sensors (Active / Unavail)', m.activeSensors !== null ? `${m.activeSensors} / ${m.unavailableSensors}` : 'NOT COMPUTABLE')
      addRow('Max Displacement', formatMetric(m.maxDisplacementCm, ' cm'))
      addRow('Keystone Class', formatMetric(m.keystoneClassification))
      addRow('Residual Capacity', formatMetric(m.residualBearingCapacity))
      addRow('FoS (Before → After)', m.lambdaBefore !== null || m.lambdaAfter !== null ? `${formatMetric(m.lambdaBefore)} → ${formatMetric(m.lambdaAfter)}` : 'NOT COMPUTABLE')
      addRow('Route (Length / Clear / Coll)', m.routeStatus ? `${m.routeLengthM ?? '—'} m / ${m.routeClearanceM ?? '—'} m / ${m.collisionCount ?? '—'}` : 'NOT COMPUTABLE')
      detailCard.append(kv)

      if (run.rawResponse && onInspectResult) {
        const inspectBtn = el('button', 'button', 'Inspect in 3D Console')
        inspectBtn.type = 'button'
        inspectBtn.addEventListener('click', () => onInspectResult(run.rawResponse))
        detailCard.append(inspectBtn)
      }
    }
    sideCol.append(detailCard)
  }

  function render() {
    for (const [id, btn] of tabButtons.entries()) {
      btn.classList.toggle('active', id === state.mode)
      btn.setAttribute('aria-selected', String(id === state.mode))
    }
    mainCol.replaceChildren()
    if (state.mode === 'preloaded') renderPreloadedMode()
    else if (state.mode === 'upload') renderUploadMode()
    else renderBuilderMode()
    renderResultsSidebar()
  }

  // Fixtures are probed on the first visit to the Lab (see main.js), not at startup.
  render()

  return {
    refresh: probeFixtures,
    rerender: render,
  }
}
