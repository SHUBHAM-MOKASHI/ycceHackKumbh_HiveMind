// Input validation, metric computation, and offline report export helpers
// for the SUB-SURFACE Offline Test & Evaluation Lab.
// Zero external dependencies.

import { isValidCoord3, normalizeSensor } from '../contracts.js'

export const MAX_UPLOAD_BYTES = 50 * 1024 * 1024 // 50 MB safety cap per file

// Strictly matches docs/IMPLEMENTATION_PLAN_v3.md §9.2
export const SUPPORTED_FORMATS = Object.freeze({
  waveforms: ['.wav', '.csv', '.npy', '.npz'],
  positions: ['.json', '.csv'],
  scene: ['.obj', '.ply', '.pcd', '.json'],
  structural: ['.json'],
  groundTruth: ['.json', '.csv'],
})

function hasExtension(filename, allowed) {
  const lower = String(filename || '').toLowerCase()
  return allowed.some((ext) => lower.endsWith(ext))
}

function formatExtList(exts) {
  return exts.join(', ')
}

/**
 * Validates custom judge upload files before submitting to the backend.
 * Does not modify file contents.
 */
export async function validateCustomUpload({
  waveformFiles = [],
  positionFile = null,
  sceneFile = null,
  structuralFile = null,
  groundTruthFile = null,
  sampleRateHz = null,
}) {
  const errors = []
  const warnings = []

  if (!waveformFiles || waveformFiles.length === 0) {
    errors.push('Missing required waveform file(s).')
  }
  if (!positionFile && !sceneFile) {
    errors.push('Provide at least a sensor positions file or a rubble scene geometry file.')
  }

  const allFiles = [
    ...Array.from(waveformFiles || []).map((f) => ({ kind: 'waveforms', file: f })),
    ...(positionFile ? [{ kind: 'positions', file: positionFile }] : []),
    ...(sceneFile ? [{ kind: 'scene', file: sceneFile }] : []),
    ...(structuralFile ? [{ kind: 'structural', file: structuralFile }] : []),
    ...(groundTruthFile ? [{ kind: 'groundTruth', file: groundTruthFile }] : []),
  ]

  for (const { kind, file } of allFiles) {
    if (!hasExtension(file.name, SUPPORTED_FORMATS[kind])) {
      errors.push(
        `Unsupported ${kind} format "${file.name}". Allowed: ${formatExtList(SUPPORTED_FORMATS[kind])}`,
      )
    }
    if (file.size === 0) {
      errors.push(`File "${file.name}" is empty (0 bytes).`)
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      errors.push(
        `File "${file.name}" (${(file.size / (1024 * 1024)).toFixed(1)} MB) exceeds 50 MB limit.`,
      )
    }
  }

  if (sampleRateHz !== null && sampleRateHz !== '' && sampleRateHz !== undefined) {
    const fs = Number(sampleRateHz)
    if (!Number.isFinite(fs) || fs <= 0 || fs > 1000000) {
      errors.push('Sample rate (Hz) must be a positive finite number <= 1,000,000.')
    }
  }

  let parsedSensors = null
  if (positionFile && hasExtension(positionFile.name, ['.json'])) {
    try {
      const text = await positionFile.text()
      const json = JSON.parse(text)
      const list = Array.isArray(json) ? json : Array.isArray(json?.sensors) ? json.sensors : null
      if (!list || list.length === 0) {
        errors.push(`Sensor positions JSON "${positionFile.name}" must contain a non-empty array or "sensors" list.`)
      } else {
        const seenIds = new Set()
        parsedSensors = list.map((entry, idx) => normalizeSensor(entry, idx))
        for (const s of parsedSensors) {
          if (seenIds.has(s.id)) {
            errors.push(`Duplicate sensor ID "${s.id}" in "${positionFile.name}".`)
          }
          seenIds.add(s.id)
          if (s.currentPos && !isValidCoord3(s.currentPos)) {
            errors.push(`Invalid coordinates for sensor "${s.id}" in "${positionFile.name}".`)
          }
          if (!s.posValid && !s.originalPos) {
            warnings.push(`Sensor "${s.id}" has no validated current position.`)
          }
        }
        if (
          Array.isArray(json?.channel_sensor_ids) &&
          json.channel_sensor_ids.some((id) => !seenIds.has(id))
        ) {
          errors.push('Inconsistent channel_sensor_ids mapping: references unknown sensor ID.')
        }
      }
    } catch {
      errors.push(`Invalid JSON in sensor positions file "${positionFile.name}".`)
    }
  } else if (positionFile && hasExtension(positionFile.name, ['.csv'])) {
    const text = await positionFile.text()
    const lines = text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
    if (lines.length < 2) {
      errors.push(`Sensor positions CSV "${positionFile.name}" has no coordinate rows.`)
    }
  }

  if (sceneFile && hasExtension(sceneFile.name, ['.json'])) {
    try {
      const json = JSON.parse(await sceneFile.text())
      if (!json || !Array.isArray(json.blocks) || json.blocks.length === 0) {
        errors.push(`Scene JSON "${sceneFile.name}" must contain a non-empty "blocks" array.`)
      }
    } catch {
      errors.push(`Invalid JSON in scene file "${sceneFile.name}".`)
    }
  }

  if (structuralFile && hasExtension(structuralFile.name, ['.json'])) {
    try {
      JSON.parse(await structuralFile.text())
    } catch {
      errors.push(`Invalid JSON in structural file "${structuralFile.name}".`)
    }
  }

  let groundTruth = null
  if (groundTruthFile && hasExtension(groundTruthFile.name, ['.json'])) {
    try {
      const json = JSON.parse(await groundTruthFile.text())
      const pos = json?.source_pos || json?.truth?.source_pos || json?.pos
      if (!isValidCoord3(pos)) {
        errors.push(`Ground-truth JSON "${groundTruthFile.name}" is missing a valid [x, y, z] coordinate.`)
      } else {
        groundTruth = pos
      }
    } catch {
      errors.push(`Invalid JSON in ground-truth file "${groundTruthFile.name}".`)
    }
  }

  // Check multi-file WAV channel count consistency if multiple mono WAVs were selected
  if (waveformFiles && waveformFiles.length > 1 && parsedSensors) {
    if (waveformFiles.length !== parsedSensors.length) {
      warnings.push(
        `Selected ${waveformFiles.length} waveform files for ${parsedSensors.length} sensor entries; backend must resolve channel mapping.`,
      )
    }
  }

  return {
    valid: errors.length === 0,
    errors,
    warnings,
    parsedSensors,
    groundTruth,
  }
}

