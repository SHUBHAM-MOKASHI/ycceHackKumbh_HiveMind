# SUB-SURFACE Part B — Evaluation report

Branch `part-b-blueprint`, 2026-12-19. Every number below was produced by code in this repository on
this laptop (CPU only); the command that reproduces it is given with each section.

**Scope of every result:** synthetic scenes from two generators (V-shape and A-frame lean-to
collapse, 20 seeds each), a rigid-body engine (PyBullet) and an equilibrium LP. Nothing here is
validated against a real collapse, measured material data or a physical experiment. GREEN /
SAFE_UNDER_TEST means "passed this computational test", not "safe".

| Tag | Meaning |
|---|---|
| SYNTHETIC-BENCH | compared with analytic truth of a generated scene |
| SIMULATION-DERIVED | output of the PyBullet / LP models, no external reference |
| GT-REQUIRED | metric needs ground truth that does not exist yet |

---

## A. Defect CNN (CODEBRIM) — dataset test split

Full write-up: `models/defect_cnn/TRAINING_RESULTS.md`.

| Item | Value |
|---|---|
| Data | CODEBRIM defect crops, 5,222 crops; split by image group (ORB all-pairs, ≥30 inliers): train 3,120 / val 1,337 / test 745 crops, 0 groups shared |
| Model | `DefectCNN`, 98,325 parameters, 0.4 MB checkpoint, 128 px input |
| Training | early stop at epoch 11 (best 6), 272 s on CPU |
| Thresholds | tuned per class on validation; test evaluated once |
| CPU latency | median 2.2 ms per crop (batch 1) |

| Class | Test F1 | Test precision | Test recall |
|---|---|---|---|
| crack | 0.758 | 0.715 | 0.806 |
| spalling | 0.505 | 0.590 | 0.442 |
| efflorescence | 0.346 | 0.282 | 0.449 |
| exposed_reinforcement | 0.629 | 0.681 | 0.585 |
| corrosion | 0.559 | 0.568 | 0.550 |
| **macro F1** | **0.560** (val 0.675) | | |

Limits: one run, one seed; validation overstates test by 0.115 macro F1; efflorescence is weak;
no "no defect" class; groups are overlapping views, not whole bridges, so test may still be
optimistic for an unseen structure. Not field-validated. Output is a visible-surface observation
and does not enter the FoS.

---

## B. Void extraction — SYNTHETIC-BENCH

`python -m part_b.eval.bench_voids_routes <sweep parent dir>` (section "voids_truth").
40 generated scenes (unsettled, where the analytic cavity truth is valid), voxel 0.1 m,
`full_geometry` observation.

| Metric | V-shape (40 truth cavities) | A-frame (40 truth cavities) |
|---|---|---|
| Truth cavities matched | 40 / 40 | 40 / 40 |
| Extracted cavity components | 40 | 80 (each A-frame also yields two 0.04 m³ one-voxel slivers under the slab feet, no analytic truth: 40 false-positive cavities at this voxel size) |
| Voxel IoU vs voxelised truth | 1.000 (all) | 1.000 (all) |
| Volume error vs analytic volume | −3.3 % (all) | −1.5 % to −2.9 % |
| Truth openings / centroid distance | 80; 0.065 m (all) | 80; 0.053–0.055 m |

How to read it: with full geometry the extractor sees exactly the voxelised truth, so IoU 1.0 only
confirms the extraction logic; it is **not** a detection score. The meaningful figure is the
volume error against the analytic shape (−1.5 % to −3.3 %), which is the voxel discretisation.
Truth is not valid after settling (blocks move), so settled scenes have no void reference
(GT-REQUIRED). Under the `simulated_scan` observation used by the API, 67 of 132 cavities are
OBSERVED, 64 PARTIALLY_OBSERVED and 1 UNOBSERVED.

### Opening depth and accessibility (M8) — SIMULATION-DERIVED

Same benchmark, 40 settled scenes, simulated scan, rescuer radius 0.3 m. Accessible = passable
space of the route planner (observed free, conservative clearance ≥ 0.3 m, solid within 1.2 m below)
reached from an opening without leaving the cavity.

| Metric | Value |
|---|---|
| Cavities | 132: 79 PARTLY_ACCESSIBLE, 53 NOT_ENTERABLE_AT_RADIUS, 0 ACCESSIBLE (> 50 %) |
| Accessible fraction per cavity | median 17 %, max 32 % |
| Enterable openings | 157 |
| Crawl depth (enterable openings) | median 4.35 m, 0.15–6.23 m |

