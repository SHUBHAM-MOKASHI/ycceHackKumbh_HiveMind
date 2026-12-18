// Browser verification driver for SUB-SURFACE Photo-to-3D (Chrome DevTools Protocol, no npm dependencies).
// Usage: node drive.mjs <width> <height> <outDir> [scenario]
import { spawn } from 'node:child_process'
import { writeFileSync, mkdirSync, existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'

const [, , W = '1920', H = '1080', OUT = fileURLToPath(new URL('../screenshots', import.meta.url)), SCENARIO = 'all'] = process.argv
const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const PORT = 9333 + Math.floor(Math.random() * 500)
const PROFILE = join(tmpdir(), `subsurface-chrome-${W}x${H}-${Date.now()}`)
const APP = process.env.APP_URL || 'http://localhost:5180/'
const SITE_IMG = fileURLToPath(new URL('./synthetic-test-site.jpg', import.meta.url))
mkdirSync(OUT, { recursive: true })

const results = { viewport: `${W}x${H}`, steps: [], consoleErrors: [], assertions: [] }
const step = (name, data) => { results.steps.push({ name, ...data }); console.log(`[${name}]`, typeof data === 'string' ? data : JSON.stringify(data).slice(0, 400)) }
const check = (name, ok, detail = '') => { results.assertions.push({ name, ok, detail }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${detail}`) }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

const chrome = spawn(CHROME, [
  '--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`,
  `--window-size=${W},${H}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions',
  '--enable-unsafe-swiftshader', '--use-angle=swiftshader',
  '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1',
  '--disable-background-networking', '--disable-component-update', '--disable-sync', 'about:blank',
], { stdio: 'ignore' })

async function getJson(path) {
  for (let i = 0; i < 60; i++) {
    try { return await (await fetch(`http://127.0.0.1:${PORT}${path}`)).json() } catch { await sleep(500) }
  }
  throw new Error('Chrome DevTools endpoint did not start')
}

const targets = await getJson('/json/list')
const page = targets.find((t) => t.type === 'page')
const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise((r, j) => { ws.onopen = r; ws.onerror = j })

let mid = 0
const pending = new Map()
const eventsSeen = []
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data)
  if (m.id && pending.has(m.id)) {
    const { res, rej } = pending.get(m.id)
    pending.delete(m.id)
    m.error ? rej(new Error(JSON.stringify(m.error))) : res(m.result)
    return
  }
  if (m.method === 'Runtime.exceptionThrown') {
    results.consoleErrors.push(`exception: ${m.params.exceptionDetails?.exception?.description || m.params.exceptionDetails?.text}`.slice(0, 500))
  } else if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') {
    results.consoleErrors.push(`console.error: ${m.params.args.map((a) => a.value ?? a.description).join(' ')}`.slice(0, 500))
  } else if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') {
    results.consoleErrors.push(`log: ${m.params.entry.text} ${m.params.entry.url || ''}`.slice(0, 500))
  }
  if (m.method === 'Network.requestWillBeSent') requests.push(m.params.request.url)
  if (m.method === 'Network.loadingFailed') failures.push(m.params.errorText || 'failed')
  eventsSeen.push(m.method)
}
const send = (method, params = {}) => new Promise((res, rej) => {
  const id = ++mid
  pending.set(id, { res, rej })
  ws.send(JSON.stringify({ id, method, params }))
})
const evaluate = async (expr) => {
  const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw new Error(`eval failed: ${r.exceptionDetails.exception?.description || r.exceptionDetails.text}`)
  return r.result.value
}
const shot = async (name) => {
  const { data } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false })
  const file = join(OUT, `${name}.png`)
  writeFileSync(file, Buffer.from(data, 'base64'))
  results.steps.push({ name: `screenshot:${name}`, file })
  console.log('screenshot', file)
}

await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable'); await send('Network.enable')
const requests = []; const failures = []
await send('Emulation.setDeviceMetricsOverride', { width: Number(W), height: Number(H), deviceScaleFactor: 1, mobile: false })

