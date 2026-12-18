// Structural hypothesis scene model for the Photo-to-3D workspace.
// Mirrors reconstruction/scene_editor.py (contract SUBSURFACE.structural_scene v1.0):
// the same validation rules, the same revision semantics, and no physical quantities computed here.

export const ANALYSIS_MODES = Object.freeze([
  'RELATIVE_VISUAL_RECONSTRUCTION', 'OPERATOR_METRIC_HYPOTHESIS', 'SYNTHETIC_BENCHMARK', 'VERIFIED_MEASURED_SCENE',
])
export const METRIC_MODES = Object.freeze(['OPERATOR_METRIC_HYPOTHESIS', 'SYNTHETIC_BENCHMARK', 'VERIFIED_MEASURED_SCENE'])
export const CONTRACT = 'SUBSURFACE.structural_scene'
export const CONTRACT_VERSION = '1.0'

export const OBJECT_TYPES = Object.freeze([
  'slab', 'beam', 'column', 'wall', 'rubble_block', 'ground', 'obstacle', 'opening', 'proposed_support', 'unknown_region',
])
export const PROVENANCE = Object.freeze([
  'AI_ESTIMATED', 'OPERATOR_DEFINED', 'VERIFIED_MEASUREMENT', 'SYNTHETIC_BENCHMARK',
])
export const VERIFICATION = Object.freeze(['UNVERIFIED', 'OPERATOR_CONFIRMED', 'VERIFIED_MEASUREMENT'])
export const SCALE_STATUSES = Object.freeze([
  'RELATIVE_ONLY', 'OPERATOR_ESTIMATED', 'METRIC_CALIBRATED', 'INSUFFICIENT_INFORMATION',
])

const isFiniteNumber = (v) => typeof v === 'number' && Number.isFinite(v)
const finiteVec = (v, n) => Array.isArray(v) && v.length === n && v.every(isFiniteNumber)

/** Returns a list of human-readable problems (empty list = valid). */
export function validateObject(obj) {
  const errs = []
  if (typeof obj.id !== 'string' || obj.id.length === 0) errs.push('id must be a non-empty string.')
  const label = obj.id || '?'
  if (!OBJECT_TYPES.includes(obj.type)) errs.push(`${label}: type must be one of ${OBJECT_TYPES.join(', ')}.`)
  if (!finiteVec(obj.position, 3)) errs.push(`${label}: position must be three finite numbers.`)
  if (!finiteVec(obj.rotation, 4)) {
    errs.push(`${label}: rotation must be a quaternion [x, y, z, w].`)
  } else {
    const norm = Math.sqrt(obj.rotation.reduce((s, c) => s + c * c, 0))
    if (Math.abs(norm - 1) > 1e-3) errs.push(`${label}: rotation must be a unit quaternion.`)
  }
  if (!finiteVec(obj.dimensions, 3) || obj.dimensions.some((d) => d <= 0)) {
    errs.push(`${label}: dimensions must be three positive finite numbers.`)
  }
  if (!PROVENANCE.includes(obj.provenance)) errs.push(`${label}: unknown provenance ${obj.provenance}.`)
  if (!VERIFICATION.includes(obj.verification_status)) errs.push(`${label}: unknown verification status.`)
  if (obj.provenance === 'AI_ESTIMATED' && obj.verification_status !== 'UNVERIFIED') {
    errs.push(`${label}: AI-estimated geometry cannot be verified without operator action.`)
  }
  if (obj.friction != null && (!isFiniteNumber(obj.friction) || obj.friction < 0 || obj.friction > 2)) {
    errs.push(`${label}: friction must be a finite number in [0, 2].`)
  }
  if (obj.fixed != null && typeof obj.fixed !== 'boolean') errs.push(`${label}: fixed must be true or false.`)
  for (const key of ['mass_kg', 'density_kg_m3']) {
    if (obj[key] != null && (!isFiniteNumber(obj[key]) || obj[key] <= 0)) {
      errs.push(`${label}: ${key} must be a positive finite number.`)
    }
  }
  return errs
}

/** Properties that are not yet known. Never invented. */
export function missingProperties(obj) {
  const missing = []
  if (!obj.material) missing.push('material')
  if (obj.mass_kg == null && obj.density_kg_m3 == null) missing.push('mass_or_density')
  if (!obj.support_conditions || obj.support_conditions.length === 0) missing.push('support_conditions')
  return missing
}

