// Route layer for the reconstruction viewport. Self-contained: it builds a THREE.Group that the viewer
// attaches to its scene. Geometry comes only from scientific API waypoints. Nothing is invented here.
import * as THREE from 'three'

const COLOURS = Object.freeze({ selected: 0x22d3ee, alternative: 0x64748b, entry: 0x14b8a6, target: 0xf59e0b, bounds: 0xf59e0b })

export function createRouteLayer({ selectedColour = COLOURS.selected } = {}) {
  const group = new THREE.Group()
  group.name = 'routes'
  let cursor = null

  function disposeChildren() {
    while (group.children.length) {
      const child = group.children.pop()
      child.traverse((node) => {
        node.geometry?.dispose()
        if (node.material) (Array.isArray(node.material) ? node.material : [node.material]).forEach((m) => m.dispose())
      })
    }
    cursor = null
  }

  /**
   * candidates: API candidates (waypoints_m). entry/target: [x,y,z] or null. bounds: {min,max} or null.
   * Routes are drawn exactly as returned; the entry marker is the requested point, while the first
   * waypoint is the centre of the voxel the search actually started from.
   */
  function setRoutes({ candidates = [], selectedIndex = 0, entry = null, target = null, bounds = null } = {}) {
    disposeChildren()
    const diag = bounds
      ? new THREE.Vector3(...bounds.max).distanceTo(new THREE.Vector3(...bounds.min))
      : 1
    const marker = Math.max(0.02, diag * 0.012)

    candidates.forEach((c, i) => {
      if (!c.waypoints_m || c.waypoints_m.length < 2) return
      const pts = c.waypoints_m.map((p) => new THREE.Vector3(...p))
      const selected = i === selectedIndex
      const mat = new THREE.LineBasicMaterial({
        color: selected ? selectedColour : COLOURS.alternative,
        transparent: !selected,
        opacity: selected ? 1 : 0.6,
      })
      const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(pts), mat)
      line.name = `route-${i}`
      group.add(line)
    })
    if (entry) addMarker(entry, COLOURS.entry, marker, 'route-entry')
    if (target) addMarker(target, COLOURS.target, marker, 'route-target')
    if (bounds) {
      const box = new THREE.Box3(new THREE.Vector3(...bounds.min), new THREE.Vector3(...bounds.max))
      const helper = new THREE.Box3Helper(box, new THREE.Color(COLOURS.bounds))
      helper.name = 'route-bounds'
      group.add(helper)
    }
    if (candidates[selectedIndex]) {
      cursor = new THREE.Mesh(
        new THREE.SphereGeometry(marker * 0.8, 10, 8),
        new THREE.MeshBasicMaterial({ color: 0xffffff }),
      )
      cursor.name = 'route-cursor'
      cursor.visible = false
      group.add(cursor)
    }
  }

  function addMarker(position, colour, radius, name) {
    const m = new THREE.Mesh(new THREE.SphereGeometry(radius, 12, 8), new THREE.MeshBasicMaterial({ color: colour }))
    m.position.set(...position)
    m.name = name
    group.add(m)
  }

  function setCursor(point) {
    if (!cursor) return
    if (!point) {
      cursor.visible = false
      return
    }
    cursor.position.set(...point)
    cursor.visible = true
  }

  /**
   * Renders sampled structural route-assessment points along the route.
   * Colors strictly distinguish modeled feasibility from unevaluated/unknown:
   * - teal (#14B8A6): EVALUATED with multiplier >= 1 (modeled feasible under stated assumptions)
   * - red (#EF4444): INFEASIBLE_AT_SAMPLE or multiplier < 1
   * - slate (#64748B): NOT_COMPUTABLE (ground, ambiguous, or missing strength limit)
   */
  function setRouteStructure(samples = [], zFallback = 0.05, weakest = null) {
    const existing = group.getObjectByName('route-struct-samples')
    if (existing) {
      group.remove(existing)
      existing.traverse((node) => {
        node.geometry?.dispose()
        if (node.material) (Array.isArray(node.material) ? node.material : [node.material]).forEach((m) => m.dispose())
      })
    }
    if (!Array.isArray(samples) || !samples.length) return
    const sg = new THREE.Group()
    sg.name = 'route-struct-samples'
    for (let i = 0; i < samples.length; i++) {
      const s = samples[i]
      const cfgs = s.configurations ? Object.values(s.configurations).map((c) => c.multiplier).filter((v) => v != null) : []
      const m = cfgs.length ? Math.min(...cfgs) : (s.multiplier ?? s.min_multiplier ?? null)
      let color = 0x64748b
      if (s.status === 'INFEASIBLE_AT_SAMPLE' || (m !== null && m < 1)) color = 0xef4444
      else if (s.status === 'EVALUATED' && (m === null || m >= 1)) color = 0x14b8a6
      const isWeakest = weakest && (
        (weakest.limiting_waypoint != null && s.waypoint_index === weakest.limiting_waypoint) ||
        (weakest.segment_index != null && i === weakest.segment_index)
      )
      const dot = new THREE.Mesh(
        new THREE.SphereGeometry(isWeakest ? 0.095 : 0.045, 10, 8),
        new THREE.MeshBasicMaterial({ color: isWeakest ? 0xf59e0b : color }),
      )
      dot.position.set(s.x_m, s.y_m, s.z_m ?? zFallback)
      if (isWeakest) dot.name = 'weakest-segment-marker'
      sg.add(dot)
    }
    group.add(sg)
  }

  return {
    group,
    setRoutes,
    setRouteStructure,
    setCursor,
    clear() {
      disposeChildren()
    },
    dispose() {
      disposeChildren()
    },
  }
}
