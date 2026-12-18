# SUB-SURFACE: Project Understanding

**Prepared:** 18 Dec 2026, from a read-only inspection of the repository and this machine.
**Scope:** understanding and planning only. Nothing was implemented, installed, downloaded or deleted.

## 0. How to read this document

Every statement carries one of these markers:

| Marker | Meaning |
|---|---|
| **[EXISTS]** | Present in the repository and inspected. A file path or commit is given. |
| **[EXISTS-UNMERGED]** | Present only on branch `origin/ish/frontend` (open PR #1), not on `main`. |
| **[PLANNED]** | Described in an earlier plan document, but no code exists. |
| **[PROPOSED]** | New in this blueprint. |
| **[MISSING]** | Required by the brief, with no code and no plan. |
| **[CONFIRM]** | An assumption or open question that needs a team decision. |

"Inspected" means the file was read. It does not mean the code was run. **No test suite was executed**, because this machine has no working Python environment for the project and no Node.js (see §2.3).

---

## 1. Project vision (from the brief)

SUB-SURFACE is an offline-first decision-support platform for urban search and rescue after an earthquake-induced building collapse. It answers two questions:

1. **Where might trapped people be?** (Part A: survivor localization)
2. **How can rescuers reach them, and how risky is the rubble around the route?** (Part B: 3D structural intelligence)

Both parts feed one local 3D console, the **Air-Gapped Field Rescue OS**. It must run without internet or cloud AI services and sync squad devices over a local LAN.

The platform supports decisions. It never certifies safety, never confirms that a person is present, and never presents simulation-derived labels as real-world validation.

---

## 2. What the repository actually contains

### 2.1 Branches and commits

| Ref | Commit | Content |
|---|---|---|
| local `main` | `44f25e5` (3 commits ahead of `origin/main`, merge commits only) | Planning Markdown only |
| `origin/main` | `01a2863` | Same planning Markdown |
| `origin/ish/frontend` (= `refs/pull/1/head`) | `d774e9a`, 18 Dec 18:36 IST | Planning docs moved into `docs/`, plus **all code that exists**: `ui/`, `server/`, `models/defect_cnn/` |

**[EXISTS]** Files on `main`: `README.md`, `PLAN.md`, `SUBSURFACE_IMPLEMENTATION_PLAN (1).md` (v3 plan), `IMPLEMENTATION_PLAN.md` (master 3-person plan with JSON contracts), `AUDIT_REPORT.md`, `ISH.md`, `SHUB.md`, `SNEH.md`.

**Consequence:** any Part B work that starts on `main` will diverge from PR #1. **[CONFIRM]** Merge PR #1 into `main` (or branch Part B from `origin/ish/frontend`) before writing code.

### 2.2 Code on `origin/ish/frontend` [EXISTS-UNMERGED]

| Area | Path | What it does | State |
|---|---|---|---|
| Frontend | `ui/` (Vite 8, `three` 0.187, plain JavaScript, no React) | 3D console: blocks with RED/AMBER/GREEN, keystone-removal animator, likelihood cloud and ellipsoid, sensor markers, route line, shoring props, force/structural/route/detection/waveform/CNN panels, offline badge, "Evaluation Lab" with 6 predefined test cases, JSON/CSV/Markdown exports | Renders and validates API responses. **Computes no science.** 8 `node --test` files (not run). Only a hand-made 5-box demo scene, explicitly labelled synthetic. No external URLs in `ui/src` (one SVG namespace string). |
| Backend | `server/` (FastAPI) | `GET /api/health`, `GET /api/netcheck` (DNS and TCP isolation probe), `POST /api/defects` (CNN inference with upload validation) | `/api/detect`, `/api/structural`, `/api/remove`, `/api/shoring` and `/api/route` return **HTTP 501 NOT_COMPUTABLE**. 9 tests (not run). |
| Defect CNN | `models/defect_cnn/` | Custom multi-label CNN, training, evaluation, threshold tuning, inference, tiling, dataset adapters, structural-evidence contract | Software complete. **No dataset, no trained checkpoint.** 76 tests (not run). Details in §4.1. |
| Docs | `docs/EVALUATION_LAB.md`, `docs/FUTURE_SENSOR_ARCHITECTURE.md`, `docs/DATASET_REQUIREMENTS_SNEH.md`, `models/defect_cnn/{README,DATASET_PLAN,API_CONTRACT}.md` | Lab design, hybrid sensor concept, fixture checklist, CNN dataset plan | All fixtures are listed as pending |

**[MISSING] everywhere:** `schemas/`, `fixtures/`, `core/`, `part_a/`, `part_b/`, `routing/`, `eval/`, `io_adapters/`, `sync/`, `Makefile`, root `requirements.txt`, `THIRD_PARTY.md`, `EVAL_REPORT.md`, all 3D assets (no PLY/PCD/OBJ/STL/GLB/GLTF in any branch), and all datasets.

### 2.3 This machine (inspected 18 Dec)

| Item | Finding |
|---|---|
| `python` on PATH | **None** (only the Microsoft Store alias) |
| Anaconda Python | `D:\anaconda\python.exe` 3.13.9 with torch 2.6.0+cpu, numpy 2.3.5, scipy 1.16.3, scikit-learn 1.7.2, pillow 12.0.0, jsonschema 4.25.0 |
| torch import | **Fails** with an OpenMP clash (`libiomp5md.dll already initialized`). It only runs with the unsafe workaround `KMP_DUPLICATE_LIB_OK=TRUE`. A clean venv is needed. |
| Not installed | fastapi, uvicorn, trimesh, open3d, pybullet, openseespy, librosa, obspy, pyroomacoustics |
| Node.js / npm | **Not installed** (cannot build or test `ui/`) |
| GPU | No NVIDIA GPU detected: **CPU-only training** |
| RAM / disk | 15.7 GB RAM; D: 216 GB free, C: 62 GB free |
| Datasets | No CODEBRIM, ESC-50 or UrbanSound8K under `D:\` or `C:\Users\HP` (search depth 5) |

`models/defect_cnn/requirements.txt` says it was verified on Python 3.13.5 with torch ≥ 2.14, which is a different machine. **[CONFIRM]** which laptop is the demo machine.

---

## 3. Part A: survivor localization

### 3.1 Vision
Turn multi-sensor acoustic and seismic recordings into a 3D **relative-likelihood** volume of possible sound-producing sources. Reject generator decoys. Report uncertainty, and never report a confirmed survivor.

### 3.2 Actual state
- **[MISSING]** No signal processing exists: `synth.py`, `tdoa.py`, `locate.py`, `features.py` and `decoy.py` are absent. The brief's instruction to "preserve existing Part A functionality" therefore applies to the following items only.
- **[EXISTS-UNMERGED]** Part A UI and contract handling: `ui/src/detection.js` (normalizer), `ui/src/cloud.js` (cloud, ellipsoid and estimate marker), `ui/src/panels/detection.js`, `ui/src/panels/waveform.js`, `ui/src/sensors3d.js`, Evaluation Lab cases TC-01 to TC-05, and `postDetect()` in `ui/src/api.js`.
- **[EXISTS]** The Part A output contract, `detection.json` (`IMPLEMENTATION_PLAN.md` §4.2): `decision` ∈ {SURVIVOR_CANDIDATE, NO_SOURCE, DECOY_REJECTED, NOT_COMPUTABLE}, `estimate.pos`, `uncertainty.ellipsoid_axes_m` and `ellipsoid_quat`, and `cloud.points` = `[x, y, z, w]` with up to 5,000 points of relative likelihood.
- **[EXISTS-UNMERGED]** `docs/FUTURE_SENSOR_ARCHITECTURE.md` proposes optional sensor fields (`sensor_id`, `availability`, `pos_valid`, `position_uncertainty_m`). They are not in any schema yet.

### 3.3 Interface Part A must give Part B
Part B needs **candidate target regions, not one point**:

| Field | Source | Use in Part B |
|---|---|---|
| `decision` | detection.json | Plan routes only for `SURVIVOR_CANDIDATE`. Otherwise show the reason. |
| `estimate.pos` | detection.json | Default route target |
| `cloud.points[x,y,z,w]` | detection.json | Target **region**: route to the reachable free voxel with the best combination of likelihood and cost (§SYSTEM_ARCHITECTURE 6.10) |
| `uncertainty` | detection.json | Size of the target region; displayed |
| frame and units | scene.json `frame`, SI | Part A and Part B must share one z-up metric frame. **[CONFIRM]** how sensor coordinates are registered to rubble geometry in the field. |

A Part A estimate may fall **inside solid rubble**, since a person is in a void too small for the voxel grid, or the estimate is off. The router must then reach the nearest reachable free voxel and report the remaining distance, or return `BREACH_REQUIRED`. It must never snap the estimate silently.

**[CONFIRM] Ownership risk:** Part A carries 25 rubric points and half of the live stage test (two blind files), and nobody has written any of it. This blueprint focuses on Part B as instructed, but the gap is the largest single scoring risk (TECHNICAL_RISKS R-01).

---

## 4. Part B: 3D structural intelligence, module by module

| # | Module | State | Key finding |
|---|---|---|---|
| 1 | Concrete defect CNN | **[EXISTS-UNMERGED]**, untrained | See §4.1 |
| 2 | 3D geometry load/reconstruct | **[PLANNED]** (`read_scene.py`, `scene.py`) | No code, no assets |
| 3 | Collapse-pattern understanding (V-shape) | **[MISSING]** | No plan mentions V-shape. The planned `scene.py` drops random slabs ("pancaked frame"). |
| 4 | Void and entry-hole extraction | **[PLANNED]** (`voxelize.py`, `voids.py`) | The plans use a 2-state grid. The brief requires 3 states (occupied / observed-empty / unknown). |
| 5 | Defect-degraded structural model | **[PLANNED]**, with a conflict | `SNEH.md` §3.4 hard-codes strength factors (0.9 / 0.7 / 0.6 / 0.5). The brief forbids invented degradation percentages, and the CNN contract forces `strength_reduction_factor = null`. See §6. |
| 6 | Keystone identification | **[PLANNED]** | PyBullet removal test with the > 5 cm criterion (reference) plus LP admissibility (predictor) |
| 7 | Computational mechanics | **[PLANNED]** | PyBullet + SciPy LP (`linprog`/HiGHS). OpenSeesPy is optional. |
| 8 | Bearing capacity and FoS | **[PLANNED]** | λ_max load multiplier on the 1,962 N live load. Shoring-prop buckling is a stretch goal. |
| 9 | Shoring recommendation | **[PLANNED]** | Greedy prop search on Δλ |
| 10 | Rescue pathfinding | **[PLANNED]** | Voxel A* with clearance (EDT) and overhead-risk cost; explicit `NO_FEASIBLE_ROUTE` / `BREACH_REQUIRED` |
| OS | Air-gapped console | **[EXISTS-UNMERGED]** UI + netcheck; sync **[MISSING]** | UI expects `/api/remove`, `/api/structural`, `/api/shoring`, `/api/route` |

### 4.1 Defect CNN: what exists (inspected `origin/ish/frontend:models/defect_cnn/`)

| Aspect | Finding |
|---|---|
| Architecture | 4 stages: Conv3×3 (no bias) → BN → ReLU, with MaxPool after stages 1–3. Channels 16/32/64/128, then GAP → Dropout(0.3) → Linear. 128×128 input. Written from scratch with no pretrained backbone. |
| Parameters | **98,325 trainable for K = 5 classes; 98,454 for K = 6.** Measured on this machine by instantiating the branch's `model.py` and calling its `count_parameters()`. State dict is about 404 kB at fp32. |
| Latency | **Not measured.** torch would not run cleanly here (OpenMP clash). |
| Task | **Multi-label** classification with sigmoid outputs and masked BCE (unknown labels ignored). It does not assume mutually exclusive classes, which matches CODEBRIM's multi-target labelling. |
| Data hygiene | Grouped splits by `structure_id`, training-only normalisation, on-the-fly augmentation, thresholds tuned on validation only, and test evaluation refused without validation thresholds |
| Output | Per-class `DETECTED` / `NOT_DETECTED` / `UNCERTAIN` with uncertain bands. Scores labelled uncalibrated. A synthetic-smoke checkpoint is refused in production. |
| Contract | `SUBSURFACE.visible_defect_evidence` v1.0: `slab_bearing_capacity = NOT_COMPUTABLE`, `strength_reduction_factor = null`, and forbidden keys (`capacity`, `fos`, `probability`, …). This matches the brief's separation of detection from strength. |
| **Gap: classes** | `CANONICAL_CLASSES = (none, crack, spalling, exposed_reinforcement, corrosion, other_unknown)`. **Efflorescence is missing**, but the brief requires it as one of the five classes. |
| **Gap: architecture** | The brief suggests depthwise-separable convolutions. The existing net uses standard 3×3 convolutions. It is already small (98k), so a DS variant is an optional ablation, not a requirement. **[CONFIRM]** |
| **Gap: localization** | Image-level classification, plus max-over-tiles in tiling mode. No bounding-box output. See DATASET_INVENTORY §2.4 for the recommended formulation. |
| **Gap: data** | No CODEBRIM adapter. A download plan exists and awaits approval (`DATASET_PLAN.md`: `CODEBRIM_original_images.zip`, 8.3 GB). Licence is non-commercial (see TECHNICAL_RISKS R-05). |
| Training status | **Never trained on real data.** Only synthetic smoke shapes, which are explicitly marked as not validation. |

---

## 5. How the parts integrate

```
Part A ──detection.json (decision, estimate, cloud, uncertainty)──────────────┐
                                                                              ▼
Images ─► Defect CNN ─► visible_defect_evidence ─► Material assessment ─► Structural model
                                                   (assumptions, sources,     (LP λ_max, PyBullet removal)
                                                    uncertainty; null if          │
                                                    uncalibrated)                 │ per-block risk RED/AMBER/GREEN
Geometry (scan / mesh / parametric scene) ─► scene.json ─► 3-state voxel grid ─► cavities, openings
                                                                  │                   │
                                                                  ▼                   ▼
                                            Shoring search ◄── keystone report    Route planner (entry → Part A target,
                                            (BLUE props, λ before/after)          clearance + risk + unknown cost) → CYAN route
                                                                  │                   │
                                                                  └──── Field Rescue OS (Three.js console, local, LAN sync) ────┘
```

The joins are JSON contracts served over local FastAPI. They are defined in SYSTEM_ARCHITECTURE.md §4.

---

## 6. Conflicts between the new brief and earlier plans

The brief is the newest instruction. Where it conflicts with earlier plans, this blueprint follows the brief unless a team decision is needed.

| # | Topic | Earlier plan | Brief | Recommendation |
|---|---|---|---|---|
| C1 | CNN priority | Defects last and cuttable (v3 §17 cut item 3) | **Priority 0** | Follow the brief. The remaining work is mostly **data** (download, adapter, train), and it is long-lead, so start it first and run training in the background. |
| C2 | CNN classes | Roboflow mirror with 4 classes (corrosion merged with rebar) in v3 §8; 5 + none + other in code | 5 classes: crack, spalling, exposed rebar, efflorescence, corrosion stain | Use the **original Zenodo CODEBRIM**. Add `efflorescence`. Keep exposed rebar and corrosion stain separate. Keep `none` as a derived background label. |
| C3 | CNN model | YOLOv8n fine-tune (v3 §8, SHUB.md §8) | Custom lightweight CNN, not a wrapped large model | Keep the existing custom CNN. Drop YOLO (it also avoids a heavy ultralytics dependency). |
| C4 | Defect → strength | Fixed factor table (SNEH.md §3.4) | Do not invent degradation percentages | Replace with a **material-assessment interface**: factors are `null` / `NOT_COMPUTABLE` by default and only set from a cited source or user input, with a parametric sensitivity sweep. **[CONFIRM]** |
| C5 | Scene generation | Random pancaked drop (SNEH.md §2) | Parametric V-shape first, extensible to pancake / lean-to / cantilever / irregular | A generator registry with one module per collapse type, stored parameters and seed, then a PyBullet settle |
| C6 | Free space | Free vs occupied | Occupied / observed-empty / **unknown** | A 3-state grid, with synthetic "observation" by ray-casting from virtual scan positions |
| C7 | Frontend stack | Vite + plain Three.js (locked) | React / TS / R3F / Tailwind listed as candidates; "do not rewrite the frontend" | **Keep the existing plain Three.js UI.** A rewrite would destroy roughly 14k lines of working, tested UI. |
| C8 | Pathfinding | A*; RRT* cut | A* and RRT* | Voxel A* first. RRT* only if a continuous-space need appears. |
| C9 | OpenSeesPy | Optional, cut item 2 | Listed | Optional cross-check of prop members only. Not on the critical path. |
| C10 | Open3D | Point-cloud import later | Recommended | Defer. trimesh covers PLY/OBJ/STL/GLB/GLTF. Add Open3D only for real point clouds (PCD, DBSCAN). |

---

## 7. Engineering interpretations that need confirmation

### 7.1 "V-shaped collapse" [CONFIRM]
In the usual USAR collapse taxonomy (pancake, lean-to, V-shape, A-frame, cantilever), a **V-shape** forms when a floor slab fails near mid-span and both halves drop toward the middle, while their outer ends stay supported by the walls. The **potentially survivable voids are usually the triangular spaces under each raised slab end, next to the walls**, not at the bottom of the V where the slabs converge. An **A-frame** (inverted V) is the case with a central void.

The brief asks about the "location of the lowest region" and the cavity, which could mean either. The generator should therefore produce both the V and the inverted (A-frame) configuration from one parametric family. The void extractor must find cavities from geometry wherever they are, never at a hard-coded location.

### 7.2 Keystone criterion
The brief: "a block is a keystone if its removal triggers more than 5 cm of collapse displacement." The measurement still needs a definition. SYSTEM_ARCHITECTURE §6.6 proposes one: maximum corner displacement of any remaining block, relative to a **no-removal control run** of the same duration and seed, after a fixed post-removal time. **[CONFIRM]** the duration (proposed 3 s) and the AMBER band (proposed ±1 cm).

### 7.3 Factor of Safety convention [CONFIRM]
The plans define FoS = λ_max: the largest multiplier on the 1,962 N rescuer load that a statically admissible force distribution can carry, with dead load held at 1.0 (lower-bound limit analysis, rigid blocks, Coulomb friction, compressive contact capacity). This is a **live-load factor for a rigid-block collapse mechanism**, not a code-compliant structural FoS. It must be reported with that name, its failure mode and its assumptions. SYSTEM_ARCHITECTURE §6.8 adds a second, separately reported mode (prop buckling and crushing) and a proportional dead+live factor for context.

---

## 8. Open questions for the team

1. Merge PR #1 now, or base Part B on `ish/frontend`?
2. Who owns Part A, and is it in scope for this phase?
3. Approve the CODEBRIM download (8.3 GB) and confirm the project's use is non-commercial research or education, as the licence requires?
4. Which laptop is the demo machine? It needs Python 3.11 or 3.12 venv, Node, and enough CPU for training.
5. Accept the V/A-frame interpretation (§7.1) and the keystone measurement definition (§7.2)?
6. Accept replacing the fixed defect-strength table with the assumption interface (C4)?
7. What time budget remains before the freeze? The v3 plan says 07:30 on 19 Dec. DEVELOPMENT_ROADMAP marks a cut line.
