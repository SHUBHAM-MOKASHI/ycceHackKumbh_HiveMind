// Evidence report for the Photo-to-3D workspace. Pure function (no DOM) so it can be unit-tested in Node.
// Only results whose scene_revision equals the current revision are included. Anything else is reported
// as NOT_COMPUTED for the current revision, so a stale route or removal result can never be exported as current.

const NOT_COMPUTED = 'NOT_COMPUTED for the current scene revision'

function mdTable(headers, rows) {
  const line = (cells) => `| ${cells.map((c) => String(c ?? '—').replace(/\|/g, '\\|').replace(/\n/g, ' ')).join(' | ')} |`
  return [line(headers), line(headers.map(() => '---')), ...rows.map(line)].join('\n')
}

/**
 * @param {object} input
 * @param {object} input.contract        scene contract from store.toContract()
 * @param {object|null} input.photo      { name, sha256, dims } of the source photograph
 * @param {object|null} input.depth      depth metadata (model_id, model_fingerprint, status, inference_ms)
 * @param {object|null} input.route      last route response from the scientific API (has scene_revision)
 * @param {object|null} input.removal    last removal result from the scientific API (has scene_revision)
 * @param {object|null} input.reassess   last reassessment response (has removal.scene_revision)
 * @param {string} input.generatedAt     ISO timestamp supplied by the caller
 * @returns {string} Markdown document
 */
