// Preloaded test scenario definitions for the Offline Test & Evaluation Lab.
// Each scenario checks actual local fixture availability and never fabricates datasets or results.

export const TEST_EXECUTION_STATUS = Object.freeze({
  IDLE: 'IDLE',
  RUNNING: 'RUNNING',
  COMPLETED: 'COMPLETED',
  FAILED: 'FAILED',
  NOT_COMPUTABLE: 'NOT COMPUTABLE',
  DATASET_UNAVAILABLE: 'DATASET UNAVAILABLE',
  BACKEND_UNAVAILABLE: 'BACKEND UNAVAILABLE',
  NOT_EVALUATED: 'NOT EVALUATED',
})

export const PRELOADED_SCENARIOS = [
  {
    id: 'TC-01',
    name: 'Shallow buried source (2 m, -5 dB SNR)',
    category: 'evaluation',
    provenance: 'SYNTHETIC-BENCH',
    description: 'Human tapping source buried at 2 m depth in heterogeneous rubble at -5 dB SNR.',
    parameters: {
      depth_m: 2.0,
      snr_db: -5,
      source_present: true,
      noise_type: 'ambient_rubble',
      target_max_error_m: 0.5,
    },
    requiredFixtures: ['/fixtures/tc01_detection_input.json', '/fixtures/scene.json'],
    expectedBehaviour:
      'Decision = SURVIVOR CANDIDATE; 3D Euclidean localization error < 0.5 m (plan §16).',
    endpoint: 'POST /api/detect',
  },
  {
    id: 'TC-02',
    name: 'Deep buried source (5 m, -8 dB SNR)',
    category: 'evaluation',
    provenance: 'SYNTHETIC-BENCH',
    description: 'Human tapping source at 5 m depth with moderate concrete attenuation and -8 dB SNR.',
    parameters: {
      depth_m: 5.0,
      snr_db: -8,
      source_present: true,
      noise_type: 'ambient_rubble',
    },
    requiredFixtures: ['/fixtures/tc02_detection_input.json', '/fixtures/scene.json'],
    expectedBehaviour:
      'Decision = SURVIVOR CANDIDATE; uncertainty cloud reflects depth smearing; no overconfident pin.',
    endpoint: 'POST /api/detect',
  },
  {
    id: 'TC-03',
    name: 'Extreme depth (8 m, -10 dB SNR, floodwater noise)',
    category: 'evaluation',
    provenance: 'SYNTHETIC-BENCH',
    description:
      'Deep 8 m acoustic source under -10 dB SNR with broadband floodwater background interference.',
    parameters: {
      depth_m: 8.0,
      snr_db: -10,
      source_present: true,
      noise_type: 'floodwater',
      target_max_error_m: 1.0,
    },
    requiredFixtures: ['/fixtures/tc03_detection_input.json', '/fixtures/scene.json'],
    expectedBehaviour:
      'Decision = SURVIVOR CANDIDATE (< 1.0 m target error per plan §16) or honest NOT COMPUTABLE if below noise floor.',
    endpoint: 'POST /api/detect',
  },
  {
    id: 'TC-04',
    name: 'Empty rubble with generator noise (no source)',
    category: 'evaluation',
    provenance: 'SYNTHETIC-BENCH',
    description: 'No buried human source; diesel generator harmonic comb and machinery vibration present.',
    parameters: {
      depth_m: null,
      snr_db: -5,
      source_present: false,
      noise_type: 'generator_comb',
      target_false_alarms: 0,
    },
    requiredFixtures: ['/fixtures/tc04_decoy_input.json', '/fixtures/scene.json'],
    expectedBehaviour:
      'Decision = DECOY REJECTED (or NO SOURCE) with rule R1-R5 reason; never outputs SURVIVOR CANDIDATE.',
    endpoint: 'POST /api/detect',
  },
  {
    id: 'TC-05',
    name: 'Sensor failure & uncertain positions',
    category: 'evaluation',
    provenance: 'SYNTHETIC-BENCH',
    description:
      'Hybrid array with unreachable sensors and unvalidated pre-installed sensor positions.',
    parameters: {
      unavailable_sensors: true,
      uncertain_positions: true,
      source_present: true,
    },
    requiredFixtures: ['/fixtures/tc05_sensor_failure_input.json', '/fixtures/scene.json'],
    expectedBehaviour:
      'Unavailable sensors excluded without marking destroyed; unvalidated positions not plotted; honest NOT COMPUTABLE if < minimum active aperture.',
    endpoint: 'POST /api/detect',
  },
  {
    id: 'TC-06',
    name: 'Keystone removal, shoring & 200 kg rescuer load',
    category: 'evaluation',
    provenance: 'SYNTHETIC-BENCH',
    description:
      'Simulates keystone block removal (> 5 cm displacement RED), applies 1962 N rescuer load, and verifies shoring props.',
    parameters: {
      rescuer_load_n: 1962,
      displacement_threshold_cm: 5.0,
      target_post_shoring_lambda_min: 2.0,
    },
    requiredFixtures: ['/fixtures/scene.json', '/fixtures/structural.json', '/fixtures/removal.json'],
    expectedBehaviour:
      'Keystone flagged RED (> 5 cm displacement); post-shoring lambda_max >= 2.0 at 1962 N (plan §16).',
    endpoint: 'POST /api/remove + POST /api/shoring',
  },
]
