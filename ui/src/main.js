import './style.css'
import { createScene, WebGLInitError } from './scene3d.js'
import { createBlockSet, ndcFromEvent, RISK_COLOURS } from './blocks.js'
import { DEMO_BLOCKS, DEMO_SCENE_LABEL } from './demo-scene.js'
import { renderBlockPanel } from './panels/block.js'
import {
  EXECUTION_MODES,
  INPUT_PROVENANCE,
  generateScene,
  getScene,
  importScene,
  getScenes,
  isMockMode,
  loadLocalFixture,
  postDefectImage,
  postDetect,
  postExtractVoids,
  postKeystones,
  postRemove,
  postRoute,
  postShoring,
  postStructural,
} from './api.js'
import {
  backendTargetSource,
  entryHolesFromVoids,
  riskCounts,
  riskMapFromKeystones,
  sceneFromPayload,
  syntheticTargetFromVoids,
  suggestEntryAndTarget,
} from './scene-source.js'
import { DEMO_SCENE_ID, renderScenePanel } from './panels/scene.js'
import { mountEvaluationLab } from './lab/view.js'
import { createStatusController } from './panels/status.js'
import { createRemovalAnimator, validateRemovalResponse } from './removal.js'
import { normalizeDetectionResponse } from './detection.js'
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
  validateRouteTarget,
} from './routing.js'
import { createRouteLayer } from './route3d.js'
import { createVoidsLayer } from './voids3d.js'
import { renderScenarioPanel } from './panels/scenario.js'
import { buildScenarioExplanation, initialSteps, summarizeDefects, COLLAPSE_PATTERNS } from './scenario.js'
import { renderRoutePanel } from './panels/route.js'
import { renderOverviewPanel } from './panels/overview.js'
import { renderCnnPanel } from './panels/cnn.js'
import { normalizeCnnDefectResponse } from './cnn.js'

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

