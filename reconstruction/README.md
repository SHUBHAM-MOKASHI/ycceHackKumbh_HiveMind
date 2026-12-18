# reconstruction: Photo-to-3D pipeline (local, offline)

Photograph → local Depth Anything V2 Small (relative inverse depth, CPU) → visible-surface point
cloud (relative units) → structural scene contract → optional FastAPI router.

## Setup (already done on this machine)

- Dedicated venv: `C:\Users\Shubham\.venvs\subsurface-recon` (uses system-site packages for torch
  2.14.0+cpu, transformers 5.17.0, Pillow, NumPy; adds fastapi, uvicorn, pytest, torchvision CPU).
  The global Python installation was not changed.
- Weights: `depth-anything/Depth-Anything-V2-Small-hf`, Apache-2.0, `model.safetensors` 99 MB,
  stored at `C:\Users\Shubham\.cache\subsurface\models\depth-anything-v2-small` (outside Git).
  Override with `SUBSURFACE_DEPTH_MODEL_DIR`. Cache: `SUBSURFACE_DEPTH_CACHE_DIR`.
- Open3D is not installed; the pipeline uses NumPy only.

## Run the tests

    C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe -m pytest reconstruction/tests -q

Set `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` to enforce offline loading. Set
`SUBSURFACE_TEST_IMAGE` to a local photograph to run the real-inference tests; they skip
(not fake) when weights are absent.

## Mount the router (backend owner)

    from reconstruction.router import router as reconstruction_router
    app.include_router(reconstruction_router)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/reconstruction/status` | Model status, limitations |
| POST | `/api/reconstruction/depth` | multipart `file`; returns metadata and a preview PNG (base64) |
| POST | `/api/reconstruction/pointcloud` | `file`, `max_points`, `horizontal_fov_deg`, `format=json\|ply\|xyz` |
| POST | `/api/reconstruction/scene/validate` | body `{"scene": <SUBSURFACE.structural_scene>}` |

Errors: 422 invalid input, 503 `MODEL_UNAVAILABLE` (no depth produced), 500 `INFERENCE_FAILED`.

## Honesty rules

- Depth Anything outputs relative inverse depth. The point cloud maps it with
  `z = 1/(d + 0.05)`, `d` percentile-normalised. Units are **relative**, not metres.
- Camera intrinsics are **assumed** from a 60° horizontal field of view unless calibrated.
- Scale status: `RELATIVE_ONLY` by default; one operator reference gives `OPERATOR_ESTIMATED`.
  `METRIC_CALIBRATED` is not reachable with the current model. Physical quantities are blocked
  while scale is not metric.
- Only visible surfaces are reconstructed. Unobserved regions are unknown, never free.
- AI-estimated geometry cannot be marked VERIFIED by the scene contract.
- Far background (sky, distant walls) saturates at the maximum relative depth, which forms a
  flat far cap in the cloud.

## Files

`contracts.py` statuses and limitations · `image_loader.py` validation, EXIF, duplicates ·
`depth_engine.py` local inference, cache, provenance · `camera.py` intrinsics, back-projection,
coordinates · `point_cloud.py` cloud build, flying-pixel filter, PLY/XYZ/JSON export ·
`scale.py` scale status · `scene_editor.py` structural scene contract with revisions ·
`router.py` FastAPI router · `tests/` pytest suite.

## Frontend workspace (Site Reconstruction, nav item 09)

Files: `ui/src/reconstruction/` (`workspace.js`, `viewer.js`, `scene-model.js`, `api.js`, `recon.css`).
Tests: `ui/test/reconstruction-scene.test.js` (scene model, contract import/export, cloud adapter).

### Isolated development stack (not the final application)

Two processes, both on localhost:

```powershell
# 1. Isolated backend: mounts ONLY the reconstruction router (+ a health stub) on 127.0.0.1:8000
$env:HF_HUB_OFFLINE = "1"; $env:TRANSFORMERS_OFFLINE = "1"
C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe -m uvicorn reconstruction.dev_server:app --host 127.0.0.1 --port 8000

# 2. Vite dev server (proxies /api to 127.0.0.1:8000)
cd ui
npx vite --port 5180 --strictPort
```

Open http://localhost:5180/ and choose "Site Reconstruction".
`reconstruction/dev_server.py` is a development entry point. The final application must mount
`reconstruction.router` inside `server/app.py`, which needs the backend owner's approval.

### Tests

```powershell
npm --prefix ui test              # 78 tests (68 existing + 10 scene/contract)
npm --prefix ui run build
C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe -m pytest reconstruction/tests -q
```

### Honesty rules in the workspace

- Scale status is shown in the footer badge. Only operator references change it to OPERATOR_ESTIMATED; nothing is metric.
- Deleting an object removes it from the scene only. It does not run a structural or physics simulation.
- Scientific engines (structural equilibrium, removal physics, occupancy, routes, shoring) are listed as NOT_COMPUTABLE.
- Every geometry edit increments the scene revision. Undo and redo move between revisions. A no-op edit creates no revision.
- Viewer point size is relative to the cloud diagonal. Relative depth is never presented as metres.
- Far-depth saturation (sky and distant background at the maximum relative depth) is flagged in the footer.
