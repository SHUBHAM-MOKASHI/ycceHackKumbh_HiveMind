import { RISK_COLOURS } from '../blocks.js'

// Metrics that the demonstration scene cannot compute. Each is shown as "Not computable".
const UNAVAILABLE_METRICS = [
  { label: 'Displacement on removal', reason: 'No removal simulation for this demonstration scene' },
  { label: 'Margin to 5 cm threshold', reason: 'No removal simulation for this demonstration scene' },
  { label: 'Residual bearing capacity', reason: 'No capacity model for this demonstration scene' },
  { label: 'Governing factor of safety', reason: 'No structural solver output for this demonstration scene' },
]

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined) node.textContent = text
  return node
}

function formatTriple(values) {
  return values.map((v) => Number(v).toFixed(2)).join(' × ')
}

function formatVector(values) {
  return values.map((v) => Number(v).toFixed(3)).join(', ')
}

function row(dl, term, value) {
  dl.append(el('dt', null, term), el('dd', null, value))
}

/**
 * Renders the selected-block panel into `root`. Pass null when nothing is selected.
 * All text is set with textContent. No structural values are computed or invented here.
 */
export function renderBlockPanel(root, block) {
  root.replaceChildren()

  if (!block) {
    root.append(
      el('p', 'muted', 'No block selected.'),
      el('p', 'muted small', 'Click a block in the viewport to select it. Click empty space to clear.'),
    )
    return
  }

  const heading = el('div', 'block-heading')
  heading.append(el('span', 'block-id', block.id))
  const chip = el('span', 'risk-chip', block.demoRisk)
  chip.style.background = RISK_COLOURS[block.demoRisk]
  heading.append(chip)
  root.append(heading)

  root.append(el('p', 'note', 'Demonstration category only (synthetic). Not a structural assessment.'))

  const geometry = el('dl', 'kv')
  row(geometry, 'Dimensions (demo units)', formatTriple(block.dims))
  row(geometry, 'Position (x, y, z)', formatVector(block.pos))
  row(geometry, 'Orientation (x, y, z, w)', formatVector(block.quat))
  root.append(el('h3', null, 'Demonstration geometry'), geometry)

  root.append(el('h3', null, 'Scientific metrics'))
  const list = el('dl', 'metrics')
  for (const metric of UNAVAILABLE_METRICS) {
    const item = el('div', 'metric')
    item.append(
      el('dt', null, metric.label),
      el('dd', 'not-computable', 'Not computable'),
      el('dd', 'small muted', metric.reason),
    )
    list.append(item)
  }
  root.append(list)

  root.append(
    el(
      'p',
      'small muted',
      'Engineer review required. No displacement, safety factor, residual capacity or likelihood is shown for this demonstration block.',
    ),
  )
}
