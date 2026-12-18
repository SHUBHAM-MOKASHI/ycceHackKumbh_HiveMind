# Structural defect CNN (Phase 2A)

A custom, from-scratch, multi-label CNN for **visible** structural defects. Its outputs are
visual observations. They do not determine slab bearing capacity, structural safety, or
whether anyone is alive.

**Status:** software implemented and tested. **No scientific model exists yet**, because no
verified structural-defect dataset is on this machine. Everything reported so far comes from
synthetic smoke data and is not validation.

## Layout

| File | Purpose |
|---|---|
| `model.py` | Four-stage CNN (16/32/64/128), BN, ReLU, max-pool, GAP, dropout, linear head |
| `data.py` | Manifest parsing, strict label checks, image integrity, grouped splits, dataset |
| `train.py` | Training with validation each epoch, early stopping, checkpoint, history export |
| `evaluate.py` | Per-class and macro/micro metrics, validation-only threshold tuning, latency |
| `inference.py` | Offline single-image inference with structured, status-labelled output |
| `contract.py` | Structural evidence contract and validator (no capacity or probability fields) |
| `codebrim.py` | CODEBRIM XML parser, annotation statistics, box-crop manifest builder (see `CODEBRIM_INSPECTION.md`) |
| `synthetic.py` | **SMOKE DATA ONLY.** Procedurally drawn shapes, for software checks |
| `tests/` | `unittest` suite, standard library only |
| `API_CONTRACT.md` | Contract for the frontend and backend teams |

## Manifest format (required for real data)

CSV, UTF-8, one row per image:

```
image_path,structure_id,none,crack,spalling,efflorescence,exposed_reinforcement,corrosion,other_unknown
images/0001.jpg,S03,0,1,0,0,0,0,
```

- `structure_id` is **required**. Splits are grouped by it, so no structure appears in two
  splits. A row without it is rejected.
- Label columns must be `0`, `1` or blank. Blank means unknown (not annotated by the source); it is
  excluded from loss and metrics, never read as `0`. Anything else is a hard error.
- Classes come only from label columns. A label with fewer than `--min-positives` positives in
  train **or** validation is excluded and the reason is recorded.

## Commands (run from the repository root)

```bash
# Unit tests (no network, no dataset needed)
python -m unittest models.defect_cnn.tests.test_defect_cnn -v

# SOFTWARE SMOKE TEST ONLY (synthetic data; not scientific validation)
python -m models.defect_cnn.train --synthetic-smoke <scratch_dir> --out <run_dir> --resolution 128 --epochs 3

# Real training (requires a verified manifest; not yet available)
python -m models.defect_cnn.train --manifest <manifest.csv> --out <run_dir> --resolution 128 \
    --batch-size 32 --lr 2e-3 --epochs 30 --device cpu --dataset-name <name>

# Validation: tune thresholds (the only place thresholds are chosen)
python -c "from models.defect_cnn.evaluate import run_evaluation as r; r('<run>/best.pt','<run>/split.json','val','<run>/eval',tune=True)"

# Test: report only, using validation thresholds. Refused without them.
python -c "from models.defect_cnn.evaluate import run_evaluation as r; r('<run>/best.pt','<run>/split.json','test','<run>/eval')"

# Single-image inference (offline)
python -m models.defect_cnn.inference --image <file.jpg> --checkpoint <run>/best.pt --thresholds <run>/eval/thresholds.json
```

## Leakage and test-set rules (enforced in code)

- The test split is written to `split.json` and never loaded during training
  (`test_images_loaded_during_training` = 0 in `train_summary.json`).
- Thresholds are tuned on validation only. Tuning on `test` raises an error.
- Test evaluation without a validation-tuned `thresholds.json` for the same checkpoint raises an error.
- Normalisation statistics come from the training split only.
- Augmentation happens on the fly. No augmented copies are written to disk, so they cannot cross splits.
- Images that fail integrity checks are excluded and listed in `split.json`.

## Limitations

- Visible surface evidence only. Cannot see inside the structure or infer hidden cavities.
- Square resizing distorts aspect ratio. Hairline cracks can be lost at 128 px; tiling is the
  planned mitigation and is not yet implemented.
- Scores are uncalibrated until validation-tuned thresholds exist. Temperature scaling and
  ECE are planned but not implemented.
- Blur and exposure warnings are heuristic thresholds, not calibrated.
- Non-determinism on CPU is minimised with seeds, not guaranteed bit-identical.
