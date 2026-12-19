# SUB-SURFACE: Technical Risks, Assumptions and Validation Requirements

Severity: **Critical** (could void a gate or invalidate a claim) · **High** · **Medium** · **Low**.

---

## 1. Risk register

### 1.1 Schedule, integration and environment

| ID | Risk | Sev. | Evidence | Mitigation |
|---|---|---|---|---|
| R-01 | **Part A is implemented only as an uncalibrated local MVP**; real blind-file performance is unknown | Critical | `part_a/` provides GCC-PHAT, multilateration and rule gating; `/api/detect` is live | Calibrate only on a representative team-owned synthetic/dev set. Never present synthetic benchmark results as real-file recall or zero false alarms. |
| R-02 | All code is on the unmerged branch PR #1. Part B on `main` would conflict. | High | `main` is docs only | Merge first (ROADMAP 0.1) |
| R-03 | Scope versus time: the full blueprint is about 60–80 h (estimate) and the v3 freeze is 07:30 on 19 Dec | Critical | ROADMAP cut line | Follow the cut line. Report deferred items as "not implemented". |
| R-04 | Demo-machine environment: no Python on PATH, Anaconda torch fails (OpenMP clash), no Node, PyBullet Windows wheels uncertain | High | §2.3 of PROJECT_UNDERSTANDING | Clean venv. Check `pip install pybullet` early. Fallback: install MSVC Build Tools, or use a Python version that has wheels. |
| R-05 | **CODEBRIM licence is non-commercial**, with no redistribution | High | `DATASET_PLAN.md` | Confirm non-commercial use. Never commit data. Share checkpoints only as the licence allows. |
| R-06 | CODEBRIM download (8.3 GB) or CPU training takes too long | Medium | No GPU | Start first. Run a timed 1-epoch check. Use a time-budget flag (exists in `train.py`). |
| R-07 | UI normalizers expect field names that differ from the new backend output | Medium | UI built against plan contracts only | Diff each endpoint against its normalizer before implementing. Contract tests on both sides. |

### 1.2 Defect CNN

| ID | Risk | Sev. | Mitigation |
|---|---|---|---|
| R-10 | Efflorescence is missing from the canonical classes | High | Add the class (ROADMAP P0.3) |
| R-11 | Class imbalance and co-occurrence (for example rebar with corrosion) give inflated micro metrics | Medium | Report per-class and macro metrics and the co-occurrence matrix. `pos_weight` already exists. |
| R-12 | Leakage: crops from one photo or one bridge land in several splits | High | Group by source image at minimum, by structure if available. Perceptual-hash duplicate check. |
| R-13 | Small defects (hairline cracks) are lost at 128 px | Medium | Crop around boxes with a margin. Tiling at inference. Report box-size-stratified recall. |
| R-14 | Domain shift: bridge inspection photos are not collapsed-rubble photos (dust, lighting, angles) | High | State it as a limitation. No claim about rubble performance without labelled rubble images. |
| R-15 | CNN scores read as probabilities or strength | Critical | Already enforced by the contract (`FORBIDDEN_KEYS`, `strength_reduction_factor = null`). Keep it. |

### 1.3 Geometry, voids, collapse patterns

| ID | Risk | Sev. | Mitigation |
|---|---|---|---|
| R-20 | Unobserved space treated as an empty cavity | Critical | 3-state grid. UNKNOWN is never traversable by default. Cavities with a high unknown fraction are labelled UNCERTAIN. |
| R-21 | Voxel resolution creates false openings or closes real ones (aliasing at 0.1 m on 0.15–0.25 m slabs) | High | Geometry at 0.05 m, routing at 0.10 m. Resolution sweep in the benchmark. Report the voxel size with every result. |
| R-22 | OBB approximation of imported meshes overfills irregular fragments and hides voids | Medium | Flag `geometry_source`. Use convex decomposition later if needed. Never claim mesh-exact voids. |
| R-23 | V-shape interpretation is wrong (judge meant A-frame, or something else) | Medium | One parametric family produces both. Cavities are found from geometry, never placed by assumption. |
| R-24 | Generated configuration is not statically stable and slides during settle | Medium | Record `settle.converged`. Keep, reject or regenerate by explicit flag, and count rejections. |
| R-25 | Synthetic scenes are geometrically too clean (boxes only), so results flatter the algorithm | High | Add debris, perturbations and irregular scenes. State the limitation. |

