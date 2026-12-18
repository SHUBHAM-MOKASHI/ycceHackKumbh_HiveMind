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

  function setCandidateRoute(candidate, { entry = null, target = null } = {}) {
    clearRoute()
    if (entry && Array.isArray(entry.pos)) {
      setEntryHoles([entry], entry.id)
    }
    if (target && Array.isArray(target.pos)) {
      const tGeo = new THREE.OctahedronGeometry(0.14, 0)
      const tMat = new THREE.MeshBasicMaterial({ color: TARGET_COLOUR })
      const tMesh = new THREE.Mesh(tGeo, tMat)
      tMesh.position.set(...target.pos)
      track(tMesh)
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

    // Waypoint nodes & direction indicators
    const wpGeo = new THREE.SphereGeometry(0.05, 8, 8)
    const wpMat = new THREE.MeshBasicMaterial({ color: NEUTRAL_ROUTE_COLOUR })
    for (const p of candidate.path) {
      const dot = new THREE.Mesh(wpGeo, wpMat)
      dot.position.set(p[0], p[1], p[2])
      track(dot)
    }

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
