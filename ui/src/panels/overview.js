function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

/**
 * Pure summary builder for Mission Overview KPI cards.
 * Never fabricates metrics; unavailable results show NOT COMPUTABLE or NOT EXECUTED.
 */
export function buildOverviewMetrics({
  detection = null,
  structural = null,
  shoring = null,
  route = null,
  blockCount = 0,
  lastAnalysisAt = null,
}) {
  const activeStruct = shoring || structural
  const candCount =
    detection?.decisionInfo?.decision === 'SURVIVOR CANDIDATE'
      ? '1 (CANDIDATE)'
      : detection
        ? '0 (NONE)'
        : 'NOT EXECUTED'

  const sensorsVal =
    detection?.metrics?.activeSensors !== null && detection?.metrics?.activeSensors !== undefined
      ? `${detection.metrics.activeSensors} / ${detection.sensors.length}`
      : 'NOT COMPUTABLE'

  const routesVal = route?.candidates
    ? `${route.candidates.filter((c) => c.canRenderPath).length} / ${route.candidates.length}`
    : 'NOT EXECUTED'

  const criticalVal = activeStruct
    ? String(activeStruct.riskCounts?.RED ?? 0)
    : 'NOT COMPUTABLE'

  const minFos = activeStruct
    ? activeStruct.lambdaAfter ?? activeStruct.lambdaMax
    : null

  const completeness = activeStruct
    ? `${activeStruct.totalBlocks || blockCount} blocks modeled`
    : `${blockCount} demo boxes (unsolved)`

  return [
    { label: 'Possible survivor candidates', value: candCount },
    { label: 'Available sensors', value: sensorsVal },
    { label: 'Identified cavities', value: route?.candidates?.[0]?.canRenderPath ? 'Void path found' : 'NOT COMPUTABLE' },
    { label: 'Candidate routes', value: routesVal },
    { label: 'Potentially critical blocks', value: criticalVal },
    { label: 'Min modeled FoS', value: minFos !== null && minFos !== undefined ? minFos.toFixed(2) : 'NOT COMPUTABLE' },
    { label: 'Structural completeness', value: completeness },
    { label: 'Last analysis', value: lastAnalysisAt || 'NOT EXECUTED' },
  ]
}

export function renderOverviewPanel(root, state) {
  root.replaceChildren()
  const cards = buildOverviewMetrics(state)
  const grid = el('div', 'overview-grid')
  for (const item of cards) {
    const card = el('div', 'kpi-card')
    card.append(el('div', 'kpi-label', item.label), el('div', 'kpi-val', item.value))
    grid.append(card)
  }
  root.append(grid)
  root.append(
    el(
      'p',
      'note',
      'Select an operations module on the left rail to run detection, structural analysis, shoring, or rescue route planning.',
    ),
  )
}
