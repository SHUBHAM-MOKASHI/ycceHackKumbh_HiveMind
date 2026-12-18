# CODEBRIM inspection (Phase P0.2)

**Date:** 18 Dec 2026. **Status:** annotations fully inspected. Image download in progress.
Every number below was computed from the real files. Reproduce with:

```bash
python -m models.defect_cnn.codebrim stats --annotations <original_dataset>/annotations
```

## 1. Source and licence (verified against the Zenodo API)

| Item | Value |
|---|---|
| Record | Zenodo 2620293, v1.0, published 2019-04-01, open access |
| Licence | `other-nc`. license.md: non-commercial research and education only. No redistribution. No commercial gain from derivative works, including trained models. Models without data may be shared non-commercially. Citation required. |
| Citation | Mundt, Majumder, Murali, Panetsos, Ramesh. "Meta-learning Convolutional Neural Architectures for Multi-target Concrete Defect Classification with the COncrete DEfect BRidge IMage Dataset", CVPR 2019 |
| File used | `CODEBRIM_original_images.zip`, 8,310,630,622 bytes, md5 `27baf3a036d0b7d757ff4df47c08c449` |

**Data location:** `D:\datasets\codebrim\` (outside the repository). Nothing from the dataset is committed.

## 2. How the archive was read

The network here sustains only about 50 KB/s on a single connection, so the whole archive would take about two days. Zenodo serves byte ranges, so instead:

1. Read the zip's central directory with range requests. The archive uses **32-bit offsets that wrap past 4 GiB** (it is not zip64-compliant), so member offsets were unwrapped by monotonic order. The central directory then sits exactly at `size − 22 − cd_size`.
2. Fetched all 1,052 XML members (16 parallel range requests).
3. Fetched the 1,052 **annotated** images the same way (about 5.5 GB, about 0.5 MB/s aggregate). Each member is checked against its uncompressed size from the central directory.

The 538 unannotated images are not downloaded (see §4).

## 3. Archive layout

```
original_dataset/
  images/        1,590 JPEG files  image_XXXXXXX.jpg
  annotations/   1,052 XML files   image_XXXXXXX.xml   (Pascal-VOC-like, see codebrim.py docstring)
