# SUB-SURFACE: Development Roadmap (Part B focus)

Ordered by technical dependency, then by evaluation value per hour of effort. Effort figures are rough **estimates** for one developer working with Claude. They are not measurements.

The brief's priority order (P0–P7) is kept. Within it, long-lead items start first, so that waiting time (download, CPU training) overlaps with coding.

**Rule for every item:** it is done only when it has (a) a runnable command or endpoint, (b) automated tests with known answers, and (c) a stored output with provenance. The next major item does not start until then.

---

## Step 0: Prerequisites (blocking, about 1 h)

| # | Task | Why | Done when |
|---|---|---|---|
| 0.1 | Decide on PR #1: merge `origin/ish/frontend` into `main`, or base Part B on it **[CONFIRM]** | All existing code lives there. Part B work on `main` would diverge. | Part B branch created from a commit that contains `ui/`, `server/`, `models/` |
| 0.2 | Create a clean Python venv on the demo laptop (3.11 or 3.12; check PyBullet and torch CPU wheels first) | Anaconda torch fails here (OpenMP clash). No `python` on PATH. | `python -c "import torch, scipy, trimesh, pybullet"` succeeds without workarounds |
| 0.3 | Install Node LTS (needed for `ui/` build and tests) | No Node on this machine | `npm ci && npm test && npm run build` pass in `ui/` |
| 0.4 | Run the existing suites as a baseline: `python -m unittest` (CNN, 76 tests), `server/tests` (9), `ui` node tests | Nothing has been executed in this inspection | Pass/fail counts recorded in the PR |
| 0.5 | Add `schemas/` for the contracts in SYSTEM_ARCHITECTURE §4 plus `core/provenance.py` | Every module emits these | Schema tests pass on hand-written minimal examples |

---

## Priority 0: Defect CNN and CODEBRIM preprocessing

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P0.1 Approve and start the CODEBRIM download (8.3 GB, background) | licence confirmation | 10 min + download time | Archive with verified MD5 | Hash matches the record |
| P0.2 Inspect the archive (DATASET_INVENTORY §2.3) | P0.1 | 1 h | `docs/CODEBRIM_INSPECTION.md` with real counts and formats | Counts from code, not from the brief |
| P0.3 Add `efflorescence` to the canonical classes; write a CODEBRIM adapter (bbox crops + background crops, multi-hot, grouped IDs) | P0.2 | 2–3 h | `adapters.codebrim_manifest()` + tests | Manifest validates; class counts match P0.2 |
| P0.4 Timed 1-epoch CPU run, then the full training run in the background | P0.3, 0.2 | 30 min active + background hours | `best.pt`, `train_summary.json` | `test_images_loaded_during_training = 0` |
| P0.5 Evaluate: validation thresholds, then test once | P0.4 | 1 h | `eval/` metrics JSON, per-class P/R/F1/AP | Numbers come only from the run artefacts |
| P0.6 Measure params, size and CPU latency on the demo laptop; optional DS-conv ablation | P0.4 | 1 h | Table in EVAL_REPORT | Measured, not computed by hand |

Evaluation value: rubric item D. Training runs unattended once P0.3 is done.

## Priority 1: Parametric V-shape scenes and geometry loading

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P1.1 Scene generator registry + V/A-frame generator with stored params, seed and analytic truth | 0.5 | 3 h | `python -m part_b.scenes --type v_shape --seed 42 ...` → `scene.json` | Same seed gives byte-identical JSON; schema-valid |
| P1.2 PyBullet settle + contact extraction | P1.1, 0.2 | 3 h | settled `scene.json` with `contacts`, `settle` | Analytic micro-scenes (DATASET_INVENTORY §4.3) behave as expected |
| P1.3 Pancake, lean-to and irregular generators | P1.1 | 2 h | 3 more generators | Same tests |
| P1.4 Mesh import (OBJ/PLY/STL/GLB) → OBB blocks | P1.2 | 2 h | `geometry/load.py` | Round-trip export → import: pose and dimension error reported |
| P1.5 `/api/scene/generate`, `/api/scene/{id}`; UI shows the scene | P1.2 | 1–2 h | Real scene in the existing console | UI renders without normalizer changes, or the diff is documented |

Evaluation value: unlocks P2–P6 and the stage test. **This is the critical-path item.**

## Priority 2: Voids and entry openings

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P2.1 3-state occupancy + simulated scan ray-casting | P1.2 | 3 h | `voids/occupancy.py`, `observe.py` | Unknown voxels appear behind occluders in tests |
| P2.2 Cavity extraction + measurements | P2.1 | 2 h | `voids.json` cavities | V/A-frame IoU and volume error vs analytic truth, reported per voxel size |
| P2.3 Openings + clearance + passability | P2.2 | 2 h | `voids.json` openings | Narrow-passage and sealed-cavity tests give the expected status |
| P2.4 `/api/voids` + UI layers (cavities, openings, unknown) | P2.3 | 2 h | UI overlay | Visual check + contract test |

## Priority 3: Rigid-body block-removal experiments

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P3.1 Removal test with control run and corner displacement (SYSTEM_ARCHITECTURE §6.6) | P1.2 | 3 h | `physics/removal.py` | Two-block stack: removing the bottom block > 5 cm; removing a free block on the ground ≈ 0 |
| P3.2 `/api/remove` with frames (≤ 120) | P3.1 | 1–2 h | Existing UI animation works on a real scene | Response under 3 s, or precomputed at startup |
| P3.3 Sweep runner (multiprocessing, cache) across seeds 0–199 | P3.1 | 2 h | `keystone_report.json` per scene | Determinism check: rerunning gives the same labels |

