import {
  TARGET_SOURCE_TYPES,
  buildRouteComparison,
  validateEntryPoint,
  validateRouteTarget,
} from '../routing.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

function row(dl, k, v, cls = null) {
  dl.append(el('dt', null, k), el('dd', cls, v))
}

function fmt(val, suffix = '') {
  if (val === null || val === undefined || val === '') return 'NOT COMPUTABLE'
  return `${val}${suffix}`
}

/**
 * Renders the Extraction Route Planning & Clearance panel.
 */
export function renderRoutePanel(
  root,
  {
    entryHoles = [],
    selectedEntryId = 'MANUAL',
    manualEntry = [-3.0, -2.0, 1.0],
    targetSourceType = TARGET_SOURCE_TYPES.DETECTED_SOURCE,
    manualTarget = [0.5, -0.5, -1.5],
    minClearanceM = 0.3,
    rescuerLoadN = 1962,
    useShoring = false,
    detectionState = null,
    backendTarget = null,
    routeResult = null,
    routeBeforeShoring = null,
    isRouting = false,
    routeError = null,
    previewPlaying = false,
    previewPaused = false,
    mockMode = false,
    backendReachable = false,
    onConfigChange = null,
    onCalculateRoute = null,
    onSelectAlternative = null,
    onResetRoute = null,
    onPreviewPlay = null,
    onPreviewTogglePause = null,
    onPreviewReset = null,
  } = {},
) {
  root.replaceChildren()

  const form = el('form', 'detect-form')

  // Entry selection
  const entryWrap = el('label', 'lab-field')
  entryWrap.append(el('span', 'small', 'Entry point'))
  const entrySel = document.createElement('select')
  for (const e of entryHoles) {
    const opt = document.createElement('option')
    opt.value = e.id
    opt.textContent = `${e.id} (${e.pos.map((n) => n.toFixed(1)).join(', ')})`
    opt.selected = selectedEntryId === e.id
    entrySel.append(opt)
  }
  const manOpt = document.createElement('option')
  manOpt.value = 'MANUAL'
  manOpt.textContent = 'Manual entry coordinates [x, y, z]'
  manOpt.selected = selectedEntryId === 'MANUAL' || entryHoles.length === 0
  entrySel.append(manOpt)
  entrySel.addEventListener('change', () => {
    if (onConfigChange) onConfigChange({ selectedEntryId: entrySel.value })
  })
  entryWrap.append(entrySel)
  form.append(entryWrap)

  if (selectedEntryId === 'MANUAL' || entryHoles.length === 0) {
    const coordRow = el('div', 'route-coord-row')
    for (let i = 0; i < 3; i++) {
      const inp = document.createElement('input')
      inp.type = 'number'
      inp.step = '0.1'
      inp.value = String(manualEntry[i])
      inp.setAttribute('aria-label', `Manual entry ${['X', 'Y', 'Z'][i]}`)
      inp.addEventListener('change', () => {
        const next = [...manualEntry]
        next[i] = parseFloat(inp.value)
        if (onConfigChange) onConfigChange({ manualEntry: next })
      })
      coordRow.append(inp)
    }
    form.append(coordRow)
  }

  // Target selection
  const targetWrap = el('label', 'lab-field')
  targetWrap.append(el('span', 'small', 'Target source'))
  const targetSel = document.createElement('select')
  for (const [val, label] of [
    [TARGET_SOURCE_TYPES.DETECTED_SOURCE, 'Detected possible buried source'],
    [TARGET_SOURCE_TYPES.BACKEND_TARGET, 'Backend-provided target'],
    [TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC, 'Manual synthetic evaluation target'],
  ]) {
    const o = document.createElement('option')
    o.value = val
    o.textContent = label
    o.selected = targetSourceType === val
    targetSel.append(o)
  }
  targetSel.addEventListener('change', () => {
    if (onConfigChange) onConfigChange({ targetSourceType: targetSel.value })
  })
  targetWrap.append(targetSel)
  form.append(targetWrap)

  if (targetSourceType === TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC) {
    const tRow = el('div', 'route-coord-row')
    for (let i = 0; i < 3; i++) {
      const inp = document.createElement('input')
      inp.type = 'number'
      inp.step = '0.1'
      inp.value = String(manualTarget[i])
      inp.setAttribute('aria-label', `Manual target ${['X', 'Y', 'Z'][i]}`)
      inp.addEventListener('change', () => {
        const next = [...manualTarget]
        next[i] = parseFloat(inp.value)
        if (onConfigChange) onConfigChange({ manualTarget: next })
      })
      tRow.append(inp)
    }
    form.append(tRow)
  }

  // Required clearance
  const clrWrap = el('label', 'lab-field')
  clrWrap.append(el('span', 'small', 'Minimum crawl clearance (m)'))
  const clrInp = document.createElement('input')
  clrInp.type = 'number'
  clrInp.step = '0.05'
  clrInp.min = '0.1'
  clrInp.value = String(minClearanceM)
  clrInp.addEventListener('change', () => {
    if (onConfigChange) onConfigChange({ minClearanceM: parseFloat(clrInp.value) })
  })
  clrWrap.append(clrInp)
  form.append(clrWrap)

  const shoringToggle = el('label', 'toggle')
  const shoringChk = document.createElement('input')
  shoringChk.type = 'checkbox'
  shoringChk.checked = useShoring
  shoringChk.addEventListener('change', () => {
    if (onConfigChange) onConfigChange({ useShoring: shoringChk.checked })
  })
  shoringToggle.append(shoringChk, el('span', null, `Include simulated shoring (${rescuerLoadN} N load)`))
  form.append(shoringToggle)

  const activeEntryObj =
    selectedEntryId !== 'MANUAL'
      ? entryHoles.find((e) => e.id === selectedEntryId)
      : { id: 'ENTRY-MANUAL', pos: manualEntry, manual: true }
  const entryCheck = validateEntryPoint(activeEntryObj)
  const targetCheck = validateRouteTarget({
    sourceType: targetSourceType,
    detectionState,
    backendTarget,
    manualPos: manualTarget,
  })

  if (!entryCheck.valid) form.append(el('p', 'small status-err', entryCheck.error))
  if (!targetCheck.valid) form.append(el('p', 'small status-warn', targetCheck.error))

  const canRun =
    entryCheck.valid &&
    targetCheck.valid &&
    Number.isFinite(minClearanceM) &&
    minClearanceM > 0 &&
    !isRouting &&
    (mockMode || backendReachable)

  const calcBtn = el(
    'button',
    'button lab-primary',
    isRouting ? 'Calculating candidate route...' : 'Calculate Candidate Route',
  )
  calcBtn.type = 'submit'
  calcBtn.disabled = !canRun
  form.append(calcBtn)

  if (!mockMode && !backendReachable) {
    form.append(
      el('p', 'small status-warn', 'Backend unavailable — routing disabled. Use ?mock=1 for fixture replay.'),
    )
  }

  form.addEventListener('submit', (e) => {
    e.preventDefault()
    if (!canRun || !onCalculateRoute) return
    onCalculateRoute({ entry: entryCheck.entry, target: targetCheck.target })
  })
  root.append(form)

  if (routeError) {
    const errBox = el('div', 'card status-err-box')
    errBox.setAttribute('role', 'alert')
    errBox.append(el('p', 'small status-err', routeError))
    root.append(errBox)
  }

  if (!routeResult) {
    root.append(el('p', 'small muted', 'No candidate route calculated.'))
    return
  }

  const cand = routeResult.candidates[routeResult.selectedIndex]
  if (!cand.canRenderPath) {
    const failBox = el('div', 'card status-err-box')
    failBox.setAttribute('role', 'alert')
    failBox.append(
      el('div', 'detect-headline status-err', cand.safety.headline),
      el('p', 'small', cand.reason || 'Backend did not return a feasible extraction path.'),
      el(
        'p',
        'small muted',
        'A missing route does not prove rescue is impossible. Further structural assessment required.',
      ),
    )
    root.append(failBox)
  } else {
    root.append(el('h3', null, `Candidate extraction route (${routeResult.provenance})`))
    if (!cand.segments) {
      root.append(
        el(
          'p',
          'small muted',
          'Segment-level risk unavailable — route shown in neutral styling. Structural review required.',
        ),
      )
    }

    const dl = el('dl', 'kv small')
    row(dl, 'Status', cand.status)
    row(dl, 'Length', fmt(cand.lengthM !== null ? cand.lengthM.toFixed(2) : null, ' m'))
    row(dl, 'Min clearance', fmt(cand.minClearanceM !== null ? cand.minClearanceM.toFixed(2) : null, ' m'))
    row(dl, 'Collisions', cand.collisions !== null ? String(cand.collisions) : 'NOT COMPUTABLE')
    row(dl, 'Waypoints', String(cand.waypointCount))
    row(dl, 'Structural risk', cand.structuralRisk || 'NOT COMPUTABLE')
    row(dl, 'Required shoring', cand.requiredShoring.length > 0 ? cand.requiredShoring.join(', ') : 'None listed')
    row(dl, 'Computation time', fmt(routeResult.processingTimeMs, ' ms'))
    root.append(dl)

    if (routeResult.candidates.length > 1) {
      const altWrap = el('label', 'lab-field')
      altWrap.append(el('span', 'small', `Alternative candidates (${routeResult.candidates.length})`))
      const altSel = document.createElement('select')
      routeResult.candidates.forEach((c, idx) => {
        const o = document.createElement('option')
        o.value = String(idx)
        o.textContent = `${c.id} (${c.lengthM !== null ? `${c.lengthM.toFixed(2)} m` : '—'}, clear ${c.minClearanceM ?? '—'} m)`
        o.selected = idx === routeResult.selectedIndex
        altSel.append(o)
      })
      altSel.addEventListener('change', () => {
        if (onSelectAlternative) onSelectAlternative(parseInt(altSel.value, 10))
      })
      altWrap.append(altSel)
      root.append(altWrap)
    }

    // Preview animation controls
    root.append(el('p', 'small muted', 'Route traversal preview (visualization only, not physical rescue simulation):'))
    const prevControls = el('div', 'removal-controls')
    const playBtn = el('button', 'button', 'Play preview')
    playBtn.type = 'button'
    playBtn.disabled = previewPlaying
    if (onPreviewPlay) playBtn.addEventListener('click', onPreviewPlay)

    const pauseBtn = el('button', 'button', previewPaused ? 'Resume' : 'Pause')
    pauseBtn.type = 'button'
    pauseBtn.disabled = !previewPlaying
    if (onPreviewTogglePause) pauseBtn.addEventListener('click', onPreviewTogglePause)

    const resetPrevBtn = el('button', 'button', 'Reset preview')
    resetPrevBtn.type = 'button'
    if (onPreviewReset) resetPrevBtn.addEventListener('click', onPreviewReset)

    prevControls.append(playBtn, pauseBtn, resetPrevBtn)
    root.append(prevControls)
  }

  if (routeBeforeShoring && routeResult && routeBeforeShoring !== routeResult) {
    const cmp = buildRouteComparison(routeBeforeShoring, routeResult)
    if (cmp) {
      root.append(el('h3', null, 'Route before vs. after shoring'))
      const cdl = el('dl', 'kv small')
      row(cdl, 'Length before → after', `${fmt(cmp.lengthBeforeM, ' m')} → ${fmt(cmp.lengthAfterM, ' m')}`)
      row(cdl, 'Clearance before → after', `${fmt(cmp.clearanceBeforeM, ' m')} → ${fmt(cmp.clearanceAfterM, ' m')}`)
      row(cdl, 'Collisions before → after', `${cmp.collisionsBefore ?? 'NOT COMPUTABLE'} → ${cmp.collisionsAfter ?? 'NOT COMPUTABLE'}`)
      root.append(cdl)
    }
  }

  const resetRouteBtn = el('button', 'button', 'Reset route')
  resetRouteBtn.type = 'button'
  if (onResetRoute) resetRouteBtn.addEventListener('click', onResetRoute)
  root.append(resetRouteBtn)

  root.append(el('p', 'small status-warn', 'Candidate extraction route. Structural review required. Engineer review required.'))
}
