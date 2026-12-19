import * as THREE from 'three'
import { makeLabelSprite } from './route3d.js'

// Opening status colours: passable for a 0.3 m-radius rescuer, uncertain, too narrow.
export const OPENING_COLOURS = { PASSABLE: '#22c55e', UNCERTAIN: '#f6aa1c', TOO_NARROW: '#ef4444' }

// Cavities smaller than this are one-voxel slivers along block edges; they are listed in the
// panel but not labelled in 3D.
export const MIN_LABEL_VOLUME_M3 = 0.1

const fmtPct = (f) => (typeof f === 'number' ? `${Math.round(f * 100)}%` : '?')

/**
 * Cavities and openings from /extract-voids in z-up coordinates:
 * - one ring per opening, facing along its outward normal, coloured by status;
 * - one label per cavity at its centroid (volume and share a rescuer can reach).
 * Cavity shapes themselves are not drawn: the API returns summaries, not voxels.
 */
export function createVoidsLayer(scene) {
  const group = new THREE.Group()
  group.name = 'voids-layer'
  scene.add(group)
  const owned = []

  const track = (obj) => {
    group.add(obj)
    owned.push(obj)
    return obj
  }

  function clear() {
    for (const o of owned) {
      group.remove(o)
      o.geometry?.dispose()
      o.material?.dispose()
      o.userData?.dispose?.()
    }
    owned.length = 0
  }

  function setVoids(voids) {
    clear()
    if (!voids) return
    for (const o of voids.openings || []) {
      if (!Array.isArray(o.centroid) || !Array.isArray(o.normal)) continue
      const size = Math.max(0.2, Math.min(0.9, Math.sqrt(o.area_m2 || 0.1) / 2))
      const colour = OPENING_COLOURS[o.status] || '#94a3b8'
      const ring = track(new THREE.Mesh(
        new THREE.TorusGeometry(size, 0.035, 8, 40),
        new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.9 }),
      ))
      ring.position.set(...o.centroid)
      ring.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), new THREE.Vector3(...o.normal).normalize())
      const disc = track(new THREE.Mesh(
        new THREE.CircleGeometry(size, 40),
        new THREE.MeshBasicMaterial({ color: colour, transparent: true, opacity: 0.18, side: THREE.DoubleSide, depthWrite: false }),
      ))
      disc.position.copy(ring.position)
      disc.quaternion.copy(ring.quaternion)
    }
    for (const c of voids.cavities || []) {
      if (!Array.isArray(c.centroid) || !(c.volume_m3 >= MIN_LABEL_VOLUME_M3)) continue
      const reach = c.accessible_fraction != null ? ` · ${fmtPct(c.accessible_fraction)} reachable` : ''
      const lbl = track(makeLabelSprite(`${c.id.replace('cavity_', 'Void ')} · ${Number(c.volume_m3).toFixed(1)} m³${reach}`, {
        border: '#a78bfa', scale: 0.36,
      }))
      lbl.position.set(c.centroid[0], c.centroid[1], (c.bbox?.[1]?.[2] ?? c.centroid[2]) + 0.8)
    }
  }

  return {
    setVoids,
    clear,
    setVisible: (v) => { group.visible = Boolean(v) },
    dispose: () => { clear(); scene.remove(group) },
  }
}