## Priority 4: Keystone classification and overlays

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P4.1 LP admissibility predictor (rigid, friction; crushing optional) | P1.2 | 4 h | `capacity/lp.py` | SNEH.md §3.6 tests 1–5 pass |
| P4.2 F1 of predictor vs reference on seeds 100–199 + sensitivity flips | P3.3, P4.1 | 2 h | metrics in `keystone_report.json` | TP/FP/FN shown; tagged SIMULATION-DERIVED |
| P4.3 RED/AMBER/GREEN with reasons in `/api/structural` | P4.1, P3.1 | 1–2 h | UI recolouring | Every colour has a reason string |

## Priority 5: Bearing capacity, FoS and shoring

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P5.1 λ_max with the 1,962 N patch load; proportional factor reported | P4.1 | 2 h | `structural.json` `fos_modes` | Hand-checked single-block case |
| P5.2 Material assessment interface + sensitivity sweep | P5.1 | 2 h | `materials/assessment.py`, `/api/material` | Without a sourced value, outputs show a range or NOT_COMPUTABLE |
| P5.3 Prop modes (crushing, Euler) from sourced member data | P5.1 | 2 h | `capacity/modes.py` | Closed-form test values |
| P5.4 Greedy shoring + re-run removal with props | P5.1, P2.1, P3.1 | 3 h | `/api/shoring` | Reports MET or NOT MET honestly; λ recomputed after every prop |

## Priority 6: 3D rescue pathfinding

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P6.1 C-space, cost, 26-connected A*, path verification | P2.3, P4.3 | 4 h | `routing/` | Blocked-corridor tests; zero collisions on re-sampling |
| P6.2 Part A target handling (cloud region, target offset) | P6.1 | 1–2 h | `targets.py` | Works with a fixture `detection.json`. Uses real Part A output when it exists. |
| P6.3 Risk-aware vs shortest-path benchmark on held-out seeds | P6.1 | 1 h | SYNTHETIC-BENCH table | Success rate, length, min clearance, overhead risk |

## Priority 7: Integrated console and LAN sync

| Item | Depends on | Effort | Deliverable | Acceptance |
|---|---|---|---|---|
| P7.1 Wire all real endpoints; remove 501 stubs one by one | P1–P6 | 2–3 h | End-to-end demo on one machine | Airplane-mode run with netcheck isolated |
| P7.2 BLUE/CYAN/UNKNOWN styling, assumption and provenance tags in panels | P7.1 | 2 h | UI | Wording rules (PLAN.md §8) respected |
| P7.3 Yjs sync over LAN (y-webrtc, local signalling) | P7.1 | Implemented (MVP) | `ui/src/sync.js` | Removal playback sharing is coded; two physical devices still need to verify it |
| P7.4 EVAL_REPORT generator | all | 2 h | `make eval` | Every number traceable to a run artefact |

---

## Cut line [CONFIRM time budget]

The v3 plan's freeze is **07:30 on 19 Dec**. If that still applies, the full roadmap (about 60–80 h estimated) does not fit. Suggested **hackathon scope**:

**Keep:** Step 0 · P0.1–P0.5 (training runs in the background) · P1.1, P1.2, P1.5 · P2.1–P2.3 · P3.1, P3.2 · P4.1, P4.3 · P5.1, P5.4 · P6.1 · P7.1.

**Defer:** P0.6 DS-conv ablation · P1.3 extra collapse types (keep irregular only if time allows) · P1.4 mesh import · P3.3 full 200-seed sweep (run a smaller N and **report that N**) · P4.2 at full scale · P5.2 sweep UI · P5.3 · P6.3 · physical P7.3 sync rehearsal.

**Never cut:** interactive keystone removal on a real generated scene · honest MET or NOT MET for FoS · the `NO_FEASIBLE_ROUTE` / `BREACH_REQUIRED` cases · offline proof.

---

## First feature recommendation

**Start with P0.1–P0.3 (CODEBRIM ingestion), then go straight to P1.1–P1.2.**

- P0's code (the CNN, training and evaluation) already exists. Its blocker is the **8.3 GB download and an inspection**: about 3–4 hours of active work, then unattended CPU training. Starting it first hides that waiting time.
- P1 (parametric V-shape + settle) is on the critical path for every other Part B module and for the live stage test. It should begin as soon as P0.3 is running.
- If the CODEBRIM download or licence is **not approved**, start with P1.1 immediately. P0 then remains blocked, and the CNN result must be reported as "untrained".

---

## Dependency graph

```
0.1 merge ─┬─ 0.2 venv ─┬─ P0.1→P0.2→P0.3→P0.4→P0.5→P0.6
           │            └─ P1.1→P1.2─┬─ P1.3, P1.4, P1.5
           └─ 0.5 schemas ┘           ├─ P2.1→P2.2→P2.3→P2.4 ─────────┐
                                      ├─ P3.1→P3.2, P3.3 ──┐          │
                                      └─ P4.1 ─────────────┴→P4.2, P4.3┴→P6.1→P6.2→P6.3
                                                 └→P5.1→P5.2, P5.3, P5.4
                                                                  all → P7.*
```
