# SUB-SURFACE: Implementation plan for all remaining work

**Status as of 18 Dec, 23:30 IST.** This plan updates `DEVELOPMENT_ROADMAP.md` with what has been built and verified since, and with what those results changed. It follows the priorities and hard gates of `IMPLEMENTATION_PLAN_v3.md` (freeze **07:30, 19 Dec**). It does not replace that document.

Effort figures are **estimates** for one developer working with Claude, not measurements. Every item is done only when it has (a) a runnable command or endpoint, (b) tests with known answers, and (c) a stored output with provenance.

Status markers: **DONE** (built, tested, pushed) · **RUNNING** · **TODO** · **BLOCKED** (waiting for a decision or another item) · **DEFER** (below the cut line).

---

## 1. Where things stand

| Area | Status | Evidence |
|---|---|---|
| Part B docs (understanding, architecture, datasets, roadmap, risks) | DONE | `part-b-blueprint` |
| CODEBRIM download and inspection | DONE | 1,052 / 1,052 images CRC-verified; `models/defect_cnn/CODEBRIM_INSPECTION.md` |
| CODEBRIM adapter and crop manifest | DONE | 5,222 crops from 1,018 images, in `D:\datasets\codebrim`; 92 / 92 CNN tests pass; `codebrim-ingestion` |
| Same-surface grouping for leakage-safe splits | RUNNING | ORB + RANSAC pair verification over about 96,000 pairs |
| CNN training and evaluation | TODO | No checkpoint exists. Waiting for the grouping and for approval. |
| V-shape / A-frame scene generator | DONE | 14 tests; 40-scene sweep, 0 rejections; `part-b-scenes` |
| PyBullet settle and contact graph | DONE | 7 tests, conda env `D:\venvs\subsurface-phys`; 24 / 40 sweep scenes stable |
| 3-state voids and entry openings | DONE | 11 tests; IoU median 0.989 vs analytic truth (simulated scenes only) |
| Block removal, keystones, FoS, shoring, routing | TODO | Not started |
| Judge-input loading (mesh / point cloud / block JSON) | TODO | Not started. v3 §9 makes it mandatory. |
| API endpoints for Part B | TODO | `server/` exists on PR #1; Part B routes return 501 |
| UI wiring | TODO | UI exists on PR #1; needs Node, which is not installed |
| **Part A (signal localization)** | **BLOCKED: no code, no owner confirmed** | Carries 25 points and two hard gates |

### What changed since the roadmap

1. **Two Python environments.** PyBullet only exists as a conda-forge build here, and that env has no SciPy, FastAPI or torch. Putting torch into the conda env risks the OpenMP clash seen in Anaconda. Plan: run physics in a **worker subprocess** (conda env) and keep the server and CNN in the venv (§3, item E.2).
2. **Image numbers in CODEBRIM are not shot order.** Per-image and block grouping both leak same-surface views. Feature-matching groups are being built (§4, item C.1).
3. **40 % of sampled scenes collapse on settle.** Every scene where a slab tip hangs (16 of 40) moves by metres. Settled scenes are now the scenes of record; analytic truth is used only where settling left it valid.
4. **Cavity definition mismatch.** Space under a slab overhanging past its wall is counted as cavity by the extractor but not by the generator's analytic truth. Reported separately; needs a decision (§9, D5).
5. **Line contacts.** Slab edges on floors and wall tops are line contacts. Their bearing area uses an **assumed** 5 cm width. Capacity results (P4/P5) depend on that assumption and need a sensitivity check.

---

## 2. Critical path to the stage test

The live stage test is: process two blind sensor files offline (Part A), plus a **live removal of a RED keystone slab** and a **200 kg rescuer-load check with FoS >= 2.0 after shoring** (Part B).

