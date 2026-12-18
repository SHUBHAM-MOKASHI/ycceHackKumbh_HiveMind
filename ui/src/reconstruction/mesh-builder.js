// Pure JavaScript depth-grid triangulation for AI-ESTIMATED VISIBLE-SURFACE MESH.
// Uses actual depth output and uploaded photograph dimensions; never fabricates hidden surfaces.

const DEPTH_EPS = 0.05

/**
 * Triangulates a normalised relative inverse-depth grid (d in [0, 1]) into an indexed
 * BufferGeometry-ready attribute bundle, rejecting depth discontinuities and clipped regions.
 *
 * @param {object} params
 * @param {Uint8Array|Float32Array} params.depthNorm - Row-major values in [0, 1] (1 = nearest, 0 = farthest).
 * @param {number} params.width - Grid width in pixels.
 * @param {number} params.height - Grid height in pixels.
 * @param {number} [params.horizontalFovDeg=60]
 * @param {number} [params.discontinuityRatio=0.12] - Max relative depth jump allowed across a triangle.
 * @param {number} [params.nearClip=0] - Normalized disparity upper bound filter (0 = no near clip).
 * @param {number} [params.farClip=0.04] - Minimum normalised disparity kept (filters far-depth sky cap).
 * @param {{x0:number,y0:number,x1:number,y1:number}|null} [params.cropRect=null] - Normalized [0,1] mask/crop.
 */
export function buildVisibleSurfaceMesh({
  depthNorm,
  width,
  height,
  horizontalFovDeg = 60,
  discontinuityRatio = 0.12,
  nearClip = 1.0,
  farClip = 0.04,
  cropRect = null,
}) {
  if (!depthNorm || width < 2 || height < 2 || depthNorm.length < width * height) {
    return { positions: new Float32Array(0), uvs: new Float32Array(0), indices: new Uint32Array(0), vertexCount: 0, triangleCount: 0 }
  }

  const fovRad = (horizontalFovDeg * Math.PI) / 180
  const fx = (0.5 * width) / Math.max(1e-6, Math.tan(fovRad / 2))
  const fy = fx
  const cx = (width - 1) / 2
  const cy = (height - 1) / 2

  const nVerts = width * height
  const positions = new Float32Array(nVerts * 3)
  const uvs = new Float32Array(nVerts * 2)
  const depths = new Float32Array(nVerts)
  const valid = new Uint8Array(nVerts)

  for (let py = 0; py < height; py++) {
    const vNorm = py / (height - 1)
    for (let px = 0; px < width; px++) {
      const uNorm = px / (width - 1)
      const idx = py * width + px
      const d = depthNorm[idx]

      uvs[idx * 2] = uNorm
      uvs[idx * 2 + 1] = 1 - vNorm

      if (cropRect) {
        if (uNorm < cropRect.x0 || uNorm > cropRect.x1 || vNorm < cropRect.y0 || vNorm > cropRect.y1) {
          continue
        }
      }

      if (!Number.isFinite(d) || d < farClip || d > nearClip) {
        continue
      }

      const z = 1.0 / (d + DEPTH_EPS)
      const x = ((px - cx) / fx) * z
      const zWorld = -((py - cy) / fy) * z

      positions[idx * 3] = x
      positions[idx * 3 + 1] = z // world y is forward depth
      positions[idx * 3 + 2] = zWorld // z-up
      depths[idx] = z
      valid[idx] = 1
    }
  }

  const triList = []
  const checkTri = (a, b, c) => {
    if (!valid[a] || !valid[b] || !valid[c]) return
    const da = depths[a]
    const db = depths[b]
    const dc = depths[c]
    const minD = Math.min(da, db, dc)
    const maxD = Math.max(da, db, dc)
    if (minD <= 0) return
    if ((maxD - minD) / minD > discontinuityRatio) return
    triList.push(a, b, c)
  }

  for (let py = 0; py < height - 1; py++) {
    for (let px = 0; px < width - 1; px++) {
      const tl = py * width + px
      const tr = tl + 1
      const bl = tl + width
      const br = bl + 1
      if (valid[tl] && valid[tr] && valid[bl] && valid[br]) {
        // Split along the diagonal with smaller depth jump to preserve visible surface continuity.
        const jumpA = Math.abs(depths[tr] - depths[bl])
        const jumpB = Math.abs(depths[tl] - depths[br])
        if (jumpA <= jumpB) {
          checkTri(tl, bl, tr)
          checkTri(tr, bl, br)
        } else {
          checkTri(tl, bl, br)
          checkTri(tl, br, tr)
        }
      } else {
        checkTri(tl, bl, tr)
        checkTri(tr, bl, br)
      }
    }
  }

  return {
    positions,
    uvs,
    indices: new Uint32Array(triList),
    vertexCount: nVerts,
    triangleCount: triList.length / 3,
  }
}

/**
 * Lightweight geometric suggestion: computes an oriented/axis-aligned bounding box
 * around a robust percentile core of actual reconstructed points.
 * Always marked AI_ESTIMATED + UNVERIFIED; never infers material or thickness.
 */
export function suggestPlanarRegion(positions) {
  if (!positions || positions.length < 30) return null
  const n = Math.floor(positions.length / 3)
  const stride = Math.max(1, Math.floor(n / 2000))
  const xs = []
  const ys = []
  const zs = []
  for (let i = 0; i < n; i += stride) {
    xs.push(positions[i * 3])
    ys.push(positions[i * 3 + 1])
    zs.push(positions[i * 3 + 2])
  }
  xs.sort((a, b) => a - b)
  ys.sort((a, b) => a - b)
  zs.sort((a, b) => a - b)
  const q = (arr, p) => arr[Math.min(arr.length - 1, Math.max(0, Math.floor(arr.length * p)))]
  const minX = q(xs, 0.25)
  const maxX = q(xs, 0.75)
  const minY = q(ys, 0.25)
  const maxY = q(ys, 0.75)
  const minZ = q(zs, 0.25)
  const maxZ = q(zs, 0.75)
  return {
    type: 'slab',
    position: [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2],
    dimensions: [
      Math.max(0.2, maxX - minX),
      Math.max(0.2, maxY - minY),
      Math.max(0.15, maxZ - minZ),
    ],
    provenance: 'AI_ESTIMATED',
    verification_status: 'UNVERIFIED',
  }
}
