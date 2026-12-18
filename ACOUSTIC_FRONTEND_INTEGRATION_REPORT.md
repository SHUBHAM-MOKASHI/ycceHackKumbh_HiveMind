# SUB-SURFACE — Acoustic Localization Frontend Integration Report

- **Date:** 2026-12-19 (local, +05:30)
- **Workspace:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d`
- **Branch:** `feat/photo-to-3d` (HEAD `d774e9a`, uncommitted work preserved)
- **Frontend URL:** `http://localhost:5180/`
- **Backend URL:** `http://127.0.0.1:8000` (`reconstruction.dev_server:app`, restarted with `/acoustic/localize` active)
- **Git:** Nothing committed, pushed, merged, reset, or stashed.

---

## 1. Live Backend Activation & OpenAPI Verification

- Confirmed `PID 20156` / `24228` on port `8000` were only the stale `uvicorn` server (no active benchmark process).
- Restarted `reconstruction.dev_server:app` using `C:\Users\Shubham\.venvs\subsurface-recon\Scripts\python.exe`.
- Verified via `GET /openapi.json` that `/api/reconstruction/scientific/acoustic/localize`, `/route-structure`, and `/shoring-evaluation` are all live.

---

## 2. Live Browser Verification (`1920×1080` & `1366×768` at `http://localhost:5180/`)

All 5 deterministic fixtures under `ui/public/fixtures/acoustic/` executed live against `POST /api/reconstruction/scientific/acoustic/localize` with **`0` browser errors** at both `1920×1080` and `1366×768`:

| Fixture | Observed Live Decision & Code | Route Target Gate |
|---|---|---|
| `knock-positive.json` | `SURVIVOR CANDIDATE (CANDIDATE_CONSISTENT)` | Eligible when `frame = scene:<id>`, metric scale, & inside bounds |
| `decoy-generator.json` | `DECOY REJECTED (RULES_FAILED: R2, R3)` | Blocked |
| `diffuse-noise.json` | `NO SOURCE (NO_EVENT)` | Blocked |
| `insufficient-sensors.json` | `NOT COMPUTABLE (INSUFFICIENT_SENSORS)` | Blocked |
| `mirror-ambiguity.json` | `NOT COMPUTABLE (MIRROR_AMBIGUITY)` | Blocked |

- **Unified Detection (`02 Life Detection`):** Wired `handleLoadDetectionFixture` in `ui/src/main.js` to call `POST /api/reconstruction/scientific/acoustic/localize` with `/fixtures/acoustic/knock-positive.json` instead of failing on the obsolete `501` stub.
- **Screenshots:** Saved under `docs/verification/acoustic-demo/`.

---

## 3. Automated Checks

- **Acoustic Backend `pytest` (`test_acoustic_localization.py`):** **31 / 31 passed** (`40.97 s`).
- **Frontend Unit Tests (`npm --prefix ui test`):** **115 / 115 passed** (`645.64 ms`).
- **Production Build (`npm --prefix ui run build`):** **Succeeded** (`550 ms`).
- **Benchmark Results:** See `EVAL_REPORT.md` and `ACOUSTIC_HANDOVER.md`.
