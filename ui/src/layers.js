// Pure rules for the Site Mapping & Layers checkboxes.
//
// Each checkbox controls exactly one Three.js group. A checkbox is only usable when that group
// holds real backend or fixture data; otherwise it is disabled and says what would populate it.
// Nothing in this module fabricates scientific objects.

export const LAYER_IDS = Object.freeze({
  SENSORS: 'sensors',
  CLOUD: 'cloud',
  FORCES: 'forces',
  SHORING: 'shoring',
  ROUTE: 'route',
})

export const LAYER_NO_DATA_MESSAGES = Object.freeze({
  [LAYER_IDS.SENSORS]: 'No data available: run a Life Detection analysis to place sensors.',
  [LAYER_IDS.CLOUD]: 'No data available: run a Life Detection analysis to produce a likelihood cloud.',
  [LAYER_IDS.FORCES]: 'No data available: run Structural Analysis to produce force vectors.',
  [LAYER_IDS.SHORING]: 'No data available: run Structural Analysis or Shoring to produce supports.',
  [LAYER_IDS.ROUTE]: 'No data available: compute a candidate route in the Rescue Route Planner.',
})

/**
 * Describes how one layer checkbox should look.
 * `hasData` is the layer's own report of whether it has anything drawable.
 */
export function layerControlState({ id, hasData }) {
  if (!Object.hasOwn(LAYER_NO_DATA_MESSAGES, id)) {
    throw new Error(`Unknown layer id: ${id}`)
  }
  const available = Boolean(hasData)
  return {
    disabled: !available,
    note: available ? null : LAYER_NO_DATA_MESSAGES[id],
  }
}

/**
 * The group is shown only when its checkbox is ticked. The checkbox is the source of truth,
 * so re-applying it after any data change keeps the scene in step with the controls.
 */
export function layerGroupVisible({ checked }) {
  return Boolean(checked)
}