```
settled scene (DONE) ─┬─> B.1 removal test ──> B.2 /api/remove ─────────────┐
                      ├─> B.3 LP admissibility ─> B.4 keystone RAG ─────────┤
                      │                        └─> B.5 FoS (200 kg) ─> B.6 shoring
                      ├─> A.1 judge scene loading                           ├─> E.3 UI wiring ─> F.1 rehearsal
voids (DONE) ─────────┴─> D.1 routing ──────────────────────────────────────┘
Part A (BLOCKED) ──────────────────────────────────────────────────────────> E.3
CNN: C.1 groups ─> C.2 training (background) ─> C.3 evaluation ─> E.3
```

The Part B items on the critical path are **B.1 → B.3 → B.5 → B.6 → E.3**. CNN training runs in the background in parallel.

---

## 3. Workstream E: environment and integration (do first)

| # | Task | Effort | Done when |
|---|---|---|---|
| E.1 | **Decide PR #1** and create `part-b-integration` from `origin/ish/frontend`, merging `part-b-scenes`, `codebrim-ingestion` and the docs | 20 min | One branch has `ui/`, `server/`, `models/`, `part_b/`, `docs/`; all Python suites pass on it |
| E.2 | Physics worker: `part_b/physics/worker.py` takes JSON jobs (`settle`, `remove`) on stdin and runs under the conda env; the server calls it by subprocess with a timeout | 1 h | Server tests call settle and remove through the worker on a fixture scene |
| E.2b | Install SciPy into the conda env (`conda install -c conda-forge scipy`), so voids can also run next to physics | 10 min | `test_voids` passes in both envs |
| E.3 | Install FastAPI, uvicorn and httpx into the venv; run the existing 9 server tests as a baseline | 15 min | Pass / fail counts recorded |
| E.4 | Install Node LTS; run `npm ci && npm test && npm run build` in `ui/` | 20 min + download | Baseline counts recorded |
| E.5 | `schemas/` (scene, settled scene, voids, structural, route) + `core/provenance.py`; validate every module output | 1 h | Schema tests pass on all fixture outputs |

---

## 4. Workstream C: defect CNN (Priority 0)

| # | Task | Effort | Done when |
|---|---|---|---|
| C.1 | **Same-surface grouping** (RUNNING). `models/defect_cnn/codebrim_groups.py`: ORB features → shortlist → ratio test → RANSAC homography. The inlier threshold is calibrated on random pairs. Groups come from union-find and are written to `groups.csv`. `codebrim_manifest --groups` sets `structure_id`. | 1–1.5 h | Shortlist recall measured on 60 brute-force images; groups checked by eye; tests with synthetic warped and unrelated images |
| C.2 | Timed 1-epoch CPU run, then full training in the background (`--resolution 128 --epochs 30 --device cpu`) | 20 min active + hours unattended | `best.pt`, `train_summary.json` with `test_images_loaded_during_training = 0` |
| C.3 | Validation threshold tuning, then **one** test evaluation | 30 min | Per-class P / R / F1 / AP from run artefacts only |
| C.4 | Measure size and CPU latency; wire `/api/defects` to the checkpoint | 30 min | Real predictions in the UI defect panel, labelled "bridge-inspection domain" |
| C.5 | Defect → block link: user-assigned defect evidence per block (`defect_evidence`), feeding a capacity reduction **only from a sourced factor table** | 1 h | Without a sourced factor, capacity shows a range or NOT_COMPUTABLE |

**Honest limits to state:** no rubble images exist; scores are on bridge-inspection crops grouped by surface. The `none` class (49 crops) may be excluded for too few examples.

---

## 5. Workstream B: structure (Priorities 3–5, 30 points, two hard gates)

