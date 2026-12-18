// Rescue Route Lab panel. Inputs are sent to the scientific API; every displayed route comes back from it.
// Stale protection: results carry the scene revision they were computed for. When the scene changes,
// they are withdrawn, and any response that arrives late is discarded.
import { computeEquilibrium, computeLoadAssessment, computeRoutes, computeRouteStructure, ReconstructionError } from './api.js'
import { pointAlongRoute, routeRequestProblems } from './route-lab.js'

const STRUCTURAL_NOTE =
  'Geometric candidate only. Structural assessment: NOT_COMPUTABLE. A collision-free path is not a statement of structural safety, and nothing here authorises real rescue entry.'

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

const num = (value) => (value === '' || value === null ? NaN : Number(value))

/**
 * deps: getContract() -> scene contract; getRevision() -> number; getMode() -> analysis mode;
 *       getExtent() -> {min,max}|null; onRoutes(payload) ; onCursor(point|null); log(msg)
 */
export function mountRoutePanel(root, deps) {
  let token = 0
  let inFlight = null
  let results = null // {requestRevision, response, selectedIndex}
  let playing = false
  let timer = null
  let playT = 0
  let playbackSeconds = 8

  const field = (label, input) => h('label', { class: 'recon-field' }, [h('span', { class: 'small muted', text: label }), input])
  const numInput = (value, step = '0.1') => h('input', { type: 'number', step, value: String(value) })
  const vec3 = (values) => h('div', { class: 'triple' }, values.map((v) => numInput(v)))
  const readVec = (box) => [...box.querySelectorAll('input')].map((i) => num(i.value))

  const entryBox = vec3([0, 0, 0])
  const targetBox = vec3([1, 1, 0])
  const minBox = vec3([0, 0, 0])
  const maxBox = vec3([1, 1, 1])
  const resolution = numInput(0.1, '0.01')
  const clearance = numInput(0, '0.05')
  const maxRoutes = h('select', {}, [1, 2, 3, 4, 5].map((n) => h('option', { value: n, text: String(n), selected: n === 3 })))
  const undeclared = h('select', {}, [
    h('option', { value: 'UNKNOWN', text: 'Undeclared space = UNKNOWN (safe default)' }),
    h('option', { value: 'FREE', text: 'Undeclared space = FREE (synthetic benchmark only)' }),
  ])
  const status = h('p', { class: 'small', role: 'status' })
  const resultBox = h('div', { class: 'recon-route-results', 'aria-live': 'polite' })
  const cursorRange = h('input', { type: 'range', min: 0, max: 1000, value: 0, 'aria-label': 'Route playback position', oninput: (e) => { playT = Number(e.target.value) / 1000; cursorAt(playT) } })
  const speed = h('select', { 'aria-label': 'Playback speed' }, [0.25, 0.5, 1, 2].map((s) => h('option', { value: s, text: `${s}×`, selected: s === 1 })))
  const playBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Play', onclick: togglePlay, 'aria-pressed': 'false' })
  const computeBtn = h('button', { type: 'button', class: 'button', text: 'Compute candidate routes', onclick: compute })

  // Structural route assessment controls (Rigid-Block LP)
  const walkZInput = numInput(0, '0.1')
  const entryMassInput = numInput(80, '5')
  const returnMassInput = numInput(175, '5')
  const limitsInput = h('input', { type: 'text', placeholder: '[{"objects":["COL-A","ground"],"max_normal_N":60000}]', 'aria-label': 'Contact limits JSON' })
  const eqBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Compute initial equilibrium (LP)', onclick: runEquilibrium })
  const loadBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Evaluate entry & return loads', onclick: runLoadAssessment })
  const assessBtn = h('button', { type: 'button', class: 'button', text: 'Assess route structure (LP)', onclick: assessStructure })
  const eqLoadBox = h('div', { class: 'recon-eq-load', 'aria-live': 'polite' })
  const structBox = h('div', { class: 'recon-route-struct', 'aria-live': 'polite' })
  let structResult = null
  let loadTarget = { block_id: 'SLAB', position_m: [3.0, 2.0, 2.2] }

  root.replaceChildren(
    h('div', { class: 'recon-route-form' }, [
      h('p', { class: 'small muted', text: 'Coordinates are metres in the scene frame. Start and target must be free, known and clear enough. The route is a geometric candidate only.' }),
      field('Entry point (x, y, z)', entryBox),
      field('Target point (x, y, z)', targetBox),
      field('Search bounds min (x, y, z)', minBox),
      field('Search bounds max (x, y, z)', maxBox),
      h('button', { type: 'button', class: 'vp-btn', text: 'Use scene extent', onclick: useExtent }),
      field('Occupancy resolution (m)', resolution),
      field('Required clearance radius (m)', clearance),
      field('Alternative routes', maxRoutes),
      field('Undeclared space', undeclared),
      computeBtn,
      status,
    ]),
    h('div', { class: 'recon-route-player' }, [
      h('div', { class: 'recon-actions' }, [playBtn, speed, h('button', { type: 'button', class: 'vp-btn', text: 'Reset playback', onclick: () => { stopPlay(); playT = 0; cursorRange.value = 0; cursorAt(0) } })]),
      cursorRange,
    ]),
    resultBox,
    h('details', { class: 'recon-route-struct-panel', open: true }, [
      h('summary', { class: 'small', text: 'Structural Route Assessment (Rigid-Block LP)' }),
      h('p', { class: 'small muted', text: 'Evaluates sampled route positions on explicit supporting surfaces. Never certifies a route as safe.' }),
      field('Walking surface Z (m)', walkZInput),
      field('Entry configuration mass (kg)', entryMassInput),
      field('Return configuration mass (kg)', returnMassInput),
      field('Contact limits JSON (optional)', limitsInput),
      h('div', { class: 'recon-actions' }, [eqBtn, loadBtn, assessBtn]),
      eqLoadBox,
      structBox,
    ]),
  )

  function setStatus(text, kind = 'info') {
    status.textContent = text
    status.className = `small ${kind === 'warn' ? 'status-warn' : 'muted'}`
  }

  function useExtent() {
    const ext = deps.getExtent()
    if (!ext) return setStatus('The scene has no objects or regions to take an extent from.', 'warn')
    ext.min.forEach((v, i) => { minBox.querySelectorAll('input')[i].value = v.toFixed(3) })
    ext.max.forEach((v, i) => { maxBox.querySelectorAll('input')[i].value = v.toFixed(3) })
  }

  async function compute() {
    const mode = deps.getMode()
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(blocker, 'warn')
    const bounds = { min: readVec(minBox), max: readVec(maxBox) }
    const start = readVec(entryBox)
    const target = readVec(targetBox)
    const problems = routeRequestProblems({ start, target, resolution: num(resolution.value), bounds, mode })
    if (problems.length) return setStatus(problems.join(' '), 'warn')
    if (undeclared.value === 'FREE' && mode !== 'SYNTHETIC_BENCHMARK') {
      return setStatus('FREE undeclared space is allowed only in the synthetic benchmark mode.', 'warn')
    }
    const revision = deps.getRevision()
    const mine = ++token
    inFlight = mine
    computeBtn.disabled = true
    setStatus('Computing routes with the local scientific engine…')
    const body = {
      scene: deps.getContract(),
      expected_revision: revision,
      bounds_min: bounds.min,
      bounds_max: bounds.max,
      resolution_m: num(resolution.value),
      start_m: start,
      target_m: target,
      required_radius_m: num(clearance.value),
      max_routes: Number(maxRoutes.value),
      default_state: undeclared.value,
    }
    try {
      const response = await computeRoutes(body)
      if (mine !== token || deps.getRevision() !== revision) {
        deps.log?.('Discarded a route response for an earlier scene revision.')
        return
      }
      results = { requestRevision: revision, response, selectedIndex: 0, request: { entry: start, target, bounds, defaultState: undeclared.value } }
      deps.log?.(`Routes computed at revision ${revision}: ${response.status} (${response.candidates.length} candidate(s), ${response.compute_ms.toFixed(1)} ms)`)
      render()
    } catch (err) {
      if (mine !== token) return
      results = null
      withdraw()
      const reason = err instanceof ReconstructionError ? err.message : `Unexpected error: ${err.message}`
      setStatus(`Route request refused${err.code ? ` (${err.code})` : ''}: ${reason}`, 'warn')
      resultBox.replaceChildren()
    } finally {
      if (inFlight === mine) {
        inFlight = null
        computeBtn.disabled = false
      }
    }
  }

  function withdraw() {
    stopPlay()
    deps.onRoutes?.({ candidates: [], selectedIndex: 0, entry: null, target: null, bounds: null })
    deps.onCursor?.(null)
  }

  /** Called by the workspace whenever the scene revision changes. */
  function sceneChanged(newRevision) {
    const wasComputing = inFlight !== null
    token++ // invalidate any request still in flight
    inFlight = null
    computeBtn.disabled = false
    if (wasComputing) setStatus('The scene changed while routes were being computed. That response is discarded; compute again against the current scene.', 'warn')
    if (results && results.requestRevision !== newRevision) {
      results = null
      structResult = null
      withdraw()
      deps.onRouteStructure?.(null)
      resultBox.replaceChildren(h('p', { class: 'status-warn small', text: `Scene changed (now revision ${newRevision}). Previous routes are withdrawn; recompute to see current results.` }))
      structBox.replaceChildren()
      setStatus('Routes are stale. Recompute against the current scene.', 'warn')
    }
  }

  function parseStructuralInputs() {
    const walkingZ = num(walkZInput.value)
    const entryKg = num(entryMassInput.value)
    const returnKg = num(returnMassInput.value)
    let contactLimits = null
    const rawLim = limitsInput.value.trim()
    if (rawLim) {
      contactLimits = JSON.parse(rawLim)
      if (!Array.isArray(contactLimits)) throw new Error('Contact limits must be a JSON array.')
    }
    return {
      walking_surface_z_m: walkingZ,
      configurations: {
        entry: [{ id: 'RESCUER-1', role: 'rescuer', mass_kg: entryKg }],
        return: [{ id: 'RETURN-LOAD', role: 'rescuer', mass_kg: returnKg }],
      },
      contact_limits: contactLimits,
    }
  }

  async function assessStructure() {
    const mode = deps.getMode()
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(blocker, 'warn')
    const bounds = { min: readVec(minBox), max: readVec(maxBox) }
    const start = readVec(entryBox)
    const target = readVec(targetBox)
    const problems = routeRequestProblems({ start, target, resolution: num(resolution.value), bounds, mode })
    if (problems.length) return setStatus(problems.join(' '), 'warn')
    let sInputs
    try {
      sInputs = parseStructuralInputs()
    } catch (err) {
      return setStatus(`Invalid structural input: ${err.message}`, 'warn')
    }
    const revision = deps.getRevision()
    const mine = ++token
    assessBtn.disabled = true
    structBox.replaceChildren(h('p', { class: 'small muted', text: 'Running rigid-block LP route assessment…' }))
    try {
      const res = await computeRouteStructure({
        scene: deps.getContract(),
        expected_revision: revision,
        bounds_min: bounds.min,
        bounds_max: bounds.max,
        resolution_m: num(resolution.value),
        start_m: start,
        target_m: target,
        required_radius_m: num(clearance.value),
        max_routes: Number(maxRoutes.value),
        default_state: undeclared.value,
        ...sInputs,
      })
      if (mine !== token || deps.getRevision() !== revision) {
        deps.log?.('Discarded a route-structure response for an earlier scene revision.')
        return
      }
      structResult = res
      renderStructure(res)
      const selIdx = results?.selectedIndex ?? 0
      const routeEntry = res.structural?.routes?.[selIdx] ?? res.structural?.routes?.[0]
      deps.onRouteStructure?.(res, routeEntry?.structural?.samples ?? [], sInputs.walking_surface_z_m, routeEntry?.structural?.weakest_evaluated_segment ?? null)
    } catch (err) {
      if (mine !== token) return
      structResult = null
      deps.onRouteStructure?.(null)
      structBox.replaceChildren(h('p', { class: 'status-warn small', text: `Route structural assessment refused: ${err.message}` }))
    } finally {
      if (mine === token) assessBtn.disabled = false
    }
  }

  function renderStructure(res) {
    const routes = res.structural?.routes ?? []
    const selIdx = results?.selectedIndex ?? 0
    const r = routes[selIdx] ?? routes[0]
    if (!r) {
      structBox.replaceChildren(h('p', { class: 'small muted', text: 'No geometric routes available to assess structurally.' }))
      return
    }
    const st = r.structural
    const weak = st.weakest_evaluated_segment
    const samples = st.samples ?? []
    const segTotal = st.segments_evaluated + st.segments_not_computable
    const weakSample = weak ? (samples.find((s) => s.waypoint_index === weak.limiting_waypoint) ?? samples[weak.segment_index] ?? null) : null
    const sampleMinLambda = (s) => {
      const vals = s.configurations ? Object.values(s.configurations).map((c) => c.multiplier).filter((v) => v != null) : []
      return vals.length ? Math.min(...vals) : (s.multiplier ?? null)
    }
    const sampleMode = (s) => {
      const modes = s.configurations ? Object.values(s.configurations).map((c) => c.limiting_mode).filter(Boolean) : []
      return modes[0] || s.limiting_mode || null
    }
    structBox.replaceChildren(
      h('p', { class: 'small', text: `Route ${r.route_index + 1} structural status: ${st.route_status} · hypothetical: ${String(res.hypothetical)} (rev ${res.scene_revision})` }),
      h('dl', { class: 'recon-stats' }, [
        h('dt', { text: 'Segments evaluated' }), h('dd', { text: `${st.segments_evaluated} / ${segTotal}` }),
        h('dt', { text: 'Segments NOT_COMPUTABLE' }), h('dd', { text: String(st.segments_not_computable) }),
        h('dt', { text: 'Weakest segment' }), h('dd', { text: weak ? `Segment ${weak.segment_index}${weakSample ? ` @ (${weakSample.x_m.toFixed(2)}, ${weakSample.y_m.toFixed(2)})` : ''}` : 'NOT_COMPUTABLE' }),
        h('dt', { text: 'Weakest multiplier (λ)' }), h('dd', { text: weak && weak.multiplier != null ? `${weak.multiplier.toFixed(3)} (${weak.configuration}${weakSample?.supporting_object ? ` on ${weakSample.supporting_object}` : ''}, ${weak.limiting_mode})` : 'NOT_COMPUTABLE (no bounded evaluated segment)' }),
      ]),
      samples.length
        ? h('table', { class: 'recon-table' }, [
            h('thead', {}, [h('tr', {}, [h('th', { text: 'Sample (x, y)' }), h('th', { text: 'Status' }), h('th', { text: 'Support' }), h('th', { text: 'λ' }), h('th', { text: 'Reason / Limiting mode' })])]),
            h('tbody', {}, samples.slice(0, 15).map((s) => {
              const lam = sampleMinLambda(s)
              return h('tr', {}, [
                h('td', { text: `${s.x_m.toFixed(2)}, ${s.y_m.toFixed(2)}` }),
                h('td', { text: s.status }),
                h('td', { text: s.supporting_object || '—' }),
                h('td', { text: lam != null ? lam.toFixed(3) : '—' }),
                h('td', { text: s.reason || sampleMode(s) || '—' }),
              ])
            })),
          ])
        : null,
    )
  }

  function render() {
    const { response, selectedIndex } = results
    const ok = response.status === 'GEOMETRIC_CANDIDATE'
    const header = h('div', { class: 'recon-route-status' }, [
      h('strong', { text: response.status }),
      h('span', { class: 'small muted', text: ` · revision ${response.scene_revision} · grid ${response.grid.resolution_m} m · ${response.grid.shape.join('×')} voxels` }),
    ])
    const reason = !ok ? h('p', { class: 'small status-warn', text: response.reason || 'No route was found.' }) : null
    const list = h('ol', { class: 'recon-route-list' }, response.candidates.map((c, i) => h('li', {}, [
      h('label', { class: 'toggle' }, [
        h('input', { type: 'radio', name: 'route-choice', checked: i === selectedIndex, onchange: () => select(i) }),
        h('span', { text: `Route ${i + 1}${i === 0 ? ' (primary)' : ' (alternative)'}` }),
      ]),
      h('dl', { class: 'recon-stats' }, [
        h('dt', { text: 'Length (m)' }), h('dd', { text: c.length_m.toFixed(3) }),
        h('dt', { text: 'Min clearance (m)' }), h('dd', { text: c.min_clearance_m.toFixed(3) }),
        h('dt', { text: 'Waypoints' }), h('dd', { text: String(c.waypoints_m.length) }),
        h('dt', { text: 'Explored nodes' }), h('dd', { text: String(c.explored) }),
        h('dt', { text: 'Search time (ms)' }), h('dd', { text: c.compute_ms.toFixed(1) }),
        h('dt', { text: 'Collision check' }), h('dd', { text: c.collision_check.ok ? 'PASS: ' + c.collision_check.reason : 'FAIL: ' + c.collision_check.reason }),
        h('dt', { text: 'Classification' }), h('dd', { text: 'GEOMETRIC_CANDIDATE (not structural safety)' }),
      ]),
    ])))
    resultBox.replaceChildren(
      header,
      reason,
      ok ? list : null,
      h('p', { class: 'small muted', text: STRUCTURAL_NOTE }),
      h('p', { class: 'small muted', text: `Undeclared space: ${results.request.defaultState} · Unknown voxels are never traversable.` }),
      h('p', { class: 'small muted', text: `Limitations: ${response.limitations.join(' ')}` }),
    )
    const { entry, target, bounds } = results.request
    deps.onRoutes?.({ candidates: response.candidates, selectedIndex, entry, target, bounds })
    playT = 0
    cursorRange.value = 0
    cursorAt(0)
  }

  async function runEquilibrium() {
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(blocker, 'warn')
    let sInputs
    try { sInputs = parseStructuralInputs() } catch (err) { return setStatus(err.message, 'warn') }
    const revision = deps.getRevision()
    const mine = ++token
    eqBtn.disabled = true
    eqLoadBox.replaceChildren(h('p', { class: 'small muted', text: 'Computing rigid-block LP equilibrium…' }))
    try {
      const entryMass = sInputs.configurations.entry[0]?.mass_kg ?? 80
      const res = await computeEquilibrium({
        scene: deps.getContract(),
        expected_revision: revision,
        loads: [{ id: 'rescuer-1', role: 'rescuer', block_id: loadTarget.block_id, position_m: loadTarget.position_m, mass_kg: entryMass }],
        contact_limits: sInputs.contact_limits,
      })
      if (mine !== token || deps.getRevision() !== revision) return
      const ev = res.evaluation
      eqLoadBox.replaceChildren(
        h('p', { class: 'small', text: `Initial Equilibrium: ${ev.status} · λ = ${ev.multiplier != null ? ev.multiplier.toFixed(3) : '—'} · ${ev.limiting_mode || ev.reason || ''} (rev ${res.scene_revision})` }),
      )
    } catch (err) {
      if (mine === token) eqLoadBox.replaceChildren(h('p', { class: 'status-warn small', text: `Equilibrium refused: ${err.message}` }))
    } finally {
      if (mine === token) eqBtn.disabled = false
    }
  }

  async function runLoadAssessment() {
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(blocker, 'warn')
    let sInputs
    try { sInputs = parseStructuralInputs() } catch (err) { return setStatus(err.message, 'warn') }
    const revision = deps.getRevision()
    const mine = ++token
    loadBtn.disabled = true
    eqLoadBox.replaceChildren(h('p', { class: 'small muted', text: 'Evaluating entry and return load configurations…' }))
    try {
      const entryMass = sInputs.configurations.entry[0]?.mass_kg ?? 80
      const returnMass = sInputs.configurations.return[0]?.mass_kg ?? 175
      const extra = Math.max(0, returnMass - entryMass)
      const retLoads = [{ id: 'rescuer-1', role: 'rescuer', block_id: loadTarget.block_id, position_m: loadTarget.position_m, mass_kg: entryMass }]
      if (extra > 0) retLoads.push({ id: 'victim-stretcher', role: 'victim', block_id: loadTarget.block_id, position_m: loadTarget.position_m, mass_kg: extra })
      const res = await computeLoadAssessment({
        scene: deps.getContract(),
        expected_revision: revision,
        configurations: {
          entry: [{ id: 'rescuer-1', role: 'rescuer', block_id: loadTarget.block_id, position_m: loadTarget.position_m, mass_kg: entryMass }],
          return: retLoads,
        },
        contact_limits: sInputs.contact_limits,
      })
      if (mine !== token || deps.getRevision() !== revision) return
      const cmp = res.comparison
      eqLoadBox.replaceChildren(
        h('p', { class: 'small', text: `Load Assessment (rev ${res.scene_revision}): Entry (${entryMass} kg) λ = ${cmp.entry_multiplier?.toFixed(3) ?? '—'} · Return (${returnMass} kg) λ = ${cmp.return_multiplier?.toFixed(3) ?? '—'} · More limiting: ${cmp.more_limiting_configuration}` }),
      )
    } catch (err) {
      if (mine === token) eqLoadBox.replaceChildren(h('p', { class: 'status-warn small', text: `Load assessment refused: ${err.message}` }))
    } finally {
      if (mine === token) loadBtn.disabled = false
    }
  }

  function select(i) {
    if (!results) return
    results.selectedIndex = i
    render()
  }

  function cursorAt(t) {
    if (!results || !results.response.candidates.length) return deps.onCursor?.(null)
    const route = results.response.candidates[results.selectedIndex]
    deps.onCursor?.(pointAlongRoute(route.waypoints_m, t))
  }

  function togglePlay() {
    if (playing) return stopPlay()
    if (!results || !results.response.candidates.length) return
    playing = true
    playBtn.textContent = 'Pause'
    playBtn.setAttribute('aria-pressed', 'true')
    let last = performance.now()
    timer = setInterval(() => {
      const now = performance.now()
      playT += ((now - last) / 1000 / playbackSeconds) * Number(speed.value)
      last = now
      if (playT >= 1) {
        playT = 1
        stopPlay()
      }
      cursorRange.value = String(Math.round(playT * 1000))
      cursorAt(playT)
    }, 33)
  }

  function stopPlay() {
    playing = false
    if (timer) clearInterval(timer)
    timer = null
    playBtn.textContent = 'Play'
    playBtn.setAttribute('aria-pressed', 'false')
  }

  return {
    sceneChanged,
    get results() {
      return results
    },
    get structResult() {
      return structResult
    },
    applyPreset(p) {
      if (!p) return
      const setVec = (box, vals) => [...box.querySelectorAll('input')].forEach((el, i) => { if (vals[i] !== undefined) el.value = String(vals[i]) })
      if (p.start) setVec(entryBox, p.start)
      if (p.target) setVec(targetBox, p.target)
      if (p.min) setVec(minBox, p.min)
      if (p.max) setVec(maxBox, p.max)
      if (p.resolution != null) resolution.value = String(p.resolution)
      if (p.clearance != null) clearance.value = String(p.clearance)
      if (p.undeclared) undeclared.value = p.undeclared
      if (p.walkingZ != null) walkZInput.value = String(p.walkingZ)
      if (p.entryKg != null) entryMassInput.value = String(p.entryKg)
      if (p.returnKg != null) returnMassInput.value = String(p.returnKg)
      if (p.contactLimits) limitsInput.value = JSON.stringify(p.contactLimits)
      if (p.loadTarget) loadTarget = p.loadTarget
      eqLoadBox.replaceChildren()
      structBox.replaceChildren()
    },
    readStructuralInputs() {
      try {
        return parseStructuralInputs()
      } catch {
        return { walking_surface_z_m: 0, configurations: { entry: [{ id: 'RESCUER-1', role: 'rescuer', mass_kg: 80 }] }, contact_limits: null }
      }
    },
    /** Current form values, exactly as the next route request would send them. */
    readInputs() {
      return {
        min: readVec(minBox), max: readVec(maxBox), start: readVec(entryBox), target: readVec(targetBox),
        resolution: num(resolution.value), clearance: num(clearance.value), undeclared: undeclared.value,
      }
    },
    dispose() {
      token++
      inFlight = null
      stopPlay()
      root.replaceChildren()
    },
  }
}
