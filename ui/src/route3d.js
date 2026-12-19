import * as THREE from 'three'
import { SEGMENT_RISK_LEVELS, sampleRouteTraversal } from './routing.js'

const NEUTRAL_ROUTE_COLOUR = '#22d3ee'
const ENTRY_RING_COLOUR = '#38bdf8'
const TARGET_COLOUR = '#f472b6'
const PREVIEW_MARKER_COLOUR = '#f8fafc'

const SEGMENT_COLOURS = {
  [SEGMENT_RISK_LEVELS.LOWER]: '#2a9d8f',
  [SEGMENT_RISK_LEVELS.ELEVATED]: '#f6aa1c',
  [SEGMENT_RISK_LEVELS.CRITICAL]: '#d62828',
  [SEGMENT_RISK_LEVELS.UNKNOWN]: '#8d99ae',
  [SEGMENT_RISK_LEVELS.SHORING_REQUIRED]: '#38bdf8',
}

/** Text label that always faces the camera and is drawn on top of the rubble. */
export function makeLabelSprite(text, { color = '#e2e8f0', background = 'rgba(15,23,42,0.85)', border = '#22d3ee', scale = 0.55 } = {}) {
  if (typeof document === 'undefined') return new THREE.Object3D() // no DOM (unit tests): no text
  const canvas = document.createElement('canvas')
  const ctx = canvas.getContext('2d')
  const font = '600 28px Inter, "Segoe UI", system-ui, sans-serif'
  ctx.font = font
  const w = Math.ceil(ctx.measureText(text).width) + 28
  canvas.width = w
  canvas.height = 46
  ctx.font = font
  ctx.fillStyle = background
  ctx.strokeStyle = border
  ctx.lineWidth = 3
  const r = 10
  ctx.beginPath()
  ctx.roundRect ? ctx.roundRect(1.5, 1.5, w - 3, 43, r) : ctx.rect(1.5, 1.5, w - 3, 43)
  ctx.fill()
  ctx.stroke()
  ctx.fillStyle = color
  ctx.textBaseline = 'middle'
  ctx.fillText(text, 14, 24)
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  const mat = new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true })
  const sprite = new THREE.Sprite(mat)
  sprite.scale.set((w / 46) * scale, scale, 1)
  sprite.renderOrder = 20
  sprite.userData.dispose = () => tex.dispose()
  return sprite
}

function polylineCurve(path) {
  const curve = new THREE.CurvePath()
  for (let i = 0; i < path.length - 1; i++) {
    const a = new THREE.Vector3(...path[i])
    const b = new THREE.Vector3(...path[i + 1])
    if (a.distanceTo(b) > 1e-6) curve.add(new THREE.LineCurve3(a, b))
  }
  return curve
}

/**
 * Manages 3D candidate extraction route visualization in z-up coordinates:
 * - Entry-hole rings
 * - Ordered waypoint line (never smoothed so validated path is preserved)
 * - Direction cones along segments
 * - Neutral traversal preview marker
 */