The high, unsupported upper part of each V/A cavity is excluded by the 1.2 m support rule, which is
why no cavity is more than about a third accessible. No reference exists for these values
(GT-REQUIRED); unit tests check them on a tunnel with known dimensions (`part_b/tests/test_access.py`).

---

## C. Keystones — LP predictor vs removal simulation

Full write-up: `docs/KEYSTONE_EVAL.md`. 40 settled scenes, 280 blocks, 280 single-block removal
experiments (threshold 0.05 m, 9 INCONCLUSIVE excluded, all from v_shape seed 17).

| Subset | TP | FP | FN | TN | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| all | 59 | 0 | 0 | 212 | 1.000 | 1.000 | 1.000 |

The reference is the PyBullet removal test, not reality. The scenes are easy: the smallest keystone
displacement is 0.170 m and the largest safe one 0.00045 m, so nothing tests the threshold.

---

## D. Structural assessment (rescuer load) — SIMULATION-DERIVED

`python -m part_b.eval.bench_shoring <sweep parent dir>` with the physics env on PATH.
8 settled scenes (V-shape and A-frame seeds 0–3); load case 1,962 N (200 kg) on the heaviest movable
slab; μ = 0.7; no material given.

| Mode | Result on all 8 scenes |
|---|---|
| rigid_equilibrium (LP, sliding + tipping) | ASSESSED; λ ≥ 1000 (cap: no mechanism found up to 1000 × the rescuer load) |
| contact_bearing | NOT_ASSESSABLE — no sourced material strength |
| fem_member_check | UNAVAILABLE — no FEM model |
| FoS ≥ 2.0 target | **NOT_ASSESSABLE** (8 / 8) |

The LP is deterministic; the removal simulation was reproducible in the unit tests
(`test_reproducible_and_report`). No displacement error against an external reference can be
given (GT-REQUIRED). The FoS target is never set to MET without a strength value.

---

## E. Shoring — SIMULATION-DERIVED

Same 8 scenes. Candidate props (vertical, rigid, 0.3–3.0 m, capacity NOT_ASSESSABLE without a
rating) are ranked by the LP; the top configurations are re-run in the removal simulation, which
decides.

| Scene type | Keystone | Removal displacement without → with props | Label with props |
|---|---|---|---|
| V-shape s0–s3 | wall_left, wall_right (2 each) | 3.34–3.95 m → 0.0024–0.0029 m | SAFE_UNDER_TEST (8 / 8 keystones) |
| A-frame s0–s2 | support_center | 3.03–3.71 m → 0.0020–0.0025 m | SAFE_UNDER_TEST (3 / 3) |
| A-frame s3 | support_center | 3.58 m → 0.38 m | **KEYSTONE** (not fixed) |

* The A-frame central support drops both slabs. Props under one slab never held it (before the
  fix, all four scenes stayed at 2.9–3.5 m); one prop under each slab near the apex does. This was
  found by this benchmark and fixed in commit `af5cd6a` (`cross_block_checks`).
* **LP and simulation disagree often:** of 72 simulated configurations, 35 agree and 37 disagree
  (V-shape 8 / 24 agree; A-frame single-block configurations 24 / 24; A-frame cross-block pairs 3 / 24). The LP is only a ranking aid.
* Run time: 5–23 s per scene for shoring with simulation.
* Prop capacity and support utilisation: NOT_ASSESSABLE without a rated prop and measured loads.

---

## F. Routing — SIMULATION-DERIVED

Same benchmark as B (section "routes"). 40 settled scenes, simulated scan, rescuer radius 0.3 m.
One route per opening to a synthetic target in its cavity (cavity centroid, 0.5 m above its floor),
entry 0.25 m outside the opening; keystones from scene truth marked RED.

| Metric | Value |
|---|---|
| Routes requested | 361 |
| CANDIDATE route found (status OK) | 346 (95.8 %) |
| Rejected: endpoint inside a block | 11 (NOT_COMPUTABLE) |
| Rejected: entry and target in the same voxel | 2 (NOT_COMPUTABLE) |
| No feasible route | 2 |
| Collisions in validated routes | 0 (path re-checked every 5 cm) |
| Minimum clearance on routes | 0.311 m (conservative clearance never below the 0.3 m radius) |
| Route length | median 2.73 m, 0.25–14.75 m |
| Unknown exposure | median 0, max 12 % of path length |
| Planning time | median 0.09 s, max 0.63 s (voids grid: median 3.4 s per scene) |

