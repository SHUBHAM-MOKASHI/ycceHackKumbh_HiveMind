# SUB-SURFACE — 5-Minute Judge Demonstration Guide

- **Frontend URL:** `http://localhost:5180/` → click **09 Site Reconstruction**
- **Backend URL:** `http://127.0.0.1:8000` (`reconstruction.dev_server:app`)

---

## Scene State Distinction (Important for Judges)

The toolbar **Intervention comparison state** selector explicitly separates three independent states:
1. **State: Original Scene** — Intact modeled scene (`SYNTH-SUPPORT`, `COL-A` + `COL-B` + `SLAB`).
2. **State: Hypothetical Post-Removal** — Final settled Rapier3D poses after removing `COL-B` (`POTENTIALLY_CRITICAL`, `95.06 cm` displacement).
3. **State: Hypothetical Post-Shoring** — Intact scene augmented with an operator-defined support (`SHORE-1`, `10 kN` capacity) under `SLAB`. **Shoring is evaluated against the intact baseline scene and never implies reversing a post-removal collapse.**

---

## Part 1 — Offline Photo-to-3D Disaster Site Digital Twin (~90 seconds)

1. In **Stage 1 · Source photographs**, click **Browse files** and select `docs/verification/real-photos/02-leanto-collapse-hualien-2024.jpg`.
2. In **Stage 2 · Reconstruct**, click **Run depth & point cloud**.
3. Switch the view selector to **Split: Photo | 3D** to compare the original photograph with the **AI-ESTIMATED VISIBLE-SURFACE MESH** and RGB point cloud.
4. Click through **Photo Realism**, **Point Cloud**, **Depth**, **Hybrid**, and **Wireframe**; test **Maximize 3D** / **Restore Panels** and the floating camera toolbar.
5. Point out `SCALE: RELATIVE_ONLY · distances are relative, not metres` (metric engines refuse uncalibrated photo geometry via `SCALE_GATE`).

---

## Part 2 — Deterministic Scientific Benchmark Workflow (~3 minutes)

1. In **Stage 4 · Scientific inputs**, click **Load Scientific Demo Benchmark** (loads `SYNTH-SUPPORT` and prefills route, load, contact-limit, `SHORE-1`, and `COL-B` inputs).
2. In the **Rescue routes** tab (`State: Original Scene`):
   - Click **Compute initial equilibrium (LP)** → `OK · λ = 102.905 (COMPRESSIVE_CONTACT_LIMIT)`.
   - Click **Evaluate entry & return loads** → `Entry (80 kg) λ = 102.905 · Return (175 kg) λ = 47.042 · More limiting: return`.
   - Click **Compute candidate routes** → displays the 3D A* candidate path.
   - Click **Assess route structure (LP)** → displays `PARTIALLY_EVALUATED` (`25 / 29` teal evaluated segments, `4` grey `NOT_COMPUTABLE` segments off the slab edge) and highlights **Segment 24** in amber (`λ = 23.265` for the `175 kg` return load; `50.892` when evaluating `80 kg` entry-only).
3. In the **Shoring** tab (`State: Hypothetical Post-Shoring`):
   - Click **Evaluate hypothetical shoring** (`SHORE-1`, `10000 N` under `SLAB`) → `ACCEPTED (ACCEPTED_FOR_EVALUATION)`, before `λ = 23.27` → after `λ = 26.17` (`+2.901` for `entry+return`; `50.892` → `57.237`, `+6.345` for `entry`-only).
   - Switch the toolbar selector to **State: Hypothetical Post-Shoring** to inspect `SHORE-1` in 3D.
   - *(Optional refusal check)*: Clear capacity or set `top_z = 1.5` to show `WITHHELD (unbounded support)` or `REFUSED (NO_CONTACT_WITH_MEMBER)`.
4. In the **Block removal** tab (`State: Hypothetical Post-Removal`):
   - Confirm `COL-B` is selected and click **Simulate removal** → `POTENTIALLY_CRITICAL`, `95.06 cm` max displacement (`COL-A, SLAB` affected).
   - Click **Play** / scrub the timeline slider over recorded Rapier3D frames, then click **Reassess structural LP after removal** and switch to **State: Hypothetical Post-Removal**.
5. In **Scene revision & export**, click **Export evidence report (.md)** to export the revision-verified Markdown report.


---

## Part 3 — Acoustic Survivor-Source Localization Demo (~60 seconds)

1. Open the **Acoustic** tab in **09 Site Reconstruction** (or **02 Life Detection** → **Load detection fixture**).
2. Select `SYNTHETIC: Buried knock source (10 dB)` → click **Load Acoustic Demo** → inspect the 5 cyan sensor cones, search-volume bounds, and real waveform traces.
3. Click **Run acoustic localization** → observes `SURVIVOR CANDIDATE (CANDIDATE_CONSISTENT)`, uncertainty ellipsoid, and 500-point likelihood cloud. *(Note: candidate never confirms a person; ideal homogeneous accuracy does not apply to real rubble.)*
4. Switch the selector to `Surface generator decoy` (`DECOY REJECTED`), `Diffuse noise` (`NO SOURCE`), `Insufficient sensors` (`INSUFFICIENT_SENSORS`), and `Cross-plane mirror ambiguity` (`MIRROR_AMBIGUITY`) to demonstrate honest refusal and decoy rejection.


## Rescue Mode demo paths (final sprint, 2026-12-19)

**Demo A: real photograph (operator-assisted, NOT the photographed structure).**
1. Upload the real disaster photo, click Analyze Disaster Site (offline depth and point cloud, relative units).
2. Calibrate: pick two points on the 3D view, enter the measured distance you actually have. The scale is OPERATOR-ESTIMATED.
3. Annotate blocks (dimensions, centre, mass, friction, contact limit). Invalid support contacts turn red and block the run.
4. Run the hypothesis. Missing inputs show NOT COMPUTABLE with the reasons.

**Demo B: labelled synthetic benchmark.** Use "Use the labelled synthetic demo site". It shows the modelled 200 kg additional-capacity result, the candidate route (labelled candidate, never safe), and the Advanced tools card. Removal and shoring run inside Advanced Mode.

Never present the synthetic numbers as measurements of a real site.
