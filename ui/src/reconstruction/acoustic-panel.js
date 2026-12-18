// Acoustic / seismic survivor-source localization panel and 3D overlay.
// Uses POST /api/reconstruction/scientific/acoustic/localize. Never fabricates waveforms or detections.
import * as THREE from 'three'
import { localizeAcoustic } from './api.js'
import { downsampleWaveform, normalizeAcousticLocalizationResponse } from '../detection.js'

const ACOUSTIC_FIXTURES = Object.freeze([
  ['knock-positive.json', 'SYNTHETIC: Buried knock source (10 dB)'],
  ['decoy-generator.json', 'SYNTHETIC: Surface generator decoy'],
  ['diffuse-noise.json', 'SYNTHETIC: Diffuse noise (no coherent source)'],
  ['insufficient-sensors.json', 'SYNTHETIC: Insufficient sensors (2 channels)'],
  ['mirror-ambiguity.json', 'SYNTHETIC: Cross-plane mirror ambiguity'],
])

const CANDIDATE_COLOUR = 0xa78bfa
const SENSOR_COLOUR = 0x22d3ee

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

export function createAcousticLayer() {
  const group = new THREE.Group()
  group.name = 'acoustic'

  function disposeChildren() {
    while (group.children.length) {
      const child = group.children.pop()
      child.traverse((n) => {
        n.geometry?.dispose()
        if (n.material) (Array.isArray(n.material) ? n.material : [n.material]).forEach((m) => m.dispose())
      })
    }
  }

  function setAcoustic({ sensors = [], bounds = null, normalized = null } = {}) {
    disposeChildren()
    for (const s of sensors) {
      const pos = Array.isArray(s) ? s : [s.x_m ?? s.pos?.[0] ?? 0, s.y_m ?? s.pos?.[1] ?? 0, s.z_m ?? s.pos?.[2] ?? 0]
      const cone = new THREE.Mesh(
        new THREE.ConeGeometry(0.08, 0.2, 8),
        new THREE.MeshBasicMaterial({ color: SENSOR_COLOUR }),
      )
      cone.rotation.x = Math.PI / 2
      cone.position.set(...pos)
      group.add(cone)
    }
    if (bounds?.min && bounds?.max) {
      const box = new THREE.Box3(new THREE.Vector3(...bounds.min), new THREE.Vector3(...bounds.max))
      group.add(new THREE.Box3Helper(box, new THREE.Color(CANDIDATE_COLOUR)))
    }
    if (!normalized || !normalized.estimate) return
    const { estimate, cloud } = normalized
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(0.14, 16, 16),
      new THREE.MeshBasicMaterial({ color: CANDIDATE_COLOUR }),
    )
    marker.position.set(...estimate.pos)
    marker.name = 'acoustic-candidate'
    group.add(marker)

    if (estimate.ellipsoidAxes) {
      const ell = new THREE.Mesh(
        new THREE.SphereGeometry(1, 18, 12),
        new THREE.MeshBasicMaterial({ color: CANDIDATE_COLOUR, wireframe: true, transparent: true, opacity: 0.45 }),
      )
      ell.position.set(...estimate.pos)
      ell.scale.set(
        Math.max(0.02, estimate.ellipsoidAxes[0]),
        Math.max(0.02, estimate.ellipsoidAxes[1]),
        Math.max(0.02, estimate.ellipsoidAxes[2]),
      )
      group.add(ell)
    }
    if (Array.isArray(cloud) && cloud.length) {
      const posArr = new Float32Array(cloud.length * 3)
      for (let i = 0; i < cloud.length; i++) {
        posArr[i * 3] = cloud[i].pos[0]
        posArr[i * 3 + 1] = cloud[i].pos[1]
        posArr[i * 3 + 2] = cloud[i].pos[2]
      }
      const geo = new THREE.BufferGeometry()
      geo.setAttribute('position', new THREE.BufferAttribute(posArr, 3))
      group.add(new THREE.Points(geo, new THREE.PointsMaterial({ color: CANDIDATE_COLOUR, size: 0.06, transparent: true, opacity: 0.7 })))
    }
  }

  return { group, setAcoustic, clear: disposeChildren, dispose: disposeChildren }
}

