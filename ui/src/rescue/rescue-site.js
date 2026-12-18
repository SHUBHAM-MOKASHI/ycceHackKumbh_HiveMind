// Pure request builders and the labelled synthetic demo site. No DOM, so Node tests can import this file.

// Synthetic demo site. Every value below is declared for the benchmark only and is labelled on screen.
export const DEMO_SITE = Object.freeze({
  fixture: '/fixtures/benchmarks/physics-slab-on-piers.json',
  name: 'SYNTH-SLAB-ON-PIERS',
  loadTarget: { block_id: 'SLAB', position_m: [0, 0, 1.3] },
  // SYNTHETIC DEMO LIMIT: a declared compressive limit per pier-to-slab contact. Not a material property.
  contactLimits: [
    { objects: ['PIER-L', 'SLAB'], max_normal_N: 50000 },
    { objects: ['PIER-R', 'SLAB'], max_normal_N: 50000 },
  ],
  route: {
    bounds_min: [-3, -2, 0],
    bounds_max: [3, 2, 2.5],
    resolution_m: 0.1,
    start_m: [0, -1.5, 0.5],
    target_m: [0, 1.5, 0.5],
    required_radius_m: 0,
    max_routes: 3,
    default_state: 'FREE', // undeclared space is FREE only in the synthetic benchmark
  },
})

/** Request for the rigid-block load assessment: entry = proposed rescue load; return = same load plus any casualty mass. */
export function buildLoadRequest({ scene, proposedKg, returnExtraKg = 0, site = DEMO_SITE }) {
  const base = { id: 'rescuer-1', role: 'rescuer', block_id: site.loadTarget.block_id, position_m: site.loadTarget.position_m }
  const ret = [{ ...base, mass_kg: proposedKg }]
  if (returnExtraKg > 0) {
    ret.push({ id: 'casualty-1', role: 'victim', block_id: site.loadTarget.block_id, position_m: site.loadTarget.position_m, mass_kg: returnExtraKg })
  }
  return {
    scene,
    expected_revision: scene.scene_revision,
    configurations: { entry: [{ ...base, mass_kg: proposedKg }], return: ret },
    contact_limits: site.contactLimits,
  }
}

export function buildRouteRequest({ scene, site = DEMO_SITE }) {
  return { scene, expected_revision: scene.scene_revision, ...site.route }
}
