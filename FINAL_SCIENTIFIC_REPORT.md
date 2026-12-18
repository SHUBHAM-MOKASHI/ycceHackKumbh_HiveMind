# SUB-SURFACE — Final Scientific Engine Report (consolidated)

- **Date:** 2026-12-19
- **Workspace:** `C:\Users\Shubham\OneDrive\Desktop\YCCE_HackKumbh-photo3d`, branch `feat/photo-to-3d`, HEAD `d774e9a`
- **Git:** nothing committed, pushed, merged, reset or stashed. `reconstruction/` is untracked as a whole (see §10). No new dependencies: SciPy 1.18.1 (HiGHS) and the existing Rapier worker.
- **Scope:** rigid-block, simplified prototype. Every result is hypothetical unless the scene is a synthetic benchmark. Nothing here is a safety classification, a Factor of Safety, a capacity claim or a recommendation.

This document replaces all earlier versions. Where an earlier draft disagreed with the code, the code and the measured runs below are correct.

---

## 0. Status (latest implementation)

| Area | Status |
|---|---|
| 1. Validation gate | Done. Refuses relative/unsafe modes before any metric result. |
| 2. Rigid-block equilibrium (LP) | Done. Four-corner contacts, group compressive limits, middle-third bearing rule (approved). |
| 3. Entry and return load assessment | Done. Each configuration evaluated separately. |
| 4. Route-based structural assessment | Done. A* samples are mapped to one explicit supporting surface, or `NOT_COMPUTABLE`. |
| 5. Post-removal reassessment | Done. Structural and geometric before/after, as modelled values. |
| 5. Hypothetical shoring | Done as evaluation of explicit candidates only. Undeclared capacity is withheld (never a finite gain). |
| 6. Frontend | **Not changed by me.** Antigravity owns integration. Contracts in §5 and handover in §6. |
| Verification workflow | Done on one deterministic benchmark (`test_scientific_workflow.py`, §4.4). |

### Test results (measured)
- **Full regression** (`pytest reconstruction`, run once): **241 passed, 2 skipped, 0 failed** (364 s, exit 0).
  - Skipped (both pre-existing, unrelated): `test_physics_benchmarks_api.py:76` (optional PyBullet adapter not installed); `test_pipeline.py:308` (needs `SUBSURFACE_TEST_IMAGE`, a legitimate local photograph, none present).
- **Re-run after the final edits:** the full regression ran before three small edits and before the workflow suite was added. Those edits were in `route_structure.py` (shoring provenance, hypothetical scene field, withholding of undeclared post-shoring multipliers) and `router.py` (removal `change` block). The affected scientific suites were re-run: **115 passed, 0 failed** (`test_scientific_workflow.py`, `test_shoring_and_reassessment.py`, `test_route_structure.py`, `test_load_assessment_api.py`, `test_equilibrium_analytic.py`, `test_metric_gate_api.py`). The workflow suite itself (10 tests) was added after the full run and is included in those 115. A second full regression was not run, as instructed.
- **Not run:** `server/tests` (its last measured state was one pre-existing failure, `build_model` import, BUG-01, owned by the backend/CNN owners; not changed here).

---

## 1. Validation gate (Priority 1)

`reconstruction/scientific/validation.py` runs before every metric capability. It refuses:
- relative visual reconstruction (`MODE_GATE`);
- scale other than `OPERATOR_ESTIMATED` in metric modes (`SCALE_GATE`);
- non-metre units (`UNITS_GATE`);
- provenance not allowed for the mode (`PROVENANCE_GATE`). Metric modes accept `OPERATOR_DEFINED`; synthetic accepts `SYNTHETIC_BENCHMARK`. AI-estimated geometry is never metric;
- verified measured scenes, always refused in this build (`VERIFIED_SCENE_UNAVAILABLE`);
- a mismatched `expected_scene_id` (409 `SCENE_IDENTITY_MISMATCH`) or stale revision (409 `STALE_SCENE_REVISION`).

