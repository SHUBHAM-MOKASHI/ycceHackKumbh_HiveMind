// Scene source panel (Site Mapping module): pick a stored backend scene, generate a synthetic
// collapse scene, and run keystone analysis / void extraction on it. All backend scenes are
// SIMULATION-DERIVED; the handmade demo scene stays available and is labelled as such.

import { riskCounts } from '../scene-source.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

function button(text, onClick, { primary = false, disabled = false, title = null } = {}) {
  const b = el('button', primary ? 'button lab-primary' : 'button', text)
  b.type = 'button'
  b.disabled = disabled
  if (title) b.title = title
  b.addEventListener('click', () => {
    if (!b.disabled && onClick) onClick()
  })
  return b
}

export const DEMO_SCENE_ID = 'demo-scene'

export function renderScenePanel(
  root,
  {
    backendReachable = false,
    mockMode = false,
    scenes = [],
    currentSceneId = DEMO_SCENE_ID,
    sceneLabel = '',
    blocks = [],
    busy = null,
    error = null,
    notice = null,
    voids = null,
    keystones = null,
    onSelectScene = null,
    onGenerate = null,
    onKeystones = null,
    onExtractVoids = null,
    onImport = null,
    importInfo = null,
  } = {},
) {
  root.replaceChildren()
  const live = backendReachable && !mockMode
  const isDemo = currentSceneId === DEMO_SCENE_ID

  const sel = document.createElement('select')
  sel.setAttribute('aria-label', 'Active scene')
  const demo = document.createElement('option')
  demo.value = DEMO_SCENE_ID
  demo.textContent = 'Handmade demo scene (synthetic, not analysed)'
  sel.append(demo)
  for (const s of scenes) {
    const o = document.createElement('option')
    o.value = s.scene_id
    o.textContent = `${s.scene_id} · ${s.blocks} blocks · settle ${s.settle_status ?? '?'}`
    sel.append(o)
  }
  sel.value = currentSceneId
  sel.disabled = Boolean(busy) || !live
  sel.addEventListener('change', () => onSelectScene && onSelectScene(sel.value))
  const field = el('label', 'lab-field')
  field.append(el('span', 'small', 'Active scene'), sel)
  root.append(field)
  root.append(el('p', 'small muted', sceneLabel))

  const seedWrap = el('label', 'lab-field')
  seedWrap.append(el('span', 'small', 'Generator seed'))
  const seed = document.createElement('input')
  seed.type = 'number'
  seed.min = '0'
  seed.value = '42'
  seedWrap.append(seed)
  const typeWrap = el('label', 'lab-field')
  typeWrap.append(el('span', 'small', 'Collapse type'))
  const type = document.createElement('select')
  for (const [v, t] of [['v_shape', 'V-shape (lean-to pair)'], ['a_frame', 'A-frame']]) {
    const o = document.createElement('option')
    o.value = v
    o.textContent = t
    type.append(o)
  }
  typeWrap.append(type)
  root.append(typeWrap, seedWrap)

  const actions = el('div', 'button-row')
  actions.append(
    button(busy === 'generate' ? 'Generating + settling…' : 'Generate scene', () =>
      onGenerate && onGenerate({ type: type.value, seed: Number(seed.value) || 0 }), {
      primary: true,
      disabled: Boolean(busy) || !live,
      title: 'Synthetic generator, settled in PyBullet (SIMULATION-DERIVED)',
    }),
    button(busy === 'keystones' ? 'Testing each block…' : 'Keystone analysis', () => onKeystones && onKeystones(), {
      disabled: Boolean(busy) || !live || isDemo,
      title: 'Remove each block in simulation and measure displacement of the rest (about 1 min)',
    }),
    button(busy === 'voids' ? 'Extracting…' : 'Extract voids & openings', () => onExtractVoids && onExtractVoids(), {
      disabled: Boolean(busy) || !live || isDemo,
    }),
  )
  root.append(actions)

  // Import external geometry (each part becomes one box; see backend importer)
  const imp = el('details', 'small')
  imp.append(el('summary', null, 'Import geometry (JSON blocks, OBJ, STL, PLY, XYZ/CSV)'))
  const fileIn = document.createElement('input')
  fileIn.type = 'file'
  fileIn.accept = '.json,.obj,.stl,.ply,.xyz,.csv,.txt'
  fileIn.setAttribute('aria-label', 'Geometry file')
  const upSel = document.createElement('select')
  for (const [v, t] of [['z', 'z-up'], ['y', 'y-up (convert)']]) {
    const o = document.createElement('option')
    o.value = v
    o.textContent = t
    upSel.append(o)
  }
  const upWrap = el('label', 'lab-field')
  upWrap.append(el('span', 'small', 'File up axis'), upSel)
  const fixedIn = document.createElement('input')
  fixedIn.type = 'text'
  fixedIn.placeholder = 'block_001, block_002'
  const fixedWrap = el('label', 'lab-field')
  fixedWrap.append(el('span', 'small', 'Fixed (support) block ids'), fixedIn)
  const groundChk = document.createElement('input')
  groundChk.type = 'checkbox'
  const groundWrap = el('label', 'toggle')
  groundWrap.append(groundChk, el('span', null, 'Fix every block touching the ground'))
  imp.append(fileIn, upWrap, fixedWrap, groundWrap,
    button(busy === 'import' ? 'Importing + settling…' : 'Import scene', () => {
      const f = fileIn.files?.[0]
      if (f && onImport) onImport(f, { upAxis: upSel.value, fixedIds: fixedIn.value, fixGroundContact: groundChk.checked })
    }, { disabled: Boolean(busy) || !live }))
  imp.append(el('p', 'small muted', 'Meshes and point clouds are approximated by one box per part; fill ratio and overlaps are reported.'))
  root.append(imp)
  if (importInfo) {
    const w = importInfo.warnings || []
    root.append(el('p', 'small muted', `Imported ${importInfo.filename} (${importInfo.format}): ${importInfo.blocks} blocks, ${(importInfo.dropped || []).length} parts dropped. ${importInfo.method}`))
    for (const msg of w) root.append(el('p', 'small status-warn', msg))
  }

  if (!live) {
    root.append(
      el('p', 'small status-warn', mockMode ? 'Fixture replay mode: backend scenes disabled.' : 'Backend unavailable — scene generation and analysis disabled.'),
    )
  }
  if (busy) root.append(el('p', 'small muted', 'Running locally… the 3D view updates when it finishes.'))
  if (notice) root.append(el('p', 'small status-ok', notice))
  if (error) {
    const box = el('div', 'card status-err-box')
    box.setAttribute('role', 'alert')
    box.append(el('p', 'small status-err', error))
    root.append(box)
  }

  const counts = riskCounts(blocks)
  const dl = el('dl', 'kv small')
  const row = (k, v, cls = null) => dl.append(el('dt', null, k), el('dd', cls, v))
  row('Blocks', blocks.length)
  if (isDemo) {
    row('Risk colours', 'illustrative only (handmade demo, no analysis run)', 'muted')
  } else {
    row('Keystone (RED)', counts.RED, counts.RED ? 'status-err' : null)
    row('Inconclusive (AMBER)', counts.AMBER, counts.AMBER ? 'status-warn' : null)
    row('Safe under test (GREEN)', counts.GREEN)
    row('Not tested', counts.UNKNOWN, counts.UNKNOWN ? 'muted' : null)
  }
  if (keystones) {
    row('Removal threshold', `${(keystones.test?.threshold_m ?? 0.05) * 100} cm net displacement`)
  }
  if (voids) row('Observation', voids.observation?.method ?? '—')
  root.append(dl)
  if (voids) {
    const pct = (f) => (typeof f === 'number' ? `${Math.round(f * 100)} %` : '—')
    const m = (v) => (typeof v === 'number' ? `${v.toFixed(1)} m` : '—')
    root.append(el('h3', null, `Cavities (${(voids.cavities || []).length})`))
    const cl = el('ul', 'item-list')
    for (const c of voids.cavities || []) {
      const li = el('li')
      li.append(el('span', 'item-title', c.id), el('span', 'item-meta',
        `${c.volume_m3?.toFixed(1)} m³ · ${pct(c.accessible_fraction)} reachable · ${c.access_status ?? '—'}`))
      cl.append(li)
    }
    root.append(cl)
    root.append(el('h3', null, `Openings (${(voids.openings || []).length})`))
    const ol = el('ul', 'item-list')
    for (const o of voids.openings || []) {
      const li = el('li')
      const tag = el('span', `chip chip-${(o.status || 'unknown').toLowerCase()}`, o.status === 'TOO_NARROW' ? 'too narrow' : (o.status || '?').toLowerCase())
      li.append(el('span', 'item-title', o.id), tag, el('span', 'item-meta',
        `crawl depth ${m(o.reachable_depth_m)}${o.open_through ? ' · open through' : ` · line of sight ${m(o.straight_depth_m)}`}`))
      ol.append(li)
    }
    root.append(ol)
  }
  if (keystones) {
    root.append(
      el(
        'p',
        'small muted',
        'GREEN means the removal test stayed under the threshold in simulation; it does not mean the block is safe to remove.',
      ),
    )
  }
}
