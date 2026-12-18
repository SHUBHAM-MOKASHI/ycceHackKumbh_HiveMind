# SUB-SURFACE: Repository Audit Report

**Audit time:** 18 Dec 2026, 13:20 IST
**Branch audited:** `claude/beautiful-ptolemy-hfaqor` at `25e4fe5` (identical to `origin/main`)
**Mode:** read-only. No source modified, nothing installed, nothing committed.

---

## 1. Repository snapshot (evidence)

```
$ git log --stat
25e4fe5  SHUBHAM-MOKASHI  18 Dec 12:31 IST  Add files via upload
         SUBSURFACE_IMPLEMENTATION_PLAN (1).md | 809 +
165200b  Snehal Madhure   18 Dec 11:39 IST  Add project README
         PLAN.md   | 200 +
         README.md |   5 +

$ git status            -> clean
$ git diff HEAD origin/main --stat   -> (empty, branch == main)
```

| File | Lines | Content |
|---|---:|---|
| `README.md` | 5 | Title, one-line description, link to `docs/PLAN.md` |
| `PLAN.md` | 200 | "Revised Plan (PS-aligned, live-metrics only)": provenance tags, gap analysis, 4-person schedule |
| `SUBSURFACE_IMPLEMENTATION_PLAN (1).md` | 809 | v3 implementation plan: 3-person, LP mechanics, schedule, acceptance gates |

**Not in the repo:** `CLAUDE.md`, the participant handbook, any source code, schemas, tests,
dependency manifests (`requirements*.txt`, `package.json`), `Makefile`, `THIRD_PARTY.md`,
`EVAL_REPORT.md`, datasets, seeds.

**Not on GitHub either:** only the branch `main` and this session branch exist; both hold the
same two commits.

## 2. Tests and dependencies

| Item | Result |
|---|---|
| Test files | **None exist.** No tests were run, because there is nothing to run |
| Dependency manifests | **None exist** |
| Toolchain in this audit container | Python 3.13.18, Node 22.23.5, 4 CPU, 15 GB RAM |
| Python packages present here | `numpy 2.5.3`, `jsonschema 4.26.0` |
| Python packages missing here | scipy, pybullet, trimesh, open3d, pyroomacoustics, obspy, librosa, scikit-learn, ultralytics, fastapi, pathfinding3d |

The container is not the team's demo laptop. Package availability **must be re-checked on each
member's machine** (status: Not verified).

## 3. Feature classification against every SDG-03 requirement

Requirements are taken from the two plan files, which quote the handbook (pp. 38–40). The
handbook itself is not in the repo, so wording could not be checked against the source.

**Every feature is Missing. No code exists, so nothing can be Fully or Partially working.**

| # | SDG-03 requirement | Planned module | Status | Evidence |
|---|---|---|---|---|
| A1 | Synthetic multi-sensor waveforms, 2–8 m, −5…−10 dB | `part_a/synth.py` | Missing | no `part_a/` |
| A2 | TDOA with GCC-PHAT + sub-sample refinement | `part_a/tdoa.py` | Missing | — |
| A3 | 3D localization (grid search, closed-form slowness) | `part_a/locate.py` | Missing | — |
| A4 | Probability/likelihood cloud output | `locate.py` + `ui/` | Missing | — |
| A5 | 0% false alarm on generator decoys (+ recall) | `features.py`, `decoy.py` | Missing | — |
| A6 | ESC-50 / UrbanSound8K decoy data | `data/` | Missing | no datasets |
| B1 | Load/reconstruct 3D rubble scene | `part_b/scene.py`, `io/read_scene.py` | Missing | — |
| B2 | Keystone identification (>5 cm on removal) | `reference.py` + `capacity.py` | Missing | — |
| B3 | Residual bearing capacity per block | `capacity.py` | Missing | — |
| B4 | FoS ≥ 2.0 after recommended shoring, 200 kg load | `capacity.py` shoring search | Missing | — |
| B5 | Defect classification (CODEBRIM) → strength knock-down | `defects.py` | Missing | — |
| R1 | Void / entry-hole extraction | `routing/voxelize.py`, `voids.py` | Missing | — |
| R2 | Risk-aware evacuation route, explicit no-route case | `routing/route.py` | Missing | — |
| O1 | 100% offline, Airplane Mode | packaging, `vendor/` | Missing | — |
| O2 | P2P squad sync (Yjs over LAN) | `sync/` | Missing | — |
| O3 | Network-isolation self-test in report | `tools/netcheck.py` | Missing | — |
| U1 | 3D tactical UI, RED/AMBER/GREEN | `ui/` | Missing | — |
| U2 | Interactive keystone removal (**stage test**) | `ui/` + API + `capacity.py` | Missing | — |
| U3 | Shoring pins, live waveform/force readouts | `ui/` | Missing | — |
| E1 | Judge-file ingestion with loud failure | `io/` | Missing | — |
| E2 | `make eval INPUT=…` reproducibility | `Makefile`, `eval/` | Missing | — |
| E3 | EVAL_REPORT.md, THIRD_PARTY.md | docs | Missing | — |
| D1 | Docs (README, plan) | `README.md`, plans | **Partially working** | README link is broken (see §4) |

**Reusable existing implementations:** none in this repo. What can be reused is the **design** in
the two plans and the external libraries listed in `MODULE_REPO_MAP.md` (uploaded to the chat,
not committed).