| # | Task | Effort | Done when |
|---|---|---|---|
| B.1 | **Removal test**, `part_b/physics/removal.py`: from the settled state, remove one block and step for T s. Also run a **control** with no removal for the same steps. Displacement = max corner displacement minus control drift. Keystone if > 5 cm (the brief's gate). Record frames (<= 120) for the UI. | 2 h | Two-block stack: removing the bottom block moves the top block > 5 cm; removing a free ground block moves the others ≈ 0; deterministic labels on rerun |
| B.2 | `POST /api/remove {scene_id, block_id}` → frames + displacement per block + label | 1 h | Under 3 s per call on a demo scene (or cached at startup) |
| B.3 | **LP admissibility** (`part_b/capacity/lp.py`, SciPy HiGHS): contact forces at polygon vertices, compression only, linearised friction cone (mu ASSUMPTION), equilibrium of every free block. Lower-bound limit analysis per v3 §5. | 2.5 h | SNEH §3.6 tests 1–5; block on ground feasible; overhanging stack infeasible; result changes as expected with mu |
| B.4 | Keystone RED / AMBER / GREEN: RED if removal (B.1) exceeds 5 cm, AMBER if the LP after removal is feasible but tight, GREEN otherwise. Every colour carries a reason string. Agreement of the LP predictor (B.3) with removal (B.1) is reported as F1 on held-out seeds and tagged SIMULATION-DERIVED. | 1.5 h | `/api/structural` returns labels and reasons; F1 computed from runs, not stated |
| B.5 | **FoS under the 200 kg rescuer** (1,962 N on a patch at a chosen standing point): λ_max from the LP with the load as the proportional part; FoS = λ_max | 1.5 h | Single-block hand check matches; MET / NOT MET against 2.0 shown honestly |
| B.6 | **Greedy shoring:** place props (sourced member data or a stated ASSUMPTION) at the contact that raises λ most; recompute after every prop; re-run removal with props | 2 h | Reports MET or NOT MET with the props used; never forces MET |
| B.7 | Sensitivity of B.3–B.6 to the assumed line-contact width (2–10 cm) and mu (0.5–0.8) | 45 min | Table in EVAL_REPORT; labels that flip are flagged |
| B.8 | Material strengths: concrete crushing only from a sourced value; otherwise rigid-only result plus a stated limitation | 30 min | No unsourced strength number appears anywhere |

---

## 6. Workstream A: judge inputs and Part B geometry (Priority 1)

| # | Task | Effort | Done when |
|---|---|---|---|
| A.1 | `io/read_scene.py`: block-list JSON (direct), OBJ / PLY / STL / GLB meshes (trimesh, connected components → oriented boxes), PCD / PLY point clouds (voxel → components → boxes). Fail loudly with expected vs found. | 2.5 h | Round trip export → import on generated scenes, with pose and size error reported; malformed-file tests give readable errors |
| A.2 | Loaded scenes go through settle (E.2) and voids like generated ones; no analytic truth, so evaluation is NOT_COMPUTABLE | 30 min | End-to-end run on one imported mesh |
| A.3 | `/api/scene/generate`, `/api/scene/upload`, `/api/scene/{id}` | 1 h | UI renders a generated and an uploaded scene |
| A.4 | Extra collapse types (pancake, lean-to) | 2 h | DEFER |

---

## 7. Workstream D: voids and routing (Priority 2 and 6, 20 points)

| # | Task | Effort | Done when |
|---|---|---|---|
| D.0 | Voids follow-ups: decide the overhang definition (D5); base the leak warning only on blocks that bound a cavity; optional minimum-radius filter for sliver cavities | 45 min | Warnings no longer fire for small debris only |
| D.1 | Routing (`part_b/routing/`): C-space from the conservative clearance field (radius >= rescuer radius); cost = length + overhead-risk penalty from B.4 labels; 26-connected A*; path re-checked by resampling | 2.5 h | Blocked corridor gives `NO_FEASIBLE_ROUTE`; sealed cavity gives `BREACH_REQUIRED`; zero collisions on resampling |
| D.2 | Target: from the Part A cloud if available, otherwise a clearly labelled fixture target | 30 min | Works on fixture `detection.json` |
| D.3 | `/api/voids`, `/api/route` + UI layers (cavities, openings, unknown, path) | 1.5 h | Visual check and contract tests |
| D.4 | Opening depth (passage length to the cavity) from the route | 30 min | DEFER unless routing is done early |
| D.5 | Risk-aware vs shortest route benchmark on held-out seeds | 1 h | DEFER |

---

## 8. Workstream F: integration, offline proof, evaluation

| # | Task | Effort | Done when |
|---|---|---|---|
| F.1 | End-to-end demo on one machine in Airplane Mode: generate or load → settle → voids → keystones → remove RED slab → 200 kg FoS → shoring → route | 1.5 h | Recorded run with `netcheck` isolated |
| F.2 | `EVAL_REPORT.md` generator: every number traced to a run artefact and provenance tag | 1.5 h | `make eval` (or a Python command) rebuilds it |
| F.3 | LAN sync (Yjs over local WebRTC) | 3–4 h | DEFER |
| F.4 | Rehearsal against malformed judge files and the decoy case | 1 h | Readable errors; no silent fallback |

---

## 9. Decisions needed from you

| # | Decision | Blocks | Recommendation |
|---|---|---|---|
| D1 | Merge PR #1, or base everything on `ish/frontend` without merging | E.1 and everything after | Create `part-b-integration` from `ish/frontend` now; merge to `main` after review |
| D2 | **Who owns Part A?** No code exists for it anywhere | 25 points, two hard gates | Assign an owner now; Part B cannot cover it in the remaining time |
| D3 | Approve CNN training after the grouping is checked | C.2 | Yes. It runs unattended. |
| D4 | V / A-frame interpretation (void beside walls; A-frame central) | Wording only | Keep as implemented |
| D5 | Does the covered space under an overhanging slab count as cavity? | D.0, volume numbers | Yes (it is covered and empty); change the generator truth to match and say so |
| D6 | Replace the SNEH.md defect-factor table with sourced values, or show capacity ranges | C.5, B.8 | Ranges until a sourced table exists |
| D7 | Is the 07:30 freeze still the deadline? | Cut line | Plan below assumes yes |

---

## 10. Schedule to the 07:30 freeze (if D7 holds)

About 8 hours remain. The full list above is about 35–40 hours of estimated work, so **it does not fit**. Suggested order for Part B with Claude:

| Time | Work | Background |
|---|---|---|
| 23:30–00:15 | E.1 integration branch, E.2b, E.3 | C.1 grouping finishes |
| 00:15–01:00 | C.1 check groups → start C.2 training | C.2 training runs |
| 01:00–03:00 | B.1 removal test + B.2 endpoint | training |
| 03:00–05:00 | B.3 LP + B.5 FoS (200 kg) | training |
| 05:00–06:00 | B.6 greedy shoring + B.4 labels | C.3 evaluation |
| 06:00–07:00 | E.2 worker + wiring to UI (needs E.4 Node) + F.1 offline run | |
| 07:00–07:30 | Freeze: EVAL numbers from artefacts only; tag and push | |

**Cut first, in this order:** F.3 sync · D.5 · A.4 · D.4 · B.7 at full range (run 2 values) · D.1 routing reduced to a straight-line clearance check with `NO_FEASIBLE_ROUTE` · A.1 limited to block-list JSON and OBJ.

**Never cut:** live removal of a RED slab on a real settled scene · honest MET / NOT MET for FoS >= 2.0 after shoring · offline proof · no fabricated numbers.

---

## 11. Risks that affect this plan

| Risk | Effect | Mitigation |
|---|---|---|
| Part A unowned | Up to 25 points and two hard gates lost | Decision D2 now |
| Physics in a separate conda env | Server cannot import PyBullet directly | Worker subprocess (E.2); precompute demo scenes |
| CPU-only training | Training may not finish before the freeze | Time one epoch first; use `--time-budget-min`; report the epochs actually run |
| Assumed contact width and friction | Keystone and FoS labels can flip | B.7 sensitivity; flagged labels |
| No sourced material strengths | Crushing checks impossible | Rigid-only result with a stated limitation (B.8) |
| Node not installed | UI cannot be built or tested | E.4 early; the prebuilt UI on PR #1 is the fallback, if it exists |
| Many scenes collapse on settle | Fewer valid scenes for evaluation | Report N actually used; optionally constrain the sampler to stable tips |
