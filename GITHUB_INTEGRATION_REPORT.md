# SUB-SURFACE — GitHub Worktree Integration Report

- **Date:** 2026-12-19 (local, +05:30)
- **Repository URL:** `https://github.com/SHUBHAM-MOKASHI/ycceHackKumbh_HiveMind.git`
- **Original Worktree:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh` (`ish/frontend` @ `b1fc8bd`)
- **Advanced Worktree:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d` (`feat/photo-to-3d` → `integration/sub-surface-final`)
- **Protected Branch:** `main` (`01a2863`) — untouched.

---

## 1. Branches Inspected & Pushed

| Branch | Status | Commit Hash(es) | Notes |
|---|---|---|---|
| `feat/photo-to-3d` | **Pushed** (`origin/feat/photo-to-3d`) | `d3a34d6`, `9b734e3`, `13bc4b9`, `cedf5a5` | Full Photo-to-3D, SciPy LP equilibrium/shoring/route-structure, Rapier3D physics, Acoustic GCC-PHAT/TDOA, licensed photos, fixtures, & verification suites. |
| `integration/sub-surface-final` | **Pushed** (`origin/integration/sub-surface-final`) | Base `cedf5a5` + integration docs commit | Consolidated integration branch preserving all latest `feat/photo-to-3d` capabilities + `PROJECT_HANDOVER.md`. |
| `ish/frontend` | Inspected (`b1fc8bd`) | `b1fc8bd` | Ancestor work (`ui/src/layers.js`, `ui/test/interactions.test.js`) already present in `feat/photo-to-3d`. |
| `origin/part-b-blueprint`, `origin/part-b-scenes`, `origin/codebrim-ingestion` | Inspected, not merged | `af5cd6a`, `0c0b39e`, `6a59759` | Separate teammate architectures (`part_b/` + PyBullet / CODEBRIM); left unmerged to avoid schema/solver conflicts without architectural approval. |

---

## 2. Files Included & Excluded

- **Included:** `reconstruction/**`, `ui/src/**`, `ui/test/**`, `ui/public/fixtures/**`, `ui/package*.json`, `ui/index.html`, `docs/verification/**` (including 4 licensed real disaster photos & `IMAGE_SOURCES.md`), `.gitignore`, `OFFLINE_ASSETS.md`, `README.md`, `PROJECT_HANDOVER.md`, `JUDGE_DEMO_GUIDE.md`, `EVAL_REPORT.md`, and all integration/acceptance/handover reports.
- **Excluded (`.gitignore`):** `node_modules/`, `ui/dist/`, `__pycache__/`, `*.py[cod]`, `.venv/`, `**/_chrome_profile/`, `*.log`, `*.tmp`, `.env*`.
- **Large Offline Model Asset (`OFFLINE_ASSETS.md`):** `depth-anything/Depth-Anything-V2-Small-hf` (~99 MB) resides in `%USERPROFILE%\.cache\huggingface\hub\` outside the repository.

---

## 3. Verification Results on `integration/sub-surface-final`

- **Frontend Unit Tests (`npm --prefix ui test`):** **115 / 115 passed**.
- **Production Build (`npm --prefix ui run build`):** **Succeeded** (`385 ms`).
- **Live Backend (`reconstruction.dev_server:app` on `127.0.0.1:8000`):** Verified `200 OK` and live OpenAPI routes for `/api/reconstruction/depth`, `/scientific/equilibrium`, `/scientific/route-structure`, `/scientific/shoring-evaluation`, `/scientific/removal`, and `/scientific/acoustic/localize`.

---

## 4. Remaining Uncommitted Work & Blockers

- **Original worktree (`YCCE_HackKumbh`):** Left untouched (`M server/.gitignore`, `all/` temporary screenshots).
- **Remaining Blockers:** Missing real-world `DefectCNN` checkpoint (`models/defect_cnn/checkpoints/best.pt`), `server/app.py` router mounting coordination, `BUG-01` (`build_model` → `DefectCNN` in `server/tests/test_server.py`), and deferred LAN sync (`yjs`).

---

## 5. Exact Clone & Startup Commands (Windows PowerShell)

```powershell
git clone -b integration/sub-surface-final https://github.com/SHUBHAM-MOKASHI/ycceHackKumbh_HiveMind.git
cd ycceHackKumbh_HiveMind
npm --prefix ui ci
# Ensure Python venv has fastapi, uvicorn, python-multipart, torch, transformers, scipy, numpy, pillow, httpx
# Terminal 1:
python -m uvicorn reconstruction.dev_server:app --host 127.0.0.1 --port 8000
# Terminal 2:
npm --prefix ui run dev -- --port 5180 --strictPort
```

### Recommended Next Step (Pull Request to `main`)
Open a GitHub Pull Request from `integration/sub-surface-final` → `main` for team review, highlighting:
- Photo-to-3D reconstruction + 8 rendering modes + real disaster photograph acceptance
- SciPy HiGHS rigid-block LP equilibrium, entry/return loads, route-structure, shoring evaluation, and Rapier3D removal/reassessment
- Acoustic GCC-PHAT/TDOA localization + decoy rules + route-target gate
- Full offline asset inventory (`OFFLINE_ASSETS.md`) and 115/115 frontend unit tests passing.
