# Sneh: Core Maths and Simulation (Claude-assisted)

**Your role:** the hard, from-scratch modules. These need the most reasoning and the most code
generation, so do them with Claude on this account. They are also the parts that carry the
"own work" claim under rulebook §3.1 and the most rubric points.

**Read first:** [IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md) §2 (decisions) and §4
(contracts). The v3 plan §5 (LP mechanics) and §7 (localization) are your specification.

**You own:** `schemas/`, `fixtures/`, `core/`, `part_b/scene.py`, `part_b/capacity.py`,
`part_a/synth.py`, `part_a/locate.py`, `io_adapters/read_scene.py`, `eval/`, `EVAL_REPORT.md`.

**You depend on:** Shub's `tdoa.py` (for `locate.py`) and `reference.py` (for keystone F1).
Until those exist, use your own quick versions inside tests only.

**Others depend on you:** everything. `scene.json` sits behind 50 points. Ship schemas and
fixtures **first**.

---

## ▶ START NOW (13:30–14:00)

**F0: write `schemas/` + `fixtures/` and push by 14:00.** Shub's API and Ish's UI are waiting on
these files. Use the Claude prompt in §1 below. Don't start anything else first.

## Your feature queue (do in this order)

Each item is your piece of one feature. Ship the **MVP** row first; upgrades come later in the queue.
After each item: commit, push, and tell the team in chat what is now available.

| # | Feature | Your piece | Spec | Hands off to | Done when | By |
|---:|---|---|---|---|---|---|
| 1 | **F0** | Schemas, fixtures, `core/io_json.py`, `tests/test_fixtures.py` | §1 | Shub, Ish | All fixtures validate | **14:00** |
| 2 | **F1** | `scene.py` **MVP**: settle + export demo scene `seeds/scene_042.json` with contacts (approx patches OK) | §2 steps 1–6 | Shub (`reference.py`), Ish (real scene in UI) | Demo scene loads in the UI | **15:30** |
| 3 | **F2** | `synth.py` **MVP**: straight-ray travel time, per-block velocity, knock + generator + noise at SNR; write `data/synth/dev` and `data/synth/test` (100 + 100 each) | §4 (skip fast marching, multipath) | Shub (`tdoa.py` testing, decoy training) | `.npz` files with truth on disk | **16:30** |
| 4 | **F1** | `capacity.py` **keystone test** + `solve()` (dead load only); validation tests 1–4 | §3.1–3.5, §3.6 tests 1–4 | Shub (`/api/structural`, `/api/remove`) | Demo scene gets RED/AMBER/GREEN from the LP | **20:00** |
| 5 | **F2** | `locate.py`: grid search, closed-form slowness, cloud, ellipsoid, R1/R3/R5 values | §5 | Shub (`/api/detect`), Ish (cloud) | Error < 1 m on a −5 dB synth case | **22:30** |
| 6 | **F4** | `capacity.py` λ_max with the 1962 N rescuer load + `recommend_shoring`; tests 5–7 | §3.2–3.5 | Shub (`/api/shoring`), Ish (pins) | λ_after ≥ 2.0 on the demo scene | **01:30** |
| 7 | **F1/F2 upgrade** | `scene.py`: robust contacts, defects, seeds 0–199 (`scripts/gen_seeds.py`). `synth.py`: heterogeneous field, multipath, jitter; regenerate datasets | §2 steps 6–9, §4 full | Shub (reference sweep, decoy retrain) | 200 deterministic seeds; v1 datasets | **03:30** |
| 8 | **F7** | `io_adapters/read_scene.py`: block-list JSON first, then mesh | §6 | Shub (`/api/scene/import`) | A hand-written block list becomes a valid `scene.json` | **04:30** |
| 9 | **F10** | `eval/` harness, benchmarks (localization table, keystone F1 on seeds 100–199, decoy ROC), sensitivity runs, `EVAL_REPORT.md` | §7 | everyone | `make eval INPUT=…` writes the report | **07:00** |

**If you fall behind:** keep items 1, 2, 4, 5, 6 and 9. Item 7 becomes "seeds 0–199 only"; item 8
becomes "block-list JSON only".

## Detailed specs per module

The sections below are the reference for each queue item.

---

## 1. Schemas and fixtures (13:30–14:00)

Create from the shapes in IMPLEMENTATION_PLAN §4:

```
schemas/scene.schema.json       fixtures/scene.json        (8–10 blocks, hand-made, realistic)
schemas/detection.schema.json   fixtures/detection.json    (with a ~500-point cloud)
schemas/structural.schema.json  fixtures/structural.json   (mix of RED/AMBER/GREEN)
schemas/route.schema.json       fixtures/route.json
schemas/removal.schema.json     fixtures/removal.json      (~30 frames, 2 blocks moving)
core/io_json.py                 load_json(path, schema_name) / dump_json(obj, path, schema_name)
core/provenance.py              provenance(tag, seed=None, inputs=[]) -> dict with git hash, time, sha256
tests/test_fixtures.py          every fixture validates against its schema
```

