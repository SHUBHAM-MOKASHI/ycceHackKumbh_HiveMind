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
  { id: 'inputs', label: '3 · Rescue inputs' },
  { id: 'dashboard', label: '4 · Rescue dashboard' },
])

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
export function mountRescueMode(root) {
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

  // ---------- render ----------
  function render() {
    renderStepper()
    let panel
    if (state.step === 0) panel = renderUpload()
    else if (state.step === 1) panel = renderAnalyze()
    else if (state.step === 2) panel = renderInputs()
    else panel = renderDashboard()

    const showViewport = state.step >= 1 && Boolean(state.source)
    const caption = viewportWrap.querySelector('#resc-viewport-caption')
    if (caption) {
      caption.textContent = state.source === 'PHOTO'
        ? 'AI-estimated surface, relative units. Not metric. Unobserved space is UNKNOWN, not free.'
        : 'Synthetic benchmark geometry. On the dashboard, coloured outlines show modelled risk.'
    }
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