A scale reference never upgrades provenance.

---

## 2. Rigid-block equilibrium (`equilibrium.py`)

**Solver:** `scipy.optimize.linprog`, HiGHS.

### 2.1 Formulation
- Unknowns per contact: unilateral normal force `f >= 0`, tangential `t1, t2`; plus multiplier `lambda >= 0`.
- Each movable body: three force and three moment equilibrium rows about its centre of mass. Self-weight `m g`, `g = 9.81 m/s^2`.
- Each configuration's loads scale with `lambda`. Maximise `lambda`.
- Friction: inscribed diamond `|t1| + |t2| <= mu f`. Conservative against the Coulomb cone.
- **Compressive limit (where declared):** the SUM of an interface's normal forces `<= F_max`. An interface is a *group* (for example one column-to-slab face).
- **Middle-third bearing rule (approved):** for each interface with more than one contact point, the resultant of its normal forces lies within the middle third of its footprint. This is a stated no-tension bearing model. It is not a measured pressure distribution.
- Equality rows are normalised for conditioning. Residuals are checked on unscaled rows.

### 2.2 Four-corner contact approximation (approved)
- Each interface contributes the four corners of its plan-view face overlap (ground: the body's footprint corners at z = 0). Each corner is one LP contact, id `pair#i`, sharing the pair's group and limit.
- Why not one point: a single point at a column centroid cannot resist a 0.05 m eccentricity with normal forces alone. The model then needs friction and the multiplier collapses to zero. This was the first route-benchmark failure. Corners plus the middle-third rule remove it.
- Rapier supplies the contact pairs and normal forces as a **cross-check** only. Its settled positions (sub-mm offsets) make the rigid system inconsistent, so they are not used as contact points.

### 2.3 Outcomes
| Status | Meaning |
|---|---|
| `OK` | Bounded maximum found. Multiplier, limiting mode and active constraints reported. |
| `INFEASIBLE` | No `lambda >= 0` satisfies equilibrium (includes a movable body with no contact). |
| `UNBOUNDED` | Nothing bounds the multiplier. **No value is reported.** |
| `NUMERICAL_INVALID` | Residuals above `1e-6` relative. Rejected, not reported. |
| `NOT_COMPUTABLE` | Missing mass, friction or the Rapier engine. Nothing is invented. |

### 2.4 Limiting mode
`COMPRESSIVE_CONTACT_LIMIT`, `BEARING_RESULTANT_LIMIT` (middle-third eccentricity), `SLIDING_FRICTION_LIMIT`, or `CONTACT_SEPARATION` (a contact about to lose compression, the rigid overturning mechanism). Friction, compressive and bearing rows count only where the contact carries load.

### 2.5 What is NOT reported
- No reinforced-concrete capacity, bending, shear, punching or fracture.
- No conventional Factor of Safety.
- No bearing capacity without a declared compressive limit. The response is `NOT_COMPUTABLE` with no number.

---

## 3. Entry and return load assessment

- Each configuration (entry, return) is evaluated **separately** against the same contact model. The full rescue load is never applied to all objects at once.
- Each load: explicit `id`, `role`, `block_id`, `position_m`, `mass_kg`. Position must lie inside the named movable body (tolerance 1 mm), else `INVALID_LOAD_POSITION`.
- Mass must be a positive finite number. Mirrors `ui/src/structural.js` `validateRescuerMassKg`. The frontend's 200 kg default is **not** used. Non-finite values, booleans and strings are refused (`INVALID_LOAD`).
- A multiplier below 1 means that configuration is not supported at its stated magnitude.
- Configurations are never summed.

---

## 4. Route-based structural assessment, reassessment and shoring

### 4.1 Route to surface mapping (`route_structure.py`)
- A route sample `(x, y, walking_z)` is supported only if **exactly one** movable object has its top at `walking_z` (tolerance 0.02 m) and its plan footprint contains `(x, y)`.
- Ground walking surface: `NOT_COMPUTABLE` (the ground is not a structural member).
- Two or more overlapping supports: `NOT_COMPUTABLE` ("ambiguous"). No choice is made.
- No support under the sample: `NOT_COMPUTABLE` ("No explicitly modelled supporting surface at the walking height under this sample").
- The contact model is built once per scene revision and cached (`context_for`, key = revision and content). Reused across samples and configurations.

### 4.2 Outcomes
- Sample: `EVALUATED`, `INFEASIBLE_AT_SAMPLE`, or `NOT_COMPUTABLE` (with reason).
- Route: `FULLY_EVALUATED`, `PARTIALLY_EVALUATED`, or `NOT_ASSESSED`. **A route is never labelled safe.**
- **Weakest evaluated segment:** the evaluated sample with the lowest multiplier over its configurations.
- Comparison table: routes side by side (length, minimum clearance, route status, weakest multiplier). No ranking and no safety label.
- Without a declared compressive limit, a central sample is `UNBOUNDED` and reported as `NOT_COMPUTABLE`. Only the eccentricity rule bounds a sample, and then it is reported as `BEARING_RESULTANT_LIMIT`, never as capacity.

### 4.3 Post-removal reassessment
- Flow: hypothetical removal (Rapier, `removal.simulate_removal`) → hypothetical scene (`reassessment.hypothetical_contract`) → route structure on the original and hypothetical scene, same routes and configurations.
- Limits for removed objects are dropped (`filter_limits`); the others are kept.
- The existing `/removal/reassess` is unchanged.
- `change` reports before and after weakest multipliers, the route statuses before and after, and `after_reason` when no segment is evaluated. It is a modelled value, not a safety classification.

### 4.4 Hypothetical shoring
- **Candidates must be explicit:** `{id, x_m, y_m, width_m, depth_m, top_z_m, member_id, friction, capacity_N?}`. The tool never proposes or searches for placements. Maximum 10 per request.
- **Geometric admissibility, each with its own refusal code:** `INVALID_INPUT`; `OUTSIDE_BOUNDS`; `NO_CONTACT_WITH_MEMBER` (top meets the member underside within 0.02 m and the footprint overlaps the member in plan); `COLLISION` (with an existing object); `OBSTRUCTS_BASELINE_ROUTE` (a baseline waypoint lies within the support's vertical band and within the clearance radius of its footprint).
- An accepted candidate becomes a fixed `proposed_support` in a **new** scene revision, with provenance matching the scene's mode. The original scene is not modified. The hypothetical scene is returned as `hypothetical_scene` so the client can re-run equilibrium and routes on it.
- **Declared capacity** becomes a contact limit on `"<candidate id>|<member id>"`, which the client passes back in `contact_limits`.
- **Undeclared capacity (rule enforced in code and tests):** the solver would treat the support as unbounded, so the response withholds every finite claim:
  - `support_capacity.status = NOT_DECLARED`;
  - `structural_after = {status: WITHHELD}`, with no multiplier;
  - `modelled_change_in_weakest_multiplier = null`;
  - `unbounded_support_gain_withheld = true`;
  - excluded from `ranking_by_modelled_change`.
- Ordering among declared candidates is by modelled change only. It is **not** a safety ranking.

### 4.5 Benchmark and closed forms
Synthetic slab (2400 kg, centre (3, 2), top z = 2.2 m) on two 800 kg columns at x = 1 and x = 5 (0.4 m square, top z = 2.0 m), ground contacts 60 kN each, walking surface z = 2.2 m.

- `LR = 60000 - 800 g` (slab reaction available per column). `W = 2400 g`. `a = 2 m`. `h = 0.4/6 m`. `P = m g`.
- Total bound: `(2 LR - W)/P`. Eccentric bound: `(2 a LR - W (a - h)) / (P (|e| + a - h))`.
- Solver: `lambda(e) = min` of the two. Matches to relative 1e-4 for every evaluated sample (`test_route_structure.py`).
- Centre sample, 80 kg rescuer: **102.905**.
- The route's 0.05 m y-offset (voxel centres) does not change the result.

### 4.6 Deterministic end-to-end workflow (`test_scientific_workflow.py`, 10 tests, all passing)
Run on the one synthetic benchmark above, each step through the HTTP API using the previous step's output:

| Step | Endpoint | Measured result |
|---|---|---|
| 1. Initial equilibrium (80 kg rescuer, centre) | `/equilibrium` | multiplier **102.9052**, `COMPRESSIVE_CONTACT_LIMIT`, status `OK` |
| 2. Entry and return | `/load-assessment` | entry **102.905** (80 kg); return **47.04** (80 + 70 + 25 kg = 175 kg). Return is more limiting. Not summed. |
| 3. Candidate route | `/route-structure` | route status `PARTIALLY_EVALUATED`; 25 segments evaluated, 4 `NOT_COMPUTABLE` (outside the slab) |
| 4. Weakest evaluated segment | (within 3) | the minimum over all evaluated samples and configurations, checked independently. Value **50.892**, configuration `entry`, segment index 24, limiting waypoint 40, `COMPRESSIVE_CONTACT_LIMIT` |
| 5. Hypothetical removal of COL-B | `/removal/reassess-structural` | classification `POTENTIALLY_CRITICAL`; max displacement 95.1 cm. Before: `PARTIALLY_EVALUATED`. |
| 6. Post-removal structural and geometric reassessment | (within 5) | After: both routes `NOT_ASSESSED`, 0 segments evaluated. Every sample `NOT_COMPUTABLE`: the slab top moved from 2.20 m to about 2.30 m, so no modelled support lies at walking height. This is reported as not assessed, not as safe or unsafe. |
| 7. Explicit shoring (SHORE-1 under the slab, centre, 10 kN declared) | `/shoring-evaluation` | `ACCEPTED_FOR_EVALUATION`; weakest multiplier **50.892 → 57.237** (modelled change +6.345) |
| 8. Post-shoring equilibrium | `/equilibrium` on `hypothetical_scene` with `SHORE-1\|SLAB` limit | multiplier at or below the statics ceiling and above the unshored centred value (tested) |
| 9. Post-shoring route reassessment | `/route-structure` on `hypothetical_scene` | `ASSESSED` (tested) |
| 10. Undeclared capacity | `/shoring-evaluation` without `capacity_N` | `ACCEPTED_FOR_EVALUATION`; `structural_after` **WITHHELD**; change `null`; gain withheld; absent from ranking. The response contains no 65.2 or 65.21 value (tested). |

**Statics ceiling check:** after shoring, every sample must satisfy `lambda <= (2 LR + C - W)/P`. For `C = 10 kN` this is **115.647**. The measured shored weakest value of 57.24 lies within it. The ceiling is an upper bound on all samples, not a prediction for the weakest one.

**Why the undeclared gain was withheld:** the same undeclared support gave 65.2 in an earlier run. That is an unbounded-strength artefact, larger than any declared value, so it is not reported.

---

## 5. API contracts

Base path: `/api/reconstruction/scientific`. Every metric endpoint refuses a relative scene with `MODE_GATE` (422). Synthetic scenes return `hypothetical: false`. Operator-metric scenes return `hypothetical: true`.

Common fields: `scene` (contract JSON), optional `expected_scene_id`, `scene_revision`. Geometry in metres. Bounds use `bounds_min[3]`, `bounds_max[3]`, `resolution_m`. Contact limits: `contact_limits: [{objects: [A, B], max_normal_N}]`, where `ground` is allowed as a name. Shared response envelope: `status`, `scene_id`, `scene_revision`, `analysis_mode`, `scale_status`, `units`, `readiness`, `hypothetical`, `engine`, `assumptions`, `limitations`.

### 5.1 `POST /equilibrium`
Request:
```json
{
  "scene": { "contract": "SUBSURFACE.structural_scene", "scene_id": "SYNTH-SUPPORT", "analysis_mode": "SYNTHETIC_BENCHMARK" },
  "loads": [{"id": "rescuer-1", "role": "rescuer", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2], "mass_kg": 80.0}],
  "contact_limits": [
    {"objects": ["COL-A", "ground"], "max_normal_N": 60000.0},
    {"objects": ["COL-B", "ground"], "max_normal_N": 60000.0}
  ]
}
```
Response (abridged, real run):
```json
{
  "status": "OK", "scene_id": "SYNTH-SUPPORT", "scene_revision": 1, "analysis_mode": "SYNTHETIC_BENCHMARK",
  "hypothetical": false,
  "evaluation": {
    "status": "OK", "configuration": "...", "multiplier": 102.90519877675831,
    "limiting_mode": "COMPRESSIVE_CONTACT_LIMIT", "active_constraints": ["compressive_limit[...]", "..."],
    "contact_reactions": [], "residuals": {}, "bearing_capacity": null,
    "missing_evidence": []
  },
  "contacts": {"included": [], "excluded": [], "rapier_cross_check": []},
  "engine": {}, "assumptions": [], "limitations": []
}
```
`bearing_capacity` stays null unless a compressive limit was declared.

### 5.2 `POST /load-assessment`
Request: as §5.1, but `configurations: {entry: [loads], return: [loads]}` (both keys required). Response: `entry` and `return` evaluations, `comparison.more_limiting_configuration`, and `comparison.note`: the configurations are never summed.

### 5.3 `POST /route-structure`
Request:
```json
{
  "scene": { "...": "contract" },
  "start_m": [1.2, 2.0, 2.4], "target_m": [5.8, 2.0, 2.4],
  "bounds_min": [0, 0, 0], "bounds_max": [6, 4, 3], "resolution_m": 0.1,
  "walking_surface_z_m": 2.2,
  "default_state": "FREE",
  "configurations": {"entry": [{"id": "r1", "role": "rescuer", "mass_kg": 80.0}],
                     "return": [{"id": "r1", "role": "rescuer", "mass_kg": 80.0}]},
  "contact_limits": [{"objects": ["COL-A", "ground"], "max_normal_N": 60000.0},
                     {"objects": ["COL-B", "ground"], "max_normal_N": 60000.0}],
  "required_radius_m": 0.05, "max_routes": 2
}
```
`default_state`: `UNKNOWN` (default) or `FREE`. `FREE` is permitted only for `SYNTHETIC_BENCHMARK`. Response: `geometric` (candidates, status), `occupancy`, `structural` (`status`, `routes[i].route_index`, `routes[i].geometric`, `routes[i].structural` with `route_status`, `samples[]`, `weakest_evaluated_segment`, `segments_evaluated`, `segments_not_computable`; plus `comparison`), `contacts`.

Measured (synthetic benchmark, entry configuration): `route_status` `PARTIALLY_EVALUATED`, `segments_evaluated` 25, `segments_not_computable` 4, weakest `50.8923` (`configuration: entry`, segment 24).

### 5.4 `POST /removal/reassess-structural`
Request: as §5.3, plus `"block_id": "COL-B"`.
Response: `removed_id`, `hypothetical_scene_id`, `removal_classification`, `removal` (full simulation result), `structural`:
```json
{
  "before": {"geometric": {}, "structural": {"status": "ASSESSED", "routes": [{"route_status": "PARTIALLY_EVALUATED", "weakest_evaluated_multiplier": 50.892}]}, "occupancy": {}},
  "after":  {"geometric": {}, "structural": {"status": "ASSESSED", "routes": [{"route_status": "NOT_ASSESSED", "segments_evaluated": 0}]}, "occupancy": {}},
  "change": {"weakest_evaluated_multiplier_before": 50.892, "weakest_evaluated_multiplier_after": null,
             "route_status_before": ["PARTIALLY_EVALUATED", "PARTIALLY_EVALUATED"],
             "route_status_after": ["NOT_ASSESSED", "NOT_ASSESSED"],
             "after_reason": "No evaluated segment after removal. ...",
             "note": "Modelled values only. Changes are not a safety classification."}
}
```
Measured: `removal_classification` `POTENTIALLY_CRITICAL`, max displacement 95.1 cm.

### 5.5 `POST /shoring-evaluation`
Request: as §5.3, plus `candidates` (1 to 10 items):
```json
{
  "...": "as §5.3 (scene, start_m, target_m, bounds, resolution_m, walking_surface_z_m, default_state, configurations, contact_limits)",
  "candidates": [{
    "id": "SHORE-1", "x_m": 3.0, "y_m": 2.0, "width_m": 0.6, "depth_m": 0.6, "top_z_m": 2.0,
    "member_id": "SLAB", "friction": 0.6, "capacity_N": 10000.0
  }]
}
```
Omit `capacity_N` for an undeclared support. Response:
```json
{
  "baseline": {"geometric": {}, "structural": {}, "occupancy": {}},
  "candidates": [{
    "candidate_id": "SHORE-1",
    "validation": {"accepted": true, "code": "ACCEPTED_FOR_EVALUATION", "reason": "..."},
    "support_capacity": {"declared": true, "status": "DECLARED_OPERATOR_VALUE", "capacity_N": 10000.0},
    "support_limit_key": "SHORE-1|SLAB",
    "hypothetical_scene_revision": 2,
    "hypothetical_scene": {"...": "contract to re-run /equilibrium and /route-structure"},
    "structural_before": {"status": "ASSESSED", "weakest_evaluated_multiplier_over_routes": 50.892},
    "structural_after":  {"status": "ASSESSED", "weakest_evaluated_multiplier_over_routes": 57.237},
    "modelled_change_in_weakest_multiplier": 6.345,
    "unbounded_support_gain_withheld": false,
    "note": "Hypothetical. Not an installation recommendation."
  }],
  "ranking_by_modelled_change": ["SHORE-1"],
  "ranking_note": "Ordering by the modelled change in the weakest evaluated multiplier only. Not a safety ranking and not a recommendation.",
  "limitations": []
}
```
**Undeclared example (measured):** same request without `capacity_N` gives `"structural_after": {"status": "WITHHELD", "reason": "Support capacity not declared. No post-shoring multiplier is reported."}`, `"modelled_change_in_weakest_multiplier": null`, `"unbounded_support_gain_withheld": true`, and `ranking_by_modelled_change: []`.

Rejected candidate example (no contact with member):
```json
{"candidate_id": "SHORE-X", "validation": {"accepted": false, "code": "NO_CONTACT_WITH_MEMBER", "reason": "Support top 1.5 m does not meet the underside of SLAB (2.000 m)."}}
```

### 5.6 Error responses
`422` with `detail: {status, code, message, analysis_mode, scale_status}`. Codes: `MODE_GATE`, `SCALE_GATE`, `UNITS_GATE`, `PROVENANCE_GATE`, `VERIFIED_SCENE_UNAVAILABLE`, `INVALID_INPUT`, `INVALID_LOAD`, `INVALID_LOAD_POSITION`, `UNSAFE_DEFAULT`, `INVALID_BLOCK_ID`. `409`: `SCENE_IDENTITY_MISMATCH`, `STALE_SCENE_REVISION`.

### 5.7 `GET /status`
`equilibrium`, `load_assessment`, `route_structure` and `shoring` report `available: true`. Each has a `scope` string that states its limits.

---

## 6. Frontend integration handover (for Antigravity)

No file under `ui/` was changed by this work. `workspace.js`, `viewer.js`, `route-panel.js` and `main.js` are shared, so the integration is yours.

1. **Call order:** `/equilibrium` → `/load-assessment` → `/route-structure` → `/removal/reassess-structural` → `/shoring-evaluation`. Re-run `/equilibrium` and `/route-structure` on `candidates[i].hypothetical_scene` after a shoring evaluation, with `contact_limits` plus `support_limit_key`.
2. **Always show** `hypothetical`, `assumptions`, `limitations`, and the `analysis_mode`.
3. **Undeclared capacity:** show "capacity not declared". Do not show a number, a gain or a ranking position for a candidate whose `structural_after.status` is `WITHHELD`.
4. **Bearing capacity:** show `bearing_capacity` only where a compressive limit was declared. Otherwise show "not reported".
5. **Route status:** show `route_status` and each sample's status. Show `NOT_COMPUTABLE` samples with their reason. Never colour a route "safe".
6. **Shoring:** show each candidate's `validation.code` and reason. Do not offer a "recommended" label. Ranking is by modelled change only.
7. **Removal:** show the `change` block including `after_reason`. `NOT_ASSESSED` means no modelled support was under the samples. It does not mean the route is safe or unsafe.
8. **Errors:** display `detail.code` and `detail.message`. Do not fall back to a default mass (the 200 kg default is not used).
9. **Identity:** send `expected_scene_id` and `scene_revision`. A 409 means reload the scene.
10. **Backend restart:** the process on port 8000 (PID 2968, not started by me) still runs pre-P1 code. Restart it before these endpoints can be used there.

---

## 7. Benchmarks and tests

| Suite | Tests | Result |
|---|---|---|
| `test_equilibrium_analytic.py` | 17 | passed (hand-derived values) |
| `test_load_assessment_api.py` | 31 | passed (includes eccentric closed form and Rapier cross-check) |
| `test_route_structure.py` | 11 | passed (samples match closed form, weakest segment, NOT_COMPUTABLE rules, cache reuse) |
| `test_shoring_and_reassessment.py` | 13 | passed (geometric refusals, obstruction, undeclared withholding, statics ceiling, reassessment endpoint) |
| `test_scientific_workflow.py` | 10 | passed (end-to-end chain on one benchmark, §4.6) |
| `test_metric_gate_api.py` (P1) | 33 | passed (unchanged) |
| **Full `pytest reconstruction`** | **241 passed, 2 skipped, 0 failed** | run once, 364 s |
| Targeted re-run after final edits | 115 passed | includes the workflow suite |

Defects found and fixed during this work:
- Load on a fixed body was not refused when it was on the scaled-load list.
- Friction and compressive rows at zero-force contacts counted as limits.
- Rapier settled contact points made the rigid system inconsistent (replaced by face-overlap corners).
- A single centre contact point could not resist eccentricity: replaced by four corners and the middle-third rule.
- A pre-existing `analysis_modes` attribute bug (500 error) fixed.
- A duplicate route-structure endpoint introduced during editing was removed.
- Shoring provenance did not match synthetic mode: fixed.
- Undeclared shoring still exposed a finite post-shoring multiplier: withheld.

---

## 8. Limitations (honest)
1. **Rigid-block only.** No reinforced-concrete capacity, bending, shear, punching, fracture, or real-world safety. Results are hypothetical unless the scene is a synthetic benchmark.
2. **Statically indeterminate.** The solver returns one feasible reaction distribution, not the physical one. Multipliers are bounded by declared constraints, not by a load path.
3. **Four-corner contact approximation (approved).** Contact points are the four corners of the face overlap, not a real pressure distribution. Only horizontal face-to-face contacts are modelled. Side, inclined and point contacts are excluded and listed.
4. **Middle-third bearing rule (approved).** A stated no-tension assumption. It bounds eccentricity, not strength.
5. **Friction is conservative but simplified.** The inscribed diamond and the minimum-of-two rule are both conservative. Neither is the real interface.
6. **Compressive strength must be declared per interface.** None is taken from a material table. Without a declaration no bearing capacity is reported.
7. **Undeclared support capacity is never a result.** It is withheld from all finite outputs and from ranking.
8. **Shoring is hypothetical.** Candidates are operator-defined. The support's base, fixings and ground bearing are not modelled. Nothing is an installation design or a recommendation.
9. **Route samples are voxel centres.** A sample can sit up to half a voxel off a support centreline. The benchmark covers the 0.05 m case, not every scene.
10. **Post-removal samples are often unassessable.** After a modelled removal the slab can move off the walking height. Samples without a modelled surface are `NOT_COMPUTABLE`, not safe or unsafe.
11. **Rapier dependency.** Contact pairs come from a Node worker. Each request takes about 3 s.
12. **Backend not restarted.** The port 8000 process (PID 2968) runs pre-P1 code.

---

## 9. Files

### Added or changed under `reconstruction/scientific/` (this work)
- `validation.py` (new, P1), `equilibrium.py` (new, P2), `load_assessment.py` (new, P2/P4), `route_structure.py` (new, P4/P5), `router.py` (modified: P1 gate, P2 endpoints, P4 and P5 endpoints, `/status`), `scene_adapter.py` (scale field, P1), `removal.py` (gate, P1), `analysis_modes.py` (pre-existing bug fix).
- Tests (new): `tests/test_metric_gate_api.py`, `tests/test_equilibrium_analytic.py`, `tests/test_load_assessment_api.py`, `tests/test_route_structure.py`, `tests/test_shoring_and_reassessment.py`, `tests/test_scientific_workflow.py`.
- `tests/test_physics_benchmarks_api.py`: one assertion changed, `equilibrium.available` from `False` to `True`.

### Not modified
`server/app.py`, `models/defect_cnn/*`, any file under `ui/` (including `workspace.js`, `viewer.js`, `route-panel.js`, `main.js`), the Rapier worker (`rapier/worker.mjs`), `physics.py`, `benchmarks.py`, `route_planner.py`.

---

## 10. Git integration: files to include

Git status: the whole `reconstruction/` tree is **untracked** (104 entries in `git status -uall`, including build output). Nothing is committed. The `feat/photo-to-3d` branch does not yet contain these files.

**Must include (source, tests, data):**
- `reconstruction/` package: `__init__.py`, `camera.py`, `contracts.py`, `depth_engine.py`, `dev_server.py`, `image_loader.py`, `point_cloud.py`, `router.py`, `scale.py`, `scene_editor.py` (imported by `route_structure.py`), `README.md`.
- `reconstruction/scientific/`: `__init__.py`, `analysis_modes.py`, `benchmarks.py`, `cavities.py`, `contact_graph.py`, `contracts.py`, `equilibrium.py`, `geometry.py`, `keystones.py`, `load_assessment.py`, `occupancy.py`, `physics.py`, `reassessment.py`, `removal.py`, `route_planner.py`, `route_structure.py`, `router.py`, `scene_adapter.py`, `validation.py`.
- `reconstruction/scientific/rapier/`: `__init__.py`, `fixtures.py`, `provider.py`, **`worker.mjs`** (the Node worker; required at runtime).
- `reconstruction/scientific/tests/`: `__init__.py` and all `test_*.py` (listed in §9).
- `reconstruction/tests/`: `__init__.py`, `test_pipeline.py`, `test_scene_and_api.py`.
- `FINAL_SCIENTIFIC_REPORT.md` (this file, at the photo3d root).

**Exclude:** every `__pycache__/` directory and `*.pyc` file. Add `__pycache__/` to `.gitignore` before integration.

**Check before committing:** the Rapier worker depends on `rapier3d-compat` installed in its node environment. Confirm the dependency manifest and lock file are tracked in the same commit. Do not vendor `node_modules`.

**Pre-existing, not part of this work:** `server/.gitignore` shows as modified, and `PROJECT_HANDOVER.md` is untracked in the primary repo. Neither was touched by this work.

---

## 11. Items for the user
1. Restart the port 8000 backend (PID 2968) before using these endpoints there.
2. The `server/tests` `build_model` failure (BUG-01) is unchanged and not owned by this work.
3. Confirm the Git integration list in §10 before any commit. No commit has been made.
