import test from 'node:test'
import assert from 'node:assert/strict'
import { createRouteLayer } from '../src/reconstruction/route-layer.js'

const candidates = [
  { waypoints_m: [[0, 0, 0], [1, 0, 0], [2, 0, 0]] },
  { waypoints_m: [[0, 0, 0], [0, 1, 0], [2, 0, 0]] },
]

test('draws one line per API candidate, with the selected route highlighted', () => {
  const layer = createRouteLayer()
  layer.setRoutes({ candidates, selectedIndex: 1, entry: [0, 0, 0], target: [2, 0, 0], bounds: { min: [-1, -1, -1], max: [3, 3, 3] } })
  const lines = layer.group.children.filter((c) => /^route-\d+$/.test(c.name))
  assert.equal(lines.length, 2)
  assert.equal(lines[1].material.color.getHex(), 0x22d3ee)
  assert.equal(lines[0].material.color.getHex(), 0x64748b)
  assert.ok(layer.group.children.some((c) => c.name === 'route-entry'))
  assert.ok(layer.group.children.some((c) => c.name === 'route-target'))
  assert.ok(layer.group.children.some((c) => c.name === 'route-bounds'))
  assert.ok(layer.group.children.some((c) => c.name === 'route-cursor'))
})

test('a route without waypoints is not drawn and no geometry is invented', () => {
  const layer = createRouteLayer()
  layer.setRoutes({ candidates: [{ waypoints_m: [[0, 0, 0]] }] })
  assert.equal(layer.group.children.filter((c) => /^route-\d+$/.test(c.name)).length, 0)
})

test('cursor follows the requested point and hides when cleared', () => {
  const layer = createRouteLayer()
  layer.setRoutes({ candidates, selectedIndex: 0 })
  const cursor = layer.group.children.find((c) => c.name === 'route-cursor')
  assert.equal(cursor.visible, false)
  layer.setCursor([1, 0, 0])
  assert.equal(cursor.visible, true)
  assert.deepEqual(cursor.position.toArray(), [1, 0, 0])
  layer.setCursor(null)
  assert.equal(cursor.visible, false)
})

test('clear disposes all children', () => {
  const layer = createRouteLayer()
  layer.setRoutes({ candidates, entry: [0, 0, 0] })
  layer.clear()
  assert.equal(layer.group.children.length, 0)
})
