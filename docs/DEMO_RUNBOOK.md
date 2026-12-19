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

**Fastest path — Mission Overview → Collapse scenario walkthrough.** Upload a photo of a collapsed
building, pick the pattern it shows (V-shape or lean-to / A-frame) and press **Run collapse
scenario** (about 10 s). It runs the defect CNN on the photo, builds and settles a stand-in 3D model
of that pattern, runs the keystone removal test, extracts voids and openings, picks the passable
opening with the deepest crawl and plans a candidate route to a SYNTHETIC target in that cavity.
The 3D view turns to the route (cyan tube with arrows, faint sleeve = 0.3 m rescuer clearance,
visible through the rubble) and the panel explains each step with the actual numbers.
Say clearly: the photo is not turned into 3D (one photo has no depth), and the CNN was trained on
close-up concrete crops, so its result on a whole-building photo is indicative only.


| Step | Console action | What to point out |
|---|---|---|
| 1 | **Site Mapping → Generate scene** (V-shape, seed 42) | Synthetic generator, settled in PyBullet; scene label says SIMULATION-DERIVED and the settle status |
| 2 | **Keystone analysis** | Every block is removed in simulation; > 5 cm net displacement of the rest = KEYSTONE (RED). GREEN = stayed under the threshold in this test, **not** "safe" |
| 3 | Click a RED wall → **Simulate removal** | Animated frames from the removal run; displacement in cm |
| 4 | **Extract voids & openings** | Cavities and openings from a simulated scan; openings become route entries |
| 5 | **Structural → Run Structural Analysis** (200 kg rescuer) | Per-mode FoS: rigid equilibrium (LP) assessed; contact bearing NOT ASSESSABLE without a sourced strength; FEM UNAVAILABLE → target status NOT ASSESSABLE (never forced) |
| 6 | **Apply Shoring Simulation** | Candidate props ranked by the LP, then re-checked in PyBullet: before/after keystone-removal displacement per wall |
| 7 | **Routing → Calculate Candidate Route** | 3D A* through observed free space with ≥ 0.3 m clearance; target is a labelled SYNTHETIC placeholder until Part A supplies detections; alternatives (shortest / highest clearance) |
| 8 | **Import geometry** (scene panel): choose `part_b/scenes/samples/table_with_block.obj`, fixed ids `block_001, block_002`, **Import scene** | Each mesh part becomes one box (fill ratio, dropped ground and overlaps reported); scene labelled IMPORTED; then run steps 2–7 on it. See `docs/SCENE_IMPORT.md` |

Extract-voids also reports, per opening, the crawl depth a 0.3 m-radius rescuer can reach and the
share of the cavity that is accessible (method: `part_b/voids/access.py`; results: `EVAL_REPORT.md` B).

### Same flow from PowerShell (backend running on 8765)

```powershell
$api = "http://127.0.0.1:8765/api"
# load a synthetic scene (V-shape, seed 42)
$scene = Invoke-RestMethod -Method Post "$api/scenes/generate" -ContentType "application/json" -Body '{"type":"v_shape","seed":42}'
$id = $scene.scene_id
# or import a judges' file (curl.exe ships with Windows 10/11)
$imp = curl.exe -s -F "file=@part_b/scenes/samples/table_with_block.obj" -F "fixed_ids=block_001,block_002" "$api/scenes/import" | ConvertFrom-Json
# block removal for one block, then keystones for all blocks
Invoke-RestMethod -Method Post "$api/remove" -ContentType "application/json" -Body (@{scene_id=$id; block_id="wall_left"} | ConvertTo-Json) | Select-Object label, max_displacement_m
$ks = Invoke-RestMethod -Method Post "$api/scenes/$id/keystones" -TimeoutSec 600
$ks.blocks | Select-Object removed_block_id, label, risk, max_displacement_m
# 200 kg rescuer load assessment and shoring candidates
$body = @{scene_id=$id; rescuer_load_n=1962} | ConvertTo-Json
Invoke-RestMethod -Method Post "$api/structural" -ContentType "application/json" -Body $body | Select-Object target_status, lambda_max
$sh = Invoke-RestMethod -Method Post "$api/shoring" -ContentType "application/json" -Body $body -TimeoutSec 300
$sh.removal_check
# voids, then a candidate route from the first opening to a synthetic target
$v = Invoke-RestMethod -Method Post "$api/scenes/$id/extract-voids" -ContentType "application/json" -Body '{}' -TimeoutSec 300
$o = $v.openings[0]; $c = $v.cavities | Where-Object id -eq $o.cavity
$route = @{scene_id=$id; entry=$o.approach_point; target=@($c.centroid[0], $c.centroid[1], ($c.bbox[0][2] + 0.5)); target_source="SYNTHETIC"} | ConvertTo-Json
Invoke-RestMethod -Method Post "$api/route" -ContentType "application/json" -Body $route | Select-Object label, status, length_m, min_clearance_m
```