export function makeObject(partial) {
  return {
    id: partial.id,
    type: partial.type || 'obstacle',
    position: partial.position || [0, 0, 0],
    rotation: partial.rotation || [0, 0, 0, 1],
    dimensions: partial.dimensions || [1, 1, 1],
    provenance: partial.provenance || 'OPERATOR_DEFINED',
    verification_status: partial.verification_status || 'UNVERIFIED',
    material: partial.material ?? null,
    fixed: partial.fixed === true,
    friction: partial.friction ?? null,
    mass_kg: partial.mass_kg ?? null,
    density_kg_m3: partial.density_kg_m3 ?? null,
    support_conditions: partial.support_conditions ? [...partial.support_conditions] : [],
    source_images: partial.source_images ? [...partial.source_images] : [],
    notes: partial.notes || '',
  }
}

function clone(v) {
  return JSON.parse(JSON.stringify(v))
}

/**
 * Immutable-revision scene store. Every mutation creates a new revision; undo/redo move between
 * revisions. Dependent scientific results must be invalidated by the caller on each revision.
 */
export function createSceneStore({ sceneId: initialSceneId = 'site-scene', scale = null, sourceCloudSha256: initialHash = null } = {}) {
  let sceneId = initialSceneId
  let sourceCloudSha256 = initialHash
  const base = { scene_revision: 0, objects: [], regions: [] }
  let analysisMode = 'RELATIVE_VISUAL_RECONSTRUCTION'
  let units = 'relative'
  let past = []
  let present = base
  let future = []
  let listeners = []
  let scaleStatus = scale || { status: 'RELATIVE_ONLY', reason: 'No scale reference supplied.' }

  const notify = () => listeners.forEach((fn) => fn(present))

  function commit(nextObjects, nextRegions = present.regions) {
    past.push(present)
    future = []
    present = { scene_revision: present.scene_revision + 1, objects: nextObjects, regions: nextRegions }
    notify()
    return present
  }

  return {
    get state() {
      return present
    },
    get scale() {
      return scaleStatus
    },
    setScale(status) {
      scaleStatus = status
      notify()
    },
    subscribe(fn) {
      listeners.push(fn)
      return () => {
        listeners = listeners.filter((l) => l !== fn)
      }
    },
    get analysisMode() {
      return analysisMode
    },
    get units() {
      return units
    },
    /**
     * Changes the analysis mode as an explicit operator action (a new revision).
     * Metric modes need metre units; the verified mode needs measurement evidence and is never
     * selected here. Relative geometry is never silently promoted.
     */
    setAnalysisMode(mode, { unitsOverride = null } = {}) {
      if (!ANALYSIS_MODES.includes(mode)) throw new Error(`Unknown analysis mode ${mode}.`)
      if (mode === 'VERIFIED_MEASURED_SCENE') {
        throw new Error('The verified mode needs independent measurement evidence. It cannot be selected in this workspace.')
      }
      const nextUnits = METRIC_MODES.includes(mode) ? 'm' : 'relative'
      if (unitsOverride && unitsOverride !== nextUnits) throw new Error('Units do not match the selected mode.')
      if (METRIC_MODES.includes(mode) && present.objects.some((o) => o.provenance === 'AI_ESTIMATED')) {
        throw new Error('AI-estimated geometry cannot be used in a metric mode. Re-define it as an operator hypothesis first.')
      }
      analysisMode = mode
      units = nextUnits
      return commit(present.objects)
    },
    get canUndo() {
      return past.length > 0
    },
    get canRedo() {
      return future.length > 0
    },
    add(obj) {
      if (present.objects.some((o) => o.id === obj.id)) throw new Error(`Object ${obj.id} already exists.`)
      const errs = validateObject(obj)
      if (errs.length) throw new Error(errs.join(' '))
      return commit([...clone(present.objects), clone(obj)])
    },
    update(id, changes) {
      const current = present.objects.find((o) => o.id === id)
      if (!current) throw new Error(`Unknown object ${id}.`)
      const candidate = { ...clone(current), ...clone(changes) }
      const errs = validateObject(candidate)
      if (errs.length) throw new Error(errs.join(' '))
      // A no-op (same values, e.g. a repeated change event) must not create a revision.
      if (JSON.stringify(candidate) === JSON.stringify(current)) return present
      return commit(present.objects.map((o) => (o.id === id ? candidate : clone(o))))
    },
    remove(id) {
      if (!present.objects.some((o) => o.id === id)) throw new Error(`Unknown object ${id}.`)
      return commit(present.objects.filter((o) => o.id !== id).map(clone))
    },
    duplicate(id, newId) {
      const src = present.objects.find((o) => o.id === id)
      if (!src) throw new Error(`Unknown object ${id}.`)
      if (present.objects.some((o) => o.id === newId)) throw new Error(`Object ${newId} already exists.`)
      const copy = { ...clone(src), id: newId, position: [src.position[0] + 0.5, src.position[1], src.position[2]] }
      return commit([...present.objects.map(clone), copy])
    },
    undo() {
      if (!past.length) return present
      future.push(present)
      present = past.pop()
      notify()
      return present
    },
    redo() {
      if (!future.length) return present
      past.push(present)
      present = future.pop()
      notify()
      return present
    },
    reset() {
      return commit([], [])
    },
    /** Declared free-space / unknown regions. Each change is a revision. */
    addRegion(region) {
      const errs = regionErrors(region)
      if (errs.length) throw new Error(errs.join(' '))
      if (present.regions.some((r) => r.id === region.id)) throw new Error(`Region ${region.id} already exists.`)
      return commit(present.objects.map(clone), [...present.regions.map(clone), clone(region)])
    },
    removeRegion(id) {
      if (!present.regions.some((r) => r.id === id)) throw new Error(`Unknown region ${id}.`)
      return commit(present.objects.map(clone), present.regions.filter((r) => r.id !== id).map(clone))
    },
    /** Replaces the whole scene from a validated import in a single revision. */
    loadContract(parsed) {
      analysisMode = parsed.analysisMode
      units = parsed.units
      sceneId = parsed.sceneId ?? sceneId
      sourceCloudSha256 = parsed.sourceCloudSha256 ?? null
      if (parsed.scale) scaleStatus = parsed.scale
      return commit(parsed.objects.map(clone), parsed.regions.map(clone))
    },
    toContract() {
      return {
        contract: CONTRACT,
        contract_version: CONTRACT_VERSION,
        scene_id: sceneId,
        scene_revision: present.scene_revision,
        analysis_mode: analysisMode,
        units,
        regions: present.regions.map(clone),
        evidence: [],
        scale: scaleStatus,
        source_cloud_sha256: sourceCloudSha256,
        objects: present.objects.map((o) => ({ ...clone(o), missing_properties: missingProperties(o) })),
        scientific_results: 'NOT_COMPUTED',
        limitations: [
          'Objects are operator hypotheses unless verification_status says otherwise.',
          'Unobserved regions are unknown, not free space.',
          'No structural capacity, displacement or route result is attached to this scene.',
        ],
      }
    },
  }
}

