import './style.css'
import { createScene, WebGLInitError } from './scene3d.js'
import { createBlockSet, ndcFromEvent, RISK_COLOURS } from './blocks.js'
import { DEMO_BLOCKS, DEMO_SCENE_LABEL } from './demo-scene.js'
import { renderBlockInspection, renderBlockPanel } from './panels/block.js'
import { LAYER_IDS, layerControlState, layerGroupVisible } from './layers.js'
import {
  EXECUTION_MODES,
  INPUT_PROVENANCE,
  isMockMode,
  loadLocalFixture,
  postDefectImage,
  postDetect,
  postRemove,
  postRoute,
  postShoring,
  postStructural,
} from './api.js'
import { mountEvaluationLab } from './lab/view.js'
import { mountReconstructionWorkspace } from './reconstruction/workspace.js'
import { createStatusController } from './panels/status.js'
import { createRemovalAnimator, validateRemovalResponse } from './removal.js'
import { normalizeAcousticLocalizationResponse, normalizeDetectionResponse } from './detection.js'
import { localizeAcoustic } from './reconstruction/api.js'
import { createSensorLayer } from './sensors3d.js'
import { createDetectionLayer } from './cloud.js'
import { renderDetectionPanel } from './panels/detection.js'
import { renderWaveformPanel } from './panels/waveform.js'
import { DEFAULT_RESCUER_MASS_KG, GRAVITY_M_S2, normalizeStructuralResponse } from './structural.js'
import { createForceLayer } from './forces3d.js'
import { createShoringLayer } from './shoring.js'
import { renderStructuralPanel } from './panels/structural.js'
import {
  TARGET_SOURCE_TYPES,
  computeRouteBindingKey,
  normalizeRouteResponse,
} from './routing.js'
import { createRouteLayer } from './route3d.js'
import { renderRoutePanel } from './panels/route.js'
import { renderOverviewPanel } from './panels/overview.js'
import { renderCnnPanel } from './panels/cnn.js'
import { normalizeCnnDefectResponse } from './cnn.js'
// Rescue Mode (default) and Advanced Mode switch. Must load after the console markup exists.
import './rescue/bootstrap.js'

// Pointer movement above this (in CSS pixels) turns a press into a drag, not a click.
const CLICK_TOLERANCE_PX = 4

function requireElement(id) {
  const element = document.getElementById(id)
  if (!element) throw new Error(`index.html is missing #${id}`)
  return element
}

function showFatalError(container, message) {
  container.replaceChildren()
  const box = document.createElement('div')
  box.className = 'fatal'
  box.setAttribute('role', 'alert')
  const heading = document.createElement('h2')
  heading.textContent = '3D view unavailable'
  const text = document.createElement('p')
  text.textContent = message
  box.append(heading, text)
  container.append(box)
}

const RISK_DESCRIPTIONS = {
  RED: 'RED (Critical)',
  AMBER: 'AMBER (Marginal)',
  GREEN: 'GREEN (Lower risk)',
  UNKNOWN: 'UNKNOWN (Insufficient)',
}

function buildLegend(list) {
  for (const [risk, hex] of Object.entries(RISK_COLOURS)) {
    const count = DEMO_BLOCKS.filter((block) => block.demoRisk === risk).length
    const item = document.createElement('li')
    const swatch = document.createElement('span')
    swatch.className = 'swatch'
    swatch.style.background = hex
    const label = document.createElement('span')
    label.textContent = RISK_DESCRIPTIONS[risk] || risk
    const total = document.createElement('span')
    total.className = 'legend-count'
    total.textContent = String(count)
    item.append(swatch, label, total)
    list.append(item)
  }
}

/**
 * Starts the console. Returns a cleanup function that removes every listener, stops the
 * animation loop and frees Three.js resources. Called again on hot reload.
 */