## 4. What the outputs are, and are not

* All structural results are **simulation-derived decision support** on synthetic scenes. None is
  validated against physical tests, and none certifies safety. Engineer review is required.
* FoS target (≥ 2.0) is reported as TARGET_MET only when every failure mode is assessed with
  MEASURED/SOURCED inputs. With default (unknown) material data the honest answer is NOT_ASSESSABLE;
  the console also shows what the status would be *if* the stated assumptions held.
* A rigid-equilibrium factor shown as "≥ 1000 (cap)" means the LP found no sliding/tipping mechanism
  up to its cap; it is not a factor of safety of 1000.
* Routes are CANDIDATE_RESCUE_ROUTE. Unknown space is treated as an obstacle unless explicitly allowed.
* Part A has a bounded local MVP: WAV/NPY/NPZ/CSV waveforms and JSON/CSV sensor positions feed
  GCC-PHAT, multilateration and an R1-R5 rule gate through `/api/detect`. It is not calibrated or
  field-validated on real blind files, and it must not be reported as a 0-false-alarm detector.
  Invalid inputs return 422; unexpected pipeline errors remain server errors instead of being
  mislabeled as input failures.
  The route target contract is in `part_b/routing/targets.py`.
* The netcheck badge must say NETWORK DETECTED when DNS or outbound access is available. The static
  URL audit only detects external references in checked code; a human must still disable networking
  on the actual demo machine and verify the full workflow.

## 5. Tests

Results and counts: `EVAL_REPORT.md`.

Static offline URL audit (checks runtime sources and the built UI; does not replace Airplane Mode):

```powershell
D:\venvs\subsurface\Scripts\python.exe tools\no_external_urls.py
```

```bash
D:/venvs/subsurface/Scripts/python.exe -m pytest -q server/tests                    # API incl. end-to-end flow
D:/venvs/subsurface/Scripts/python.exe -m unittest discover -s part_b/tests -t .    # pybullet tests skip here
D:/venvs/subsurface/Scripts/python.exe -m unittest discover -s models/defect_cnn/tests -t .
D:/venvs/subsurface/Scripts/python.exe -m unittest discover -s part_a/tests -t .
cd ui && npm test
```

PyBullet-dependent tests run in the physics env. In PowerShell, add its DLL directories before
launching Python; running the executable without these paths can terminate in native code:

```powershell
$phys = 'D:\venvs\subsurface-phys'
$env:PATH = "$phys;$phys\Library\mingw-w64\bin;$phys\Library\usr\bin;$phys\Library\bin;$phys\Scripts;$phys\bin;" + $env:PATH
& "$phys\python.exe" -m unittest part_b.tests.test_settle part_b.tests.test_removal
& "$phys\python.exe" -m unittest part_b.tests.test_capacity
```

### Optional LAN sync MVP

The backend must already be running on the host's port 8000. Start the local signaling relay in one
PowerShell window:

```powershell
Set-Location D:\hive\ui
$env:PORT = '4444'
npm run sync:signaling
```

In another window, start the UI with the host's private LAN IP (replace the example address):

```powershell
Set-Location D:\hive\ui
$env:VITE_HOST = '0.0.0.0'
$env:VITE_LAN_SIGNALING_URL = 'ws://192.168.1.10:4444'
npm run dev
```

Open `http://192.168.1.10:5173` on both devices, load the same scene, generate a room code on one
device and enter that code on the other, then join on both. Simulating a removal shares its response
and animation frames. Use only a trusted isolated LAN; restrict ports 5173 and 4444 in the host
firewall. The room code is the access secret when no passphrase is used. A passphrase requires
HTTPS or localhost; the development LAN URL is plain HTTP. ICE is restricted to local candidates:
there are no STUN/TURN fallbacks. This MVP syncs removal actions only (maximum 100 per room and 2 MB
per action), and two physical devices have not yet been validated.

## 6. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| "physics simulation unavailable" (HTTP 503) | physics env missing or not activatable; check `/api/system/status` |
| Console says backend unavailable | backend not running on the same origin; start step 2 |
| Keystone analysis slow | runs one removal per block (≈ 1–3 s each on an idle CPU); avoid running CNN training at the same time |
