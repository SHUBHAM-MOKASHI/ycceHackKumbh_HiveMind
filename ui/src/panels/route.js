import {
  TARGET_SOURCE_TYPES,
  buildRouteComparison,
  calculateRescueLoads,
  mapRouteDisplayStatus,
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

function renderCapacityChart(candidates) {
  const hasData = candidates.some((c) => c.minFos !== null || c.minCapacityN !== null)
  if (!hasData) return null

  const svgNS = 'http://www.w3.org/2000/svg'
  const svg = document.createElementNS(svgNS, 'svg')
  svg.setAttribute('viewBox', `0 0 280 ${candidates.length * 28 + 20}`)
  svg.setAttribute('width', '100%')
  svg.setAttribute('role', 'img')
  svg.setAttribute('aria-label', 'Route-wise Factor of Safety comparison')

  candidates.forEach((c, idx) => {
    const y = idx * 28 + 14
    const fos = typeof c.minFos === 'number' ? c.minFos : 0
    const barW = Math.min(180, Math.max(4, (fos / 4) * 180))

    const txt = document.createElementNS(svgNS, 'text')
    txt.setAttribute('x', '0')
    txt.setAttribute('y', String(y + 4))
    txt.setAttribute('fill', '#94A3B8')
    txt.setAttribute('font-size', '10')
    txt.textContent = c.id

    const rect = document.createElementNS(svgNS, 'rect')
    rect.setAttribute('x', '64')
    rect.setAttribute('y', String(y - 6))
    rect.setAttribute('width', String(barW))
    rect.setAttribute('height', '12')
    rect.setAttribute('rx', '2')
    rect.setAttribute('fill', fos >= 2.0 ? '#14B8A6' : '#F59E0B')

    const val = document.createElementNS(svgNS, 'text')
    val.setAttribute('x', String(68 + barW))
    val.setAttribute('y', String(y + 4))
    val.setAttribute('fill', '#F1F5F9')
    val.setAttribute('font-size', '10')
    val.textContent = c.minFos !== null ? `FoS ${c.minFos.toFixed(2)}` : 'N/A'

    svg.append(txt, rect, val)
  })
  return svg
}

/**
 * Flagship Rescue Route Planner panel.
 * Computes entry & return team loads, validates inputs, compares candidate routes,
 * and enforces safety status wording.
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
    rescuerCount = 2,
    rescuerWeightKg = 80,
    equipmentWeightKg = 25,
    victimWeightKg = 75,
    stretcherWeightKg = 15,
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

  const loads = calculateRescueLoads({
    rescuerCount,
    rescuerWeightKg,
    equipmentWeightKg,
    victimWeightKg,
    stretcherWeightKg,
  })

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
      inp.step = 'any' // coordinates come from the scene at cm precision; a 0.1 step would block submit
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
  targetWrap.append(el('span', 'small', 'Target location'))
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
      inp.step = 'any' // coordinates come from the scene at cm precision; a 0.1 step would block submit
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

  // Rescue team & victim load inputs
  const loadGrid = el('div', 'overview-grid')
  const addLoadNum = (label, key, val, step = '1', min = '0') => {
    const wrap = el('label', 'lab-field')
    wrap.append(el('span', 'small', label))
    const inp = document.createElement('input')
    inp.type = 'number'
    inp.step = step
    inp.min = min
    inp.value = String(val)
    inp.addEventListener('change', () => {
      if (onConfigChange) onConfigChange({ [key]: parseFloat(inp.value) })
    })
    wrap.append(inp)
    loadGrid.append(wrap)
  }
  addLoadNum('Rescuers', 'rescuerCount', rescuerCount, '1', '1')
  addLoadNum('Rescuer wt (kg)', 'rescuerWeightKg', rescuerWeightKg)
  addLoadNum('Equipment (kg)', 'equipmentWeightKg', equipmentWeightKg)
  addLoadNum('Victim wt (kg)', 'victimWeightKg', victimWeightKg)
  addLoadNum('Stretcher (kg)', 'stretcherWeightKg', stretcherWeightKg)
  addLoadNum('Clearance (m)', 'minClearanceM', minClearanceM, '0.05', '0.1')
  form.append(loadGrid)

  if (loads.valid) {
    form.append(
      el(
        'p',
        'small muted',
        `Entry load: ${loads.entryMassKg} kg (${loads.entryForceN} N) · Return load: ${loads.returnMassKg} kg (${loads.returnForceN} N) [${loads.gravityAssumption}]`,
      ),
    )
  } else {
    form.append(el('p', 'small status-err', loads.error))
  }

  const shoringToggle = el('label', 'toggle')
  const shoringChk = document.createElement('input')
  shoringChk.type = 'checkbox'
  shoringChk.checked = useShoring
  shoringChk.addEventListener('change', () => {
    if (onConfigChange) onConfigChange({ useShoring: shoringChk.checked })
  })
  shoringToggle.append(shoringChk, el('span', null, 'Include simulated shoring'))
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
    loads.valid &&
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
    onCalculateRoute({
      entry: entryCheck.entry,
      target: targetCheck.target,
      rescuerLoadN: loads.returnForceN,
    })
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
  const displayStatus = mapRouteDisplayStatus(cand)

  if (!cand.canRenderPath) {
    const failBox = el('div', 'card status-err-box')
    failBox.setAttribute('role', 'alert')
    failBox.append(
      el('div', 'detect-headline status-err', displayStatus),
      el('p', 'small', cand.reason || 'Backend did not return a feasible extraction path.'),
      el('p', 'small muted', 'A missing route does not prove rescue is impossible. Structural review required.'),
    )
    root.append(failBox)
  } else {
    root.append(el('h3', null, `${displayStatus} (${routeResult.provenance})`))
    const dl = el('dl', 'kv small')
    row(dl, 'Length', fmt(cand.lengthM !== null ? cand.lengthM.toFixed(2) : null, ' m'))
    row(dl, 'Min clearance', fmt(cand.minClearanceM !== null ? cand.minClearanceM.toFixed(2) : null, ' m'))
    row(dl, 'Min modeled capacity', fmt(cand.minCapacityN, ' N'))
    row(dl, 'Min FoS', fmt(cand.minFos !== null ? cand.minFos.toFixed(2) : null))
    row(dl, 'Weakest segment', cand.weakestSegment || 'NOT COMPUTABLE')
    row(dl, 'Overhead hazards', cand.overheadHazards.length > 0 ? cand.overheadHazards.join(', ') : 'None reported')
    row(dl, 'Unknown regions', cand.unknownRegions !== null ? String(cand.unknownRegions) : 'NOT COMPUTABLE')
    row(dl, 'Collisions', cand.collisions !== null ? String(cand.collisions) : 'NOT COMPUTABLE')
    row(dl, 'Waypoints', String(cand.waypointCount))
    root.append(dl)

    const chart = renderCapacityChart(routeResult.candidates)
    if (chart) root.append(chart)

    if (routeResult.candidates.length > 1) {
      const table = el('table', 'data-table')
      const thead = el('thead')
      const hr = el('tr')
      hr.append(el('th', null, 'Route'), el('th', null, 'Len (m)'), el('th', null, 'Clear (m)'), el('th', null, 'FoS'))
      thead.append(hr)
      table.append(thead)
      const tbody = el('tbody')
      routeResult.candidates.forEach((c, idx) => {
        const tr = el('tr')
        const btn = el('button', 'vp-btn', c.id)
        btn.type = 'button'
        if (idx === routeResult.selectedIndex) btn.style.borderColor = '#22D3EE'
        btn.addEventListener('click', () => {
          if (onSelectAlternative) onSelectAlternative(idx)
        })
        const td0 = el('td')
        td0.append(btn)
        tr.append(
          td0,
          el('td', null, c.lengthM !== null ? c.lengthM.toFixed(2) : '—'),
          el('td', null, c.minClearanceM !== null ? c.minClearanceM.toFixed(2) : '—'),
          el('td', null, c.minFos !== null ? c.minFos.toFixed(2) : '—'),
        )
        tbody.append(tr)
      })
      table.append(tbody)
      root.append(table)
    }

    root.append(el('p', 'small muted', 'Route traversal preview (visualization only):'))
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
      root.append(cdl)
    }
  }

  const resetRouteBtn = el('button', 'button', 'Reset route')
  resetRouteBtn.type = 'button'
  if (onResetRoute) resetRouteBtn.addEventListener('click', onResetRoute)
  root.append(resetRouteBtn)

  root.append(el('p', 'small status-warn', 'Candidate extraction route. Engineer review required.'))
}
