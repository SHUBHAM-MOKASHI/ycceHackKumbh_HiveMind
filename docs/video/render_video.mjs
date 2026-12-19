// Renders sub_surface_story.html frame by frame in headless Edge and writes JPEG frames.
//   node render_video.mjs <edge.exe> <framesDir> [fps=30] [--preview t1,t2,... | --range startS,endS]
// Then: python frames_to_mp4.py <framesDir> sub_surface_story.mp4 [fps]
import { spawn } from 'node:child_process'
import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { tmpdir } from 'node:os'

const [edge, outDir, fpsArg, flag, list] = process.argv.slice(2)
const fps = Number(fpsArg || 30)
const here = dirname(fileURLToPath(import.meta.url))
const page = pathToFileURL(join(here, 'sub_surface_story.html')).href + '?export=1'
const port = 9411
mkdirSync(outDir, { recursive: true })
const proc = spawn(edge, ['--headless=new', '--disable-gpu', '--no-first-run', `--remote-debugging-port=${port}`,
  `--user-data-dir=${join(tmpdir(), 'subsurface-video-edge')}`, '--window-size=1280,720', page], { stdio: 'ignore' })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let target
for (let i = 0; i < 80 && !target; i++) {
  try { target = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find((t) => t.type === 'page' && t.url.includes('sub_surface_story')) } catch {}
  if (!target) await sleep(250)
}
const ws = new WebSocket(target.webSocketDebuggerUrl)
await new Promise((r) => ws.addEventListener('open', r, { once: true }))
let id = 0; const pending = new Map()
ws.addEventListener('message', (ev) => { const m = JSON.parse(ev.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) } })
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })) })
const evaluate = async (expression) => {
  const r = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })
  if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description || r.result.exceptionDetails.text)
  return r.result.result.value
}
for (let i = 0; i < 60; i++) { if (await evaluate('typeof window.renderAt === "function"')) break; await sleep(250) }
console.log('info', JSON.stringify(await evaluate('JSON.stringify({...window.__info, seed: window.__info.seed()})')))

const grab = async (t) => {
  const url = await evaluate(`(window.renderAt(${t}), document.getElementById('c').toDataURL('image/jpeg', 0.92))`)
  return Buffer.from(url.slice(url.indexOf(',') + 1), 'base64')
}
try {
  if (flag === '--preview') {
    for (const t of list.split(',').map(Number)) writeFileSync(join(outDir, `preview_${String(t).padStart(6, '0')}.jpg`), await grab(t))
  } else {
    const n = Math.round(140 * fps)
    const [r0, r1] = flag === '--range' ? list.split(',').map((x) => Math.round(Number(x) * fps)) : [0, n]
    for (let f = r0; f < Math.min(r1, n); f++) {
      writeFileSync(join(outDir, `f${String(f).padStart(5, '0')}.jpg`), await grab(f / fps))
      if (f % 300 === 0) console.log(`frame ${f}/${n}`)
    }
  }
} finally { ws.close(); proc.kill() }
console.log('done', resolve(outDir))
