import * as THREE from 'three'

// Exact colours from ISH.md §3. Used for synthetic demonstration categories only.
export const RISK_COLOURS = {
  RED: '#d62828',
  AMBER: '#f6aa1c',
  GREEN: '#2a9d8f',
  UNKNOWN: '#8d99ae',
}

export const TRANSPARENT_OPACITY = 0.3
const OUTLINE_COLOUR = '#ffffff'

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
  if (!Object.hasOwn(RISK_COLOURS, block.demoRisk)) {
    throw new Error(`Block ${block.id}: unknown demoRisk "${block.demoRisk}"`)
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
 * Builds one mesh per block and owns selection, outline, visibility, transparency and picking.
 * Block data is read-only here; the demonstration data lives in demo-scene.js.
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

  const entries = new Map()
  for (const block of blockData) {
    validateBlock(block)
    if (entries.has(block.id)) {
      throw new Error(`Duplicate block id ${block.id}`)
    }
    const geometry = new THREE.BoxGeometry(...block.dims)
    const mesh = new THREE.Mesh(geometry, materials[block.demoRisk])
    mesh.position.set(...block.pos)
    mesh.quaternion.set(...block.quat) // THREE.Quaternion.set takes x, y, z, w
    mesh.userData.id = block.id
    scene.add(mesh)
    entries.set(block.id, { block, mesh })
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
    const edges = new THREE.EdgesGeometry(entry.mesh.geometry)
    const material = new THREE.LineBasicMaterial({ color: OUTLINE_COLOUR })
    outline = new THREE.LineSegments(edges, material)
    entry.mesh.add(outline)
    selectedId = id
  }

  function setVisible(visible) {
    for (const { mesh } of entries.values()) {
      mesh.visible = visible
    }
    if (!visible) select(null)
  }

  function setTransparent(transparent) {
    for (const material of Object.values(materials)) {
      material.transparent = transparent
      material.opacity = transparent ? TRANSPARENT_OPACITY : 1
      material.depthWrite = !transparent
      material.needsUpdate = true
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

  function getSelectedBlock() {
    return selectedId === null ? null : entries.get(selectedId).block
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
    for (const { mesh } of entries.values()) {
      scene.remove(mesh)
      mesh.geometry.dispose()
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
    getSelectedBlock,
    visibleCount,
    count: entries.size,
    dispose,
  }
}