**Needs minor changes:** `README.md` only.
**Needs major changes:** none, since nothing exists to change.
**Completely missing:** everything in §3 except D1.

## 4. Bugs, inconsistencies and technical risks

### 4.1 Bugs in the docs

| # | Issue | Evidence | Fix |
|---|---|---|---|
| 1 | README links `docs/PLAN.md`, which does not exist | `README.md:5`; `PLAN.md` is at the root | Move the plan or fix the link |
| 2 | Plan filename has a space and `(1)` | `SUBSURFACE_IMPLEMENTATION_PLAN (1).md` | Rename to `docs/IMPLEMENTATION_PLAN_v3.md` |
| 3 | `MODULE_REPO_MAP.md` was uploaded to chat but is not in the repo | — | Commit it under `docs/` |

### 4.2 The two plans contradict each other

Use **v3 as canonical** (newer, 3-person, matches the team). The new
[`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) settles each conflict:

| Topic | `PLAN.md` | v3 plan | Decision |
|---|---|---|---|
| Team size | 4 people | 3 people | **3**: Sneh, Shub, Ish |
| Rubric weights 30/25/20/15/10 | "unsourced, removed" | used throughout | Use them for priority, but check against the handbook |
| Keystone method | PyBullet only, OpenSees cross-check | LP prediction vs PyBullet reference | **v3**, so F1 is not circular |
| FoS | per-mode capacity ÷ demand, OpenSees | LP load multiplier λ_max | **v3 LP**. PLAN.md's per-mode shoring buckling check is kept as a stretch item |
| Sync | y-websocket (client-server) | y-webrtc + LAN signalling | **y-webrtc**, with y-websocket as fallback |
| Backend | FastAPI | not specified | **FastAPI** (needed for live removal) |
| Localization | multilateration + SRP, two solvers | grid search with closed-form slowness | **v3 grid search**, with the pyroomacoustics closed form as seed/cross-check |
| Decoy | rule engine R1–R5 | RandomForest AND physics gate | **Both**: RF and rules, each reported |
| Provenance tags LIVE / SYNTHETIC-BENCH / … | yes | no | **Keep** (from PLAN.md); cheap and strong for integrity |

### 4.3 Technical risks

| Risk | Severity | Note | Mitigation |
|---|---|---|---|
| **Schedule.** v3 gate: stubs by 14:00, full fake chain by 15:00. At 13:20 no code exists | **Critical** | 40 minutes to the first gate | Schemas and stubs first (the plan's step 0) |
| Python 3.13 vs Open3D / PyBullet wheels | High | Open3D has no 3.13 wheel as far as known; PyBullet often compiles from source. **Not verified** | Everyone uses a **Python 3.11** venv |
| Blind-file format unknown | High | v3 §0.1: ask the organisers | Permissive `io/` adapters with loud failure |
| compas_rbe/compas_cra install | Medium | v3 says 45-minute timebox | Write the LP with SciPy directly (planned default) |
| YOLO / torch size for offline packaging | Medium | ultralytics pulls torch (~700 MB) | Cut order in v3 §17 puts YOLO 3rd |
| PyBullet removal sweep runtime | Medium | N blocks × settle steps × seeds | Keep 20–40 blocks per scene; cache labels |
| y-webrtc public signalling defaults | Medium | breaks air-gap | Override `signaling` to a LAN URL |
| CDN assets in the UI | Medium | breaks Airplane Mode | Vite build, all assets bundled; grep check |
| v3's `io/` folder name shadows Python's stdlib `io` | High | imports break | Name it `io_adapters/` |
| Single LP formulation drives keystones, FoS and shoring | Medium | one bug breaks 30 points | Validate on a 2-block and 3-block arch with known answers |

## 5. Suggested ownership (three parallel developers)

The full split is in [`IMPLEMENTATION_PLAN.md`](IMPLEMENTATION_PLAN.md) and the per-person files:

| Person | Profile | Owns |
|---|---|---|
| **Sneh** ([docs/team/SNEH.md](team/SNEH.md)) | Hard, token-heavy, from-scratch maths (works with Claude) | `schemas/`, `part_b/scene.py`, `part_b/capacity.py` (LP, keystone, shoring), `part_a/synth.py`, `part_a/locate.py`, `io_adapters/read_scene.py`, `eval/` harness |
| **Shub** ([docs/team/SHUB.md](team/SHUB.md)) | Modules with good library and repo references | `part_a/tdoa.py`, `features.py`, `decoy.py`, `part_b/reference.py`, `defects.py`, `routing/`, `io_adapters/` sensor adapters, `server/` API, packaging, `THIRD_PARTY.md` |
| **Ish** ([docs/team/ISH.md](team/ISH.md)) | Frontend and minor tweaks | `ui/` (Three.js), `sync/`, doc fixes, demo script, PPT |

## 6. Recommended priorities

1. **Now to 14:00:** schemas plus fake JSON fixtures (Sneh); API stub returning fixtures (Shub); UI that loads a fixture and draws boxes (Ish).
2. **By 15:00:** the fake chain renders end to end.
3. **15:00–23:30:** `scene.py` → `capacity.py`; `synth.py` → `tdoa.py` → `locate.py`; routing; interactive removal in the UI.
4. **Night:** decoy classifier, shoring search, defects, readouts, `io/` hardening.
5. **Morning:** Airplane-Mode rehearsal, `make eval`, EVAL_REPORT, THIRD_PARTY, freeze at 07:30.
