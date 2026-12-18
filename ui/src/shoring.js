import * as THREE from 'three'

// Clearly distinguish recommended supports (dashed/translucent cyan) from simulated props (solid slate)
const RECOMMENDED_COLOUR = '#38bdf8'
const SIMULATED_COLOUR = '#cbd5e1'
const UP_AXIS = new THREE.Vector3(0, 1, 0)

/**
 * Renders shoring prop cylinders between `base` and `top` in z-up coordinates.
 * Never places props at arbitrary coordinates.
 */
export function createShoringLayer(scene) {
  const group = new THREE.Group()
  group.name = 'shoring-layer'
  scene.add(group)

  const meshes = []

  function clear() {
    for (const m of meshes) {
      group.remove(m)
      m.geometry.dispose()
      m.material.dispose()
    }
    meshes.length = 0
  }

  function setProps(props = [], { simulated = false } = {}) {
    clear()
    for (const prop of props) {
      if (!prop || !prop.base || !prop.top) continue
      const p0 = new THREE.Vector3(...prop.base)
      const p1 = new THREE.Vector3(...prop.top)
      const delta = new THREE.Vector3().subVectors(p1, p0)
      const len = delta.length()
      if (len <= 0.01) continue

      const geo = new THREE.CylinderGeometry(0.06, 0.06, len, 12)
      const isSim = simulated || prop.status === 'simulated'
      const mat = new THREE.MeshStandardMaterial({
        color: isSim ? SIMULATED_COLOUR : RECOMMENDED_COLOUR,
        roughness: 0.5,
        transparent: !isSim,
        opacity: isSim ? 0.95 : 0.65,
      })

      const mesh = new THREE.Mesh(geo, mat)
      mesh.position.copy(p0).addScaledVector(delta, 0.5)
      mesh.quaternion.setFromUnitVectors(UP_AXIS, delta.clone().normalize())
      mesh.userData.propId = prop.id
      group.add(mesh)
      meshes.push(mesh)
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
    setProps,
    clear,
    setVisible,
    plottedCount: () => meshes.length,
    dispose,
  }
}
