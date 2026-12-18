# SUB-SURFACE: Dataset Inventory

Prepared 18 Dec 2026 from a read-only inspection. **Nothing was downloaded or generated.**
Markers: **[PRESENT]**, **[ABSENT]**, **[PROPOSED]**, **[CONFIRM]**.

---

## 1. What is present today

| Dataset / asset | In repo (any branch) | On this machine | Notes |
|---|---|---|---|
| CODEBRIM | [ABSENT] | [ABSENT] (searched `D:\` and `C:\Users\HP`, depth 5) | Download plan exists: `origin/ish/frontend:models/defect_cnn/DATASET_PLAN.md`. It is awaiting approval. |
| SDNET2018 | [ABSENT] | [ABSENT] | Proposed in the same plan, crack-only |
| ESC-50 | [ABSENT] | [ABSENT] | Part A clutter/decoy data |
| UrbanSound8K | [ABSENT] | [ABSENT] | Part A clutter/decoy data |
| 3D assets (PLY, PCD, OBJ, STL, GLB, GLTF) | [ABSENT] | not searched beyond dataset names | No scans or meshes exist |
| JSON fixtures | [ABSENT] (`ui/public/fixtures/.gitkeep` only) | — | `docs/DATASET_REQUIREMENTS_SNEH.md` lists 10 pending files |
| Synthetic smoke images | Generator code only (`models/defect_cnn/synthetic.py`) | — | **Software tests only. Never validation.** |
| Trained CNN checkpoint | [ABSENT] | — | `server/config.py` expects `models/defect_cnn/checkpoints/best.pt` |

**Summary:** no real or synthetic evaluation data exists yet. Every evaluation number in this project is still to be produced.

---

## 2. CODEBRIM (Module 1, required)

### 2.1 Facts
Recorded by a teammate in `DATASET_PLAN.md` from the Zenodo record. **I did not re-verify them in this inspection** (no network access was used).

| Item | Value as recorded |
|---|---|
| Record | Zenodo 2620293, v1.0, DOI 10.5281/zenodo.2620293 |
| Citation | Mundt et al., CVPR 2019, arXiv:1904.08486 |
| Licence | "Other (Non-Commercial)": research and education only, no redistribution, attribution required, models without data may be shared |
| Files | `CODEBRIM_original_images.zip` 8.3 GB (full images and bounding-box XML); classification, cropped and balanced variants, 7.9–12.2 GB each |
| Annotation | Multi-target: one bounding box can carry several defect classes. The brief states **5,354 annotated bounding boxes**. Confirm the count from the files. |
| Classes | Crack, spalling, efflorescence, exposed bars, corrosion stain, plus background. **Exact label strings must be read from the archive.** |

### 2.2 Required decisions [CONFIRM]
1. Approve downloading `CODEBRIM_original_images.zip` (8.3 GB) to `D:\datasets\codebrim\`, **outside the repository**. D: has 216 GB free.
2. Confirm the project's use is non-commercial research or education. If the hackathon output could be judged commercial, CODEBRIM cannot be used as-is.
3. **Do not use the "balanced" variant.** It replicates training images, which causes leakage (as the teammate's plan notes).
4. Do not use the Roboflow mirror named in SHUB.md. It merges classes into 4 and its provenance and licence are unverified.

### 2.3 Inspection checklist before any preprocessing
- [ ] Unpack and read the dataset README and licence.
- [ ] Parse every annotation file. Record its format (expected: per-image XML with boxes and multi-hot defect flags).
- [ ] Count images, boxes, and boxes per class. Count the **co-occurrence matrix** (how often classes overlap).
- [ ] Measure box size distribution (small boxes vs 128 px input).
- [ ] Find a grouping key: source image ID at minimum. If filenames encode the bridge or structure, group by that.
- [ ] Check for near-duplicate images (perceptual hash), which would cause leakage.

### 2.4 Proposed task formulation [CONFIRM]
- **Unit:** one crop per annotated bounding box (with context margin), plus background crops sampled from regions not covered by any box.
- **Labels:** multi-hot over the 5 defect classes. `none` = 1 only for background crops.
- **Canonical class change:** add `efflorescence` to `CANONICAL_CLASSES` in `adapters.py`. Map CODEBRIM "exposed bars" → `exposed_reinforcement` and "corrosion stain" → `corrosion`.
- **Split:** grouped by source image (or bridge), 70/15/15, fixed seed. Thresholds are tuned on validation only. Test is reported once.
- **Localization on full photos:** the existing tiling mode gives a per-tile map. Box-level IoU evaluation is **not claimed**.
- **Metrics:** per-class precision, recall, F1 and AP; macro and micro averages; positive count per class in each split; parameter count; model size; CPU latency on the demo laptop.

### 2.5 Optional: SDNET2018
CC BY 4.0, about 504 MB, crack and no-crack labels only. Its only use would be the crack output, with all other classes left blank (masked). Not required for the brief. Add it only if crack recall on CODEBRIM is poor **[CONFIRM]**.

---

## 3. Part A datasets (not used by Part B)

| Dataset | Purpose | Licence (to verify on download) | Status |
|---|---|---|---|
| ESC-50 | Clutter (engines, water, rain) for decoy training and the synthetic benchmark | believed CC BY-NC | [ABSENT] |
| UrbanSound8K | Clutter (engine idling, drilling, jackhammer) | believed CC BY-NC | [ABSENT] |

These do not replace CODEBRIM and are not needed for any Part B module. Part B must not download them.

---

## 4. Synthetic data to generate (Part B) [PROPOSED]

### 4.1 Conventions
- **Scenario ID:** `<collapse_type>-g<generator_version>-s<seed:04d>-<params_sha8>`, for example `v_shape-g1-s0042-3fa9c2d1`.
- **Storage:** `data/synthetic/<scenario_id>/` containing `scene.json` (with `generator`, `truth`, `settle`), `meta.json` (code git hash, library versions, timings), and derived artefacts (`voids.json`, `grid.npz`, `keystone_report.json`).
- **Seed split** (from `IMPLEMENTATION_PLAN.md` §2): seeds 0–99 for development and tuning, seeds 100–199 held out for reporting, and judge files never used for tuning.
- **Label tag:** all ground truth from simulation is tagged `SIMULATION-DERIVED`. Analytic geometry truth is tagged `SYNTHETIC-BENCH`. No synthetic result is described as real-world behaviour.
- Small canonical scenes (at most a few per type) are committed as `fixtures/`. Bulk sets are regenerated by script and not committed.

### 4.2 Generation requirements

| # | Data | Generator / source | Ground truth produced | Used for |
|---|---|---|---|---|
| 1 | V-shape geometries | `scenes/v_shape.py`: L, H, t, θL, θR, gap, δ, debris | Analytic cavity prisms under raised ends; openings at prism ends | Modules 3, 4 validation (IoU, volume error) |
| 1b | A-frame (inverted V) | same family, mirrored | Central cavity | Covers the other V interpretation (PROJECT_UNDERSTANDING §7.1) |
| 2 | Pancake | `scenes/pancake.py`: n floors, slab offsets, column stubs | Gaps between slabs over stubs | Modules 3, 4, 6 |
| 3 | Lean-to | `scenes/lean_to.py`: one slab end on the floor, other on the wall | Triangular void under the slab | Modules 3, 4 |
| 4 | Irregular rubble | `scenes/irregular.py`: random drop of slabs, beams and debris (SNEH.md §2) | Settled poses; cavities from dense ground-truth voxelization | Modules 4, 6, 10 stress tests |
| 5 | Individual blocks | the generators above (box primitives with role) | Exact dims, pose, mass | Module 2 import round-trip (export mesh → import → OBB error) |
| 6 | Known cavities | analytic for parametric types, dense voxel truth otherwise | Volume, bbox, inscribed radius | Module 4 metrics |
| 7 | Known openings | analytic | Centre, width, height, clearance | Module 4 opening detection rate |
| 8 | Block contacts | PyBullet after settle | Contact pairs, normals, patches | Modules 6, 8 input |
| 9 | Block-removal experiments | `keystone/sweep.py` | Per-block displacement vs control | Module 6 reference labels |
| 10 | Displacement ground truth | same, with dt and μ sensitivity | Label flips | Module 6 robustness |
| 11 | Loading scenarios | `capacity/` load cases: patch position and area, optional dynamic factor | — (inputs) | Module 8 |
| 12 | Shoring configurations | `shoring/greedy.py` outputs plus hand-specified props | λ before/after, removal displacement before/after | Module 9 |
| 13 | Rescue-route scenarios | scenes + target points (from cloud fixtures or truth) | Known feasible/infeasible cases (e.g. a deliberately blocked passage) | Module 10 status correctness |

### 4.3 Analytic validation scenes (must pass before trusting any metric)
- One block on the ground; two-block stack; cantilever beyond the centroid; three-block arch; block on a slope steeper than atan(μ/√2). These are SNEH.md §3.6 tests 1–5, reused for both the LP and PyBullet.
- An empty box room with a known rectangular void, and a single symmetric V with a hand-computed prism volume.
- A corridor narrower than the rescuer diameter (expect `NO_FEASIBLE_ROUTE`) and a fully sealed cavity (expect `BREACH_REQUIRED`).

---

## 5. Additional datasets: not to be added now

| Candidate | Purpose | Decision |
|---|---|---|
| Public LiDAR scans of collapsed structures | Real geometry for the import path | Defer. Needs a licence review and Open3D. Add only once the parametric pipeline works. |
| RescueNet, Landslide4Sense | Macro pre-triage (v3 §17.1) | Out of scope for Part B |
| Defect-to-strength calibration data | Module 5 calibrated properties | **No suitable source identified.** The interface stays uncalibrated. Any value needs a citation. |
