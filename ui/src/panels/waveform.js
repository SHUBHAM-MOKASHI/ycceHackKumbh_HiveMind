import { downsampleWaveform } from '../detection.js'

function el(tag, className, text) {
  const node = document.createElement(tag)
  if (className) node.className = className
  if (text !== undefined && text !== null) node.textContent = String(text)
  return node
}

/**
 * Renders one <canvas> strip per sensor channel with consistent time alignment
 * and backend-provided arrival markers (never inventing peaks or arrivals).
 */
export function renderWaveformPanel(root, normalizedDetection) {
  root.replaceChildren()

  const channels = normalizedDetection?.channels || []
  if (channels.length === 0) {
    root.append(el('p', 'small muted', 'No waveform preview available. Run detection to view channels.'))
    return () => {}
  }

  const fs = normalizedDetection.fs
  const maxSamples = channels.reduce((m, c) => Math.max(m, c.samples.length), 0)
  const durationS = fs && maxSamples > 0 ? maxSamples / fs : null

  const headerNote = durationS !== null
    ? `Sample rate: ${fs} Hz · Window: ${durationS.toFixed(3)} s`
    : 'Sample rate unavailable — horizontal axis shown in sample index.'
  root.append(el('p', 'small muted', headerNote))

  const canvases = []
  for (const ch of channels) {
    const strip = el('div', 'waveform-strip')
    const meta = el('div', 'waveform-meta')
    const left = el('span', 'block-id small', ch.sensorId)
    const rightParts = []
    if (ch.arrivalS !== null) rightParts.push(`t_arr = ${ch.arrivalS.toFixed(4)} s`)
    if (ch.snrDb !== null) rightParts.push(`SNR = ${ch.snrDb.toFixed(1)} dB`)
    if (ch.quality) rightParts.push(ch.quality)
    const right = el('span', 'small muted', rightParts.join(' · ') || (ch.empty ? 'Missing channel' : 'No arrival'))
    meta.append(left, right)
    strip.append(meta)

    if (ch.empty) {
      strip.append(el('p', 'small status-warn', 'Empty / missing channel data'))
    } else {
      const canvas = document.createElement('canvas')
      canvas.className = 'waveform-canvas'
      canvas.height = 48
      strip.append(canvas)
      canvases.push({ canvas, ch })
    }
    root.append(strip)
  }

  function drawAll() {
    for (const { canvas, ch } of canvases) {
      const width = Math.max(200, canvas.clientWidth || 260)
      const height = 48
      if (canvas.width !== width) canvas.width = width
      const ctx = canvas.getContext('2d')
      if (!ctx) continue

      ctx.clearRect(0, 0, width, height)
      ctx.fillStyle = '#0d1117'
      ctx.fillRect(0, 0, width, height)

      // Zero-amplitude baseline
      ctx.strokeStyle = '#252c38'
      ctx.lineWidth = 1
      ctx.beginPath()
      ctx.moveTo(0, height / 2)
      ctx.lineTo(width, height / 2)
      ctx.stroke()

      const pts = downsampleWaveform(ch.samples, width)
      let maxAbs = 0
      for (const v of pts) {
        const a = Math.abs(v)
        if (a > maxAbs) maxAbs = a
      }
      const scale = maxAbs > 0 ? (height * 0.42) / maxAbs : 1

      ctx.strokeStyle = '#38bdf8'
      ctx.lineWidth = 1.2
      ctx.beginPath()
      for (let i = 0; i < pts.length; i++) {
        const x = pts.length > 1 ? (i / (pts.length - 1)) * width : 0
        const y = height / 2 - pts[i] * scale
        if (i === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
      }
      ctx.stroke()

      // Backend-provided arrival marker
      if (ch.arrivalS !== null && durationS && durationS > 0) {
        const frac = ch.arrivalS / durationS
        if (frac >= 0 && frac <= 1) {
          const ax = frac * width
          ctx.strokeStyle = '#f6aa1c'
          ctx.lineWidth = 1.5
          ctx.beginPath()
          ctx.moveTo(ax, 0)
          ctx.lineTo(ax, height)
          ctx.stroke()
        }
      }
    }
  }

  drawAll()

  let observer = null
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(drawAll)
    observer.observe(root)
  }

  return () => {
    if (observer) observer.disconnect()
  }
}