JSON Schema draft 2020-12; validate with `jsonschema` (already present). Use
`"additionalProperties": true` so others can add fields.

**Claude prompt to start:**
> Write JSON Schema 2020-12 files and matching realistic fixture files for these five contracts
> [paste §4.1–4.5]. Fixtures must be physically plausible: blocks resting on each other, contacts
> matching block faces, the cloud a 3D Gaussian blob. Also write `core/io_json.py` and a pytest
> that validates each fixture.

---

## 2. `part_b/scene.py`: procedural rubble (gates 50 points)

**Libraries:** PyBullet (`pip install pybullet`), numpy. Docs:
https://github.com/bulletphysics/bullet3/blob/master/docs/pybullet_quickstartguide.pdf

**CLI:** `python -m part_b.scene --seed 42 --n-blocks 24 --out seeds/scene_042.json`

**Algorithm:**
1. `p.connect(p.DIRECT)`, gravity −9.81, fixed `dt = 1/240`, `numSolverIterations = 100`,
   `p.setPhysicsEngineParameter(deterministicOverlappingPairs=1)`.
2. Ground plane (box, `fixed: true`, id `ground`).
3. **Collapsed-frame initial condition:** a few "columns" (tall boxes) and "slabs" (flat wide
   boxes) and "beams", placed as a pancaked frame. Random tilts, offsets from
   `np.random.default_rng(seed)`. Leave 1–3 voids by placing slabs across column stubs.
   Dimensions: slabs 1.5–3 × 1–2 × 0.15–0.25 m; beams 2–3 × 0.3 × 0.3 m; columns 0.3 × 0.3 × 0.8–1.5 m.
4. Density 2400 kg/m³, friction μ = 0.7 (ASSUMPTION), restitution 0.
5. Settle up to 10 s; stop when max linear velocity < 1e-3 m/s for 1 s. If a block falls outside
   bounds, regenerate with `seed + 10000` and record that in `scene.json`.
6. **Contact graph:** for each body pair, `p.getContactPoints(a, b)`. Keep points with
   `contactDistance < 2 mm`. Group by pair. Normal = mean `contactNormalOnB` (normalised). Contact
   polygon = convex hull of the points projected onto the contact plane (`scipy.spatial.ConvexHull`
   in 2D). If fewer than 3 points, make a small square patch (5 cm side) around the mean point and
   flag `"approx_patch": true`. Area = hull area.
7. **Defects:** assign per block with rng: 60% none, 15% crack, 10% spalling, 10% efflorescence,
   5% corrosion. `defect_factor` from the table in §3.4 below.
8. Write `entry_hint` = highest free point on the pile's side and `sensors` = 6–8 positions on the
   pile surface spread at least as wide as the pile depth (v3 §7.1).
9. Write `truth.source_pos` = a random point inside a void (for synth benchmarks).

**Also export:** `seeds/scene_000.json … scene_199.json` (a loop script `scripts/gen_seeds.py`).

**Tests (`tests/test_scene.py`):**
- `seed=42` twice gives identical JSON (determinism).
- Every block has ≥ 1 contact; every contact references existing ids.
- Output validates against `scene.schema.json`.
- Settled scene: no block below z = 0.

**Watch out:** PyBullet contact points between box faces can be only 1–4 points and jitter.
Run the pair query after the settle, with an extra 10 steps, and union the points.

---

## 3. `part_b/capacity.py`: the 30-point core

**Spec:** v3 plan §5. Reference formulation:
https://blockresearchgroup.gitbook.io/compas-masonry/analysis-methods/rigid-block-equilibrium
(compas_rbe: https://github.com/BlockResearchGroup/compas_rbe, cite Kao et al. 2022,
CAD 146:103216). **Do not install compas**; write the LP directly with `scipy.optimize.linprog(method="highs")`.

### 3.1 Variables
For each contact `c`, each polygon vertex `j`: `n_cj ≥ 0`, `t1_cj`, `t2_cj` (free). Plus `λ ≥ 0`.
Build a tangent basis `(u, v)` per contact from its normal.

### 3.2 Equilibrium (6 rows per non-fixed block)
For block `b`, for every vertex force `f = n·N + t1·u + t2·v` acting at vertex point `r`:
- the force rows get `±f` (sign + if `b` is contact side `b`, − if side `a`, per the convention
  you write down),
- the moment rows get `±(r − c_b) × f`.

