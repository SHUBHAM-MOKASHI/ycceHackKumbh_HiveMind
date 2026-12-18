# SUB-SURFACE Part B: remaining-implementation audit and module plan

**Audit time:** 18 Dec, 23:55 IST · **Branch:** `part-b-blueprint` (now contains `ui/`, `server/`, `models/` from PR #1, which is already merged into `main`, plus `part_b/` and the CODEBRIM work).
This supersedes the schedule in `REMAINING_WORK_PLAN.md`; that file's findings still apply.

## 1. Baseline (measured at audit time)

| Suite | Result |
|---|---|
| CNN (`models/defect_cnn/tests`) | 97 / 97 pass |
| Part B (`part_b/tests`, venv) | 32 run, 7 skipped (pybullet is only in the conda env); 21 / 21 pass in the conda env |
| Server (`server/tests`, pytest) | 9 / 9 pass after fixing one stale test (it used a `build_model` API and checkpoint layout that no longer exist) |
| UI (`ui/`, node --test) | 50 / 50 pass; `vite build` succeeds |

**Environment added:** FastAPI, uvicorn, httpx, pytest, python-multipart and opencv-python-headless in `D:\venvs\subsurface`; portable Node 26.15.1 LTS in `D:\tools` (SHA-256 verified). PyBullet stays in the conda env `D:\venvs\subsurface-phys`.

## 2. Status against the acceptance checklist

| Item | Status | Notes |
|---|---|---|
| CODEBRIM grouping validated | PARTIAL | Code and tests done; threshold calibration running |
| Leakage-free splits | PARTIAL | `grouped_split` uses `structure_id`; groups pending |
| CNN trained / evaluated / local inference | NOT STARTED / NOT STARTED / CODE EXISTS | Inference + `/api/defects` exist and refuse missing or synthetic checkpoints |
| Synthetic scene generation | DONE | V / A-frame; pancake, lean-to, irregular not started |
| Judges' scene import | NOT STARTED | |
| Block candidates, stable IDs, contact graph | DONE for generated scenes | Contact graph from settle |
| Void extraction, entry holes | DONE (depth not computed) | IoU median 0.989 on 24 valid synthetic scenes |
| Baseline sim / removal / displacement | Baseline DONE; removal NOT STARTED | |
| Keystone labels + F1 | NOT STARTED | |
| Rescuer load case, FoS | NOT STARTED | |
| Shoring candidates + comparison | NOT STARTED | |
| Routing | NOT STARTED | |
| Backend APIs | Health / netcheck / defects DONE; Part B routes return 501 | |
| Frontend | UI shell DONE with removal / structural / shoring / route panels; runs on 5 handmade demo blocks | Needs real scenes and real endpoints |
| Offline proof, E2E test, EVAL report | NOT STARTED | |
| Part A | NOT STARTED, no owner | Contract only (module M11) |

## 3. Key design decisions

1. **Two processes for physics.** PyBullet has no Windows wheel on PyPI; it runs in the conda env. The server (venv: torch, SciPy, FastAPI) calls `python -m part_b.physics.worker` from the conda env as a subprocess with a JSON job file and a timeout. No torch in the conda env (the OpenMP clash seen with Anaconda is avoided).
2. **Reuse the UI contracts.** `ui/src/removal.js`, `structural.js` and `routing.js` already define the response shapes for `/api/remove`, `/api/structural`, `/api/shoring` and `/api/route`. The backend returns those shapes, so the existing panels work. New endpoints are added for scenes and voids.
3. **Structural layers.** Layer 1 geometric checks and layer 2 rigid-body simulation are implemented. Layer 3 is a lower-bound limit-analysis LP (rigid blocks, compression-only contacts, linearised friction cone, SciPy HiGHS) giving a load multiplier λ. **OpenSeesPy FEM is marked UNAVAILABLE**: arbitrary rubble blocks have no valid beam / truss / frame idealisation here, and no sourced material properties exist.
4. **FoS per failure mode, never mixed.** Rigid-block equilibrium under the 1,962 N load (sliding and tipping combined in the LP) gives FoS = λ. Concrete bearing / crushing and prop buckling need sourced material data; without it they are `NOT_ASSESSABLE`. Governing FoS = minimum over the *assessed* modes; the result lists which modes were not assessable. TARGET_MET / TARGET_NOT_MET / NOT_ASSESSABLE.
5. **Keystone F1.** Reference labels come from removal simulation (> 5 cm, SIMULATION-DERIVED). The predictor is the LP (block removal → equilibrium infeasible or λ < 1). F1 is computed only where both exist.

## 4. Modules, in build order

| Module | Content | Tests | Checkpoint |
|---|---|---|---|
| **M1** CODEBRIM grouping | Calibrate the threshold on random pairs, measure shortlist recall, visual check, `groups.csv`, rebuild the manifest | Grouping tests (done); group-level split check | 1 |
| **M2** CNN | Time one epoch, then train in the background (CPU threads limited so other work continues); evaluation on val → test; `/api/defects` uses the checkpoint; model-info and evaluation endpoints | Existing suite + checkpoint-loading test | 1 |
| **M3** Scene store + import | `part_b/io/read_scene.py`: block JSON, OBJ / PLY / STL / GLB (trimesh: components → oriented boxes), point cloud (voxel components → boxes); stable IDs; scene store on disk (`data/scenes/<id>/`) | Valid / invalid files, round trip on generated scenes, ID stability | 2 |
| **M4** Physics worker + removal | `physics/worker.py` (settle, remove); `physics/removal.py`: settled state, remove block, step T s, subtract a control run's drift; frames (<= 120); per-block displacement | Free block ≈ 0, supporting block > 5 cm, reproducibility, unstable baseline flagged | 3 |
| **M5** Keystones | RED > 5 cm, GREEN <= 5 cm, AMBER for TIMEOUT / LEFT_BOUNDS / unstable baseline / approximate contacts; results table with test parameters | Exactly 5 cm, above, below, missing, invalid | 4 |
| **M6** Structural + load cases + FoS | Layer 1 checks (support polygon, centre of mass, overhang); LP λ; load cases (1,962 N, patch, position, direction); FoS per mode; material-status table | Load conversion, hand-checked block, sliding / tipping cases, unknown material → NOT_ASSESSABLE | 5 |
| **M7** Shoring | Candidates under RED / unsupported blocks (vertical props from floor to slab underside); LP and PyBullet re-run with the prop; before / after comparison; ranking | Candidate geometry, comparison, insufficient capacity | 6 |
| **M8** Voids completion | Opening depth, connected accessible region, API output | Existing + depth tests | 7 |
| **M9** Routing | 3D A* on the conservative clearance field (unknown blocked by default), cost = distance + clearance + risk + uncertainty, path re-check, alternatives | Valid, blocked, no path, clearance, unknown, start = end, alternatives | 8 |
| **M10** Backend APIs | Scenes (generate, import, list, get), voids, remove, structural, shoring, route, system status; Pydantic; jobs run off the event loop; results persisted | Valid / invalid / missing scene / worker failure | 9 |
| **M11** Part A contract | `destination.json` schema; manual and synthetic destinations clearly labelled | Schema tests | 8 |
| **M12** Frontend | Load or generate or import a scene from the backend; block inspector with contacts and removal result; RED / AMBER / GREEN / BLUE / CYAN overlays; void, opening and unknown layers; controls wired | Node tests for new normalizers + build + manual run | 9 |
| **M13** End-to-end + offline | Scripted V-scene flow through every stage, marked PARTIAL where a stage is blocked; run with networking off | E2E script | 10 |
| **M14** Evaluation report + docs | `EVAL_REPORT.md` built from run artefacts; docs listed in the brief | n/a | 10 |

## 5. Time and CPU management

- The image matcher uses 11 cores until about 00:15. CNN training starts only after it finishes. During training, torch is limited to about 6 threads so physics tests and development keep running.
- About 7.5 hours remain to the 07:30 freeze. **Order if time runs short:** M4 → M5 → M6 → M10 → M12 (the stage test) before M7 → M9 → M3. Pancake, lean-to and irregular generators, RRT*, and LAN sync are deferred.
- Everything is committed and pushed to `part-b-blueprint` after each module; nothing is merged into `main`.
