# SUB-SURFACE — Acoustic Localization Technical Handover

- **Date:** 2026-12-19 (local, +05:30)
- **Workspace:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d` (`feat/photo-to-3d`)
- **Algorithm Owner:** Claude Code (`reconstruction/scientific/acoustic/*`, untouched by Antigravity)
- **Frontend Integration Owner:** Antigravity (`ui/src/detection.js`, `ui/src/reconstruction/acoustic-panel.js`, `ui/src/main.js`)

---

## 1. Architecture & Contracts

- **Pipeline (`reconstruction/scientific/acoustic/`):**
  - `waveform.py`: Band-pass filtering & STA/LTA event windowing.
  - `gcc.py`: Pairwise GCC-PHAT TDOA estimation with sub-sample parabolic refinement.
  - `localize.py`: 3D grid search (`0.10 m` coarse, `0.01 m` local refinement) at declared `assumed_speed_m_s` (`300–6000 m/s`), rules `R1_residual`, `R2_buried_inside_volume`, `R3_leave_one_sensor_out`, 500-point likelihood cloud, `sigma_m` uncertainty, and `route_target_eligibility`.
- **Live HTTP Endpoint:** `POST /api/reconstruction/scientific/acoustic/localize` (now active on `127.0.0.1:8000` via `reconstruction.dev_server:app`).
- **Frontend Modules:**
  - `ui/src/reconstruction/acoustic-panel.js` + `ui/src/reconstruction/workspace.js` (**Acoustic** tab + 3D sensor/cloud/ellipsoid overlay + route-target compatibility gate).
  - `ui/src/main.js` (**02 Life Detection** module connected to `POST /api/reconstruction/scientific/acoustic/localize` via `knock-positive.json`).
  - `ui/public/fixtures/acoustic/*.json`: 5 deterministic demo fixtures (`knock-positive`, `decoy-generator`, `diffuse-noise`, `insufficient-sensors`, `mirror-ambiguity`).

---

## 2. Verified Tests & Benchmark Summary

- **Backend `pytest` (`test_acoustic_localization.py`):** `31 / 31` passed (`40.97 s`).
- **Frontend Unit Tests (`npm --prefix ui test`):** `115 / 115` passed (`645.64 ms`).
- **Held-Out Benchmark (`TEST_SEEDS`, see `EVAL_REPORT.md`):**
  - Knocks (`n = 900`): `3.33%` recall (`30/900`), `2.209 m` median error under velocity mismatch, `2.56%` `NOT COMPUTABLE`.
  - Decoys (`n = 300`): `7.67%` false alarm rate (`23/300`; `21%` on `surface_generator`, `2%` on `buried_generator`, `0%` on `diffuse`).
  - Homogeneous control (`n = 10`): `100%` recall, `0.036 m` median error.

---

## 3. Known Limitations

1. Heterogeneous rubble velocity mismatch severely degrades recall (`3.33%` overall, `0%` below `+10 dB`) and introduces `~2.2 m` localization bias.
2. Coherent periodic surface generators still pass physics rules in `21%` of `surface_generator` trials.
3. No real-world rubble acoustic recordings have been tested.