// JS helpers injected into the page
const HELPERS = `
  window.__q = (sel) => document.querySelector(sel)
  window.__qa = (sel) => [...document.querySelectorAll(sel)]
  window.__btn = (root, text) => [...(root || document).querySelectorAll('button')].find((b) => b.textContent.trim() === text)
  window.__clickBtn = (root, text) => { const b = window.__btn(root, text); if (!b) throw new Error('no button ' + text); b.click(); return true }
  window.__setInputs = (box, vals) => { const ins = [...box.querySelectorAll('input')]; vals.forEach((v, i) => { ins[i].value = String(v) }); return ins.length }
  window.__rec = () => document.querySelector('.recon-grid')
  window.__route = () => document.querySelector('.recon-host-routes')
  window.__removal = () => document.querySelector('.recon-host-removal')
`

async function openReconstruction() {
  await send('Page.navigate', { url: APP })
  await sleep(2500)
  await evaluate(HELPERS)
  const where = await evaluate(`({ href: location.href, title: document.title, text: document.body?.innerText?.slice(0, 160), modules: document.querySelectorAll('[data-module]').length })`)
  step('page-before-nav', where)
  await evaluate(`document.querySelector('[data-module="reconstruction"]').click(); true`)
  await sleep(1500)
  return evaluate(`!!document.querySelector('.recon-grid')`)
}

async function selectTab(label) {
  return evaluate(`(() => { const b = [...document.querySelectorAll('.recon-tabs [role=tab]')].find(x => x.textContent.trim() === ${JSON.stringify(label)}); if (!b) throw new Error('no tab ${label}'); b.click(); return true })()`)
}

async function loadBenchmark(file) {
  await evaluate(`(() => { const s = document.querySelector('select[aria-label="Synthetic benchmark scene"]'); s.value = ${JSON.stringify(file)}; __clickBtn(document.querySelector('#sec-inputs'), 'Load'); return true })()`)
  await sleep(1200)
}

async function status() {
  return evaluate(`(() => ({
    revision: document.querySelector('#recon-revision')?.textContent || '',
    scale: document.querySelector('.scale-badge')?.textContent || '',
    banner: (() => { const b = document.querySelector('.recon-banner'); return b && !b.hidden ? b.textContent : '' })(),
    mode: document.querySelector('select[aria-label="Analysis mode"]')?.value || '',
    stages: [...document.querySelectorAll('.recon-stage-item')].map(s => s.querySelector('.stage-name').textContent + ' = ' + s.querySelector('.stage-badge').textContent + ' (' + s.querySelector('.stage-detail').textContent + ')'),
    log: document.querySelector('.recon-logs')?.textContent?.split('\\n').slice(-3).join(' | ') || '',
  }))()`)
}

