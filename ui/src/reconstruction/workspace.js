// Site Reconstruction workspace: photo upload → local depth → RGB point cloud → structural hypotheses.
// All scientific values come from the local reconstruction router. Nothing is generated here.
import './recon.css'
import { ANALYSIS_MODES, createSceneStore, makeObject, OBJECT_TYPES, parseSceneContract, SCALE_STATUSES } from './scene-model.js'
import { createReconViewer } from './viewer.js'
import { buildVisibleSurfaceMesh, suggestPlanarRegion } from './mesh-builder.js'
import {
  cloudToArrays,
  fetchScientificStatus,
  fetchStatus,
  ReconstructionError,
  runDepth,
  runPointCloud,
  validateSceneContract,
} from './api.js'
import { createRouteLayer } from './route-layer.js'
import { createRemovalLayer } from './removal-layer.js'
import { mountRoutePanel } from './route-panel.js'
import { mountRemovalLab } from './removal-lab.js'
import { extentOf, metricBlockReason } from './route-lab.js'
import { buildEvidenceReport } from './report.js'
import { createShoringLayer, mountShoringPanel } from './shoring-panel.js'
import { createAcousticLayer, mountAcousticPanel } from './acoustic-panel.js'

const MAX_UPLOAD_MB = 25
const TAB = Object.freeze({ PHOTO: 0, STATS: 1, REVISION: 2, SCIENCE: 3, ROUTES: 4, REMOVAL: 5, SHORING: 6, ACOUSTIC: 7, LOGS: 8 })
const TAB_LABELS = ['Photo & depth', 'Statistics', 'Scene revision & export', 'Scientific status', 'Rescue routes', 'Block removal', 'Shoring', 'Acoustic', 'Logs']
// Synthetic engineering benchmarks are shipped as explicitly labelled fixtures. The relative photo scene is
// included so the metric engines' refusal of relative-only geometry can be demonstrated.
const BENCHMARKS = Object.freeze([
  ['scientific-demo-support.json', 'SYNTH-SUPPORT · slab on columns (SCIENTIFIC DEMO BENCHMARK)'],
  ['synthetic-passage.json', 'SYNTH-PASSAGE-1.0M · clear passage (SYNTHETIC BENCHMARK)'],
  ['synthetic-blocked.json', 'SYNTH-BLOCKED · blocked passage (SYNTHETIC BENCHMARK)'],
  ['physics-slab-on-piers.json', 'SYNTH-SLAB-ON-PIERS · slab on piers (SYNTHETIC BENCHMARK)'],
  ['physics-slab-with-chair.json', 'SYNTH-SLAB-ON-PIERS · with chair (SYNTHETIC BENCHMARK)'],
  ['relative-photo.json', 'Relative photo scene · metric engines must refuse'],
])
const STAGES = Object.freeze([
  { id: 'acquire', label: 'Acquire site' },
  { id: 'reconstruct', label: 'Reconstruct' },
  { id: 'annotate', label: 'Annotate structure' },
  { id: 'inputs', label: 'Define scientific inputs' },
  { id: 'analyze', label: 'Analyze structure' },
  { id: 'routes', label: 'Plan candidate routes' },
  { id: 'simulate', label: 'Simulate intervention' },
  { id: 'review', label: 'Review and export' },
])
const ACCEPT_TYPES = ['image/jpeg', 'image/png']
const VIEWPOINTS = ['unknown', 'front', 'left', 'right', 'rear', 'top']
const DEFAULT_DIMS = {
  slab: [2.0, 1.5, 0.2], beam: [2.0, 0.3, 0.3], column: [0.4, 0.4, 2.5], wall: [3.0, 0.2, 2.0],
  rubble_block: [1.0, 0.8, 0.6], ground: [4.0, 4.0, 0.05], obstacle: [0.8, 0.8, 0.8],
  opening: [1.0, 0.3, 1.0], proposed_support: [0.2, 0.2, 1.5], unknown_region: [1.5, 1.5, 1.5],
}
const RENDER_MODES = [
  ['photo_realism', 'Photo Realism'],
  ['point_cloud', 'Point Cloud'],
  ['depth', 'Depth'],
  ['structural', 'Structural'],
  ['hybrid', 'Hybrid'],
  ['risk_analysis', 'Risk Analysis'],
  ['wireframe', 'Wireframe'],
  ['section', 'Section View'],
]
const VIEW_MODES = [
  ['3d', '3D Reconstruction'],
  ['split', 'Split: Photo | 3D'],
  ['original', 'Original Photo'],
  ['depth_img', 'Depth Map'],
]
const LAYER_DEFS = [
  { id: 'surface', label: 'AI-estimated visible-surface mesh', available: (s) => s.meshReady },
  { id: 'cloud', label: 'RGB point cloud', available: (s) => s.cloudReady },
  { id: 'objects', label: 'Structural object overlays', available: (s) => s.objectCount > 0 },
  { id: 'transparent', label: 'Semi-transparent overlays', available: (s) => s.objectCount > 0 },
  { id: 'bounds', label: 'Bounding box', available: (s) => s.cloudReady },
  { id: 'grid', label: 'Coordinate grid', available: () => true },
  { id: 'axes', label: 'Coordinate axes', available: () => true },
  { id: 'unknown', label: 'Unknown regions', available: (s) => s.unknownCount > 0,
    why: 'Add an "unknown region" object to show this layer.' },
  { id: 'routes', label: 'Candidate rescue routes (geometric)', available: (s) => s.routeCount > 0,
    why: 'Compute routes in the Rescue routes tab for the current revision.' },
  { id: 'removal', label: 'Removal displacement (Rapier)', available: (s) => s.removalOk,
    why: 'Run a simulation in the Block removal tab.' },
  { id: 'reassess', label: 'Post-removal reassessment routes', available: (s) => s.reassessOk,
    why: 'Run reassessment after a removal simulation.' },
  { id: 'support', label: 'Support relationships', available: () => false,
    why: 'Needs the contact/support view (not integrated in this build).' },
  { id: 'shoring', label: 'Shoring supports', available: () => false,
    why: 'Shoring engine not implemented (NOT_COMPUTABLE).' },
]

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

