import {
  CNN_MODEL_LIFECYCLE,
  CNN_PREDICTION_STATUS,
  validateDefectImageFile,
} from '../cnn.js'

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
 * Reusable CNN Concrete Defect Inspection UI aligned with models/defect_cnn/API_CONTRACT.md.
 */
export function renderCnnPanel(
  root,
  {
    selectedBlock = null,
    previewUrl = null,
    fileName = null,
    validationError = null,
    cnnResult = null,
    isInferring = false,
    inferenceError = null,
    backendReachable = false,
    onSelectImage = null,
    onRunInference = null,
    onClearImage = null,
  } = {},
) {
  root.replaceChildren()

  root.append(
    el(
      'p',
      'small muted',
      selectedBlock
        ? `Target block: ${selectedBlock.id}. Visual surface observation only.`
        : 'Select a block or upload concrete surface imagery (.jpg, .jpeg, .png).',
    ),
  )

  const label = el('label', 'lab-field')
  label.append(el('span', 'small', 'Concrete surface image'))
  const input = document.createElement('input')
  input.type = 'file'
  input.accept = '.jpg,.jpeg,.png'
  input.addEventListener('change', () => {
    const file = input.files?.[0] || null
    if (!file) return
    const check = validateDefectImageFile(file)
    if (onSelectImage) onSelectImage(file, check)
  })
  label.append(input)
  root.append(label)

  if (validationError) {
    root.append(el('p', 'small status-err', validationError))
  }

  if (previewUrl) {
    const img = document.createElement('img')
    img.src = previewUrl
    img.alt = fileName || 'Concrete surface preview'
    img.className = 'cnn-preview'
    root.append(img)
    if (fileName) root.append(el('p', 'small muted', `Loaded: ${fileName}`))
  }

  const runBtn = el(
    'button',
    'button lab-primary',
    isInferring
      ? 'Running CNN inspection...'
      : backendReachable
        ? 'Run Defect CNN Inspection (POST /api/defects)'
        : 'Backend Unavailable (POST /api/defects)',
  )
  runBtn.type = 'button'
  runBtn.disabled = isInferring || !backendReachable || !previewUrl
  if (onRunInference) runBtn.addEventListener('click', onRunInference)
  root.append(runBtn)

  if (inferenceError) {
    root.append(el('p', 'small status-err', inferenceError))
  }

  if (previewUrl && onClearImage) {
    const clr = el('button', 'button', 'Clear image')
    clr.type = 'button'
    clr.addEventListener('click', onClearImage)
    root.append(clr)
  }

  const lifecycle = cnnResult?.lifecycleState || CNN_MODEL_LIFECYCLE.UNAVAILABLE
  const status = cnnResult?.predictionStatus || CNN_PREDICTION_STATUS.UNKNOWN

  const dl = el('dl', 'kv small')
  row(dl, 'Model lifecycle', lifecycle)
  row(dl, 'Prediction status', status)
  row(dl, 'Model version', cnnResult?.modelVersion || 'NOT DEPLOYED')
  row(dl, 'Structural use', cnnResult?.structuralUse || 'VISIBLE_OBSERVATION_ONLY')
  row(dl, 'Slab bearing capacity', 'NOT_COMPUTABLE', 'not-computable')
  if (cnnResult?.executionMode) {
    row(dl, 'Execution mode', `${cnnResult.executionMode.device || 'cpu'} · net: ${cnnResult.executionMode.network || 'none'}`)
  }
  if (cnnResult?.dataProvenance) {
    const p = cnnResult.dataProvenance
    row(dl, 'Data provenance', `${p.dataset_name || 'unknown'}${p.synthetic_smoke ? ' (SYNTHETIC SMOKE)' : ''}`)
  }
  root.append(dl)

  if (cnnResult?.isSyntheticSmoke) {
    root.append(
      el(
        'p',
        'small status-err',
        'SYNTHETIC SMOKE DATA ONLY: Do not interpret these predictions as real structural damage observations.',
      ),
    )
  }

  if (cnnResult) {
    root.append(
      el('p', status === CNN_PREDICTION_STATUS.OK ? 'small status-ok' : 'small status-warn', cnnResult.statusHeadline),
      el('p', 'small muted', `Reason: ${cnnResult.statusReason}`),
    )
  }

  if (cnnResult?.classes?.length > 0) {
    const table = el('table', 'data-table')
    const thead = el('thead')
    const hr = el('tr')
    hr.append(
      el('th', null, 'Class'),
      el('th', null, 'Decision'),
      el('th', null, 'Uncal. Score'),
      el('th', null, 'Threshold'),
    )
    thead.append(hr)
    table.append(thead)
    const tbody = el('tbody')
    for (const c of cnnResult.classes) {
      const tr = el('tr')
      tr.append(
        el('td', null, c.name),
        el('td', null, c.decision ?? '— (uncalibrated)'),
        el('td', null, c.scoreUncalibrated !== null ? c.scoreUncalibrated.toFixed(3) : '—'),
        el('td', null, c.threshold !== null ? c.threshold.toFixed(2) : '—'),
      )
      tbody.append(tr)
    }
    table.append(tbody)
    root.append(table)
    root.append(el('p', 'small muted', 'Note: Uncalibrated sigmoid scores are not probabilities of structural failure.'))
  }

  for (const w of cnnResult?.inputWarnings || []) {
    root.append(el('p', 'small status-warn', `Input warning: ${w}`))
  }
  for (const lim of cnnResult?.modelLimitations || []) {
    root.append(el('p', 'small muted', `Limitation: ${lim}`))
  }
}