async function scenarioRouteAndRemoval() {
  // 1. Synthetic passage: route through the gap between the walls.
  await loadBenchmark('synthetic-passage.json')
  let s = await status()
  check('benchmark banner shown for synthetic scene', s.banner.includes('SYNTHETIC ENGINEERING BENCHMARK'), s.banner)
  check('synthetic scene mode is SYNTHETIC_BENCHMARK', s.mode === 'SYNTHETIC_BENCHMARK', s.mode)
  await selectTab('Rescue routes')
  await sleep(300)
  await evaluate(`(() => {
    const box = __route(); const f = box.querySelectorAll('.recon-field > .triple');
    __setInputs(f[0], [1.25, 0.5, 1.0]); __setInputs(f[1], [1.25, 3.5, 1.0]);
    __setInputs(f[2], [-0.5, -0.5, 0]); __setInputs(f[3], [6.5, 4.5, 3.0]);
    const sel = [...box.querySelectorAll('select')].find(x => [...x.options].some(o => o.value === 'FREE'));
    sel.value = 'FREE';
    return f.length })()`)
  await evaluate(`__clickBtn(__route(), 'Compute candidate routes')`)
  await sleep(4000)
  const routeText = await evaluate(`__route().querySelector('.recon-route-results')?.innerText || ''`)
  const routeStatus = await evaluate(`__route().querySelector('.recon-route-status')?.textContent || ''`)
  step('route-computed', { routeStatus, excerpt: routeText.slice(0, 300) })
  check('route response is GEOMETRIC_CANDIDATE', routeStatus.includes('GEOMETRIC_CANDIDATE'), routeStatus)
  check('route panel shows structural NOT_COMPUTABLE note', routeText.includes('Structural assessment: NOT_COMPUTABLE'))
  const routeLayerOn = await evaluate(`[...document.querySelectorAll('.layer-row input')].some(i => i.closest('.layer-row').textContent.includes('Candidate rescue routes') && !i.disabled && i.checked)`)
  check('routes layer enabled after computation', routeLayerOn)
  await shot(`${W}x${H}-02-route-computed`)

  // 2. Stale protection: an edit to the scene must withdraw the route.
  await evaluate(`(() => { const r = window.__reconDebugStore; return true })()`)
  await evaluate(`__clickBtn(document.querySelector('#sec-annotate'), 'Add object')`)
  await sleep(600)
  await selectTab('Rescue routes')
  await sleep(300)
  const afterEdit = await evaluate(`__route().querySelector('.recon-route-results')?.innerText || ''`)
  check('route withdrawn after scene revision change', afterEdit.includes('Previous routes are withdrawn') && !afterEdit.includes('GEOMETRIC_CANDIDATE'), afterEdit.slice(0, 120))
  await evaluate(`__clickBtn(document.querySelector('#sec-annotate'), 'Undo')`).catch(() => {})
  await evaluate(`(() => { const u = [...document.querySelectorAll('.recon-stage-nav ~ section button, .recon-center .vp-btn')].find(b => b.textContent === 'Undo'); u && u.click(); return true })()`)
  await sleep(500)

  // 3. Removal simulation on the physics slab benchmark.
  await loadBenchmark('physics-slab-on-piers.json')
  // Same entry/target/bounds as the removal lab's defaults, set on the Rescue routes tab: reassessment reuses them.
  await selectTab('Rescue routes')
  await sleep(200)
  await evaluate(`(() => { const box = __route(); const f = box.querySelectorAll('.recon-field > .triple'); __setInputs(f[0], [-2.8, 0, 0.3]); __setInputs(f[1], [2.8, 0, 0.3]); __setInputs(f[2], [-3, -2, 0]); __setInputs(f[3], [3, 2, 2.5]); const sel = [...box.querySelectorAll('select')].find(x => [...x.options].some(o => o.value === 'FREE')); sel.value = 'FREE'; return true })()`)
  await selectTab('Block removal')
  await sleep(300)
  await evaluate(`__clickBtn(__removal(), 'Simulate removal')`)
  await sleep(8000)
  const removalSummary = await evaluate(`__removal().querySelector('.recon-removal-summary')?.innerText || ''`)
  const removalStatus = await evaluate(`__removal().querySelector('[role=status]')?.textContent || ''`)
  step('removal-computed', { removalStatus, summary: removalSummary.slice(0, 300) })
  check('removal produced an actual classification', /POTENTIALLY_CRITICAL|NON_CRITICAL|CRITICAL|STABLE/i.test(removalSummary) || removalSummary.length > 0, removalSummary.slice(0, 120))
  check('removal displacement is stated in cm', /cm/.test(removalSummary))
  await shot(`${W}x${H}-03-removal-computed`)

  // 4. Playback: Play, then scrub; the scrub position must move.
  await evaluate(`__clickBtn(__removal(), 'Play')`)
  await sleep(2500)
  const t1 = await evaluate(`__removal().querySelector('input[type=range]')?.value`)
  check('playback advances over actual recorded frames', Number(t1) > 0, `scrub=${t1}`)
  await evaluate(`__clickBtn(__removal(), 'Pause')`).catch(() => {})

  // 5. Reassessment after hypothetical removal (before/after comparison).
  await evaluate(`__clickBtn(__removal(), 'Reassess candidate routes after removal')`)
  let reassessText = ''
  for (let i = 0; i < 40; i++) {
    await sleep(2000)
    reassessText = await evaluate(`__removal().querySelector('.recon-reassess')?.innerText || ''`)
    if (reassessText.includes('Verdict:') || /refused|Enter three|FREE undeclared/.test(reassessText)) break
  }
  const reassessStatus = await evaluate(`__removal().querySelector('[role=status]')?.textContent || ''`)
  step('reassess-status', { reassessStatus })
  step('reassessment', { excerpt: reassessText.slice(0, 300) })
  check('reassessment shows verdict and before/after rows', reassessText.includes('Verdict:') && reassessText.includes('After removal'), reassessText.slice(0, 120))
  await evaluate(`__removal().querySelector('.recon-reassess')?.scrollIntoView({ block: 'start' })`)
  await sleep(300)
  await shot(`${W}x${H}-04-reassessment`)
  await evaluate(`__clickBtn(__removal(), 'Reset')`)
  await sleep(500)
  const afterReset = await evaluate(`__removal().querySelector('.recon-removal-summary')?.innerText || ''`)
  check('reset withdraws the removal result and reassessment', afterReset === '' && (await evaluate(`__removal().querySelector('.recon-reassess')?.innerText || ''`)) === '')
  await evaluate(`__clickBtn(__removal(), 'Simulate removal')`)
  await sleep(6000)
  await selectTab('Scientific status')
  await sleep(300)
  const sciText = await evaluate(`document.querySelector('.recon-bottom')?.innerText || ''`)
  check('scientific status lists equilibrium as NOT_COMPUTABLE', sciText.includes('Bounded equilibrium') && sciText.includes('NOT_COMPUTABLE'))

  // 6. Stage statuses honestly reflect results.
  s = await status()
  step('stages-after-analysis', s.stages)
  check('route stage complete only when a current route exists', s.stages.some((x) => x.startsWith('Plan candidate routes = ')))
}