/**
 * Validates manual synthetic scenario inputs against physical & contract bounds.
 */
export function validateManualScenario(config) {
  const errors = []
  if (!config || typeof config !== 'object') {
    return { valid: false, errors: ['Missing scenario configuration.'] }
  }

  if (config.sourcePresent) {
    if (!isValidCoord3([config.sourceX, config.sourceY, config.sourceZ])) {
      errors.push('Source X, Y, Z coordinates must be finite numbers.')
    }
    if (!Number.isFinite(config.depthM) || config.depthM < 0 || config.depthM > 30) {
      errors.push('Source depth must be between 0 and 30 m.')
    }
  }

  if (!Number.isFinite(config.snrDb) || config.snrDb < -40 || config.snrDb > 40) {
    errors.push('SNR must be between -40 dB and +40 dB.')
  }

  if (!Number.isInteger(config.seed) || config.seed < 0) {
    errors.push('Random seed must be a non-negative integer.')
  }

  if (!Number.isFinite(config.rescuerLoadN) || config.rescuerLoadN < 0 || config.rescuerLoadN > 10000) {
    errors.push('Rescuer load must be between 0 N and 10,000 N.')
  }

  if (!Array.isArray(config.sensors) || config.sensors.length < 4) {
    errors.push('At least 4 sensors are required for 3D TDOA localization.')
  } else {
    const seen = new Set()
    let activeCount = 0
    for (const s of config.sensors) {
      if (!s.id || seen.has(s.id)) {
        errors.push(`Sensor ID "${s.id || '(empty)'}" is missing or duplicated.`)
      }
      seen.add(s.id)
      if (!isValidCoord3(s.pos)) {
        errors.push(`Sensor "${s.id}" requires valid numeric [x, y, z] coordinates.`)
      }
      if (s.availability === 'active') activeCount += 1
    }
    if (activeCount < 4) {
      errors.push('Fewer than 4 active sensors available; 3D localization will be NOT COMPUTABLE.')
    }
  }

  return { valid: errors.length === 0, errors }
}

/**
 * Computes Euclidean distance between two [x, y, z] points, or null if either is absent.
 */
export function computeEuclideanError(estimated, truth) {
  if (!isValidCoord3(estimated) || !isValidCoord3(truth)) return null
  return Math.hypot(estimated[0] - truth[0], estimated[1] - truth[1], estimated[2] - truth[2])
}

