# SUB-SURFACE — Final Scientific Frontend Integration Report

- **Date:** 2026-12-19 (local, +05:30)
- **Workspace:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d`
- **Branch:** `feat/photo-to-3d` (HEAD `d774e9a`, uncommitted work preserved)
- **Frontend URL:** `http://localhost:5180/` (Site Reconstruction workspace, module `09`)
- **Backend URL:** `http://127.0.0.1:8000` (`reconstruction.dev_server:app`)
- **Git:** Nothing committed, pushed, merged, reset, or stashed.

---

## 1. Benchmark & Multiplier Reconciliation (`50.892` vs `23.265`)

Verified directly against `POST /api/reconstruction/scientific/route-structure` on `SYNTH-SUPPORT`:
- **`entry` only (`80 kg`):** Weakest evaluated segment = **Segment 24** (`waypoint 40`), `λ = 50.8923` (`COMPRESSIVE_CONTACT_LIMIT`).
- **`entry` (`80 kg`) + `return` (`175 kg`: `80 kg` rescuer + `70 kg` victim + `25 kg` stretcher):** Weakest evaluated segment = **Segment 24**, `configuration = "return"`, `λ = 23.2651` (`50.8923 × 80 / 175 = 23.2651`).
- Both results are exact solutions of the same linear program under different load configurations.

---

## 2. Complete Post-Shoring Verification (`SHORE-1`, `10000 N`)

Verified end-to-end against the live backend (`http://127.0.0.1:8000`):
- **`POST /shoring-evaluation` (`entry` 80 kg only):** `ACCEPTED (ACCEPTED_FOR_EVALUATION)` · before weakest `λ = 50.8923` → after `λ = 57.2374` (`Δλ = +6.3450`).
- **`POST /shoring-evaluation` (`entry` 80 kg + `return` 175 kg):** `ACCEPTED (ACCEPTED_FOR_EVALUATION)` · before weakest `λ = 23.2651` → after `λ = 26.1657` (`Δλ = +2.9006`).
- **Post-shoring `hypothetical_scene` (`scene_revision: 1`, `SHORE-1|SLAB = 10000 N`):**
  - `POST /equilibrium` (centred `80 kg`): `OK · λ = 115.6473 · COMPRESSIVE_CONTACT_LIMIT` (up from `102.9052` intact).
  - `POST /route-structure` (`entry` `80 kg`): `PARTIALLY_EVALUATED · weakest Segment 24 = 57.2374`.

---

## 3. Live Browser & Evidence Report Verification

- **Live Browser (`1920×1080` and `1366×768` at `http://localhost:5180/`):**
  - `POST /equilibrium`: `OK · λ = 102.905 · COMPRESSIVE_CONTACT_LIMIT`
  - `POST /load-assessment`: `Entry (80 kg) λ = 102.905 · Return (175 kg) λ = 47.042 · More limiting: return`
  - `POST /route-structure`: `PARTIALLY_EVALUATED · 25 / 29 evaluated · 4 NOT_COMPUTABLE · Weakest: Segment 24 @ (5.15, 2.05), λ = 23.265`
  - `POST /removal` (`COL-B`): `POTENTIALLY_CRITICAL · 95.06 cm · Affected: COL-A, SLAB`
  - `0` browser errors at both resolutions; screenshots saved in `docs/verification/scientific-demo/`.
- **Evidence Report (`buildEvidenceReport` in `ui/src/reconstruction/report.js`):**
  - Verified that `scene_revision = 1` exports `GEOMETRIC_CANDIDATE (scene revision 1)`, `23.27`, `95.06 cm`, `10000 N`, and `26.17`, and that advancing `contract.scene_revision` to `2` excludes all stale `revision = 1` results.

---

## 4. Automated Checks

- **Frontend Unit Tests (`npm --prefix ui test`):** **113 / 113 passed** (`0` failed, `0` skipped, `561.69 ms`).
- **Production Build (`npm --prefix ui run build`):** **Succeeded** (`544 ms`).
- **Freeze Status:** Structural feature development in `YCCE_HackKumbh-photo3d` is now frozen.
