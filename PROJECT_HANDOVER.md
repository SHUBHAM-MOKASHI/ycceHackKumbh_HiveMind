# SUB-SURFACE — Complete Project Status Audit & Technical Handover

- **Generated at:** `2026-12-18T23:24:57+05:30`
- **Active Workspace Audited:** `C:/Users/Shubham/OneDrive/Desktop/YCCE_HackKumbh` (`ish/frontend` @ `b1fc8bd`)
- **Primary Development Worktree Audited:** `C:/Users/Shubham/OneDrive/Desktop/YCCE_HackKumbh-photo3d` (`feat/photo-to-3d` @ `d774e9a` + extensive uncommitted Photo-to-3D & scientific work)
- **Target Audience:** Antigravity (receiving AI coding agent) & Team HiveMind

---

## 0. Verified Status Update (2026-12-19) — read this first

This section supersedes the 2026-12-18 audit below where they differ. Full details: `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d\FINAL_INTEGRATION_REPORT.md`.

- **Working workspace for the integrated app:** `YCCE_HackKumbh-photo3d` (branch `feat/photo-to-3d`, uncommitted work preserved). Run the frontend on **port 5180** (`npm --prefix ui run dev -- --port 5180 --strictPort`) while another workspace holds 5173. Backend: `python -m uvicorn reconstruction.dev_server:app --port 8000` from the `subsurface-recon` venv.
- **Environment:** the existing venv is used (fastapi, uvicorn, torch 2.14 CPU, transformers, scipy, numpy, pytest all present). Rapier is the npm package `@dimforge/rapier3d-compat` **0.21.0** (not a Python package). No new dependencies were installed.
- **Integrated into the main Site Reconstruction workspace (verified in a real browser):** Rescue Route Lab (actual 3D A* routes), Block Removal Lab (actual Rapier frames, playback, scrubbing), post-removal reassessment (before/after on identical inputs), declared free-space regions, eight-stage workflow with evidence-based completion, synthetic benchmark loader with explicit labelling, Markdown evidence report with revision-scoped results.
- **Scientific gates enforced in the frontend:** relative-only photographic geometry is refused before any metric engine call. The backend does **not** yet check scale status (see report §8.2).
- **Verification:** frontend 113/113 Node tests; reconstruction pytest 136 passed / 2 skipped; defect CNN 76/76; browser 96/96 assertions across dev and production-build runs with zero console errors and zero external requests. Server test `test_server.py` still fails on the known `build_model` import (BUG-01, backend/CNN owners).
- **Still open:** no real disaster-site photograph has been tested (only a generated synthetic image); equilibrium, load position and shoring remain NOT_COMPUTABLE; contact/keystone and CNN views not integrated in the workspace; `server/app.py` not changed.

---

## Table of Contents