/**
 * Formats an evaluation run record into JSON.
 */
export function exportResultsJson(runs, meta = {}) {
  return JSON.stringify(
    {
      schema_version: 'subsurface-eval-lab-v1',
      software_version: meta.softwareVersion || 'ui-0.0.0',
      generated_at: new Date().toISOString(),
      environment: meta,
      limitations:
        'Acoustic/seismic localization detects sound-producing sources only. Simulated structural/routing outputs require engineer review.',
      runs,
    },
    null,
    2,
  )
}

function csvCell(value) {
  const str = value === null || value === undefined ? '' : String(value)
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`
  }
  return str
}

/**
 * Formats evaluation runs into RFC-4180 CSV.
 */
export function exportMetricsCsv(runs) {
  const headers = [
    'test_id',
    'timestamp',
    'execution_mode',
    'provenance',
    'status',
    'decision',
    'reason',
    'euclidean_error_m',
    'processing_time_ms',
    'active_sensors',
    'unavailable_sensors',
    'max_displacement_cm',
    'lambda_before',
    'lambda_after',
    'route_status',
  ]
  const rows = [headers.join(',')]
  for (const run of runs) {
    const m = run.metrics || {}
    rows.push(
      [
        run.testId,
        run.timestamp,
        run.executionMode || 'NOT EXECUTED',
        run.provenance,
        run.status,
        m.decision ?? 'NOT COMPUTABLE',
        m.reason ?? '',
        m.euclideanErrorM !== null && m.euclideanErrorM !== undefined
          ? m.euclideanErrorM.toFixed(4)
          : 'NOT EVALUATED',
        m.processingTimeMs ?? '',
        m.activeSensors ?? '',
        m.unavailableSensors ?? '',
        m.maxDisplacementCm ?? 'NOT COMPUTABLE',
        m.lambdaBefore ?? 'NOT COMPUTABLE',
        m.lambdaAfter ?? 'NOT COMPUTABLE',
        m.routeStatus ?? 'NOT COMPUTABLE',
      ]
        .map(csvCell)
        .join(','),
    )
  }
  return rows.join('\r\n')
}

/**
 * Formats evaluation runs into a standalone EVAL_REPORT.md export.
 */
export function exportEvalReportMarkdown(runs, meta = {}) {
  const lines = [
    '# SUB-SURFACE Offline Evaluation Report (Lab Export)',
    '',
    `- **Software version:** ${meta.softwareVersion || 'ui-0.0.0'}`,
    `- **Generated at:** ${new Date().toISOString()}`,
    `- **Network isolation:** ${meta.networkStatus || 'Unknown'}`,
    `- **Total runs:** ${runs.length}`,
    '',
    '> **Limitations:** Acoustic/seismic localization detects sound-producing sources only, not heartbeats or unconscious casualties. Simulated structural stability and candidate routes are decision-support outputs requiring engineer review. Demonstration exports are separate from the official blind benchmark EVAL_REPORT.md.',
    '',
    '## Summary',
    '',
    '| Test ID | Execution Mode | Provenance | Status | Decision | Euclidean Error (m) | Processing Time (ms) |',
    '|---|---|---|---|---|---:|---:|',
  ]

  for (const run of runs) {
    const m = run.metrics || {}
    const err =
      m.euclideanErrorM !== null && m.euclideanErrorM !== undefined
        ? m.euclideanErrorM.toFixed(3)
        : 'NOT EVALUATED'
    lines.push(
      `| ${run.testId} | ${run.executionMode || 'NOT EXECUTED'} | ${run.provenance} | ${run.status} | ${m.decision ?? 'NOT COMPUTABLE'} | ${err} | ${m.processingTimeMs ?? '—'} |`,
    )
  }

  lines.push('', '## Detailed Runs', '')
  for (const run of runs) {
    lines.push(`### ${run.testId} — ${run.name || 'Custom Run'}`)
    lines.push(`- **Timestamp:** ${run.timestamp}`)
    lines.push(`- **Execution mode:** ${run.executionMode || 'NOT EXECUTED'}`)
    lines.push(`- **Input provenance:** ${run.provenance}`)
    lines.push(`- **Status:** ${run.status}`)
    lines.push(`- **Expected behaviour:** ${run.expectedBehaviour || '—'}`)
    lines.push(`- **Parameters:** \`${JSON.stringify(run.parameters || {})}\``)
    lines.push(`- **Actual output:** \`${JSON.stringify(run.metrics || {})}\``)
    lines.push('')
  }

  return lines.join('\n')
}
