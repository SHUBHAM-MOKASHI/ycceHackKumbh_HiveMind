# SUB-SURFACE Part B — offline prototype demo runbook

Everything runs on one laptop with no network: FastAPI backend, PyBullet in a separate conda env
(called as a subprocess), and the built console served by the backend.

## 1. One-time setup (already done on the team laptop)

| Component | Location | Notes |
|---|---|---|
| Backend venv | `D:\venvs\subsurface` | torch (CPU), numpy, scipy, fastapi, uvicorn, opencv-headless |
| Physics env | `D:\venvs\subsurface-phys` | conda-forge pybullet; override with `SUBSURFACE_PHYS_PYTHON` |
| Node (portable) | `D:\tools\node-v26.15.1-win-x64` | only needed to rebuild the UI |

Build the UI once (output `ui/dist`, gitignored):

```bash
export PATH="/d/tools/node-v26.15.1-win-x64:$PATH"
cd ui && npm install && npm run build
```

## 2. Start

```bash
cd D:/hive
D:/venvs/subsurface/Scripts/python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765/ . `GET /api/system/status` reports whether the physics env and a CNN
checkpoint are available. Scenes and results are stored under `data/scenes/<scene_id>/` (gitignored).

## 3. Demo script (about 5 minutes)

| Step | Console action | What to point out |
|---|---|---|
| 1 | **Site Mapping → Generate scene** (V-shape, seed 42) | Synthetic generator, settled in PyBullet; scene label says SIMULATION-DERIVED and the settle status |
| 2 | **Keystone analysis** | Every block is removed in simulation; > 5 cm net displacement of the rest = KEYSTONE (RED). GREEN = stayed under the threshold in this test, **not** "safe" |
| 3 | Click a RED wall → **Simulate removal** | Animated frames from the removal run; displacement in cm |
| 4 | **Extract voids & openings** | Cavities and openings from a simulated scan; openings become route entries |
| 5 | **Structural → Run Structural Analysis** (200 kg rescuer) | Per-mode FoS: rigid equilibrium (LP) assessed; contact bearing NOT ASSESSABLE without a sourced strength; FEM UNAVAILABLE → target status NOT ASSESSABLE (never forced) |
| 6 | **Apply Shoring Simulation** | Candidate props ranked by the LP, then re-checked in PyBullet: before/after keystone-removal displacement per wall |
| 7 | **Routing → Calculate Candidate Route** | 3D A* through observed free space with ≥ 0.3 m clearance; target is a labelled SYNTHETIC placeholder until Part A supplies detections; alternatives (shortest / highest clearance) |

## 4. What the outputs are, and are not

* All structural results are **simulation-derived decision support** on synthetic scenes. None is
  validated against physical tests, and none certifies safety. Engineer review is required.
* FoS target (≥ 2.0) is reported as TARGET_MET only when every failure mode is assessed with
  MEASURED/SOURCED inputs. With default (unknown) material data the honest answer is NOT_ASSESSABLE;
  the console also shows what the status would be *if* the stated assumptions held.
* A rigid-equilibrium factor shown as "≥ 1000 (cap)" means the LP found no sliding/tipping mechanism
  up to its cap; it is not a factor of safety of 1000.
* Routes are CANDIDATE_RESCUE_ROUTE. Unknown space is treated as an obstacle unless explicitly allowed.
* Part A (survivor localisation) is not implemented; `/api/detect` returns 501. The route target
  contract is in `part_b/routing/targets.py`.

## 5. Tests

```bash
D:/venvs/subsurface/Scripts/python.exe -m pytest -q server/tests                    # API incl. end-to-end flow
D:/venvs/subsurface/Scripts/python.exe -m unittest discover -s part_b/tests -t .    # pybullet tests skip here
D:/venvs/subsurface/Scripts/python.exe -m unittest discover -s models/defect_cnn/tests -t .
cd ui && npm test
```

PyBullet-dependent tests run in the physics env (activate it first so MKL DLLs resolve):
`D:/venvs/subsurface-phys/python.exe -m unittest part_b.tests.test_settle part_b.tests.test_removal`.

## 6. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "physics simulation unavailable" (HTTP 503) | physics env missing or not activatable; check `/api/system/status` |
| Console says backend unavailable | backend not running on the same origin; start step 2 |
| Keystone analysis slow | runs one removal per block (≈ 1–3 s each on an idle CPU); avoid running CNN training at the same time |