Then `A_eq x = −W_b − λ L_b`, rearranged so `λ` is a variable column:
`A x + L_b λ = −W_b`, where `W_b = [0, 0, −m g, 0, 0, 0]` and `L_b` is the 1962 N rescuer wrench on
the loaded block (force `[0,0,−1962]`, moment `(p − c_b) × F`).

### 3.3 Inequalities
- Friction (linearised, inner): `|t1| ≤ μ n / √2`, `|t2| ≤ μ n / √2` → 4 rows per vertex.
- Capacity: `n_cj ≤ sigma_c · defect_factor · a_cj` where `a_cj = area / k`.
- Shoring prop contacts: same, with `capacity_N` from the prop spec, and `μ = 0.5`.

### 3.4 Defect strength table (ASSUMPTION, cite in EVAL_REPORT)

| defect | factor | note |
|---|---:|---|
| none | 1.00 | |
| efflorescence | 0.90 | surface leaching |
| crack | 0.70 | |
| spalling | 0.60 | section loss |
| corrosion | 0.50 | exposed/corroded rebar |

Show these as a range (±0.1) in the UI and say they are assumptions.

### 3.5 Functions to expose

```python
solve(scene, removed=(), props=(), rescuer_point=None) -> dict   # structural.json body
lambda_max(scene, ...) -> float | None                           # None = infeasible
keystone_sweep(scene, rescuer_point=None) -> list[block_result]  # remove each block, λ=0 feasibility
recommend_shoring(scene, rescuer_point, target=2.0, max_props=6) -> dict
```

**Keystone test (v3 §5.4):** remove block `i` (drop its rows and its contacts), solve with λ fixed
at 0 (dead load only, objective 0). Infeasible → RED. Feasible: solve max λ; if
`λ_without < 0.5 · λ_base` → AMBER, else GREEN. Combine with `ref_displacement_cm` from Shub's
`reference.py` when present: show both, and label AMBER if they disagree.

**Shoring (v3 §5.4):** candidates = ground points under RED/AMBER blocks and under the rescuer
block's lowest face, inside voids (not inside other blocks). Greedy: add the prop that maximises
Δλ, repeat until λ ≥ 2.0 or 6 props. Return `achieved: false` with a reason if not reached.

**Unbounded λ:** if the LP is unbounded (capacity not binding), cap λ at 100 and report
`"lambda_capped": true`.

### 3.6 Validation tests (`tests/test_capacity.py`), do these before trusting any number
1. **One block on ground**: feasible, λ_max equals the capacity limit computed by hand.
2. **Two-block stack**: removing the bottom block → infeasible (RED).
3. **Cantilever**: a slab resting on one support, offset past its centroid → infeasible.
4. **Three-block arch** (two leaning blocks + keystone): removing the keystone → infeasible.
5. **Friction**: a block on a slope steeper than atan(μ/√2) → infeasible.
6. **Shoring**: a scene with λ < 2 reaches ≥ 2 after props, and λ is recomputed every time.
7. Runtime: one solve on 24 blocks < 100 ms; full keystone sweep < 5 s.

**Claude prompt to start:**
> Implement `part_b/capacity.py` per this spec [paste §3 above and v3 §5.2–5.5]. Use sparse
> matrices and `scipy.optimize.linprog(method="highs")`. Write the sign convention in the module
> docstring. Then write the seven validation tests. Do not use compas.

---

## 4. `part_a/synth.py`: forward model (own work, avoid the inverse crime)

**Spec:** v3 §7.2. Libraries: numpy, scipy. Optional reference only:
https://github.com/LCAV/pyroomacoustics (do not use its room model for solids).

**CLI:** `python -m part_a.synth --scene seeds/scene_042.json --snr -8 --kind knock --seed 7 --out data/synth/case_0007.npz`

**Model:**
1. Sound speed field on a 5 cm voxel grid built from the scene: concrete 3000–4500 m/s (per-block
   random), air voids 343, water 1480 (bottom layer if `--flood`), soil/mud 1600.
2. First-arrival travel time from source to each sensor: **fast marching** (`scikit-fmm`,
   `pip install scikit-fmm`) on the slowness grid. Fallback: straight-ray integration of slowness
   along the segment.
3. Source signal: `knock` = 3–8 impulses (damped 1–4 kHz sinusoid, 5–15 ms) with irregular
   spacing 0.2–1.2 s; `generator` = harmonic comb at 25–50 Hz fundamental + 10 harmonics + jitter;
   `water` = band-limited noise.
4. Per sensor: delay, geometric spreading `1/r`, frequency-dependent absorption (simple low-pass
   whose cutoff falls with path length), 2 multipath copies (delay +0.5–3 ms, gain 0.2–0.5).