function buildLegend(list, blockList) {
  list.replaceChildren()
  const counts = riskCounts(blockList)
  for (const [risk, hex] of Object.entries(RISK_COLOURS)) {
    const count = counts[risk] ?? 0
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
  const netcheckBadge = requireElement('netcheck-badge')
  const modeBadge = requireElement('mode-badge')
  const healthPill = requireElement('health-pill')
  // Written from the current reachability every time it changes, and after the lab's fixture
  // probe; never left at the value of whichever check happened to finish first.
  const updateHealthPill = () => {
    const reachable = Boolean(statusController?.getState?.()?.reachable)
    healthPill.textContent = `HEALTH: ${reachable ? 'BACKEND READY' : 'OFFLINE-LOCAL'}`
  }
  const healthPanel = requireElement('health-panel')
  const openLabFromReports = requireElement('open-lab-from-reports')
  const squadRoomInput = requireElement('squad-room')
  const squadPassphraseInput = requireElement('squad-passphrase')
  const generateSquadRoomButton = requireElement('generate-squad-room')
  const joinSquadButton = requireElement('join-squad-sync')
  const leaveSquadButton = requireElement('leave-squad-sync')
  const squadSyncStatus = requireElement('squad-sync-status')
  const controlElements = [toggleBlocks, toggleTransparent, toggleSensors, toggleCloud, toggleForces, toggleShoring, toggleRoute, resetButton, camTop, camFront, camSide]

  const mockMode = isMockMode()
  const defaultExecMode = mockMode ? EXECUTION_MODES.FIXTURE_REPLAY : EXECUTION_MODES.NOT_EXECUTED
  modeBadge.textContent = `${defaultExecMode} · ${INPUT_PROVENANCE.SYNTHETIC_BENCH}`

  let availableDatasets = 0
  let totalDatasets = 6
  let labApi = null

  // Bound once the 3D view exists (stays null if WebGL initialisation fails).
  const sceneHooks = { refreshList: null, refreshAll: null }
  // Declared before assignment: createStatusController runs its first check synchronously and calls
  // getContext, which reads statusController (optional chaining cannot guard a const in its TDZ).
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
    // Re-enable backend-dependent controls (scene source) once the local backend answers.
    onReachabilityChange: () => {
      updateHealthPill()
      if (sceneHooks.refreshList) sceneHooks.refreshList()
      // Every backend-dependent panel was rendered before the first health check answered;
      // redraw them so their "backend unavailable" state follows the real reachability.
      if (sceneHooks.refreshAll) sceneHooks.refreshAll()
    },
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
    consoleView.hidden = isLab
    labView.hidden = !isLab
    if (mod === 'mapping' && sceneHooks.refreshList) sceneHooks.refreshList()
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
    }
  }

  for (const btn of navButtons) {
    btn.addEventListener('click', () => switchModule(btn.dataset.module))
  }
  openLabFromReports.addEventListener('click', () => switchModule('lab'))
  toggleNav.addEventListener('click', () => {
    appShell.classList.toggle('nav-collapsed')
  })
  toggleDrawer.addEventListener('click', () => {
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
      updateHealthPill()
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
  buildLegend(legend, DEMO_BLOCKS)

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
  const voidsLayer = createVoidsLayer(view.scene)
  let currentSceneId = DEMO_SCENE_ID
  let sceneRevision = 1
  // Scene source state (Site Mapping module)
  const scenePanel = requireElement('scene-panel')
  let currentBlockData = DEMO_BLOCKS
  let currentSceneLabel = DEMO_SCENE_LABEL
  let sceneList = []
  let sceneBusy = null
  let sceneError = null
  let sceneNotice = null
  let sceneVoids = null
  let sceneKeystones = null
  let sceneImportInfo = null
  let routeEntryHoles = []
  let squadSync = null
  let pendingRemoteRemovals = []
  const cleanups = []
  const listen = (target, type, handler) => {
    target.addEventListener(type, handler)
    cleanups.push(() => target.removeEventListener(type, handler))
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
  let routeMarkers = null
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
          target_source: backendTargetSource(target.sourceType),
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
      const targetLabel = { MANUAL_SYNTHETIC: 'TARGET (synthetic)', BACKEND_TARGET: 'TARGET (manual)', DETECTED_SOURCE: 'TARGET (Part A candidate)' }[target.sourceType] || 'TARGET'
      routeMarkers = { entry, target: { ...target, label: targetLabel }, clearanceM: routeConfig.minClearanceM }
      routeLayer.setCandidateRoute(norm.candidates[norm.selectedIndex], routeMarkers)
      if (norm.candidates[norm.selectedIndex]?.canRenderPath) view.frameRoute?.(norm.candidates[norm.selectedIndex].path)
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
      entryHoles: routeEntryHoles,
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
        routeLayer.setCandidateRoute(routeResult.candidates[idx], routeMarkers || {})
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
        throw new Error(fixture.reason || 'Local fixture /fixtures/detection.json is unavailable.')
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

  const applyRemoteRemoval = (event) => {
    if (event.sceneId !== currentSceneId) {
      pendingRemoteRemovals.push(event)
      squadSyncStatus.textContent = `Shared removal is for scene ${event.sceneId}; load that scene to apply it.`
      return
    }
    if (!currentBlockData.some((block) => block.id === event.blockId)) {
      squadSyncStatus.textContent = `Shared removal references unknown block ${event.blockId} in this scene.`
      return
    }
    const validated = validateRemovalResponse(event.payload, event.blockId)
    if (!validated.valid) {
      squadSyncStatus.textContent = `Shared removal was rejected: ${validated.error}`
      return
    }
    lastRemovalResult = validated
    lastRemovalError = null
    startPlayback(validated)
    refreshPanel()
    squadSyncStatus.textContent = `Applied shared removal of ${event.blockId}.`
  }

  const applyPendingRemoteRemoval = () => {
    const matching = pendingRemoteRemovals.filter((event) => event.sceneId === currentSceneId)
    pendingRemoteRemovals = pendingRemoteRemovals.filter((event) => event.sceneId !== currentSceneId)
    if (matching.length) applyRemoteRemoval(matching[matching.length - 1])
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
      if (squadSync) {
        try {
          squadSync.publishRemoval({ sceneId: currentSceneId, blockId: block.id, payload: rawPayload })
        } catch (syncError) {
          squadSyncStatus.textContent = `Local removal completed, but could not share it: ${syncError instanceof Error ? syncError.message : String(syncError)}`
        }
      }
      startPlayback(validated)
    } catch (err) {
      lastRemovalError = err instanceof Error ? err.message : String(err)
    } finally {
      isSimulating = false
      refreshPanel()
    }
  }

  const leaveSquadRoom = async () => {
    const active = squadSync
    squadSync = null
    if (active) await active.destroy()
    squadRoomInput.disabled = false
    squadPassphraseInput.disabled = false
    joinSquadButton.disabled = false
    leaveSquadButton.disabled = true
    squadSyncStatus.textContent = 'LAN sync is disconnected.'
  }

  listen(joinSquadButton, 'click', async () => {
    if (squadSync) return
    joinSquadButton.disabled = true
    squadSyncStatus.textContent = 'Opening local room…'
    try {
      const { createSquadSync } = await import('./sync.js')
      squadSync = await createSquadSync({
        room: squadRoomInput.value.trim(),
        passphrase: squadPassphraseInput.value,
        signalingUrl: import.meta.env.VITE_LAN_SIGNALING_URL,
        onRemoval: applyRemoteRemoval,
        onStatus: ({ message }) => {
          squadSyncStatus.textContent = message
        },
      })
      squadRoomInput.disabled = true
      squadPassphraseInput.disabled = true
      squadPassphraseInput.value = ''
      leaveSquadButton.disabled = false
    } catch (error) {
      squadSync = null
      squadSyncStatus.textContent = error instanceof Error ? error.message : String(error)
      joinSquadButton.disabled = false
    }
  })

  listen(generateSquadRoomButton, 'click', () => {
    const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16))
    squadRoomInput.value = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  })

  listen(leaveSquadButton, 'click', () => {
    leaveSquadRoom().catch((error) => {
      squadSyncStatus.textContent = `Could not close LAN sync cleanly: ${error instanceof Error ? error.message : String(error)}`
    })
  })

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
      drawerBlockSummary.textContent = sel
        ? `${sel.id} (${sel.risk ?? sel.demoRisk ?? 'UNKNOWN'}) · pos [${sel.pos.map((n) => n.toFixed(2)).join(', ')}]`
        : 'No block selected.'
      countVisible.textContent = String(blocks.visibleCount())
      refreshOverview()
      refreshCnnPanel()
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

  listen(toggleBlocks, 'change', () => {
    blocks.setVisible(toggleBlocks.checked)
    refreshPanel()
  })
  listen(toggleTransparent, 'change', () => {
    blocks.setTransparent(toggleTransparent.checked)
  })
  listen(toggleSensors, 'change', () => {
    sensorLayer.setVisible(toggleSensors.checked)
  })
  listen(toggleCloud, 'change', () => {
    detectionLayer.setVisible(toggleCloud.checked)
  })
  listen(toggleForces, 'change', () => {
    forceLayer.setVisible(toggleForces.checked)
  })
  listen(toggleShoring, 'change', () => {
    shoringLayer.setVisible(toggleShoring.checked)
  })
  listen(toggleRoute, 'change', () => {
    routeLayer.setVisible(toggleRoute.checked)
  })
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

  // ---------------- Scene source (backend scenes, keystones, voids) ----------------
  const refreshScenePanel = () => {
    renderScenePanel(scenePanel, {
      backendReachable: Boolean(statusController.getState().reachable),
      mockMode,
      scenes: sceneList,
      currentSceneId,
      sceneLabel: currentSceneLabel,
      blocks: currentBlockData,
      busy: sceneBusy,
      error: sceneError,
      notice: sceneNotice,
      voids: sceneVoids,
      keystones: sceneKeystones,
      onSelectScene: handleSelectScene,
      onGenerate: handleGenerateScene,
      onKeystones: handleKeystones,
      onExtractVoids: handleExtractVoids,
      onImport: handleImportScene,
      importInfo: sceneImportInfo,
    })
  }

  const refreshSceneList = async () => {
    if (mockMode || !statusController.getState().reachable) {
      refreshScenePanel()
      return
    }
    try {
      const res = await getScenes()
      sceneList = Array.isArray(res?.scenes) ? res.scenes : []
    } catch (err) {
      sceneError = `Could not list scenes: ${err instanceof Error ? err.message : String(err)}`
    }
    refreshScenePanel()
  }
  sceneHooks.refreshList = refreshSceneList

  // Replace every scene-bound result: a new scene invalidates removal, structural, shoring and route.
  const frameBlocks = (blockData) => {
    if (!view?.frameBounds || !blockData?.length) return
    const min = [Infinity, Infinity, Infinity]
    const max = [-Infinity, -Infinity, -Infinity]
    for (const b of blockData) {
      const r = Math.hypot(...b.dims) / 2 // bounding sphere of a rotated box
      for (let i = 0; i < 3; i++) {
        min[i] = Math.min(min[i], b.pos[i] - r)
        max[i] = Math.max(max[i], b.pos[i] + r)
      }
    }
    min[2] = Math.max(0, min[2])
    view.frameBounds(min, max)
  }

  const replaceScene = ({ sceneId, blockData, label }) => {
    stopAnimator()
    blocks.dispose()
    blocks = createBlockSet(view.scene, blockData)
    blocks.setVisible(toggleBlocks.checked)
    blocks.setTransparent(toggleTransparent.checked)
    currentSceneId = sceneId
    currentBlockData = blockData
    currentSceneLabel = label
    sceneRevision += 1
    sceneVoids = null
    voidsLayer.clear()
    sceneKeystones = null
    sceneImportInfo = null
    routeEntryHoles = []
    lastRemovalResult = null
    lastRemovalError = null
    resetStructuralState()
    invalidateRoute()
    sourceLabel.textContent = label
    countTotal.textContent = String(blockData.length)
    buildLegend(legend, blockData)
    frameBlocks(blockData)
    refreshPanel()
    applyPendingRemoteRemoval()
  }

  const applySceneRisks = (riskMap) => {
    currentBlockData = currentBlockData.map((b) => (riskMap[b.id] ? { ...b, risk: riskMap[b.id] } : b))
    blocks.applyRisks(new Map(Object.entries(riskMap))) // blocks.applyRisks expects a Map
    buildLegend(legend, currentBlockData)
  }

  const runSceneTask = async (kind, task) => {
    if (sceneBusy) return
    sceneBusy = kind
    sceneError = null
    sceneNotice = null
    refreshScenePanel()
    try {
      await task()
    } catch (err) {
      sceneError = err instanceof Error ? err.message : String(err)
    } finally {
      sceneBusy = null
      refreshScenePanel()
    }
  }

  const loadScenePayload = (payload) => {
    const parsed = sceneFromPayload(payload)
    if (!parsed.valid) throw new Error(parsed.error)
    replaceScene({ sceneId: parsed.sceneId, blockData: parsed.blocks, label: parsed.label })
    if (parsed.warnings.length) sceneNotice = parsed.warnings.join(' ')
  }

  const handleSelectScene = (sceneId) =>
    runSceneTask('load', async () => {
      if (sceneId === DEMO_SCENE_ID) {
        replaceScene({ sceneId: DEMO_SCENE_ID, blockData: DEMO_BLOCKS, label: DEMO_SCENE_LABEL })
        return
      }
      loadScenePayload(await getScene(sceneId))
    })

  const handleGenerateScene = ({ type, seed }) =>
    runSceneTask('generate', async () => {
      loadScenePayload(await generateScene({ type, seed }))
      const res = await getScenes().catch(() => null)
      if (Array.isArray(res?.scenes)) sceneList = res.scenes
      sceneNotice = sceneNotice || `Generated and settled ${currentSceneId}. Run keystone analysis next.`
    })

  const handleImportScene = (file, opts) =>
    runSceneTask('import', async () => {
      const payload = await importScene(file, opts)
      loadScenePayload(payload)
      sceneImportInfo = payload.import || null
      const res = await getScenes().catch(() => null)
      if (Array.isArray(res?.scenes)) sceneList = res.scenes
      sceneNotice = sceneNotice || `Imported and settled ${currentSceneId}. Run keystone analysis next.`
    })

  const handleKeystones = () =>
    runSceneTask('keystones', async () => {
      const rev = sceneRevision
      const report = await postKeystones(currentSceneId)
      if (rev !== sceneRevision) return
      sceneKeystones = report
      applySceneRisks(riskMapFromKeystones(report))
      const c = report?.counts || {}
      sceneNotice = `Removal test: ${c.KEYSTONE ?? 0} keystone, ${c.INCONCLUSIVE ?? 0} inconclusive, ${c.SAFE_UNDER_TEST ?? 0} safe under test.`
      refreshPanel()
    })

  const handleExtractVoids = () =>
    runSceneTask('voids', async () => {
      const rev = sceneRevision
      const voids = await postExtractVoids(currentSceneId, { voxel: 0.1, observation: 'simulated_scan' })
      if (rev !== sceneRevision) return
      sceneVoids = voids
      voidsLayer.setVoids(voids)
      routeEntryHoles = entryHolesFromVoids(voids)
      // Prefer an opening a rescuer can actually enter, with the synthetic target in the same cavity.
      const suggestion = suggestEntryAndTarget(voids)
      if (suggestion) routeConfig.selectedEntryId = suggestion.entryId
      else if (routeEntryHoles.length) routeConfig.selectedEntryId = routeEntryHoles[0].id
      const target = suggestion ? suggestion.target : syntheticTargetFromVoids(voids)
      if (target && !detectionState) {
        routeConfig.targetSourceType = TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC
        routeConfig.manualTarget = target
      }
      sceneNotice = `${(voids.cavities || []).length} cavities, ${routeEntryHoles.length} openings available as route entries.`
      invalidateRoute()
    })

  // ---------------- collapse scenario walkthrough (Mission Overview) ----------------
  const scenarioPanel = requireElement('scenario-panel')
  const scenario = { photoFile: null, photoUrl: null, photoName: null, pattern: 'v_shape', seed: 42,
    steps: initialSteps(), sections: [], running: false, error: null }

  const refreshScenarioPanel = () => {
    renderScenarioPanel(scenarioPanel, scenario, {
      backendReachable: !mockMode && Boolean(statusController.getState().reachable),
      onPhoto: (f) => {
        if (scenario.photoUrl) URL.revokeObjectURL(scenario.photoUrl)
        scenario.photoFile = f
        scenario.photoUrl = URL.createObjectURL(f)
        scenario.photoName = f.name
        refreshScenarioPanel()
      },
      onPattern: (k) => { scenario.pattern = k; refreshScenarioPanel() },
      onSeed: (n) => { scenario.seed = Number.isInteger(n) && n >= 0 ? n : 42; refreshScenarioPanel() },
      onRun: handleRunScenario,
    })
  }

  const setStep = (key, status, detail = '') => {
    const s = scenario.steps.find((x) => x.key === key)
    if (s) Object.assign(s, { status, detail })
    refreshScenarioPanel()
  }

  const handleRunScenario = async () => {
    if (scenario.running) return
    Object.assign(scenario, { running: true, error: null, sections: [], steps: initialSteps() })
    refreshScenarioPanel()
    let defects = null
    let suggestion = null
    const fail = (key, msg) => { setStep(key, 'failed', msg); scenario.error = msg; throw new Error(msg) }
    try {
      // 1. photo -> defect CNN (visible-surface observation only)
      if (scenario.photoFile) {
        setStep('photo', 'running')
        try {
          defects = await postDefectImage(scenario.photoFile)
          setStep('photo', 'done', summarizeDefects(defects))
        } catch (err) {
          setStep('photo', 'failed', `CNN unavailable: ${err instanceof Error ? err.message : String(err)} (scenario continues)`)
        }
      } else {
        setStep('photo', 'skipped', 'No photo supplied')
      }
      // 2. 3D stand-in model
      setStep('model', 'running')
      await handleGenerateScene({ type: scenario.pattern, seed: scenario.seed })
      if (sceneError) fail('model', sceneError)
      setStep('model', 'done', `${COLLAPSE_PATTERNS[scenario.pattern].short}: ${currentBlockData.length} blocks, settled (${currentSceneId})`)
      // 3. keystones
      setStep('keystones', 'running', 'removing each block in simulation…')
      await handleKeystones()
      if (sceneError) fail('keystones', sceneError)
      const kc = sceneKeystones?.counts || {}
      setStep('keystones', 'done', `${kc.KEYSTONE ?? 0} keystone (RED), ${kc.SAFE_UNDER_TEST ?? 0} safe under test (GREEN), ${kc.INCONCLUSIVE ?? 0} inconclusive`)
      // 4. voids
      setStep('voids', 'running')
      await handleExtractVoids()
      if (sceneError) fail('voids', sceneError)
      suggestion = suggestEntryAndTarget(sceneVoids)
      setStep('voids', 'done', `${sceneVoids?.cavities?.length ?? 0} cavities, ${sceneVoids?.openings?.length ?? 0} openings`)
      // 5. route
      setStep('route', 'running')
      if (!suggestion) fail('route', 'No opening is wide enough to enter at the 0.3 m rescuer radius; no route can be planned.')
      const entry = routeEntryHoles.find((h) => h.id === suggestion.entryId)
      routeConfig.selectedEntryId = suggestion.entryId
      routeConfig.targetSourceType = TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC
      routeConfig.manualTarget = suggestion.target
      const tgt = validateRouteTarget({ sourceType: TARGET_SOURCE_TYPES.MANUAL_SYNTHETIC, manualPos: suggestion.target })
      await handleCalculateRoute({ entry: { id: entry.id, pos: entry.pos }, target: tgt.target })
      if (routeError || !routeResult) fail('route', routeError || 'Route planner returned no result.')
      const c = routeResult.candidates[routeResult.selectedIndex]
      setStep('route', 'done', `${c.status === 'CANDIDATE' || c.canRenderPath ? 'candidate route' : c.status}: ${c.lengthM?.toFixed(2)} m, min clearance ${c.minClearanceM?.toFixed(2)} m, ${c.collisions ?? 0} collisions`)
    } catch (err) {
      if (!scenario.error) scenario.error = err instanceof Error ? err.message : String(err)
    } finally {
      scenario.sections = buildScenarioExplanation({
        pattern: scenario.pattern, photoName: scenario.photoName, defects, blocks: currentBlockData.length,
        keystones: sceneKeystones, voids: sceneVoids, suggestion, route: routeResult,
      })
      scenario.running = false
      refreshScenarioPanel()
      refreshOverview()
    }
  }

  const refreshAllPanels = () => {
    refreshScenarioPanel()
    refreshPanel()
    refreshStructuralPanel()
    refreshRoutePanel()
    refreshDetectionPanels()
    refreshOverview()
    refreshCnnPanel()
    refreshScenePanel()
  }
  sceneHooks.refreshAll = refreshAllPanels
  refreshAllPanels()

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
    if (squadSync) {
      squadSync.destroy().catch((error) => console.error('Could not close LAN sync cleanly:', error))
      squadSync = null
    }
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