/** Strict import. Returns {ok, errors, objects}. Never partially imports an invalid scene. */
export function regionErrors(region) {
  const errs = []
  if (!region || typeof region.id !== 'string' || !region.id) errs.push('Region needs an id.')
  if (!['observed_free', 'unknown', 'ground'].includes(region?.kind)) errs.push('Region kind must be observed_free, unknown or ground.')
  const lo = region?.min
  const hi = region?.max
  const ok = (v) => Array.isArray(v) && v.length === 3 && v.every(isFiniteNumber)
  if (!ok(lo) || !ok(hi) || lo.some((v, i) => v >= hi[i])) errs.push('Region min and max must be finite 3-vectors with min < max.')
  return errs
}

export function parseSceneContract(payload) {
  if (!payload || payload.contract !== CONTRACT) return { ok: false, errors: ['Not a SUB-SURFACE structural scene.'] }
  if (payload.contract_version !== CONTRACT_VERSION) {
    return { ok: false, errors: [`Unsupported contract version ${payload.contract_version}.`] }
  }
  if (!Array.isArray(payload.objects)) return { ok: false, errors: ['objects must be a list.'] }
  const errors = []
  const seen = new Set()
  const objects = []
  for (const raw of payload.objects) {
    const obj = makeObject(raw || {})
    if (seen.has(obj.id)) errors.push(`duplicate object id ${obj.id}`)
    seen.add(obj.id)
    errors.push(...validateObject(obj))
    objects.push(obj)
  }
  const regions = Array.isArray(payload.regions) ? payload.regions : []
  for (const r of regions) errors.push(...regionErrors(r).map((e) => `${r?.id ?? '?'}: ${e}`))
  const mode = payload.analysis_mode ?? 'RELATIVE_VISUAL_RECONSTRUCTION'
  if (!ANALYSIS_MODES.includes(mode)) errors.push(`analysis_mode ${mode} is not recognised.`)
  const units = payload.units ?? 'relative'
  if (!['relative', 'm'].includes(units)) errors.push(`units ${units} is not supported.`)
  if (errors.length) return { ok: false, errors, objects: [] }
  return {
    ok: true, errors: [], objects, regions: regions.map(clone), analysisMode: mode, units,
    sceneId: typeof payload.scene_id === 'string' ? payload.scene_id : null,
    sourceCloudSha256: payload.source_cloud_sha256 ?? null,
    scale: payload.scale ?? null,
  }
}
