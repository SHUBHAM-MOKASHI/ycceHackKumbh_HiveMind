# SUB-SURFACE: Revised Plan (PS-Aligned, Live-Metrics Only)

*Beyond the Rubble. Before the Rescue.*

This revision compares the earlier plan against the HackKumbh 2026 SDG-03 problem statement (PS). It removes every score or claim that nothing in the system would actually measure, and replaces each with a metric the application computes live, from real inputs, on the machine, in airplane mode.

## 1. Core principle: no number without provenance

Every value shown in the UI or in EVAL_REPORT.md carries one of four tags:

| Tag | Meaning | Example |
|---|---|---|
| **LIVE** | Computed by the pipeline from the current input | TDOA residual RMS, solver displacement in cm |
| **GT-REQUIRED** | Computable only if ground truth is supplied; otherwise shown as "not computable" | Localization error, keystone F1 |
| **SYNTHETIC-BENCH** | Measured on our own simulated test suite, labelled as such, with seed and N | FAR on injected decoys, error vs depth/SNR |
| **ASSUMPTION** | An engineering input the user or dataset supplied | Material strength, wave speed |

Rules:
- No hardcoded result, sample coordinate, or target figure ever appears as an outcome. Targets (0% false alarms, FoS ≥ 2.0, > 5 cm) are shown only as pass/fail checks against measured values.
- The blind files have no ground truth available to us, so we report an **estimate plus uncertainty**, never an "error". Error numbers come only from our synthetic benchmark (tagged SYNTHETIC-BENCH) or from ground truth if the organizers supply it.
- Any metric that cannot be computed shows **"Not computable: reason"**, never a placeholder.
- Every report records: run ID, timestamp, code git hash, random seeds, input file hashes, dataset versions, and a network-isolation check result.

## 2. Gap analysis: earlier plan vs the PS

### 2.1 Scores or claims with no validation behind them (removed or reframed)

| # | Item in earlier plan | Problem | Replacement (live) |
|---|---|---|---|
| 1 | Evaluation weighting 30/25/20/15/10 | Not in the PS text provided; unsourced | Removed. Replaced by the PS's actual gates and metrics (section 4) |
| 2 | "Confidence or calibrated probability" for localization | No calibration data exists, so this would be a made-up number | Report **relative likelihood** from the steered-response-power volume (normalized, labelled as such), plus LIVE residual RMS, subset-stability spread, and a bootstrap 95% uncertainty ellipsoid |
| 3 | "Probability cloud" implied by the PS UI requirement | Plan showed only one point plus an ellipse | Render the SRP/likelihood volume as a 3D cloud, legend states "relative likelihood, not probability of life" |
| 4 | "0% false alarms" with one generator file | N = 1 proves nothing; FAR = 0/1 is meaningless | Build a decoy suite (section 3.1) and report **FP/N with a 95% Clopper-Pearson upper bound** (e.g. "0/200, upper bound 1.8%"), tagged SYNTHETIC-BENCH |
| 5 | Localization error stats (mean/median/max by depth and SNR) | Blind files have no visible ground truth | Computed on our own forward-model benchmark, tagged SYNTHETIC-BENCH; real blind files show estimate and uncertainty only |
| 6 | Keystone F1 | Needs labels; plan never said where they come from | F1 computed **only** against supplied labels (GT-REQUIRED). Without them we report **cross-solver agreement** (PyBullet vs OpenSeesPy), explicitly named "agreement", not "accuracy" |
| 7 | GREEN = "lower simulated risk" with a hard 5 cm cut | A block at 4.9 cm and one at 0.2 cm look identical | Show LIVE displacement and **margin to threshold**; blocks within a computed band of 5 cm (default ±1 cm, user-adjustable, parameter sweep shown) become AMBER |
| 8 | FoS = "capacity / demand" | Capacity never defined, so any number would be arbitrary | Defined failure modes and formulas (section 3.2). FoS shown only when all inputs exist; otherwise "Not computable: missing X" |
| 9 | SNR estimate | Method unstated | Defined: band-limited event-window power ÷ noise-window power in dB, with the method and bands displayed |
| 10 | Route "validity" | No definition | LIVE checks: min clearance along path, cumulative risk, collision count (must be 0), replan result after shoring change |
| 11 | CODEBRIM defect detection treated as optional | Wrong: the PS puts defect classification in scope to downgrade strength | Moved to Priority 1 (section 3.2). Classifier accuracy reported on a **held-out CODEBRIM split** (per-class precision/recall, LIVE) |
| 12 | Demo script showing results "as expected" | Risk of staged output | Demo runs the headless evaluation live, on stage, from the supplied files |

