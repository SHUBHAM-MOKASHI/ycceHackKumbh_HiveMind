# SUB-SURFACE — Offline Disaster Digital Twin & Rescue Decision-Support Platform

Team **HiveMind** · HackKumbh 2026 (SDG-03)

SUB-SURFACE is an offline-first rescue decision-support platform combining:
- **Photo-to-3D Site Reconstruction:** Local Depth Anything V2 Small CPU inference, RGB point clouds, and photo-textured visible-surface meshes (`RELATIVE_ONLY` scale until calibrated).
- **Structural Scene Editor & 3D A\* Route Planning:** Voxel occupancy (`FREE` / `OCCUPIED` / `UNKNOWN`), cavity clearance, and 26-connected 3D A\* candidate extraction routes.
- **Rapier3D Physics & Rigid-Block Equilibrium:** Hypothetical block removal simulation (`> 5 cm` keystone benchmark), SciPy HiGHS rigid-block LP equilibrium, entry/return load assessment, route-based structural assessment, and hypothetical shoring evaluation.
- **Acoustic Survivor-Source Localization:** Band-pass + STA/LTA + GCC-PHAT TDOA localization with decoy rejection (`R1`–`R3`), uncertainty ellipsoids, and coordinate-compatibility route-target gating.
- **Custom Defect CNN (`models/defect_cnn/`):** 4-stage PyTorch CNN architecture (`VISIBLE_OBSERVATION_ONLY`; returns `UNKNOWN` when no verified real-world checkpoint is present).

## Quick Startup (Windows PowerShell)

```powershell
# 1. Start the unified offline FastAPI backend (Health, Defect CNN, Photo-to-3D, Scientific LP/Shoring/Removal, Acoustic, Static UI)
C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000

# 2. (Optional dev mode) In a second terminal, start the Vite frontend (port 5180, proxies /api -> 127.0.0.1:8000)
npm --prefix ui run dev -- --port 5180 --strictPort
```

Open `http://localhost:5180/` and see [JUDGE_DEMO_GUIDE.md](JUDGE_DEMO_GUIDE.md) and [OFFLINE_ASSETS.md](OFFLINE_ASSETS.md).


## Rescue Mode (final sprint, 2026-12-19)

Rescue Mode is the default interface. Advanced Mode (top-bar button) keeps every technical tool.
Startup: `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/Scripts/python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8010`
(build the UI first with `npm --prefix ui run build`; the backend serves `ui/dist`).
Status and limits are in [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md).
