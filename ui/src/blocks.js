import * as THREE from 'three'

// Design system semantic risk colours
export const RISK_COLOURS = {
  RED: '#EF4444',
  AMBER: '#F59E0B',
  GREEN: '#14B8A6',
  UNKNOWN: '#64748B',
}

export const TRANSPARENT_OPACITY = 0.3
const OUTLINE_COLOUR = '#ffffff'

function getBlockRisk(block) {
  return block.risk ?? block.demoRisk ?? 'UNKNOWN'
}

function validateBlock(block) {
  if (typeof block.id !== 'string' || block.id.length === 0) {
    throw new Error('Block is missing a string id')
  }
  if (!Array.isArray(block.dims) || block.dims.length !== 3) {
    throw new Error(`Block ${block.id}: dims must be [x, y, z]`)
  }
  if (!Array.isArray(block.pos) || block.pos.length !== 3) {
    throw new Error(`Block ${block.id}: pos must be [x, y, z]`)
  }
  if (!Array.isArray(block.quat) || block.quat.length !== 4) {
    throw new Error(`Block ${block.id}: quat must be [x, y, z, w]`)
  }
  const risk = getBlockRisk(block)
  if (!Object.hasOwn(RISK_COLOURS, risk)) {
    throw new Error(`Block ${block.id}: unknown risk "${risk}"`)
  }
}

/**
 * Converts a pointer event to normalised device coordinates relative to `element`
 * (the canvas), not the browser window.
 */
export function ndcFromEvent(event, element) {
  const rect = element.getBoundingClientRect()
  return new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1,
  )
}

/**
 * Builds one mesh per block and owns selection, outline, visibility, transparency,
 * picking, removal fade, pose animation, recolouring, and scene reset.
 */
