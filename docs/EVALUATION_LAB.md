# Offline Test & Evaluation Lab (`ui/src/lab/`)

> **Status (Step L):** Frontend Evaluation Lab, Local Validation, Batch Runner (with Cancel), Unified Results, 3D Handoff, and Offline Exports Implemented; Awaiting Teammate Schemas, Fixtures, and FastAPI Backend

---

## 1. Dependency Inventory Matrix (`ish/frontend`)

| Dependency | Owner | Status | Notes |
|---|---|---|---|
| **Frontend 3D Console & Lab** (`ui/src/`) | Ish | **Available, Integrated, Unit/Mock-Tested** | Steps A–K + Step L Lab UI, Three.js layers, Canvas waveforms, offline exports |
| **Shared Schemas** (`schemas/*.schema.json`) | Sneh | **Missing** | Not yet merged on `ish/frontend`; frontend uses documented contracts in `ISH.md` / `SHUB.md` / `SNEH.md` |
| **FastAPI Backend** (`server/`) | Shub | **Missing / Blocked** | Not yet merged on `ish/frontend`; `/api/*` endpoints return `BACKEND UNAVAILABLE` locally |
| **Detection Engine** (`part_a/`) | Shub / Sneh | **Missing / Blocked** | `POST /api/detect` wired in `ui/src/api.js`; engine readiness `NOT VERIFIED` until backend runs |
| **Structural & Shoring Engine** (`part_b/`) | Sneh | **Missing / Blocked** | `POST /api/structural`, `POST /api/shoring`, `POST /api/remove` wired in `ui/src/api.js` |
| **Routing Engine** (`routing/`) | Shub | **Missing / Blocked** | `POST /api/route` wired in `ui/src/api.js` |
| **Synthetic Waveform Generator** (`part_a/synth.py`) | Sneh | **Missing / Blocked** | No `/api/synth` endpoint in shared API contract; Manual Builder execution disabled |
| **Preloaded Fixtures** (`ui/public/fixtures/`) | Sneh | **Missing** | Only `.gitkeep` present; `0 / 6` predefined datasets (`TC-01`–`TC-06`) available |

---

## 2. Six Predefined Test Cases (`TC-01` – `TC-06`)

| Test ID | Scenario | Required Datasets | Required Endpoints | Current Readiness |
|---|---|---|---|---|
| `TC-01` | Shallow buried source (2 m, -5 dB SNR) | `tc01_detection_input.json`, `scene.json` | `POST /api/detect` | `PENDING PREREQUISITES` (`DATASET UNAVAILABLE`) |
| `TC-02` | Deep buried source (5 m, -8 dB SNR) | `tc02_detection_input.json`, `scene.json` | `POST /api/detect` | `PENDING PREREQUISITES` (`DATASET UNAVAILABLE`) |
| `TC-03` | Extreme depth (8 m, -10 dB SNR, floodwater) | `tc03_detection_input.json`, `scene.json` | `POST /api/detect` | `PENDING PREREQUISITES` (`DATASET UNAVAILABLE`) |
| `TC-04` | Empty rubble with generator decoy | `tc04_decoy_input.json`, `scene.json` | `POST /api/detect` | `PENDING PREREQUISITES` (`DATASET UNAVAILABLE`) |
| `TC-05` | Sensor failure & uncertain positions | `tc05_sensor_failure_input.json`, `scene.json` | `POST /api/detect` | `PENDING PREREQUISITES` (`DATASET UNAVAILABLE`) |
| `TC-06` | Keystone removal, shoring & 200 kg load | `scene.json`, `structural.json`, `removal.json` | `POST /api/remove`, `POST /api/shoring` | `PENDING PREREQUISITES` (`DATASET UNAVAILABLE`) |

---

## 3. Contract Reconciliation Notes

- **Temporary Limitation:** Because `schemas/` is not yet present on `ish/frontend`, frontend normalizers (`contracts.js`, `removal.js`, `detection.js`, `structural.js`, `routing.js`) validate documented fields permissively and will be strictly reconciled once Sneh merges `schemas/*.schema.json`.
- **Execution Mode vs. Input Provenance:** Kept strictly separate (`LIVE COMPUTATION` | `FIXTURE REPLAY` | `NOT EXECUTED` vs. `SYNTHETIC-BENCH` | `JUDGE UPLOAD` | `TEAM BENCHMARK` | `LIVE SENSOR INPUT` | `UNKNOWN`).
- **Ground-Truth Isolation:** Ground-truth files uploaded in **Upload Custom Test** are parsed locally in-browser for Euclidean error evaluation only and are **never** appended to `FormData` sent to `POST /api/detect`.

---

## 4. Local Offline Exports

- **JSON (`subsurface-eval-results.json`):** Includes `schema_version`, `software_version`, `generated_at`, `environment`, `limitations`, and full `runs[]`.
- **CSV (`subsurface-eval-metrics.csv`):** RFC-4180 CSV with `execution_mode`, `provenance`, `status`, `decision`, `euclidean_error_m` (`NOT EVALUATED` when ground truth absent), structural, and routing metrics.
- **Markdown (`EVAL_REPORT.md` download):** Standalone summary & detailed run log; never overwrites the repository's official `EVAL_REPORT.md`.
