// Rescue Mode: a guided, four-step workflow for field teams.
//   1. Upload a site photo (or choose the labelled synthetic demo site)
//   2. Analyze Disaster Site (depth -> point cloud -> visible-surface mesh, all local)
//   3. Confirm the proposed rescue load (the only number the operator must enter)
//   4. Rescue dashboard (every scientific value comes from a backend response)
// Nothing here fabricates geometry, scale, strength or survivor positions. Unavailable results are shown
// as NOT COMPUTABLE or NOT ASSESSED with the reason. The Advanced Mode console is unchanged.
import * as THREE from 'three'
import './rescue.css'
import { buildVisibleSurfaceMesh } from '../reconstruction/mesh-builder.js'
import { createReconViewer } from '../reconstruction/viewer.js'
import { createRouteLayer } from '../reconstruction/route-layer.js'
import { parseSceneContract } from '../reconstruction/scene-model.js'
import {
  cloudToArrays,
  computeLoadAssessment,
  computeRoutes,
  fetchScientificStatus,
  ReconstructionError,
  runDepth,
  runPointCloud,
} from '../reconstruction/api.js'
import { buildLoadRequest, buildRouteRequest, DEMO_SITE } from './rescue-site.js'
import {
  contactIssues,
  toMetres,
  blockProblems,
  buildHypothesisScene,
  calibrateScale,
  contactLimitsFrom,
  hypothesisReadiness,
  loadTargetFor,
} from './hypothesis.js'
import {
  capacityForSource,
  classifyBlocks,
  DEFAULT_RESCUE_LOAD_KG,
  missingInformation,
  NOT_ASSESSED,
  NOT_COMPUTABLE,
  PROVENANCE,
  routeSummary,
  validateRescueLoad,
} from './rescue-model.js'

const MAX_UPLOAD_BYTES = 25 * 1024 * 1024
const ACCEPT_TYPES = ['image/jpeg', 'image/png']
const MESH_COLUMNS = 320

const STEPS = Object.freeze([
  { id: 'upload', label: '1 · Upload photo' },
  { id: 'analyze', label: '2 · Analyze site' },
  { id: 'inputs', label: '3 · Inputs & calibration' },
  { id: 'dashboard', label: '4 · Rescue dashboard' },
])

function blankDraft() {
  return { id: '', type: 'slab', dims: ['', '', ''], material: '', mass: '', density: '', friction: '', support: '', fixed: false, supportedBy: 'ground', limit: '', centreRel: null }
}
const numOrNull = (v) => (String(v ?? '').trim() === '' ? null : Number(v))
const BLOCK_TYPES = ['slab', 'column', 'beam', 'wall', 'rubble_block', 'proposed_support']

const ICON = { pending: '○', running: '…', done: '✓', failed: '✗', skipped: '–' }

function h(tag, attrs = {}, children = []) {
  const el = document.createElement(tag)
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue
    if (k === 'class') el.className = v
    else if (k === 'text') el.textContent = v
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v)
    else el.setAttribute(k, v === true ? '' : String(v))
  }
  for (const c of [].concat(children)) {
    if (c === null || c === undefined || c === false) continue
    el.append(c instanceof Node ? c : document.createTextNode(String(c)))
  }
  return el
}

const errText = (err) => (err instanceof ReconstructionError ? err.message : `Unexpected error: ${err?.message ?? err}`)

function loadImageEl(src) {
  return new Promise((resolve, reject) => {
    const im = new Image()
    im.onload = () => resolve(im)
    im.onerror = () => reject(new Error('The image could not be decoded.'))
    im.src = src
  })
}

const fmtKg = (v) => (Number.isFinite(Number(v)) ? (Math.round(Number(v) * 10) / 10).toLocaleString('en-IN') : '—')

