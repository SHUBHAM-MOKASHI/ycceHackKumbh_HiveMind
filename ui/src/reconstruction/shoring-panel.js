// Hypothetical Shoring Evaluation panel and 3D support overlay.
// Supports must be explicitly defined by the operator; nothing is auto-proposed or labelled safe.
import * as THREE from 'three'
import { computeShoringEvaluation } from './api.js'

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

export function createShoringLayer() {
  const group = new THREE.Group()
  group.name = 'shoring'

  function disposeChildren() {
    while (group.children.length) {
      const child = group.children.pop()
      child.traverse((n) => {
        n.geometry?.dispose()
        if (n.material) (Array.isArray(n.material) ? n.material : [n.material]).forEach((m) => m.dispose())
      })
    }
  }

  function setCandidates(candidates = [], evalMap = null) {
    disposeChildren()
    for (const c of candidates) {
      const hZ = Math.max(0.1, Number(c.top_z_m) || 0.5)
      const geo = new THREE.BoxGeometry(Math.max(0.05, Number(c.width_m) || 0.25), Math.max(0.05, Number(c.depth_m) || 0.25), hZ)
      const ev = evalMap?.get(c.id)
      const color = ev ? (ev.validation?.accepted ? 0x14b8a6 : 0xef4444) : 0x22d3ee
      const mat = new THREE.MeshStandardMaterial({ color, transparent: true, opacity: 0.45, depthWrite: false })
      const mesh = new THREE.Mesh(geo, mat)
      mesh.position.set(Number(c.x_m) || 0, Number(c.y_m) || 0, hZ / 2)
      mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({ color })))
      group.add(mesh)
    }
  }

  return { group, setCandidates, clear: disposeChildren, dispose: disposeChildren }
}

