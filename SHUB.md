# Shub: Library-Backed Modules, Backend API and Packaging

**Your role:** the modules where a good library or reference repo does most of the work. Your job
is to wire them correctly, add the small missing piece each one needs (listed per module), and
keep the whole system runnable offline.

**Read first:** [IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md) §2–4 and
`MODULE_REPO_MAP.md` (commit it to `docs/`).

**You own:** `server/`, `Makefile`, `requirements.txt`, `vendor/`, `data/` scripts, `tools/`,
`part_a/tdoa.py`, `part_a/features.py`, `part_a/decoy.py`, `part_a/train_decoy.py`,
`part_b/reference.py`, `part_b/defects.py`, `routing/`, `io_adapters/read_sensors.py`,
`io_adapters/read_positions.py`, `io_adapters/validate.py`, `THIRD_PARTY.md`.

**You depend on:** Sneh's schemas/fixtures (14:00) and `scene.py` (19:00), and `locate.py` for
the decoy physics rules.

**Others depend on you:** Ish needs the API from 14:00; Sneh needs `tdoa.py` and `reference.py`.

**Rules:** every library goes in `THIRD_PARTY.md` (name, version, licence, what it does). Repos
marked **BASELINE ONLY** are for comparison rows in EVAL_REPORT; none of their code goes in our tree.

---

## ▶ START NOW (13:30–14:00)

