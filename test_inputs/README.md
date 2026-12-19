# SUB-SURFACE test inputs

Inputs for every module of the prototype, with the **measured** result of running each one against
the local backend on 2026-12-19 (`results.json`). Re-run everything with:

```
D:/venvs/subsurface/Scripts/python.exe test_inputs/run_all.py
```

(backend running on http://127.0.0.1:8765; the physics env must be available for settle/removal.)

| Folder | What | Provenance |
|---|---|---|
| `photos/` | two photos of buildings damaged in the 1994 Northridge earthquake | public domain (US government / FEMA, via Wikimedia Commons) |
| `scene_import/` | 3D files to import (OBJ, JSON blocks, STL, point cloud) and three invalid files | SYNTHETIC, made for testing |
| `part_a/` | 6-channel WAV recordings + sensor positions for life detection | SYNTHETIC (direct-path model, no rubble), true source in each `README.json` |

---

## A. Collapse scenario walkthrough (Mission Overview tab)

| # | Input | Steps in the UI | Expected result (measured) |
|---|---|---|---|
| A1 | `photos/01_northridge_apartment_leanto.jpg`, pattern **Lean-to / A-frame**, seed 42 | Choose photo → pick pattern → **Run collapse scenario** | All 5 steps ✓. CNN: OK, spalling / exposed reinforcement / corrosion (indicative only: whole-building photo). 3 blocks; keystone **support_center**; 4 cavities, 10 openings, 4 passable; route **2.40 m**, min clearance **0.55 m**, 0 collisions |
| A2 | `photos/02_northridge_mall_aerial.jpg`, pattern **V-shape**, seed 42 | same | CNN: UNCERTAIN (efflorescence uncertain). 4 blocks; keystones **wall_left, wall_right**; 2 cavities, 4 openings all passable; route **2.49 m**, clearance **0.37 m**, 0 collisions |
| A3 | no photo, V-shape, seed 42 | Run without choosing a photo | Step 1 shows "skipped"; the rest as A2 |
| A4 | any photo, V-shape, seed **7** or **17** | Change the seed | Different settled geometry (4 blocks, CONVERGED); still 2 keystones and 2 safe under test; route numbers change |

## B. Site Mapping → scene generation, keystones, voids

| # | Input | Expected (measured) |
|---|---|---|
| B1 | Collapse type V-shape, seed 42 → Generate | 4 blocks, settle CONVERGED |
| B2 | Keystone analysis | 2 KEYSTONE (wall_left, wall_right), 2 SAFE_UNDER_TEST |
| B3 | Extract voids & openings | 2 cavities (16.0 m³, 27 % reachable each), 4 openings PASSABLE, crawl depth 4.2 m |
| B4 | Collapse type A-frame, seed 42 → Generate → Keystones → Voids | 3 blocks; 1 KEYSTONE (support_center); 4 cavities (two 0.04 m³ slivers), 10 openings, 4 passable |

## C. Block removal (click a block in 3D → Simulate removal)

| # | Scene / block | Expected (measured) |
|---|---|---|
| C1 | V-shape seed 42, **wall_left** | KEYSTONE, 3.43 m max displacement (slab falls) |
| C2 | V-shape seed 42, **slab_left** | SAFE_UNDER_TEST, 0.0 m |
| C3 | API: block `no_such_block` | HTTP 404 "block 'no_such_block' is not in scene …" |

## D. Rescue Route Planner (manual entry)

Load the scene first (V-shape or A-frame, seed 42), run keystones and voids, then in Rescue Route
Planner choose *Manual entry coordinates* and *Manual synthetic evaluation target*.

| # | Scene | Entry [x, y, z] | Target [x, y, z] | Expected (measured) |
|---|---|---|---|---|
| D1 | V-shape 42 | −2.05, 2.2, 0.55 | −2.05, 0, 0.55 | CANDIDATE_RESCUE_ROUTE, 2.49 m, clearance 0.37 m, 0 collisions, 3 variants |
| D2 | V-shape 42 | −2.05, 2.2, 0.55 | −3.125, 0, 1.5 (inside wall_left) | NOT_COMPUTABLE: "target point lies inside block wall_left" |
| D3 | A-frame 42 | −0.94, 2.2, 0.55 | −0.94, 0, 0.55 | CANDIDATE_RESCUE_ROUTE, 2.40 m, clearance 0.55 m, 0 collisions |
| D4 | A-frame 42 | −0.94, 2.2, 0.55 | 0, 0, 1.5 (inside support_center) | NOT_COMPUTABLE: "target point lies inside block support_center" |
| D5 | V-shape 42 | D1 points, Clearance (m) **0.5** | — | CANDIDATE, longer route 2.80 m (keeps further from rubble) |
| D6 | V-shape 42 | D1 points, Clearance (m) **0.8** | — | NO_FEASIBLE_ROUTE: "target has no passable voxel within 0.6 m (clearance >= 0.8 m …)" |

## E. Structural Analysis and Shoring (200 kg rescuer = 1,962 N)

| # | Input | Expected (measured) |
|---|---|---|
| E1 | V-shape 42, Run Structural Analysis, no material | Target **NOT ASSESSABLE**; rigid equilibrium λ ≥ 1000 (cap); contact bearing NOT ASSESSABLE; FEM UNAVAILABLE |
| E2 | same, API with material `{"sigma_c_pa": 2e7, "status": "SOURCED", "source": "…"}` | Target **TARGET_MET** (only because a strength was supplied; 20 MPa is a test value, not a measurement) |
| E3 | V-shape 42, Apply Shoring Simulation | 2 props; wall_left 3.43 m → 0.003 m, wall_right 3.43 m → 0.003 m (KEYSTONE → SAFE_UNDER_TEST) |
| E4 | A-frame 42, Apply Shoring Simulation | 2 props, one under each slab; support_center 3.45 m → 0.002 m |

## F. Scene import (Site Mapping → Import geometry)

| # | File | Options | Expected (measured) |
|---|---|---|---|
| F1 | `01_table_with_block.obj` | fixed ids `block_001, block_002` | 4 blocks, ground dropped; keystones 3 (both posts + slab), 1 safe (block on slab) |
| F2 | `02_lean_to_blocks.json` | — | 3 blocks (wall fixed, leaning slab, debris); 1 keystone (wall) |
| F3 | `03_wall_and_slab.stl` | tick "Fix every block touching the ground" | 2 blocks, 1 warning (fill/overlap note), 0 keystones |
| F4 | `04_two_boxes_cloud.xyz` | tick "Fix every block touching the ground" | 2 blocks from 16,000 points, 1 warning, 0 keystones |
| F5 | `90_bad_format.fbx` | — | HTTP 422 "unsupported file type '.fbx'" |
| F6 | `91_broken.json` | — | HTTP 422 JSON parse error |
| F7 | `92_empty.obj` | — | HTTP 422 "no geometry found in the file" |

## G. Life Detection (Part A tab)

Choose all six `ch*.wav` files of a case as *Waveforms* and its `positions.json` as *Sensor
positions*; leave the sample rate empty (read from the WAV). True source positions are in each
case's `README.json` (synthetic).

| # | Case | Expected (measured, after the R4 fix) |
|---|---|---|
| G1 | `01_tapping_source` (SNR 10 dB) | SURVIVOR_CANDIDATE at (1.51, 2.50, 1.20); true (1.5, 2.5, 1.2); error **0.012 m** |
| G2 | `02_weak_source_snr_-5dB` | SURVIVOR_CANDIDATE, error **0.59 m** |
| G3 | `03_decoy_white_noise` | DECOY_REJECTED (R1 residual, R2 closure, R3 subset stability) |
| G4 | `04_decoy_generator_tone` (1,400 Hz) | DECOY_REJECTED (R2, R3, R4 not harmonic) |
| G5 | only 3 of the WAV files | HTTP 422 "at least 4 waveform channels are required" |

These are idealised direct-path signals. They test the pipeline, not real-world detection.