/** Mounts Rescue Mode into `root`. Returns { show, hide, dispose }. */
export function mountRescueMode(root, options = {}) {
  const openAdvanced = typeof options.openAdvanced === 'function' ? options.openAdvanced : () => {}
  const state = {
    step: 0,
    source: null, // 'PHOTO' | 'SYNTHETIC'
    file: null,
    fileUrl: null,
    depth: null,
    depthUrl: null,
    meshReady: false,
    sceneContract: null,
    analysing: false,
    analysisDone: false,
    dashboardVisited: false,
    dashboardBusy: false,
    proposedKg: DEFAULT_RESCUE_LOAD_KG,
    returnExtraKg: 0,
    computedKg: null, // the load the current load/route results were computed for
    load: null,
    loadError: null,
    route: null,
    routeError: null,
    progress: [],
    error: null,
    token: 0,
    sha256: null,
    hypothesisRun: false,
    hypProblems: [],
    hyp: {
      pickA: null,
      pickB: null,
      measured: '',
      calib: null,
      blocks: [],
      arm: null, // 'A' | 'B' | 'centre' while waiting for a click on the 3D view
      loadBlockId: null,
      draft: blankDraft(),
      message: '',
    },
  }

  // Stable DOM nodes. The 3D viewer binds to viewportHost, so it survives every re-render.
  const viewportHost = h('div', { class: 'resc-viewport' })
  const viewportWrap = h('div', { class: 'resc-viewport-wrap', 'aria-label': '3D site view' }, [
    viewportHost,
    h('p', { class: 'resc-viewport-caption small muted', id: 'resc-viewport-caption' }),
  ])
  let viewer = null
  let routeLayer = null
  let riskGroup = null

  const stepper = h('ol', { class: 'resc-stepper', 'aria-label': 'Rescue workflow steps' })
  const engineLine = h('p', { class: 'resc-engines small', role: 'status' }, 'Checking local engines…')
  const layout = h('div', { class: 'resc-layout' })
  // Picking: when an arm is set, the next click on the 3D view takes the nearest cloud point.
  viewportHost.addEventListener('click', (e) => {
    if (!state.hyp.arm || !viewer) return
    const hit = viewer.nearestCloudPoint(e.clientX, e.clientY)
    if (!hit) {
      state.hyp.message = 'No point of the reconstruction is near that click. Click closer to the reconstructed surface.'
      return render()
    }
    if (state.hyp.arm === 'A') { state.hyp.pickA = hit.position; state.hyp.calib = null }
    else if (state.hyp.arm === 'B') { state.hyp.pickB = hit.position; state.hyp.calib = null }
    else if (state.hyp.arm === 'centre') state.hyp.draft.centreRel = hit.position
    state.hyp.arm = null
    state.hyp.message = ''
    render()
  })

  const modeBar = h('div', { class: 'resc-modebar' }, [
    h('span', { class: 'resc-brand', text: 'SUB-SURFACE · Rescue Mode' }),
    h('span', { class: 'small muted', text: 'Technical tools: top-right “Advanced Mode”' }),
  ])
  const disclaimer = h('p', { class: 'resc-disclaimer', role: 'note' }, [
    'Decision support only. Every result needs engineer and field-team verification. Nothing here certifies a route or a structure as safe.',
  ])
  root.replaceChildren(modeBar, engineLine, stepper, layout, disclaimer)

  // ---------- progress ----------
  function setProgress(id, label, status, detail = '') {
    const row = state.progress.find((p) => p.id === id)
    if (row) Object.assign(row, { label, status, detail })
    else state.progress.push({ id, label, status, detail })
  }
  function progressList() {
    return h('ul', { class: 'resc-progress', 'aria-live': 'polite' }, state.progress.map((p) =>
      h('li', { class: `resc-prog-${p.status}` }, [
        h('span', { class: 'resc-prog-icon', 'aria-hidden': 'true', text: ICON[p.status] ?? '○' }),
        h('span', { class: 'resc-prog-label', text: p.label }),
        p.detail ? h('span', { class: 'resc-prog-detail small', text: p.detail }) : null,
      ]),
    ))
  }

  // ---------- navigation ----------
  function renderStepper() {
    stepper.replaceChildren(...STEPS.map((s, i) => {
      const cls = i === state.step ? 'resc-step resc-step-current' : i < state.step ? 'resc-step resc-step-done' : 'resc-step'
      const disabled = (i === 1 && !state.source) || (i === 2 && !state.analysisDone) || (i === 3 && !state.dashboardVisited)
      return h('li', { class: cls }, [
        h('button', {
          type: 'button',
          class: 'resc-step-btn',
          disabled,
          'aria-current': i === state.step ? 'step' : null,
          onclick: () => goStep(i),
          text: s.label,
        }),
      ])
    }))
  }

  function goStep(i) {
    state.step = i
    render()
  }

  // ---------- step 1: upload ----------
  function resetAnalysis() {
    state.token++
    state.progress = []
    state.depth = null
    state.meshReady = false
    state.analysisDone = false
    state.dashboardVisited = false
    state.load = null
    state.route = null
    state.loadError = null
    state.routeError = null
    state.computedKg = null
    state.hypothesisRun = false
    state.hypProblems = []
    state.hyp = { pickA: null, pickB: null, measured: '', calib: null, blocks: [], arm: null, loadBlockId: null, draft: blankDraft(), message: '' }
    if (state.depthUrl) URL.revokeObjectURL(state.depthUrl)
    state.depthUrl = null
    if (viewer) {
      clearRiskGroup()
      routeLayer?.clear()
    }
  }

  function onFile(file) {
    state.error = null
    if (!file) {
      if (state.source === 'PHOTO') {
        state.source = null
        state.file = null
        resetAnalysis()
      }
      return render()
    }
    if (!ACCEPT_TYPES.includes(file.type)) {
      state.error = 'Only JPEG or PNG photographs are accepted.'
      return render()
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      state.error = 'The photograph is larger than 25 MB.'
      return render()
    }
    resetAnalysis()
    if (state.fileUrl) URL.revokeObjectURL(state.fileUrl)
    state.source = 'PHOTO'
    state.file = file
    state.fileUrl = URL.createObjectURL(file)
    render()
  }

  async function chooseSynthetic() {
    state.error = null
    resetAnalysis()
    try {
      const res = await fetch(DEMO_SITE.fixture, { cache: 'no-store' })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const payload = await res.json()
      const parsed = parseSceneContract(payload)
      if (!parsed.ok) throw new Error(parsed.errors.join('; '))
      state.sceneContract = payload
      state.source = 'SYNTHETIC'
      state.file = null
    } catch (err) {
      state.source = null
      state.error = `The synthetic demo site could not be loaded: ${err.message}`
    }
    render()
  }

  function renderUpload() {
    const input = h('input', {
      type: 'file',
      accept: ACCEPT_TYPES.join(','),
      id: 'resc-file',
      class: 'resc-file',
      'aria-label': 'Choose a site photograph (JPEG or PNG, up to 25 MB)',
      onchange: (e) => onFile(e.target.files?.[0] ?? null),
    })
    return h('section', { class: 'resc-card resc-step-panel' }, [
      h('h2', { text: 'Upload a photograph of the site' }),
      h('p', { class: 'resc-lead', text: 'Use a clear photo taken from outside the rubble. JPEG or PNG, up to 25 MB. It is processed on this computer only.' }),
      h('label', { class: 'resc-upload', for: 'resc-file' }, [h('span', { class: 'resc-upload-title', text: 'Choose photograph' }), input]),
      state.source === 'PHOTO' ? h('p', { class: 'resc-msg', role: 'status', text: `Selected: ${state.file.name}` }) : null,
      h('div', { class: 'resc-divider', text: 'or' }),
      h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => chooseSynthetic(), text: 'Use the labelled synthetic demo site' }),
      h('p', { class: 'resc-note small', text: 'The demo site is a synthetic benchmark for demonstration only. It is not a real structure.' }),
      state.error ? h('p', { class: 'resc-error', role: 'alert', text: state.error }) : null,
      h('div', { class: 'resc-actions' }, [
        h('button', { type: 'button', class: 'resc-btn resc-btn-primary', disabled: !state.source, onclick: () => goStep(1), text: 'Next: analyze site →' }),
      ]),
    ])
  }

  // ---------- step 2: analyze ----------
  function ensureViewer() {
    if (viewer) return viewer
    viewer = createReconViewer(viewportHost, {})
    viewer.setBackground('#0b1220')
    routeLayer = createRouteLayer()
    riskGroup = new THREE.Group()
    riskGroup.name = 'rescue-risk'
    viewer.setOverlay('rescue-route', routeLayer.group)
    viewer.setOverlay('rescue-risk', riskGroup)
    return viewer
  }

  async function analyse() {
    if (state.analysing) return
    state.analysing = true
    state.error = null
    state.progress = []
    render()
    try {
      if (state.source === 'PHOTO') await analysePhoto()
      else await loadSyntheticSite()
      state.analysisDone = true
    } catch (err) {
      state.error = errText(err)
      state.analysisDone = false
    } finally {
      state.analysing = false
      render()
    }
  }

  async function analysePhoto() {
    const file = state.file
    setProgress('depth', 'Depth estimation', 'running', 'Depth Anything V2 on local CPU…')
    render()
    const depthRes = await runDepth(file)
    state.depth = depthRes.depth
    state.sha256 = depthRes.image?.sha256 ?? null
    setProgress('depth', 'Depth estimation', 'done', `${depthRes.depth.input_size?.join(' × ') ?? ''} · relative inverse depth, not metres`)
    if (state.depth.preview_png_base64) state.depthUrl = `data:image/png;base64,${state.depth.preview_png_base64}`

    setProgress('cloud', 'Point cloud', 'running', 'RGB point cloud…')
    render()
    const cloud = await runPointCloud(file, { maxPoints: 150000 })
    const arrays = cloudToArrays(cloud)
    setProgress('cloud', 'Point cloud', 'done', `${arrays.count.toLocaleString('en-IN')} points · relative units`)

    setProgress('mesh', 'Visible-surface mesh', 'running', 'Building surface from depth…')
    render()
    const v = ensureViewer()
    v.setCloud(arrays, cloud.metadata.bounding_box)
    let meshed = false
    try {
      const depthImg = await loadImageEl(state.depthUrl)
      const photoImg = await loadImageEl(state.fileUrl)
      const cols = MESH_COLUMNS
      const rows = Math.max(24, Math.round((cols * depthImg.naturalHeight) / Math.max(1, depthImg.naturalWidth)))
      const canvas = document.createElement('canvas')
      canvas.width = cols
      canvas.height = rows
      const ctx = canvas.getContext('2d')
      ctx.drawImage(depthImg, 0, 0, cols, rows)
      const rgba = ctx.getImageData(0, 0, cols, rows).data
      const depthNorm = new Float32Array(cols * rows)
      for (let i = 0; i < cols * rows; i++) depthNorm[i] = rgba[i * 4] / 255
      const mesh = buildVisibleSurfaceMesh({ depthNorm, width: cols, height: rows, horizontalFovDeg: 60 })
      v.setSurfaceMesh(mesh, photoImg)
      meshed = mesh.triangleCount > 0
    } catch {
      meshed = false
    }
    state.meshReady = meshed
    setProgress('mesh', 'Visible-surface mesh', meshed ? 'done' : 'failed',
      meshed ? 'AI-estimated surface with photo texture' : 'Surface not built; the point cloud is shown instead')
    v.setLayer('surface', meshed)
    v.setLayer('cloud', true)
    v.fitView('iso')
    setProgress('science', 'Scientific assessment', 'skipped',
      'A single photo has no metric scale or confirmed blocks, so no load, route or shoring result is computed. See Advanced Mode for the manual scene workflow.')
  }

  async function loadSyntheticSite() {
    setProgress('scene', 'Synthetic demo site', 'running', 'Loading…')
    render()
    const parsed = parseSceneContract(state.sceneContract)
    if (!parsed.ok) throw new Error(parsed.errors.join('; '))
    setProgress('scene', 'Synthetic demo site', 'done', `${parsed.objects.length} objects · ${PROVENANCE.SYNTHETIC}`)
    const v = ensureViewer()
    v.setObjects(parsed.objects)
    v.setLayer('objects', true)
    v.setLayer('surface', false)
    v.setLayer('cloud', false)
    v.fitView('iso')
    setProgress('science', 'Scientific assessment', 'skipped', 'Runs on the dashboard with your rescue inputs.')
  }

  function renderAnalyze() {
    const canStart = Boolean(state.source) && !state.analysing
    return h('section', { class: 'resc-card resc-step-panel' }, [
      h('h2', { text: 'Analyze the disaster site' }),
      h('p', { class: 'resc-lead', text: state.source === 'PHOTO'
        ? 'Depth estimation, point cloud and surface mesh run on this computer. This can take a minute on a laptop CPU.'
        : 'Loads the labelled synthetic demo site for the rescue assessment.' }),
      h('button', {
        type: 'button',
        class: 'resc-btn resc-btn-analyze',
        disabled: !canStart,
        onclick: analyse,
        text: state.analysing ? 'Analyzing…' : 'Analyze Disaster Site',
      }),
      progressList(),
      state.error ? h('p', { class: 'resc-error', role: 'alert', text: state.error }) : null,
      state.error && state.source === 'PHOTO'
        ? h('p', { class: 'resc-note small', text: 'No geometry is shown for a failed analysis. Check that the local backend is running and the depth model weights are installed.' })
        : null,
      state.analysisDone ? h('p', { class: 'resc-msg', role: 'status', text: 'Analysis complete. Continue to rescue inputs.' }) : null,
      h('div', { class: 'resc-actions' }, [
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(0), text: '← Back' }),
        h('button', { type: 'button', class: 'resc-btn resc-btn-primary', disabled: !state.analysisDone, onclick: () => goStep(2), text: 'Next: rescue inputs →' }),
      ]),
    ])
  }

  // ---------- step 3: inputs ----------
  function renderInputs() {
    const known = [
      state.source === 'PHOTO'
        ? `Photo: ${state.file?.name ?? 'site photo'} (${PROVENANCE.PHOTO})`
        : `Demo site: ${DEMO_SITE.name} (${PROVENANCE.SYNTHETIC})`,
    ]
    if (state.depth) known.push(`Depth model: ${state.depth.model_id}, device ${state.depth.device}`)
    if (state.source === 'SYNTHETIC') {
      known.push('Scale: metres by construction (synthetic benchmark).')
      known.push('Support strength: a SYNTHETIC demo limit, declared for the benchmark only (not a material property).')
    }
    return h('section', { class: 'resc-card resc-step-panel' }, [
      h('h2', { text: 'Confirm the rescue inputs' }),
      h('p', { class: 'resc-lead', text: 'Only the proposed load is needed. Everything else is filled in automatically or shown as missing.' }),
      h('label', { class: 'resc-field', for: 'resc-load' }, [
        h('span', { text: 'Proposed rescue load (kg)' }),
        h('input', {
          type: 'number', min: '1', step: '5', inputmode: 'decimal', id: 'resc-load', value: String(state.proposedKg),
          oninput: (e) => { state.proposedKg = e.target.value },
        }),
      ]),
      h('label', { class: 'resc-field', for: 'resc-extra' }, [
        h('span', { text: 'Extra mass on return, casualty or stretcher (kg, 0 if none)' }),
        h('input', {
          type: 'number', min: '0', step: '5', inputmode: 'decimal', id: 'resc-extra', value: String(state.returnExtraKg),
          oninput: (e) => { state.returnExtraKg = e.target.value },
        }),
      ]),
      h('div', { class: 'resc-known' }, [
        h('h3', { text: 'Known automatically' }),
        h('ul', {}, known.map((k) => h('li', { text: k }))),
      ]),
      state.error ? h('p', { class: 'resc-error', role: 'alert', text: state.error }) : null,
      h('div', { class: 'resc-actions' }, [
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(1), text: '← Back' }),
        h('button', { type: 'button', class: 'resc-btn resc-btn-primary', onclick: () => showDashboard(), text: 'Show rescue assessment →' }),
      ]),
    ])
  }

  async function showDashboard() {
    state.error = null
    if (state.source === 'PHOTO') return runHypothesis()
    const load = validateRescueLoad(state.proposedKg)
    if (!load.ok) {
      state.error = load.message
      return render()
    }
    const extra = Number(state.returnExtraKg || 0)
    if (!Number.isFinite(extra) || extra < 0) {
      state.error = 'Extra return mass must be 0 kg or more.'
      return render()
    }
    state.proposedKg = load.kg
    state.returnExtraKg = extra
    state.dashboardVisited = true
    state.step = 3
    await runScientific()
  }

  // ---------- step 4: dashboard ----------
  async function runScientific() {
    if (state.source !== 'SYNTHETIC' || !state.sceneContract) {
      state.load = null
      state.route = null
      return render()
    }
    const token = ++state.token
    const kg = Number(state.proposedKg)
    state.dashboardBusy = true
    state.loadError = null
    state.routeError = null
    render()
    const scene = state.sceneContract
    const [loadRes, routeRes] = await Promise.allSettled([
      computeLoadAssessment(buildLoadRequest({ scene, proposedKg: kg, returnExtraKg: Number(state.returnExtraKg || 0) })),
      computeRoutes(buildRouteRequest({ scene })),
    ])
    if (token !== state.token) return
    state.dashboardBusy = false
    state.computedKg = kg
    if (loadRes.status === 'fulfilled') {
      state.load = loadRes.value
    } else {
      state.load = null
      state.loadError = errText(loadRes.reason)
    }
    if (routeRes.status === 'fulfilled') {
      state.route = routeRes.value
    } else {
      state.route = null
      state.routeError = errText(routeRes.reason)
    }
    render()
  }

  function clearRiskGroup() {
    if (!riskGroup) return
    while (riskGroup.children.length) {
      const child = riskGroup.children[0]
      child.traverse((n) => {
        n.geometry?.dispose()
        n.material?.dispose?.()
      })
      riskGroup.remove(child)
    }
  }

  function drawOverlays(objects, risk) {
    if (!viewer || !riskGroup) return
    clearRiskGroup()
    for (const obj of objects) {
      const r = risk.get(obj.id)
      const colour = { RED: 0xef4444, GREEN: 0x22c55e, GRAY: 0x94a3b8 }[r?.state] ?? 0x94a3b8
      const geo = new THREE.BoxGeometry(...obj.dimensions)
      const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.18, depthWrite: false }))
      mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: colour })))
      mesh.position.set(...obj.position)
      mesh.quaternion.set(...obj.rotation)
      riskGroup.add(mesh)
    }
    const candidates = state.route?.status === 'GEOMETRIC_CANDIDATE' ? state.route.candidates ?? [] : []
    routeLayer.setRoutes({
      candidates,
      selectedIndex: 0,
      bounds: { min: DEMO_SITE.route.bounds_min, max: DEMO_SITE.route.bounds_max },
    })
  }

  function renderDashboard() {
    const isSynthetic = state.source === 'SYNTHETIC'
    const checked = validateRescueLoad(state.proposedKg)
    const currentKg = checked.ok ? checked.kg : null
    const objects = isSynthetic && state.sceneContract ? parseSceneContract(state.sceneContract).objects : []
    const capacity = currentKg === null
      ? { state: NOT_COMPUTABLE, reason: checked.message, additional_kg: null }
      : capacityForSource({ source: state.source, response: state.load, proposedKg: currentKg })
    const risk = classifyBlocks({ objects, response: state.load, capacity })
    drawOverlaysSafe(objects, risk)
    const counts = { RED: 0, AMBER: 0, GREEN: 0, GRAY: 0 }
    for (const r of risk.values()) counts[r.state] = (counts[r.state] ?? 0) + 1
    const route = routeSummary(state.route)
    const missing = missingInformation({
      source: state.source,
      hasDeclaredLimits: Boolean(state.load?.entry?.bearing_capacity?.compressive_strength_declared),
      hasAcoustic: false,
      hasOperatorSupports: false,
      hasConfirmedBlocks: false,
      cnnAvailable: false,
    })
    // The model reports STALE when the load differs from the one the last assessment was run for.
    const stale = capacity.state === 'STALE'

    const loadField = h('input', {
      type: 'number', min: '1', step: '5', inputmode: 'decimal', id: 'resc-load-dash', value: String(state.proposedKg),
      'aria-label': 'Proposed rescue load in kilograms',
      oninput: (e) => {
        // Re-render so the capacity card shows "Recalculate" at once, then keep typing focus on the field.
        state.proposedKg = e.target.value
        state.error = null
        render()
        const again = root.querySelector('#resc-load-dash')
        if (again) {
          again.focus()
          again.value = again.value
        }
      },
    })
    const recalc = h('button', {
      type: 'button',
      class: 'resc-btn resc-btn-primary',
      disabled: state.dashboardBusy || !isSynthetic,
      onclick: async () => {
        const c = validateRescueLoad(state.proposedKg)
        if (!c.ok) {
          state.error = c.message
          return render()
        }
        state.proposedKg = c.kg
        state.error = null
        await runScientific()
      },
      text: state.dashboardBusy ? 'Computing…' : 'Recalculate for this load',
    })

    const entryRes = state.load?.entry
    const retRes = state.load?.return
    const lambdaLine = (label, res, kg) => {
      if (!state.load) return `${label} (${fmtKg(kg)} kg): ${NOT_COMPUTABLE}${state.loadError ? ` · ${state.loadError}` : ''}`
      if (res?.status === 'OK' && Number.isFinite(res.multiplier)) return `${label} (${fmtKg(kg)} kg): λ = ${res.multiplier.toFixed(2)}`
      return `${label} (${fmtKg(kg)} kg): ${NOT_COMPUTABLE} · ${res?.reason ?? res?.status ?? 'no result'}`
    }
    const returnKg = (currentKg ?? 0) + Number(state.returnExtraKg || 0)

    return h('div', { class: 'resc-dashboard' }, [
      h('div', { class: 'resc-banner' }, [
        h('span', { class: 'resc-prov', text: isSynthetic ? PROVENANCE.SYNTHETIC : PROVENANCE.PHOTO }),
        state.load?.hypothetical ? h('span', { class: 'resc-prov resc-prov-warn', text: PROVENANCE.OPERATOR }) : null,
      ]),
      state.error ? h('p', { class: 'resc-error', role: 'alert', text: state.error }) : null,
      state.dashboardBusy ? h('p', { class: 'resc-msg', role: 'status', text: 'Running local scientific engines…' }) : null,
      h('div', { class: 'resc-kpis' }, [
        h('div', { class: 'resc-card resc-kpi' }, [
          h('h3', { text: 'Modelled additional load capacity' }),
          h('p', { class: 'resc-kpi-value', text: capacity.state === 'COMPUTED' && !stale ? `${fmtKg(capacity.additional_kg)} kg` : stale ? 'Recalculate' : NOT_COMPUTABLE }),
          h('p', { class: 'small', text: capacity.state === 'COMPUTED' && !stale
            ? `Beyond the proposed ${fmtKg(currentKg)} kg. ${capacity.reason}`
            : (stale ? 'The load changed. Recalculate to update the modelled capacity.' : capacity.reason) }),
          capacity.limiting_mode ? h('p', { class: 'small muted', text: `Limiting mode: ${capacity.limiting_mode}` }) : null,
          isSynthetic && capacity.state === 'COMPUTED'
            ? h('p', { class: 'small muted', text: `Declared for this demo only: ${DEMO_SITE.contactLimits.map((c) => `${c.max_normal_N / 1000} kN on ${c.objects.join('–')}`).join('; ')} (SYNTHETIC DEMO LIMIT, not a material property).` })
            : null,
        ]),
        h('div', { class: 'resc-card resc-kpi' }, [
          h('h3', { text: 'Proposed rescue load' }),
          h('p', { class: 'resc-kpi-value', text: currentKg === null ? '—' : `${fmtKg(currentKg)} kg` }),
          h('div', { class: 'resc-recalc' }, [
            h('label', { class: 'resc-field', for: 'resc-load-dash' }, [h('span', { text: 'Edit (kg)' }), loadField]),
            recalc,
          ]),
          !isSynthetic ? h('p', { class: 'small muted', text: 'Photo sites have no metric load assessment; recalculation needs the synthetic demo site.' }) : null,
        ]),
      ]),
      h('div', { class: 'resc-grid' }, [
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Entry & return assessments' }),
          !isSynthetic ? h('p', { class: 'small', text: `${NOT_COMPUTABLE}: needs a metric scene with measured scale and confirmed blocks.` }) : null,
          isSynthetic && state.load
            ? h('ul', { class: 'resc-list' }, [
              h('li', { text: lambdaLine('Entry', entryRes, currentKg) }),
              h('li', { text: lambdaLine('Return', retRes, returnKg) }),
            ])
            : null,
          isSynthetic && !state.load ? h('p', { class: 'small', text: lambdaLine('Entry', null, currentKg) }) : null,
          h('p', { class: 'small muted', text: 'λ is the modelled multiplier on the configured load. It is not a safety factor.' }),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Critical blocks (modelled)' }),
          objects.length === 0
            ? h('p', { class: 'small', text: 'No blocks are confirmed on this site, so none can be classified. Unobserved areas are UNKNOWN (gray), not free space.' })
            : h('ul', { class: 'resc-legend' }, [
              h('li', { class: 'resc-red', text: `Critical: ${counts.RED}` }),
              h('li', { class: 'resc-amber', text: `Caution: ${counts.AMBER}` }),
              h('li', { class: 'resc-green', text: `Lower modelled risk: ${counts.GREEN}` }),
              h('li', { class: 'resc-gray', text: `Not assessed: ${counts.GRAY}` }),
            ]),
          h('p', { class: 'small muted', text: 'Colours come from the modelled constraint set only. Lower modelled risk is not a safety statement.' }),
        ]),
        h('div', { class: `resc-card resc-route resc-state-${route.state.toLowerCase()}` }, [
          h('h3', { text: route.title }),
          h('p', { class: route.state === 'CANDIDATE' ? 'resc-tag' : 'resc-tag resc-tag-muted', text: route.state === 'CANDIDATE' ? 'Candidate Rescue Route · field verification required' : NOT_COMPUTABLE }),
          h('p', { class: 'small', text: route.state === 'CANDIDATE'
            ? `${route.text} Length ${route.length_m.toFixed(2)} m, minimum clearance ${route.min_clearance_m.toFixed(2)} m (geometric).`
            : route.text }),
          state.routeError ? h('p', { class: 'resc-error small', text: `Route request refused: ${state.routeError}` }) : null,
          h('p', { class: 'small muted', text: `Provenance: ${isSynthetic ? PROVENANCE.SYNTHETIC : PROVENANCE.PHOTO}` }),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Suggested shoring' }),
          h('p', { class: 'resc-tag resc-tag-muted', text: NOT_ASSESSED }),
          h('p', { class: 'small', text: 'Shoring needs operator-defined supports and is evaluated in Advanced Mode (Structural Analysis). No shoring location is suggested here.' }),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Possible survivor location' }),
          h('p', { class: 'resc-tag resc-tag-muted', text: NOT_ASSESSED }),
          h('p', { class: 'small', text: 'No acoustic recording was provided, so no survivor location is shown. Sound-based localisation is in Advanced Mode.' }),
        ]),
      ]),
      h('div', { class: 'resc-card resc-missing' }, [
        h('h3', { text: 'Limitations & missing information' }),
        h('ul', {}, missing.map((m) => h('li', { text: m }))),
        h('p', { class: 'small muted', text: 'Structural safety, real concrete bearing capacity and entry approval are not computed here. Field verification and a qualified engineer are required.' }),
      ]),
      h('div', { class: 'resc-actions' }, [
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(2), text: '← Change rescue inputs' }),
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(0), text: 'Start a new site' }),
      ]),
    ])
  }

  function drawOverlaysSafe(objects, risk) {
    try {
      drawOverlays(objects, risk)
    } catch {
      // The 3D overlay is optional; the numbers and text on the dashboard never depend on it.
    }
  }

  // ---------- Phase 2: operator-assisted metric hypothesis (photo sites only) ----------
  // Every value here is typed or picked by the operator. Nothing is defaulted. The result is labelled
  // OPERATOR-ESTIMATED HYPOTHESIS and is never presented as the photographed structure.
  const fmt3 = (p) => (p ? `(${p.map((v) => v.toFixed(3)).join(', ')})` : 'not picked')

  function applyCalibration() {
    const c = calibrateScale({ pointA: state.hyp.pickA, pointB: state.hyp.pickB, measuredM: state.hyp.measured })
    state.hyp.calib = c.ok ? c : null
    state.hyp.message = c.ok ? '' : c.message
    render()
    drawHypothesisOverlay()
  }

  function addBlock() {
    const d = state.hyp.draft
    const id = d.id.trim()
    const mpu = state.hyp.calib?.metresPerUnit ?? 1
    const dims = d.dims.map((v) => Number(v))
    const problems = []
    if (!id) problems.push('Give the block an ID (for example SLAB-1).')
    if (state.hyp.blocks.some((b) => b.id === id)) problems.push('That ID is already used.')
    if (!d.centreRel) problems.push('Pick the block centre on the 3D view first.')
    if (!state.hyp.calib) problems.push('Calibrate the scale before placing blocks, so dimensions are in metres.')
    if (dims.some((v) => !(v > 0))) problems.push('Enter length, width and height in metres (each greater than 0).')
    if (problems.length) {
      state.hyp.message = problems.join(' ')
      return render()
    }
    const supports = d.support.trim() ? [d.support.trim()] : []
    state.hyp.blocks.push({
      id,
      type: d.type,
      centreM: d.centreRel ? toMetres(d.centreRel, mpu) : null,
      dimensionsM: dims,
      material: d.material.trim() || null,
      mass_kg: numOrNull(d.mass),
      density_kg_m3: numOrNull(d.density),
      friction: numOrNull(d.friction),
      support_conditions: supports,
      fixed: d.fixed,
      supportedBy: d.supportedBy || null,
      compressive_limit_N: numOrNull(d.limit),
    })
    if (!state.hyp.loadBlockId && !d.fixed) state.hyp.loadBlockId = id
    state.hyp.draft = blankDraft()
    state.hyp.message = ''
    render()
    drawHypothesisOverlay()
  }

  function removeBlock(id) {
    state.hyp.blocks = state.hyp.blocks.filter((b) => b.id !== id)
    if (state.hyp.loadBlockId === id) state.hyp.loadBlockId = state.hyp.blocks[0]?.id ?? null
    render()
    drawHypothesisOverlay()
  }

  function drawHypothesisOverlay() {
    if (!viewer || !riskGroup || state.source !== 'PHOTO') return
    clearRiskGroup()
    const mpu = state.hyp.calib?.metresPerUnit ?? 1
    const badIds = new Set(contactIssues(state.hyp.blocks).flatMap((i) => [i.upper, i.lower]))
    for (const b of state.hyp.blocks) {
      const colour = badIds.has(b.id) ? 0xef4444 : blockProblems(b).length ? 0x94a3b8 : 0x22c55e
      const size = b.dimensionsM.map((v) => v / mpu)
      const geo = new THREE.BoxGeometry(...size)
      const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.2, depthWrite: false }))
      mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color: colour })))
      mesh.position.set(...(b.centreM || [0, 0, 0]).map((v) => v / mpu))
      riskGroup.add(mesh)
    }
    for (const [p, colour] of [[state.hyp.pickA, 0xf59e0b], [state.hyp.pickB, 0xf59e0b], [state.hyp.draft.centreRel, 0x22d3ee]]) {
      if (!p) continue
      // Marker radius is a fixed fraction of the cloud extent, so it stays visible at any scale.
      const marker = new THREE.Mesh(new THREE.SphereGeometry(0.02, 12, 12), new THREE.MeshBasicMaterial({ color: colour }))
      marker.position.set(...p)
      riskGroup.add(marker)
    }
  }

  function renderCalibrate() {
    const hyp = state.hyp
    const calib = hyp.calib
    const numField = (label, key, attrs = {}) => h('label', { class: 'resc-field' }, [
      h('span', { text: label }),
      h('input', { type: 'number', step: 'any', inputmode: 'decimal', value: hyp.draft[key], ...attrs,
        oninput: (e) => { hyp.draft[key] = e.target.value } }),
    ])
    const textField = (label, key, attrs = {}) => h('label', { class: 'resc-field' }, [
      h('span', { text: label }),
      h('input', { type: 'text', value: hyp.draft[key], ...attrs, oninput: (e) => { hyp.draft[key] = e.target.value } }),
    ])
    const pickBtn = (label, arm, done) => h('button', {
      type: 'button', class: 'resc-btn resc-btn-secondary',
      onclick: () => {
        hyp.arm = arm
        hyp.message = 'Click the 3D view on the reconstructed surface.'
        // The 3D view can scroll off-screen while the long form is open; bring it into view to pick.
        viewportWrap.scrollIntoView({ block: 'center' })
        render()
      },
      text: `${done ? '✓ ' : ''}${label}${hyp.arm === arm ? ' (click the 3D view…)' : ''}`,
    })
    const ready = hypothesisReadiness({ scale: calib, blocks: hyp.blocks })
    const blockRows = hyp.blocks.map((b) => {
      const p = blockProblems(b)
      const axis = (i, label) => h('label', { class: 'resc-axis' }, [
        h('span', { text: label }),
        h('input', { type: 'number', step: 'any', value: b.centreM ? b.centreM[i].toFixed(3) : '', 'aria-label': `${b.id} ${label} centre (m)`,
          onchange: (e) => {
            // Operator correction of a position. Clears results that depended on the old geometry.
            const v = Number(e.target.value)
            if (!Number.isFinite(v)) return
            b.centreM = b.centreM ? [...b.centreM] : [0, 0, 0]
            b.centreM[i] = v
            state.load = null
            state.hypothesisRun = false
            state.hyp.message = `${b.id} moved. Previous assessment cleared; run it again.`
            render()
            drawHypothesisOverlay()
          } }),
      ])
      return h('li', { class: p.length ? 'resc-block-incomplete' : 'resc-block-ready' }, [
        h('span', { text: `${b.id} (${b.type}) · ${b.dimensionsM.join(' × ')} m · ` }),
        h('span', { class: 'small', text: p.length ? `missing: ${p.join(', ')}` : 'complete (operator-declared)' }),
        h('div', { class: 'resc-row' }, [axis(0, 'X (m)'), axis(1, 'Y (m)'), axis(2, 'Z (m)')]),
        h('button', { type: 'button', class: 'resc-btn resc-btn-ghost', onclick: () => removeBlock(b.id), text: 'Remove' }),
      ])
    })
    const movable = hyp.blocks.filter((b) => !b.fixed)
    if (!movable.some((b) => b.id === hyp.loadBlockId)) hyp.loadBlockId = movable[0]?.id ?? null
    const loadSel = h('select', { id: 'resc-load-block', 'aria-label': 'Block the rescuer stands on', onchange: (e) => { hyp.loadBlockId = e.target.value } },
      movable.map((b) => h('option', { value: b.id, text: b.id, selected: b.id === hyp.loadBlockId })))
    return h('section', { class: 'resc-card resc-step-panel' }, [
      h('h2', { text: 'Calibrate scale and annotate structure' }),
      h('p', { class: 'resc-lead', text: 'This makes an OPERATOR-ESTIMATED hypothesis from one photograph. Enter only measurements you actually took. The result is not a verified measurement of the photographed structure.' }),
      h('h3', { text: '1 · Metric scale' }),
      h('p', { class: 'small', text: 'Pick two points on the reconstruction whose real distance you measured, then enter that distance in metres.' }),
      h('div', { class: 'resc-row' }, [
        pickBtn('Point A', 'A', Boolean(hyp.pickA)),
        pickBtn('Point B', 'B', Boolean(hyp.pickB)),
      ]),
      h('p', { class: 'small muted', text: `A ${fmt3(hyp.pickA)} · B ${fmt3(hyp.pickB)} (relative units)` }),
      h('label', { class: 'resc-field' }, [
        h('span', { text: 'Measured real distance A–B (metres)' }),
        h('input', { type: 'number', step: 'any', inputmode: 'decimal', id: 'resc-measured', value: hyp.measured, oninput: (e) => { hyp.measured = e.target.value } }),
      ]),
      h('button', { type: 'button', class: 'resc-btn resc-btn-primary', onclick: applyCalibration, text: 'Apply operator-estimated scale' }),
      calib
        ? h('p', { class: 'resc-msg small', text: `Scale set: ${calib.metresPerUnit.toFixed(3)} m per relative unit. OPERATOR-ESTIMATED from one measured distance; not a verified measured scene.` })
        : null,
      h('h3', { text: '2 · Structural blocks' }),
      h('p', { class: 'small', text: 'Pick the centre on the 3D view, then enter size and properties. Blank fields stay unknown and block the assessment; nothing is assumed.' }),
      h('div', { class: 'resc-grid2' }, [
        h('label', { class: 'resc-field' }, [h('span', { text: 'Block ID' }), h('input', { type: 'text', value: hyp.draft.id, oninput: (e) => { hyp.draft.id = e.target.value } })]),
        h('label', { class: 'resc-field' }, [h('span', { text: 'Type' }), h('select', { onchange: (e) => { hyp.draft.type = e.target.value } },
          BLOCK_TYPES.map((t) => h('option', { value: t, text: t, selected: t === hyp.draft.type })))]),
      ]),
      h('div', { class: 'resc-row' }, [
        h('label', { class: 'resc-field' }, [h('span', { text: 'Length (m)' }), h('input', { type: 'number', step: 'any', value: hyp.draft.dims[0], oninput: (e) => { hyp.draft.dims[0] = e.target.value } })]),
        h('label', { class: 'resc-field' }, [h('span', { text: 'Width (m)' }), h('input', { type: 'number', step: 'any', value: hyp.draft.dims[1], oninput: (e) => { hyp.draft.dims[1] = e.target.value } })]),
        h('label', { class: 'resc-field' }, [h('span', { text: 'Height (m)' }), h('input', { type: 'number', step: 'any', value: hyp.draft.dims[2], oninput: (e) => { hyp.draft.dims[2] = e.target.value } })]),
      ]),
      h('div', { class: 'resc-row' }, [
        pickBtn('Pick centre on 3D view', 'centre', Boolean(hyp.draft.centreRel)),
      ]),
      h('div', { class: 'resc-grid2' }, [
        numField('Mass (kg), if known', 'mass'),
        numField('Density (kg/m³), if known', 'density'),
        numField('Friction coefficient, if known', 'friction', { min: '0', max: '2', step: '0.05' }),
        numField('Compressive limit on its bearing contact (N), if declared', 'limit', { min: '0' }),
        textField('Material (as declared)', 'material'),
        textField('Support condition (as declared)', 'support'),
      ]),
      h('label', { class: 'resc-field' }, [h('span', { text: 'Bears on' }), h('select', { onchange: (e) => { hyp.draft.supportedBy = e.target.value } },
        [h('option', { value: 'ground', text: 'ground', selected: hyp.draft.supportedBy === 'ground' }),
          ...hyp.blocks.map((b) => h('option', { value: b.id, text: b.id, selected: hyp.draft.supportedBy === b.id }))])]),
      h('label', { class: 'resc-check' }, [h('input', { type: 'checkbox', checked: hyp.draft.fixed, onchange: (e) => { hyp.draft.fixed = e.target.checked } }), ' Fixed (support that does not move)']),
      h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: addBlock, text: 'Add block' }),
      hyp.blocks.length ? h('ul', { class: 'resc-block-list' }, blockRows) : h('p', { class: 'small muted', text: 'No blocks added yet.' }),
      h('label', { class: 'resc-field' }, [h('span', { text: 'Block the rescuer stands on' }), loadSel]),
      h('h3', { text: '3 · Rescue load' }),
      h('label', { class: 'resc-field', for: 'resc-load' }, [h('span', { text: 'Proposed rescue load (kg)' }),
        h('input', { type: 'number', min: '1', step: '5', id: 'resc-load', value: String(state.proposedKg), oninput: (e) => { state.proposedKg = e.target.value } })]),
      h('label', { class: 'resc-field', for: 'resc-extra' }, [h('span', { text: 'Extra mass on return (kg, 0 if none)' }),
        h('input', { type: 'number', min: '0', step: '5', id: 'resc-extra', value: String(state.returnExtraKg), oninput: (e) => { state.returnExtraKg = e.target.value } })]),
      hyp.message ? h('p', { class: 'resc-error', role: 'alert', text: hyp.message }) : null,
      contactIssues(hyp.blocks).length ? h('div', { class: 'resc-error', role: 'alert' }, [h('strong', { text: 'Invalid support contacts (highlighted red in 3D):' }), h('ul', {}, contactIssues(hyp.blocks).map((i) => h('li', { text: i.message })))]) : null,
      !ready.ready && (hyp.blocks.length || calib)
        ? h('div', { class: 'resc-known' }, [h('h3', { text: 'Not computable yet: missing inputs' }), h('ul', {}, ready.problems.map((m) => h('li', { text: m })))])
        : null,
      state.error ? h('p', { class: 'resc-error', role: 'alert', text: state.error }) : null,
      h('div', { class: 'resc-actions' }, [
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(1), text: '← Back' }),
        h('button', { type: 'button', class: 'resc-btn resc-btn-primary', onclick: () => runHypothesis(), text: 'Run structural assessment (hypothesis) →' }),
      ]),
    ])
  }

  async function runHypothesis() {
    const hyp = state.hyp
    state.error = null
    const kg = validateRescueLoad(state.proposedKg)
    if (!kg.ok) {
      state.error = kg.message
      return render()
    }
    state.proposedKg = kg.kg
    state.returnExtraKg = Number(state.returnExtraKg || 0)
    state.dashboardVisited = true
    state.hypothesisRun = true
    state.step = 3
    const ready = hypothesisReadiness({ scale: hyp.calib, blocks: hyp.blocks })
    state.hypProblems = [...ready.problems]
    const block = hyp.blocks.find((b) => b.id === hyp.loadBlockId)
    if (ready.ready && (!block || block.fixed)) state.hypProblems.push('Choose a movable block (not a Fixed support) for the rescuer to stand on.')
    if (state.hypProblems.length) {
      state.load = null
      state.loadError = null
      state.computedKg = null
      return render()
    }
    const mpu = hyp.calib.metresPerUnit
    const scene = buildHypothesisScene({ blocks: hyp.blocks, metresPerUnit: mpu, sourceSha256: state.sha256, sceneId: 'OPERATOR-HYPOTHESIS' })
    const site = { loadTarget: loadTargetFor(block, mpu), contactLimits: contactLimitsFrom(hyp.blocks) }
    const req = buildLoadRequest({ scene, proposedKg: kg.kg, returnExtraKg: state.returnExtraKg, site })
    const token = ++state.token
    state.dashboardBusy = true
    render()
    try {
      const res = await computeLoadAssessment(req)
      if (token !== state.token) return
      state.load = res
      state.loadError = null
    } catch (err) {
      if (token !== state.token) return
      state.load = null
      state.loadError = errText(err)
    }
    state.computedKg = kg.kg
    state.dashboardBusy = false
    render()
    drawHypothesisOverlay()
  }

  function renderHypothesisDashboard() {
    const kg = validateRescueLoad(state.proposedKg)
    const currentKg = kg.ok ? kg.kg : null
    const capacity = currentKg === null
      ? { state: NOT_COMPUTABLE, reason: kg.message, additional_kg: null }
      : capacityForSource({ source: 'HYPOTHESIS', response: state.load, proposedKg: currentKg })
    const blocksAsObjects = state.hyp.blocks.map((b) => ({ id: b.id }))
    const risk = classifyBlocks({ objects: blocksAsObjects, response: state.load, capacity })
    const counts = { RED: 0, GREEN: 0, GRAY: 0 }
    for (const r of risk.values()) counts[r.state] = (counts[r.state] ?? 0) + 1
    const entryRes = state.load?.entry
    const retRes = state.load?.return
    const lam = (res) => (res?.status === 'OK' && Number.isFinite(res.multiplier) ? `λ = ${res.multiplier.toFixed(2)}` : `${NOT_COMPUTABLE}${res?.reason ? ` · ${res.reason}` : ''}`)
    return h('div', { class: 'resc-dashboard' }, [
      h('div', { class: 'resc-banner' }, [
        h('span', { class: 'resc-prov resc-prov-warn', text: 'OPERATOR-ESTIMATED HYPOTHESIS' }),
        h('span', { class: 'resc-prov', text: 'NOT THE PHOTOGRAPHED STRUCTURE' }),
      ]),
      state.hypProblems.length
        ? h('div', { class: 'resc-card resc-missing' }, [h('h3', { text: 'NOT COMPUTABLE: missing inputs' }), h('ul', {}, state.hypProblems.map((m) => h('li', { text: m })))])
        : null,
      state.loadError ? h('p', { class: 'resc-error small', role: 'alert', text: `Assessment refused: ${state.loadError}` }) : null,
      state.dashboardBusy ? h('p', { class: 'resc-msg', role: 'status', text: 'Running the rigid-block engine…' }) : null,
      h('div', { class: 'resc-kpis' }, [
        h('div', { class: 'resc-card resc-kpi' }, [
          h('h3', { text: 'Modelled additional load capacity' }),
          h('p', { class: 'resc-kpi-value', text: capacity.state === 'COMPUTED' ? `${fmtKg(capacity.additional_kg)} kg` : NOT_COMPUTABLE }),
          h('p', { class: 'small', text: capacity.state === 'COMPUTED'
            ? `Beyond the proposed ${fmtKg(currentKg)} kg, rigid-block model with the operator's declared contact limits. Hypothesis only.`
            : (capacity.reason || 'No result yet.') }),
        ]),
        h('div', { class: 'resc-card resc-kpi' }, [
          h('h3', { text: 'Proposed rescue load' }),
          h('p', { class: 'resc-kpi-value', text: currentKg === null ? '—' : `${fmtKg(currentKg)} kg` }),
          h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(2), text: 'Change inputs' }),
        ]),
      ]),
      h('div', { class: 'resc-grid' }, [
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Entry & return (rigid-block)' }),
          h('ul', { class: 'resc-list' }, [
            h('li', { text: `Entry: ${lam(entryRes)}` }),
            h('li', { text: `Return: ${lam(retRes)}` }),
          ]),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Critical blocks (modelled)' }),
          state.hyp.blocks.length
            ? h('ul', { class: 'resc-legend' }, [
              h('li', { class: 'resc-red', text: `Critical: ${counts.RED}` }),
              h('li', { class: 'resc-green', text: `Lower modelled risk: ${counts.GREEN}` }),
              h('li', { class: 'resc-gray', text: `Not assessed: ${counts.GRAY}` }),
            ])
            : h('p', { class: 'small', text: 'No blocks.' }),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'What this result is — and is not' }),
          h('p', { class: 'small', text: 'Is: a rigid-block equilibrium (SciPy LP) of operator-placed blocks with declared masses, friction and contact limits.' }),
          h('p', { class: 'small', text: 'Is not: reinforced-concrete bending, shear or punching capacity. NOT COMPUTABLE here. No bearing capacity of real material is implied.' }),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Uncertainty' }),
          h('ul', { class: 'resc-list' }, [
            h('li', { text: 'Scale comes from one measured distance the operator entered.' }),
            h('li', { text: 'One photograph: hidden and unobserved faces are UNKNOWN, not free space.' }),
            h('li', { text: 'Masses, friction, limits and supports are operator declarations, not measurements.' }),
          ]),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Candidate rescue route' }),
          h('p', { class: 'resc-tag resc-tag-muted', text: NOT_ASSESSED }),
          h('p', { class: 'small', text: 'Not connected for operator hypotheses in this build. A route needs an operator-declared free corridor; unknown space is never treated as free.' }),
        ]),
        h('div', { class: 'resc-card' }, [
          h('h3', { text: 'Removal, shoring, acoustic, CNN' }),
          h('p', { class: 'small', text: 'Not yet exposed in Rescue Mode for hypotheses. Available in Advanced Mode.' }),
        ]),
      ]),
      h('div', { class: 'resc-actions' }, [
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(2), text: '← Change inputs' }),
        h('button', { type: 'button', class: 'resc-btn resc-btn-secondary', onclick: () => goStep(0), text: 'Start a new site' }),
      ]),
    ])
  }

  // ---------- advanced tools (existing engines, their own scenes) ----------
  const ADVANCED_TOOLS = [
    { module: 'routing', label: 'Candidate rescue route', text: 'Route planner (3D A*, occupancy, clearance) on its own scene.' },
    { module: 'structural', label: 'Assess critical blocks & simulate removal', text: 'Rapier3D removal and keystone sweep on its own scene.' },
    { module: 'shoring', label: 'Evaluate shoring', text: 'Declared-capacity shoring evaluation. Missing capacity is withheld.' },
    { module: 'detection', label: 'Detect possible survivor', text: 'GCC-PHAT / TDOA acoustic localization from uploaded recordings. Candidate only.' },
  ]
  let health = null
  fetch('/api/health', { cache: 'no-store' }).then((r) => (r.ok ? r.json() : null)).then((j) => { health = j; render() }).catch(() => { health = { error: true }; render() })

  function advancedToolsCard() {
    const cnn = health?.model_available === true ? 'available (verified checkpoint)' : health ? 'MODEL UNAVAILABLE (verified checkpoint not present)' : 'checking…'
    const offline = health && !health.error ? 'local server reachable; all requests are same-origin' : health ? 'local server not reachable' : 'checking…'
    return h('div', { class: 'resc-card resc-adv' }, [
      h('h3', { text: 'Other assessments (Advanced tools)' }),
      h('p', { class: 'small muted', text: 'These open the existing technical tools. They run on their own scenes; the Rescue hypothesis is not transferred into them.' }),
      h('div', { class: 'resc-row' }, ADVANCED_TOOLS.map((t) => h('button', {
        type: 'button', class: 'resc-btn resc-btn-secondary', title: t.text, onclick: () => openAdvanced(t.module), text: t.label,
      }))),
      h('p', { class: 'small', text: `Defect CNN: ${cnn}.` }),
      h('p', { class: 'small', text: `Offline status: ${offline}.` }),
    ])
  }

  // ---------- render ----------
  function render() {
    renderStepper()
    let panel
    if (state.step === 0) panel = renderUpload()
    else if (state.step === 1) panel = renderAnalyze()
    else if (state.step === 2) panel = state.source === 'PHOTO' ? renderCalibrate() : renderInputs()
    else panel = state.source === 'PHOTO' && state.hypothesisRun ? renderHypothesisDashboard() : renderDashboard()

    const showViewport = state.step >= 1 && Boolean(state.source)
    const caption = viewportWrap.querySelector('#resc-viewport-caption')
    if (caption) {
      caption.textContent = state.source === 'PHOTO'
        ? (state.hypothesisRun ? 'Operator-estimated hypothesis on the AI-estimated surface. Unobserved space is UNKNOWN, not free.' : 'AI-estimated surface, relative units. Not metric. Unobserved space is UNKNOWN, not free.')
        : 'Synthetic benchmark geometry. On the dashboard, coloured outlines show modelled risk.'
    }
    if (state.step === 3 && panel?.classList) panel.append(advancedToolsCard())
    layout.className = showViewport ? 'resc-layout resc-layout-split' : 'resc-layout resc-layout-single'
    layout.replaceChildren(h('div', { class: 'resc-panel-col' }, [panel]), ...(showViewport ? [viewportWrap] : []))
    updateEngines()
  }

  let enginesChecked = false
  async function updateEngines() {
    if (enginesChecked) return
    enginesChecked = true
    try {
      const s = await fetchScientificStatus()
      const e = s.engines ?? {}
      const on = (ok) => (ok ? 'ready' : 'not available')
      engineLine.textContent = `Local engines: physics ${on(e.physics?.available)} · equilibrium ${on(e.equilibrium?.available)} · routes ${on(e.route_planner?.available)} · load assessment ${on(e.load_assessment?.available)}`
    } catch {
      engineLine.textContent = 'Local backend not reachable. Start the local server first.'
    }
  }

  render()
  return {
    show() {
      root.hidden = false
      viewer?.setActive?.(true)
    },
    hide() {
      root.hidden = true
      viewer?.setActive?.(false)
    },
    dispose() {
      if (state.fileUrl) URL.revokeObjectURL(state.fileUrl)
      if (state.depthUrl) URL.revokeObjectURL(state.depthUrl)
      viewer?.dispose?.()
      root.replaceChildren()
    },
  }
}
