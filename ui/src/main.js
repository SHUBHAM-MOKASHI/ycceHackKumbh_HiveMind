import './style.css'
import { createScene, WebGLInitError } from './scene3d.js'
import { createBlockSet, ndcFromEvent, RISK_COLOURS } from './blocks.js'
import { DEMO_BLOCKS, DEMO_SCENE_LABEL } from './demo-scene.js'
import { renderBlockPanel } from './panels/block.js'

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

function buildLegend(list) {
  for (const [risk, hex] of Object.entries(RISK_COLOURS)) {
    const count = DEMO_BLOCKS.filter((block) => block.demoRisk === risk).length
    const item = document.createElement('li')
    const swatch = document.createElement('span')
    swatch.className = 'swatch'
    swatch.style.background = hex
    const label = document.createElement('span')
    label.textContent = risk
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
  const resetButton = requireElement('reset-camera')
  const controlElements = [toggleBlocks, toggleTransparent, resetButton]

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

  const blocks = createBlockSet(view.scene, DEMO_BLOCKS)
  const cleanups = []
  const listen = (target, type, handler) => {
    target.addEventListener(type, handler)
    cleanups.push(() => target.removeEventListener(type, handler))
  }

  const refreshPanel = () => {
    renderBlockPanel(panel, blocks.getSelectedBlock())
    countVisible.textContent = String(blocks.visibleCount())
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
  listen(resetButton, 'click', () => {
    view.resetCamera()
  })

  refreshPanel()

  let frameId = 0
  const frame = () => {
    frameId = requestAnimationFrame(frame)
    view.controls.update()
    view.renderer.render(view.scene, view.camera)
  }
  frameId = requestAnimationFrame(frame)

  return () => {
    cancelAnimationFrame(frameId)
    for (const cleanup of cleanups) cleanup()
    blocks.dispose()
    view.dispose()
  }
}

const stopApp = startApp()
if (import.meta.hot) {
  import.meta.hot.dispose(stopApp)
}
