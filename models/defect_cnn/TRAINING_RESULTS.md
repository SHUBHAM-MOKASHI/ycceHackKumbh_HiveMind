# Defect CNN — first CODEBRIM training run (2026-12-19)

Measured results of one training run. Not a field-performance claim: metrics hold for this
dataset split only.

## Setup

| Item | Value |
|---|---|
| Data | CODEBRIM defect crops, manifest `manifest_m10_s512_g30.csv` (5,222 crops, margin 0.1, long side ≤ 512 px, 10 size-mismatched images excluded) |
| Grouping | 546 overlapping-view groups (`CODEBRIM_INSPECTION.md` §8); split by group, 0 groups shared between splits |
| Split (crops / groups) | train 3,120 / 381 · val 1,337 / 82 · test 745 / 82 |
| Classes | crack, spalling, efflorescence, exposed_reinforcement, corrosion (multi-label) |
| Excluded | `none` (33 train positives, needs ≥ 20 in every split), `other_unknown` (no positives) |
| Model | `DefectCNN`, 98,325 parameters, input 128 px, dropout 0.3 |
| Training | CPU, 6 threads, early stopping (patience 5): best epoch 6 of 11, 272 s wall clock |
| Normalisation | from the training split only; test images never loaded during training |
| Thresholds | tuned per class on validation (F1-optimal), uncertainty band ± 0.1; test evaluated once afterwards |

## Results

| Class | Val F1 | Test F1 | Test precision | Test recall | Test average precision | Test positives |
|---|---|---|---|---|---|---|
| crack | 0.771 | 0.758 | 0.715 | 0.806 | 0.797 | 427 |
| spalling | 0.801 | 0.505 | 0.590 | 0.442 | 0.590 | 163 |
| efflorescence | 0.251 | 0.346 | 0.282 | 0.449 | 0.299 | 178 |
| exposed_reinforcement | 0.847 | 0.629 | 0.681 | 0.585 | 0.703 | 135 |
| corrosion | 0.706 | 0.559 | 0.568 | 0.550 | 0.582 | 160 |
| **macro F1** | **0.675** | **0.560** | | | | |
| micro F1 | 0.719 | 0.597 | | | | |

Inference latency on this laptop: median 2.2 ms per crop (CPU, batch 1, 128 px; machine-specific).

## How to read it

* **Validation overstates performance.** Test macro F1 is 0.115 lower than validation. Validation
  and test each have only 82 groups, and the class mix differs strongly between them (e.g. crack
  positives 42 % of val, 57 % of test), so a single split gives a noisy estimate. The test figure is
  the one to quote.
* **Efflorescence is weak** in both splits (F1 0.25–0.35, AP 0.30). Treat its detections as low
  confidence.
* **The model cannot say "no defect".** The `none` class is excluded, so every crop is scored only
  for the five defect types; it is meant for crops that already show a candidate defect region.
* **Groups are overlapping views, not bridges.** Different spots of the same bridge can fall in
  train and test; the test score may still be optimistic for an unseen structure.
* **One run, one seed, small model.** No repeated splits, no confidence intervals yet.
* Output is a visible-surface observation only (`structural_use: VISIBLE_OBSERVATION_ONLY`); it
  does not feed the structural FoS.

## Checkpoint (not committed)

| File | Local path | SHA-256 |
|---|---|---|
| best.pt | `models/defect_cnn/checkpoints/best.pt` (gitignored, 0.4 MB) | `56017ec1488979459c41ac729b5ec8e5cdba219ed4a54258af6e551d0a1042a9` |
| thresholds.json, validation_record.json | same folder | from `runs/codebrim_g30_r128/eval/` |

`/api/defects` loads them from that folder; `GET /api/system/status` reports whether they are present.

## Reproduce

```bash
export OMP_NUM_THREADS=6 MKL_NUM_THREADS=6
python -m models.defect_cnn.train --manifest D:/datasets/codebrim/manifest_m10_s512_g30.csv \
    --out models/defect_cnn/runs/codebrim_g30_r128 --epochs 30 --patience 5 --dataset-name "CODEBRIM (grouped t30)"
python -c "from models.defect_cnn.evaluate import run_evaluation as e; R='models/defect_cnn/runs/codebrim_g30_r128'; \
e(f'{R}/best.pt', f'{R}/split.json', 'val', f'{R}/eval', tune=True); e(f'{R}/best.pt', f'{R}/split.json', 'test', f'{R}/eval')"
cp models/defect_cnn/runs/codebrim_g30_r128/best.pt models/defect_cnn/runs/codebrim_g30_r128/eval/{thresholds.json,validation_record.json} \
    models/defect_cnn/checkpoints/
```