export function mountAcousticPanel(root, deps) {
  let token = 0
  let loadedPayload = null
  let lastResult = null

  const fileIn = h('input', { type: 'file', accept: '.json,application/json', 'aria-label': 'Acoustic input JSON' })
  const fsIn = h('input', { type: 'number', step: '100', value: '16000', 'aria-label': 'Sampling rate (Hz)' })
  const speedIn = h('input', { type: 'number', step: '50', value: '1500', 'aria-label': 'Assumed propagation speed (m/s)' })
  const clockIn = h('input', { type: 'number', step: '0.0001', value: '0', 'aria-label': 'Clock sync uncertainty (s)' })
  const frameIn = h('input', { type: 'text', value: 'scene:SYNTH-SUPPORT', 'aria-label': 'Sensor coordinate frame' })
  const bMinIn = h('input', { type: 'text', value: '0,0,-1', 'aria-label': 'Search bounds min (x,y,z)' })
  const bMaxIn = h('input', { type: 'text', value: '6,4,3', 'aria-label': 'Search bounds max (x,y,z)' })
  const fixtureSel = h('select', { 'aria-label': 'Synthetic acoustic demo fixture' }, ACOUSTIC_FIXTURES.map(([v, l]) => h('option', { value: v, text: l })))
  const loadFixtureBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Load Acoustic Demo', onclick: loadFixture })
  const waveCanvas = h('canvas', { width: 520, height: 110, style: 'width:100%;max-width:520px;height:110px;background:#080D16;border:1px solid #263449;border-radius:4px;margin-top:6px;', 'aria-label': 'Sensor waveform preview' })
  const runBtn = h('button', { type: 'button', class: 'button', text: 'Run acoustic localization', onclick: runLocalization })
  const targetBtn = h('button', { type: 'button', class: 'vp-btn', text: 'Use candidate as route target', disabled: true, onclick: sendToRouteTarget })
  const status = h('p', { class: 'small muted', role: 'status', text: 'Upload an acoustic JSON payload (waveforms, sensor_positions, fs) to localize.' })
  const outBox = h('div', { class: 'recon-acoustic-out', 'aria-live': 'polite' })

  function applyLoadedPayload(parsed, labelName) {
    loadedPayload = parsed
    if (parsed.fs) fsIn.value = String(parsed.fs)
    if (parsed.assumed_speed_m_s) speedIn.value = String(parsed.assumed_speed_m_s)
    if (parsed.clock_sigma_s != null) clockIn.value = String(parsed.clock_sigma_s)
    if (parsed.frame) frameIn.value = String(parsed.frame)
    if (Array.isArray(parsed.bounds_min)) bMinIn.value = parsed.bounds_min.join(',')
    if (Array.isArray(parsed.bounds_max)) bMaxIn.value = parsed.bounds_max.join(',')
    drawWaveforms(parsed.samples)
    status.textContent = `Loaded ${labelName}: ${parsed.samples.length} channels × ${parsed.samples[0]?.length ?? 0} samples.`
    status.className = 'small muted'
    deps.onAcoustic?.({ sensors: parsed.sensor_positions, bounds: { min: parseVec(bMinIn.value), max: parseVec(bMaxIn.value) }, normalized: null })
  }

  function drawWaveforms(samples) {
    const ctx = waveCanvas.getContext('2d')
    if (!ctx || !Array.isArray(samples) || !samples.length) return
    const W = waveCanvas.width
    const H = waveCanvas.height
    ctx.clearRect(0, 0, W, H)
    const nCh = Math.min(5, samples.length)
    const laneH = H / nCh
    const colors = ['#22D3EE', '#14B8A6', '#A78BFA', '#F59E0B', '#38BDF8']
    for (let c = 0; c < nCh; c++) {
      const pts = downsampleWaveform(samples[c], 260)
      if (!pts.length) continue
      let maxA = 1e-9
      for (const v of pts) maxA = Math.max(maxA, Math.abs(v))
      ctx.strokeStyle = colors[c % colors.length]
      ctx.lineWidth = 1
      ctx.beginPath()
      const midY = laneH * c + laneH / 2
      for (let i = 0; i < pts.length; i++) {
        const x = (i / Math.max(1, pts.length - 1)) * W
        const y = midY - (pts[i] / maxA) * (laneH * 0.4)
        if (i === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
      }
      ctx.stroke()
    }
  }

  async function loadFixture() {
    const file = fixtureSel.value
    try {
      const res = await fetch(`/fixtures/acoustic/${file}`, { cache: 'no-store' })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const parsed = await res.json()
      applyLoadedPayload(parsed, parsed.label || file)
    } catch (err) {
      status.textContent = `Could not load fixture: ${err.message}`
      status.className = 'small status-warn'
    }
  }

  fileIn.addEventListener('change', async (e) => {
    const f = e.target.files?.[0]
    if (!f) return
    try {
      const parsed = JSON.parse(await f.text())
      if (!parsed || typeof parsed !== 'object' || !Array.isArray(parsed.samples) || !Array.isArray(parsed.sensor_positions)) {
        throw new Error('Expected JSON with samples[][] and sensor_positions[].')
      }
      applyLoadedPayload(parsed, f.name)
    } catch (err) {
      loadedPayload = null
      status.textContent = `Invalid acoustic file: ${err.message}`
      status.className = 'small status-warn'
    } finally {
      e.target.value = ''
    }
  })

  function parseVec(txt) {
    const arr = txt.split(',').map((v) => Number(v.trim()))
    return arr.length === 3 && arr.every(Number.isFinite) ? arr : null
  }

  async function runLocalization() {
    if (!loadedPayload) {
      status.textContent = 'Upload an acoustic JSON payload first.'
      status.className = 'small status-warn'
      return
    }
    const bmin = parseVec(bMinIn.value)
    const bmax = parseVec(bMaxIn.value)
    if (!bmin || !bmax) {
      status.textContent = 'Search bounds min/max must each have 3 finite numbers.'
      status.className = 'small status-warn'
      return
    }
    const mine = ++token
    runBtn.disabled = true
    targetBtn.disabled = true
    status.textContent = 'Running GCC-PHAT + TDOA acoustic localization…'
    status.className = 'small muted'
    try {
      const contract = deps.getContract?.() ?? null
      const res = await localizeAcoustic({
        samples: loadedPayload.samples,
        fs: Number(fsIn.value),
        sensor_positions: loadedPayload.sensor_positions,
        units: loadedPayload.units || 'm',
        frame: frameIn.value.trim(),
        assumed_speed_m_s: Number(speedIn.value),
        clock_sigma_s: Number(clockIn.value),
        bounds_min: bmin,
        bounds_max: bmax,
        band_hz: loadedPayload.band_hz || [300, 4000],
        scene: contract,
        expected_scene_id: contract?.scene_id ?? null,
      })
      if (mine !== token) return
      const norm = normalizeAcousticLocalizationResponse(res)
      lastResult = { raw: res, norm, bounds: { min: bmin, max: bmax }, sensors: loadedPayload.sensor_positions }
      deps.onAcoustic?.({ sensors: loadedPayload.sensor_positions, bounds: { min: bmin, max: bmax }, normalized: norm })
      targetBtn.disabled = !norm.routeTargetEligibility?.eligible
      renderResult(norm)
      status.textContent = `Acoustic result: ${norm.decision}${norm.reasonCode ? ` (${norm.reasonCode})` : ''}`
      status.className = norm.decision === 'SURVIVOR CANDIDATE' ? 'small status-ok' : 'small status-warn'
    } catch (err) {
      if (mine !== token) return
      status.textContent = `Acoustic localization error: ${err.message}`
      status.className = 'small status-warn'
    } finally {
      if (mine === token) runBtn.disabled = false
    }
  }

  function sendToRouteTarget() {
    if (!lastResult?.norm?.routeTargetEligibility?.eligible || !lastResult.norm.estimate) return
    deps.onSelectRouteTarget?.(lastResult.norm.estimate.pos)
    status.textContent = `Candidate (${lastResult.norm.estimate.pos.map((v) => v.toFixed(2)).join(', ')}) sent as route target (not a rescue confirmation).`
  }

  function renderResult(norm) {
    const elig = norm.routeTargetEligibility || { eligible: false, reasons: [] }
    const est = norm.estimate
    outBox.replaceChildren(
      h('p', { class: 'small', text: `${norm.decision}${norm.reasonCode ? ` · ${norm.reasonCode}` : ''}: ${norm.reason}` }),
      h('p', { class: 'small muted', text: norm.claim || 'A candidate never confirms a person; NO SOURCE / DECOY REJECTED never proves no one is present. Ideal homogeneous control ~1.1 mm is not real rubble accuracy.' }),
      est
        ? h('dl', { class: 'recon-stats' }, [
            h('dt', { text: 'Candidate (x, y, z) m' }), h('dd', { text: est.pos.map((v) => v.toFixed(3)).join(', ') }),
            h('dt', { text: 'Uncertainty σ (m)' }), h('dd', { text: est.ellipsoidAxes ? est.ellipsoidAxes.map((v) => v.toFixed(3)).join(', ') : '—' }),
            h('dt', { text: 'RMS residual' }), h('dd', { text: est.residualRmsM != null ? `${est.residualRmsM.toFixed(3)} m (${(est.residualRmsS * 1000).toFixed(2)} ms)` : '—' }),
            h('dt', { text: 'LOO max dev (m)' }), h('dd', { text: est.looMaxDevM != null ? est.looMaxDevM.toFixed(3) : '—' }),
            h('dt', { text: 'TDOA valid pairs' }), h('dd', { text: norm.tdoa ? `${norm.tdoa.valid_pairs ?? '—'} / ${norm.tdoa.total_pairs ?? '—'}` : '—' }),
          ])
        : null,
      norm.rules.length
        ? h('ul', { class: 'small' }, norm.rules.map((r) => h('li', { text: `${r.label}: ${r.passed ? 'PASS' : 'FAIL'}${r.detail ? ` (${r.detail})` : ''}` })))
        : null,
      h('p', {
        class: `small ${elig.eligible ? 'status-ok' : 'status-warn'}`,
        text: elig.eligible ? 'Route target eligible (coordinate frame, metric scale & bounds verified).' : `Route target blocked: ${(elig.reasons || []).join('; ')}`,
      }),
    )
  }

  root.replaceChildren(
    h('p', { class: 'small muted', text: 'GCC-PHAT + TDOA localization at a declared propagation speed. Never labels a candidate as a confirmed survivor.' }),
    h('div', { class: 'recon-add-row' }, [fixtureSel, loadFixtureBtn]),
    h('div', { class: 'recon-add-row' }, [fileIn, h('button', { type: 'button', class: 'vp-btn', text: 'Use scene frame', onclick: () => { frameIn.value = `scene:${deps.getContract?.().scene_id ?? 'site-scene'}` } })]),
    h('div', { class: 'triple' }, [fsIn, speedIn, clockIn]),
    h('div', { class: 'triple' }, [frameIn, bMinIn, bMaxIn]),
    h('div', { class: 'recon-actions' }, [runBtn, targetBtn]),
    waveCanvas,
    status,
    outBox,
  )

  return {
    sceneChanged() {
      if (lastResult && deps.onAcoustic) {
        // Re-evaluate eligibility note when scene changes; keep raw detection independent of structural edits
        targetBtn.disabled = true
      }
    },
    dispose() { token++; root.replaceChildren() },
  }
}