### 2.2 PS requirements missing or under-served in the earlier plan

| PS requirement | Earlier plan | Fix |
|---|---|---|
| OpenSeesPy, PyBullet or Rapier3D | Custom `Ku = F` | Use **PyBullet** (rigid-body collapse, displacement under block removal) and **OpenSeesPy** (shoring member capacity, FoS). Custom model only as a fallback |
| Residual bearing capacity | Absent | Added as a per-block LIVE output (section 3.2) |
| "Recommended" shoring | User places supports only | Add auto-recommendation: greedy placement near critical blocks and highest-load contacts, re-evaluate until FoS ≥ 2.0 or report "not achievable with available supports" |
| Entry-hole extraction | Entry points given | Extract candidate entry holes/cavities from the 3D mesh (Open3D/Trimesh), then route |
| P2P squad sync (Yjs/Automerge over LAN) | Earlier review said to drop it | **Correction:** it is named in the PS Air-Gapped OS scope. Keep a minimal version: Yjs with a local y-websocket server, syncing operations, targets, shoring pins and keystone labels. App must still run fully on a single device |
| ObsPy, ESC-50/UrbanSound8K | Not used | ObsPy for waveform ingest; ESC-50/UrbanSound8K used as clutter for decoy training and the synthetic benchmark |
| 15 blind test cases | Treated as one positive + one decoy | Batch-run mode over all supplied cases with a per-case table |
| Air-gapped proof | Manual airplane-mode checklist | Add an automated network-isolation self-test logged into every report (section 3.4) |

## 3. Updated solution by part

### 3.1 Part A: Signal intelligence and 3D localization

**Pipeline (LIVE at every stage, all parameters visible):**
1. Ingest with ObsPy/SciPy; validate sampling rate, channels, clipping, dropouts.
2. DC removal, band-pass chosen from the measured spectrum of the positive example (the band is displayed, not hidden), notch for generator harmonics.
3. Event detection with a transparent energy/SNR detector.
4. Delay estimation: band-limited GCC-PHAT with SNR weighting. Plain PHAT degrades at -5 to -10 dB.
5. Localization two ways: (a) robust multilateration (multi-start, Huber loss, pair rejection); (b) steered-response-power grid search over the 3D volume. Report both and their disagreement distance as a LIVE consistency check.
6. Wave speed treated as a fitted parameter inside bounds, never silently fixed. The fitted value and bounds are displayed as an ASSUMPTION/fit.

**Decoy rejection (explicit rule set, each rule reported):**
- R1: TDOA residual RMS below a threshold.
- R2: Pairwise delays satisfy triangle closure.
- R3: Solution stable under sensor subsets (spread below a threshold).
- R4: Spectrum is not narrowband and harmonic like the generator (harmonic-to-noise ratio, periodicity).
- R5: Result agrees between solver (a) and SRP (b).

The UI states which rule rejected a candidate. Thresholds are set on the **synthetic training split** and then frozen before scoring the held-out split. Thresholds are never tuned on the final test.

**Synthetic benchmark (SYNTHETIC-BENCH, clearly labelled):**
- Forward model: sensor geometry from the supplied layout; wave speed drawn from a range for concrete/mud; attenuation and dispersion; multipath as simple reflections.
- Noise: ESC-50/UrbanSound8K water/engine clips, the supplied generator recording, plus synthetic floodwater noise, scaled to exact SNRs from -5 to -10 dB.
- Sweep: depth 2 to 8 m, many random positions per cell, fixed seeds.
- Decoys: generator and clutter clips at the same SNRs, with several hundred trials to make FAR bounds meaningful.
- Reports: mean/median/max error, error by depth and by SNR, detection rate, FAR with confidence bound.
- The synthetic model's limits are stated: it is not real rubble. Real-file results are reported separately.

**What the real blind files show:** candidate estimate (x, y, z), uncertainty ellipsoid, rule-by-rule decision, likelihood cloud. No error value unless ground truth is provided.

### 3.2 Part B: Structural stability, defects, bearing capacity, shoring