### 1.4 Physics, keystones, capacity

| ID | Risk | Sev. | Mitigation |
|---|---|---|---|
| R-30 | PyBullet contact jitter and drift create false displacement | High | Control-run subtraction. Settle criterion. Solver iteration count fixed and recorded. |
| R-31 | Labels flip with timestep or friction (fragile ground truth) | High | Sensitivity runs (dt, μ). Report the flip rate. Borderline cases go AMBER. |
| R-32 | Non-determinism across machines or threads | Medium | `deterministicOverlappingPairs`, fixed seeds, a single thread per sim, and stored version strings |
| R-33 | **Model mismatch:** an LP predictor with crushing capacity versus a PyBullet reference without crushing makes F1 measure physics differences, not skill | High | Predictor for F1 uses the same physics (rigid, friction, no crushing). The crushing variant is reported separately. |
| R-34 | λ_max is unbounded or trivially large, because 1,962 N is small next to tonnes of slab, so the FoS ≥ 2 gate looks trivially met | Medium | Report that honestly with the governing mechanism. Cap and flag. Add the proportional dead+live factor and the prop modes, which are more informative. |
| R-35 | FoS reported without a defined failure mode | Critical | `fos_modes[]` with mode name, capacity, demand and inputs. NOT_COMPUTABLE when inputs are missing. |
| R-36 | Rescuer load treated as a point load at an arbitrary location | Medium | Patch centre and area are explicit inputs, shown in the UI and the report |
| R-37 | Rigid-body results mistaken for FEM or real structural safety | Critical | Tool responsibility table (SYSTEM_ARCHITECTURE §6.7). Wording rules. No "validated". |
| R-38 | Prop and material values invented to reach FoS ≥ 2 | Critical | Values come only from cited `sources.json` entries or user input. If the target is not reached, report NOT MET. |
| R-39 | Keystone sweep runtime: N blocks × 3 s of simulation × seeds × sensitivity | Medium | Multiprocessing, a cache keyed by hash, smaller N reported explicitly, demo scene precomputed |

### 1.5 Pathfinding and integration with Part A

| ID | Risk | Sev. | Mitigation |
|---|---|---|---|
| R-40 | Route passes through unknown space or diagonal corner gaps | High | UNKNOWN forbidden by default. Corner-cutting checks. Post-hoc re-sampling verification. |
| R-41 | Part A estimate lies inside solid rubble, or its uncertainty is large | High | Target region from the cloud. Report `target_offset_m`. `BREACH_REQUIRED` when unreachable. |
| R-42 | Frames of Part A sensors and Part B geometry are not registered | High | A single scene frame. Registration is an explicit input **[CONFIRM]** the field method. |
| R-43 | Rescuer clearance radius is an assumption (0.30 m from v3 §11) | Medium | Configurable, shown, and swept in the benchmark. A cited value is needed before any field claim. |

### 1.6 Offline and sync

| ID | Risk | Sev. | Mitigation |
|---|---|---|---|
| R-50 | y-webrtc or simple-peer defaults contact public signalling/ICE endpoints | High | Vite build transform removes upstream public defaults; clients require a validated LAN signaling URL and empty ICE server list. Static audit covers HTTP(S), WS(S), STUN and TURN endpoints. Airplane-mode rehearsal remains required. |
| R-51 | A dependency fetches models or data at runtime | Medium | Static runtime/build URL audit passes; it cannot detect every dynamic request. Airplane-mode rehearsal remains required. |
| R-52 | Browser tabs presented as multi-device sync | Medium | Sync MVP is implemented, but two physical devices have not been tested (v3 §12.2). |