export function createBlockSet(scene, blockData) {
  const materials = {}
  for (const [risk, hex] of Object.entries(RISK_COLOURS)) {
    materials[risk] = new THREE.MeshStandardMaterial({
      color: hex,
      roughness: 0.75,
      metalness: 0.0,
    })
  }

  let globalVisible = true
  let globalTransparent = false

  const entries = new Map()
  for (const block of blockData) {
    validateBlock(block)
    if (entries.has(block.id)) {
      throw new Error(`Duplicate block id ${block.id}`)
    }
    const initialRisk = getBlockRisk(block)
    const geometry = new THREE.BoxGeometry(...block.dims)
    const mesh = new THREE.Mesh(geometry, materials[initialRisk])
    mesh.position.set(...block.pos)
    mesh.quaternion.set(...block.quat) // THREE.Quaternion.set takes x, y, z, w
    mesh.userData.id = block.id
    scene.add(mesh)
    entries.set(block.id, {
      block: { ...block },
      mesh,
      initialPos: [...block.pos],
      initialQuat: [...block.quat],
      initialRisk,
      currentRisk: initialRisk,
      fadeMaterial: null,
      fadeOpacity: 1,
      removed: false,
    })
  }

  const raycaster = new THREE.Raycaster()
  let selectedId = null
  let outline = null

  function clearOutline() {
    if (!outline) return
    outline.parent?.remove(outline)
    outline.geometry.dispose()
    outline.material.dispose()
    outline = null
  }

  function select(id) {
    if (id === selectedId) return
    clearOutline()
    selectedId = null
    if (id === null || id === undefined) return
    const entry = entries.get(id)
    if (!entry) throw new Error(`Cannot select unknown block ${id}`)
    // Hidden (toggled off, or removed by a simulation) blocks can never become the selection.
    if (!entry.mesh.visible) return
    const edges = new THREE.EdgesGeometry(entry.mesh.geometry)
    const material = new THREE.LineBasicMaterial({ color: OUTLINE_COLOUR })
    outline = new THREE.LineSegments(edges, material)
    entry.mesh.add(outline)
    selectedId = id
  }

  function setVisible(visible) {
    globalVisible = visible
    for (const entry of entries.values()) {
      entry.mesh.visible = visible && !entry.removed
    }
    if (!visible) select(null)
  }

  /** Applies the global transparency toggle and any per-block fade to one material. */
  function applyOpacity(material, fadeOpacity) {
    const translucent = fadeOpacity < 1 || globalTransparent
    material.transparent = translucent
    material.opacity = globalTransparent ? Math.min(fadeOpacity, TRANSPARENT_OPACITY) : fadeOpacity
    material.depthWrite = !translucent
    material.needsUpdate = true
  }

  function setTransparent(transparent) {
    globalTransparent = Boolean(transparent)
    for (const material of Object.values(materials)) {
      applyOpacity(material, 1)
    }
    // Blocks that were faded by a removal animation own a private material; keep them in step too.
    for (const entry of entries.values()) {
      if (entry.fadeMaterial) applyOpacity(entry.fadeMaterial, entry.fadeOpacity)
    }
  }

  /** Sets fade opacity (0..1) on a single block without altering other blocks. */
  function setBlockOpacity(id, opacity) {
    const entry = entries.get(id)
    if (!entry) return
    const clamped = Math.max(0, Math.min(1, opacity))
    if (clamped <= 0) {
      entry.removed = true
      entry.mesh.visible = false
      if (selectedId === id) select(null)
      return
    }
    entry.removed = false
    entry.mesh.visible = globalVisible
    entry.fadeOpacity = clamped
    if (!entry.fadeMaterial) {
      entry.fadeMaterial = materials[entry.currentRisk].clone()
      entry.mesh.material = entry.fadeMaterial
    }
    applyOpacity(entry.fadeMaterial, clamped)
  }

  /** Applies interpolated poses (Map<id, {pos, quat}>) to existing meshes without recreation. */
  function applyPoses(poses) {
    if (!poses) return
    for (const [id, pose] of poses.entries()) {
      const entry = entries.get(id)
      if (!entry || entry.removed) continue
      entry.mesh.position.set(pose.pos[0], pose.pos[1], pose.pos[2])
      entry.mesh.quaternion.set(pose.quat[0], pose.quat[1], pose.quat[2], pose.quat[3])
    }
  }

  /** Applies updated structural risk classifications (Map<id, risk>) to meshes. */
  function applyRisks(riskMap) {
    if (!riskMap) return
    for (const [id, risk] of riskMap.entries()) {
      const entry = entries.get(id)
      if (!entry || !Object.hasOwn(RISK_COLOURS, risk)) continue
      entry.currentRisk = risk
      entry.block.risk = risk
      if (entry.fadeMaterial) {
        entry.fadeMaterial.color.set(RISK_COLOURS[risk])
      } else {
        entry.mesh.material = materials[risk]
      }
    }
  }

  /** Restores all blocks to their original positions, orientations, visibility, and risk colours. */
  function resetAll() {
    for (const entry of entries.values()) {
      entry.removed = false
      entry.currentRisk = entry.initialRisk
      if (entry.block.risk !== undefined) entry.block.risk = entry.initialRisk
      if (entry.fadeMaterial) {
        entry.fadeMaterial.dispose()
        entry.fadeMaterial = null
      }
      entry.fadeOpacity = 1
      entry.mesh.material = materials[entry.initialRisk]
      entry.mesh.position.set(...entry.initialPos)
      entry.mesh.quaternion.set(...entry.initialQuat)
      entry.mesh.visible = globalVisible
    }
  }

  /** Returns the id of the nearest visible block under the pointer, or null. */
  function pick(ndc, camera) {
    raycaster.setFromCamera(ndc, camera)
    const visibleMeshes = [...entries.values()]
      .filter(({ mesh }) => mesh.visible)
      .map(({ mesh }) => mesh)
    const hits = raycaster.intersectObjects(visibleMeshes, false)
    return hits.length > 0 ? hits[0].object.userData.id : null
  }

  function getSelectedId() {
    return selectedId
  }

  function getSelectedBlock() {
    return selectedId === null ? null : { ...entries.get(selectedId).block, risk: entries.get(selectedId).currentRisk }
  }

  function visibleCount() {
    let count = 0
    for (const { mesh } of entries.values()) {
      if (mesh.visible) count += 1
    }
    return count
  }

  function dispose() {
    clearOutline()
    selectedId = null
    for (const entry of entries.values()) {
      scene.remove(entry.mesh)
      entry.mesh.geometry.dispose()
      if (entry.fadeMaterial) entry.fadeMaterial.dispose()
    }
    entries.clear()
    for (const material of Object.values(materials)) {
      material.dispose()
    }
  }

  return {
    select,
    pick,
    setVisible,
    setTransparent,
    setBlockOpacity,
    applyPoses,
    applyRisks,
    resetAll,
    getSelectedId,
    getSelectedBlock,
    visibleCount,
    count: entries.size,
    dispose,
  }
}