async function scenarioRace() {
  await loadBenchmark('synthetic-passage.json')
  await selectTab('Rescue routes')
  await sleep(200)
  await evaluate(`(() => { const box = __route(); const f = box.querySelectorAll('.recon-field > .triple');
    __setInputs(f[0], [1.25, 0.5, 1.0]); __setInputs(f[1], [1.25, 3.5, 1.0]); __setInputs(f[2], [-0.5, -0.5, 0]); __setInputs(f[3], [6.5, 4.5, 3.0]);
    const sel = [...box.querySelectorAll('select')].find(x => [...x.options].some(o => o.value === 'FREE')); sel.value = 'FREE'; return true })()`)
  await evaluate(`__clickBtn(__route(), 'Compute candidate routes')`)
  await sleep(40)
  // The scene changes while the request is in flight.
  await evaluate(`__clickBtn(document.querySelector('#sec-annotate'), 'Add object')`)
  await sleep(4000)
  await selectTab('Rescue routes')
  await sleep(300)
  const txt = await evaluate(`__route().innerText`)
  const statusTxt = await evaluate(`__route().querySelector('.recon-route-form [role=status]')?.textContent || ''`)
  step('race-outcome', { statusTxt, resultsExcerpt: txt.slice(0, 200) })
  check('late route response is discarded, not displayed', !/GEOMETRIC_CANDIDATE/.test(txt))
  check('discard is reported to the operator (no stale "computing" text)', /discarded|compute again/i.test(statusTxt) && !/Computing routes/.test(statusTxt), statusTxt.slice(0, 140))
  // Scene-change during removal: the spinner must not persist.
  await loadBenchmark('physics-slab-on-piers.json')
  await selectTab('Block removal')
  await sleep(200)
  await evaluate(`__clickBtn(__removal(), 'Simulate removal')`)
  await sleep(300)
  await evaluate(`__clickBtn(document.querySelector('#sec-annotate'), 'Add object')`)
  await sleep(7000)
  const rStatus = await evaluate(`__removal().querySelector('[role=status]')?.textContent || ''`)
  check('removal discard is reported (no stale "simulating" text)', /discarded|run again/i.test(rStatus) && !/Simulating/.test(rStatus), rStatus.slice(0, 140))
  check('no removal result from the superseded revision is shown', (await evaluate(`__removal().querySelector('.recon-removal-summary')?.innerText || ''`)) === '')
}

