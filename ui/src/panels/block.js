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

  const observations = Array.isArray(block.observations)
    ? block.observations.filter((o) => typeof o === 'string' && o.length > 0)
    : []
  const limitations = Array.isArray(block.structural_limitations ?? block.limitations)
    ? (block.structural_limitations ?? block.limitations).filter((o) => typeof o === 'string' && o.length > 0)
    : []

  return {
    id: block.id,
    type: metricValue(block.type ?? block.block_type),
    risk,
    riskNote,
    material: metricValue(block.material),
    massKg: metricValue(block.mass_kg ?? block.mass, block.mass_kg !== undefined || block.mass !== undefined ? ' kg' : ''),
    defect:
      block.defect && block.defect !== 'none'
        ? `${block.defect}${block.defect_factor !== undefined ? ` (factor ${block.defect_factor})` : ''}`
        : block.defect === 'none'
          ? 'none'
          : 'NOT COMPUTABLE',
    observations: observations.length > 0 ? observations.join('; ') : 'NOT COMPUTABLE',
    residualCapacity: metricValue(block.residual_capacity),
    factorOfSafety: metricValue(block.factor_of_safety ?? block.fos),
    margin: metricValue(block.margin_cm ?? block.margin, block.margin_cm !== undefined ? ' cm' : ''),
    removalDisplacement: metricValue(
      block.removal_displacement_cm,
      block.removal_displacement_cm !== undefined ? ' cm' : '',
    ),
    lambdaWithout: metricValue(block.lambda_without),
    limitations: limitations.length > 0 ? limitations.join('; ') : 'NOT COMPUTABLE',
  }
}

/**
 * Read-only inspection of one block: identity, geometry, and whatever scientific values exist.
 * Needs no backend. Any value that is absent is shown as NOT COMPUTABLE.
 */
export function renderBlockInspection(root, block) {
  root.replaceChildren()
  const model = buildBlockInspectionModel(block)
  if (!model) {
    root.append(
      el('p', 'muted', 'No block selected.'),
      el('p', 'muted small', 'Click a block in the viewport to select it. Click empty space to clear.'),
    )
    return model
  }

  const heading = el('div', 'block-heading')
  heading.append(el('span', 'block-id', model.id))
  const chip = el('span', 'risk-chip', model.risk)
  chip.style.background = RISK_COLOURS[model.risk] || RISK_COLOURS.UNKNOWN
  heading.append(chip)
  root.append(heading)

  root.append(el('p', 'note', model.riskNote))

  const identity = el('dl', 'kv small')
  row(identity, 'Block type', model.type, model.type === 'NOT COMPUTABLE' ? 'not-computable' : null)
  row(identity, 'Material', model.material, model.material === 'NOT COMPUTABLE' ? 'not-computable' : null)
  row(identity, 'Mass', model.massKg, model.massKg === 'NOT COMPUTABLE' ? 'not-computable' : null)
  root.append(el('h3', null, 'Block geometry'), identity)

  const geometry = el('dl', 'kv small')
  row(geometry, 'Dimensions', formatTriple(block.dims))
  row(geometry, 'Position (x, y, z)', formatVector(block.pos))
  row(geometry, 'Orientation (x, y, z, w)', formatVector(block.quat))
  root.append(geometry)

  root.append(el('h3', null, 'Structural metrics'))
  const metricsDl = el('dl', 'kv small')
  const nc = (value) => (value === 'NOT COMPUTABLE' ? 'not-computable' : null)
  row(metricsDl, 'Visible defect observations', model.observations, nc(model.observations))
  row(metricsDl, 'Defect', model.defect, nc(model.defect))
  row(metricsDl, 'Residual capacity', model.residualCapacity, nc(model.residualCapacity))
  row(metricsDl, 'Factor of safety', model.factorOfSafety, nc(model.factorOfSafety))
  row(metricsDl, 'Structural margin', model.margin, nc(model.margin))
  row(metricsDl, 'Removal displacement', model.removalDisplacement, nc(model.removalDisplacement))
  row(metricsDl, 'λ without block', model.lambdaWithout, nc(model.lambdaWithout))
  row(metricsDl, 'Structural limitations', model.limitations, nc(model.limitations))
  root.append(metricsDl)
  return model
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

  const model = renderBlockInspection(root, block)

  if (model) {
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