export function mountShoringPanel(root, deps) {
  let token = 0
  let result = null
  const candidates = []

  const idIn = h('input', { value: 'PROP-1', 'aria-label': 'Support ID' })
  const memberSel = h('select', { 'aria-label': 'Supported member ID' })
  const xIn = h('input', { type: 'number', step: '0.1', value: '0', 'aria-label': 'X (m)' })
  const yIn = h('input', { type: 'number', step: '0.1', value: '0', 'aria-label': 'Y (m)' })
  const wIn = h('input', { type: 'number', step: '0.05', value: '0.25', 'aria-label': 'Width (m)' })
  const dIn = h('input', { type: 'number', step: '0.05', value: '0.25', 'aria-label': 'Depth (m)' })
  const zIn = h('input', { type: 'number', step: '0.05', value: '1.0', 'aria-label': 'Top Z (m)' })
  const muIn = h('input', { type: 'number', step: '0.05', value: '0.5', 'aria-label': 'Friction' })
  const capIn = h('input', { type: 'number', step: '100', placeholder: 'optional (N)', 'aria-label': 'Declared capacity (N)' })
  const candList = h('div', { class: 'small' })
  const evalBtn = h('button', { type: 'button', class: 'button', text: 'Evaluate hypothetical shoring', onclick: evaluate })
  const status = h('p', { class: 'small muted', role: 'status' })
  const outBox = h('div', { class: 'recon-shoring-out', 'aria-live': 'polite' })

  function fillMembers() {
    const objs = deps.getObjects().filter((o) => !o.fixed)
    const prev = memberSel.value
    memberSel.replaceChildren(...objs.map((o) => h('option', { value: o.id, text: o.id })))
    if (objs.some((o) => o.id === prev)) memberSel.value = prev
  }

  function addCandidate() {
    const id = idIn.value.trim()
    if (!id || candidates.some((c) => c.id === id)) {
      status.textContent = 'Provide a unique support ID.'
      status.className = 'small status-warn'
      return
    }
    const cand = {
      id,
      member_id: memberSel.value,
      x_m: Number(xIn.value),
      y_m: Number(yIn.value),
      width_m: Number(wIn.value),
      depth_m: Number(dIn.value),
      top_z_m: Number(zIn.value),
      friction: Number(muIn.value),
    }
    const capRaw = capIn.value.trim()
    if (capRaw !== '') cand.capacity_N = Number(capRaw)
    candidates.push(cand)
    idIn.value = `PROP-${candidates.length + 1}`
    renderCandidates()
    deps.onCandidates?.(candidates, null)
  }

  function renderCandidates() {
    candList.replaceChildren(...candidates.map((c, idx) => h('div', { class: 'recon-add-row' }, [
      h('span', { text: `${c.id} → ${c.member_id} @ (${c.x_m}, ${c.y_m}), top ${c.top_z_m} m, cap ${c.capacity_N != null ? `${c.capacity_N} N` : 'undeclared'}` }),
      h('button', { type: 'button', class: 'vp-btn', text: 'Remove', onclick: () => { candidates.splice(idx, 1); renderCandidates(); deps.onCandidates?.(candidates, null) } }),
    ])))
  }

  async function evaluate() {
    const blocker = deps.blockReason?.()
    if (blocker) { status.textContent = `NOT_COMPUTABLE: ${blocker}`; status.className = 'small status-warn'; return }
    if (!candidates.length) { status.textContent = 'Add at least one explicit support candidate first.'; status.className = 'small status-warn'; return }
    const rIn = deps.getRouteInputs?.()
    const sIn = deps.getStructuralInputs?.()
    if (!rIn) { status.textContent = 'Route bounds/entry/target are required.'; status.className = 'small status-warn'; return }
    const revision = deps.getRevision()
    const mine = ++token
    evalBtn.disabled = true
    status.textContent = 'Evaluating hypothetical shoring candidates…'
    status.className = 'small muted'
    try {
      const res = await computeShoringEvaluation({
        scene: deps.getContract(),
        expected_revision: revision,
        bounds_min: rIn.min,
        bounds_max: rIn.max,
        resolution_m: rIn.resolution ?? 0.1,
        start_m: rIn.start,
        target_m: rIn.target,
        required_radius_m: rIn.clearance ?? 0,
        max_routes: 2,
        default_state: rIn.undeclared ?? 'UNKNOWN',
        walking_surface_z_m: sIn?.walking_surface_z_m ?? 0,
        configurations: sIn?.configurations ?? { entry: [{ id: 'RESCUER-1', role: 'rescuer', mass_kg: 80 }] },
        contact_limits: sIn?.contact_limits ?? null,
        candidates,
      })
      if (mine !== token || deps.getRevision() !== revision) return
      result = res
      const evalMap = new Map((res.candidates || []).map((c) => [c.candidate_id, c]))
      deps.onCandidates?.(candidates, evalMap)
      deps.onShoringResult?.(res)
      renderResult(res)
      status.textContent = `Evaluated ${res.candidates.length} candidate(s) at revision ${res.scene_revision} (hypothetical).`
    } catch (err) {
      if (mine !== token) return
      status.textContent = `Shoring evaluation refused: ${err.message}`
      status.className = 'small status-warn'
    } finally {
      if (mine === token) evalBtn.disabled = false
    }
  }

  function renderResult(res) {
    const rows = (res.candidates || []).map((c) => {
      const v = c.validation || {}
      const cap = c.support_capacity?.declared ? `${c.support_capacity.capacity_N} N` : 'capacity not declared'
      const beforeM = c.structural_before?.weakest_evaluated_multiplier_over_routes
      const afterM = c.structural_after?.weakest_evaluated_multiplier_over_routes
      const deltaTxt = c.unbounded_support_gain_withheld
        ? 'WITHHELD (unbounded support)'
        : c.modelled_change_in_weakest_multiplier != null
          ? `${c.modelled_change_in_weakest_multiplier >= 0 ? '+' : ''}${c.modelled_change_in_weakest_multiplier.toFixed(3)}`
          : '—'
      return h('tr', {}, [
        h('td', { text: c.candidate_id }),
        h('td', { text: `${v.accepted ? 'ACCEPTED' : 'REFUSED'} (${v.code})` }),
        h('td', { text: v.reason || '—' }),
        h('td', { text: cap }),
        h('td', { text: beforeM != null ? beforeM.toFixed(2) : '—' }),
        h('td', { text: c.unbounded_support_gain_withheld ? 'WITHHELD' : (afterM != null ? afterM.toFixed(2) : '—') }),
        h('td', { text: deltaTxt }),
      ])
    })
    outBox.replaceChildren(
      h('p', { class: 'small muted', text: 'Hypothetical evaluation only. Never an installation design or safety recommendation.' }),
      h('table', { class: 'recon-table' }, [
        h('thead', {}, [h('tr', {}, [
          h('th', { text: 'Candidate' }), h('th', { text: 'Validation' }), h('th', { text: 'Reason' }),
          h('th', { text: 'Capacity' }), h('th', { text: 'Before λ' }), h('th', { text: 'After λ' }), h('th', { text: 'Modelled Δλ' }),
        ])]),
        h('tbody', {}, rows),
      ]),
      h('p', { class: 'small muted', text: res.ranking_note || '' }),
    )
  }

  root.replaceChildren(
    h('p', { class: 'small muted', text: 'Define explicit hypothetical support candidates (x, y, footprint, top Z, supported member, optional capacity). Undeclared capacity is never reported as a gain.' }),
    h('div', { class: 'triple' }, [idIn, memberSel, capIn]),
    h('div', { class: 'triple' }, [xIn, yIn, zIn]),
    h('div', { class: 'triple' }, [wIn, dIn, muIn]),
    h('div', { class: 'recon-actions' }, [
      h('button', { type: 'button', class: 'vp-btn', text: 'Add support candidate', onclick: addCandidate }),
      evalBtn,
    ]),
    candList,
    status,
    outBox,
  )
  fillMembers()

  return {
    applyPreset(c) {
      if (!c) return
      fillMembers()
      candidates.length = 0
      candidates.push({ ...c })
      idIn.value = `PROP-${candidates.length + 1}`
      if (c.member_id) memberSel.value = c.member_id
      xIn.value = String(c.x_m ?? 0)
      yIn.value = String(c.y_m ?? 0)
      wIn.value = String(c.width_m ?? 0.6)
      dIn.value = String(c.depth_m ?? 0.6)
      zIn.value = String(c.top_z_m ?? 2.0)
      muIn.value = String(c.friction ?? 0.6)
      capIn.value = c.capacity_N != null ? String(c.capacity_N) : ''
      renderCandidates()
      deps.onCandidates?.(candidates, null)
    },
    sceneChanged(rev) {
      token++
      fillMembers()
      if (result && result.scene_revision !== rev) {
        result = null
        outBox.replaceChildren(h('p', { class: 'status-warn small', text: `Scene changed (rev ${rev}). Previous shoring evaluation withdrawn.` }))
        deps.onShoringResult?.(null)
      }
    },
    get result() { return result },
    dispose() { token++; root.replaceChildren() },
  }
}
