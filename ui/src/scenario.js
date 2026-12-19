// Collapse-scenario walkthrough: photo -> defect observation -> 3D stand-in -> keystones ->
// voids -> candidate route, with a plain-language explanation built only from backend results.

export const COLLAPSE_PATTERNS = {
  v_shape: {
    label: 'V-shape: a floor broke in the middle and both halves dropped',
    short: 'V-shape',
    model: 'two floor slabs that broke in the middle; each half rests on its outer wall and meets the other at floor level',
  },
  a_frame: {
    label: 'Lean-to / A-frame: slabs leaning on a central support',
    short: 'Lean-to (A-frame)',
    model: 'two slabs leaning against a central support, leaving a triangular void on each side',
  },
}

export const SCENARIO_STEPS = [
  { key: 'photo', label: 'Inspect the photo (defect CNN)' },
  { key: 'model', label: 'Build the 3D rubble model and settle it under gravity' },
  { key: 'keystones', label: 'Remove each block in simulation to find keystones' },
  { key: 'voids', label: 'Find cavities and entry openings' },
  { key: 'route', label: 'Plan a clearance-checked candidate route' },
]

export function initialSteps() {
  return SCENARIO_STEPS.map((s) => ({ ...s, status: 'pending', detail: '' }))
}

const fmt = (v, d = 2) => (typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : '—')

/** One-line summary of a /api/defects response (labels only when the backend thresholded them). */
export function summarizeDefects(raw) {
  if (!raw || typeof raw !== 'object') return 'No defect result.'
  const status = raw.prediction_status || 'UNKNOWN'
  const labels = Array.isArray(raw.predicted_labels) ? raw.predicted_labels : []
  const uncertain = Object.entries(raw.class_decisions || {})
    .filter(([, d]) => d === 'UNCERTAIN')
    .map(([k]) => k.replace(/_/g, ' '))
  const parts = [`status ${status}`]
  parts.push(labels.length ? `detected: ${labels.map((l) => l.replace(/_/g, ' ')).join(', ')}` : 'no defect above its threshold')
  if (uncertain.length) parts.push(`uncertain: ${uncertain.join(', ')}`)
  return parts.join(' · ')
}

/**
 * Builds the explanation sections shown after the run. Every number comes from the arguments;
 * missing inputs produce "not available" text, never a default value.
 */
export function buildScenarioExplanation({ pattern, photoName, defects, blocks, keystones, voids, suggestion, route, rescuerRadiusM = 0.3 }) {
  const p = COLLAPSE_PATTERNS[pattern] || null
  const sections = []

  sections.push({
    title: '1 · What the photo tells us',
    body: [
      photoName ? `Photo: ${photoName}. The defect CNN gives ${summarizeDefects(defects)}.` : 'No photo was supplied.',
      'The CNN was trained on close-up concrete surface crops (CODEBRIM bridges). A whole-building photo is outside that training data, so treat this as indicative only. It is a visible-surface observation and never enters the structural numbers.',
      'One photo has no depth, so the 3D geometry is not reconstructed from it (that needs a scan or several calibrated photos).',
    ],
  })

  const ks = Array.isArray(keystones?.blocks) ? keystones.blocks : []
  const red = ks.filter((b) => b.label === 'KEYSTONE')
  sections.push({
    title: '2 · The 3D model',
    body: [
      p ? `Stand-in for the pattern you picked from the photo: ${p.model}.` : 'Collapse pattern not set.',
      `${blocks ?? '—'} rubble blocks, settled under gravity in the PyBullet rigid-body engine (a simulation, not a survey).`,
      red.length
        ? `Keystones (RED): ${red.map((b) => `${b.removed_block_id} (removing it moves the rest ${fmt(b.max_displacement_m)} m)`).join('; ')}. Rescuers must not disturb these.`
        : ks.length ? 'No keystone found under the 5 cm removal test.' : 'Keystone test not run.',
      'GREEN means "stayed under 5 cm when removed in this test", not "safe".',
    ],
  })

  const cav = Array.isArray(voids?.cavities) ? voids.cavities : []
  const ops = Array.isArray(voids?.openings) ? voids.openings : []
  const passable = ops.filter((o) => o.status === 'PASSABLE' && o.enterable !== false)
  sections.push({
    title: '3 · Where a rescuer can get in',
    body: [
      `${cav.length} cavities and ${ops.length} openings found on a 10 cm voxel grid from a simulated scan; ${passable.length} openings are wide enough for a ${rescuerRadiusM} m-radius rescuer.` +
        (cav.some((c) => !(c.volume_m3 >= 0.1)) ? ` ${cav.filter((c) => !(c.volume_m3 >= 0.1)).length} tiny slivers (< 0.1 m³) along block edges are ignored.` : ''),
      ...cav.filter((c) => c.volume_m3 >= 0.1).map((c) => `${c.id}: ${fmt(c.volume_m3, 1)} m³, ${typeof c.accessible_fraction === 'number' ? Math.round(c.accessible_fraction * 100) : '—'} % reachable (${c.access_status ?? '—'}).`),
      suggestion
        ? `Chosen entry: ${suggestion.entryId}, the passable opening with the deepest crawl (${fmt(suggestion.crawlDepthM)} m). The target is a SYNTHETIC placeholder at crawl height inside ${suggestion.cavityId}, because no survivor location from Part A is attached to this scenario.`
        : 'No opening is enterable at this rescuer radius, so no route can be planned.',
    ],
  })

  sections.push({
    title: '4 · How the safe route is predicted',
    body: [
      'Free space is split into 10 cm voxels. A voxel is usable only if it was observed free, is at least the rescuer radius away from any rubble, and has a solid surface within 1.2 m below to crawl on. Unknown (unseen) space is blocked by default.',
      'A* search over the usable voxels (26 directions) minimises length plus penalties for tight clearance, for passing near RED keystone blocks and for running next to unknown space.',
      'The path is then re-checked every 5 cm for collisions and clearance; any failure rejects it. Shortest and highest-clearance alternatives are computed for comparison.',
    ],
  })

  const c = route?.candidates?.[route.selectedIndex ?? 0] || null
  sections.push({
    title: '5 · Result',
    body: c
      ? [
          `CANDIDATE RESCUE ROUTE (for engineer review): ${fmt(c.lengthM)} m long, minimum clearance ${fmt(c.minClearanceM)} m, ${c.collisions ?? '—'} collisions, ${c.unknownRegions ?? '—'} unknown regions next to the path, ${route.candidates.length} variants.`,
          'Shown in 3D as a cyan tube with direction arrows; the faint sleeve around it is the rescuer clearance that was kept free. It stays visible through the rubble.',
          'Load-bearing safety along the route (FoS) is NOT ASSESSABLE without measured material strength; this route is geometry-checked only.',
        ]
      : ['No route was produced; see the step that failed above.'],
  })
  return sections
}