---

## 2. Assumption register (values the system must label as ASSUMPTION)

| Assumption | Proposed default | Source status | Where used |
|---|---|---|---|
| Concrete density | 2,400 kg/m³ | Common textbook value; cite in report | masses |
| Contact friction μ | 0.7, swept 0.5–0.9 | Assumption; swept | PyBullet, LP |
| Gravity | 9.81 m/s² | standard | load 1,962 N |
| Rescuer mass | 200 kg | brief | load case |
| Rescuer load patch | user-set centre and area | **no default value**; must be entered | LP moment arm |
| Dynamic amplification | 1.0, shown, adjustable | Assumption | load case |
| Removal threshold | 5 cm | brief | keystone |
| AMBER band | ±1 cm | team proposal [CONFIRM] | keystone |
| Post-removal time T | 3 s | team proposal [CONFIRM] | keystone |
| Timestep | 1/240 s, check 1/480 s | PyBullet default; swept | physics |
| Compressive strength σc | none by default; user or cited | **must not be invented** | LP crushing mode |
| Defect strength factor | none (null) | **no calibrated source** | materials |
| Prop section and material | from a cited catalogue entry | **must be supplied** | prop modes |
| Rescuer clearance radius | 0.30 m | v3 plan; needs a citation | routing, openings |
| Voxel size | 0.05 m geometry / 0.10 m routing | engineering choice; swept | voids, routing |

---

## 3. Validation requirements

| Component | Minimum validation in this project | What would be needed for real-world use (not available) |
|---|---|---|
| Defect CNN | Held-out CODEBRIM test with grouped splits, per-class metrics | Labelled post-earthquake rubble imagery; field trials |
| Geometry and voids | Analytic V/A-frame/lean-to truth: IoU, volume error, opening detection | Real scans with surveyed voids |
| Keystone reference | Micro-scene tests; dt/μ sensitivity; determinism | Physical model tests or high-fidelity DEM/FEM comparison |
| Keystone predictor | F1 vs simulation reference on held-out seeds | The same comparison against real collapse observations |
| Capacity and FoS | Hand-calculated single-block and arch cases; prop formulas checked against textbook examples | Structural engineer review, material testing, code-based design |
| Shoring | λ and displacement before and after, recomputed | Design by a qualified engineer to USAR shoring standards |
| Routing | Blocked and sealed tests; zero-collision verification; benchmark vs shortest path | Field exercises with rescue teams |
| Offline | netcheck in Airplane Mode; clean-clone install | Hardened deployment testing |

---

## 4. Statements the project must not make

- "Detected a survivor" or "probability of life". Say: possible sound-producing source, relative likelihood.
- "Safe", "certified stable", "validated structure". Say: relatively stable under the tested simulation conditions.
- "The CNN shows the concrete has X% strength". Say: visible defect observed; strength not computable from imagery.
- "Accuracy" for simulation-agreement metrics. Say: agreement or F1 against simulation-derived labels.
- "FEM analysis" for PyBullet or the LP. Say: rigid-body simulation or lower-bound limit analysis.
- Any number without a run artefact behind it.

---

## 5. Likely failure points during the demo, and their fallbacks

| Failure | Fallback that stays honest |
|---|---|
| No trained checkpoint ready | `/api/defects` already returns `UNKNOWN: model unavailable`. Show that, not fake labels. |
| Removal sweep too slow | Precomputed frames for the demo scene, labelled as precomputed with a timestamp |
| FoS target not met | Show NOT MET and the governing mode. That is a valid result. |
| No feasible route | Show `NO_FEASIBLE_ROUTE` or `BREACH_REQUIRED` with the reason |
| Part A not ready | The router runs from a SYNTHETIC-BENCH target, clearly labelled. The stage claim is limited accordingly. |