export function createRouteLayer(scene) {
  const group = new THREE.Group()
  group.name = 'route-layer'
  scene.add(group)

  const disposables = []
  let previewMarker = null
  let currentPath = []
  let hasRoute = false

  function track(obj) {
    group.add(obj)
    disposables.push(obj)
    return obj
  }

  function clearRoute() {
    for (const obj of disposables) {
      group.remove(obj)
      if (obj.geometry) obj.geometry.dispose()
      if (obj.material) obj.material.dispose()
      if (obj.userData?.dispose) obj.userData.dispose()
    }
    disposables.length = 0
    previewMarker = null
    currentPath = []
    hasRoute = false
  }

  function setEntryHoles(entries = [], selectedId = null) {
    // Entry rings are managed separately or cleared with route
    for (const entry of entries) {
      if (!entry || !Array.isArray(entry.pos) || entry.pos.length !== 3) continue
      const isSelected = entry.id === selectedId
      const geo = new THREE.TorusGeometry(isSelected ? 0.24 : 0.18, 0.025, 8, 24)
      const mat = new THREE.MeshBasicMaterial({
        color: isSelected ? '#ffffff' : ENTRY_RING_COLOUR,
      })
      const ring = new THREE.Mesh(geo, mat)
      ring.position.set(entry.pos[0], entry.pos[1], entry.pos[2])
      ring.userData.entryId = entry.id
      track(ring)
    }
  }

  function setCandidateRoute(candidate, { entry = null, target = null, clearanceM = null } = {}) {
    clearRoute()
    if (entry && Array.isArray(entry.pos)) {
      setEntryHoles([entry], entry.id)
      const lbl = makeLabelSprite('ENTRY', { border: ENTRY_RING_COLOUR })
      lbl.position.set(entry.pos[0], entry.pos[1], entry.pos[2] + 0.55)
      track(lbl)
    }
    if (target && Array.isArray(target.pos)) {
      const tGeo = new THREE.OctahedronGeometry(0.16, 0)
      const tMat = new THREE.MeshBasicMaterial({ color: TARGET_COLOUR, depthTest: false, transparent: true })
      const tMesh = new THREE.Mesh(tGeo, tMat)
      tMesh.renderOrder = 15
      tMesh.position.set(...target.pos)
      track(tMesh)
      const lbl = makeLabelSprite(target.label || 'TARGET', { border: TARGET_COLOUR })
      lbl.position.set(target.pos[0], target.pos[1], target.pos[2] + 0.4)
      track(lbl)
    }

    if (!candidate || !candidate.canRenderPath || candidate.path.length < 2) {
      return
    }

    currentPath = candidate.path
    hasRoute = true

    // Render ordered waypoints (never smoothed)
    if (Array.isArray(candidate.segments) && candidate.segments.length === candidate.path.length - 1) {
      for (let i = 0; i < candidate.path.length - 1; i++) {
        const seg = candidate.segments[i]
        const color = SEGMENT_COLOURS[seg?.risk] || NEUTRAL_ROUTE_COLOUR
        const geo = new THREE.BufferGeometry().setFromPoints([
          new THREE.Vector3(...candidate.path[i]),
          new THREE.Vector3(...candidate.path[i + 1]),
        ])
        const mat = new THREE.LineBasicMaterial({ color })
        track(new THREE.Line(geo, mat))
      }
    } else {
      const pts = candidate.path.map((p) => new THREE.Vector3(p[0], p[1], p[2]))
      const geo = new THREE.BufferGeometry().setFromPoints(pts)
      const mat = new THREE.LineBasicMaterial({ color: NEUTRAL_ROUTE_COLOUR })
      track(new THREE.Line(geo, mat))
    }

    // Solid tube along the validated waypoints (straight segments, not smoothed), plus an
    // x-ray copy drawn through the rubble so the path stays visible inside cavities.
    const curve = polylineCurve(candidate.path)
    const segs = Math.max(8, candidate.path.length * 4)
    const tube = new THREE.Mesh(
      new THREE.TubeGeometry(curve, segs, 0.09, 12, false),
      new THREE.MeshBasicMaterial({ color: '#67e8f9' }),
    )
    track(tube)
    const xray = new THREE.Mesh(
      new THREE.TubeGeometry(curve, segs, 0.09, 12, false),
      new THREE.MeshBasicMaterial({ color: '#67e8f9', transparent: true, opacity: 0.85, depthTest: false }),
    )
    xray.renderOrder = 10
    track(xray)
    // Rescuer clearance envelope: the radius the planner kept free of rubble along the path.
    if (Number.isFinite(clearanceM) && clearanceM > 0) {
      const env = new THREE.Mesh(
        new THREE.TubeGeometry(curve, segs, clearanceM, 16, false),
        new THREE.MeshBasicMaterial({ color: NEUTRAL_ROUTE_COLOUR, transparent: true, opacity: 0.16, depthWrite: false, depthTest: false }),
      )
      env.renderOrder = 9
      track(env)
    }

    // Direction arrows every ~0.5 m
    const total = curve.getLength()
    const n = Math.max(1, Math.floor(total / 0.5))
    const coneGeo = new THREE.ConeGeometry(0.13, 0.28, 12)
    for (let k = 1; k <= n; k++) {
      const u = Math.min(0.999, k / (n + 1))
      const pos = curve.getPointAt(u)
      const tan = curve.getTangentAt(u)
      const cone = new THREE.Mesh(coneGeo.clone(), new THREE.MeshBasicMaterial({ color: '#f8fafc', depthTest: false, transparent: true }))
      cone.renderOrder = 12
      cone.position.copy(pos)
      cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), tan.normalize())
      track(cone)
    }
    coneGeo.dispose()

    // Neutral preview marker at start
    const prevGeo = new THREE.SphereGeometry(0.09, 12, 12)
    const prevMat = new THREE.MeshBasicMaterial({ color: PREVIEW_MARKER_COLOUR })
    previewMarker = new THREE.Mesh(prevGeo, prevMat)
    previewMarker.position.set(...candidate.path[0])
    previewMarker.visible = false
    track(previewMarker)
  }

  function setPreviewProgress(progress01, visible = true) {
    if (!previewMarker || currentPath.length < 2) return
    const pos = sampleRouteTraversal(currentPath, progress01)
    if (!pos) return
    previewMarker.position.set(pos[0], pos[1], pos[2])
    previewMarker.visible = visible
  }

  function setVisible(visible) {
    group.visible = Boolean(visible)
  }

  function dispose() {
    clearRoute()
    scene.remove(group)
  }

  return {
    setEntryHoles,
    setCandidateRoute,
    setPreviewProgress,
    clear: clearRoute,
    setVisible,
    hasRoute: () => hasRoute,
    waypointCount: () => currentPath.length,
    dispose,
  }
}
