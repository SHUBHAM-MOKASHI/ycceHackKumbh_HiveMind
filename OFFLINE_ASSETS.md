# SUB-SURFACE — Offline Assets & Model Weights Inventory

All runtime operations in SUB-SURFACE are strictly offline (zero external APIs, CDNs, or cloud downloads at runtime).

## 1. Local AI & Physics Assets

| Asset | Expected Location | Approximate Size | License / Provenance | Setup / Status |
|---|---|---|---|---|
| **Depth Anything V2 Small (`depth-anything/Depth-Anything-V2-Small-hf`)** | `%USERPROFILE%\.cache\huggingface\hub\models--depth-anything--Depth-Anything-V2-Small-hf` | ~99 MB (`model.safetensors` + config) | Apache-2.0 (HuggingFace) | Pre-cached locally for offline CPU inference; excluded from Git due to size (document / bundle separately for clean machines). |
| **Rapier3D WebAssembly (`@dimforge/rapier3d-compat@0.21.0`)** | `ui/node_modules/@dimforge/rapier3d-compat/` | ~2.3 MB | Apache-2.0 | Installed via `npm --prefix ui ci` (exact pinned version in `ui/package-lock.json`). |
| **Custom Defect CNN Checkpoint (`best.pt`)** | `models/defect_cnn/checkpoints/best.pt` | — (missing) | — | **Missing:** No real-world verified structural defect checkpoint is included. `POST /api/defects` safely returns `UNKNOWN` without fabricating predictions. |

## 2. Included Offline Demonstration & Benchmark Fixtures

| Asset Group | Location | Size | License / Provenance |
|---|---|---|---|
| **Licensed Real Disaster Photographs (4 images)** | `docs/verification/real-photos/` (`IMAGE_SOURCES.md`) | ~3.2 MB total | Public domain (USGS, VOA) & CC BY 2.0 / CC BY-SA 2.0 (see `IMAGE_SOURCES.md`). |
| **Synthetic Acoustic Demo Fixtures (5 JSONs)** | `ui/public/fixtures/acoustic/` | ~14.6 MB total | Generated deterministically by `reconstruction.scientific.acoustic.synthetic`. |
| **Synthetic Structural Benchmarks (6 JSONs)** | `ui/public/fixtures/benchmarks/` | ~24 KB total | Synthetic engineering fixtures (`SYNTH-SUPPORT`, `SYNTH-PASSAGE-1.0M`, etc.). |

## 3. Clean-Machine Offline Setup

1. Install Python dependencies into `.venv` (`fastapi`, `uvicorn`, `python-multipart`, `torch`, `transformers`, `scipy`, `numpy`, `pillow`, `pytest`, `httpx`).
2. Install Node dependencies (`npm --prefix ui ci` and `npm --prefix ui run build`).
3. Pre-populate `%USERPROFILE%\.cache\huggingface\hub\models--depth-anything--Depth-Anything-V2-Small-hf` before disconnecting internet access.
