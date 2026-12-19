# SUB-SURFACE: Project Overview

**Offline rescue decision support for collapsed buildings.** HackKumbh, SDG 3 (Good Health and Well-being).
Branch `part-b-blueprint`, December 2026.

SUB-SURFACE helps a rescue team answer three questions at a collapse site, on a laptop, with no internet:

1. **Is someone alive under the rubble, and where?** (Part A: life detection)
2. **Which pieces of rubble are holding everything up?** (Part B: structural analysis, keystones, shoring)
3. **How do we get to them safely?** (Part B: voids, entry openings, clearance-checked routes)

It is a **decision-support prototype**. Every output is labelled with where it came from, and an
engineer must review it before anyone acts on it. It never claims a result is validated or "safe".

---

## 1. What we built (feature list)

### Collapse scenario walkthrough (the headline demo)
Upload a photo of a collapsed building and pick the collapse pattern it shows. One click then runs
the whole pipeline in about 10 seconds, with a step-by-step progress list and a plain-language explanation
built from the real results:

1. **Photo check:** the defect CNN looks for concrete damage in the photo.
2. **3D model:** builds a 3D rubble model of that pattern and settles it under gravity (PyBullet).
3. **Keystones:** removes each block in simulation; blocks that bring others down turn RED.
4. **Cavities and openings:** finds the empty spaces and which openings a rescuer fits through.
5. **Safe route:** plans a route from the best opening into the cavity and shows it in 3D.

A single photo has no depth, so the photo is **not** turned into 3D. The 3D scene is a stand-in model of
the chosen pattern, and the UI says so.

### Part A: life detection (tapping and knocking survivors)
* Reads recordings from 4 or more vibration/acoustic sensors (WAV, CSV, NPY, NPZ) and the sensor positions (JSON/CSV).
* Measures arrival-time differences between sensors (GCC-PHAT), then works out the source position in 3D (multilateration).
* Rules R1–R5 reject false alarms: bad fit, inconsistent timings, unstable position, machine hum and tones, solvers that disagree.
* Result: `SURVIVOR_CANDIDATE` with an estimated position, `DECOY_REJECTED` with the reason, or `NOT_COMPUTABLE`.
* Test result: a synthetic tap was located **1.2 cm** from its true spot, and 40 of 40 synthetic noise/hum decoys were rejected.

### Part B: structural intelligence
| Feature | What it does |
|---|---|
| **Scene generator** | Builds V-shape and A-frame (lean-to) collapse scenes from a seed, settled in PyBullet |
| **Scene import** | Loads real geometry: JSON blocks, OBJ, STL, PLY, XYZ/CSV point clouds; splits it into blocks and rejects bad files with clear messages |
| **Keystone analysis** | Removes every block in simulation; RED = keystone, GREEN = stayed under 5 cm, AMBER = inconclusive. An equilibrium LP gives a fast prediction as well |
| **Block removal** | Click any block in 3D, simulate removing it, and replay the motion |
| **Void extraction** | Turns the scene into 10 cm voxels to find cavities, their volume and entry openings |
| **Opening check** | Each opening is PASSABLE / UNCERTAIN / TOO_NARROW for a 0.3 m rescuer, with crawl depth and the share of the cavity a rescuer can reach |
| **Structural analysis** | Checks whether a rescuer's load (e.g. 200 kg) can cause sliding or tipping (LP). Gives a factor of safety only when real material data is given; otherwise **NOT ASSESSABLE** |
| **Shoring simulation** | Proposes props (including pairs that hold two slabs), re-runs the removal simulation, and shows before and after (e.g. a keystone removal drops from 3.43 m to 0.003 m) |
| **Rescue route planner** | A* through open, supported space with clearance ≥ the rescuer radius; avoids keystones and unseen space; re-checks collisions every 5 cm; gives alternatives. Every route is labelled `CANDIDATE_RESCUE_ROUTE` |

### Defect CNN (concrete damage)
* A small CNN (98 k parameters, 0.4 MB) trained on CODEBRIM bridge-defect images.
* Detects crack, spalling, efflorescence, exposed reinforcement and corrosion, and outputs UNCERTAIN when unsure.
* Runs in about 2 ms per image on a CPU.

### Operations console (web UI)
* Eight sections: Mission Overview, Life Detection, Site Mapping, Structural Analysis, Rescue Route Planner,
  Shoring Simulation, Evaluation Lab, Reports & Settings.
* **3D view (three.js):**
  * colour-coded risk blocks and a risk legend
  * cavity labels, and opening rings coloured by status
  * the route as a glowing tube with arrows and a clearance sleeve, visible through the rubble
  * ENTRY and TARGET labels; the camera turns to show the route
* Health badge, network status and provenance tags on every result (LIVE, SIMULATION-DERIVED, SYNTHETIC, IMPORTED, ASSUMPTION).
* **Squad Sync (LAN only):** shares removal playback between devices on a private network (Yjs, no internet).
* Evaluation Lab, with exports of evaluation runs.

