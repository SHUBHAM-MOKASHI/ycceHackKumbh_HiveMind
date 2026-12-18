// Block Removal Lab panel. Every number shown is a value returned by the scientific API for the revision named.
// Results and playback are withdrawn when the scene changes, and late responses for an older revision are dropped.
import { computeRemovalReassessStructural } from './api.js'
import { runContacts, runKeystones, runRemoval, runReassess } from './removal-api.js'
import { createPlayback, createPlaybackController } from './removal-playback.js'
import { BENCHMARK_M } from './removal-layer.js'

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

const DISCLAIMER = 'Modelled consequence of a rigid-body simulation under documented assumptions. Not a certification that any element is safe to remove.'

export function mountRemovalLab(root, deps) {
  let token = 0
  let inFlight = null
  let result = null
  let playback = null
  let controller = null
  let reassessment = null
  let frameHandle = null
  let lastFrameMs = null

  const select = h('select', { 'aria-label': 'Block to remove' })
  const runBtn = h('button', { type: 'button', class: 'button', text: 'Simulate removal', onclick: run })
  const status = h('p', { class: 'small', role: 'status' })
  const summary = h('div', { class: 'recon-removal-summary', 'aria-live': 'polite' })
  const table = h('div', { class: 'recon-removal-table' })
  const transport = h('div', { class: 'recon-actions' })
  const scrub = h('input', { type: 'range', min: 0, max: 1000, value: 0, disabled: true, 'aria-label': 'Playback position', oninput: (e) => controller?.scrub(Number(e.target.value) / 1000) })
  const playBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Play', disabled: true, onclick: () => { controller?.toggle(); if (controller?.state.playing) startDriver() } })
  const replayBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Replay', disabled: true, onclick: () => { controller?.replay(); startDriver() } })
  const resetBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Reset', onclick: reset })
  const speedSel = h('select', { 'aria-label': 'Playback speed', disabled: true, onchange: (e) => controller?.setSpeed(Number(e.target.value)) }, [0.25, 0.5, 1, 2].map((s) => h('option', { value: s, text: `${s}×`, selected: s === 1 })))
  const timeLabel = h('span', { class: 'small muted', text: 'Run a removal simulation to unlock frame playback.' })
  const contactsBox = h('div', { class: 'recon-contacts-panel' })
  const contactsBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Inspect Contacts', onclick: fetchContacts })
  const keystonesBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Run Keystone Sweep', onclick: fetchKeystones })
  const contactsOut = h('div', { class: 'small muted' })
  contactsBox.append(
    h('div', { class: 'recon-actions' }, [contactsBtn, keystonesBtn]),
    contactsOut,
  )
  const reassessBox = h('div', { class: 'recon-reassess' })
  const routeInputs = h('details', { class: 'recon-field' }, [
    h('summary', { text: 'Route reassessment inputs (metres)' }),
    h('label', { class: 'small', text: 'Bounds min (x,y,z)' }), h('input', { id: 'rm-min', value: '-3,-2,0' }),
    h('label', { class: 'small', text: 'Bounds max (x,y,z)' }), h('input', { id: 'rm-max', value: '3,2,2.5' }),
    h('label', { class: 'small', text: 'Entry (x,y,z)' }), h('input', { id: 'rm-start', value: '-2.8,0,0.3' }),
    h('label', { class: 'small', text: 'Target (x,y,z)' }), h('input', { id: 'rm-target', value: '2.8,0,0.3' }),
    h('label', { class: 'small', text: 'Undeclared space' }),
    h('select', { id: 'rm-default' }, [h('option', { value: 'FREE', text: 'FREE (synthetic benchmark only, declared)', selected: true }), h('option', { value: 'UNKNOWN', text: 'UNKNOWN (undeclared space is not free)' })]),
  ])
  const reassessBtn = h('button', { type: 'button', class: 'button', text: 'Reassess candidate routes after removal', onclick: reassess, disabled: true })
  const reassessStructBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Reassess structural LP after removal', onclick: reassessStructural, disabled: true })
  const shared = Boolean(deps.getRouteInputs)
  if (shared) routeInputs.hidden = true
  const sharedNote = h('p', { class: 'small muted', hidden: !shared, text: 'Reassessment uses the entry, target, bounds, clearance and undeclared-space setting from the Rescue routes tab, so the before and after scenes answer the same query.' })

  // Frame driver: advances the playback controller only while it is playing.
  function frame(now) {
    frameHandle = null
    if (!controller) return
    const dt = lastFrameMs === null ? 0 : now - lastFrameMs
    lastFrameMs = now
    controller.tick(dt)
    if (controller.state.playing) frameHandle = requestAnimationFrame(frame)
    else lastFrameMs = null
  }
  function startDriver() {
    if (frameHandle === null) {
      lastFrameMs = null
      frameHandle = requestAnimationFrame(frame)
    }
  }
  function stopDriver() {
    if (frameHandle !== null) cancelAnimationFrame(frameHandle)
    frameHandle = null
    lastFrameMs = null
  }

  function fillSelect() {
    const objs = deps.getObjects().filter((o) => !o.fixed)
    const prev = select.value
    select.replaceChildren(...objs.map((o) => h('option', { value: o.id, text: o.id })))
    if (objs.some((o) => o.id === prev)) select.value = prev
  }

  root.replaceChildren(
    h('p', { class: 'small muted', text: DISCLAIMER }),
    h('div', { class: 'recon-field' }, [h('span', { class: 'small muted', text: 'Block to remove (not fixed)' }), select]),
    runBtn,
    status,
    summary,
    h('div', { class: 'recon-playback-bar' }, [
      playBtn, speedSel, replayBtn, resetBtn, scrub, timeLabel,
    ]),
    table,
    routeInputs,
    sharedNote,
    reassessBtn,
    reassessStructBtn,
    reassessBox,
    contactsBox,
  )

  function setStatus(text, warn = false) {
    status.textContent = text
    status.className = `small ${warn ? 'status-warn' : 'muted'}`
  }

  async function run() {
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(`NOT_COMPUTABLE: ${blocker}`, true)
    const contract = deps.getContract()
    const blockId = select.value
    if (!blockId) return setStatus('Select a block that is not fixed.', true)
    const mine = ++token
    inFlight = mine
    runBtn.disabled = true
    setStatus('Simulating removal with the local Rapier engine…')
    const revision = deps.getRevision()
    try {
      const res = await runRemoval({ scene: contract, blockId, revision })
      if (mine !== token || deps.getRevision() !== revision) {
        deps.log?.('Discarded a removal response for an earlier scene revision.')
        return
      }
      if (res.status !== 'OK') {
        withdraw()
        setStatus(`${res.status}: ${res.reason}`, true)
        return
      }
      accept(res, blockId, revision)
    } catch (err) {
      if (mine !== token) return
      withdraw()
      setStatus(`Removal refused: ${err.message}`, true)
    } finally {
      if (inFlight === mine) {
        inFlight = null
        runBtn.disabled = false
      }
    }
  }

  function accept(res, blockId, revision) {
    result = { ...res, blockId, requestRevision: revision }
    playback = createPlayback(res.frames)
    playBtn.disabled = false
    replayBtn.disabled = false
    speedSel.disabled = false
    scrub.disabled = false
    controller = createPlaybackController(playback, {
      speed: 1,
      onUpdate: (s) => {
        deps.onPoses?.(s.poses, blockId)
        scrub.value = String(Math.round(s.progress * 1000))
        playBtn.textContent = s.playing ? 'Pause' : 'Play'
        if (!s.playing) stopDriver()
        const frameIdx = Math.min(playback.frameCount, Math.max(1, Math.round(s.progress * (playback.frameCount - 1)) + 1))
        timeLabel.textContent = `Frame ${frameIdx}/${playback.frameCount} · t = ${s.t.toFixed(2)} / ${playback.duration.toFixed(2)} s`
      },
    })
    deps.onDisplacement?.(res)
    reassessBtn.disabled = false
    reassessStructBtn.disabled = false
    renderSummary()
    setStatus(`Removal of ${blockId} computed at revision ${revision}.`)
    controller.reset()
  }

  function renderSummary() {
    const r = result
    const cm = r.max_displacement_cm
    summary.replaceChildren(
      h('strong', { text: r.classification }),
      h('dl', { class: 'recon-stats' }, [
        h('dt', { text: 'Removed ID' }), h('dd', { text: r.removed_id }),
        h('dt', { text: 'Max modelled displacement' }), h('dd', { text: `${cm.toFixed(2)} cm (benchmark ${BENCHMARK_M * 100} cm)` }),
        h('dt', { text: 'Affected objects' }), h('dd', { text: r.affected_object_ids.join(', ') || 'none' }),
        h('dt', { text: 'Initial stability' }), h('dd', { text: r.initially_unstable ? `UNSTABLE (settle moved ${(r.initial_settle_max_m * 100).toFixed(2)} cm)` : `stable (settle ${(r.initial_settle_max_m * 1000).toFixed(2)} mm)` }),
        h('dt', { text: 'Modelled supports of block' }), h('dd', { text: r.block_modelled_supports.join(', ') || 'none modelled' }),
        h('dt', { text: 'Scene revision' }), h('dd', { text: String(r.scene_revision) }),
        h('dt', { text: 'Engine' }), h('dd', { text: `rapier3d-compat ${r.engine_version}` }),
        h('dt', { text: 'Computation' }), h('dd', { text: `${r.simulation_duration_ms.toFixed(0)} ms` }),
        h('dt', { text: 'Motion at end of run' }), h('dd', { text: `${(r.end_state_motion_m * 1000).toFixed(3)} mm between last frames (${r.end_state_at_rest ? 'at rest' : 'still moving'})` }),
      ]),
      h('p', { class: 'small muted', text: `Assumptions: gravity ${r.gravity_z_m_s2} m/s² along -z; timestep ${r.timestep_s.toFixed(5)} s; ${r.solver_iterations} solver iterations; ground friction ${r.ground_friction}; rigid boxes only (no fracture, bending or punching shear).` }),
      h('p', { class: 'small muted', text: 'Limitations: classifications are modelled consequences. Rigid-body dynamics does not model concrete fracture or bending.' }),
    )
    table.replaceChildren(
      h('table', { class: 'recon-table' }, [
        h('thead', {}, [h('tr', {}, [h('th', { text: 'Object' }), h('th', { text: 'Displacement (cm)' }), h('th', { text: 'Rotation (°)' })])]),
        h('tbody', {}, Object.keys(r.per_object_displacement_m).sort().map((id) => h('tr', {
          class: r.per_object_displacement_m[id] > BENCHMARK_M ? 'row-critical' : '',
        }, [
          h('td', { text: id }),
          h('td', { text: (r.per_object_displacement_m[id] * 100).toFixed(2) }),
          h('td', { text: ((r.per_object_rotation_rad[id] * 180) / Math.PI).toFixed(2) }),
        ]))),
      ]),
    )
  }

  function withdraw() {
    stopDriver()
    result = null
    controller?.pause()
    controller = null
    playback = null
    reassessment = null
    reassessBtn.disabled = true
    reassessStructBtn.disabled = true
    summary.replaceChildren()
    table.replaceChildren()
    reassessBox.replaceChildren()
    contactsOut.replaceChildren()
    playBtn.disabled = true
    replayBtn.disabled = true
    speedSel.disabled = true
    scrub.disabled = true
    scrub.value = '0'
    timeLabel.textContent = 'Run a removal simulation to unlock frame playback.'
    deps.onPoses?.(null, null)
    deps.onDisplacement?.(null)
  }

  function sceneChanged(revision) {
    const wasRunning = inFlight !== null
    token++
    inFlight = null
    runBtn.disabled = false
    if (wasRunning) setStatus('The scene changed while the simulation was running. That response is discarded; run again.', true)
    if (result && result.requestRevision !== revision) {
      withdraw()
      setStatus(`Scene changed to revision ${revision}. Previous removal results are withdrawn; run again.`, true)
    }
    fillSelect()
  }

  function parseVec(text) {
    const v = text.split(',').map((x) => Number(x.trim()))
    return v.length === 3 && v.every(Number.isFinite) ? v : null
  }
  const validVec = (v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite)

  async function reassess() {
    if (!result) return
    const get = (id) => root.querySelector(`#${id}`).value
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(`NOT_COMPUTABLE: ${blocker}`, true)
    // Prefer the Rescue Routes inputs when supplied, so the before and after scenes answer the same query.
    const fromRoutes = deps.getRouteInputs?.() ?? null
    const pick = fromRoutes ?? {
      min: parseVec(get('rm-min')), max: parseVec(get('rm-max')), start: parseVec(get('rm-start')),
      target: parseVec(get('rm-target')), resolution: 0.1, clearance: 0, undeclared: get('rm-default'),
    }
    const { min, max, start, target } = pick
    const defaultState = pick.undeclared
    if (defaultState === 'FREE' && deps.getMode?.() !== 'SYNTHETIC_BENCHMARK') {
      return setStatus('FREE undeclared space is allowed only in the synthetic benchmark mode.', true)
    }
    if (!validVec(min) || !validVec(max) || !validVec(start) || !validVec(target)) {
      return setStatus('Enter three numbers for each route input (Rescue routes tab).', true)
    }
    const revision = result.requestRevision
    const mine = ++token
    reassessBtn.disabled = true
    reassessStructBtn.disabled = true
    reassessBox.replaceChildren(h('p', { class: 'small muted', text: 'Recomputing routes on the before and after scenes…' }))
    try {
      const res = await runReassess({
        scene: deps.getContract(), blockId: result.blockId, revision,
        bounds: { min, max, resolution: pick.resolution ?? 0.1 }, start, target,
        radius: pick.clearance ?? 0, defaultState, maxRoutes: 2,
      })
      if (mine !== token || deps.getRevision() !== revision) return
      reassessment = res
      renderReassessment(res)
      deps.onReassessment?.(res)
    } catch (err) {
      if (mine !== token) return
      reassessBox.replaceChildren(h('p', { class: 'status-warn small', text: `Route reassessment refused: ${err.message}` }))
    } finally {
      if (mine === token) reassessBtn.disabled = false
    }
  }

  function renderReassessment(res) {
    const c = res.reassessment
    const fmtDelta = (a, b, unit) => {
      if (a == null || b == null) return '—'
      const d = b - a
      return `${d >= 0 ? '+' : ''}${d.toFixed(3)} ${unit}`
    }
    const badgeClass = c.verdict === 'ROUTE_BLOCKED' ? 'critical' : c.verdict === 'ROUTE_CHANGED' ? 'warn' : 'ok'
    const filterBtns = [
      ['both', 'Show Both Routes'],
      ['before', 'Before Only'],
      ['after', 'After Only'],
    ].map(([mode, label]) => h('button', {
      type: 'button',
      class: 'vp-btn',
      'aria-pressed': String(mode === 'both'),
      text: label,
      onclick: (e) => {
        reassessBox.querySelectorAll('[data-cmp-filter]').forEach((b) => b.setAttribute('aria-pressed', 'false'))
        e.target.setAttribute('aria-pressed', 'true')
        deps.onRouteCompareFilter?.(mode)
      },
      'data-cmp-filter': mode,
    }))
    const row = (label, side) => h('tr', {}, [
      h('td', { text: label }), h('td', { text: side.status }), h('td', { text: side.primary_length_m?.toFixed(3) ?? '—' }),
      h('td', { text: side.primary_min_clearance_m?.toFixed(3) ?? '—' }), h('td', { text: String(side.candidate_count) }),
    ])
    reassessBox.replaceChildren(
      h('div', { class: 'recon-compare-bar' }, [
        h('span', { class: `recon-verdict-badge ${badgeClass}`, text: `Verdict: ${c.verdict}` }),
        h('span', { class: 'small muted', text: `Length Δ: ${fmtDelta(c.before.primary_length_m, c.after.primary_length_m, 'm')} · Clearance Δ: ${fmtDelta(c.before.primary_min_clearance_m, c.after.primary_min_clearance_m, 'm')}` }),
      ]),
      h('div', { class: 'recon-compare-bar' }, filterBtns),
      h('table', { class: 'recon-table' }, [
        h('thead', {}, [h('tr', {}, [h('th', { text: 'Scene' }), h('th', { text: 'Route status' }), h('th', { text: 'Length (m)' }), h('th', { text: 'Min clearance (m)' }), h('th', { text: 'Candidates' })])]),
        h('tbody', {}, [row('Before removal', c.before), row('After removal (hypothetical)', c.after)]),
      ]),
      h('p', { class: 'small muted', text: `Voxels changed: ${c.occupancy_changed_voxels}. FREE→OCCUPIED ${c.voxel_transitions.FREE_to_OCCUPIED}, OCCUPIED→FREE ${c.voxel_transitions.OCCUPIED_to_FREE}, OCCUPIED→UNKNOWN ${c.voxel_transitions.OCCUPIED_to_UNKNOWN}.` }),
      h('p', { class: 'small muted', text: c.verdict_note }),
    )
  }

  async function reassessStructural() {
    if (!result) return
    const blocker = deps.blockReason?.()
    if (blocker) return setStatus(`NOT_COMPUTABLE: ${blocker}`, true)
    const pick = deps.getRouteInputs?.()
    const sIn = deps.getStructuralInputs?.()
    if (!pick) return setStatus('Route inputs are required.', true)
    const revision = result.requestRevision
    const mine = ++token
    reassessStructBtn.disabled = true
    reassessBox.replaceChildren(h('p', { class: 'small muted', text: 'Running post-removal rigid-block LP structural reassessment…' }))
    try {
      const res = await computeRemovalReassessStructural({
        scene: deps.getContract(),
        block_id: result.blockId,
        expected_revision: revision,
        bounds_min: pick.min,
        bounds_max: pick.max,
        resolution_m: pick.resolution ?? 0.1,
        start_m: pick.start,
        target_m: pick.target,
        required_radius_m: pick.clearance ?? 0,
        default_state: pick.undeclared ?? 'UNKNOWN',
        max_routes: 2,
        walking_surface_z_m: sIn?.walking_surface_z_m ?? 0,
        configurations: sIn?.configurations ?? { entry: [{ id: 'RESCUER-1', role: 'rescuer', mass_kg: 80 }] },
        contact_limits: sIn?.contact_limits ?? null,
      })
      if (mine !== token || deps.getRevision() !== revision) return
      const st = res.structural
      const bM = st?.change?.weakest_evaluated_multiplier_before
      const aM = st?.change?.weakest_evaluated_multiplier_after
      reassessBox.replaceChildren(
        h('p', { class: 'small', text: `Structural reassessment (${res.removed_id} · ${res.removal_classification}):` }),
        h('dl', { class: 'recon-stats' }, [
          h('dt', { text: 'Weakest λ before' }), h('dd', { text: bM != null ? bM.toFixed(3) : 'NOT_COMPUTABLE' }),
          h('dt', { text: 'Weakest λ after (hypothetical)' }), h('dd', { text: aM != null ? aM.toFixed(3) : 'NOT_COMPUTABLE' }),
        ]),
        h('p', { class: 'small muted', text: st?.change?.note || 'Modelled values only.' }),
      )
    } catch (err) {
      if (mine !== token) return
      reassessBox.replaceChildren(h('p', { class: 'status-warn small', text: `Structural reassessment refused: ${err.message}` }))
    } finally {
      if (mine === token) reassessStructBtn.disabled = false
    }
  }

  async function fetchContacts() {
    const blocker = deps.blockReason?.()
    if (blocker) return contactsOut.replaceChildren(h('p', { class: 'status-warn small', text: `NOT_COMPUTABLE: ${blocker}` }))
    const revision = deps.getRevision()
    contactsBtn.disabled = true
    contactsOut.replaceChildren(h('p', { class: 'small muted', text: 'Computing Rapier contact graph…' }))
    try {
      const res = await runContacts({ scene: deps.getContract(), revision, dependentsOf: select.value || null })
      if (deps.getRevision() !== revision) return
      if (res.status !== 'OK') {
        contactsOut.replaceChildren(h('p', { class: 'status-warn small', text: `${res.status}: ${res.reason}` }))
        return
      }
      const edges = res.edges || []
      contactsOut.replaceChildren(
        h('p', { class: 'small', text: `Contacts: ${edges.length} geometric contact pairs · Initial stability: ${res.initially_unstable ? 'UNSTABLE' : 'stable'} (rev ${res.scene_revision})` }),
        edges.length
          ? h('table', { class: 'recon-table' }, [
              h('thead', {}, [h('tr', {}, [h('th', { text: 'Lower / Support' }), h('th', { text: 'Upper / Supported' }), h('th', { text: 'Relationship' })])]),
              h('tbody', {}, edges.slice(0, 20).map((e) => h('tr', {}, [
                h('td', { text: e.support || e.a }),
                h('td', { text: e.supported || e.b }),
                h('td', { text: e.relationship || 'GEOMETRIC_CONTACT' }),
              ]))),
            ])
          : h('p', { class: 'small muted', text: 'No geometric contacts detected.' }),
      )
    } catch (err) {
      contactsOut.replaceChildren(h('p', { class: 'status-warn small', text: `Contacts refused: ${err.message}` }))
    } finally {
      contactsBtn.disabled = false
    }
  }

  async function fetchKeystones() {
    const blocker = deps.blockReason?.()
    if (blocker) return contactsOut.replaceChildren(h('p', { class: 'status-warn small', text: `NOT_COMPUTABLE: ${blocker}` }))
    const revision = deps.getRevision()
    keystonesBtn.disabled = true
    contactsOut.replaceChildren(h('p', { class: 'small muted', text: 'Running Rapier keystone sweep…' }))
    try {
      const res = await runKeystones({ scene: deps.getContract(), revision })
      if (deps.getRevision() !== revision) return
      if (res.status !== 'OK') {
        contactsOut.replaceChildren(h('p', { class: 'status-warn small', text: `${res.status}: ${res.reason}` }))
        return
      }
      const rows = res.rows || []
      contactsOut.replaceChildren(
        h('p', { class: 'small', text: `Keystone sweep (${rows.length} objects evaluated, rev ${res.scene_revision}):` }),
        h('table', { class: 'recon-table' }, [
          h('thead', {}, [h('tr', {}, [h('th', { text: 'Object' }), h('th', { text: 'Classification' }), h('th', { text: 'Max disp (cm)' })])]),
          h('tbody', {}, rows.map((r) => h('tr', { class: r.classification === 'POTENTIALLY_CRITICAL' ? 'row-critical' : '' }, [
            h('td', { text: r.block_id }),
            h('td', { text: r.classification }),
            h('td', { text: r.max_displacement_cm != null ? r.max_displacement_cm.toFixed(2) : '—' }),
          ]))),
        ]),
      )
    } catch (err) {
      contactsOut.replaceChildren(h('p', { class: 'status-warn small', text: `Keystone sweep refused: ${err.message}` }))
    } finally {
      keystonesBtn.disabled = false
    }
  }

  function reset() {
    withdraw()
    deps.onReset?.()
    setStatus('Reset to the original scene.')
    fillSelect()
  }

  fillSelect()

  return {
    setTargetBlock(id) {
      fillSelect()
      if ([...select.options].some((o) => o.value === id)) select.value = id
    },
    sceneChanged,
    fillSelect,
    get result() { return result },
    get reassessment() { return reassessment },
    dispose() {
      token++
      controller?.pause()
      root.replaceChildren()
    },
  }
}
