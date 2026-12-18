// SYNTHETIC DEMONSTRATION SCENE.
//
// These five handmade boxes exist only so the console can be exercised before
// fixtures/scene.json is available (permitted by ISH.md §F0). They are not the
// output of any structural analysis, and the demoRisk values are illustrative
// category assignments chosen to show every legend colour. They must not be
// read as computed risk.
//
// Data format follows ISH.md §3 and the plan's block fields:
//   id    unique demonstration identifier
//   dims  [x, y, z] box size, demonstration units
//   pos   [x, y, z] box centre, z-up coordinates, kept as-is (no y-up conversion)
//   quat  [x, y, z, w] orientation quaternion (identity = [0, 0, 0, 1])
//   demoRisk  one of RED | AMBER | GREEN | UNKNOWN (synthetic category only)
//
// Step E replaces this module's contents with data loaded from scene.json.

export const DEMO_SCENE_LABEL = 'Synthetic demonstration (handmade)'

export const DEMO_BLOCKS = [
  {
    id: 'DEMO-K01',
    dims: [2.0, 1.4, 1.0],
    pos: [-2.5, -1.5, 0.5],
    quat: [0, 0, 0, 1],
    demoRisk: 'RED',
  },
  {
    // Rotated 15 degrees about z: quat = [0, 0, sin(7.5°), cos(7.5°)]
    id: 'DEMO-K02',
    dims: [1.6, 1.6, 1.0],
    pos: [0.0, -1.8, 0.5],
    quat: [0, 0, 0.130526, 0.991445],
    demoRisk: 'AMBER',
  },
  {
    id: 'DEMO-K03',
    dims: [2.2, 1.2, 1.1],
    pos: [2.6, -1.2, 0.55],
    quat: [0, 0, 0, 1],
    demoRisk: 'GREEN',
  },
  {
    // Rotated 10 degrees about x: quat = [sin(5°), 0, 0, cos(5°)]
    id: 'DEMO-K04',
    dims: [1.8, 1.2, 1.2],
    pos: [-1.2, 1.8, 0.75],
    quat: [0.0871557, 0, 0, 0.9961947],
    demoRisk: 'RED',
  },
  {
    // Resting on the top face of DEMO-K03 (top face at z = 1.1)
    id: 'DEMO-K05',
    dims: [1.4, 1.0, 1.0],
    pos: [2.4, -1.2, 1.6],
    quat: [0, 0, 0, 1],
    demoRisk: 'UNKNOWN',
  },
]