192 of the successful routes start next to an opening classified TOO_NARROW: the entry point lies
outside and the planner went around to a wider opening. A route from an opening therefore does not
mean that opening is usable; the opening's own status and `enterable` flag say that. Routes are
labelled CANDIDATE_RESCUE_ROUTE and have no FoS (min_fos NOT_COMPUTABLE).

---

## G. Offline operation

| Check | Result |
|---|---|
| Backend + UI start locally (uvicorn on 127.0.0.1, UI served by the backend) | yes |
| CNN inference without network (`/api/defects`) | yes (local checkpoint) |
| Simulation (PyBullet in a local conda env) | yes |
| Route planning | yes |
| Non-local HTTP(S), WS(S), STUN or TURN endpoints in runtime source/build | none found (static scan; dependency documentation links allowlisted) |
| LAN removal sync implementation | MVP in code; two physical devices not yet tested |
| Run with the network adapter disabled | **not tested** |

---

## H. Tests (2026-12-19)

| Suite | Command | Result |
|---|---|---|
| Part B (backend env) | `python -m unittest discover -s part_b/tests -t .` | 83 run, 70 pass, 13 skipped (need PyBullet in-process), 0 fail |
| Part B physics + capacity (physics env, PATH DLLs configured) | `python -m unittest part_b.tests.test_settle part_b.tests.test_removal part_b.tests.test_capacity` | 32 pass |
| Server API | `python -m pytest -q server/tests` | 17 pass |
| Part A | `python -m unittest discover -s part_a/tests -t .` | 5 pass |
| Offline URL scanner | `python tools/no_external_urls.py` + scanner tests | Pass; 4 tests, no non-local network endpoints |
| Defect CNN | `python -m unittest discover -s models/defect_cnn/tests -t .` | 98 pass |
| UI | `npm test` (in `ui/`) | 66 pass |
| Browser end-to-end (headless Edge, live backend) | scratch script, not in the repo | generate → keystones → voids → route → structural → shoring; import OBJ → keystones; photo scenario walkthrough with two public-domain 1994 Northridge photos (V-shape and lean-to): all steps pass, no page errors |

The entire Part B suite is not run in the physics env: one scene-import test requires scikit-learn,
which remains in the backend environment. The backend environment skips PyBullet-only cases; the
32 physics/capacity cases are run separately with the documented PATH setup. The browser e2e
script is not committed.

---

## I. What needs real data before any field use

* **Part A:** the repository now contains a bounded local detection MVP (GCC-PHAT,
  multilateration and R1-R5 rules). It is not calibrated on real blind data and is not
  evidence of field recall or false-alarm performance.
  Unit tests cover a sub-sample delay and a synthetic multilateration case; these are correctness
  checks, not a held-out signal benchmark. `python -m part_a.evaluate --trials 5 --snr-db -5`
  is a deterministic smoke benchmark (direct-path pulse at −5 dB, white noise, stationary-tone and
  noise-only decoys; seed 20261219). In 5 positive trials, 3 were candidates and 2 were rejected;
  localization error was mean 0.963 m, median 0.743 m, max 2.116 m. Neither decoy type was accepted
  in 5 trials each. These tiny synthetic samples are diagnostic only, not a false-alarm estimate;
  no blind-file or field SNR-sweep score is claimed.
* **Offline proof:** `python tools/no_external_urls.py` passes on the runtime source and built UI.
  The build also removes y-webrtc's public signaling and simple-peer's public STUN defaults, while
  runtime validation accepts only local signaling hosts and sets an empty ICE server list. This is
  a static endpoint scan only. Airplane Mode execution remains unverified; the live `/api/netcheck`
  must report isolated after network adapters are disabled.

* **LAN sync:** removal playback is shared through a persisted Yjs append-only room log over
  y-webrtc. It requires the same scene on each device, a private signaling host, and a trusted LAN.
  Two physical devices have not yet been tested; do not treat the feature as field-validated.

* **Structure:** surveyed geometry of a real collapse, contact conditions and block masses.
* **Material:** measured or sourced concrete/masonry strength and friction; without them bearing
  and FoS stay NOT_ASSESSABLE.
* **Physical experiments:** removal and shoring tests on physical models to check the rigid-body
  results and the 0.05 m threshold.
* **Sensors:** real scans (LiDAR / depth) for void extraction; the simulated scan is idealised.
* **Props:** rated capacities and installation constraints.
* **Engineering review:** every output is a computational candidate for a qualified structural
  engineer; nothing here is a certified or approved design.