5. Jitter: sensor position σ 2 cm (applied to the *reported* positions only), clock σ 50 µs.
6. Noise: flood noise (pink + band-limited), plus ESC-50/UrbanSound8K clips if Shub has placed
   them in `data/`. Scale to the exact SNR over the event window.
7. Output `npz`: `x[n_sensors, n_samples] float32`, `fs=48000`, `sensor_pos` (jittered), `truth`
   (true source, true kind, true per-sensor arrival times).

**Datasets to produce:**
- `data/synth/dev/` 100 knock + 100 decoy cases from scene seeds 0–99.
- `data/synth/test/` 100 knock + 100 decoy from seeds 100–199.
- Depth sweep 2–8 m, SNR −5 to −10 dB.

**Tests:** arrival times match analytic `d/v` in a uniform-velocity scene within 1 sample;
measured SNR within ±0.5 dB of requested.

---

## 5. `part_a/locate.py`: 3D grid search with closed-form slowness

**Spec:** v3 §7.3–7.4. Input: TDOA list from Shub's `tdoa.py`
(`[{p, q, tau_s, peak}]`) and sensor positions.

```python
locate(sensor_pos, tdoas, bounds, step=0.10, refine_step=0.01) -> dict  # fills detection.estimate/cloud
```

1. Grid over `bounds` at 10 cm. Precompute `dist_i` per sensor (3D array).
2. For each pair, `Δd_pq = dist_p − dist_q`. Closed-form `s* = Σ τ Δd / Σ Δd²` per cell, clip to
   1/6000 … 1/300 s/m. Residual `R = Σ w_pq (τ − s* Δd)²`, weights from GCC peak height.
3. Best cell → refine on a 1 cm grid in a ±20 cm box.
4. Cloud: `w = exp(−(R − R_min) / (2 σ²))`, σ² from the residual at the optimum; keep top 5 000
   points with `w > 0.05`.
5. Uncertainty ellipsoid: weighted covariance of cloud points → eigen-decomposition.
6. Rules used by Shub's decoy gate: R1 residual RMS threshold, R3 leave-one-sensor-out spread,
   R5 agreement with pyroomacoustics `tdoa_loc` closed form (seed), all reported.
7. Memory: 10×10×8 m at 10 cm ≈ 800k cells × n_pairs; vectorise per pair to stay < 1 GB.

**Benchmark (SYNTHETIC-BENCH):** error vs depth and SNR on `data/synth/test`, and the
velocity-mismatch ablation (v3 §7.2). Aim: < 0.5 m at −5 dB, < 1.0 m at −10 dB.

---

## 6. `io_adapters/read_scene.py`: judge scene import

Accept `block-list JSON` (map fields to `scene.json`), `OBJ`/`PLY` mesh, `PCD`/`PLY` point cloud.
Libraries: trimesh (https://github.com/mikedh/trimesh), Open3D (https://github.com/isl-org/Open3D).

- Block-list JSON: straight mapping, then compute contacts geometrically (face proximity <
  2 cm) or, easier, load the blocks into PyBullet, step 10 times and reuse `scene.py`'s contact
  extraction.
- Mesh: `trimesh.load` → `split()` into connected bodies → each body's oriented bounding box
  becomes a block (record `"approx": "obb"`), then the same contact extraction.
- Point cloud: DBSCAN cluster (Open3D) → OBB per cluster → same as above.
- Return readable errors via Shub's `validate.py`. Cut order: point cloud first, then mesh.

---

## 7. `eval/`: harness and EVAL_REPORT

- `eval/run_eval.py --input <file|dir>` runs the whole pipeline headless and writes
  `out/<run_id>/*.json`.
- `eval/bench_localization.py`, `eval/bench_keystone.py` (F1 of LP vs Shub's reference on seeds
  100–199), `eval/bench_decoy.py` (ROC, FP/N with Clopper-Pearson 95% bound, recall).
- `eval/report.py` builds `EVAL_REPORT.md`: provenance (git hash, seeds, input hashes, netcheck),
  every number tagged LIVE / SYNTHETIC-BENCH / GT-REQUIRED / ASSUMPTION.
- Sensitivity: reference at dt ∈ {1/240, 1/480}, μ ∈ {0.5, 0.7, 0.9}, report label flips.
- Runtime/memory: cold start, per-input latency, peak RSS.

## 8. Definition of done (Sneh)

- [ ] `pytest -q tests/test_fixtures.py tests/test_scene.py tests/test_capacity.py tests/test_synth.py tests/test_locate.py` passes
- [ ] 200 seeds generated, deterministic
- [ ] Keystone F1 on seeds 100–199 reported, with sensitivity flips
- [ ] λ_max before/after shoring under 1962 N on the demo scene, after ≥ 2.0
- [ ] Localization error table by depth × SNR + velocity-mismatch ablation
- [ ] EVAL_REPORT.md generated by one command