function startApp() {
  const viewport = requireElement('viewport')
  const panel = requireElement('block-panel')
  const legend = requireElement('legend')
  const sourceLabel = requireElement('scene-source')
  const countTotal = requireElement('count-total')
  const countVisible = requireElement('count-visible')
  const toggleBlocks = requireElement('toggle-blocks')
  const toggleTransparent = requireElement('toggle-transparent')
  const toggleSensors = requireElement('toggle-sensors')
  const toggleCloud = requireElement('toggle-cloud')
  const toggleForces = requireElement('toggle-forces')
  const toggleShoring = requireElement('toggle-shoring')
  const toggleRoute = requireElement('toggle-route')
  const resetButton = requireElement('reset-camera')
  const camTop = requireElement('cam-top')
  const camFront = requireElement('cam-front')
  const camSide = requireElement('cam-side')
  const camFullscreen = requireElement('cam-fullscreen')
  const viewportWrap = requireElement('viewport-wrap')
  const appShell = requireElement('app-shell')
  const toggleNav = requireElement('toggle-nav')
  const bottomDrawer = requireElement('bottom-drawer')
  const toggleDrawer = requireElement('toggle-drawer')
  const drawerBlockSummary = requireElement('drawer-block-summary')
  const overviewPanel = requireElement('overview-panel')
  const cnnPanel = requireElement('cnn-panel')
  const structuralPanel = requireElement('structural-panel')
  const routePanel = requireElement('route-panel')
  const detectionPanel = requireElement('detection-panel')
  const waveformPanel = requireElement('waveform-panel')
  const consoleView = requireElement('console-view')
  const labView = requireElement('lab-view')
  const reconView = requireElement('recon-view')
  let reconApi = null
  const netcheckBadge = requireElement('netcheck-badge')
  const modeBadge = requireElement('mode-badge')
  const healthPill = requireElement('health-pill')
  const healthPanel = requireElement('health-panel')
  const openLabFromReports = requireElement('open-lab-from-reports')
  const overviewBlockPanel = requireElement('overview-block-panel')
  const layerNotes = {
    [LAYER_IDS.SENSORS]: requireElement('note-sensors'),
    [LAYER_IDS.CLOUD]: requireElement('note-cloud'),
    [LAYER_IDS.FORCES]: requireElement('note-forces'),
    [LAYER_IDS.SHORING]: requireElement('note-shoring'),
    [LAYER_IDS.ROUTE]: requireElement('note-route'),
  }
  const controlElements = [toggleBlocks, toggleTransparent, toggleSensors, toggleCloud, toggleForces, toggleShoring, toggleRoute, resetButton, camTop, camFront, camSide]

  // Every listener is registered through `listen`, so the cleanup returned below removes all of them
  // (including on Vite hot reload) and a re-run never stacks duplicate handlers.
  const cleanups = []
  const listen = (target, type, handler) => {
    target.addEventListener(type, handler)
    cleanups.push(() => target.removeEventListener(type, handler))
  }

  const mockMode = isMockMode()
  const defaultExecMode = mockMode ? EXECUTION_MODES.FIXTURE_REPLAY : EXECUTION_MODES.NOT_EXECUTED
  modeBadge.textContent = `${defaultExecMode} · ${INPUT_PROVENANCE.SYNTHETIC_BENCH}`

  let availableDatasets = 0
  let totalDatasets = 6
  let labApi = null
  let labProbed = false

  // Declared before the controller is created: its first render calls getContext synchronously,
  // and that closure reads this variable. A plain `const` here threw a TDZ ReferenceError.
  let statusController = null
  statusController = createStatusController({
    badgeEl: netcheckBadge,
    healthRootEl: healthPanel,
    intervalMs: 10000,
    mockMode,
    getContext: () => ({
      executionMode:
        !mockMode && statusController?.getState?.().reachable
          ? EXECUTION_MODES.LIVE
          : defaultExecMode,
      inputProvenance: INPUT_PROVENANCE.SYNTHETIC_BENCH,
      sceneAvailable: DEMO_BLOCKS.length > 0,
      availableDatasets,
      totalDatasets,
      detectionEngineReady: null,
      structuralEngineReady: null,
      routingEngineReady: null,
    }),
  })

  const navButtons = Array.from(document.querySelectorAll('.nav-item[data-module]'))
  const modulePanels = {
    overview: requireElement('mod-overview'),
    detection: requireElement('mod-detection'),
    mapping: requireElement('mod-mapping'),
    structural: requireElement('mod-structural'),
    routing: requireElement('mod-routing'),
    shoring: requireElement('mod-shoring'),
    reports: requireElement('mod-reports'),
  }

  let activeModule = 'overview'
  const switchModule = (mod) => {
    activeModule = mod
    const isLab = mod === 'lab'
    const isRecon = mod === 'reconstruction'
    consoleView.hidden = isLab || isRecon
    labView.hidden = !isLab
    reconView.hidden = !isRecon
    if (isRecon) {
      if (!reconApi) reconApi = mountReconstructionWorkspace(reconView)
      reconApi.show()
    } else if (reconApi) {
      reconApi.hide()
    }
    for (const btn of navButtons) {
      const active = btn.dataset.module === mod
      btn.classList.toggle('active', active)
      btn.setAttribute('aria-selected', String(active))
    }
    if (!isLab) {
      for (const [key, panelEl] of Object.entries(modulePanels)) {
        panelEl.hidden = key !== mod
      }
    } else if (labApi) {
      labApi.rerender()
      if (!labProbed) {
        labProbed = true
        labApi.refresh()
      }
    }
  }

  for (const btn of navButtons) {
    listen(btn, 'click', () => switchModule(btn.dataset.module))
  }
  listen(openLabFromReports, 'click', () => switchModule('lab'))
  listen(toggleNav, 'click', () => {
    appShell.classList.toggle('nav-collapsed')
  })
  listen(toggleDrawer, 'click', () => {
    const collapsed = bottomDrawer.classList.toggle('collapsed')
    toggleDrawer.textContent = collapsed ? 'Expand Drawer' : 'Collapse Drawer'
  })

  labApi = mountEvaluationLab(labView, {
    getNetworkLabel: () => statusController.getState().label,
    isBackendReachable: () => Boolean(statusController.getState().reachable),
    isMock: () => mockMode,
    onDatasetsChecked: (ready, total) => {
      availableDatasets = ready
      totalDatasets = total
      statusController.renderHealth()
      const reachable = Boolean(statusController.getState().reachable)
      healthPill.textContent = `HEALTH: ${reachable ? 'BACKEND READY' : 'OFFLINE-LOCAL'}`
    },
    onInspectResult: (raw) => {
      switchModule('overview')
      if (raw?.removal) {
        const validated = validateRemovalResponse(raw.removal, raw.removed_block_id)
        if (validated.valid) {
          lastRemovalResult = validated
          startPlayback(validated)
          refreshPanel()
          switchModule('structural')
        }
      } else if (raw && (raw.decision || raw.waveform_preview || raw.estimate)) {
        const normalized = normalizeDetectionResponse(raw)
        if (normalized.valid) {
          applyDetectionState(normalized)
          switchModule('detection')
        }
      }
    },
  })

  sourceLabel.textContent = DEMO_SCENE_LABEL
  countTotal.textContent = String(DEMO_BLOCKS.length)
  buildLegend(legend)

  let view
  try {
    view = createScene(viewport)
  } catch (err) {
    if (!(err instanceof WebGLInitError)) throw err
    showFatalError(viewport, err.message)
    for (const element of controlElements) element.disabled = true
    renderBlockPanel(panel, null)
    countVisible.textContent = '0'
    console.error(err)
    return () => {}
  }

  let blocks = createBlockSet(view.scene, DEMO_BLOCKS)
  const sensorLayer = createSensorLayer(view.scene)
  const detectionLayer = createDetectionLayer(view.scene)
  const forceLayer = createForceLayer(view.scene)
  const shoringLayer = createShoringLayer(view.scene)
  const routeLayer = createRouteLayer(view.scene)
  let currentSceneId = 'demo-scene'
  let sceneRevision = 1

  // One entry per Site Mapping layer checkbox. `hasData` asks the layer itself, never a cached flag.
  const layerControls = [
    {
      id: LAYER_IDS.SENSORS,
      checkbox: toggleSensors,
      group: sensorLayer,
      hasData: () => sensorLayer.plottedCount() > 0,
    },
    {
      id: LAYER_IDS.CLOUD,
      checkbox: toggleCloud,
      group: detectionLayer,
      hasData: () => detectionLayer.hasEstimate() || detectionLayer.hasCloud() || detectionLayer.hasEllipsoid(),
    },
    {
      id: LAYER_IDS.FORCES,
      checkbox: toggleForces,
      group: forceLayer,
      hasData: () => forceLayer.plottedCount() > 0,
    },
    {
      id: LAYER_IDS.SHORING,
      checkbox: toggleShoring,
      group: shoringLayer,
      hasData: () => shoringLayer.plottedCount() > 0,
    },
    {
      id: LAYER_IDS.ROUTE,
      checkbox: toggleRoute,
      group: routeLayer,
      hasData: () => routeLayer.hasRoute(),
    },
  ]

  /**
   * Re-derives every layer checkbox from the layers' real data and re-applies the checkbox
   * state to each Three.js group. Called after anything that changes data or the scene.
   */
  const syncLayerControls = () => {
    for (const entry of layerControls) {
      const hasData = entry.hasData()
      const state = layerControlState({ id: entry.id, hasData })
      entry.checkbox.disabled = state.disabled
      const note = layerNotes[entry.id]
      note.textContent = state.note || ''
      note.hidden = !state.note
      entry.group.setVisible(layerGroupVisible({ checked: entry.checkbox.checked }))
    }
    blocks.setVisible(toggleBlocks.checked)
    blocks.setTransparent(toggleTransparent.checked)
    countVisible.textContent = String(blocks.visibleCount())
  }

  // CNN Defect Inspection local preview & backend inference state
  let cnnFile = null
  let cnnPreviewUrl = null
  let cnnFileName = null
  let cnnValidationError = null
  let cnnResult = null
  let cnnInferenceError = null
  let isCnnInferring = false

  const refreshOverview = () => {
    renderOverviewPanel(overviewPanel, {
      detection: detectionState,
      structural: structuralState,
      shoring: shoringState,
      route: routeResult,
      blockCount: blocks.count,
      lastAnalysisAt: lastAnalysisTimestamp,
    })
  }

  const handleRunCnnInference = async () => {
    if (!cnnFile || isCnnInferring) return
    isCnnInferring = true
    cnnInferenceError = null
    refreshCnnPanel()
    try {
      const raw = await postDefectImage(cnnFile)
      cnnResult = normalizeCnnDefectResponse(raw)
    } catch (err) {
      cnnInferenceError = err instanceof Error ? err.message : String(err)
    } finally {
      isCnnInferring = false
      refreshCnnPanel()
    }
  }

  const refreshCnnPanel = () => {
    renderCnnPanel(cnnPanel, {
      selectedBlock: blocks.getSelectedBlock(),
      previewUrl: cnnPreviewUrl,
      fileName: cnnFileName,
      validationError: cnnValidationError,
      cnnResult,
      isInferring: isCnnInferring,
      inferenceError: cnnInferenceError,
      backendReachable: !mockMode && Boolean(statusController.getState().reachable),
      onSelectImage: (file, check) => {
        if (cnnPreviewUrl) URL.revokeObjectURL(cnnPreviewUrl)
        cnnResult = null
        cnnInferenceError = null
        if (!check.valid) {
          cnnFile = null
          cnnPreviewUrl = null
          cnnFileName = null
          cnnValidationError = check.error
        } else {
          cnnFile = file
          cnnPreviewUrl = URL.createObjectURL(file)
          cnnFileName = file.name
          cnnValidationError = null
        }
        refreshCnnPanel()
      },
      onRunInference: handleRunCnnInference,
      onClearImage: () => {
        if (cnnPreviewUrl) URL.revokeObjectURL(cnnPreviewUrl)
        cnnFile = null
        cnnPreviewUrl = null
        cnnFileName = null
        cnnValidationError = null
        cnnResult = null
        cnnInferenceError = null
        refreshCnnPanel()
      },
    })
  }

  let lastAnalysisTimestamp = null
  // Route planning state (bound to sceneRevision, shoring, structural state, entry, and target)
  const routeConfig = {
    selectedEntryId: 'MANUAL',
    manualEntry: [-3.0, -2.0, 1.0],
    targetSourceType: TARGET_SOURCE_TYPES.DETECTED_SOURCE,
    manualTarget: [0.5, -0.5, -1.5],
    minClearanceM: 0.3,
    rescuerCount: 2,
    rescuerWeightKg: 80,
    equipmentWeightKg: 25,
    victimWeightKg: 75,
    stretcherWeightKg: 15,
    useShoring: false,
  }
  let routeResult = null
  let routeBeforeShoring = null
  let routeError = null
  let isRouting = false
  let routeRequestSeq = 0
  let previewRafId = 0
  let previewPlaying = false
  let previewPaused = false
  let previewProgress = 0
  let previewLastTs = 0

  const stopPreview = () => {
    if (previewRafId) {
      cancelAnimationFrame(previewRafId)
      previewRafId = 0
    }
    previewPlaying = false
    previewPaused = false
    previewProgress = 0
    routeLayer.setPreviewProgress(0, false)
  }

  const invalidateRoute = () => {
    stopPreview()
    routeRequestSeq += 1
    routeResult = null
    routeError = null
    routeLayer.clear()
    refreshRoutePanel()
  }

  const startPreview = () => {
    const cand = routeResult?.candidates?.[routeResult.selectedIndex]
    if (!cand || !cand.canRenderPath) return
    stopPreview()
    previewPlaying = true
    previewPaused = false
    previewProgress = 0
    previewLastTs = performance.now()
    const tick = (now) => {
      if (!previewPlaying || previewPaused) return
      const dt = (now - previewLastTs) / 1000
      previewLastTs = now
      previewProgress = Math.min(1, previewProgress + dt * 0.25)
      routeLayer.setPreviewProgress(previewProgress, true)
      if (previewProgress >= 1) {
        previewPlaying = false
        previewRafId = 0
        refreshRoutePanel()
        return
      }
      previewRafId = requestAnimationFrame(tick)
    }
    previewRafId = requestAnimationFrame(tick)
    refreshRoutePanel()
  }

  const handleCalculateRoute = async ({ entry, target }) => {
    const seq = ++routeRequestSeq
    const loadN = Math.round(Number(rescuerMassKg) * GRAVITY_M_S2 * 100) / 100 || 1962
    const bindingKey = computeRouteBindingKey({
      sceneId: currentSceneId,
      sceneRevision,
      entryPos: entry.pos,
      targetPos: target.pos,
      structuralRevision: structuralState ? 1 : 0,
      shoringRevision: shoringState ? 1 : 0,
      rescuerLoadN: loadN,
      minClearanceM: routeConfig.minClearanceM,
    })

    stopPreview()
    isRouting = true
    routeError = null
    refreshRoutePanel()

    const t0 = performance.now()
    try {
      let raw
      if (mockMode) {
        const fix = await loadLocalFixture('/fixtures/route.json')
        if (!fix.available) throw new Error(fix.reason || 'Local fixture /fixtures/route.json is unavailable.')
        raw = fix.data
      } else {
        raw = await postRoute({
          scene_id: currentSceneId,
          entry: entry.pos,
          target: target.pos,
          min_clearance_m: routeConfig.minClearanceM,
          rescuer_load_n: loadN,
          shoring: routeConfig.useShoring && shoringState ? shoringState.props : [],
        })
      }
      if (seq !== routeRequestSeq) return

      const norm = normalizeRouteResponse(raw, {
        bindingKey,
        processingTimeMs: Math.round(performance.now() - t0),
        targetUncertainty: target.uncertainty || null,
      })
      if (!norm.valid) throw new Error(norm.error)
      if (mockMode) norm.provenance = EXECUTION_MODES.FIXTURE_REPLAY

      if (!routeConfig.useShoring) routeBeforeShoring = norm
      routeResult = norm
      routeLayer.setCandidateRoute(norm.candidates[norm.selectedIndex], { entry, target })
    } catch (err) {
      if (seq !== routeRequestSeq) return
      routeResult = null
      routeLayer.clear()
      routeError = err instanceof Error ? err.message : String(err)
    } finally {
      if (seq === routeRequestSeq) {
        isRouting = false
        refreshRoutePanel()
      }
    }
  }

  const refreshRoutePanel = () => {
    const loadN = Math.round(Number(rescuerMassKg) * GRAVITY_M_S2 * 100) / 100 || 1962
    renderRoutePanel(routePanel, {
      entryHoles: [],
      ...routeConfig,
      rescuerLoadN: loadN,
      detectionState,
      routeResult,
      routeBeforeShoring,
      isRouting,
      routeError,
      previewPlaying,
      previewPaused,
      mockMode,
      backendReachable: Boolean(statusController.getState().reachable),
      onConfigChange: (patch) => {
        Object.assign(routeConfig, patch)
        invalidateRoute()
      },
      onCalculateRoute: handleCalculateRoute,
      onSelectAlternative: (idx) => {
        if (!routeResult || !routeResult.candidates[idx]) return
        stopPreview()
        routeResult.selectedIndex = idx
        routeLayer.setCandidateRoute(routeResult.candidates[idx])
        refreshRoutePanel()
      },
      onResetRoute: invalidateRoute,
      onPreviewPlay: startPreview,
      onPreviewTogglePause: () => {
        if (!previewPlaying) return
        previewPaused = !previewPaused
        if (!previewPaused) {
          previewLastTs = performance.now()
          const tick = (now) => {
            if (!previewPlaying || previewPaused) return
            const dt = (now - previewLastTs) / 1000
            previewLastTs = now
            previewProgress = Math.min(1, previewProgress + dt * 0.25)
            routeLayer.setPreviewProgress(previewProgress, true)
            if (previewProgress >= 1) {
              previewPlaying = false
              previewRafId = 0
              refreshRoutePanel()
              return
            }
            previewRafId = requestAnimationFrame(tick)
          }
          previewRafId = requestAnimationFrame(tick)
        }
        refreshRoutePanel()
      },
      onPreviewReset: () => {
        stopPreview()
        refreshRoutePanel()
      },
    })
    syncLayerControls()
  }
  let rescuerMassKg = DEFAULT_RESCUER_MASS_KG
  let structuralState = null
  let shoringState = null
  let structuralError = null
  let isStructuralRunning = false
  let structuralRequestSeq = 0

  const resetStructuralState = () => {
    structuralRequestSeq += 1
    structuralState = null
    shoringState = null
    structuralError = null
    isStructuralRunning = false
    forceLayer.clear()
    shoringLayer.clear()
    refreshStructuralPanel()
  }

  const handleRunStructural = async (loadCheck) => {
    const seq = ++structuralRequestSeq
    const rev = sceneRevision
    isStructuralRunning = true
    structuralError = null
    refreshStructuralPanel()

    try {
      let raw
      if (mockMode) {
        const fix = await loadLocalFixture('/fixtures/structural.json')
        if (!fix.available) throw new Error(fix.reason || 'Local fixture /fixtures/structural.json is unavailable.')
        raw = fix.data
      } else {
        raw = await postStructural({ scene_id: currentSceneId, rescuer_load_n: loadCheck.forceN })
      }
      if (seq !== structuralRequestSeq || rev !== sceneRevision) return
      const norm = normalizeStructuralResponse(raw, {
        sceneId: currentSceneId,
        sceneRevision: rev,
        rescuerLoadN: loadCheck.forceN,
      })
      if (!norm.valid) throw new Error(norm.error)
      if (mockMode) norm.provenance = EXECUTION_MODES.FIXTURE_REPLAY

      structuralState = norm
      shoringState = null
      blocks.applyRisks(norm.riskMap)
      forceLayer.setForces(norm.forces)
      shoringLayer.setProps(norm.props, { simulated: false })
    } catch (err) {
      if (seq !== structuralRequestSeq) return
      structuralError = err instanceof Error ? err.message : String(err)
    } finally {
      if (seq === structuralRequestSeq) {
        isStructuralRunning = false
        refreshStructuralPanel()
        refreshPanel()
      }
    }
  }

  const handleApplyShoring = async (loadCheck) => {
    const seq = ++structuralRequestSeq
    const rev = sceneRevision
    isStructuralRunning = true
    structuralError = null
    refreshStructuralPanel()

    try {
      let raw
      if (mockMode) {
        const fix = await loadLocalFixture('/fixtures/structural.json')
        if (!fix.available) throw new Error(fix.reason || 'Local fixture /fixtures/structural.json is unavailable.')
        raw = fix.data
      } else {
        raw = await postShoring({ scene_id: currentSceneId, rescuer_load_n: loadCheck.forceN })
      }
      if (seq !== structuralRequestSeq || rev !== sceneRevision) return
      const norm = normalizeStructuralResponse(raw, {
        sceneId: currentSceneId,
        sceneRevision: rev,
        rescuerLoadN: loadCheck.forceN,
      })
      if (!norm.valid) throw new Error(norm.error)
      if (mockMode) norm.provenance = EXECUTION_MODES.FIXTURE_REPLAY

      shoringState = norm
      blocks.applyRisks(norm.riskMap)
      forceLayer.setForces(norm.forces)
      shoringLayer.setProps(norm.props, { simulated: true })
      invalidateRoute()
    } catch (err) {
      if (seq !== structuralRequestSeq) return
      structuralError = err instanceof Error ? err.message : String(err)
    } finally {
      if (seq === structuralRequestSeq) {
        isStructuralRunning = false
        refreshStructuralPanel()
        refreshPanel()
      }
    }
  }

  const refreshStructuralPanel = () => {
    renderStructuralPanel(structuralPanel, {
      structural: structuralState,
      shoringResult: shoringState,
      rescuerMassKg,
      isRunning: isStructuralRunning,
      error: structuralError,
      mockMode,
      backendReachable: Boolean(statusController.getState().reachable),
      sceneBlockCount: blocks.count,
      onRescuerMassChange: (val) => {
        rescuerMassKg = val
        shoringState = null
        refreshStructuralPanel()
      },
      onRunStructural: handleRunStructural,
      onApplyShoring: handleApplyShoring,
      onResetStructural: resetStructuralState,
    })
    syncLayerControls()
  }

  // Independent source-detection state (never coupled to structural removal state)
  let detectionState = null
  let detectionError = null
  let isDetecting = false
  let detectionRequestSeq = 0
  let cleanupWaveform = () => {}

  const applyDetectionState = (normalized) => {
    detectionState = normalized
    detectionError = null
    sensorLayer.setSensors(normalized?.sensors || [])
    detectionLayer.setDetection(normalized)
    refreshDetectionPanels()
  }

  const clearDetectionState = () => {
    detectionRequestSeq += 1
    isDetecting = false
    detectionState = null
    detectionError = null
    sensorLayer.clear()
    detectionLayer.clear()
    refreshDetectionPanels()
  }

  const handleRunDetection = async ({ waveformFiles, positionFile, sampleRateHz }) => {
    const seq = ++detectionRequestSeq
    isDetecting = true
    detectionError = null
    sensorLayer.clear()
    detectionLayer.clear()
    refreshDetectionPanels()

    const t0 = performance.now()
    try {
      const fd = new FormData()
      for (const f of waveformFiles) fd.append('waveforms', f)
      if (positionFile) fd.append('positions', positionFile)
      if (sampleRateHz) fd.append('fs', sampleRateHz)

      const raw = await postDetect(fd)
      if (seq !== detectionRequestSeq) return // Prevent stale async response
      const normalized = normalizeDetectionResponse(raw, {
        processingTimeMs: Math.round(performance.now() - t0),
      })
      if (!normalized.valid) throw new Error(normalized.error)
      applyDetectionState(normalized)
    } catch (err) {
      if (seq !== detectionRequestSeq) return
      detectionState = null
      detectionError = err instanceof Error ? err.message : String(err)
    } finally {
      if (seq === detectionRequestSeq) {
        isDetecting = false
        refreshDetectionPanels()
      }
    }
  }

  const handleLoadDetectionFixture = async () => {
    const seq = ++detectionRequestSeq
    isDetecting = true
    detectionError = null
    sensorLayer.clear()
    detectionLayer.clear()
    refreshDetectionPanels()

    try {
      const fixture = await loadLocalFixture('/fixtures/detection.json')
      if (seq !== detectionRequestSeq) return
      if (!fixture.available) {
        const acRes = await fetch('/fixtures/acoustic/knock-positive.json', { cache: 'no-store' })
        if (!acRes.ok) throw new Error(fixture.reason || 'Local detection fixture is unavailable.')
        const acInput = await acRes.json()
        const raw = await localizeAcoustic(acInput)
        if (seq !== detectionRequestSeq) return
        const acNorm = normalizeAcousticLocalizationResponse(raw)
        if (!acNorm.valid) throw new Error(acNorm.error)
        const sensors = (acInput.sensor_positions || []).map((p, idx) => ({
          id: `S${idx + 1}`,
          pos: p,
          status: 'ACTIVE',
          position_validated: true,
        }))
        const channels = (acInput.samples || []).map((s, idx) => ({
          sensor_id: `S${idx + 1}`,
          fs_hz: acInput.fs,
          samples: s,
        }))
        applyDetectionState({
          ...acNorm,
          decisionInfo: {
            decision: acNorm.decision,
            title: acNorm.decision,
            severity: acNorm.decision === 'SURVIVOR CANDIDATE' ? 'warning' : 'neutral',
            note: acNorm.claim || acNorm.reason,
          },
          sensors,
          channels,
          provenance: EXECUTION_MODES.LIVE_COMPUTATION,
          metrics: { processingTimeMs: null },
        })
        return
      }
      const normalized = normalizeDetectionResponse(fixture.data)
      if (!normalized.valid) throw new Error(normalized.error)
      normalized.provenance = EXECUTION_MODES.FIXTURE_REPLAY
      applyDetectionState(normalized)
    } catch (err) {
      if (seq !== detectionRequestSeq) return
      detectionState = null
      detectionError = err instanceof Error ? err.message : String(err)
    } finally {
      if (seq === detectionRequestSeq) {
        isDetecting = false
        refreshDetectionPanels()
      }
    }
  }

  const refreshDetectionPanels = () => {
    cleanupWaveform()
    renderDetectionPanel(detectionPanel, {
      detection: detectionState,
      isDetecting,
      error: detectionError,
      mockMode,
      backendReachable: Boolean(statusController.getState().reachable),
      onRunDetection: handleRunDetection,
      onLoadFixture: handleLoadDetectionFixture,
      onClearDetection: clearDetectionState,
    })
    cleanupWaveform = renderWaveformPanel(waveformPanel, detectionState)
    syncLayerControls()
  }

  let isSimulating = false
  let activeAnimator = null
  let lastRemovalResult = null
  let lastRemovalError = null

  const stopAnimator = () => {
    if (activeAnimator) {
      activeAnimator.cancel()
      activeAnimator = null
    }
  }

  const startPlayback = (validated) => {
    stopAnimator()
    blocks.resetAll()
    activeAnimator = createRemovalAnimator({
      frames: validated.frames,
      onFade: (opacity) => {
        blocks.setBlockOpacity(validated.removedBlockId, opacity)
        countVisible.textContent = String(blocks.visibleCount())
      },
      onFrame: (poses) => {
        blocks.applyPoses(poses)
      },
      onComplete: () => {
        blocks.applyRisks(validated.updatedRisks)
        activeAnimator = null
        refreshPanel()
      },
    })
    activeAnimator.start()
  }

  const handleResetScene = () => {
    stopAnimator()
    blocks.resetAll()
    lastRemovalResult = null
    lastRemovalError = null
    refreshPanel()
  }

  const handleSimulateRemoval = async (block) => {
    if (!block || isSimulating) return
    isSimulating = true
    lastRemovalError = null
    refreshPanel()

    try {
      let rawPayload
      if (mockMode) {
        const fixture = await loadLocalFixture('/fixtures/removal.json')
        if (!fixture.available) {
          throw new Error(fixture.reason || 'Local fixture /fixtures/removal.json is unavailable.')
        }
        rawPayload = fixture.data
      } else {
        if (!statusController.getState().reachable) {
          throw new Error('Backend unavailable — start local FastAPI server or use ?mock=1.')
        }
        rawPayload = await postRemove({ scene_id: currentSceneId, block_id: block.id })
      }

      const validated = validateRemovalResponse(rawPayload, block.id)
      if (!validated.valid) {
        throw new Error(validated.error || 'Invalid removal response.')
      }

      if (mockMode) validated.provenance = EXECUTION_MODES.FIXTURE_REPLAY
      lastRemovalResult = validated
      startPlayback(validated)
    } catch (err) {
      lastRemovalError = err instanceof Error ? err.message : String(err)
    } finally {
      isSimulating = false
      refreshPanel()
    }
  }

  const refreshPanel = () => {
    const backendReachable = Boolean(statusController.getState().reachable)
    const canSimulate = mockMode || backendReachable
    const simulateDisabledReason = canSimulate
      ? null
      : 'Backend unavailable — start local FastAPI server to run removal simulation.'

    renderBlockPanel(panel, blocks.getSelectedBlock(), {
      canSimulate,
      simulateDisabledReason,
      isSimulating,
      isPlaying: Boolean(activeAnimator?.isRunning()),
      isPaused: Boolean(activeAnimator?.isPaused()),
      removalResult: lastRemovalResult,
      removalError: lastRemovalError,
      onSimulateRemoval: handleSimulateRemoval,
      onReplay: () => {
        if (lastRemovalResult && !isSimulating) {
          startPlayback(lastRemovalResult)
          refreshPanel()
        }
      },
      onTogglePause: () => {
        if (!activeAnimator) return
        if (activeAnimator.isPaused()) activeAnimator.resume()
        else activeAnimator.pause()
        refreshPanel()
      },
      onResetScene: handleResetScene,
    })

    const sel = blocks.getSelectedBlock()
    renderBlockInspection(overviewBlockPanel, sel)
    drawerBlockSummary.textContent = sel
      ? `${sel.id} (${sel.risk ?? sel.demoRisk ?? 'UNKNOWN'}) · pos [${sel.pos.map((n) => n.toFixed(2)).join(', ')}]`
      : 'No block selected.'
    refreshOverview()
    refreshCnnPanel()
    syncLayerControls()
  }

  // Selection: a left press and release counts as a click only if the pointer barely moved.
  // Orbit and pan drags therefore never select a block.
  let pressX = 0
  let pressY = 0
  let pressButton = -1
  listen(view.canvas, 'pointerdown', (event) => {
    pressX = event.clientX
    pressY = event.clientY
    pressButton = event.button
  })
  listen(view.canvas, 'pointerup', (event) => {
    const leftPress = pressButton === 0
    pressButton = -1
    if (!leftPress || event.button !== 0) return
    if (Math.hypot(event.clientX - pressX, event.clientY - pressY) > CLICK_TOLERANCE_PX) return

    const id = blocks.pick(ndcFromEvent(event, view.canvas), view.camera)
    blocks.select(id)
    console.log(id ? `[SUB-SURFACE] selected block: ${id}` : '[SUB-SURFACE] selection cleared')
    refreshPanel()
  })

  // Every layer checkbox goes through the same sync, so the group, the checkbox and the counts agree.
  listen(toggleBlocks, 'change', () => refreshPanel())
  listen(toggleTransparent, 'change', () => syncLayerControls())
  for (const entry of layerControls) {
    listen(entry.checkbox, 'change', () => syncLayerControls())
  }
  listen(resetButton, 'click', () => {
    view.resetCamera()
  })
  listen(camTop, 'click', () => view.setCameraView('top'))
  listen(camFront, 'click', () => view.setCameraView('front'))
  listen(camSide, 'click', () => view.setCameraView('side'))
  listen(camFullscreen, 'click', () => {
    if (!document.fullscreenElement) {
      viewportWrap.requestFullscreen?.().catch(() => {})
    } else {
      document.exitFullscreen?.().catch(() => {})
    }
  })
  // The button label must follow the real state, including Esc and browser-driven exits.
  const syncFullscreenLabel = () => {
    camFullscreen.textContent = document.fullscreenElement ? 'Exit fullscreen' : 'Fullscreen'
  }
  listen(document, 'fullscreenchange', syncFullscreenLabel)
  syncFullscreenLabel()

  refreshPanel()
  refreshStructuralPanel()
  refreshRoutePanel()
  refreshDetectionPanels()
  refreshOverview()
  refreshCnnPanel()

  let frameId = 0
  const frame = () => {
    frameId = requestAnimationFrame(frame)
    view.controls.update()
    view.renderer.render(view.scene, view.camera)
  }
  frameId = requestAnimationFrame(frame)

  return () => {
    if (cnnPreviewUrl) URL.revokeObjectURL(cnnPreviewUrl)
    stopPreview()
    cleanupWaveform()
    stopAnimator()
    statusController.dispose()
    cancelAnimationFrame(frameId)
    for (const cleanup of cleanups) cleanup()
    routeLayer.dispose()
    forceLayer.dispose()
    shoringLayer.dispose()
    sensorLayer.dispose()
    detectionLayer.dispose()
    blocks.dispose()
    view.dispose()
  }
}

const stopApp = startApp()
if (import.meta.hot) {
  import.meta.hot.dispose(stopApp)
}