__MACOSX/        macOS resource forks (ignored)
```

## 4. Annotation statistics

| Quantity | Value |
|---|---:|
| Images | 1,590 |
| XML files | 1,052 |
| XML files with zero boxes | 28 |
| Images with **no** XML | 538 |
| Boxes | **5,233** |
| Boxes flagged `difficult` | 418 |
| Object name `defect` / `defectww` | 5,144 / 89 |
| Boxes with no flag at all | 3 |
| Boxes with Background + a defect | 0 |

**Discrepancy:** the project brief states 5,354 annotated bounding boxes. The released XML files contain **5,233** boxes. Of those, 5,181 carry at least one defect flag, 49 are background boxes, and 3 have no flag. Reports must use the counted figure.

### 4.1 Boxes per class (multi-label: one box can count in several rows)

| CODEBRIM flag | Canonical class | Boxes |
|---|---|---:|
| Crack | `crack` | 2,502 |
| Spallation | `spalling` | 1,892 |
| CorrosionStain | `corrosion` | 1,550 |
| ExposedBars | `exposed_reinforcement` | 1,502 |
| Efflorescence | `efflorescence` | 828 |
| Background | `none` | 49 |

### 4.2 Co-occurrence (pairs of flags on the same box)

| Pair | Boxes |
|---|---:|
| Spallation & ExposedBars | 1,335 |
| Spallation & CorrosionStain | 1,011 |
| ExposedBars & CorrosionStain | 958 |
| Crack & CorrosionStain | 231 |
| Crack & Spallation | 216 |
| Crack & Efflorescence | 187 |
| Efflorescence & CorrosionStain | 184 |
| Crack & ExposedBars | 102 |
| Spallation & Efflorescence | 68 |
| Efflorescence & ExposedBars | 42 |

30 distinct label combinations occur. The most common are Crack alone (2,036), Spallation + ExposedBars + CorrosionStain (786), Efflorescence alone (516), Spallation + ExposedBars (434), Spallation alone (307) and CorrosionStain alone (260).

**Consequence:** the task is genuinely multi-label. Classes are not mutually exclusive. The existing sigmoid + masked-BCE model is the right formulation, and softmax would be wrong.

### 4.3 Geometry

| Quantity | p10 | p50 | p90 |
|---|---:|---:|---:|
| Boxes per annotated image | 1 | 4 | 10 |
| Shorter box side (px) | 126 | 313 | 926 |
| Box area / image area | 0.33 % | 1.9 % | 13.7 % |

Most boxes are a small part of a large photograph. Classifying the whole image resized to 128 px would make most defects a few pixels wide, so the adapter **crops each box** instead.

## 5. Decisions taken in the adapter (`codebrim.py`)

| Decision | Reason |
|---|---|
| One crop per box, with a 10 % margin (configurable) | The defect fills the crop, matching the 128 px model input |
| The five defect flags map 1:1 to canonical classes. `efflorescence` was added to `CANONICAL_CLASSES`. | The brief requires all five classes |
| Background box → `none` = 1 and all five defects = 0 | This is the dataset authors' explicit label |
| Box without any flag → skipped and counted (3 boxes) | Cannot be labelled without guessing |
| `other_unknown` → blank (unknown) | CODEBRIM does not annotate it |
| Images without XML → not used | A missing annotation is not evidence of no defect |
| No background sampled from regions outside boxes | Annotators may not have boxed every defect |
| `structure_id` = source image (default) or block of consecutive image numbers (`--group-block N`) | File names carry no bridge ID. Per-image grouping is the minimum guard against leakage. |
| `difficult` boxes kept by default; `--exclude-difficult` available | Recorded per crop in `*_crops_meta.csv`, so metrics can be stratified |

## 6. Known limitations and open risks

- **Few background samples (49).** The `none` class will likely fall below `--min-positives` in validation and be excluded by `derive_label_space`, with the reason recorded. Per-class defect detection is unaffected.
- **No bridge-level grouping: confirmed leakage risk (see section 7).** The same surface appears in several images whose numbers are far apart, so neither per-image grouping nor `--group-block` keeps them together. Do not report held-out metrics from a per-image split as generalisation to unseen structures.
- **Crop scale vs tiling.** Training crops are box-sized, while tiling inference scores fixed native-resolution tiles. The two see defects at different scales. Any tiling result must be measured, not assumed.
- **Domain.** The photographs are bridge inspections, not collapsed rubble. Performance on rubble is unknown.
- **Licence.** Non-commercial only. Trained checkpoints may be shared only under the same non-commercial terms.

## 7. Full build and image checks (after downloading all annotated images)

**Download integrity.** All 1,052 annotated images were fetched by HTTP range requests from the Zenodo zip. Each was checked against the CRC-32 and size in the zip's central directory: 1,052 / 1,052 match, 0 failures. Every XML has its image.

**EXIF orientation.** 58 images carry an EXIF rotation tag (3, 6 or 8). Their XML sizes match the *raw* pixel dimensions, and boxes drawn in the raw frame land on visible defects in a 12-image visual check. The adapter therefore crops raw pixels and does not apply the EXIF rotation. These crops are stored sideways or upside down, which is harmless for classification.

**Size mismatches (excluded).** 10 images are 6000x4000 files whose XML says 4608x3456 (another aspect ratio: 3:2 vs 4:3). Boxes drawn as written or rescaled to the file size do not clearly land on defects in a visual check, so the XML may describe a different photo. The adapter fails on these by default. With `--skip-size-mismatch` it excludes them and lists each one in the report. 6 of the 10 have boxes (7 boxes in total); the excluded images are numbered between 197 and 297.

**Build** (`--max-side 512 --skip-size-mismatch`, margin 0.1, min side 32, difficult kept). Output is in `D:\datasets\codebrim` (outside the repo):

| Count | Value |
|---|---|
| XML files | 1,052 |
| Images used | 1,018 (28 XMLs without boxes, 6 excluded for size mismatch) |
| Boxes | 5,226 (5,233 minus 7 excluded) |
| Crops written | 5,222 (3 boxes with no flag, 1 box too small) |
| Positives | crack 2,498 · spalling 1,888 · corrosion 1,547 · exposed_reinforcement 1,500 · efflorescence 826 · none 49 |

**Near-duplicate check.** For each image, a 32x32 grayscale correlation and a 64-bit difference hash were computed:

- An image's nearest neighbour is within 1 image number for only 0.1 % of images, and within 10 numbers for 4.4 %. **Image numbers are not shot order.**
- Of 62 pairs with correlation >= 0.9, `--group-block` 5 / 10 / 20 / 50 would still split 98 / 98 / 92 / 77 % across groups.
- Looking at the top pairs: several are the same surface photographed twice (for example 975/995, 967/975, 216/238, 512/536). Others are only similar-looking plain concrete (for example 471/703, 452/679). Whole-image correlation alone is too crude to define groups.

**Consequence.** A per-image split leaks same-surface views between train and test, so scores on such a test set will likely be optimistic. Grouping needs a stronger same-scene test (for example local-feature matching) or an external split. No training has been run.

## 8. Structure grouping for leakage-safe splits (2026-12-19)

CODEBRIM gives no structure or bridge ID, so overlapping photos of the same surface are linked by
local-feature matching (`codebrim_groups.py`) and merged into groups that are never split across
train, validation and test.

| Item | Value |
|---|---|
| Images | 1,017 source images of the m10/s512 crop build |
| Pairs checked | all 516,636 (no shortlist: the thumbnail shortlist missed 54–62 % of true links on a probe) |
| Features | ORB, 1,500 per image, CLAHE grayscale, long side 768 px |
| Link rule | ratio 0.8, RANSAC 6 px, ≥ 30 inliers, inlier box ≥ 0.05 of both images |
| Result | 669 links, 546 groups, 385 singletons, largest group 60 images (352 crops, 6.7 % of crops) |

Calibration (visual check of 16 random pairs per band, plus component sizes):

| Inliers | Pairs (spread ≥ 0.05) | Visual check | Largest component if used as threshold |
|---|---|---|---|
| 20–29 | 162 | not inspected | 336 (T=20) — false links chain groups together |
| 30–39 | 70 | about half the same spot; false ones mostly blank concrete, one hub image (605) | 60 |
| 40–49 | 50 | about 3 in 4 the same spot; one false (hub image 617) | 46 |

A false link only merges two groups (worse split balance, no leakage); a missed link lets the same
surface appear in train and test. The lower threshold (30) was therefore chosen.

Limits:
* Groups capture *overlapping views*, not bridges: two photos of different spots on the same bridge
  stay in different groups. Leakage through same-bridge appearance (lighting, concrete, camera) is
  reduced, not removed. Test metrics should be read with this in mind.
* Some photos carry a camera date stamp; matches on it can create false links (seen at low inlier
  counts). Not masked.

Manifest rebuilt with groups (same crops and counts as §7):

```bash
python -m models.defect_cnn.codebrim_groups --images <original_dataset/images> \
    --only-from D:/datasets/codebrim/manifest_m10_s512_crops_meta.csv --out D:/datasets/codebrim/groups_all_t30.csv
python -m models.defect_cnn.codebrim --root <original_dataset> --crops D:/datasets/codebrim/crops_m10_s512_g30 \
    --manifest D:/datasets/codebrim/manifest_m10_s512_g30.csv --max-side 512 --skip-size-mismatch \
    --groups D:/datasets/codebrim/groups_all_t30.csv
```

The groups CSV and manifest stay with the dataset (non-commercial licence), not in the repository.
