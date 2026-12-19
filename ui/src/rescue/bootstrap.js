// Chooses the visible interface: Rescue Mode (default) or Advanced Mode (the existing technical console).
// Exactly one is visible at a time. Switching to Advanced fires a resize so the console re-measures its canvases.
import { mountRescueMode } from './rescue-view.js'

const shell = document.getElementById('app-shell')
const rescueRoot = document.getElementById('rescue-view')
const switchBtn = document.getElementById('mode-switch')

const MODE = Object.freeze({ RESCUE: 'rescue', ADVANCED: 'advanced' })
let mode = MODE.RESCUE

function setMode(next) {
  mode = next
  const rescue = next === MODE.RESCUE
  rescueRoot.hidden = !rescue
  shell.hidden = rescue
  document.body.dataset.mode = next
  switchBtn.textContent = rescue ? 'Advanced Mode' : 'Rescue Mode'
  switchBtn.setAttribute('aria-pressed', String(!rescue))
  switchBtn.title = rescue ? 'Open the technical console (GCC-PHAT, solvers, CSV, voxel settings)' : 'Return to the guided Rescue Mode'
  if (rescue) rescueApi.show()
  else rescueApi.hide()
  window.dispatchEvent(new Event('resize'))
}

// Opens an existing Advanced module (for example routing, structural, shoring, detection) without re-creating it.
function openAdvanced(module) {
  setMode(MODE.ADVANCED)
  document.querySelector(`.nav-item[data-module="${module}"]`)?.click()
}

const rescueApi = mountRescueMode(rescueRoot, { openAdvanced })
switchBtn.addEventListener('click', () => setMode(mode === MODE.RESCUE ? MODE.ADVANCED : MODE.RESCUE))
setMode(MODE.RESCUE)

export { MODE, setMode }
