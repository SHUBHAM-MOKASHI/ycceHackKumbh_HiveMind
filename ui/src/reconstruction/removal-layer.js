// Displacement layer for the viewport. Draws only what the Rapier run measured: arrows from each object's
// initial centre to its final centre. Colour comes from the simulated displacement and the 5 cm benchmark,
// never from object type, size or colour.
import * as THREE from 'three'

export const BENCHMARK_M = 0.05
const COLOURS = { critical: 0xef4444, moved: 0xf59e0b, still: 0x64748b }

export function createRemovalLayer() {
  const group = new THREE.Group()
  group.name = 'removal-displacement'

  function clear() {
    while (group.children.length) {
      const c = group.children.pop()
      c.traverse((n) => {
        n.geometry?.dispose()
        if (n.material) (Array.isArray(n.material) ? n.material : [n.material]).forEach((m) => m.dispose())
      })
    }
  }

  /** result: a removal result with initial_positions, final_poses and per_object_displacement_m. */
  function setDisplacement(result) {
    clear()
    if (!result || result.status !== 'OK') return
    for (const [id, d] of Object.entries(result.per_object_displacement_m)) {
      const a = result.initial_positions[id]
      const b = result.final_poses[id]?.position
      if (!a || !b) continue
      const from = new THREE.Vector3(...a)
      const to = new THREE.Vector3(...b)
      const len = from.distanceTo(to)
      if (len < 1e-3) continue // below 1 mm: not drawn as motion
      const colour = d > BENCHMARK_M ? COLOURS.critical : COLOURS.moved
      const arrow = new THREE.ArrowHelper(to.clone().sub(from).normalize(), from, len, colour, Math.min(0.15, len * 0.4), Math.min(0.08, len * 0.2))
      arrow.name = `displacement-${id}`
      group.add(arrow)
    }
  }

  return { group, setDisplacement, clear }
}

export function displacementClass(metres) {
  if (metres > BENCHMARK_M) return 'above-5cm'
  if (metres > 1e-3) return 'moved'
  return 'still'
}
