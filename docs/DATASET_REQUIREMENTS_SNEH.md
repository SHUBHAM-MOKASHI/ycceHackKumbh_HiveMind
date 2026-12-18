# Dataset Requirements Checklist for Sneh (`fixtures/` & `schemas/`)

> **Owner:** Sneh (`part_b/`, `schemas/`, `fixtures/`)
> **Consumer:** `ui/public/fixtures/` & Evaluation Lab (`TC-01` through `TC-06`)

All six Evaluation Lab preloaded test cases currently report **`DATASET UNAVAILABLE`** because `ui/public/fixtures/` contains only `.gitkeep`. Until these files are generated and validated against `schemas/*.schema.json`, the Evaluation Lab disables execution for those cases and skips them during **Run All Tests**.

---

## Required Files Checklist

| # | Target Path (`ui/public/fixtures/`) | Used By | Required Contents & Contract | Status |
|---:|---|---|---|---|
| 1 | `scene.json` | `TC-01`–`TC-06`, 3D Console | `scene.schema.json`: `scene_id`, `blocks[]` (`id`, `dims`, `pos`, `quat`, `defect`, `defect_factor`), `contacts[]`, `sensors[]`, `entry_hint` | [ ] Pending |
| 2 | `structural.json` | `TC-06`, Force/Shoring panel | `structural.schema.json`: `lambda_max`, `lambda_before`, `lambda_after`, `blocks[]` (`id`, `risk` RED/AMBER/GREEN, `residual_capacity`), `shoring.props[]`, `rescuer` (`point`, `load_n: 1962`) | [ ] Pending |
| 3 | `removal.json` | `TC-06`, Keystone removal | `removal.schema.json`: `removed_block_id`, `max_displacement_cm`, `frames[]` (moved block poses), `structural.blocks[]` | [ ] Pending |
| 4 | `tc01_detection_input.json` | `TC-01` (2 m, -5 dB SNR) | Multi-channel synthetic waveform metadata / reference + `sensors[]` + `truth.source_pos` at ~2 m depth, `-5 dB` SNR | [ ] Pending |
| 5 | `tc02_detection_input.json` | `TC-02` (5 m, -8 dB SNR) | Multi-channel synthetic waveform metadata / reference + `sensors[]` + `truth.source_pos` at ~5 m depth, `-8 dB` SNR | [ ] Pending |
| 6 | `tc03_detection_input.json` | `TC-03` (8 m, -10 dB, floodwater) | Multi-channel synthetic waveform metadata / reference + `sensors[]` + `truth.source_pos` at ~8 m depth, `-10 dB` SNR, floodwater noise | [ ] Pending |
| 7 | `tc04_decoy_input.json` | `TC-04` (generator decoy) | Multi-channel synthetic waveform with generator harmonic comb, `truth.source_present: false` | [ ] Pending |
| 8 | `tc05_sensor_failure_input.json` | `TC-05` (sensor failure) | Hybrid sensor array with `availability: "unreachable"` and `pos_valid: false` entries to verify safe exclusion | [ ] Pending |
| 9 | `detection.json` | 3D Console (Step F2) | `detection.schema.json`: `decision`, `reason`, `rules` (R1–R5), `estimate`, `cloud[]` (~500 pts), `waveform_preview`, `arrivals[]` | [ ] Pending |
| 10 | `route.json` | 3D Console (Step F6) | `route.schema.json`: `status` (`OK` \| `NO_FEASIBLE_ROUTE` \| `BREACH_REQUIRED` \| `NOT_COMPUTABLE`), `path[]`, `length_m`, `min_clearance_m`, `collisions` | [ ] Pending |

---

## Validation Rules
- Every fixture must validate against `schemas/*.schema.json` (JSON Schema draft 2020-12).
- Never fabricate ground-truth coordinates or pass/fail outcomes in frontend code.
- Synthetic benchmark files must carry `provenance: "SYNTHETIC-BENCH"` and the generating `seed`.