**Scene and model:**
- Load or reconstruct blocks (Trimesh/Open3D), with contacts, mass from density × volume, friction as an ASSUMPTION parameter set.
- Baseline settle in PyBullet; record per-block displacement.
- For each block: remove it, re-simulate to rest, compute max displacement change over the **same bodies** (matched by ID). LIVE value in cm.
- Classification: RED if above 5 cm; GREEN if below the band; AMBER if within the margin band or if the simulation did not converge or inputs are missing. Block panel shows displacement, margin, convergence flag, assumptions.
- Sensitivity check: rerun with perturbed friction/stiffness (a few samples); report how many blocks change class. This is a LIVE robustness metric and replaces any unsupported "accuracy".
- Cross-check: run a subset in OpenSeesPy as a second solver; report agreement.

**Defects to strength (PS in-scope):**
- Classify CODEBRIM defects (crack, spalling, exposed rebar, corrosion stain, efflorescence) in supplied images.
- Report per-class precision/recall on a held-out split (LIVE). If the dataset is not on the machine, the feature shows "disabled: dataset not present".
- Strength knock-down factor per defect class is an **ASSUMPTION table** with a source citation field. The UI shows original vs downgraded strength and who set it. Visible defects only adjust strength; they never override the mechanics.

**Residual bearing capacity and FoS (defined before the UI is built):**
- Failure modes evaluated: (1) shoring member axial capacity (yield and Euler buckling, via OpenSeesPy or closed-form with the member section); (2) contact bearing capacity of the supported block (downgraded strength × contact area).
- Demand: member/contact force under self-weight plus the 200 kg rescuer load (1.962 kN static), with a stated dynamic amplification factor as an ASSUMPTION (default shown, adjustable, included in the report).
- FoS = capacity ÷ demand per mode; governing FoS is the minimum. Show every mode and the governing one.
- If a section property or strength is missing: "Not computable: missing <field>". No fallback numbers.
- Pass/fail check against 2.0 is displayed next to the computed value.

**Recommended shoring:**
- Greedy search: place supports at candidate points near RED blocks and high-reaction contacts; re-solve; stop when governing FoS ≥ 2.0 or no candidates remain.
- Output: pin positions, member specs, before/after displacement and FoS, or "FoS ≥ 2.0 not achievable with the available support types".
- All results flagged "engineer review required".

**Routing:**
- Voxel grid from the mesh; entry holes extracted as open cavities connected to the surface.
- Cost = distance + risk (from RED blocks with decay radius) + clearance penalty. Minimum body-clearance is a user-set ASSUMPTION.
- LIVE outputs: path length, minimum clearance, cumulative risk, collision count (must be 0), and replan after any shoring change.
- Quality is measured over a set of generated scenes (success rate and path length vs a risk-agnostic baseline), tagged SYNTHETIC-BENCH.

### 3.3 Air-gapped Field Rescue OS

- Local backend (FastAPI) + built static frontend (Three.js), all assets bundled; no CDN fonts or scripts.
- SQLite and files for persistence; the UI reads from localhost.
- Tactical 3D view: likelihood cloud, entry holes, RED/AMBER/GREEN blocks, shoring pins, route, sensor markers.
- Squad sync: Yjs over a local y-websocket server (Priority 1.5, after core science). Shared: operation state, target estimate, shoring pins, block labels. Large waveforms stay as local files and are shared by file transfer, not CRDT.
- A single launch script starts everything.

### 3.4 Offline proof (live, not a checklist)

- On startup and at report time, the app runs a network self-test: lists active interfaces, attempts a short outbound connection to a public address and a DNS lookup, and records that they fail. The result is written into EVAL_REPORT.md.
- A dependency audit script fails the build if any frontend or backend code references an external URL.
- LAN-only mode is logged separately from airplane mode, so the report says which mode was active.

## 4. Metrics registry (what the report contains, and how each is produced)

