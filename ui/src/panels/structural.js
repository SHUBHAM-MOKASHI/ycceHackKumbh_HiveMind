import {
  DEFAULT_RESCUER_MASS_KG,
  FOS_EVAL_STATUS,
  buildShoringComparison,
  evaluateFosTarget,
  validateRescuerMassKg,
} from '../structural.js'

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
 * Renders the Structural Analysis, Rescuer Load, Shoring Recommendations,
 * and Before-vs-After Comparison panels.
 */
export function renderStructuralPanel(
  root,
  {
    structural = null,
    shoringResult = null,
    rescuerMassKg = DEFAULT_RESCUER_MASS_KG,
    isRunning = false,
    error = null,
    mockMode = false,
    backendReachable = false,
    sceneBlockCount = 0,
    onRunStructural = null,
    onApplyShoring = null,
    onRescuerMassChange = null,
    onResetStructural = null,
  } = {},
) {
  root.replaceChildren()

  const loadCheck = validateRescuerMassKg(rescuerMassKg)

  // 1. Rescuer load configuration & run structural
  const loadForm = el('form', 'detect-form')
  const massWrap = el('label', 'lab-field')
  massWrap.append(el('span', 'small', 'Rescuer load mass (kg, demo default 200 kg)'))
  const massInput = document.createElement('input')
  massInput.type = 'number'
  massInput.step = '1'
  massInput.min = '1'
  massInput.value = String(rescuerMassKg)
  massInput.addEventListener('change', () => {
    if (onRescuerMassChange) onRescuerMassChange(massInput.value)
  })
  massWrap.append(massInput)
  loadForm.append(massWrap)

  if (loadCheck.valid) {
    loadForm.append(
      el(
        'p',
        'small muted',
        `Applied force: ${loadCheck.forceN} N (${(loadCheck.forceN / 1000).toFixed(3)} kN) assuming ${loadCheck.gravityAssumption}.`,
      ),
    )
  } else {
    loadForm.append(el('p', 'small status-err', loadCheck.error))
  }

  const canExecute = loadCheck.valid && !isRunning && (mockMode || backendReachable)
  const runBtn = el(
    'button',
    'button lab-primary',
    isRunning ? 'Computing structural state...' : mockMode ? 'Load Structural Fixture' : 'Run Structural Analysis',
  )
  runBtn.type = 'submit'
  runBtn.disabled = !canExecute
  loadForm.append(runBtn)

  if (!mockMode && !backendReachable) {
    loadForm.append(
      el('p', 'small status-warn', 'Backend unavailable — live structural solver disabled. Use ?mock=1 for fixture replay.'),
    )
  }

  loadForm.addEventListener('submit', (e) => {
    e.preventDefault()
    if (!canExecute || !onRunStructural) return
    onRunStructural(loadCheck)
  })
  root.append(loadForm)

  if (error) {
    const errBox = el('div', 'card status-err-box')
    errBox.setAttribute('role', 'alert')
    errBox.append(el('p', 'small status-err', error))
    root.append(errBox)
  }

  // 2. Structural Analysis summary
  const active = shoringResult || structural
  root.append(el('h3', null, 'Structural analysis'))

  if (!active) {
    root.append(el('p', 'small muted', `Scene blocks: ${sceneBlockCount}. Run structural analysis to compute FoS and forces.`))
  } else {
    const fosEval = evaluateFosTarget(active)
    const dl = el('dl', 'kv small')
    row(dl, 'Total blocks', String(active.totalBlocks || sceneBlockCount))
    row(dl, 'Potentially critical (RED)', String(active.riskCounts?.RED ?? 0))
    row(dl, 'Lower assessed risk (GREEN)', String(active.riskCounts?.GREEN ?? 0))
    row(dl, 'Unknown risk', String(active.riskCounts?.UNKNOWN ?? 0))
    row(dl, 'Applied load', active.appliedLoadN !== null ? `${active.appliedLoadN} N` : 'NOT COMPUTABLE')
    row(dl, 'Residual capacity', fmt(active.residualCapacity, ' N'))
    row(dl, 'Structural margin', fmt(active.structuralMargin))
    const lam = active.lambdaMax ?? active.lambdaAfter
    row(
      dl,
      'Rigid-equilibrium FoS (λ_max)',
      active.lambdaCapped && typeof lam === 'number' ? `≥ ${lam} (no sliding/tipping mechanism found up to cap)` : fmt(lam),
    )
    for (const m of active.fosModes || []) {
      if (m.mode.startsWith('rigid')) continue
      row(dl, `FoS · ${m.mode}`, m.fos !== null ? String(m.fos) : m.status, m.status === 'ASSESSED' ? null : 'muted')
    }
    row(dl, 'Max displacement', fmt(active.maxDisplacementCm, ' cm'))
    row(dl, 'Provenance', active.provenance)
    root.append(dl)

    const fosCls =
      fosEval.status === FOS_EVAL_STATUS.MET
        ? 'status-ok'
        : fosEval.status === FOS_EVAL_STATUS.NOT_MET
          ? 'status-err'
          : 'status-warn'
    root.append(el('p', `small ${fosCls}`, `${fosEval.status}: ${fosEval.note}`))

    // Force readout
    root.append(el('h3', null, 'Force & load transfer'))
    if (!active.forces || active.forces.length === 0) {
      root.append(el('p', 'small muted', 'FORCE DATA NOT AVAILABLE'))
    } else {
      const vecCount = active.forces.filter((f) => f.hasVector).length
      const scalarCount = active.forces.length - vecCount
      root.append(
        el(
          'p',
          'small muted',
          `${vecCount} 3D force vector(s) plotted (scale: 1 m / 2000 N); ${scalarCount} scalar-only force(s) (directions not invented).`,
        ),
      )
    }

    for (const w of active.warnings || []) {
      root.append(el('p', 'small status-warn', w))
    }
  }

  // 3. Shoring recommendations & Apply Shoring
  root.append(el('h3', null, 'Shoring recommendations'))
  const props = active?.props || []
  if (props.length === 0) {
    root.append(el('p', 'small muted', 'No shoring recommendations loaded.'))
  } else {
    const list = el('ul', 'sensor-summary-list small')
    for (const p of props) {
      const cap = p.capacityN !== null ? ` · cap ${p.capacityN} N` : ''
      const blk = p.blockId ? ` · block ${p.blockId}` : ''
      list.append(
        el(
          'li',
          null,
          `${p.id} [${p.status}]${blk}${cap} (${p.base.map((n) => n.toFixed(2)).join(',')} → ${p.top.map((n) => n.toFixed(2)).join(',')})`,
        ),
      )
    }
    root.append(list)
  }

  const shoringControls = el('div', 'removal-controls')
  const applyShoringBtn = el(
    'button',
    'button lab-primary',
    isRunning ? 'Simulating shoring...' : 'Apply Shoring Simulation',
  )
  applyShoringBtn.type = 'button'
  applyShoringBtn.disabled = !canExecute
  if (onApplyShoring) applyShoringBtn.addEventListener('click', () => onApplyShoring(loadCheck))

  const resetBtn = el('button', 'button', 'Reset structural')
  resetBtn.type = 'button'
  resetBtn.disabled = !structural && !shoringResult
  if (onResetStructural) resetBtn.addEventListener('click', onResetStructural)

  shoringControls.append(applyShoringBtn, resetBtn)
  root.append(shoringControls)

  // 4. Before-versus-after comparison
  if (structural && shoringResult) {
    const cmp = buildShoringComparison(structural, shoringResult)
    root.append(el('h3', null, 'Before vs. after shoring'))
    if (!cmp.compatible) {
      root.append(el('p', 'small status-err', cmp.reason))
    } else {
      const cdl = el('dl', 'kv small')
      const capped = (v, c) => (c && typeof v === 'number' ? `≥ ${v} (cap)` : fmt(v))
      row(cdl, 'Rigid FoS before → after', `${capped(cmp.fosBefore, cmp.fosBeforeCapped)} → ${capped(cmp.fosAfter, cmp.fosAfterCapped)}`)
      row(
        cdl,
        'FoS change',
        cmp.fosImprovementPct !== null
          ? `${cmp.fosImprovementPct >= 0 ? '+' : ''}${cmp.fosImprovementPct.toFixed(1)}%`
          : cmp.fosBeforeCapped || cmp.fosAfterCapped
            ? 'not comparable (capped: no mechanism found up to cap)'
            : 'NOT COMPUTABLE',
      )
      row(cdl, 'Residual cap before → after', `${fmt(cmp.residualBefore)} → ${fmt(cmp.residualAfter)}`)
      row(cdl, 'Keystone-removal displacement before → after', `${fmt(cmp.dispBeforeCm, ' cm')} → ${fmt(cmp.dispAfterCm, ' cm')}`)
      for (const r of shoringResult.removalCheck || []) {
        row(
          cdl,
          `Remove ${r.removed_block_id}`,
          `${r.label_without} ${(r.without_props_m * 100).toFixed(1)} cm → ${r.label_with} ${(r.with_props_m * 100).toFixed(1)} cm (with ${r.props.join(', ')}; simulation)`,
        )
      }
      row(cdl, 'Critical (RED) before → after', `${cmp.criticalBefore ?? '—'} → ${cmp.criticalAfter ?? '—'}`)
      row(cdl, 'Applied rescuer load', fmt(cmp.appliedLoadN, ' N'))
      root.append(cdl)
    }
  }

  root.append(el('p', 'small muted', 'Simulated structural decision support. Engineer review required.'))
}