1. [Workspace and Git Status](#1-workspace-and-git-status)
2. [Project Overview](#2-project-overview)
3. [Complete Feature Status Matrix](#3-complete-feature-status-matrix)
4. [Complete Technology Stack](#4-complete-technology-stack)
5. [Architecture and Data Flow (Mermaid)](#5-architecture-and-data-flow)
6. [Complete Repository Map](#6-complete-repository-map)
7. [API Endpoint Reference](#7-api-endpoint-reference)
8. [Data Contracts & Coordinate Conventions](#8-data-contracts--coordinate-conventions)
9. [Algorithms and Scientific Explanation](#9-algorithms-and-scientific-explanation)
10. [Frontend Design and UI Handover](#10-frontend-design-and-ui-handover)
11. [Testing and Validation Report](#11-testing-and-validation-report)
12. [Actual Performance Measurements](#12-actual-performance-measurements)
13. [Current Bugs and Blockers](#13-current-bugs-and-blockers)
14. [File Ownership and Agent Coordination](#14-file-ownership-and-agent-coordination)
15. [Remaining Implementation Roadmap](#15-remaining-implementation-roadmap)
16. [Exact Startup Instructions (Windows PowerShell)](#16-exact-startup-instructions-windows-powershell)
17. [Judge Demonstration Workflow](#17-judge-demonstration-workflow)
18. [Scientific Integrity Rules](#18-scientific-integrity-rules)
19. [ANTIGRAVITY — START HERE](#19-antigravity--start-here)

---

## 1. Workspace and Git Status

### 1.1 Dual-Workspace Topology

| Attribute | Original Workspace (`YCCE_HackKumbh`) | Photo-to-3D Worktree (`YCCE_HackKumbh-photo3d`) |
|---|---|---|
| **Path** | `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh` | `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d` |
| **Git Branch** | `ish/frontend` | `feat/photo-to-3d` (linked Git worktree) |
| **HEAD Commit** | `b1fc8bd` (*feat(ui): add layer manager and interaction tests*) | `d774e9a` (*feat: add command-center UI, defect CNN contract alignment, and FastAPI backend*) |
| **Uncommitted State** | `M server/.gitignore` | Extensive active Photo-to-3D (`reconstruction/`, `ui/src/reconstruction/`) & scientific modules |
| **UI Unit Tests** | `68 / 68` passing (`node --test`) | `103 / 103` passing (`node --test`) |
| **Key Extra Capabilities** | Layer manager + interaction tests | Depth Anything V2 Small, RGB point cloud, textured visible-surface mesh, Rapier3D physics (`@dimforge/rapier3d-compat@0.21.0`), 3D A* routing, occupancy & cavity detection, isolated `reconstruction/dev_server.py` |

### 1.2 Local & Remote Branches
- Local branches: `ish/frontend` (`b1fc8bd`), `feat/photo-to-3d` (checked out in worktree), `main` (`01a2863`).
- Remote branches (`origin` = `https://github.com/SHUBHAM-MOKASHI/ycceHackKumbh_HiveMind.git`): `origin/main` (`01a2863`), `origin/ish/frontend` (`b1fc8bd`).
- **Running dev servers at audit time:** Ports `5173`, `5180`, `8000`, and `8001` were all `DOWN`.

### 1.3 Which Workspace Antigravity Must Use
**Use `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d` (branch `feat/photo-to-3d`).**
Do **not** build new Photo-to-3D, physics, or routing features in `YCCE_HackKumbh` (`ish/frontend`), as that workspace lacks `reconstruction/`, `@dimforge/rapier3d-compat`, and the scientific modules.

---

## 2. Project Overview

- **Project:** SUB-SURFACE | **Hackathon:** HackKumbh 2026 | **Team:** HiveMind | **Track:** SDG-03 (Disaster Rescue & Emergency Response)
- **Problem Addressed:** Post-collapse urban search and rescue (USAR) teams lack offline tools to reconstruct rubble geometry from site photographs, localize sound-producing buried survivors, assess structural collapse risk before moving debris, and plan safe extraction routes.
- **Target Users:** NDRF / USAR structural specialists, rescue squad leaders, and hackathon evaluation judges.
- **Primary Differentiators:** Strictly offline-first (zero cloud APIs/CDNs), photograph-driven 3D digital twin (Depth Anything V2 Small + photo-textured visible-surface mesh), honest uncertainty (`NOT_COMPUTABLE` / `RELATIVE_ONLY` instead of fabricated numbers), Rapier3D rigid-body simulation, and risk-aware 3D A* routing.

### Intended vs. Implemented Workflows
1. **Photo-to-3D & Structural Workflow:**
   `Disaster photograph` *(Implemented)* → `AI depth estimation` *(Implemented)* → `RGB point cloud & photo-textured visible-surface mesh` *(Implemented)* → `Structural scene annotation` *(Implemented)* → `Occupancy & cavity analysis` *(Implemented in `reconstruction/scientific/`)* → `Candidate rescue routes (3D A*)` *(Implemented in `reconstruction/scientific/` & isolated harness)* → `Rapier3D removal simulation` *(Implemented in `reconstruction/scientific/rapier/` & isolated harness)* → `Post-removal reassessment` *(Implemented in `reassessment.py`)* → `Entry/return load arithmetic` *(Implemented in UI `routing.js`)* → `Equilibrium / Hypothetical shoring` *(UI ready; backend solvers NOT_IMPLEMENTED)* → `Evaluation report export` *(Implemented in UI Lab)*.
2. **Independent Acoustic Survivor-Localization Workflow (`part_a`):** Frontend UI, Canvas waveform viewer, 3D cloud/ellipsoid, and Evaluation Lab implemented (`ui/`); Python `part_a/` backend not yet present.
3. **Independent Defect CNN Workflow (`models/defect_cnn/`):** Custom 4-stage PyTorch CNN architecture, training/tiling/evaluation/inference pipeline, and `POST /api/defects` FastAPI route implemented; real-world verified checkpoint **unavailable** (`UNKNOWN` returned safely).

---

## 3. Complete Feature Status Matrix

Allowed statuses: `IMPLEMENTED_AND_VERIFIED` | `IMPLEMENTED_NOT_VERIFIED` | `PARTIALLY_IMPLEMENTED` | `IMPLEMENTED_IN_ISOLATED_HARNESS` | `BLOCKED` | `NOT_STARTED` | `DEFERRED`.

### A. Mission Overview & Command Center
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| Mission overview KPIs | `IMPLEMENTED_AND_VERIFIED` | `ui/src/panels/overview.js` | — | Integrated | Unit tested (`command-center.test.js`); shows `NOT COMPUTABLE`/`NOT EXECUTED` honestly | Ish |
| System health & netcheck | `IMPLEMENTED_AND_VERIFIED` | `ui/src/panels/status.js`, `ui/src/api.js` | `GET /api/health`, `GET /api/netcheck` | Integrated | 10 mocked API tests pass; validates `isolated`/`dns_ok`/`outbound_ok` consistency | Ish |
| Engine readiness & provenance | `IMPLEMENTED_AND_VERIFIED` | `ui/src/panels/status.js`, `ui/src/lab/view.js` | `GET /api/reconstruction/scientific/status` | Integrated | Separates execution mode from input provenance | Ish |
| Object selection, inspector & layers | `IMPLEMENTED_AND_VERIFIED` | `ui/src/blocks.js`, `ui/src/layers.js`, `ui/src/reconstruction/viewer.js` | — | Integrated | Interaction tests pass (`interactions.test.js`) | Ish |

### B. Life Detection (Acoustic/Seismic)
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| Sensor upload & validation | `IMPLEMENTED_AND_VERIFIED` | `ui/src/panels/detection.js`, `ui/src/lab/validation.js` | `POST /api/detect` | Integrated | Validates WAV/CSV/NPY/NPZ + positions | Ish |
| Waveform Canvas viewer | `IMPLEMENTED_AND_VERIFIED` | `ui/src/panels/waveform.js`, `ui/src/detection.js` | — | Integrated | Downsamples without mutating; arrival markers | Ish |
| 3D source, cloud & sensor cones | `IMPLEMENTED_AND_VERIFIED` | `ui/src/cloud.js`, `ui/src/sensors3d.js` | — | Integrated | Excludes unreachable/unvalidated sensors | Ish |
| GCC-PHAT / TDOA / Decoy ML (`part_a`) | `NOT_STARTED` | — | `POST /api/detect` (`501` stub) | Wired to stub | `part_a/` not yet merged into workspace | Shub / Sneh |

### C. Site Reconstruction (Photo-to-3D)
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| Image upload, validation & EXIF | `IMPLEMENTED_NOT_VERIFIED` | `reconstruction/image_loader.py`, `ui/src/reconstruction/workspace.js` | `POST /api/reconstruction/depth` | Integrated | Pytest not run in current audit (missing `pytest`) | Reconstruction |
| Depth Anything V2 Small (CPU) | `IMPLEMENTED_NOT_VERIFIED` | `reconstruction/depth_engine.py`, `camera.py` | `POST /api/reconstruction/depth` | Integrated | Requires local HF cache; relative inverse depth only | Reconstruction |
| RGB point cloud & soft sprites | `IMPLEMENTED_AND_VERIFIED` | `reconstruction/point_cloud.py`, `ui/src/reconstruction/viewer.js` | `POST /api/reconstruction/pointcloud` | Integrated | Up to 150k points, percentile depth normalization | Reconstruction / Ish |
| Photo-textured visible-surface mesh | `IMPLEMENTED_AND_VERIFIED` | `ui/src/reconstruction/mesh-builder.js`, `viewer.js` | Client-side from depth PNG | Integrated | `mesh-builder.test.js` (3 tests pass); rejects discontinuities | Ish |
| 8 rendering modes, quality & sky clip | `IMPLEMENTED_NOT_VERIFIED` | `ui/src/reconstruction/workspace.js`, `viewer.js` | — | Integrated | `Photo Realism`, `Point Cloud`, `Depth`, `Structural`, `Hybrid`, `Risk Analysis`, `Wireframe`, `Section` | Ish |
| Image masking / manual crop | `PARTIALLY_IMPLEMENTED` | `ui/src/reconstruction/mesh-builder.js` | — | Backend/math ready | `cropRect` supported in `mesh-builder.js`; interactive UI crop box pending | Ish |

### D. Structural Scene Editor
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| 10 object types & 4 analysis modes | `IMPLEMENTED_AND_VERIFIED` | `ui/src/reconstruction/scene-model.js`, `reconstruction/scene_editor.py`, `analysis_modes.py` | `POST /api/reconstruction/scene/validate` | Integrated | `reconstruction-scene.test.js` passes | Reconstruction |
| Transform gizmo, undo/redo, JSON I/O | `IMPLEMENTED_AND_VERIFIED` | `viewer.js`, `workspace.js`, `scene-model.js` | — | Integrated | Immutable revision increments on every edit | Reconstruction |

### E. Structural Physics & Removal
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| PyBullet adapter | `BLOCKED` | `reconstruction/scientific/physics.py` | — | — | Requires MSVC Build Tools on Windows Python 3.13; preserved as optional unavailable | Scientific |
| Rapier3D (`@dimforge/rapier3d-compat@0.21.0`) | `IMPLEMENTED_IN_ISOLATED_HARNESS` | `reconstruction/scientific/rapier/worker.mjs`, `provider.py` | `/api/reconstruction/scientific/*` | Isolated harness (`removal-lab.js`) | Installed in `photo3d/ui/package.json`; not yet wired into main `workspace.js` | Scientific / Ish |
| Gravity, contacts, >5 cm removal & keystones | `IMPLEMENTED_IN_ISOLATED_HARNESS` | `removal.py`, `contact_graph.py`, `keystones.py`, `removal-playback.js` | `POST /api/reconstruction/scientific/remove`, `/keystones` | Isolated harness (`removal-lab.js`) | `removal.test.js` & `removal-playback.test.js` pass in Node; Python `pytest` blocked by missing `pytest` pkg | Scientific / Ish |
| Bounded SciPy equilibrium solver | `NOT_STARTED` | `reconstruction/scientific/router.py` (reports `available: false`) | — | — | Explicitly deferred/unimplemented | Sneh / Scientific |

### F. Occupancy, Cavities & Rescue Route Planning
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| Voxel occupancy (`FREE`/`OCCUPIED`/`UNKNOWN`) | `IMPLEMENTED_NOT_VERIFIED` | `reconstruction/scientific/occupancy.py` | `POST /api/reconstruction/scientific/occupancy` | Isolated harness (`route-lab.js`) | Uses oriented OBB voxelization; `pytest` missing in global Python | Scientific |
| Cavity detection & clearance EDT | `IMPLEMENTED_NOT_VERIFIED` | `reconstruction/scientific/cavities.py` | `POST /api/reconstruction/scientific/cavities` | Isolated harness (`route-lab.js`) | SciPy connected components + EDT | Scientific |
| 3D A* route planner & reassessment | `IMPLEMENTED_IN_ISOLATED_HARNESS` | `route_planner.py`, `reassessment.py`, `route-layer.js`, `route-panel.js` | `POST /api/reconstruction/scientific/route`, `/reassess` | Isolated harness (`route-lab.js`) | `route-lab.test.js`, `route-layer.test.js`, `routing.test.js` pass; main `workspace.js` integration pending | Scientific / Ish |

### H & I. Structural Load Intelligence & Shoring
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| Entry/return load calculator (`kg`→`N`) | `IMPLEMENTED_AND_VERIFIED` | `ui/src/routing.js`, `ui/src/panels/route.js` | — | Integrated | Unit tested (`command-center.test.js`); `g = 9.81 m/s²` | Ish |
| Equil. load multiplier / FoS / Shoring solver | `NOT_STARTED` | `server/routes/stubs.py`, `reconstruction/scientific/router.py` | `POST /api/shoring` (`501` stub) | UI ready (`panels/structural.js`) | Backend LP & shoring optimizer not yet implemented | Sneh / Shub |

### J. Custom Defect CNN
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| 4-stage `DefectCNN` architecture & pipeline | `IMPLEMENTED_AND_VERIFIED` | `models/defect_cnn/*.py` | `POST /api/defects` | Integrated (`ui/src/cnn.js`, `panels/cnn.js`) | `76 / 76` `unittest` tests pass; `VISIBLE_OBSERVATION_ONLY` | CNN Owner |
| Real-world dataset & checkpoint | `BLOCKED` | `models/defect_cnn/checkpoints/best.pt` (missing) | `POST /api/defects` | Returns `UNKNOWN` | No verified CODEBRIM/SDNET2018 checkpoint acquired | Team |
| `server/tests/test_server.py` `build_model` bug | `BLOCKED` | `server/tests/test_server.py` | — | — | Imports `build_model` instead of `DefectCNN` | Backend / Ish |

### K & L. Evaluation Lab, Offline & Deployment
| Feature | Status | Files | Endpoint | Frontend | Evidence / Notes | Owner |
|---|---|---|---|---|---|---|
| Evaluation Lab (`TC-01`–`TC-06`, custom upload, exports) | `IMPLEMENTED_AND_VERIFIED` | `ui/src/lab/*` | `/api/*` | Integrated | `lab.test.js` passes; `0 / 6` fixtures present (`DATASET UNAVAILABLE`) | Ish |
| Offline static bundle (`ui/dist`) | `IMPLEMENTED_AND_VERIFIED` | `ui/vite.config.js`, `ui/dist/` | — | Integrated | `vite build` succeeds with 0 external runtime URLs | Ish |
| LAN synchronization (`yjs` / `y-webrtc`) | `DEFERRED` | `ISH.md` §6 | — | — | Intentionally deferred per priority gate; `yjs` not installed | Ish |

---

## 4. Complete Technology Stack

| Technology | Observed Version (`YCCE_HackKumbh-photo3d`) | Purpose | Runtime / Offline Notes |
|---|---|---|---|
| **HTML5 / CSS3 / ES Modules** | Modern Browser | Command Center UI & Design System | 100% local, system fonts only |
| **Vite** | `^8.4.3` | Dev server (`5173`) & offline bundler (`ui/dist`) | Proxies `/api` → `127.0.0.1:8000` |
| **Three.js** | `^0.187.0` | 3D point clouds, textured mesh, overlays, gizmos | Bundled locally |
| **@dimforge/rapier3d-compat** | `0.21.0` (exact) | WebAssembly rigid-body physics worker | Installed in `photo3d/ui`; runs locally in Node |
| **Node.js / npm** | `v22.16.0` / `10.9.2` | Frontend tests (`node --test`), build, Rapier worker | Ready |
| **Python** | `3.13.5` | Scientific modules & FastAPI backend | Missing `fastapi`, `uvicorn`, `python-multipart`, `pytest` in global Python |
| **PyTorch** | `2.14.0+cpu` | `DefectCNN` & Depth Anything inference | CPU-only (`cuda_available: False`); `2.92 GB` free RAM observed |
| **NumPy / SciPy / scikit-learn** | `2.4.4` / `1.18.1` / `1.9.1` | Point cloud math, EDT, connected components | Installed |
| **Pillow (`PIL`) / httpx** | `12.2.0` / `0.28.1` | Image validation, PNG encoding | Installed |
| **PyBullet / torchvision / cv2 / fastapi / uvicorn / pytest** | **MISSING** in global Python 3.13.5 | Optional PyBullet / CNN training / HTTP server / Python test runner | Install via approved `pip` or dedicated `.venv` |

---

## 5. Architecture and Data Flow

### 1. Overall System Architecture
```mermaid
flowchart LR
  UI["ui/ (Vite + Three.js + Lab)"] -->|"HTTP /api/reconstruction/* (implemented)"| DevSrv["reconstruction/dev_server.py"]
  UI -.->|"HTTP /api/* (501 stubs / unmounted)"| MainSrv["server/app.py"]
  DevSrv --> Recon["reconstruction/ (Depth Anything V2 + PointCloud)"]
  DevSrv --> Sci["reconstruction/scientific/ (Occupancy, Cavities, 3D A*)"]
  Sci -->|"JSON stdin/stdout subprocess"| Rapier["rapier/worker.mjs (@dimforge/rapier3d-compat)"]
  MainSrv --> CNN["models/defect_cnn/inference.py"]
```

### 2. Frontend Architecture
```mermaid
flowchart TD
  Main["ui/src/main.js (Shell & 8 Modules)"] --> ReconWS["reconstruction/workspace.js"]
  Main --> Lab["lab/view.js (Preloaded, Upload, Builder, Exports)"]
  Main --> Status["panels/status.js (/api/netcheck & Health)"]
  ReconWS --> Viewer["reconstruction/viewer.js (Three.js)"]
  ReconWS --> MeshB["reconstruction/mesh-builder.js"]
  ReconWS --> Store["reconstruction/scene-model.js (Revisions + Undo/Redo)"]
  ReconWS -.->|"Pending merge into workspace.js"| Harnesses["removal-lab.js & route-lab.js"]
```

### 3. Backend Architecture
```mermaid
flowchart LR
  Dev["reconstruction/dev_server.py (Port 8000)"] --> R1["reconstruction/router.py"]
  Dev --> R2["reconstruction/scientific/router.py"]
  Srv["server/app.py"] --> H["routes/health.py (/api/health, /api/netcheck)"]
  Srv --> D["routes/defects.py (/api/defects)"]
  Srv --> S["routes/stubs.py (501 NOT_COMPUTABLE)"]
  Srv -.->|"Not yet mounted"| R1
```

### 4. Photo-to-3D Pipeline
```mermaid
flowchart LR
  Img["JPG/PNG Upload"] --> Load["image_loader.py (EXIF + SHA256)"]
  Load --> Depth["depth_engine.py (Depth Anything V2 Small)"]
  Depth --> Cloud["point_cloud.py (Backproject + Flying-Pixel Filter)"]
  Depth --> Mesh["mesh-builder.js (Discontinuity-Filtered Triangulation)"]
  Cloud --> Three["viewer.js (RGB Points + Soft Sprites)"]
  Mesh --> Three
```

### 5. Structural Scene Editing Pipeline
```mermaid
flowchart LR
  Op["Operator / AI Planar Suggestion"] --> Store["scene-model.js (validateObject)"]
  Store -->|"Increment scene_revision"| Viewer["viewer.js (Semi-transparent OBB + TransformControls)"]
  Store --> Export["JSON Export / Import"]
  Store -->|"Invalidates stale results"| SciReq["Scientific Requests"]
```

### 6. Occupancy and A* Route Pipeline
```mermaid
flowchart LR
  Scene["Metric Scene Contract"] --> Gate["analysis_modes.py (Gate Check)"]
  Gate --> Occ["occupancy.py (OBB Voxelization: FREE/OCCUPIED/UNKNOWN)"]
  Occ --> Cav["cavities.py (Connected Components + SciPy EDT)"]
  Cav --> AStar["route_planner.py (26-connected 3D A* + Corner-Cut Check)"]
  AStar --> RouteUI["route-layer.js & route-panel.js"]
```

### 7. Physics and Block-Removal Pipeline
```mermaid
flowchart LR
  Scene["Metric Scene + Mass/Friction"] --> Val["removal.py & scene_adapter.py"]
  Val --> Worker["rapier/worker.mjs (dt=1/240s, g=-9.81)"]
  Worker --> Settle["Initial Settle & Contact Extraction"]
  Settle --> Remove["Remove Target Body -> Advance Physics"]
  Remove --> Frames["Displacement (>5cm Benchmark), Contacts & Frames"]
  Frames --> Reassess["reassessment.py -> Post-Removal Occupancy & A*"]
```

### 8. CNN Inference Pipeline
```mermaid
flowchart LR
  Upload["Surface Image (.jpg/.png <=20MB)"] --> Svc["defect_service.py (PIL verify + temp cleanup)"]
  Svc --> Infer["models/defect_cnn/inference.py"]
  Infer -->|"Missing ckpt"| Unk["UNKNOWN (No prediction)"]
  Infer -->|"Synthetic ckpt"| Ref["Refused -> UNKNOWN"]
  Infer -->|"Validated ckpt"| Out["OK / UNCERTAIN / UNCALIBRATED (VISIBLE_OBSERVATION_ONLY)"]
```

### 9. Scene Revision & Stale-Result Protection
```mermaid
flowchart LR
  Edit["Scene Edit / Load Change"] --> Rev["scene_revision += 1"]
  Rev -->|"Seq / Key Mismatch"| Discard["Client Discards Stale Async Response"]
  Rev -->|"expected_revision != scene.revision"| Http409["Backend Returns HTTP 409 STALE_SCENE_REVISION"]
```

### 10. Intended Final Integrated Workflow
```mermaid
flowchart LR
  Photo["Site Photo"] --> Twin["3D Mesh + Cloud"]
  Twin --> Edit["Metric Structural Hypothesis"]
  Edit --> Sim["Rapier3D Removal + Reassessment"]
  Sim --> Route["3D A* Candidate Routes + Load Check"]
  Route -.->|"Pending"| Eq["SciPy Equilibrium + Shoring"]
  Eq -.->|"Pending"| Report["Unified Judge Report"]
```

---

## 6. Complete Repository Map

```text
YCCE_HackKumbh-photo3d/
├── docs/                                # Architecture, dataset checklist, Evaluation Lab docs
├── models/defect_cnn/                   # Custom PyTorch DefectCNN + API_CONTRACT.md + 76 tests
├── reconstruction/                      # Photo-to-3D backend (router.py, dev_server.py, depth_engine.py, point_cloud.py, scene_editor.py)
│   └── scientific/                      # Occupancy, cavities, 3D A*, keystones, reassessment, rapier/worker.mjs
├── server/                              # FastAPI foundation (app.py, routes/health.py, defects.py, stubs.py)
└── ui/
    ├── index.html                       # Command Center shell
    ├── package.json                     # three, vite, @dimforge/rapier3d-compat@0.21.0
    ├── src/
    │   ├── main.js                      # App bootstrap & 8-module navigation
    │   ├── api.js                       # Centralized /api/* fetch wrappers
    │   ├── cnn.js / structural.js / routing.js / removal.js / detection.js
    │   ├── panels/                      # overview, detection, block, cnn, structural, route, status, waveform
    │   ├── lab/                         # Evaluation Lab (scenarios.js, validation.js, view.js)
    │   └── reconstruction/              # workspace.js, viewer.js, mesh-builder.js, scene-model.js, route-lab.js, removal-lab.js
    └── test/                            # 14 Node test suites (103 tests)
```

- **Safe for Antigravity to modify:** `ui/src/**`, `ui/test/**`, `docs/**`, `reconstruction/dev_server.py` (for local integration), `server/tests/test_server.py` (`build_model` → `DefectCNN` fix).
- **Requires coordination / Do not modify without approval:** `models/defect_cnn/*.py` (CNN owner), `server/app.py` (Backend owner), `reconstruction/scientific/*.py` core algorithms (Scientific owner).

---

## 7. API Endpoint Reference

### Working / Isolated Development Endpoints (`reconstruction/dev_server.py`)
| Method & Path | Purpose | Request | Response / Notes |
|---|---|---|---|
| `GET /api/reconstruction/status` | Depth model availability & limitations | — | `200` JSON `{ depth_model, limitations }` |
| `POST /api/reconstruction/depth` | Monocular relative inverse depth | `multipart/form-data` (`file`) | `200` `{ image, depth.preview_png_base64 }` / `422` / `503` |
| `POST /api/reconstruction/pointcloud` | Back-projected RGB point cloud | `multipart/form-data` (`file`), `max_points`, `format` | `200` `{ metadata, positions, colors }` |
| `POST /api/reconstruction/scene/validate` | Validate structural scene contract | JSON `{ scene }` | `200` `{ valid, errors }` |
| `GET /api/reconstruction/scientific/status` | Engine readiness & mode gates | — | `200` `{ engines, analysis_modes, capabilities }` |
| `POST /api/reconstruction/scientific/validate` | Validate metric scene & missing props | JSON `{ scene }` | `200` / `422` |
| `POST /api/reconstruction/scientific/occupancy` | Voxel occupancy grid | JSON `{ scene, bounds_min, bounds_max, resolution_m }` | `200` / `409` / `422` |
| `POST /api/reconstruction/scientific/cavities` | Connected void cavities & clearance | JSON `{ scene, bounds_min, bounds_max, resolution_m }` | `200` / `409` / `422` |
| `POST /api/reconstruction/scientific/route` | 3D A* candidate extraction routes | JSON `{ scene, entry, target, ... }` | `200` (`OK` / `NO_FEASIBLE_ROUTE` / `NOT_COMPUTABLE`) / `409` |
| `POST /api/reconstruction/scientific/remove` | Rapier3D block removal simulation | JSON `{ scene, block_id, expected_revision }` | `200` `{ max_displacement_cm, frames, contacts, ... }` |
| `POST /api/reconstruction/scientific/reassess` | Post-removal occupancy + A* route diff | JSON `{ scene, block_id, entry, target, ... }` | `200` before/after comparison |

### Main Server Endpoints (`server/app.py`)
- **Working:** `GET /api/health`, `GET /api/netcheck`, `POST /api/defects` (`multipart/form-data`, field `image`; returns `UNKNOWN` when checkpoint absent, `422`/`413` `NOT_COMPUTABLE` on bad input).
- **501 Stubs (NOT IMPLEMENTED):** `POST /api/detect`, `POST /api/structural`, `POST /api/remove`, `POST /api/shoring`, `POST /api/route` (all return HTTP `501` `{ "status": "NOT_COMPUTABLE", "implemented": false }`).

---

## 8. Data Contracts & Coordinate Conventions

- **Coordinate System:** **Z-up** right-handed world frame (`+X` right, `+Y` forward depth from camera, `+Z` up). Quaternions are `[x, y, z, w]`.
- **Scale & Provenance:** Photo-to-3D geometry is strictly `RELATIVE_ONLY` (not metres) and `AI_ESTIMATED` + `UNVERIFIED`. Physics, occupancy, and A* routing **reject** `RELATIVE_ONLY` scenes and require `METRIC_CALIBRATED` or `SYNTHETIC_BENCHMARK` scenes.
- **Units:** Metres (`m`), seconds (`s`), kilograms (`kg`), Newtons (`N`, `g = 9.81 m/s²`), displacement in centimetres (`cm`, keystone threshold `> 5.0 cm`).
- **Stale-Result Protection:** `scene_revision` increments monotonically on every edit; backend rejects mismatched `expected_revision` with HTTP `409 STALE_SCENE_REVISION`, and frontend discards out-of-order async responses via monotonic request sequence counters.

---

## 9. Algorithms and Scientific Explanation

- **Monocular Depth & Back-Projection (`depth_engine.py`, `point_cloud.py`):** Depth Anything V2 Small outputs relative inverse depth $D$; 2nd–98th percentile normalization maps $D \to d \in [0, 1]$, and $z = 1 / (d + 0.05)$ gives bounded relative depth. A $3\times 3$ local median filter (`OUTLIER_RATIO = 0.15`) removes flying pixels.
- **Visible-Surface Mesh (`mesh-builder.js`):** Triangulates normalized depth grids into indexed `BufferGeometry`, rejecting triangles where $(\max d - \min d) / \min d > \text{discontinuityRatio}$ or where $d < \text{farClip}$ (sky cap).
- **Voxelization, Cavities & 3D A* (`occupancy.py`, `cavities.py`, `route_planner.py`):** Oriented bounding-box voxelization (`FREE` / `OCCUPIED` / `UNKNOWN`), SciPy connected components & Euclidean Distance Transform (`distance_transform_edt`) for clearance, and 26-connected 3D A* with diagonal corner-cut prevention and unknown-space avoidance.
- **Rapier3D Rigid-Body Physics (`rapier/worker.mjs`):** Fixed timestep `1/240 s`, gravity `z = -9.81 m/s²`, dynamic rigid bodies with box colliders, initial settling check, target removal, pose/contact recording, and `> 5 cm` keystone classification.
- **Custom Defect CNN (`models/defect_cnn/model.py`):** 4-stage `Conv3x3 -> BN -> ReLU -> MaxPool2` (`16 -> 32 -> 64 -> 128` channels) + `GlobalAveragePool -> Dropout(0.3) -> Linear(128, K)` outputting uncalibrated logits (`VISIBLE_OBSERVATION_ONLY`).
- **Planned / Missing Algorithms:** `part_a/` (GCC-PHAT, TDOA, decoy RandomForest), `part_b/` (SciPy bounded LP equilibrium, shoring optimizer).

---

## 10. Frontend Design and UI Handover

- **Design Tokens (`ui/src/style.css`):** `#080D16` / `#0B1120` backgrounds, `#101A29` / `#162033` panels, `#263449` borders, `#F1F5F9` primary text, `#94A3B8` secondary, `#22D3EE` cyan accent, `#14B8A6` lower modeled risk, `#F59E0B` marginal, `#EF4444` critical, `#64748B` unknown, `#A78BFA` AI observation / survivor candidate.
- **Key Principle:** Uploaded disaster photographs must remain recognizable via the photo-textured visible-surface mesh and RGB point cloud; structural hypotheses render as semi-transparent overlays beneath/around the reconstruction—never replacing the site with opaque generic cubes.

---

## 11. Testing and Validation Report

### Verified Current Test Results (Observed at Audit Time)
| Suite | Command | Passed | Failed | Skipped | Notes |
|---|---|---:|---:|---:|---|
| **Original UI (`YCCE_HackKumbh/ui`)** | `npm --prefix ui test` | **68** | 0 | 0 | Unit & mocked API tests |
| **Photo-to-3D UI (`YCCE_HackKumbh-photo3d/ui`)** | `npm --prefix ui test` | **103** | 0 | 0 | Includes `mesh-builder`, `route-lab`, `removal-playback`, `interactions` |
| **Defect CNN (`models/defect_cnn/tests`)** | `python -m unittest discover ...` | **76** | 0 | 0 | Architecture, splits, tiling, production gate, contract |
| **Scientific Python (`reconstruction/scientific/tests`)** | `python -m unittest discover ...` | 0 | **5 errors** | 0 | `ModuleNotFoundError: No module named 'pytest'` in global Python 3.13.5 |
| **Server Tests (`server/tests/test_server.py`)** | — | — | — | — | Blocked: `fastapi`, `pytest` missing in global Python + `build_model` import bug |

*(Historical checkpoints from earlier sessions—such as 40/40 reconstruction tests, 87/87 reconstruction browser checks, 15/15 route harness checks, and 56 scientific tests—were run in an environment with `pytest`/Playwright/venv and were not re-executed in this audit.)*

---

## 12. Actual Performance Measurements

- **Node UI Test Suites:** `68` tests in `419 ms` (`YCCE_HackKumbh/ui`); `103` tests in `473 ms` (`YCCE_HackKumbh-photo3d/ui`).
- **Defect CNN Test Suite:** `76` tests in `4.27 s` on CPU (`torch 2.14.0+cpu`).
- **Hardware Observed:** 14 logical CPU cores, `15.49 GB` total RAM (`2.92 GB` available at audit), `38.69 GB` free disk, **no CUDA GPU**.
- **AI Reconstruction / Browser FPS:** Not measured in this read-only audit (depth model weights & live server were not started).

---

## 13. Current Bugs and Blockers

| ID | Severity | Description | Affected Files | Suggested Resolution |
|---|---|---|---|---|
| **BUG-01** | **High** | `server/tests/test_server.py` imports `build_model`, which does not exist in `models/defect_cnn/model.py` (`DefectCNN` is the class) | `server/tests/test_server.py` | Replace `build_model(["crack", "spalling"], pretrained=False)` with `DefectCNN(num_classes=2)` |
| **BLK-01** | **High** | `fastapi`, `uvicorn`, `python-multipart`, `pytest` missing in global Python 3.13.5 | Global Python env | Create `.venv` and install required packages |
| **BLK-02** | **High** | `reconstruction.router` and `reconstruction.scientific.router` are mounted in `reconstruction/dev_server.py` only, not in `server/app.py` | `server/app.py` | Mount both routers in `server/app.py` with backend owner approval |
| **BLK-03** | **High** | Isolated harnesses (`removal-lab.js`, `route-lab.js`) are not yet integrated into main `workspace.js` | `ui/src/reconstruction/workspace.js` | Wire removal & route panels cleanly into `workspace.js` |
| **BLK-04** | **Medium** | Real-world Defect CNN checkpoint (`best.pt`) and Evaluation Lab fixtures (`TC-01`–`TC-06`) are missing | `models/defect_cnn/checkpoints/`, `ui/public/fixtures/` | Acquire verified dataset / generate team fixtures |
| **BLK-05** | **Medium** | `part_a/` (acoustic localization) and `part_b/` (LP equilibrium & shoring) not merged; `/api/detect`, `/api/structural`, `/api/shoring` return `501` | `server/routes/stubs.py` | Merge teammate modules or implement SciPy LP solver |
| **BLK-06** | **Low** | PyBullet incompatible without MSVC Build Tools on Windows Py3.13 | `reconstruction/scientific/physics.py` | Keep Rapier3D (`@dimforge/rapier3d-compat@0.21.0`) as primary physics engine |

---

## 14. File Ownership and Agent Coordination

- **Frontend (`ui/`, `docs/`):** Ish (Antigravity) — safe to modify.
- **Photo-to-3D Core (`reconstruction/`):** Reconstruction module — preserve contracts; `dev_server.py` safe for local dev wiring.
- **Defect CNN (`models/defect_cnn/`):** CNN owner — **do not modify** scientific training/inference logic.
- **Main Backend (`server/`):** Shub / Backend owner — coordinate before editing `server/app.py`.
- **Schemas & Part B (`schemas/`, `fixtures/`, `part_b/`):** Sneh — not yet merged on `ish/frontend` or `feat/photo-to-3d`.

---

## 15. Remaining Implementation Roadmap

- **P0 (Mandatory for Working Prototype):**
  1. Set up Python `.venv` with `fastapi`, `uvicorn[standard]`, `python-multipart`, `pytest`, `transformers`, `timm`.
  2. Integrate `route-lab.js` / `route-panel.js` and `removal-lab.js` / `removal-playback.js` directly into `ui/src/reconstruction/workspace.js`.
  3. Mount `reconstruction.router` and `reconstruction.scientific.router` inside `server/app.py`.
  4. Fix `build_model` → `DefectCNN` in `server/tests/test_server.py`.
- **P1 (Differentiating Features):**
  5. Implement interactive image crop/masking UI for `mesh-builder.js`'s `cropRect`.
  6. Implement SciPy bounded rigid-block equilibrium (`part_b/capacity.py`) and entry/return load assessment along routes.
  7. Add `TC-01`–`TC-06` non-blind fixtures to `ui/public/fixtures/` and run end-to-end offline verification.
- **P2 (Optional):**
  8. Acquire verified concrete defect dataset to train `DefectCNN` (`best.pt` + `thresholds.json`).
  9. Revisit LAN sync (`yjs`) only after all P0/P1 items pass.

---

## 16. Exact Startup Instructions (Windows PowerShell)

> **Port Distinction:** `http://localhost:5173` is the Vite dev server (proxies `/api` → `127.0.0.1:8000`). Port `5180` was only used in an earlier temporary Photo-to-3D dev session; `ui/vite.config.js` in both workspaces is configured for `port: 5173`.

```powershell
# 1. Open the Photo-to-3D workspace (recommended)
cd C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d

# 2. Start the isolated reconstruction + scientific backend (requires fastapi + uvicorn installed)
python -m uvicorn reconstruction.dev_server:app --host 127.0.0.1 --port 8000

# 3. In a second terminal, start the frontend dev server
npm --prefix ui run dev
# Open http://localhost:5173/ (or http://localhost:5173/?mock=1 for fixture replay)

# 4. Run frontend unit tests & production build
npm --prefix ui test
npm --prefix ui run build

# 5. Run Defect CNN tests (works offline with current Python)
python -m unittest discover -s models/defect_cnn/tests -p "test_*.py" -v
```

---

## 17. Judge Demonstration Workflow

- **Currently Executable Demo:**
  1. Launch `reconstruction.dev_server:app` + `ui` (`http://localhost:5173/`).
  2. Upload a disaster-site JPG/PNG photograph → run local Depth Anything V2 Small → inspect the **AI-ESTIMATED VISIBLE-SURFACE MESH** and RGB point cloud, switch across the 8 rendering modes, adjust far-depth sky clipping, add/suggest structural slabs, and export/validate the scene JSON.
  3. Open **Evaluation Lab** to demonstrate input contract validation, `NOT COMPUTABLE` / `DATASET UNAVAILABLE` honesty, and local report export.
- **Disclosed Limitations:** Depth is `RELATIVE_ONLY` (not metres) without metric calibration; Defect CNN real-world checkpoint is unavailable (`UNKNOWN`); `part_a` localization and `part_b` LP capacity/shoring are not yet integrated.

---

## 18. Scientific Integrity Rules

1. Never fabricate scientific outputs, coordinates, Factor of Safety values, or collapse animations.
2. Never promote `RELATIVE_ONLY` photo geometry to metric geometry without explicit calibration.
3. Never treat `UNKNOWN` space as `FREE` or claim a single photograph reveals hidden cavities.
4. Never claim Rapier3D rigid-body collisions or Defect CNN visual observations determine reinforced-concrete bearing capacity.
5. Never label any slab "safe to remove" or any route "certified safe".
6. Keep all runtime execution strictly offline (zero external AI APIs, zero CDNs, zero remote fonts).

---

## 19. ANTIGRAVITY — START HERE

1. **Workspace & Branch:** Open `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d` on branch `feat/photo-to-3d`.
2. **Read First:**
   - `ui/src/reconstruction/workspace.js` & `viewer.js`
   - `reconstruction/scientific/router.py`
   - `models/defect_cnn/API_CONTRACT.md`
3. **Already Working:** Photo-to-3D depth/cloud/mesh UI (`103/103` Node tests pass), `models/defect_cnn` (`76/76` unittest pass), Rapier3D worker (`@dimforge/rapier3d-compat@0.21.0` installed), 3D A* routing & occupancy modules.
4. **Immediate Next 5 Tasks:**
   1. Fix `build_model` → `DefectCNN` in `server/tests/test_server.py`.
   2. Set up `.venv` with `fastapi`, `uvicorn[standard]`, `python-multipart`, `pytest` and run `reconstruction/scientific/tests/`.
   3. Wire `removal-lab.js` and `route-lab.js` into `ui/src/reconstruction/workspace.js` so removal simulation and 3D A* routing run inside the main Photo-to-3D workspace.
   4. Mount `reconstruction.router` and `reconstruction.scientific.router` in `server/app.py` (with backend owner approval).
   5. Run full browser verification at `1366×768` and `1920×1080` with `chrome://inspect/#remote-debugging` enabled.
5. **Acceptance Criteria for Next Milestone:** Zero `pytest` or `node --test` failures, live `POST /api/reconstruction/scientific/remove` + `/route` working end-to-end in the main `workspace.js` UI, and `npm --prefix ui run build` producing a zero-CDN `ui/dist/`.


---

## 20. Final Readiness & Structural Freeze Update (2026-12-19)

- **Structural Module Status:** **FROZEN** in `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d` (`feat/photo-to-3d`).
- **Completed & Verified Since Initial Handover:**
  1. **Real Disaster Photograph Acceptance (`FINAL_VISUAL_ACCEPTANCE_REPORT.md`):** 4 openly licensed disaster photographs (`docs/verification/real-photos/` + `IMAGE_SOURCES.md`) reconstructed locally via Depth Anything V2 Small CPU, RGB point clouds, and photo-textured meshes with `0` browser errors.
  2. **Backend `SCALE_GATE` & Scientific Integration (`FINAL_SCIENTIFIC_INTEGRATION_REPORT.md`):** Restarted `reconstruction.dev_server:app` on port `8000` with `validation.py`, `equilibrium.py`, `load_assessment.py`, and `route_structure.py`. Verified `SCALE_GATE` (`422`), `POST /equilibrium` (`102.905`), `POST /load-assessment` (`102.905` / `47.042`), `POST /route-structure` (`25 / 29` evaluated, `Segment 24` weakest `50.892` entry / `23.265` return), `POST /shoring-evaluation` (`SHORE-1` `10 kN`, `50.892 -> 57.237` entry / `23.265 -> 26.166` return), and `POST /removal` (`COL-B` `95.06 cm`, `POTENTIALLY_CRITICAL`).
  3. **Judge Demo Guide (`JUDGE_DEMO_GUIDE.md`):** Added `Load Scientific Demo Benchmark` (`SYNTH-SUPPORT`) and click-by-click 5-minute demo instructions distinguishing Original, Hypothetical Post-Removal, and Hypothetical Post-Shoring scenes.
  4. **Offline & Regression Verification:** `113 / 113` frontend unit tests pass, `npm --prefix ui run build` succeeds (`ui/dist/` contains zero external runtime URLs), and live browser verification (`1920×1080` & `1366×768`) passes with `0` console errors and `0` external requests.
- **Remaining Blockers:**
  1. **Survivor Localization & Decoy Rejection (`part_a/`):** Not yet present in `YCCE_HackKumbh-photo3d`; `/api/detect` in `server/routes/stubs.py` returns `501 NOT_COMPUTABLE`.
  2. **Defect CNN Real-World Checkpoint (`models/defect_cnn/`):** No verified `.pt` checkpoint present; `POST /api/defects` in `server/routes/defects.py` safely returns `UNKNOWN` and `slabBearingCapacity: NOT_COMPUTABLE` (`VISIBLE_OBSERVATION_ONLY`).
  3. **Unified Server Mounting & `BUG-01`:** `reconstruction` routers run on `reconstruction/dev_server.py` (port `8000`); mounting them in `server/app.py` and fixing `build_model` → `DefectCNN` in `server/tests/test_server.py` require backend/CNN owner coordination.
  4. **LAN Synchronization (`yjs` / `y-webrtc`):** Intentionally deferred (`DEFERRED`).

- **Acoustic Activation & Benchmark Recovery (2026-12-19T03:00+05:30):**
  - Restarted `reconstruction.dev_server:app` on port `8000` with `POST /api/reconstruction/scientific/acoustic/localize` active (`31 / 31` `pytest` pass).
  - Connected both **09 Site Reconstruction → Acoustic** tab (with 5 deterministic fixtures + waveform canvas + 3D sensor/cloud/ellipsoid overlay + route-target gate) and **02 Life Detection** (`Load detection fixture`) to `/api/reconstruction/scientific/acoustic/localize`, passing live browser checks at `1920×1080` and `1366×768` (`0` errors) and `115 / 115` frontend tests + `vite build` (`550 ms`).
  - Recovered `TEST_SEEDS` (`n = 900` knocks, `n = 300` decoys) benchmark in `EVAL_REPORT.md` & `ACOUSTIC_HANDOVER.md` (`3.33%` knock recall under heterogeneous velocity mismatch, `7.67%` decoy false-alarm rate, `100%` homogeneous control recall).

- **Final Team Integration (`integration/sub-surface-final`, 2026-12-19T03:55+05:30):**
  - Integrated CODEBRIM ingestion/grouped-split modules & `TRAINING_RESULTS.md` (`models/defect_cnn/codebrim*.py`), `ui/src/cnn.js` honest lifecycle label, and `server/tests/test_server.py` `BUG-01` fix (`9 / 9` `pytest` pass) from `origin/part-b-blueprint`.
  - Unified backend startup in `server/app.py` (mounts `health`, `defects`, `reconstruction`, `scientific`, `stubs`, and static `ui/dist/` on `127.0.0.1:8000` — verified `200 OK` across all endpoints).
  - `models/defect_cnn/tests`: `97 passed, 1 skipped`; `ui` tests: `115 / 115 passed`; `vite build`: `222 ms`.


## Rescue Mode handover (final sprint, 2026-12-19)

- Integration branch: `integration/sub-surface-final` now contains `feat/rescue-phase2` (see the merge commit and [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md)).
- Not merged to `main`. Teammate branches (`feat/photo-to-3d`, `codebrim-ingestion`, `part-b-*`) were not changed by this work.
- Unfinished: candidate route for operator hypotheses; in-app removal and shoring (reached via Advanced tools); defect CNN activation (checkpoint not present); LAN synchronization (no branch exists); OpenSeesPy/CivilEngPy (deferred, not installed).
- Port 8000 belongs to a teammate's server; use 8010 for isolated tests.