async function sha256Hex(file) {
  const buf = await file.arrayBuffer()
  const digest = await crypto.subtle.digest('SHA-256', buf)
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

function decodeImage(url) {
  return new Promise((resolve, reject) => {
    const img = new Image()
    img.onload = () => resolve({ w: img.naturalWidth, hgt: img.naturalHeight })
    img.onerror = () => reject(new Error('The file could not be decoded as an image (it may be corrupted).'))
    img.src = url
  })
}

export function mountReconstructionWorkspace(root) {
  const state = {
    images: [], // { id, file, name, url, sha, size, viewpoint, dims }
    selectedImageId: null,
    depth: null, // metadata from /depth
    depthUrl: null,
    cloudReady: false,
    meshReady: false,
    lastPositions: null,
    cloudMeta: null,
    cloudMs: null,
    depthMs: null,
    maxPoints: 150000,
    qualityPreset: 'high',
    meshCols: 224,
    discontinuityRatio: 0.12,
    farClip: 0.05,
    nearClip: 1.0,
    pointDensity: 1.0,
    pointSprite: true,
    surfaceOpacity: 0.96,
    textureVisible: true,
    wireframeVisible: false,
    cropRect: null,
    scaleRefs: [],
    busy: null,
    error: null,
    selectedObjectId: null,
    logs: [],
    backend: { reachable: null, depth: null },
    renderMode: 'photo_realism',
    viewMode: '3d',
    layers: { surface: true, cloud: true, objects: true, transparent: true, bounds: true, grid: true, axes: true, unknown: true, routes: true, removal: true, reassess: true },
    sci: null, // engine readiness from /api/reconstruction/scientific/status
    sciError: null,
    exportedRevision: null,
    benchmarkLabel: null,
    colorMode: 'rgb',
    pointSize: 6,
    opacity: 1,
    background: '#080D16',
    sectionEnabled: false,
    sectionZ: 0,
    leftCollapsed: false,
    rightCollapsed: false,
    viewportMaximized: false,
    reassessFilter: 'both',
    interventionState: 'original',
    bottomCollapsed: typeof window !== 'undefined' && window.innerHeight <= 820,
    nextId: 1,
  }

  const store = createSceneStore({ sceneId: 'site-scene' })
  const log = (msg) => {
    const t = new Date().toLocaleTimeString()
    state.logs.push(`${t}  ${msg}`)
    if (state.logs.length > 200) state.logs.shift()
    renderLogs()
  }

  // ---------- DOM skeleton ----------
  const fileInput = h('input', { type: 'file', accept: '.jpg,.jpeg,.png,image/jpeg,image/png', multiple: true, hidden: true, id: 'recon-file' })
  const dropzone = h('div', { class: 'recon-drop', tabindex: 0, role: 'button', 'aria-label': 'Upload photographs' }, [
    h('strong', { text: 'Drop JPG or PNG photographs here' }),
    h('span', { class: 'small muted', text: `or browse · max ${MAX_UPLOAD_MB} MB each · processed locally` }),
    h('button', { type: 'button', class: 'button', text: 'Browse files', onclick: () => fileInput.click() }),
  ])
  const gallery = h('ul', { class: 'recon-gallery', 'aria-label': 'Uploaded photographs' })
  const uploadMsg = h('p', { class: 'small status-warn', role: 'status' })
  const runBtn = h('button', { type: 'button', class: 'button lab-primary', text: 'Run reconstruction', onclick: runReconstruction })
  const stageList = h('ol', { class: 'recon-stages', 'aria-label': 'Site analysis stages' })
  // Persistent hosts: the route and removal panels keep their own state while the drawer switches tabs.
  const routeHost = h('div', { class: 'recon-host recon-host-routes' })
  const removalHost = h('div', { class: 'recon-host recon-host-removal' })
  const benchSelect = h('select', { 'aria-label': 'Synthetic benchmark scene' }, BENCHMARKS.map(([file, label]) => h('option', { value: file, text: label })))
  const benchBanner = h('div', { class: 'recon-banner', role: 'status', hidden: true })
  const reportBtn = h('button', { type: 'button', class: 'button', text: 'Export evidence report (.md)', onclick: exportReport })
  // Declared space. Undeclared space is UNKNOWN and never traversable; only explicit regions change that.
  const regionKind = h('select', { 'aria-label': 'Declared region kind' }, [
    h('option', { value: 'observed_free', text: 'observed free space' }),
    h('option', { value: 'ground', text: 'ground surface' }),
    h('option', { value: 'unknown', text: 'explicitly unknown' }),
  ])
  const REGION_AXES = ['min x', 'min y', 'min z', 'max x', 'max y', 'max z']
  const regionInputs = REGION_AXES.map((axis, i) => h('input', { type: 'number', step: '0.1', value: i < 3 ? '0' : '1', 'aria-label': `Region ${axis} (m)` }))
  const regionList = h('ul', { class: 'recon-region-list', 'aria-label': 'Declared regions' })
  const objectList = h('ul', { class: 'recon-objects', role: 'listbox', 'aria-label': 'Structural objects' })
  const addType = h('select', { 'aria-label': 'Object type' }, OBJECT_TYPES.map((t) => h('option', { value: t, text: t.replace('_', ' ') })))
  const layerBox = h('div', { class: 'recon-layers' })
  const renderModeBar = h('div', { class: 'recon-mode-bar', role: 'toolbar', 'aria-label': '3D Rendering Modes' },
    RENDER_MODES.map(([id, label]) =>
      h('button', {
        type: 'button',
        class: 'vp-btn recon-mode-btn',
        'data-rmode': id,
        'aria-pressed': String(id === state.renderMode),
        text: label,
        onclick: () => setRenderMode(id),
      })))
  const viewSelect = h('select', { 'aria-label': 'Comparison layout', onchange: (e) => { state.viewMode = e.target.value; refreshView() } },
    VIEW_MODES.map(([v, l]) => h('option', { value: v, text: l, selected: v === state.viewMode })))

  function setRenderMode(mode) {
    state.renderMode = mode
    renderModeBar.querySelectorAll('[data-rmode]').forEach((b) =>
      b.setAttribute('aria-pressed', String(b.dataset.rmode === mode)))
    if (mode === 'section') {
      state.sectionEnabled = true
      sectionSlider.disabled = false
    }
    if (mode === 'risk_analysis') {
      statusLine.textContent = 'RISK ANALYSIS: Scientific solver not integrated — no risk colours fabricated (NOT_COMPUTABLE).'
    }
    applySection()
    applyLayers()
    renderLayers()
  }

  const viewport = h('div', { class: 'recon-viewport', 'aria-label': '3D point cloud and structural objects' })
  const imagePane = h('div', { class: 'recon-image-pane' })
  const emptyState = h('div', { class: 'recon-empty' })
  const scaleBadge = h('span', { class: 'scale-badge', role: 'status' })
  const modeLabels = {
    RELATIVE_VISUAL_RECONSTRUCTION: 'Relative visual (no metric analysis)',
    OPERATOR_METRIC_HYPOTHESIS: 'Operator metric hypothesis',
    SYNTHETIC_BENCHMARK: 'Synthetic benchmark',
    VERIFIED_MEASURED_SCENE: 'Verified measured (needs evidence)',
  }
  const modeSelect = h('select', {
    'aria-label': 'Analysis mode',
    title: 'Analysis mode decides which scientific calculations are allowed. Changing it is an explicit revision.',
    onchange: (e) => {
      try {
        store.setAnalysisMode(e.target.value)
        log(`Analysis mode set to ${e.target.value} (revision ${store.state.scene_revision})`)
      } catch (err) {
        log(`Mode change refused: ${err.message}`)
        statusLine.textContent = err.message
        e.target.value = store.analysisMode
      }
    },
  }, ANALYSIS_MODES.map((m) => h('option', {
    value: m, text: modeLabels[m], selected: m === store.analysisMode, disabled: m === 'VERIFIED_MEASURED_SCENE',
  })))
  const projSelect = h('select', { 'aria-label': 'Camera projection', onchange: (e) => viewer?.setProjection(e.target.value) }, [
    h('option', { value: 'perspective', text: 'Perspective' }), h('option', { value: 'orthographic', text: 'Orthographic' }),
  ])
  const interventionSelect = h('select', {
    'aria-label': 'Intervention comparison state',
    title: 'Switch between Original modeled scene, Hypothetical post-removal, and Hypothetical post-shoring overlays.',
    onchange: (e) => applyInterventionState(e.target.value),
  }, [
    h('option', { value: 'original', text: 'State: Original Scene' }),
    h('option', { value: 'removal', text: 'State: Hypothetical Post-Removal' }),
    h('option', { value: 'shoring', text: 'State: Hypothetical Post-Shoring' }),
  ])
  const modeBtns = [['translate', 'Move'], ['rotate', 'Rotate'], ['resize', 'Resize']].map(([m, l]) =>
    h('button', { type: 'button', class: 'vp-btn', 'data-mode': m, text: l, onclick: () => { viewer?.setTransformMode(m); markMode(m) } }))
  const markMode = (m) => modeBtns.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.mode === m)))
  markMode('translate')

  const inspector = h('div', { class: 'recon-inspector' })
  const bottom = h('div', { class: 'recon-bottom-body' })
  const logBox = h('pre', { class: 'recon-logs', 'aria-label': 'System log' })
  const sectionSlider = h('input', { type: 'range', min: -5, max: 5, step: 0.05, value: 0, disabled: true, 'aria-label': 'Section height', oninput: (e) => { state.sectionZ = Number(e.target.value); applySection() } })

  const statusLine = h('div', { class: 'recon-status', role: 'status' })
  let scaleNote = null
  const revLabel = h('span', { id: 'recon-revision', class: 'small muted' })
  const stage = h('div', { class: 'recon-stage' })
  const floatingCam = h('div', { class: 'recon-floating-cam', 'aria-label': 'Floating camera controls' }, [
    ...['iso', 'top', 'front', 'side'].map((v) =>
      h('button', { type: 'button', class: 'vp-btn', text: { iso: 'Iso', top: 'Top', front: 'Front', side: 'Side' }[v], onclick: () => viewer?.fitView(v) })),
    h('button', { type: 'button', class: 'vp-btn', text: 'Fit', onclick: () => viewer?.fitView('iso') }),
    h('button', { type: 'button', class: 'vp-btn', text: 'Reset', onclick: () => { projSelect.value = 'perspective'; viewer?.setProjection('perspective'); viewer?.fitView('iso') } }),
    h('button', { type: 'button', class: 'vp-btn', text: 'Persp/Ortho', onclick: () => { const next = projSelect.value === 'perspective' ? 'orthographic' : 'perspective'; projSelect.value = next; viewer?.setProjection(next) } }),
  ])

  const leftToggleBtn = h('button', { type: 'button', class: 'vp-btn', text: '◀ Sidebar', 'aria-pressed': 'false', onclick: () => toggleLeftPanel() })
  const rightToggleBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Inspector ▶', 'aria-pressed': 'false', onclick: () => toggleRightPanel() })
  const maxViewBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Maximize 3D', 'aria-pressed': 'false', onclick: () => toggleMaximizeViewport() })

  function syncGridClasses() {
    const g = root.querySelector('.recon-grid')
    if (!g) return
    g.classList.toggle('left-collapsed', state.leftCollapsed)
    g.classList.toggle('right-collapsed', state.rightCollapsed)
    g.classList.toggle('drawer-collapsed', state.bottomCollapsed)
    root.querySelector('.recon-bottom')?.classList.toggle('collapsed', state.bottomCollapsed)
    leftToggleBtn.textContent = state.leftCollapsed ? 'Sidebar ▶' : '◀ Sidebar'
    leftToggleBtn.setAttribute('aria-pressed', String(state.leftCollapsed))
    rightToggleBtn.textContent = state.rightCollapsed ? '◀ Inspector' : 'Inspector ▶'
    rightToggleBtn.setAttribute('aria-pressed', String(state.rightCollapsed))
    maxViewBtn.textContent = state.viewportMaximized ? 'Restore Panels' : 'Maximize 3D'
    maxViewBtn.setAttribute('aria-pressed', String(state.viewportMaximized))
    const t = root.querySelector('.recon-drawer-toggle')
    if (t) t.textContent = state.bottomCollapsed ? 'Expand Drawer' : 'Collapse Drawer'
    requestAnimationFrame(() => viewer?.resize())
  }
  function toggleLeftPanel() {
    state.leftCollapsed = !state.leftCollapsed
    state.viewportMaximized = state.leftCollapsed && state.rightCollapsed && state.bottomCollapsed
    syncGridClasses()
  }
  function toggleRightPanel() {
    state.rightCollapsed = !state.rightCollapsed
    state.viewportMaximized = state.leftCollapsed && state.rightCollapsed && state.bottomCollapsed
    syncGridClasses()
  }
  function toggleMaximizeViewport() {
    state.viewportMaximized = !state.viewportMaximized
    if (state.viewportMaximized) {
      state.leftCollapsed = true
      state.rightCollapsed = true
      state.bottomCollapsed = true
    } else {
      state.leftCollapsed = false
      state.rightCollapsed = false
      state.bottomCollapsed = typeof window !== 'undefined' && window.innerHeight <= 820
    }
    syncGridClasses()
  }

  stage.append(viewport, imagePane, emptyState, floatingCam)
  const resizerLeft = h('div', { class: 'recon-resizer-x', title: 'Drag to resize sidebar', style: 'left: var(--left-w);' })
  const resizerRight = h('div', { class: 'recon-resizer-x', title: 'Drag to resize inspector', style: 'right: var(--right-w);' })
  const resizerBottom = h('div', { class: 'recon-resizer-y', title: 'Drag to resize analysis drawer' })

  root.replaceChildren(
    h('div', { class: `recon-grid${state.bottomCollapsed ? ' drawer-collapsed' : ''}` }, [
      resizerLeft,
      resizerRight,
      h('aside', { class: 'recon-left', 'aria-label': 'Reconstruction sidebar' }, [
        h('section', { class: 'recon-section recon-stage-nav' }, [h('h3', { text: 'Workflow stages' }), stageList]),
        h('section', { class: 'recon-section', id: 'sec-source' }, [h('h3', { text: 'Stage 1 · Source photographs' }), dropzone, fileInput, uploadMsg, gallery]),
        h('section', { class: 'recon-section', id: 'sec-reconstruct' }, [h('h3', { text: 'Stage 2 · Reconstruct' }), runBtn]),
        h('section', { class: 'recon-section', id: 'sec-inputs' }, [
          h('h3', { text: 'Stage 4 · Scientific inputs' }),
          h('label', { class: 'recon-field' }, [h('span', { class: 'small muted', text: 'Analysis mode (decides which calculations are allowed)' }), modeSelect]),
          h('h4', { class: 'small', text: 'Scale reference (operator)' }),
          scaleSection(),
          h('h4', { class: 'small', text: 'Synthetic engineering benchmark' }),
          h('p', { class: 'small muted', text: 'Labelled test scenes with known geometry. They are not the photographed site.' }),
          h('div', { class: 'recon-add-row' }, [benchSelect, h('button', { type: 'button', class: 'button', text: 'Load', onclick: loadBenchmark })]),
          h('button', { type: 'button', class: 'button', text: 'Load Scientific Demo Benchmark', onclick: loadScientificDemo }),
          h('h4', { class: 'small', text: 'Declared space (route inputs, metres)' }),
          h('p', { class: 'small muted', text: 'Undeclared space is UNKNOWN and never traversable. Declare free space explicitly. Each change is a revision that invalidates routes.' }),
          regionList,
          regionKind,
          h('div', { class: 'triple' }, regionInputs.slice(0, 3)),
          h('div', { class: 'triple' }, regionInputs.slice(3)),
          h('button', { type: 'button', class: 'button', text: 'Declare region', onclick: declareRegion }),
        ]),
        h('section', { class: 'recon-section', id: 'sec-annotate' }, [
          h('h3', { text: 'Stage 3 · Annotate structure' }),
          h('div', { class: 'recon-add-row' }, [addType, h('button', { type: 'button', class: 'button', text: 'Add object', onclick: addObject })]),
          h('button', { type: 'button', class: 'button', text: 'Suggest planar slab (AI)', onclick: suggestPlanarObject }),
          objectList,
          h('div', { class: 'recon-add-row' }, [
            h('button', { type: 'button', class: 'button', text: 'Duplicate', onclick: duplicateSelected }),
            h('button', { type: 'button', class: 'button', text: 'Delete', onclick: deleteSelected }),
            h('button', { type: 'button', class: 'button', text: 'Clear hypotheses', onclick: clearHypotheses }),
          ]),
        ]),
        h('section', { class: 'recon-section' }, [h('h3', { text: 'Layers' }), layerBox]),
      ]),
      h('main', { class: 'recon-center', 'aria-label': 'Reconstruction viewport' }, [
        h('div', { class: 'recon-toolbar' }, [
          leftToggleBtn,
          renderModeBar,
          viewSelect, projSelect, interventionSelect,
          ...['iso', 'top', 'front', 'side'].map((v) =>
            h('button', { type: 'button', class: 'vp-btn', text: { iso: 'Isometric', top: 'Top', front: 'Front', side: 'Side' }[v], onclick: () => viewer?.fitView(v) })),
          h('button', { type: 'button', class: 'vp-btn', text: 'Reset camera', onclick: () => { projSelect.value = 'perspective'; viewer?.setProjection('perspective'); viewer?.fitView('iso') } }),
          h('button', { type: 'button', class: 'vp-btn', text: 'Fit to cloud', onclick: () => viewer?.fitView('iso') }),
          ...modeBtns,
          h('button', { type: 'button', class: 'vp-btn', text: 'Undo', onclick: () => { store.undo() } }),
          h('button', { type: 'button', class: 'vp-btn', text: 'Redo', onclick: () => { store.redo() } }),
          maxViewBtn,
          rightToggleBtn,
          h('button', { type: 'button', class: 'vp-btn', text: 'Fullscreen', onclick: toggleFullscreen }),
        ]),
        benchBanner,
        stage,
        h('div', { class: 'recon-footer' }, [scaleBadge, revLabel, statusLine, h('span', { class: 'small muted', text: 'AI-ESTIMATED VISIBLE-SURFACE MESH & point cloud are approximate single-view geometry.' })]),
      ]),
      h('aside', { class: 'recon-right', 'aria-label': 'Object inspector' }, [inspector]),
      h('section', { class: `recon-bottom${state.bottomCollapsed ? ' collapsed' : ''}`, 'aria-label': 'Analysis drawer' }, [
        resizerBottom,
        h('div', { class: 'recon-tabs', role: 'tablist' }, [
          ...TAB_LABELS.map((t, i) =>
            h('button', { type: 'button', class: 'vp-btn', role: 'tab', 'aria-selected': String(i === 0), 'data-tab': String(i), text: t, onclick: (e) => selectTab(i, e.target) })),
          h('button', {
            type: 'button',
            class: 'vp-btn recon-drawer-toggle',
            text: state.bottomCollapsed ? 'Expand Drawer' : 'Collapse Drawer',
            onclick: (e) => {
              state.bottomCollapsed = !state.bottomCollapsed
              const sec = e.target.closest('.recon-bottom')
              sec.classList.toggle('collapsed', state.bottomCollapsed)
              root.querySelector('.recon-grid').classList.toggle('drawer-collapsed', state.bottomCollapsed)
              e.target.textContent = state.bottomCollapsed ? 'Expand Drawer' : 'Collapse Drawer'
            },
          }),
        ]),
        bottom,
      ]),
    ]),
  )

  function attachResizer(handle, axis, onMove) {
    handle.addEventListener('pointerdown', (ev) => {
      ev.preventDefault()
      handle.classList.add('active')
      const grid = root.querySelector('.recon-grid')
      const rect = grid?.getBoundingClientRect()
      if (!rect) return
      const move = (e) => {
        onMove(e, rect, grid)
        viewer?.resize()
      }
      const up = () => {
        handle.classList.remove('active')
        window.removeEventListener('pointermove', move)
        window.removeEventListener('pointerup', up)
      }
      window.addEventListener('pointermove', move)
      window.addEventListener('pointerup', up)
    })
  }
  attachResizer(resizerLeft, 'x', (e, rect, grid) => {
    const w = Math.max(200, Math.min(460, e.clientX - rect.left))
    grid.style.setProperty('--left-w', `${Math.round(w)}px`)
  })
  attachResizer(resizerRight, 'x', (e, rect, grid) => {
    const w = Math.max(220, Math.min(480, rect.right - e.clientX))
    grid.style.setProperty('--right-w', `${Math.round(w)}px`)
  })
  attachResizer(resizerBottom, 'y', (e, rect, grid) => {
    if (state.bottomCollapsed) setDrawerOpen(true)
    const hPx = Math.max(120, Math.min(460, rect.bottom - e.clientY))
    grid.style.setProperty('--bottom-h', `${Math.round(hPx)}px`)
  })

  function scaleSection() {
    const desc = h('input', { type: 'text', placeholder: 'What was measured (e.g. slab width)', 'aria-label': 'Reference description' })
    const metres = h('input', { type: 'number', step: '0.01', min: '0.01', placeholder: 'length in metres', 'aria-label': 'Measured length in metres' })
    const note = h('p', { class: 'small muted', id: 'scale-note' })
    scaleNote = note
    const add = h('button', { type: 'button', class: 'button', text: 'Record reference', onclick: () => {
      const m = Number(metres.value)
      if (!desc.value.trim() || !(m > 0 && m < 1000)) { note.textContent = 'Enter a description and a length between 0 and 1000 m.'; return }
      state.scaleRefs.push({ description: desc.value.trim(), measured_m: m })
      desc.value = ''; metres.value = ''
      log(`Scale reference recorded: ${state.scaleRefs.at(-1).description} = ${m} m (operator-measured)`)
      renderScale()
    } })
    return h('div', { class: 'recon-scale' }, [desc, metres, add, note, h('p', { class: 'small muted', text: 'One reference never makes the depth metric. Physical loads and clearances stay blocked.' })])
  }

  // ---------- rendering of dynamic regions ----------
  function renderGallery() {
    gallery.replaceChildren(...state.images.map((img) => h('li', { class: 'recon-thumb', 'aria-current': String(img.id === state.selectedImageId) }, [
      h('button', { type: 'button', class: 'thumb-btn', onclick: () => { state.selectedImageId = img.id; renderGallery(); refreshImagePane() } }, [
        h('img', { src: img.url, alt: img.name }),
        h('span', { class: 'small', text: `${img.name} · ${img.dims ? img.dims.join('×') : '…'}` }),
      ]),
      h('select', { 'aria-label': `Viewpoint for ${img.name}`, onchange: (e) => { img.viewpoint = e.target.value } },
        VIEWPOINTS.map((v) => h('option', { value: v, text: v, selected: v === img.viewpoint }))),
      h('button', { type: 'button', class: 'vp-btn', text: 'Remove', onclick: () => removeImage(img.id) }),
    ])))
    if (!state.images.length) gallery.replaceChildren(h('li', { class: 'small muted', text: 'No photographs yet.' }))
  }

  // ---------- scientific state helpers ----------
  const currentRevision = () => store.state.scene_revision
  const blockReason = () => metricBlockReason({ mode: store.analysisMode, scaleStatus: store.scale?.status })
  /** Route response valid for the current scene revision only (routes are withdrawn on any edit). */
  function currentRoute() {
    const r = routePanel?.results
    return r && r.requestRevision === currentRevision() ? r.response : null
  }
  /** Removal result valid for the current scene revision only. */
  function currentRemoval() {
    const r = removalLab?.result
    return r && r.requestRevision === currentRevision() ? r : null
  }
  function currentReassessment() {
    const r = removalLab?.reassessment
    return r && r.removal?.scene_revision === currentRevision() ? r : null
  }

  /** Real completion status per stage. A stage is complete only when its actual output exists for the current revision. */
  function stageStatuses() {
    const rev = currentRevision()
    const hasObjects = store.state.objects.length > 0
    const route = currentRoute()
    const removal = currentRemoval()
    const reason = blockReason()
    return {
      acquire: state.images.length ? ['complete', `${state.images.length} photograph(s)`] : ['pending', 'upload a photograph'],
      reconstruct: state.cloudReady && state.meshReady ? ['complete', 'depth, point cloud and mesh'] :
        state.error ? ['blocked', state.error] : ['pending', 'run reconstruction'],
      annotate: hasObjects ? ['complete', `${store.state.objects.length} object(s)`] : ['pending', 'add structural hypotheses'],
      inputs: reason ? ['blocked', reason] : ['complete', `${store.analysisMode} · scale ${store.scale?.status}`],
      analyze: route || removal ? ['partial', 'occupancy/cavities via routing & removal; equilibrium NOT_COMPUTABLE'] : ['pending', 'no analysis computed for this revision'],
      routes: route?.status === 'GEOMETRIC_CANDIDATE' ? ['complete', `${route.candidates.length} candidate(s) at r${rev}`] :
        route ? ['blocked', route.status] : ['pending', 'compute routes'],
      simulate: removal?.status === 'OK' ? ['complete', `${removal.removed_id}: ${removal.classification}`] :
        removal ? ['blocked', removal.status] : ['pending', 'run removal simulation'],
      review: state.exportedRevision === rev ? ['complete', `report exported at r${rev}`] : ['pending', 'export report for current revision'],
    }
  }

  function renderWorkflow() {
    const sel = selectedImage()
    const statuses = stageStatuses()
    stageList.replaceChildren(...STAGES.map((s, i) => {
      const [st, detail] = statuses[s.id]
      return h('li', { class: `recon-stage-item stage-${st}` }, [
        h('button', { type: 'button', class: 'stage-btn', 'data-stage': s.id, onclick: () => goStage(s.id) }, [
          h('span', { class: 'stage-num', text: String(i + 1) }),
          h('span', { class: 'stage-name', text: s.label }),
          h('span', { class: 'stage-badge', text: st.toUpperCase() }),
        ]),
        h('span', { class: 'small muted stage-detail', text: detail }),
      ])
    }))
    runBtn.disabled = !sel || Boolean(state.busy) || state.backend.reachable === false || state.backend.depth === 'MODEL_UNAVAILABLE'
    runBtn.title = !sel ? 'Upload a photograph first' : state.backend.reachable === false ? 'Local backend not reachable' : state.backend.depth === 'MODEL_UNAVAILABLE' ? 'Depth model weights not installed' : 'Runs local depth inference, then builds the point cloud'
  }

  /** Stage navigation never clears the scene: it only moves the operator's focus. */
  function goStage(id) {
    const targets = {
      acquire: ['sec-source', null], reconstruct: ['sec-reconstruct', null], annotate: ['sec-annotate', null],
      inputs: ['sec-inputs', null], analyze: [null, TAB.SCIENCE], routes: [null, TAB.ROUTES],
      simulate: [null, TAB.REMOVAL], review: [null, TAB.REVISION],
    }
    const [sectionId, tab] = targets[id] || []
    if (tab !== null && tab !== undefined) {
      setDrawerOpen(true)
      selectTab(tab)
    }
    if (sectionId) root.querySelector(`#${sectionId}`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }

  function setDrawerOpen(open) {
    if (state.bottomCollapsed === !open) return
    state.bottomCollapsed = !open
    root.querySelector('.recon-bottom')?.classList.toggle('collapsed', state.bottomCollapsed)
    root.querySelector('.recon-grid')?.classList.toggle('drawer-collapsed', state.bottomCollapsed)
    const t = root.querySelector('.recon-drawer-toggle')
    if (t) t.textContent = state.bottomCollapsed ? 'Expand Drawer' : 'Collapse Drawer'
  }

  function renderLayers() {
    const s = {
      cloudReady: state.cloudReady, meshReady: state.meshReady, objectCount: store.state.objects.length,
      unknownCount: store.state.objects.filter((o) => o.type === 'unknown_region').length,
      routeCount: currentRoute()?.candidates?.length ?? 0,
      removalOk: Boolean(currentRemoval()),
      reassessOk: Boolean(currentReassessment()),
    }
    layerBox.replaceChildren(...LAYER_DEFS.map((def) => {
      const available = def.available(s)
      const key = def.id === 'unknown' ? 'unknown' : def.id
      const input = h('input', { type: 'checkbox', disabled: !available, checked: available && Boolean(state.layers[key]), 'aria-label': def.label,
        onchange: (e) => { state.layers[key] = e.target.checked; applyLayers(); renderLayers() } })
      return h('div', { class: 'layer-row' }, [
        h('label', { class: 'toggle' }, [input, h('span', { text: def.label })]),
        !available && def.why ? h('p', { class: 'layer-note small muted', text: def.why }) : null,
      ])
    }))
    layerBox.append(
      h('div', { class: 'recon-sub' }, [
        h('label', { class: 'small' }, ['Quality preset ', h('select', { onchange: (e) => {
          state.qualityPreset = e.target.value
          if (e.target.value === 'high') { state.meshCols = 224; state.pointDensity = 1.0; state.pointSprite = true }
          else { state.meshCols = 96; state.pointDensity = 0.5; state.pointSprite = false }
          viewer?.setPointDensity(state.pointDensity)
          viewer?.setPointSprite(state.pointSprite)
          rebuildSurfaceMesh()
          renderLayers()
        } }, [['high', 'High Quality'], ['perf', 'Performance']].map(([v, l]) => h('option', { value: v, text: l, selected: v === state.qualityPreset })))]),
        h('label', { class: 'toggle' }, [h('input', { type: 'checkbox', checked: state.pointSprite, disabled: !state.cloudReady,
          onchange: (e) => { state.pointSprite = e.target.checked; viewer?.setPointSprite(state.pointSprite) } }), h('span', { text: 'Soft circular point sprites' })]),
        h('label', { class: 'small' }, [`Point size (${state.pointSize}) `, h('input', { type: 'range', min: 1, max: 16, step: 0.5, value: state.pointSize, disabled: !state.cloudReady, oninput: (e) => { state.pointSize = Number(e.target.value); viewer?.setPointSize(state.pointSize) } })]),
        h('label', { class: 'small' }, [`Point density (${Math.round(state.pointDensity * 100)}%) `, h('input', { type: 'range', min: 0.2, max: 1, step: 0.1, value: state.pointDensity, disabled: !state.cloudReady, oninput: (e) => { state.pointDensity = Number(e.target.value); viewer?.setPointDensity(state.pointDensity) } })]),
        h('label', { class: 'small' }, [`Mesh resolution (${state.meshCols} cols) `, h('input', { type: 'range', min: 64, max: 360, step: 16, value: state.meshCols, disabled: !state.depthUrl, onchange: (e) => { state.meshCols = Number(e.target.value); rebuildSurfaceMesh() } })]),
        h('label', { class: 'small' }, [`Discontinuity threshold (${state.discontinuityRatio.toFixed(2)}) `, h('input', { type: 'range', min: 0.04, max: 0.35, step: 0.02, value: state.discontinuityRatio, disabled: !state.depthUrl, onchange: (e) => { state.discontinuityRatio = Number(e.target.value); rebuildSurfaceMesh() } })]),
        h('label', { class: 'small' }, [`Far-depth sky filter (${state.farClip.toFixed(2)}) `, h('input', { type: 'range', min: 0, max: 0.35, step: 0.01, value: state.farClip, disabled: !state.depthUrl, onchange: (e) => { state.farClip = Number(e.target.value); rebuildSurfaceMesh() } })]),
        h('label', { class: 'small' }, [`Near-depth clip (${state.nearClip.toFixed(2)}) `, h('input', { type: 'range', min: 0.4, max: 1, step: 0.02, value: state.nearClip, disabled: !state.depthUrl, onchange: (e) => { state.nearClip = Number(e.target.value); rebuildSurfaceMesh() } })]),
        h('label', { class: 'small' }, [`Surface opacity (${Math.round(state.surfaceOpacity * 100)}%) `, h('input', { type: 'range', min: 0.1, max: 1, step: 0.05, value: state.surfaceOpacity, disabled: !state.meshReady, oninput: (e) => { state.surfaceOpacity = Number(e.target.value); viewer?.setSurfaceOptions({ opacity: state.surfaceOpacity }) } })]),
        h('label', { class: 'toggle' }, [h('input', { type: 'checkbox', checked: state.textureVisible, disabled: !state.meshReady,
          onchange: (e) => { state.textureVisible = e.target.checked; viewer?.setSurfaceOptions({ texture: state.textureVisible }) } }), h('span', { text: 'Photo texture' })]),
        h('label', { class: 'toggle' }, [h('input', { type: 'checkbox', checked: state.wireframeVisible, disabled: !state.meshReady,
          onchange: (e) => { state.wireframeVisible = e.target.checked; viewer?.setSurfaceOptions({ wireframe: state.wireframeVisible }) } }), h('span', { text: 'Mesh wireframe' })]),
        h('label', { class: 'toggle' }, [h('input', { type: 'checkbox', checked: state.sectionEnabled, disabled: !state.cloudReady,
          onchange: (e) => { state.sectionEnabled = e.target.checked; sectionSlider.disabled = !e.target.checked; applySection() } }), h('span', { text: 'Section clipping (height)' })]),
        sectionSlider,
      ]),
    )
  }

  function renderScale() {
    const n = state.scaleRefs.length
    const status = n === 0 ? 'RELATIVE_ONLY' : 'OPERATOR_ESTIMATED'
    if (!SCALE_STATUSES.includes(status)) return
    store.setScale({ status, reason: n === 0 ? 'No scale reference supplied.' : `${n} operator-estimated reference(s); not proof of metric depth.` })
    scaleBadge.textContent = `SCALE: ${status}${status === 'RELATIVE_ONLY' ? ' · distances are relative, not metres' : ''}`
    scaleBadge.dataset.status = status
    const note = scaleNote
    if (note) note.textContent = n ? `Recorded: ${state.scaleRefs.map((r) => `${r.description} ${r.measured_m} m`).join('; ')}. Physical loads and clearances remain blocked.` : ''
  }

  function renderObjects() {
    const objs = store.state.objects
    objectList.replaceChildren(...objs.map((o) => h('li', {
      role: 'option', 'aria-selected': String(o.id === state.selectedObjectId), tabindex: 0,
      class: o.id === state.selectedObjectId ? 'selected' : '',
      onclick: () => select(o.id), onkeydown: (e) => { if (e.key === 'Enter') select(o.id) },
    }, [h('span', { text: o.id }), h('span', { class: 'small muted', text: `${o.type} · ${o.provenance === 'AI_ESTIMATED' ? 'AI' : 'operator'}` })])))
    if (!objs.length) objectList.replaceChildren(h('li', { class: 'small muted', text: 'No structural objects. Add one to start a hypothesis.' }))
  }

  function renderInspector() {
    const obj = store.state.objects.find((o) => o.id === state.selectedObjectId)
    if (!obj) {
      inspector.replaceChildren(h('h3', { text: 'Inspector' }), h('p', { class: 'muted small', text: 'Select an object to inspect and edit its geometry. Click the point cloud or an object in the list.' }))
      return
    }
    const num = (value, onchange, step = '0.01') => h('input', { type: 'number', step, value: Number(value).toFixed(3), onchange: (e) => edit(obj.id, onchange(Number(e.target.value))) })
    const txt = (value, key) => h('input', { type: 'text', value: value ?? '', onchange: (e) => edit(obj.id, { [key]: e.target.value || null }) })
    const yawDeg = (2 * Math.atan2(obj.rotation[2], obj.rotation[3]) * 180) / Math.PI
    const ai = obj.provenance === 'AI_ESTIMATED'
    const missing = missingFor(obj)
    inspector.replaceChildren(
      h('h3', { text: 'Inspector' }),
      h('div', { class: 'recon-field' }, [h('span', { class: 'small muted', text: 'Object ID' }), h('code', { text: obj.id })]),
      field('Type', h('select', { onchange: (e) => edit(obj.id, { type: e.target.value }) }, OBJECT_TYPES.map((t) => h('option', { value: t, text: t.replace('_', ' '), selected: t === obj.type })))),
      field('Position x / y / z (relative units)', h('div', { class: 'triple' }, [num(obj.position[0], (v) => ({ position: [v, obj.position[1], obj.position[2]] })), num(obj.position[1], (v) => ({ position: [obj.position[0], v, obj.position[2]] })), num(obj.position[2], (v) => ({ position: [obj.position[0], obj.position[1], v] }))])),
      field('Yaw about vertical axis (°)', num(yawDeg, (v) => { const r = (v * Math.PI) / 360; return { rotation: [0, 0, Math.sin(r), Math.cos(r)] } }, '1')),
      field('Length / width / thickness', h('div', { class: 'triple' }, [num(obj.dimensions[0], (v) => ({ dimensions: [v, obj.dimensions[1], obj.dimensions[2]] })), num(obj.dimensions[1], (v) => ({ dimensions: [obj.dimensions[0], v, obj.dimensions[2]] })), num(obj.dimensions[2], (v) => ({ dimensions: [obj.dimensions[0], obj.dimensions[1], v] }))])),
      field('Material', txt(obj.material, 'material')),
      field('Mass (kg)', h('input', { type: 'number', min: 0, step: 'any', value: obj.mass_kg ?? '', placeholder: 'not known', onchange: (e) => edit(obj.id, { mass_kg: e.target.value === '' ? null : Number(e.target.value) }) })),
      field('Density (kg/m³)', h('input', { type: 'number', min: 0, step: 'any', value: obj.density_kg_m3 ?? '', placeholder: 'not known', onchange: (e) => edit(obj.id, { density_kg_m3: e.target.value === '' ? null : Number(e.target.value) }) })),
      field('Support conditions (comma separated)', h('input', { type: 'text', value: obj.support_conditions.join(', '), onchange: (e) => edit(obj.id, { support_conditions: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) }) })),
      field('Geometry provenance', h('code', { text: obj.provenance })),
      field('Verification status', h('select', { disabled: ai, onchange: (e) => edit(obj.id, { verification_status: e.target.value }) },
        ['UNVERIFIED', 'OPERATOR_CONFIRMED', 'VERIFIED_MEASUREMENT'].map((v) => h('option', { value: v, text: v, selected: v === obj.verification_status })))),
      ai ? h('p', { class: 'small status-warn', text: 'AI-estimated geometry cannot be verified here. Re-define it as an operator hypothesis to edit its status.' }) : null,
      field('Defect observations (visible-surface CNN)', h('p', { class: 'small muted', text: 'Not connected to this workspace. No CNN observation is attached.' })),
      field('Source images', h('p', { class: 'small muted', text: obj.source_images.length ? obj.source_images.join(', ') : 'None recorded.' })),
      field('Missing structural information', h('p', { class: 'small', text: missing.length ? missing.join(', ') : 'none' })),
      h('p', { class: 'small muted', text: 'Geometry edits invalidate dependent scientific results. None are computed yet.' }),
    )
  }

  function missingFor(obj) {
    const m = []
    if (!obj.material) m.push('material')
    if (obj.mass_kg == null && obj.density_kg_m3 == null) m.push('mass or density')
    if (!obj.support_conditions.length) m.push('support conditions')
    return m
  }

  function field(label, control) {
    return h('label', { class: 'recon-field' }, [h('span', { class: 'small muted', text: label }), control])
  }

  // Bottom tabs --------------------------------------------------------------------
  let activeTab = 0
  function selectTab(i, btn) {
    activeTab = i
    // Choosing a tab is an explicit request to read it, so the drawer opens even on short screens.
    setDrawerOpen(true)
    root.querySelectorAll('[role=tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.tab === String(i))))
    renderBottom()
  }
  function renderBottom() {
    const sel = selectedImage()
    if (activeTab === 0) {
      bottom.replaceChildren(
        h('div', { class: 'recon-compare' }, [
          h('figure', {}, [h('figcaption', { class: 'small muted', text: 'Original photograph' }), sel ? h('img', { src: sel.url, alt: sel.name }) : h('p', { class: 'muted small', text: 'No photograph selected.' })]),
          h('figure', {}, [h('figcaption', { class: 'small muted', text: 'AI relative inverse depth (display only, not metres)' }), state.depthUrl ? h('img', { src: state.depthUrl, alt: 'Depth map' }) : h('p', { class: 'muted small', text: 'Run reconstruction to generate the depth map.' })]),
        ]),
      )
    } else if (activeTab === 1) {
      const v = viewer?.stats?.() ?? { points: 0, objects: 0 }
      const d = state.depth || {}
      bottom.replaceChildren(statsTable([
        ['Photograph size', sel?.dims ? `${sel.dims[0]} × ${sel.dims[1]} px` : '—'],
        ['Depth model', d.model_id || (state.backend.model ? state.backend.model.model_id : '—')],
        ['Depth status', d.status || state.backend.depth || '—'],
        ['Depth inference (ms)', d.inference_ms ?? '—'],
        ['Depth cache hit', d.cache_hit == null ? '—' : String(d.cache_hit)],
        ['Model fingerprint', d.model_fingerprint || '—'],
        ['Valid depth pixels', d.valid_pixel_fraction == null ? '—' : `${(d.valid_pixel_fraction * 100).toFixed(1)} %`],
        ['Point count', state.cloudMeta ? state.cloudMeta.point_count.toLocaleString() : '—'],
        ['Points before flying-pixel filter', state.cloudMeta ? state.cloudMeta.points_before_outlier_filter.toLocaleString() : '—'],
        ['Downsample stride', state.cloudMeta ? state.cloudMeta.downsample_stride : '—'],
        ['Point cloud request (ms)', state.cloudMs ?? '—'],
        ['Points rendered', v.points.toLocaleString()],
        ['Draw calls / triangles (last frame)', `${v.draws ?? '—'} / ${v.triangles ?? '—'}`],
        ['Frame rate', 'not measured in this build'],
      ]))
    } else if (activeTab === TAB.REVISION) {
      const c = store.toContract()
      bottom.replaceChildren(
        statsTable([
          ['Scene revision', c.scene_revision],
          ['Objects', c.objects.length],
          ['Scale status', c.scale.status],
          ['Source cloud', state.cloudMeta?.image_sha256 ? state.cloudMeta.image_sha256.slice(0, 16) + '…' : '—'],
          ['Scientific results', 'NOT_COMPUTED'],
        ]),
        h('div', { class: 'recon-actions' }, [
          h('button', { type: 'button', class: 'button', text: 'Export scene (JSON)', onclick: exportScene }),
          reportBtn,
          h('label', { class: 'button recon-import' }, ['Import scene (JSON)', h('input', { type: 'file', accept: '.json,application/json', hidden: true, onchange: importScene })]),
        ]),
        h('p', { class: 'small muted', text: 'Import replaces the current objects, validates every entry, and never partially imports an invalid scene.' }),
      )
    } else if (activeTab === TAB.SCIENCE) {
      bottom.replaceChildren(scienceTable())
    } else if (activeTab === TAB.ROUTES) {
      bottom.replaceChildren(routeHost)
    } else if (activeTab === TAB.REMOVAL) {
      bottom.replaceChildren(removalHost)
    } else if (activeTab === TAB.SHORING) {
      bottom.replaceChildren(shoringHost)
    } else if (activeTab === TAB.ACOUSTIC) {
      bottom.replaceChildren(acousticHost)
    } else {
      renderLogs()
    }
  }
  function renderLogs() {
    if (activeTab === TAB.LOGS) {
      bottom.replaceChildren(logBox)
    }
    logBox.textContent = state.logs.join('\n') || 'No events yet.'
  }

  /** Engine readiness from the backend, plus what has actually been computed for the current revision. */
  function scienceTable() {
    const rev = currentRevision()
    const st = state.sci
    const eng = (ok, reason) => (ok ? 'AVAILABLE' : 'NOT_COMPUTABLE')
    const route = currentRoute()
    const removal = currentRemoval()
    const reassess = currentReassessment()
    const rows = st ? [
      ['Rapier3D rigid-body removal', eng(st.removal?.available), st.engines?.physics?.reason === 'ok' ? `rapier3d-compat ${st.engines.physics.version}` : (st.engines?.physics?.reason ?? '')],
      ['3D A* route planner', eng(st.route_planner?.available), st.route_planner?.algorithm ?? ''],
      ['Occupancy & cavity analysis (inside route planning)', eng(st.occupancy?.available), st.cavities?.library ? `SciPy ${st.cavities.library.replace('scipy ', '')}` : ''],
      ['Post-removal route reassessment', eng(st.post_removal_reassessment?.available), st.post_removal_reassessment?.basis ?? ''],
      ['Bounded equilibrium / factor of safety', eng(st.equilibrium?.available), st.equilibrium?.reason ?? 'not implemented'],
      ['Entry / return load position', eng(st.load_assessment?.available), st.load_assessment?.reason ?? 'not implemented'],
      ['Hypothetical shoring', eng(st.shoring?.available), st.shoring?.reason ?? 'not implemented'],
      ['PyBullet (optional, not used)', st.physics_pybullet_optional?.available ? 'AVAILABLE' : 'NOT_COMPUTABLE', st.physics_pybullet_optional?.reason ?? ''],
    ] : [['Scientific backend', 'NOT_COMPUTABLE', state.sciError || 'Status not loaded. Start the local backend.']]
    const current = [
      [`Routes at revision ${rev}`, route ? route.status : 'NOT_COMPUTED', route ? `${route.candidates?.length ?? 0} candidate(s)` : 'compute in Rescue routes'],
      [`Block removal at revision ${rev}`, removal ? removal.status : 'NOT_COMPUTED', removal ? `${removal.removed_id}: ${removal.classification}` : 'run in Block removal'],
      [`Reassessment at revision ${rev}`, reassess ? reassess.reassessment.verdict : 'NOT_COMPUTED', reassess ? 'before and after compared' : 'run after a removal'],
    ]
    const row = ([a, s, r]) => h('tr', {}, [h('td', { text: a }), h('td', { class: /AVAILABLE|OK|GEOMETRIC|COMPUTED/.test(s) && !/NOT_COMPUTED/.test(s) ? 'status-ok' : 'status-warn', text: s }), h('td', { text: r })])
    return h('div', { class: 'recon-science' }, [
      h('p', { class: 'small muted', text: 'Engine readiness reported by the local backend. Results for the current revision are listed below it.' }),
      h('table', { class: 'recon-table' }, [
        h('thead', {}, h('tr', {}, [h('th', { text: 'Engine / analysis' }), h('th', { text: 'Status' }), h('th', { text: 'Detail' })])),
        h('tbody', {}, rows.map(row)),
      ]),
      h('table', { class: 'recon-table' }, [
        h('thead', {}, h('tr', {}, [h('th', { text: 'Results for current scene' }), h('th', { text: 'Status' }), h('th', { text: 'Detail' })])),
        h('tbody', {}, current.map(row)),
      ]),
    ])
  }
  function statsTable(rows) {
    return h('dl', { class: 'recon-stats' }, rows.flatMap(([k, v]) => [h('dt', { text: k }), h('dd', { text: String(v) })]))
  }

  // ---------- viewer ----------
  let viewer = null
  // Scientific overlays. Each layer is built only from API responses; the viewer merely attaches them.
  const routeLayer = createRouteLayer()
  const reassessBeforeLayer = createRouteLayer({ selectedColour: 0x94a3b8 })
  const reassessAfterLayer = createRouteLayer({ selectedColour: 0xf59e0b })
  const removalLayer = createRemovalLayer()
  const shoringLayer = createShoringLayer()
  const acousticLayer = createAcousticLayer()
  routeLayer.group.name = 'routes'
  reassessBeforeLayer.group.name = 'reassess-before'
  reassessAfterLayer.group.name = 'reassess-after'
  shoringLayer.group.name = 'shoring'
  acousticLayer.group.name = 'acoustic'

  function ensureViewer() {
    if (viewer) return viewer
    viewport.replaceChildren()
    viewer = createReconViewer(viewport, {
      onSelect: (id) => select(id),
      onTransformEnd: (id, geom) => {
        try {
          store.update(id, geom)
          log(`Geometry edited: ${id} (scene revision ${store.state.scene_revision}; dependent results invalidated)`)
        } catch (err) {
          log(`Edit rejected: ${err.message}`)
        }
      },
    })
    viewer.setBackground(state.background)
    viewer.setPointSize(state.pointSize)
    viewer.setOpacity(state.opacity)
    viewer.setColorMode(state.colorMode)
    viewer.setObjects(store.state.objects)
    viewer.setSelected(state.selectedObjectId)
    viewer.setOverlay('routes', routeLayer.group)
    viewer.setOverlay('removal', removalLayer.group)
    viewer.setOverlay('reassess-before', reassessBeforeLayer.group)
    viewer.setOverlay('reassess-after', reassessAfterLayer.group)
    viewer.setOverlay('shoring', shoringLayer.group)
    viewer.setOverlay('acoustic', acousticLayer.group)
    applySection()
    applyLayers()
    return viewer
  }

  function applySection() {
    if (!viewer) return
    const b = state.cloudMeta?.bounding_box
    if (b) {
      sectionSlider.min = b.min[2]; sectionSlider.max = b.max[2]
      sectionSlider.step = Math.max(0.01, (b.max[2] - b.min[2]) / 200)
      if (state.sectionEnabled && (state.sectionZ < b.min[2] || state.sectionZ > b.max[2])) state.sectionZ = b.min[2]
      sectionSlider.value = state.sectionZ
    }
    viewer.setSectionHeight(state.sectionEnabled ? state.sectionZ : null)
  }

  function applyLayers() {
    if (!viewer) return
    const rmode = state.renderMode
    const showSurface =
      state.meshReady &&
      state.layers.surface &&
      ['photo_realism', 'depth', 'hybrid', 'wireframe', 'section'].includes(rmode)
    const showCloud =
      state.cloudReady &&
      state.layers.cloud &&
      (['point_cloud', 'depth', 'hybrid', 'section'].includes(rmode) ||
        (rmode === 'photo_realism' && !state.meshReady))
    const showObjects =
      state.layers.objects &&
      ['structural', 'hybrid', 'risk_analysis', 'section'].includes(rmode)

    viewer.setColorMode(rmode === 'depth' ? 'depth' : 'rgb')
    viewer.setSurfaceOptions({
      opacity: state.surfaceOpacity,
      texture: rmode !== 'depth' && state.textureVisible,
      wireframe: rmode === 'wireframe' || state.wireframeVisible,
    })
    viewer.setLayer('surface', showSurface)
    viewer.setLayer('cloud', showCloud)
    viewer.setLayer('objects', showObjects)
    viewer.setLayer('bounds', state.layers.bounds)
    viewer.setLayer('grid', state.layers.grid)
    viewer.setLayer('axes', state.layers.axes)
    viewer.setTransparentObjects(rmode === 'hybrid' || state.layers.transparent)
    // Scientific overlays follow their own layer toggles in every render mode.
    routeLayer.group.visible = Boolean(state.layers.routes)
    removalLayer.group.visible = Boolean(state.layers.removal) && state.interventionState !== 'shoring'
    reassessBeforeLayer.group.visible = Boolean(state.layers.reassess) && state.reassessFilter !== 'after' && state.interventionState !== 'shoring'
    reassessAfterLayer.group.visible = Boolean(state.layers.reassess) && state.reassessFilter !== 'before' && state.interventionState !== 'shoring'
    shoringLayer.group.visible = state.interventionState === 'shoring' || activeTab === TAB.SHORING
  }

  function applyInterventionState(next) {
    state.interventionState = next
    interventionSelect.value = next
    if (next === 'original') {
      viewer?.setObjectPoses(null)
    } else if (next === 'removal') {
      const rem = currentRemoval()
      if (rem?.final_poses) viewer?.setObjectPoses(rem.final_poses)
    } else if (next === 'shoring') {
      viewer?.setObjectPoses(null)
    }
    applyLayers()
  }

  function refreshView() {
    const mode = state.viewMode
    stage.dataset.mode = mode
    const showImage = mode === 'original' || mode === 'split'
    const showDepth = mode === 'depth_img'
    const showViewport = mode === '3d' || mode === 'split'
    imagePane.hidden = !(showImage || showDepth)
    viewport.hidden = !showViewport
    emptyState.hidden = true
    if (mode === 'depth_img') {
      imagePane.replaceChildren(state.depthUrl ? h('img', { src: state.depthUrl, alt: 'AI depth map' }) : h('p', { class: 'muted', text: 'No depth map yet. Upload a photograph and run reconstruction.' }))
    } else {
      refreshImagePane()
    }
    if (showViewport) ensureViewer()
    if (viewer) viewer.setActive(showViewport)
    applyLayers()
    if (showViewport && !state.cloudReady && !state.meshReady && !store.state.objects.length) {
      emptyState.hidden = false
      emptyState.textContent = 'No 3D reconstruction yet. Upload a disaster-site photograph and click "Run reconstruction".'
    }
    renderLayers()
  }

  function refreshImagePane() {
    const sel = selectedImage()
    if (state.viewMode === 'depth') return
    imagePane.replaceChildren(sel
      ? h('img', { src: sel.url, alt: sel.name })
      : h('p', { class: 'muted', text: 'No photograph selected.' }))
  }

  function toggleFullscreen() {
    if (!document.fullscreenElement) viewport.requestFullscreen?.().catch(() => {})
    else document.exitFullscreen?.().catch(() => {})
  }

  // ---------- images ----------
  function selectedImage() {
    return state.images.find((i) => i.id === state.selectedImageId) || null
  }

  async function handleFiles(fileList) {
    uploadMsg.textContent = ''
    for (const file of Array.from(fileList)) {
      const ok = ACCEPT_TYPES.includes(file.type) || /\.(jpe?g|png)$/i.test(file.name)
      if (!ok) { uploadMsg.textContent = `${file.name}: only JPG and PNG are accepted.`; continue }
      if (file.size > MAX_UPLOAD_MB * 1024 * 1024) { uploadMsg.textContent = `${file.name}: larger than ${MAX_UPLOAD_MB} MB.`; continue }
      if (file.size === 0) { uploadMsg.textContent = `${file.name}: the file is empty.`; continue }
      const url = URL.createObjectURL(file)
      try {
        const dims = await decodeImage(url)
        const sha = await sha256Hex(file)
        if (state.images.some((i) => i.sha === sha)) {
          URL.revokeObjectURL(url)
          uploadMsg.textContent = `${file.name}: duplicate of an uploaded photograph; skipped.`
          continue
        }
        const img = { id: `img-${state.images.length + 1}-${sha.slice(0, 6)}`, file, name: file.name, url, sha, size: file.size, viewpoint: 'unknown', dims: [dims.w, dims.hgt] }
        state.images.push(img)
        state.selectedImageId = img.id
        log(`Uploaded ${file.name} (${dims.w}×${dims.hgt}, ${(file.size / 1024).toFixed(0)} KB, sha256 ${sha.slice(0, 12)}…)`)
      } catch (err) {
        URL.revokeObjectURL(url)
        uploadMsg.textContent = `${file.name}: ${err.message}`
      }
    }
    renderGallery(); renderWorkflow(); refreshView()
  }

  function removeImage(id) {
    const img = state.images.find((i) => i.id === id)
    if (!img) return
    URL.revokeObjectURL(img.url)
    state.images = state.images.filter((i) => i.id !== id)
    if (state.selectedImageId === id) state.selectedImageId = state.images[0]?.id ?? null
    log(`Removed ${img.name}`)
    renderGallery(); renderWorkflow(); refreshView()
  }

  async function rebuildSurfaceMesh() {
    const sel = selectedImage()
    if (!state.depthUrl || !sel || !viewer) return
    try {
      const loadImg = (src) =>
        new Promise((resolve, reject) => {
          const im = new Image()
          im.onload = () => resolve(im)
          im.onerror = reject
          im.src = src
        })
      const [depthImg, photoImg] = await Promise.all([loadImg(state.depthUrl), loadImg(sel.url)])
      const cols = state.meshCols
      const rows = Math.max(24, Math.round((cols * depthImg.naturalHeight) / Math.max(1, depthImg.naturalWidth)))
      const c = document.createElement('canvas')
      c.width = cols
      c.height = rows
      const ctx = c.getContext('2d')
      ctx.drawImage(depthImg, 0, 0, cols, rows)
      const rgba = ctx.getImageData(0, 0, cols, rows).data
      const depthNorm = new Float32Array(cols * rows)
      for (let i = 0; i < cols * rows; i++) depthNorm[i] = rgba[i * 4] / 255
      const meshData = buildVisibleSurfaceMesh({
        depthNorm,
        width: cols,
        height: rows,
        horizontalFovDeg: 60,
        discontinuityRatio: state.discontinuityRatio,
        nearClip: state.nearClip,
        farClip: state.farClip,
        cropRect: state.cropRect,
      })
      viewer.setSurfaceMesh(meshData, photoImg)
      state.meshReady = meshData.triangleCount > 0
      log(`AI-ESTIMATED VISIBLE-SURFACE MESH: ${meshData.vertexCount.toLocaleString()} vertices, ${meshData.triangleCount.toLocaleString()} triangles`)
      applyLayers()
      renderLayers()
      renderBottom()
    } catch (err) {
      state.meshReady = false
      log(`Visible-surface mesh fallback to point cloud: ${err.message}`)
    }
  }

  // ---------- reconstruction ----------
  async function runReconstruction() {
    const img = selectedImage()
    if (!img || state.busy) return
    state.error = null
    try {
      state.busy = 'Running local depth inference…'
      renderWorkflow(); statusLine.textContent = state.busy
      log(`Depth inference started for ${img.name} (local, CPU)`)
      const t0 = performance.now()
      const res = await runDepth(img.file)
      state.depthMs = Math.round(performance.now() - t0)
      state.depth = res.depth
      if (res.depth.preview_png_base64) {
        if (state.depthUrl) URL.revokeObjectURL(state.depthUrl)
        state.depthUrl = `data:image/png;base64,${res.depth.preview_png_base64}`
      }
      log(`Depth ${res.depth.status} · ${res.depth.inference_ms} ms · cache ${res.depth.cache_hit ? 'hit' : 'miss'} · ${res.depth.model_id}`)

      state.busy = 'Generating RGB point cloud & visible-surface mesh…'
      renderWorkflow(); statusLine.textContent = state.busy
      const t1 = performance.now()
      const cloud = await runPointCloud(img.file, { maxPoints: state.maxPoints })
      state.cloudMs = Math.round(performance.now() - t1)
      const arrays = cloudToArrays(cloud)
      state.lastPositions = arrays.positions
      ensureViewer()
      viewer.setCloud(arrays, cloud.metadata.bounding_box)
      state.cloudMeta = cloud.metadata
      state.cloudReady = true
      state.depth = { ...res.depth, ...(cloud.metadata.depth || {}) }
      state.sectionZ = cloud.metadata.bounding_box.min[2]
      applySection()
      await rebuildSurfaceMesh()
      setRenderMode('photo_realism')
      state.viewMode = '3d'
      viewSelect.value = '3d'
      viewer.fitView('iso')
      log(`Point cloud: ${arrays.count.toLocaleString()} points in ${state.cloudMs} ms (relative units, scale RELATIVE_ONLY)`)
      renderScale()
    } catch (err) {
      state.error = err instanceof ReconstructionError ? err.message : `Unexpected error: ${err.message}`
      log(`Reconstruction stopped: ${state.error}`)
      statusLine.textContent = `Reconstruction stopped — ${state.error}`
      if (err instanceof ReconstructionError && err.code === 'MODEL_UNAVAILABLE') state.backend.depth = 'MODEL_UNAVAILABLE'
    } finally {
      state.busy = null
      renderWorkflow(); renderLayers(); renderBottom(); refreshView()
      if (!state.error) statusLine.textContent = 'AI-ESTIMATED VISIBLE-SURFACE MESH & RGB point cloud ready (relative units).'
    }
  }

  function suggestPlanarObject() {
    if (!state.lastPositions) {
      log('Planar suggestion requires a reconstructed point cloud first.')
      return
    }
    const suggestion = suggestPlanarRegion(state.lastPositions)
    if (!suggestion) return
    const id = `AI-SLAB-${String(state.nextId++).padStart(2, '0')}`
    try {
      store.add(makeObject({ id, ...suggestion }))
      select(id)
      log(`Suggested ${id} (AI_ESTIMATED, UNVERIFIED — confirm or edit geometry)`)
    } catch (err) {
      log(`Suggestion rejected: ${err.message}`)
    }
  }

  // ---------- objects ----------
  function centreOfCloud() {
    const b = state.cloudMeta?.bounding_box
    if (!b) return [0, 0, 0]
    return [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2]
  }

  function addObject() {
    const type = addType.value
    const id = `${type.replace('_', '-').toUpperCase()}-${String(state.nextId++).padStart(2, '0')}`
    try {
      const obj = makeObject({ id, type, position: centreOfCloud(), dimensions: [...DEFAULT_DIMS[type]], provenance: 'OPERATOR_DEFINED' })
      store.add(obj)
      select(id)
      log(`Added ${id} (operator-defined hypothesis; no verification)`)
    } catch (err) {
      log(`Add rejected: ${err.message}`)
    }
  }

  function duplicateSelected() {
    if (!state.selectedObjectId) return
    const newId = `${state.selectedObjectId}-COPY-${state.nextId++}`
    try {
      store.duplicate(state.selectedObjectId, newId)
      select(newId)
      log(`Duplicated to ${newId}`)
    } catch (err) { log(`Duplicate rejected: ${err.message}`) }
  }

  function deleteSelected() {
    if (!state.selectedObjectId) return
    const id = state.selectedObjectId
    store.remove(id)
    select(null)
    log(`Deleted hypothesis ${id}. This removes it from the scene only; no physics simulation ran.`)
  }

  function edit(id, changes) {
    try {
      store.update(id, changes)
      log(`Edited ${id}: ${Object.keys(changes).join(', ')} (revision ${store.state.scene_revision}; dependent results invalidated)`)
    } catch (err) {
      log(`Edit rejected: ${err.message}`)
      statusLine.textContent = err.message
    }
  }

  function select(id) {
    state.selectedObjectId = id
    viewer?.setSelected(id)
    renderObjects(); renderInspector()
  }

  // ---------- import / export ----------
  function exportScene() {
    const blob = new Blob([JSON.stringify(store.toContract(), null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = h('a', { href: url, download: `subsurface-scene-r${store.state.scene_revision}.json` })
    document.body.append(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    log(`Exported scene at revision ${store.state.scene_revision}`)
  }

  async function importScene(e) {
    const file = e.target.files?.[0]
    if (!file) return
    try {
      const payload = JSON.parse(await file.text())
      const parsed = parseSceneContract(payload)
      if (!parsed.ok) { log(`Import refused: ${parsed.errors.join('; ')}`); return }
      store.reset()
      for (const obj of parsed.objects) store.add(obj)
      let backend = ''
      try {
        const v = await validateSceneContract(payload)
        backend = v.valid ? ' · backend validation OK' : ` · backend: ${v.errors.join('; ')}`
      } catch { backend = ' · backend validation unavailable' }
      select(null)
      log(`Imported ${parsed.objects.length} objects${backend}`)
    } catch (err) {
      log(`Import refused: ${err.message}`)
    } finally {
      e.target.value = ''
    }
  }

  // ---------- scientific panels: same scene store, same viewport ----------
  // Both panels withdraw their own results when the scene revision changes and drop late responses.
  const shoringHost = h('div', { class: 'recon-host recon-host-shoring' })
  const acousticHost = h('div', { class: 'recon-host recon-host-acoustic' })
  const routePanel = mountRoutePanel(routeHost, {
    getContract: () => store.toContract(),
    getRevision: () => currentRevision(),
    getMode: () => store.analysisMode,
    blockReason,
    getExtent: () => extentOf(store.state.objects, store.state.regions),
    onRoutes: (payload) => {
      if (payload.candidates?.length) ensureViewer()
      routeLayer.setRoutes(payload)
      renderLayers(); renderWorkflow()
    },
    onRouteStructure: (res, samples, z, weakest) => {
      if (samples?.length) ensureViewer()
      routeLayer.setRouteStructure(samples ?? [], z ?? 0.05, weakest ?? null)
      renderLayers(); renderWorkflow()
    },
    onCursor: (point) => routeLayer.setCursor(point),
    log,
  })
  const shoringPanel = mountShoringPanel(shoringHost, {
    getContract: () => store.toContract(),
    getRevision: () => currentRevision(),
    getObjects: () => store.state.objects,
    blockReason,
    getRouteInputs: () => routePanel.readInputs(),
    getStructuralInputs: () => routePanel.readStructuralInputs(),
    getStructuralInputs: () => routePanel.readStructuralInputs(),
    onCandidates: (cands, evalMap) => {
      if (cands?.length) ensureViewer()
      shoringLayer.setCandidates(cands, evalMap)
      applyLayers()
    },
    onShoringResult: () => { renderWorkflow(); renderBottom() },
    log,
  })
  const acousticPanel = mountAcousticPanel(acousticHost, {
    getContract: () => store.toContract(),
    onAcoustic: (payload) => {
      ensureViewer()
      acousticLayer.setAcoustic(payload)
      applyLayers()
    },
    onSelectRouteTarget: (pos) => {
      routePanel.applyPreset({ target: pos })
      selectTab(TAB.ROUTES)
      log(`Acoustic candidate (${pos.map((v) => v.toFixed(2)).join(', ')}) set as route target (not a rescue confirmation).`)
    },
    log,
  })
  const removalLab = mountRemovalLab(removalHost, {
    getContract: () => store.toContract(),
    getRevision: () => currentRevision(),
    getObjects: () => store.state.objects,
    getMode: () => store.analysisMode,
    blockReason,
    getRouteInputs: () => routePanel.readInputs(),
    getStructuralInputs: () => routePanel.readStructuralInputs(),
    onPoses: (poses) => { if (viewer) viewer.setObjectPoses(poses) },
    onDisplacement: (res) => {
      if (res) ensureViewer()
      removalLayer.setDisplacement(res)
      renderLayers(); renderWorkflow()
    },
    onReassessment: (res) => { state.reassessFilter = 'both'; drawReassessment(res) },
    onRouteCompareFilter: (mode) => { state.reassessFilter = mode; applyLayers() },
    onReset: () => { state.reassessFilter = 'both'; clearReassess(); renderLayers(); renderWorkflow() },
    log,
  })

  function clearReassess() {
    reassessBeforeLayer.clear()
    reassessAfterLayer.clear()
  }
  /** Before/after routes exactly as the reassessment API returned them. */
  function drawReassessment(res) {
    if (!res) return clearReassess()
    ensureViewer()
    const c = res.reassessment
    reassessBeforeLayer.setRoutes({ candidates: c.before.routes ?? [], selectedIndex: 0 })
    reassessAfterLayer.setRoutes({ candidates: c.after.routes ?? [], selectedIndex: 0 })
    renderLayers(); renderWorkflow()
  }

  // ---------- benchmark, clear and report ----------
  async function loadBenchmark() {
    if (state.busy) return
    const file = benchSelect.value
    const label = BENCHMARKS.find(([f]) => f === file)?.[1] ?? file
    try {
      const payload = await (await fetch(`/fixtures/benchmarks/${file}`, { cache: 'no-store' })).json()
      const parsed = parseSceneContract(payload)
      if (!parsed.ok) { log(`Benchmark refused: ${parsed.errors.join('; ')}`); return }
      store.loadContract(parsed)
      select(null)
      log(`Loaded "${label}" at revision ${store.state.scene_revision}. ${parsed.analysisMode === 'SYNTHETIC_BENCHMARK' ? 'Synthetic engineering benchmark; not the photographed site.' : 'Relative geometry: metric engines will refuse it.'}`)
    } catch (err) {
      log(`Benchmark load failed: ${err.message}`)
    }
  }

  async function loadScientificDemo() {
    if (state.busy) return
    benchSelect.value = 'scientific-demo-support.json'
    await loadBenchmark()
    routePanel.applyPreset({
      start: [1.2, 2.0, 2.4],
      target: [5.8, 2.0, 2.4],
      min: [0, 0, 0],
      max: [6, 4, 3],
      resolution: 0.1,
      clearance: 0.05,
      undeclared: 'FREE',
      walkingZ: 2.2,
      entryKg: 80,
      returnKg: 175,
      contactLimits: [
        { objects: ['COL-A', 'ground'], max_normal_N: 60000 },
        { objects: ['COL-B', 'ground'], max_normal_N: 60000 },
      ],
      loadTarget: { block_id: 'SLAB', position_m: [3.0, 2.0, 2.2] },
    })
    shoringPanel.applyPreset({
      id: 'SHORE-1',
      x_m: 3.0,
      y_m: 2.0,
      width_m: 0.6,
      depth_m: 0.6,
      top_z_m: 2.0,
      member_id: 'SLAB',
      friction: 0.6,
      capacity_N: 10000,
    })
    removalLab.setTargetBlock('COL-B')
    viewer?.fitView('iso')
    setDrawerOpen(true)
    selectTab(TAB.ROUTES)
    log('Loaded SYNTH-SUPPORT Scientific Demo Benchmark with prefilled route, load, contact-limit, and SHORE-1 inputs.')
  }

  function declareRegion() {
    const v = regionInputs.map((i) => Number(i.value))
    const region = {
      id: `REG-${String(state.nextId++).padStart(3, '0')}`,
      kind: regionKind.value,
      min: v.slice(0, 3),
      max: v.slice(3),
    }
    try {
      store.addRegion(region)
      log(`Declared ${region.kind} region ${region.id} (revision ${store.state.scene_revision}). Undeclared space stays UNKNOWN.`)
    } catch (err) {
      log(`Region refused: ${err.message}`)
    }
  }

  function renderRegions() {
    const regions = store.state.regions
    if (!regions.length) {
      regionList.replaceChildren(h('li', { class: 'small muted', text: 'No declared regions. Undeclared space is UNKNOWN, never free.' }))
      return
    }
    regionList.replaceChildren(...regions.map((r) => h('li', {}, [
      h('span', { class: 'small', text: `${r.id} · ${r.kind} · min ${r.min.map((x) => x.toFixed(2)).join(', ')} · max ${r.max.map((x) => x.toFixed(2)).join(', ')}` }),
      h('button', { type: 'button', class: 'vp-btn', text: 'Remove', onclick: () => { store.removeRegion(r.id); log(`Removed region ${r.id} (revision ${store.state.scene_revision})`) } }),
    ])))
  }

  function clearHypotheses() {
    if (!store.state.objects.length) return log('No structural hypotheses to clear.')
    store.reset()
    select(null)
    log(`Cleared all structural hypotheses (revision ${store.state.scene_revision}). Undo restores them.`)
  }

  function exportReport() {
    const rev = currentRevision()
    const sel = selectedImage()
    const reassess = currentReassessment()
    const md = buildEvidenceReport({
      contract: store.toContract(),
      photo: sel ? { name: sel.name, sha256: sel.sha, dims: sel.dims } : null,
      depth: state.depth,
      route: currentRoute(),
      routeStructure: routePanel.structResult,
      removal: currentRemoval(),
      reassess,
      shoring: shoringPanel.result,
      generatedAt: new Date().toISOString(),
    })
    const blob = new Blob([md], { type: 'text/markdown' })
    const url = URL.createObjectURL(blob)
    const a = h('a', { href: url, download: `subsurface-report-r${rev}.md` })
    document.body.append(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    state.exportedRevision = rev
    log(`Exported evidence report at revision ${rev}. Scientific sections list only results computed at this revision.`)
    renderWorkflow()
  }

  async function loadSciStatus() {
    try {
      state.sci = await fetchScientificStatus()
      state.sciError = null
    } catch (err) {
      state.sci = null
      state.sciError = err.message
    }
    if (activeTab === TAB.SCIENCE) renderBottom()
  }

  // ---------- store subscription ----------
  let lastRevision = store.state.scene_revision
  store.subscribe(() => {
    const rev = currentRevision()
    if (rev !== lastRevision) {
      // Any revision change invalidates every scientific result computed for the previous revision.
      lastRevision = rev
      routePanel.sceneChanged(rev)
      removalLab.sceneChanged(rev)
      shoringPanel.sceneChanged(rev)
      acousticPanel.sceneChanged()
      if (!currentReassessment()) clearReassess()
    }
    if (!viewer && store.state.objects.length) ensureViewer()
    viewer?.setObjects(store.state.objects)
    if (state.selectedObjectId && !store.state.objects.some((o) => o.id === state.selectedObjectId)) state.selectedObjectId = null
    viewer?.setSelected(state.selectedObjectId)
    renderObjects(); renderInspector(); renderWorkflow(); renderLayers(); renderBottom()
    modeSelect.value = store.analysisMode
    revLabel.textContent = `Scene revision ${rev} · ${store.state.objects.length} object(s)`
    benchBanner.hidden = store.analysisMode !== 'SYNTHETIC_BENCHMARK'
    benchBanner.textContent = 'SYNTHETIC ENGINEERING BENCHMARK · known test geometry · NOT the photographed site'
    syncScaleBadge()
    updateEmptyState()
    renderRegions()
    applyLayers()
  })

  /** The badge always shows the scale the store holds (an imported benchmark carries its own scale). */
  function syncScaleBadge() {
    const status = store.scale?.status ?? 'RELATIVE_ONLY'
    scaleBadge.textContent = `SCALE: ${status}${status === 'RELATIVE_ONLY' ? ' · distances are relative, not metres' : ''}`
    scaleBadge.dataset.status = status
  }

  function updateEmptyState() {
    const showViewport = state.viewMode === '3d' || state.viewMode === 'split'
    const empty = showViewport && !state.cloudReady && !state.meshReady && !store.state.objects.length
    emptyState.hidden = !empty
    if (empty) emptyState.textContent = 'No 3D reconstruction yet. Upload a disaster-site photograph and click "Run reconstruction".'
  }

  // ---------- drop / keyboard ----------
  dropzone.addEventListener('dragover', (e) => { e.preventDefault(); dropzone.classList.add('over') })
  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('over'))
  dropzone.addEventListener('drop', (e) => { e.preventDefault(); dropzone.classList.remove('over'); handleFiles(e.dataTransfer.files) })
  fileInput.addEventListener('change', (e) => { handleFiles(e.target.files); fileInput.value = '' })
  const onKey = (e) => {
    if (!root.offsetParent || /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName || '')) return
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && !e.shiftKey) { store.undo(); e.preventDefault() }
    else if (((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') || ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === 'z')) { store.redo(); e.preventDefault() }
    else if (e.key === 'Delete' && state.selectedObjectId) deleteSelected()
  }
  document.addEventListener('keydown', onKey)

  // Development-only probe used by the browser test (not present in production builds).
  if (import.meta.env.DEV) {
    window.__reconDebug = {
      store,
      screenPointOf: (position) => viewer?.screenPointOf(position) ?? null,
    }
  }

  // ---------- startup ----------
  async function checkBackend() {
    try {
      const s = await fetchStatus()
      state.backend = { reachable: true, depth: s.depth_model.status, model: s.depth_model }
      log(`Local reconstruction service reachable · depth model ${s.depth_model.status}${s.depth_model.loaded ? ' (loaded)' : ''}`)
      statusLine.textContent = s.depth_model.status === 'OK'
        ? 'Local service reachable · depth model installed (loads on first run). Upload a photograph to begin.'
        : `Local service reachable · depth model ${s.depth_model.status}: ${s.depth_model.reason}`
    } catch (err) {
      state.backend = { reachable: false, depth: null }
      log(`Local reconstruction service unavailable: ${err.message}`)
      statusLine.textContent = 'Local reconstruction service not reachable. Start the backend (see reconstruction/README.md).'
    }
    renderWorkflow()
    if (state.backend.depth === 'MODEL_UNAVAILABLE') statusLine.textContent = 'Depth model weights are not installed; no depth can be generated.'
  }

  renderGallery(); renderWorkflow(); renderLayers(); renderScale(); renderObjects(); renderInspector(); renderBottom(); renderRegions()
  refreshView()
  checkBackend()
  loadSciStatus()

  return {
    show() {
      refreshView()
      viewer?.setActive(state.viewMode !== 'original' && state.viewMode !== 'depth')
    },
    hide() {
      viewer?.setActive(false)
    },
    dispose() {
      document.removeEventListener('keydown', onKey)
      routePanel.dispose()
      removalLab.dispose()
      routeLayer.dispose()
      reassessBeforeLayer.dispose()
      reassessAfterLayer.dispose()
      removalLayer.clear()
      viewer?.dispose()
      viewer = null
      for (const img of state.images) URL.revokeObjectURL(img.url)
      if (state.depthUrl?.startsWith('blob:')) URL.revokeObjectURL(state.depthUrl)
      root.replaceChildren()
    },
  }
}