| Metric (from the PS) | Source | Tag | Notes |
|---|---|---|---|
| 3D localization error, 15 blind cases | Organizer ground truth if provided | GT-REQUIRED | Otherwise per-case estimate and uncertainty only |
| Localization error by depth/SNR | Our simulator | SYNTHETIC-BENCH | N, seeds, noise sources listed |
| False-alarm rate on generator decoys | Supplied decoy plus injected decoy suite | LIVE + SYNTHETIC-BENCH | FP/N with 95% upper bound; real decoy result listed separately |
| Decision reason per case | Rule engine R1 to R5 | LIVE | |
| Keystone F1 | Supplied labels | GT-REQUIRED | Not shown without labels |
| Solver agreement (PyBullet vs OpenSees) | Our runs | LIVE | Named "agreement", not accuracy |
| Classification stability under perturbation | Our runs | LIVE | % of blocks that change class |
| Max displacement per block, margin to 5 cm | Solver | LIVE | |
| Residual bearing capacity per block | Defect-adjusted strength × area | LIVE (inputs ASSUMPTION) | |
| Post-shoring FoS (governing mode, all modes) | OpenSees/closed form | LIVE | Not computable if inputs missing |
| Defect classifier precision/recall | Held-out CODEBRIM split | LIVE | Disabled if dataset absent |
| Route length, clearance, risk, collisions | Planner | LIVE | |
| Network isolation result | Self-test | LIVE | |

## 5. Updated priorities

**Priority 1 (must build):** offline launch with isolation self-test; ObsPy ingest and batch runner over all blind cases; band-limited GCC-PHAT + robust solver + SRP; decoy rule engine; synthetic benchmark and decoy suite; PyBullet block-removal with RED/AMBER/GREEN; defined FoS with OpenSeesPy or closed form; recommended shoring; entry-hole extraction and risk-aware routing; tactical 3D UI with likelihood cloud; headless EVAL_REPORT generator.

**Priority 1.5:** CODEBRIM defect classifier and strength knock-down; Yjs LAN sync; OpenSees cross-check of keystone labels.

**Priority 2:** live sensor stream, role-based views, advanced collapse physics.

**Dropped from earlier stack:** IndexedDB, PWA/service worker, PyTorch, PyWavelets. Reason: not needed for the PS gates. Exception: small classifiers for CODEBRIM may use scikit-learn or a compact CNN only if dataset and hardware allow.

## 6. Updated 24-hour plan (4 people)

| Hours | Work | Output |
|---|---|---|
| 0 to 2 | Inspect files; fix coordinate convention (including z sign); define data contracts; decide solver wiring | Known formats, ARCHITECTURE.md |
| 2 to 6 | Headless pipelines first: ingest, GCC-PHAT, solvers, rule engine; PyBullet scene loader | Per-case results on blind files |
| 6 to 10 | Synthetic benchmark, decoy suite, threshold freeze; block-removal runs | SYNTHETIC-BENCH tables, keystone table |
| 10 to 14 | FoS model, shoring recommender, routing | Post-shoring FoS, route metrics |
| 14 to 18 | FastAPI + frontend integration, likelihood cloud, overlays | Full user journey on one device |
| 18 to 21 | EVAL_REPORT generator, network self-test, Yjs sync if on schedule | Report produced from a single command |
| 21 to 24 | Airplane-mode run from clean start, bug fixing, demo rehearsal | Demo |

Team split stays as before: signal and localization; structure and shoring; frontend and 3D; backend, integration, offline and reports.

## 7. Demo script (live, no staged numbers)

1. Airplane mode on; launch with one command; network self-test shows isolation.
2. Create operation; load scene.
3. Run the batch evaluation on supplied blind files; show the per-case table.
4. Open the positive case: likelihood cloud, estimate, uncertainty, rule results.
5. Open the generator decoy: show which rule rejected it; show the FAR bound from the decoy suite.
6. Click a block: removal simulation runs live; displacement and margin shown.
7. Run "recommend shoring": before/after FoS with all modes.
8. Generate route; replan after changing a support.
9. Generate EVAL_REPORT.md live and open it, with provenance tags visible.

## 8. UI wording rules

Use: possible buried-source location, candidate event, relative likelihood, potentially critical block, borderline, proposed route, not computable, engineer review required.

Avoid: confirmed person, probability of life, guaranteed safe, certified stable, accuracy (when only agreement or synthetic results exist).

## 9. Open decisions to settle in hours 0 to 2

- Do supplied files include ground truth, keystone labels, or a reference solver or model format? This decides which metrics are GT-REQUIRED versus unavailable.
- Sensor geometry, sampling rate, and units; z-axis convention.
- Material properties and support-member types available for shoring.
- Is CODEBRIM present on the machine? If not, the defect module is disabled and says so.
- Hardware limits for PyBullet runs (number of blocks times removal runs).