### Offline by design
* Backend (FastAPI) and UI run on `127.0.0.1`; the backend serves the UI.
* The CNN, physics and routing all run locally.
* A static audit (`tools/no_external_urls.py`) checks that no internet address is built into the app.

---

## 2. How it fits together

```
Browser UI (Vite + three.js)  ──HTTP──►  FastAPI backend (server/)
                                          ├── part_a/   life detection (TDOA, locate, decoy rules)
                                          ├── part_b/
                                          │    ├── scenes/    generator + importer
                                          │    ├── physics/   PyBullet settle + removal (separate conda env)
                                          │    ├── capacity/  equilibrium LP, FoS modes, shoring
                                          │    ├── voids/     cavities, openings, accessibility
                                          │    └── routing/   A* with clearance + validation
                                          └── models/defect_cnn/  CNN training + inference
```

| API | Purpose |
|---|---|
| `GET /api/health`, `/api/netcheck` | readiness and offline status |
| `POST /api/detect` | Part A life detection |
| `POST /api/defects` | defect CNN on an image |
| `POST /api/scenes/generate`, `/api/scenes/import` | create a scene |
| `POST /api/scenes/{id}/keystones`, `/extract-voids` | keystones, cavities and openings |
| `POST /api/remove` | simulate removing one block |
| `POST /api/structural`, `/api/shoring` | rescuer-load check, shoring props |
| `POST /api/route` | candidate rescue route |

---

## 3. Measured results (all from this repo, CPU only; see `EVAL_REPORT.md`)

| Area | Result | What it is measured against |
|---|---|---|
| Defect CNN | macro F1 **0.56** on the test set (crack F1 0.76) | CODEBRIM test split, grouped so near-duplicate images can't leak |
| Keystone prediction (LP) | 59 / 59 keystones found, 0 false alarms (280 blocks) | PyBullet removal simulation |
| Void extraction | volume error −1.5 % to −3.3 % | analytic cavity shape |
| Routing | 346 of 361 routes found (95.8 %), **0 collisions**, clearance never below 0.3 m, median 0.09 s | synthetic targets in 40 settled scenes |
| Shoring | 10 of 11 tested keystones held by props in simulation | removal simulation |
| Life detection | 1.2 cm error on a clean synthetic tap; 40 / 40 synthetic decoys rejected | synthetic direct-path signals |

These are simulation or synthetic results, **not field validation**.

---

## 4. Testing

| Suite | Result |
|---|---|
| UI unit tests (`npm test`) | 66 pass |
| Server API | 17 pass |
| Part A | 6 pass |
| Part B (backend and physics env) | all pass |
| Defect CNN | 98 pass |
| Offline URL audit | pass |
| Browser end-to-end (headless Edge) | main flow, import flow, photo walkthrough: no page errors |
| **Test-case pack** (`test_inputs/`, 34 cases) | all give the expected results; see `docs/TEST_CASES_REPORT.pdf` |

Run every test case against the live backend: `D:\venvs\subsurface\Scripts\python.exe test_inputs\run_all.py`

---

## 5. How to run

```
cd D:\hive
D:\venvs\subsurface\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8765
```
Open http://127.0.0.1:8765/. The physics env (`D:\venvs\subsurface-phys`) must be installed for the
settle, removal and shoring steps. The step-by-step demo script is in `docs/DEMO_RUNBOOK.md`.

---

## 6. Honest limitations

* No 3D reconstruction from a single photo; the 3D scene is a model of the chosen collapse pattern.
* The CNN was trained on close-up concrete images, so on whole-building photos its result is indicative only.
* Route targets are synthetic points; no survivor position is attached to a route yet.
* There is no factor of safety without sourced material strength (shown as NOT ASSESSABLE, never invented).
* Part A thresholds are provisional; tested only on idealised synthetic signals, not real rubble.
* LAN sync has not been tested on two physical devices, and the app has not been run with the network adapter switched off.
* Simulations are not validated against physical experiments. **GREEN does not mean safe.**

## 7. What comes next
* Real multi-view or LiDAR scans in place of pattern stand-ins (the importer is ready for them).
* Field recordings to calibrate the Part A rules.
* Material testing data to turn on the factor-of-safety check.
* A link from detected survivor positions straight into route targets.
* Field trials with rescue teams.

---

## Key documents
`EVAL_REPORT.md` (measured results) · `docs/TEST_CASES_REPORT.pdf` (test cases) · `docs/DEMO_RUNBOOK.md` (demo script) ·
`docs/SYSTEM_ARCHITECTURE.md` · `docs/VALIDATION_AND_LIMITATIONS.md` · `docs/SCENE_IMPORT.md` · `test_inputs/README.md`
