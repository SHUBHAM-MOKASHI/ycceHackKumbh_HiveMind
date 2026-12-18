import { validateCustomUpload } from '../lab/validation.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

function row(dl, k, v, cls = null) {
  dl.append(el('dt', null, k), el('dd', cls, v))
}

/**
 * Renders the Detection Input & Decision Panel in the right sidebar.
 * Keeps source detection state completely independent of structural removal state.
 */
export function renderDetectionPanel(
  root,
  {
    detection = null,
    isDetecting = false,
    error = null,
    mockMode = false,
    backendReachable = false,
    onRunDetection = null,
    onLoadFixture = null,
    onClearDetection = null,
  } = {},
) {
  root.replaceChildren()

  const form = el('form', 'detect-form')

  const waveLabel = el('label', 'lab-field')
  waveLabel.append(el('span', 'small', 'Waveforms (.wav, .csv, .npy, .npz)'))
  const waveInput = document.createElement('input')
  waveInput.type = 'file'
  waveInput.accept = '.wav,.csv,.npy,.npz'
  waveInput.multiple = true
  waveLabel.append(waveInput)

  const posLabel = el('label', 'lab-field')
  posLabel.append(el('span', 'small', 'Sensor positions (.json, .csv)'))
  const posInput = document.createElement('input')
  posInput.type = 'file'
  posInput.accept = '.json,.csv'
  posLabel.append(posInput)

  const fsLabel = el('label', 'lab-field')
  fsLabel.append(el('span', 'small', 'Sample rate (Hz, optional)'))
  const fsInput = document.createElement('input')
  fsInput.type = 'number'
  fsInput.min = '1'
  fsInput.placeholder = 'e.g. 48000'
  fsLabel.append(fsInput)

  const msgBox = el('div', 'lab-messages')
  const runBtn = el(
    'button',
    'button lab-primary',
    isDetecting ? 'Running detection...' : 'Run Detection (POST /api/detect)',
  )
  runBtn.type = 'submit'
  runBtn.disabled = isDetecting || mockMode || !backendReachable

  form.append(waveLabel, posLabel, fsLabel, msgBox, runBtn)

  if (mockMode) {
    form.append(
      el(
        'p',
        'small status-warn',
        'Mock mode (?mock=1): live detection is disabled. Use "Load detection fixture" to replay local data.',
      ),
    )
  } else if (!backendReachable) {
    form.append(
      el(
        'p',
        'small status-warn',
        'Backend unavailable — live detection disabled. Start the FastAPI server, or use ?mock=1 for fixture replay.',
      ),
    )
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault()
    if (isDetecting || !onRunDetection) return
    msgBox.replaceChildren()

    const validation = await validateCustomUpload({
      waveformFiles: waveInput.files,
      positionFile: posInput.files[0] || null,
      sampleRateHz: fsInput.value,
    })
    for (const w of validation.warnings) {
      msgBox.append(el('p', 'small status-warn', w))
    }
    if (!validation.valid) {
      for (const err of validation.errors) {
        msgBox.append(el('p', 'small status-err', err))
      }
      return
    }

    onRunDetection({
      waveformFiles: waveInput.files,
      positionFile: posInput.files[0] || null,
      sampleRateHz: fsInput.value || null,
    })
  })

  root.append(form)

  const actions = el('div', 'removal-controls')
  const fixtureBtn = el('button', 'button', 'Load detection fixture')
  fixtureBtn.type = 'button'
  fixtureBtn.disabled = isDetecting
  if (onLoadFixture) fixtureBtn.addEventListener('click', onLoadFixture)

  const clearBtn = el('button', 'button', 'Clear detection')
  clearBtn.type = 'button'
  clearBtn.disabled = !detection && !error
  if (onClearDetection) clearBtn.addEventListener('click', onClearDetection)

  actions.append(fixtureBtn, clearBtn)
  root.append(actions)

  if (error) {
    const errBox = el('div', 'card status-err-box')
    errBox.setAttribute('role', 'alert')
    errBox.append(el('p', 'small status-err', error))
    root.append(errBox)
  }

  if (!detection) {
    root.append(el('p', 'small muted', 'No active detection result.'))
    return
  }

  const { decisionInfo, metrics, rules, sensors, estimate, provenance } = detection

  const decBox = el('div', 'card detect-decision')
  decBox.append(
    el('div', 'small muted', `Decision (${provenance})`),
    el('div', 'detect-headline', decisionInfo.headline),
    el('div', 'small', `API enum: ${decisionInfo.decision}`),
    el('p', 'small muted', decisionInfo.reason),
    el('p', 'small status-warn', decisionInfo.reviewNote),
  )
  root.append(decBox)

  if (rules.length > 0) {
    root.append(el('h3', null, 'Decision rules (R1–R5)'))
    const ruleList = el('ul', 'rule-list small')
    for (const r of rules) {
      const li = el('li', r.passed ? 'status-ok' : 'status-warn', `${r.passed ? '✓' : '✗'} ${r.label}`)
      ruleList.append(li)
    }
    root.append(ruleList)
  }

  root.append(el('h3', null, 'Localization & evaluation metrics'))
  const dl = el('dl', 'kv small')
  row(
    dl,
    'Estimated XYZ (m)',
    estimate ? estimate.pos.map((n) => n.toFixed(2)).join(', ') : 'NOT COMPUTABLE',
  )
  row(
    dl,
    'Ground truth XYZ',
    metrics?.groundTruthPos ? metrics.groundTruthPos.map((n) => n.toFixed(2)).join(', ') : 'NOT EVALUATED',
  )
  row(
    dl,
    'Euclidean error',
    metrics?.euclideanErrorM !== null && metrics?.euclideanErrorM !== undefined
      ? `${metrics.euclideanErrorM.toFixed(3)} m`
      : 'NOT EVALUATED',
  )
  row(
    dl,
    'Estimated depth',
    metrics?.estimatedDepthM !== null && metrics?.estimatedDepthM !== undefined
      ? `${metrics.estimatedDepthM.toFixed(2)} m`
      : 'NOT COMPUTABLE',
  )
  row(
    dl,
    'Ellipsoid axes (m)',
    metrics?.ellipsoidAxes ? metrics.ellipsoidAxes.map((n) => n.toFixed(2)).join(' × ') : 'NOT COMPUTABLE',
  )
  row(
    dl,
    'Sensors (active / unavail)',
    metrics?.activeSensors !== null ? `${metrics.activeSensors} / ${metrics.unavailableSensors}` : 'NOT COMPUTABLE',
  )
  row(dl, 'SNR', metrics?.snrDb !== null && metrics?.snrDb !== undefined ? `${metrics.snrDb.toFixed(1)} dB` : 'NOT COMPUTABLE')
  row(dl, 'Processing time', metrics?.processingTimeMs !== null ? `${metrics.processingTimeMs} ms` : '—')
  root.append(dl)

  if (sensors.length > 0) {
    root.append(el('h3', null, `Sensors (${sensors.length})`))
    const sList = el('ul', 'sensor-summary-list small')
    for (const s of sensors) {
      const coord = s.posValid && s.currentPos ? s.currentPos.map((n) => n.toFixed(2)).join(', ') : 'Position unknown/unvalidated'
      const unc = s.positionUncertaintyM !== null ? ` ±${s.positionUncertaintyM.toFixed(2)} m` : ''
      sList.append(
        el('li', null, `${s.id} [${s.deploymentType}] — ${s.availability} (${coord}${unc})`),
      )
    }
    root.append(sList)
  }
}