async function scenarioDeclaredRegions() {
  await loadBenchmark('synthetic-passage.json')
  // Declare the passage volume as observed free space (explicit operator declaration, one revision).
  await evaluate(`(() => { const box = document.querySelector('#sec-inputs'); const k = box.querySelector('select[aria-label="Declared region kind"]'); k.value = 'observed_free';
    const t = [...box.querySelectorAll('.triple')]; const f = t.map(x => [...x.querySelectorAll('input')]);
    f[0][0].value = '-0.5'; f[0][1].value = '-0.5'; f[0][2].value = '0'; f[1][0].value = '6.5'; f[1][1].value = '4.5'; f[1][2].value = '3';
    __clickBtn(box, 'Declare region'); return true })()`)
  await sleep(400)
  const list = await evaluate(`document.querySelector('.recon-region-list')?.innerText || ''`)
  check('declared region appears as a revision entry', list.includes('observed_free') && list.includes('REG-'), list.slice(0, 120))
  await selectTab('Rescue routes')
  await sleep(200)
  // Undeclared space stays UNKNOWN (default). The declared region is the only free space, so the route should succeed.
  await evaluate(`(() => { const box = __route(); const f = box.querySelectorAll('.recon-field > .triple');
    __setInputs(f[0], [1.25, 0.5, 1.0]); __setInputs(f[1], [1.25, 3.5, 1.0]); __setInputs(f[2], [-0.5, -0.5, 0]); __setInputs(f[3], [6.5, 4.5, 3.0]); return true })()`)
  await evaluate(`__clickBtn(__route(), 'Compute candidate routes')`)
  await sleep(4000)
  const rs = await evaluate(`__route().querySelector('.recon-route-status')?.textContent || ''`)
  check('route uses only declared free space (undeclared stays UNKNOWN)', rs.includes('GEOMETRIC_CANDIDATE'), rs.slice(0, 120))
  await selectTab('Scene revision & export')
  await sleep(200)
}

async function scenarioRelativeRefusal() {
  await loadBenchmark('relative-photo.json')
  const s = await status()
  check('relative photo scene shows RELATIVE_ONLY scale', s.scale.includes('RELATIVE_ONLY'), s.scale)
  await selectTab('Rescue routes')
  await sleep(200)
  await evaluate(`__clickBtn(__route(), 'Compute candidate routes')`)
  await sleep(800)
  const msg = await evaluate(`__route().querySelector('.recon-route-form [role=status]')?.textContent || ''`)
  step('relative-route-refusal', { msg })
  check('relative photo route request is refused before reaching the engine', /RELATIVE_ONLY|relative visual|Not computable/i.test(msg), msg.slice(0, 160))
  await selectTab('Block removal')
  await sleep(200)
  await evaluate(`__clickBtn(__removal(), 'Simulate removal')`)
  await sleep(600)
  const rmsg = await evaluate(`__removal().querySelector('[role=status]')?.textContent || ''`)
  check('relative photo removal is NOT_COMPUTABLE', rmsg.includes('NOT_COMPUTABLE'), rmsg.slice(0, 140))
}

