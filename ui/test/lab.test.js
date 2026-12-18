import test from 'node:test'
import assert from 'node:assert/strict'
import { PRELOADED_SCENARIOS } from '../src/lab/scenarios.js'
import {
  computeEuclideanError,
  exportEvalReportMarkdown,
  exportMetricsCsv,
  exportResultsJson,
  validateCustomUpload,
  validateManualScenario,
} from '../src/lab/validation.js'

test('PRELOADED_SCENARIOS defines TC-01 through TC-06', () => {
  assert.deepEqual(
    PRELOADED_SCENARIOS.map((s) => s.id),
    ['TC-01', 'TC-02', 'TC-03', 'TC-04', 'TC-05', 'TC-06'],
  )
})

test('validateCustomUpload rejects missing required files and unsupported extensions', async () => {
  const missing = await validateCustomUpload({ waveformFiles: [], positionFile: null })
  assert.equal(missing.valid, false)
  assert.ok(missing.errors.some((e) => /Missing required waveform/i.test(e)))

  const badExt = await validateCustomUpload({
    waveformFiles: [{ name: 'audio.mp3', size: 100, text: async () => '' }],
    positionFile: { name: 'pos.txt', size: 10, text: async () => '' },
  })
  assert.equal(badExt.valid, false)
  assert.ok(badExt.errors.some((e) => /Unsupported waveforms format/i.test(e)))
  assert.ok(badExt.errors.some((e) => /Unsupported positions format/i.test(e)))
})

test('validateCustomUpload catches duplicate sensor IDs and invalid JSON', async () => {
  const dupPos = {
    name: 'sensors.json',
    size: 120,
    text: async () =>
      JSON.stringify({
        sensors: [
          { sensor_id: 'S-1', pos: [0, 0, 1] },
          { sensor_id: 'S-1', pos: [1, 0, 1] },
        ],
      }),
  }
  const res = await validateCustomUpload({
    waveformFiles: [{ name: 'wave.wav', size: 512 }],
    positionFile: dupPos,
  })
  assert.equal(res.valid, false)
  assert.ok(res.errors.some((e) => /Duplicate sensor ID "S-1"/i.test(e)))
})

test('validateManualScenario requires >= 4 active sensors and valid bounds', () => {
  const bad = validateManualScenario({
    sourcePresent: true,
    sourceX: 0,
    sourceY: 0,
    sourceZ: -2,
    depthM: 2,
    snrDb: -5,
    seed: 42,
    rescuerLoadN: 1962,
    sensors: [
      { id: 'S-01', pos: [0, 0, 1], availability: 'active' },
      { id: 'S-02', pos: [1, 0, 1], availability: 'unreachable' },
      { id: 'S-03', pos: [0, 1, 1], availability: 'active' },
      { id: 'S-04', pos: [1, 1, 1], availability: 'active' },
    ],
  })
  assert.equal(bad.valid, false)
  assert.ok(bad.errors.some((e) => /Fewer than 4 active sensors/i.test(e)))
})

test('computeEuclideanError and local exports handle missing ground truth honestly', () => {
  assert.equal(computeEuclideanError([1, 2, 3], null), null)
  assert.ok(Math.abs(computeEuclideanError([1, 2, 3], [1, 2, 4]) - 1) < 1e-9)

  const runs = [
    {
      testId: 'TC-01',
      name: 'Shallow source',
      executionMode: 'NOT EXECUTED',
      provenance: 'SYNTHETIC-BENCH',
      timestamp: '2026-12-18T12:00:00.000Z',
      status: 'DATASET UNAVAILABLE',
      metrics: { decision: 'NOT COMPUTABLE', euclideanErrorM: null, processingTimeMs: 0 },
    },
  ]
  const csv = exportMetricsCsv(runs)
  assert.match(csv, /NOT EVALUATED/)
  assert.match(csv, /NOT EXECUTED/)
  const md = exportEvalReportMarkdown(runs, { networkStatus: 'NETCHECK UNAVAILABLE', softwareVersion: 'ui-0.0.0' })
  assert.match(md, /# SUB-SURFACE Offline Evaluation Report/)
  assert.match(md, /Software version/)
  const json = JSON.parse(exportResultsJson(runs, { networkStatus: 'NETCHECK UNAVAILABLE', softwareVersion: 'ui-0.0.0' }))
  assert.equal(json.runs.length, 1)
  assert.equal(json.software_version, 'ui-0.0.0')
  assert.ok(json.limitations.length > 0)
})
