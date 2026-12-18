import * as THREE from 'three'

// Distinct from detection cloud (#c084fc/#e879f9) and structural block colours
const FORCE_COLOUR = 0xfb923c
// Visual scaling: 1.0 m arrow per 2000 N (clamped to [0.3, 2.5] m)
export const FORCE_SCALE_N_PER_M = 2000

/**
 * Renders backend-provided 3D force vectors in the z-up Three.js scene.
 * Scalar-only forces without a direction vector are never fabricated as 3D arrows.
 */
export function createForceLayer(scene) {
  const group = new THREE.Group()
  group.name = 'forces-layer'
  scene.add(group)

  const arrows = []

  function clear() {
    for (const arrow of arrows) {
      group.remove(arrow)
      arrow.dispose()
    }
    arrows.length = 0
  }

  function setForces(forces = []) {
    clear()
    for (const f of forces) {
      if (!f || !f.hasVector) continue
      const dir = new THREE.Vector3(f.dir[0], f.dir[1], f.dir[2])
      if (dir.lengthSq() === 0) continue
      dir.normalize()

      const origin = new THREE.Vector3(f.pos[0], f.pos[1], f.pos[2])
      const mag = f.magnitudeN !== null ? f.magnitudeN : FORCE_SCALE_N_PER_M
      const length = Math.max(0.3, Math.min(2.5, Math.abs(mag) / FORCE_SCALE_N_PER_M))

      const arrow = new THREE.ArrowHelper(dir, origin, length, FORCE_COLOUR, 0.2, 0.1)
      arrow.userData.forceId = f.id
      group.add(arrow)
      arrows.push(arrow)
    }
  }

  function setVisible(visible) {
    group.visible = Boolean(visible)
  }

  function dispose() {
    clear()
    scene.remove(group)
  }

  return {
    setForces,
    clear,
    setVisible,
    plottedCount: () => arrows.length,
    dispose,
  }
}