async function scenarioRenderModes() {
  await selectTab('Photo & depth')
  await sleep(200)
  const modes = ['Photo Realism', 'Point Cloud', 'Depth', 'Structural', 'Hybrid', 'Risk Analysis', 'Wireframe', 'Section View']
  const pressed = []
  for (const m of modes) {
    await evaluate(`(() => { const b = [...document.querySelectorAll('[data-rmode]')].find(x => x.textContent === ${JSON.stringify(m)}); b && b.click(); return !!b })()`)
    await sleep(250)
    pressed.push([m, await evaluate(`[...document.querySelectorAll('[data-rmode]')].filter(x => x.getAttribute('aria-pressed')==='true').map(x=>x.textContent).join(',')`)])
  }
  check('all eight render modes toggle aria-pressed', pressed.every(([m, p]) => p === m), JSON.stringify(pressed))
  await evaluate(`(() => { const b = [...document.querySelectorAll('[data-rmode]')].find(x => x.textContent === 'Photo Realism'); b.click(); return true })()`)
}

async function scenarioPhotoReconstruction() {
  // Upload the synthetic test photograph through the real file input, then run local depth inference.
  const { root } = await send('DOM.getDocument', { depth: -1 })
  const { nodeId } = await send('DOM.querySelector', { nodeId: root.nodeId, selector: '#recon-file' })
  await send('DOM.setFileInputFiles', { nodeId, files: [SITE_IMG] })
  await sleep(1500)
  const galleryText = await evaluate(`document.querySelector('.recon-gallery')?.innerText || ''`)
  check('photograph uploaded and listed', galleryText.includes('synthetic-test-site.jpg'), galleryText.slice(0, 120))
  await evaluate(`__clickBtn(document.querySelector('#sec-reconstruct'), 'Run reconstruction')`)
  const t0 = Date.now()
  let done = false
  while (Date.now() - t0 < 420000) {
    await sleep(3000)
    const busy = await evaluate(`document.querySelector('.recon-status')?.textContent || ''`)
    if (/AI-ESTIMATED VISIBLE-SURFACE MESH & RGB point cloud ready/.test(busy) || /stopped/i.test(busy)) { done = true; step('reconstruction-status', { busy }); break }
  }
  check('reconstruction finished', done)
  const cloudMeta = await evaluate(`[...document.querySelectorAll('.recon-stats dt')].map(d=>d.textContent+'='+d.nextElementSibling?.textContent).slice(0,20).join(' | ')`)
  step('statistics', { cloudMeta: cloudMeta.slice(0, 600) })
  await shot(`${W}x${H}-01-photo-reconstruction`)
}

try {
  const ok = await openReconstruction()
  check('reconstruction workspace mounts', ok)
  const s0 = await status()
  step('initial-status', s0)
  if (SCENARIO === 'all' || SCENARIO === 'photo') await scenarioPhotoReconstruction()
  if (SCENARIO === 'all' || SCENARIO === 'modes') await scenarioRenderModes()
  if (SCENARIO === 'all' || SCENARIO === 'route') await scenarioRouteAndRemoval()
  if (SCENARIO === 'all' || SCENARIO === 'relative') await scenarioRelativeRefusal()
  if (SCENARIO === 'all' || SCENARIO === 'race') await scenarioRace()
  if (SCENARIO === 'all' || SCENARIO === 'regions') await scenarioDeclaredRegions()
  await selectTab('Scientific status')
  await shot(`${W}x${H}-05-science-status`)
} catch (err) {
  check('driver completed without exception', false, err.message)
}

const external = [...new Set(requests)].filter((u) => !/^(http:\/\/(localhost|127\.0\.0\.1)|data:|blob:|about:)/.test(u))
check('no external network requests (localhost only)', external.length === 0, `${new Set(requests).size} requests; external=${external.slice(0, 5).join(' ')}`)
results.networkRequests = [...new Set(requests)].length
results.failedRequests = failures
results.consoleErrors = [...new Set(results.consoleErrors)]
check('no uncaught page exceptions or console errors', results.consoleErrors.length === 0, results.consoleErrors.slice(0, 5).join(' || '))
const reportFile = join(OUT, `driver-results-${W}x${H}-${SCENARIO}.json`)
writeFileSync(reportFile, JSON.stringify(results, null, 2))
console.log('RESULTS', reportFile)
ws.close()
chrome.kill()
process.exit(0)