export function buildEvidenceReport({ contract, photo = null, depth = null, route = null, routeStructure = null, removal = null, reassess = null, shoring = null, generatedAt }) {
  const rev = contract.scene_revision
  const current = (res) => res && res.scene_revision === rev
  const lines = []
  lines.push('# SUB-SURFACE evidence report')
  lines.push('')
  lines.push(`- Generated: ${generatedAt}`)
  lines.push(`- Scene: \`${contract.scene_id}\` at revision ${rev}`)
  lines.push(`- Analysis mode: ${contract.analysis_mode} (units: ${contract.units})`)
  lines.push(`- Scale status: ${contract.scale?.status ?? 'UNKNOWN'}${contract.scale?.reason ? ` — ${contract.scale.reason}` : ''}`)
  lines.push('')
  lines.push('## Source photograph and depth')
  if (photo) {
    lines.push(`- File: ${photo.name} (${photo.dims ? photo.dims.join('×') : 'size unknown'} px)`)
    lines.push(`- SHA-256: \`${photo.sha256}\``)
  } else {
    lines.push('- No photograph recorded in this session.')
  }
  if (depth) {
    lines.push(`- Depth model: ${depth.model_id ?? 'unknown'} (status ${depth.status ?? 'unknown'})`)
    lines.push('- Depth output is relative inverse depth (AI estimate). It is not metric and not a structural survey.')
  }
  lines.push('')
  lines.push('## Structural hypotheses')
  if (contract.objects.length === 0) {
    lines.push('No structural objects defined.')
  } else {
    lines.push(mdTable(
      ['ID', 'Type', 'Provenance', 'Verification', 'Dimensions (m)', 'Missing information'],
      contract.objects.map((o) => [
        o.id, o.type, o.provenance, o.verification_status,
        o.dimensions.map((d) => d.toFixed(2)).join(' × '),
        (o.missing_properties && o.missing_properties.length) ? o.missing_properties.join(', ') : 'none',
      ]),
    ))
  }
  lines.push('')
  lines.push('## Candidate rescue routes')
  if (current(route) && route.status) {
    lines.push(`Status: ${route.status} (scene revision ${route.scene_revision}).`)
    if (route.status === 'GEOMETRIC_CANDIDATE' && route.candidates?.length) {
      lines.push(mdTable(
        ['Route', 'Length (m)', 'Min clearance (m)', 'Collision check', 'Explored nodes'],
        route.candidates.map((c, i) => [i === 0 ? 'primary' : `alternative ${i}`, c.length_m.toFixed(3), c.min_clearance_m.toFixed(3), c.collision_check?.ok ? 'PASS' : 'FAIL', c.explored]),
      ))
    } else if (route.reason) {
      lines.push(route.reason)
    }
    lines.push('')
    if (current(routeStructure) && routeStructure.structural?.routes?.length) {
      lines.push('### Route structural assessment (Rigid-Block LP, hypothetical)')
      lines.push(mdTable(
        ['Route', 'Status', 'Evaluated', 'NOT_COMPUTABLE', 'Weakest λ', 'Weakest config', 'Supporting object'],
        routeStructure.structural.routes.map((r) => {
          const w = r.structural.weakest_evaluated_segment
          return [
            `route ${r.route_index + 1}`,
            r.structural.route_status,
            r.structural.segments_evaluated,
            r.structural.segments_not_computable,
            w ? w.multiplier.toFixed(2) : 'NOT_COMPUTABLE',
            w ? w.configuration : '—',
            w?.supporting_object || '—',
          ]
        }),
      ))
    } else {
      lines.push('Structural assessment of routes: NOT_COMPUTABLE. A collision-free path is not a statement of structural safety.')
    }
  } else {
    lines.push(NOT_COMPUTED + '.')
  }
  lines.push('')
  lines.push('## Block removal simulation (Rapier3D)')
  if (current(removal) && removal.status === 'OK') {
    lines.push(`- Removed: ${removal.removed_id} · classification: ${removal.classification}`)
    lines.push(`- Max modelled displacement: ${removal.max_displacement_cm.toFixed(2)} cm (threshold ${(removal.displacement_threshold_m * 100).toFixed(0)} cm)`)
    lines.push(`- Affected objects: ${removal.affected_object_ids.join(', ') || 'none'}`)
    lines.push(`- Initial stability: ${removal.initially_unstable ? 'UNSTABLE' : 'stable'} · engine ${removal.engine} ${removal.engine_version}`)
    lines.push(`- Gravity ${removal.gravity_z_m_s2} m/s² · timestep ${removal.timestep_s.toFixed(5)} s · ground friction ${removal.ground_friction}`)
    lines.push('- Limitations: rigid boxes only; no fracture, bending or punching shear. Classification is a modelled consequence, not a certification that any element is safe to remove.')
  } else {
    lines.push(NOT_COMPUTED + '.')
  }
  lines.push('')
  lines.push('## Post-removal route reassessment')
  if (current(reassess?.removal) && reassess?.reassessment) {
    const c = reassess.reassessment
    lines.push(`- Verdict: ${c.verdict}`)
    lines.push(`- Before removal: route ${c.before.status}, candidates ${c.before.candidate_count}`)
    lines.push(`- After removal (hypothetical): route ${c.after.status}, candidates ${c.after.candidate_count}`)
    lines.push(`- ${c.verdict_note}`)
  } else {
    lines.push(NOT_COMPUTED + '.')
  }
  lines.push('')
  lines.push('## Hypothetical shoring evaluation')
  if (current(shoring) && shoring.candidates?.length) {
    lines.push(mdTable(
      ['Candidate', 'Validation', 'Capacity', 'Before λ', 'After λ', 'Modelled Δλ'],
      shoring.candidates.map((c) => [
        c.candidate_id,
        `${c.validation?.accepted ? 'ACCEPTED' : 'REFUSED'} (${c.validation?.code})`,
        c.support_capacity?.declared ? `${c.support_capacity.capacity_N} N` : 'undeclared',
        c.structural_before?.weakest_evaluated_multiplier_over_routes?.toFixed(2) ?? '—',
        c.unbounded_support_gain_withheld ? 'WITHHELD' : (c.structural_after?.weakest_evaluated_multiplier_over_routes?.toFixed(2) ?? '—'),
        c.unbounded_support_gain_withheld ? 'WITHHELD' : (c.modelled_change_in_weakest_multiplier != null ? c.modelled_change_in_weakest_multiplier.toFixed(3) : '—'),
      ]),
    ))
  } else {
    lines.push(shoring ? NOT_COMPUTED + '.' : 'NOT_COMPUTABLE (no hypothetical shoring evaluated for this scene).')
  }
  lines.push('')
  lines.push('## Not computed by this build')
  lines.push('- Structural equilibrium, factor of safety, bearing capacity: NOT_COMPUTABLE (no RC capacity or conventional FoS; rigid-block LP only when run).')
  lines.push('- Life detection and defect observations are not part of this report.')
  lines.push('')
  lines.push('## Limitations')
  lines.push('- Depth from a single photograph is relative. Unobserved surfaces are unknown, not free space.')
  lines.push('- Results apply only to the scene revision above. Any later edit invalidates them.')
  lines.push('- This report documents modelled results for engineer review. It does not authorise entry or removal of any element.')
  return lines.join('\n')
}
