// Client adapter for the Rapier-backed scientific endpoints. Responses are checked for shape, so a malformed
// payload is refused rather than displayed.
import { postScientific, SCIENTIFIC_ENDPOINTS } from './api.js'

const BASE = '/api/reconstruction/scientific'

function requireKeys(obj, keys, what) {
  for (const k of keys) {
    if (!(k in obj)) throw new Error(`${what} response is missing ${k}.`)
  }
  return obj
}

export async function runRemoval({ scene, blockId, revision, physics = {} }) {
  const body = { scene, block_id: blockId, expected_revision: revision, physics }
  const res = await postScientific(`${BASE}/removal`, body)
  requireKeys(res, ['status', 'classification', 'scene_revision'], 'Removal')
  if (res.status === 'OK') {
    requireKeys(res, ['frames', 'per_object_displacement_m', 'per_object_rotation_rad', 'affected_object_ids',
      'engine_version', 'simulation_duration_ms', 'initial_positions', 'final_poses'], 'Removal')
    if (!Array.isArray(res.frames) || res.frames.length < 2) throw new Error('Removal returned no playable frames.')
  }
  return res
}

export async function runReassess({ scene, blockId, revision, bounds, start, target, radius, defaultState, maxRoutes }) {
  const body = {
    scene,
    block_id: blockId,
    expected_revision: revision,
    bounds_min: bounds.min,
    bounds_max: bounds.max,
    resolution_m: bounds.resolution,
    start_m: start,
    target_m: target,
    required_radius_m: radius,
    default_state: defaultState,
    max_routes: maxRoutes,
  }
  const res = await postScientific(`${BASE}/removal/reassess`, body)
  return requireKeys(res, ['status', 'removal', 'reassessment'], 'Reassessment')
}

export async function runContacts({ scene, revision, dependentsOf = null }) {
  const body = { scene, expected_revision: revision, dependents_of: dependentsOf }
  const res = await postScientific(`${BASE}/contacts`, body)
  return requireKeys(res, ['status', 'scene_revision'], 'Contacts')
}

export async function runKeystones({ scene, revision, maxObjects = 12 }) {
  const body = { scene, expected_revision: revision, max_objects: maxObjects }
  const res = await postScientific(`${BASE}/keystones`, body)
  return requireKeys(res, ['status', 'rows', 'scene_revision'], 'Keystones')
}

export { SCIENTIFIC_ENDPOINTS }
