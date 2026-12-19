# SUB-SURFACE — Acoustic Localization Evaluation Report (Synthetic Benchmark)

- **Date:** 2026-12-19 (local, +05:30)
- **Workspace:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d`
- **Benchmark Source:** `reconstruction/scientific/acoustic/benchmark.py` (`TEST_SEEDS = 100..149`, `assumed_v = 1500.0 m/s`, `declared_clock_s = None`)
- **Raw Output Artifact:** `docs/verification/acoustic_benchmark_results.json`
- **Notice:** **ALL RESULTS BELOW ARE SYNTHETIC.** No real-world rubble dataset has been evaluated. No thresholds were tuned on `TEST_SEEDS`.

---

## 1. Held-Out Heterogeneous Rubble Benchmark (`TEST_SEEDS`, `n = 900` knocks)

Evaluated across `50` seeds × `3` depths (`2.0 m`, `5.0 m`, `8.0 m`) × `6` SNRs (`+10, +5, 0, -5, -8, -10 dB`) with heterogeneous velocity mismatch, sensor jitter, and clock jitter:

| Metric | Measured Result | 95% Clopper-Pearson CI | Notes |
|---|---:|---|---|
| **Recall (`SURVIVOR CANDIDATE`)** | `30 / 900` (**3.33%**) | `[2.26%, 4.72%]` | All 30 detections occurred at `10 dB` SNR, `2.0 m` depth |
| **Missed / Sub-Threshold (`NO SOURCE`)** | `727 / 900` (**80.78%**) | — | `127/150` at `5 dB`; `150/150` at `0, -5, -8, -10 dB` |
| **Rejected by Rules (`DECOY REJECTED`)** | `120 / 900` (**13.33%**) | — | `R3_leave_one_sensor_out`: 120, `R2`: 94, `R1`: 40 |
| **Refused (`NOT COMPUTABLE`)** | `23 / 900` (**2.56%**) | — | Insufficient valid TDOA pairs |
| **Localization Error (`n = 30`)** | Mean `2.133 m` · Median `2.209 m` | — | p90 `2.522 m`, Max `3.085 m` (velocity mismatch bias) |

---

## 2. Decoy Rejection Benchmark (`TEST_SEEDS`, `n = 300` decoys)

| Decoy Kind | Sample Size (`n`) | False Alarms (`SURVIVOR CANDIDATE`) | False Alarm Rate | 95% CI | Breakdown (`DECOY REJECTED` / `NO SOURCE`) |
|---|---:|---:|---:|---|---|
| `diffuse` | `100` | `0` | **0.00%** | `[0.00%, 3.62%]` | `0` / `100` |
| `surface_generator` | `100` | `21` | **21.00%** | `[13.49%, 30.29%]` | `29` / `50` |
| `buried_generator` | `100` | `2` | **2.00%** | `[0.24%, 7.04%]` | `48` / `50` |
| **All Decoys Combined** | **`300`** | **`23`** | **7.67%** | `[4.92%, 11.28%]` | — |

---

## 3. Homogeneous Control (`n = 10`, `homogeneous_v = 1500 m/s`, `depth = 5 m`, `SNR = 10 dB`)

- **Recall:** `10 / 10` (**100.0%**, 95% CI `[69.15%, 100.0%]`)
- **Localization Error:** Mean `0.051 m`, Median `0.036 m`, p90 `0.115 m`, Max `0.152 m`
- **Honesty Note:** Homogeneous single-velocity control accuracy (`~3.6 cm` at `5 m` / `~1.1 mm` ideal) does **not** represent heterogeneous rubble localization accuracy (`2.209 m` median error above).


## Rescue Mode verification (final sprint, 2026-12-19)

Executed results only. Full detail is in [FINAL_COMPLETION_REPORT.md](FINAL_COMPLETION_REPORT.md).

- Backend: `pytest server/tests reconstruction models/defect_cnn/tests` → 389 passed, 3 skipped, 0 failed.
- Frontend: `node --test test/*.test.js` → 142 pass, 0 fail. `vite build` succeeds.
- Browser (Chrome, port 8010): 17/17 checks pass, 0 console errors, 0 bad responses, 0 external requests.
- Synthetic benchmark (slab on piers, rigid-block): 8,493.7 kg additional at 200 kg; 8,343.7 kg at 350 kg (synthetic, not a site measurement).
- Operator hypothesis (backend): consistent slab-on-column → OK, entry multiplier 17.98; floating slab → INFEASIBLE; missing mass → NOT_COMPUTABLE.
- Not evaluated in this sprint: candidate route for operator hypotheses, critical-block removal and shoring on operator scenes, CNN (MODEL UNAVAILABLE), new acoustic experiments. Acoustic figures above are the earlier reported numbers and were not re-run.
