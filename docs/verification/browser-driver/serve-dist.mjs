// Static server for the production build (ui/dist) with /api proxied to the local FastAPI backend.
// Used only for offline verification of the built bundle. Binds to 127.0.0.1 only.
import { createServer, request as httpRequest } from 'node:http'
import { readFile } from 'node:fs/promises'
import { extname, join, normalize } from 'node:path'

const [, , DIST, PORT = '4180'] = process.argv
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.woff2': 'font/woff2', '.wasm': 'application/wasm' }

createServer(async (req, res) => {
  if (req.url.startsWith('/api/')) {
    const upstream = httpRequest({ host: '127.0.0.1', port: 8000, path: req.url, method: req.method, headers: req.headers }, (r) => {
      res.writeHead(r.statusCode, r.headers)
      r.pipe(res)
    })
    upstream.on('error', () => { res.writeHead(502); res.end('backend unavailable') })
    req.pipe(upstream)
    return
  }
  const path = decodeURIComponent(new URL(req.url, 'http://x').pathname)
  let file = normalize(join(DIST, path === '/' ? 'index.html' : path))
  if (!file.startsWith(normalize(DIST))) { res.writeHead(403); return res.end() }
  try {
    const body = await readFile(file)
    res.writeHead(200, { 'Content-Type': TYPES[extname(file)] || 'application/octet-stream' })
    res.end(body)
  } catch {
    // Fixtures live in dist/fixtures after build; unknown paths fall back to the app shell.
    try {
      const body = await readFile(join(DIST, 'index.html'))
      res.writeHead(200, { 'Content-Type': 'text/html' })
      res.end(body)
    } catch { res.writeHead(404); res.end() }
  }
}).listen(Number(PORT), '127.0.0.1', () => console.log(`serving ${DIST} on http://127.0.0.1:${PORT}`))
