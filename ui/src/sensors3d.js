import * as THREE from 'three'
import { SENSOR_AVAILABILITY, hasValidatedCurrentPosition } from './contracts.js'

const SENSOR_COLOURS = {
  [SENSOR_AVAILABILITY.ACTIVE]: '#38bdf8',
  [SENSOR_AVAILABILITY.DEGRADED]: '#f6aa1c',
}

/**
 * Manages 3D sensor cone markers in the z-up Three.js scene.
 *
 * Safety invariants:
 * - Only sensors with validated current positions (`hasValidatedCurrentPosition`) are plotted.
 * - Unreachable/unknown sensors or unvalidated original coordinates are never plotted as 3D markers.
 */
export function createSensorLayer(scene) {
  const group = new THREE.Group()
  group.name = 'sensors-layer'
  scene.add(group)

  const coneGeometry = new THREE.ConeGeometry(0.12, 0.28, 12)
  // ConeGeometry is Y-up by default; rotate -90 deg around X so tip points down (-Z) onto rubble surface
  coneGeometry.rotateX(-Math.PI / 2)

  const materials = {
    [SENSOR_AVAILABILITY.ACTIVE]: new THREE.MeshStandardMaterial({
      color: SENSOR_COLOURS[SENSOR_AVAILABILITY.ACTIVE],
      roughness: 0.4,
    }),
    [SENSOR_AVAILABILITY.DEGRADED]: new THREE.MeshStandardMaterial({
      color: SENSOR_COLOURS[SENSOR_AVAILABILITY.DEGRADED],
      roughness: 0.4,
    }),
  }

  const meshes = []
  let plottedSensors = []

  function clear() {
    for (const mesh of meshes) {
      group.remove(mesh)
      if (mesh.userData.ring) {
        mesh.userData.ring.geometry.dispose()
        mesh.userData.ring.material.dispose()
      }
    }
    meshes.length = 0
    plottedSensors = []
  }

  function setSensors(sensors = []) {
    clear()
    for (const sensor of sensors) {
      if (!hasValidatedCurrentPosition(sensor)) continue
      if (
        sensor.availability === SENSOR_AVAILABILITY.UNREACHABLE ||
        sensor.availability === SENSOR_AVAILABILITY.UNKNOWN
      ) {
        continue
      }

      const mat =
        materials[sensor.availability] || materials[SENSOR_AVAILABILITY.ACTIVE]
      const mesh = new THREE.Mesh(coneGeometry, mat)
      mesh.position.set(sensor.currentPos[0], sensor.currentPos[1], sensor.currentPos[2] + 0.14)
      mesh.userData.sensorId = sensor.id
      mesh.userData.sensor = sensor

      if (sensor.positionUncertaintyM && sensor.positionUncertaintyM > 0) {
        const ringGeo = new THREE.RingGeometry(
          Math.max(0.05, sensor.positionUncertaintyM - 0.02),
          sensor.positionUncertaintyM,
          24,
        )
        const ringMat = new THREE.MeshBasicMaterial({
          color: '#f6aa1c',
          side: THREE.DoubleSide,
          transparent: true,
          opacity: 0.65,
        })
        const ring = new THREE.Mesh(ringGeo, ringMat)
        ring.position.set(0, 0, -0.13)
        mesh.add(ring)
        mesh.userData.ring = ring
      }

      group.add(mesh)
      meshes.push(mesh)
      plottedSensors.push(sensor)
    }
  }

  function setVisible(visible) {
    group.visible = Boolean(visible)
  }

  function pick(ndc, camera) {
    if (!group.visible || meshes.length === 0) return null
    const raycaster = new THREE.Raycaster()
    raycaster.setFromCamera(ndc, camera)
    const hits = raycaster.intersectObjects(meshes, false)
    return hits.length > 0 ? hits[0].object.userData.sensorId : null
  }

  function dispose() {
    clear()
    scene.remove(group)
    coneGeometry.dispose()
    for (const m of Object.values(materials)) m.dispose()
  }

  return {
    setSensors,
    clear,
    setVisible,
    pick,
    plottedCount: () => plottedSensors.length,
    dispose,
  }
}