1. **Start the big downloads first, in the background, while you are online:**
   ESC-50 (https://github.com/karolpiczak/ESC-50), UrbanSound8K
   (https://urbansounddataset.weebly.com/urbansound8k.html), CODEBRIM
   (https://universe.roboflow.com/cvisslab/codebrim-poidd), and `pip download` of the wheels.
   You won't have time or network later.
2. **F0:** Python 3.11 venv, `requirements.txt`, `Makefile`, FastAPI returning
   `fixtures/*.json` on every endpoint in IMPLEMENTATION_PLAN §4.6 (§1–2 below). Ish needs the
   API by 15:00.

## Your feature queue (do in this order)

Each item is your piece of one feature. After each item: commit, push, tell the team what
endpoint or file is now real.

| # | Feature | Your piece | Spec | Needs from | Done when | By |
|---:|---|---|---|---|---|---|
| 1 | **F0 + F5** | Skeleton, venv, `Makefile`, FastAPI on fixtures, static `ui/dist` mount, `/api/netcheck`, `tools/no_external_urls.py` | §1–2 | Sneh's fixtures | Ish's UI gets fixture JSON from the API; netcheck answers | **15:00** |
| 2 | **F1** | `reference.py` `removal_test` with frames on `seeds/scene_042.json`; real `/api/remove` and `/api/structural` (colour from displacement until Sneh's LP lands, then LP + displacement) | §4 | Sneh's demo scene (15:30) | `/api/remove` returns real frames in < 3 s | **18:00** |
| 3 | **F2** | `tdoa.py` (GCC-PHAT + ×16 sub-sample); minimal `read_sensors.py` (WAV/CSV/NPY) + `read_positions.py`; real `/api/detect` running tdoa → Sneh's `locate.py` | §3, §6 | Sneh's synth MVP (16:30), `locate.py` (22:30) | Uploading a synth file returns a real `detection.json` | **21:30** |
| 4 | **F6** | `voxelize.py`, `voids.py`, risk-aware `route.py`, `/api/route` | §5 | block risks from F1 | OK / NO_FEASIBLE_ROUTE / BREACH_REQUIRED on test scenes | **00:30** |
| 5 | **F4** | `/api/shoring` calling Sneh's `recommend_shoring` | §2 | Sneh item 6 | Pins and λ before/after returned | **01:30** |
| 6 | **F3** | `features.py` (incl. harmonic product spectrum), `decoy.py` (RF AND rules), `train_decoy.py`, ROC; plug into `/api/detect` | §7 | synth datasets, ESC-50/US8K | 0 FP on test decoys with the 95% bound, recall reported | **03:30** |
| 7 | **F1 upgrade** | Run the reference sweep on seeds 0–199 in the background (`Pool(4)`) → labels for keystone F1 | §4 | Sneh's seeds (03:30) | `seeds/labels_*.json` exist | **04:30** |
| 8 | **F8** | `defects.py`: YOLOv8n on CODEBRIM, `/api/defect`; or fallback (cut item 3) | §8 | dataset downloaded | Photo → class → factor, or fallback declared | **04:30** |
| 9 | **F7** | Malformed-file tests on all adapters (`tests/test_io.py`) | §6 | — | Every broken file gives a readable error | **05:30** |
| 10 | **F5 + F10** | `vendor/`, clean-clone offline install, `THIRD_PARTY.md` | §9–10 | — | `make offline-install && make serve` works with Wi-Fi off | **07:00** |

**If you fall behind:** keep items 1, 2, 3, 5, 6, 9 and 10. Item 8 becomes the fallback; item 4
becomes plain clearance A* with the explicit no-route case.

## Detailed specs per module

The sections below are the reference for each queue item.

---

## 1. Skeleton and environment (13:30–14:00)

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install numpy scipy jsonschema fastapi uvicorn[standard] python-multipart pybullet trimesh \
    pyroomacoustics soundfile librosa scikit-learn pathfinding3d scikit-fmm pytest
# later, only if time: open3d obspy ultralytics
pip freeze > requirements.txt
```

`Makefile` targets: `setup`, `serve` (uvicorn + serve `ui/dist`), `test` (`pytest -q`),
`eval INPUT=...` (calls `eval/run_eval.py`), `offline-install` (`pip install --no-index --find-links vendor/ -r requirements.txt`),
`vendor` (`pip download -r requirements.txt -d vendor/`).

`.gitignore`: `.venv/ data/raw/ out/ ui/node_modules/ __pycache__/`.

## 2. `server/app.py`: FastAPI

- Endpoints exactly as IMPLEMENTATION_PLAN §4.6. Start by returning `fixtures/*.json`.
- Mount `ui/dist` as static at `/`, so the whole app is one origin: `http://127.0.0.1:8000`.
- Enable CORS for `http://localhost:5173` (Vite dev server) only.
- Every handler catches exceptions and returns `{"status": "NOT_COMPUTABLE", "reason": "..."}`
  with HTTP 422, never a 500 stack trace on stage.
- Cache scenes and solver results in memory by `scene_id` (`functools.lru_cache` or a dict).
- `/api/netcheck` → `tools/netcheck.py`: list interfaces, try DNS for a public name and a TCP
  connect to a public IP with a 1 s timeout, `isolated = not dns_ok and not outbound_ok`.
- `tools/no_external_urls.py`: grep `ui/dist`, `server/`, `part_*` for `http(s)://` that are not
  localhost; fail if any. Run in `make test`.

Docs: https://fastapi.tiangolo.com/tutorial/request-files/ (multipart uploads).

## 3. `part_a/tdoa.py`: GCC-PHAT with sub-sample refinement

**Library:** pyroomacoustics, https://github.com/LCAV/pyroomacoustics
(`pyroomacoustics.experimental.localization.tdoa(x1, x2, interp=..., phat=True, fs=...)`).
Second opinion: apkit https://github.com/hwp/apkit (`gcc_phat`).
**Your addition (the biggest lever on Part A accuracy, v3 §7.1):** sub-sample peak refinement.

```python
gcc_phat(x, y, fs, max_tau, band=(300, 4000), upsample=16) -> (tau_s, peak_height)
pairwise_tdoa(X[n_sensors, n_samples], fs, sensor_pos, v_min=300) -> list[{"p","q","tau_s","peak"}]
```

1. Band-pass (`scipy.signal.butter`, `sosfiltfilt`) to the band; notch the generator fundamental
   if Ish's waveform panel shows a comb (optional).
2. Event window: STA/LTA trigger on the summed envelope (ObsPy `classic_sta_lta` or 15 lines of
   numpy), take ±0.25 s around the strongest event.
3. GCC-PHAT in the frequency domain, PHAT weighting `X·Y* / |X·Y*|`, optionally with SNR weighting.
4. Limit the search to `|τ| ≤ max_dist(p,q) / v_min`.
5. **Sub-sample:** zero-pad the cross-spectrum ×16 before the IFFT, then a parabolic fit on the
   3 samples around the peak.
6. Return all pairs with the normalised peak height (used as a weight by `locate.py`).

**Tests:** a pure delayed copy at 48 kHz with delay 10.37 samples → error < 0.05 sample; with
white noise at −10 dB, error < 1 sample on 95% of 100 trials.

## 4. `part_b/reference.py`: PyBullet removal sweep (keystone ground truth)

**Library:** PyBullet, https://github.com/bulletphysics/bullet3
**Must be a different formulation from Sneh's LP** (v3 §6.1). Cite Wang et al., 15th Canadian
Masonry Symposium, https://www.canadamasonrydesigncentre.com/wp-content/uploads/15th_symposium/156-Wang.pdf,
including its limitation (Coulomb friction cone underestimates the slip-collapse angle).

```python
load_scene(scene) -> (client, body_ids)          # boxes from scene.json, same dt/μ as scene.py
removal_test(scene, block_id, seconds=3.0, record=True) -> {"max_displacement_cm", "moved_blocks", "frames"}
sweep(scene) -> {block_id: displacement_cm}       # writes seeds/labels_XXX.json
```

- Settle 1 s first, record baseline poses; remove the body (`p.removeBody`); simulate 3 s;
  displacement = max over other bodies of |pos − baseline|.
- Label RED if > 5 cm; AMBER if within ±1 cm of 5 cm.
- `frames`: every 8th step, only bodies that moved > 1 mm, ≤ 120 frames → `removal.json`.
- `--dt` and `--mu` flags for Sneh's sensitivity runs.
- Run the sweep on seeds 0–199 with `multiprocessing.Pool(4)`. Save labels so the UI never waits.
- `/api/remove` = Sneh's `capacity.solve(removed=[id])` + `removal_test(record=True)`.
  Target < 3 s total. If slower, precompute frames for every block of the demo scene at startup.

## 5. `routing/`: voxels, voids, route

| File | Library | Link | Your addition |
|---|---|---|---|
| `voxelize.py` | trimesh `voxelized()` | https://github.com/mikedh/trimesh | Build one mesh from all block boxes (`trimesh.creation.box` with pose), voxelize at 0.1 m |
| `voids.py` | `scipy.ndimage.label`, `distance_transform_edt` | https://docs.scipy.org/doc/scipy/reference/ndimage.html | Free space inside the bounds; components touching the pile surface = entry holes; clearance field |
| `route.py` | pathfinding3d | https://github.com/harisankar95/pathfinding3D | **Risk-aware cost** and explicit no-route case |

Route cost per voxel (v3 §11):
`cost = w1 / max(clearance, ε) + w2 · Σ risk(overhead blocks) + w3 · step_length`.
- Overhead risk: RED = 1.0, AMBER = 0.4, GREEN = 0.05 for blocks directly above the voxel within
  2 m, decaying with distance.
- Voxels with clearance < 0.3 m (crawl radius) are blocked.
- **Connectivity first:** if the entry component and the target's component differ →
  `BREACH_REQUIRED`. If no path under thresholds → `NO_FEASIBLE_ROUTE`. Never draw through solid.
- pathfinding3d takes a numpy grid of weights (0 = blocked). Check diagonal corner-cutting.
- Optional baseline only: https://github.com/Zhefan-Xu/global_planner (RRT*). Do not need it.

Benchmark (SYNTHETIC-BENCH): success rate and path length vs a risk-blind baseline over seeds 100–199.

## 6. `io_adapters/`: judge sensor input (v3 §9)

| File | Accepts | Library |
|---|---|---|
| `read_sensors.py` | one multi-channel WAV; N mono WAVs (sorted by name); CSV wide or long; `.npy`/`.npz`; optionally miniSEED via ObsPy | soundfile, numpy, (ObsPy https://github.com/obspy/obspy) |
| `read_positions.py` | sidecar JSON or CSV; detect mm vs m by magnitude; record frame assumption | numpy |
| `validate.py` | check against `schemas/`; print expected vs found | jsonschema |

Output: `float32[n_sensors, n_samples]`, `fs`, list of assumptions. Missing `fs` or positions →
loud message on screen and documented default, logged in `detection.assumptions`.
Write `tests/test_io.py` with **deliberately broken files**: wrong channel count, no header,
mm units, NaNs, a 1-channel file. Each must give a readable error, not a crash.

## 7. `features.py`, `decoy.py`, `train_decoy.py`

| Resource | Link | Use |
|---|---|---|
| librosa | https://github.com/librosa/librosa | spectral flatness, onset strength, ZCR |
| scikit-learn | https://github.com/scikit-learn/scikit-learn | `RandomForestClassifier(n_estimators=200)` |
| ESC-50 | https://github.com/karolpiczak/ESC-50 | negatives: engine, chainsaw, water, rain, train |
| UrbanSound8K | https://urbansounddataset.weebly.com/urbansound8k.html | negatives: engine_idling, drilling, jackhammer |

Features (v3 §7.5): spectral flatness, **harmonic product spectrum peak ratio** (your ~20-line
addition: product of the magnitude spectrum downsampled ×1..5, ratio of the peak to the median),
envelope kurtosis, envelope autocorrelation periodicity, cross-sensor coherence at peak frequency,
TDOA residual and best-fit depth (from `locate.py`), arrival-cluster count, ZCR variance.

Positives: Sneh's `synth.py` knock cases (and, if you can, 20 phone recordings of knocks on real
concrete). Negatives: synth generator cases + ESC-50/US8K clips passed through `synth.py`'s
propagation.

Decision = **RF says human AND rules R1–R5 pass**. Tune the threshold on dev only, freeze, then
report on test: FP/N with a Clopper-Pearson 95% bound, **recall**, full ROC.
Save the model with `joblib` into `models/decoy_rf.joblib` (committed, a few MB).

## 8. `part_b/defects.py`: CODEBRIM → strength factor

| Resource | Link |
|---|---|
| CODEBRIM (Roboflow YOLO format) | https://universe.roboflow.com/cvisslab/codebrim-poidd |
| Ultralytics YOLOv8 | https://github.com/ultralytics/ultralytics |
| CSSC dataset (optional) | https://github.com/ccny-ros-pkg/concreteIn_inpection_VGGF |
| Baselines only | https://github.com/OSUPCVLab/Building-Crack-Detection, https://github.com/aralab-unr/Code-and-Dataset-for-Segmentation |

Plan (v3 option b): defects in generated scenes come from `scene.py`; the classifier runs on
**judge-supplied photos** through `/api/defect` and maps the class to Sneh's factor table.
- Download the dataset **today while online**. Fine-tune `yolov8n` for ~30 min on CPU
  (`imgsz=416, epochs=10`). Report per-class precision/recall on the held-out split.
- Declare the pretrained backbone in `THIRD_PARTY.md`.
- **Fallback (cut item 3):** if torch is too heavy or training fails, ship the procedural labels +
  factor table and say so in EVAL_REPORT.

## 9. Offline packaging (v3 §12.3)

- `make vendor` while online; commit `vendor/` (or keep it on a USB stick if > 500 MB).
- Download all datasets and model weights while online into `data/` and `models/`.
- Clean-clone test at 06:00: fresh folder, Wi-Fi off, `make offline-install && make serve`.

## 10. `THIRD_PARTY.md` template

| Dependency | Version | Licence | What it does for us |
|---|---|---|---|
| PyBullet | x.y | zlib | reference removal sweep |
| SciPy | x.y | BSD-3 | `linprog` LP, ndimage |
| … | | | |

Plus: datasets (CODEBRIM, ESC-50, UrbanSound8K), pretrained weights (YOLOv8n), and citations
(Kao et al. 2022; Grigoli et al. for traveltime stacking; Wang et al. for PyBullet).

## Definition of done (Shub)

- [ ] `make serve` serves UI + API on one port; `/api/netcheck` shows isolated in Airplane Mode
- [ ] `tdoa.py` tests pass; sub-sample error < 0.05 sample on clean signals
- [ ] Labels for seeds 0–199 on disk; `/api/remove` < 3 s with frames
- [ ] Route returns OK / NO_FEASIBLE_ROUTE / BREACH_REQUIRED correctly on test scenes
- [ ] Broken input files give readable errors
- [ ] Decoy: 0 FP on test decoys with the upper bound, recall reported, ROC saved
- [ ] Clean-clone offline install works; `THIRD_PARTY.md` complete
