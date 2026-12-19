import { COLLAPSE_PATTERNS } from '../scenario.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text != null) node.textContent = text
  return node
}

const STATUS_ICON = { pending: '○', running: '◌', done: '✓', failed: '✕', skipped: '–' }

/**
 * Collapse-scenario walkthrough card (Mission Overview).
 * state: { photoUrl, photoName, pattern, seed, steps, sections, running, error }
 */
export function renderScenarioPanel(root, state, { onPhoto, onPattern, onSeed, onRun, backendReachable }) {
  root.replaceChildren()
  root.classList.add('scenario')

  const intro = el('p', 'small muted',
    'Upload a photo of a collapsed building, pick the collapse pattern it shows, and run the full chain: ' +
    'defect inspection, 3D rubble model, keystone test, voids and a clearance-checked candidate route.')
  root.append(intro)

  const grid = el('div', 'scenario-grid')
  const left = el('div', 'scenario-photo')
  if (state.photoUrl) {
    const img = document.createElement('img')
    img.src = state.photoUrl
    img.alt = 'Uploaded photo of the collapsed building'
    left.append(img)
  } else {
    left.append(el('div', 'scenario-photo-empty', 'No photo yet'))
  }
  const fileLabel = el('label', 'button file-button', state.photoUrl ? 'Change photo' : 'Choose photo…')
  const file = document.createElement('input')
  file.type = 'file'
  file.accept = '.jpg,.jpeg,.png'
  file.hidden = true
  file.addEventListener('change', () => file.files?.[0] && onPhoto(file.files[0]))
  fileLabel.append(file)
  left.append(fileLabel)
  if (state.photoName) left.append(el('p', 'small muted', state.photoName))

  const right = el('div', 'scenario-controls')
  right.append(el('span', 'field-label', 'Collapse pattern seen in the photo'))
  for (const [key, p] of Object.entries(COLLAPSE_PATTERNS)) {
    const opt = el('label', `pattern-option${state.pattern === key ? ' selected' : ''}`)
    const radio = document.createElement('input')
    radio.type = 'radio'
    radio.name = 'collapse-pattern'
    radio.value = key
    radio.checked = state.pattern === key
    radio.addEventListener('change', () => onPattern(key))
    opt.append(radio, el('span', null, p.label))
    right.append(opt)
  }
  const seedWrap = el('label', 'lab-field')
  seedWrap.append(el('span', 'small', 'Model variant (seed)'))
  const seed = document.createElement('input')
  seed.type = 'number'
  seed.min = '0'
  seed.step = '1'
  seed.value = String(state.seed)
  seed.addEventListener('change', () => onSeed(Number(seed.value)))
  seedWrap.append(seed)
  right.append(seedWrap)

  const run = el('button', 'button lab-primary', state.running ? 'Running scenario…' : 'Run collapse scenario')
  run.type = 'button'
  run.disabled = Boolean(state.running) || !backendReachable
  run.addEventListener('click', onRun)
  right.append(run)
  if (!backendReachable) right.append(el('p', 'small status-warn', 'Start the local backend to run the scenario.'))
  grid.append(left, right)
  root.append(grid)

  const list = el('ol', 'stepper')
  for (const s of state.steps) {
    const li = el('li', `step step-${s.status}`)
    li.append(el('span', 'step-icon', STATUS_ICON[s.status] || '○'))
    const body = el('div', 'step-body')
    body.append(el('span', 'step-label', s.label))
    if (s.detail) body.append(el('span', 'step-detail', s.detail))
    li.append(body)
    list.append(li)
  }
  root.append(list)

  if (state.error) {
    const err = el('div', 'card status-err-box')
    err.setAttribute('role', 'alert')
    err.append(el('p', 'small status-err', state.error))
    root.append(err)
  }

  if (state.sections?.length) {
    const ex = el('div', 'scenario-explain')
    for (const sec of state.sections) {
      const box = el('section', 'explain-section')
      box.append(el('h3', null, sec.title))
      for (const line of sec.body) box.append(el('p', 'small', line))
      ex.append(box)
    }
    root.append(ex)
  }
}
