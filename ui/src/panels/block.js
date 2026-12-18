import { RISK_COLOURS } from '../blocks.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

function formatTriple(values) {
  return values.map((v) => Number(v).toFixed(2)).join(' × ')
}

function formatVector(values) {
  return values.map((v) => Number(v).toFixed(3)).join(', ')
}

function row(dl, term, value, valueClass = null) {
  dl.append(el('dt', null, term), el('dd', valueClass, value))
}

function metricValue(val, suffix = '') {
  if (val === undefined || val === null || val === '') return 'NOT COMPUTABLE'
  return `${val}${suffix}`
}

/**
 * Pure helper extracting displayable block inspection fields without inventing missing metrics.
 */
export function buildBlockInspectionModel(block) {
  if (!block) return null
  const risk = block.risk ?? block.demoRisk ?? 'UNKNOWN'
  const isDemo = block.risk === undefined && block.demoRisk !== undefined

  const riskNote =
    risk === 'RED'
      ? 'Potentially critical block. Engineer review required.'
      : risk === 'GREEN'
        ? 'Lower assessed risk — not guaranteed safety. Engineer review required.'
        : isDemo
          ? 'Demonstration category only (synthetic). Not a structural assessment.'
          : 'Simulated structural category. Engineer review required.'

  return {
    id: block.id,
    risk,
    riskNote,
    material: metricValue(block.material),
    defect:
      block.defect && block.defect !== 'none'
        ? `${block.defect}${block.defect_factor !== undefined ? ` (factor ${block.defect_factor})` : ''}`
        : block.defect === 'none'
          ? 'none'
          : 'NOT COMPUTABLE',
    residualCapacity: metricValue(block.residual_capacity),
    margin: metricValue(block.margin_cm ?? block.margin, block.margin_cm !== undefined ? ' cm' : ''),
    removalDisplacement: metricValue(
      block.removal_displacement_cm,
      block.removal_displacement_cm !== undefined ? ' cm' : '',
    ),
    lambdaWithout: metricValue(block.lambda_without),
  }
}

/**
 * Renders the selected-block panel, Simulate Removal controls, and any active
 * removal simulation results into `root`.
 */
export function renderBlockPanel(root, block, options = {}) {
  root.replaceChildren()

  const {
    canSimulate = false,
    simulateDisabledReason = null,
    isSimulating = false,
    isPlaying = false,
    isPaused = false,
    removalResult = null,
    removalError = null,
    onSimulateRemoval = null,
    onReplay = null,
    onTogglePause = null,
    onResetScene = null,
  } = options

  const model = buildBlockInspectionModel(block)

  if (!model) {
    root.append(
      el('p', 'muted', 'No block selected.'),
      el('p', 'muted small', 'Click a block in the viewport to select it. Click empty space to clear.'),
    )
  } else {
    const heading = el('div', 'block-heading')
    heading.append(el('span', 'block-id', model.id))
    const chip = el('span', 'risk-chip', model.risk)
    chip.style.background = RISK_COLOURS[model.risk] || RISK_COLOURS.UNKNOWN
    heading.append(chip)
    root.append(heading)

    root.append(el('p', 'note', model.riskNote))

    const geometry = el('dl', 'kv')
    row(geometry, 'Dimensions', formatTriple(block.dims))
    row(geometry, 'Position (x, y, z)', formatVector(block.pos))
    row(geometry, 'Orientation (x, y, z, w)', formatVector(block.quat))
    row(geometry, 'Material', model.material)
    root.append(el('h3', null, 'Block geometry'), geometry)

    root.append(el('h3', null, 'Structural metrics'))
    const metricsDl = el('dl', 'kv small')
    row(metricsDl, 'Defect', model.defect, model.defect === 'NOT COMPUTABLE' ? 'not-computable' : null)
    row(
      metricsDl,
      'Residual capacity',
      model.residualCapacity,
      model.residualCapacity === 'NOT COMPUTABLE' ? 'not-computable' : null,
    )
    row(metricsDl, 'Structural margin', model.margin, model.margin === 'NOT COMPUTABLE' ? 'not-computable' : null)
    row(
      metricsDl,
      'Removal displacement',
      model.removalDisplacement,
      model.removalDisplacement === 'NOT COMPUTABLE' ? 'not-computable' : null,
    )
    row(
      metricsDl,
      'λ without block',
      model.lambdaWithout,
      model.lambdaWithout === 'NOT COMPUTABLE' ? 'not-computable' : null,
    )
    root.append(metricsDl)

    const simBtn = el(
      'button',
      'button lab-primary',
      isSimulating ? 'Simulating removal...' : 'Simulate Removal',
    )
    simBtn.type = 'button'
    simBtn.id = 'simulate-removal-btn'
    simBtn.disabled = isSimulating || !canSimulate
    if (onSimulateRemoval) {
      simBtn.addEventListener('click', () => onSimulateRemoval(block))
    }
    root.append(simBtn)

    if (!canSimulate && simulateDisabledReason) {
      root.append(el('p', 'small status-warn', simulateDisabledReason))
    }
  }

  if (removalError) {
    const errBox = el('div', 'card status-err-box')
    errBox.setAttribute('role', 'alert')
    errBox.append(el('p', 'small status-err', `Removal simulation failed: ${removalError}`))
    root.append(errBox)
  }

  if (removalResult) {
    root.append(el('h3', null, 'Removal simulation result'))
    const resDl = el('dl', 'kv small')
    row(resDl, 'Removed block', removalResult.removedBlockId)
    row(
      resDl,
      'Max displacement',
      removalResult.maxDisplacementCm !== null ? `${removalResult.maxDisplacementCm.toFixed(2)} cm` : 'NOT COMPUTABLE',
    )
    row(resDl, 'Moved blocks', String(removalResult.movedBlocks.length))
    row(
      resDl,
      'Affected IDs',
      removalResult.movedBlocks.length > 0 ? removalResult.movedBlocks.join(', ') : 'None reported',
    )
    row(resDl, 'Provenance', removalResult.provenance)
    root.append(resDl)

    if (removalResult.maxDisplacementCm !== null && removalResult.maxDisplacementCm > 5) {
      root.append(
        el('p', 'small status-err', 'RED — Removal causes displacement greater than 5 cm.'),
      )
    }

    if (removalResult.frameWarning) {
      root.append(el('p', 'small status-warn', removalResult.frameWarning))
    }
    for (const w of removalResult.warnings || []) {
      root.append(el('p', 'small status-warn', w))
    }

    const controls = el('div', 'removal-controls')
    const replayBtn = el('button', 'button', 'Replay simulation')
    replayBtn.type = 'button'
    replayBtn.disabled = isSimulating || removalResult.frames.length === 0
    if (onReplay) replayBtn.addEventListener('click', onReplay)

    const pauseBtn = el('button', 'button', isPaused ? 'Resume' : 'Pause')
    pauseBtn.type = 'button'
    pauseBtn.disabled = !isPlaying
    if (onTogglePause) pauseBtn.addEventListener('click', onTogglePause)

    const resetBtn = el('button', 'button', 'Reset scene')
    resetBtn.type = 'button'
    if (onResetScene) resetBtn.addEventListener('click', onResetScene)

    controls.append(replayBtn, pauseBtn, resetBtn)
    root.append(controls)
  }

  root.append(
    el(
      'p',
      'small muted',
      'Simulated structural response. Engineer review required.',
    ),
  )
}
