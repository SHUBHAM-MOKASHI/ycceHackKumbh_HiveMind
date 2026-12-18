import * as THREE from 'three'

// Distinct from structural risk colours (Design system survivor candidate violet)
const SOURCE_COLOUR = '#A78BFA'
const ELLIPSOID_COLOUR = '#A78BFA'

/**
 * Manages 3D source localization visualization:
 * - Likelihood cloud (THREE.Points)
 * - Uncertainty ellipsoid (scaled/oriented sphere wireframe)
 * - Estimated source marker (only when decision === SURVIVOR CANDIDATE)
 */
export function createDetectionLayer(scene) {
  const group = new THREE.Group()
  group.name = 'detection-layer'
  scene.add(group)

  let cloudPoints = null
  let ellipsoidMesh = null
  let estimateMarker = null

  function clear() {
    if (cloudPoints) {
      group.remove(cloudPoints)
      cloudPoints.geometry.dispose()
      cloudPoints.material.dispose()
      cloudPoints = null
    }
    if (ellipsoidMesh) {
      group.remove(ellipsoidMesh)
      ellipsoidMesh.geometry.dispose()
      ellipsoidMesh.material.dispose()
      ellipsoidMesh = null
    }
    if (estimateMarker) {
      group.remove(estimateMarker)
      estimateMarker.geometry.dispose()
      estimateMarker.material.dispose()
      estimateMarker = null
    }
  }

  function setDetection(normalizedDetection) {
    clear()
    if (!normalizedDetection || !normalizedDetection.estimate) return

    const { estimate, cloud } = normalizedDetection

    // Estimated source marker (relative likelihood centre, not a certified pin)
    const markerGeo = new THREE.SphereGeometry(0.14, 16, 16)
    const markerMat = new THREE.MeshBasicMaterial({ color: SOURCE_COLOUR })
    estimateMarker = new THREE.Mesh(markerGeo, markerMat)
    estimateMarker.position.set(...estimate.pos)
    group.add(estimateMarker)

    // Uncertainty ellipsoid
    if (estimate.ellipsoidAxes) {
      const ellGeo = new THREE.SphereGeometry(1, 20, 14)
      const ellMat = new THREE.MeshBasicMaterial({
        color: ELLIPSOID_COLOUR,
        wireframe: true,
        transparent: true,
        opacity: 0.45,
      })
      ellipsoidMesh = new THREE.Mesh(ellGeo, ellMat)
      ellipsoidMesh.position.set(...estimate.pos)
      ellipsoidMesh.scale.set(...estimate.ellipsoidAxes)
      ellipsoidMesh.quaternion.set(...estimate.ellipsoidQuat)
      group.add(ellipsoidMesh)
    }

    // Likelihood cloud
    if (Array.isArray(cloud) && cloud.length > 0) {
      const positions = new Float32Array(cloud.length * 3)
      const colors = new Float32Array(cloud.length * 3)
      const baseColor = new THREE.Color(ELLIPSOID_COLOUR)

      let maxW = 0
      for (const pt of cloud) {
        if (pt.weight > maxW) maxW = pt.weight
      }
      const norm = maxW > 0 ? maxW : 1

      for (let i = 0; i < cloud.length; i++) {
        const pt = cloud[i]
        positions[i * 3] = pt.pos[0]
        positions[i * 3 + 1] = pt.pos[1]
        positions[i * 3 + 2] = pt.pos[2]

        const intensity = 0.25 + 0.75 * Math.max(0, Math.min(1, pt.weight / norm))
        colors[i * 3] = baseColor.r * intensity
        colors[i * 3 + 1] = baseColor.g * intensity
        colors[i * 3 + 2] = baseColor.b * intensity
      }

      const geo = new THREE.BufferGeometry()
      geo.setAttribute('position', new THREE.BufferAttribute(positions, 3))
      geo.setAttribute('color', new THREE.BufferAttribute(colors, 3))

      const mat = new THREE.PointsMaterial({
        size: 0.12,
        vertexColors: true,
        transparent: true,
        opacity: 0.85,
      })
      cloudPoints = new THREE.Points(geo, mat)
      group.add(cloudPoints)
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
    setDetection,
    clear,
    setVisible,
    hasEstimate: () => estimateMarker !== null,
    hasCloud: () => cloudPoints !== null,
    hasEllipsoid: () => ellipsoidMesh !== null,
    dispose,
  }
}
