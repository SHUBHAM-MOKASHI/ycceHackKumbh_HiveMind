import test from 'node:test'
import assert from 'node:assert/strict'
import { buildVisibleSurfaceMesh, suggestPlanarRegion } from '../src/reconstruction/mesh-builder.js'

test('buildVisibleSurfaceMesh triangulates continuous depth and rejects discontinuities & far sky', () => {
  // 4x4 grid: left half near (d=0.8), right half far sky (d=0.01)
  const depthNorm = new Float32Array([
    0.8, 0.8, 0.01, 0.01,
    0.8, 0.8, 0.01, 0.01,
    0.8, 0.8, 0.01, 0.01,
    0.8, 0.8, 0.01, 0.01,
  ])
  const mesh = buildVisibleSurfaceMesh({
    depthNorm,
    width: 4,
    height: 4,
    farClip: 0.05,
    discontinuityRatio: 0.12,
  })
  assert.equal(mesh.vertexCount, 16)
  // Only the left 1x3 quad column (2 cols x 4 rows -> 3 quads -> 6 triangles) should be valid
  assert.equal(mesh.triangleCount, 6)
  assert.equal(mesh.uvs.length, 32)
})

test('buildVisibleSurfaceMesh rejects triangles across sharp foreground-to-background jump', () => {
  const depthNorm = new Float32Array([
    0.9, 0.2,
    0.9, 0.2,
  ])
  const mesh = buildVisibleSurfaceMesh({
    depthNorm,
    width: 2,
    height: 2,
    farClip: 0.05,
    discontinuityRatio: 0.1,
  })
  assert.equal(mesh.triangleCount, 0)
})

test('suggestPlanarRegion returns AI_ESTIMATED UNVERIFIED bounding hypothesis', () => {
  const pts = new Float32Array(120 * 3)
  for (let i = 0; i < 120; i++) {
    pts[i * 3] = (i % 10) * 0.2
    pts[i * 3 + 1] = 2.0 + (i % 3) * 0.1
    pts[i * 3 + 2] = Math.floor(i / 10) * 0.1
  }
  const s = suggestPlanarRegion(pts)
  assert.ok(s)
  assert.equal(s.provenance, 'AI_ESTIMATED')
  assert.equal(s.verification_status, 'UNVERIFIED')
  assert.equal(s.type, 'slab')
})
