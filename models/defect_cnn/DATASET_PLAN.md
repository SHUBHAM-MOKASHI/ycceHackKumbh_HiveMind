# Dataset acquisition plan for the defect CNN (Phase 2B)

Status: **CODEBRIM approved and in use (18 Dec 2026).** Annotations inspected; see
[`CODEBRIM_INSPECTION.md`](CODEBRIM_INSPECTION.md) for verified class names, counts and the
range-request download method. SDNET2018 not downloaded.

## 1. CODEBRIM: verified facts

| Item | Verified value | Source |
|---|---|---|
| Official record | Zenodo record 2620293, version 1.0, published 2019-04-01 | https://zenodo.org/records/2620293 |
| DOI | 10.5281/zenodo.2620293 | same |
| Access | Open | same |
| Licence | "Other (Non-Commercial)". Terms: non-commercial research and educational use only; no redistribution of the dataset; attribution required; trained models that do not contain the data may be shared under the same terms; provided "AS IS". | licence file on the same record: https://zenodo.org/records/2620293/files/license.md |
| Citation | Mundt et al., CVPR 2019 workshop, "Meta-learning Convolutional Neural Architectures for Multi-target Concrete Defect Classification with the COncrete DEfect BRidge IMage Dataset" | https://arxiv.org/abs/1904.08486 |
| Defect classes | Five defect types ("five commonly appearing concrete defects"), plus background. **Names not verified** on the record or paper. The plan names crack, spalling, efflorescence, exposed rebar and corrosion stain. Confirm from the downloaded README. | arXiv abstract |
| Task type | Multi-target, with overlapping defects possible (multi-label in practice). Confirm from the annotation files. | arXiv abstract |

### Files on the record (total 36.4 GB)

| File | Size | Use for us |
|---|---:|---|
| `CODEBRIM_original_images.zip` | 8.3 GB | Full-resolution images with bounding-box annotations. **Recommended first download.** Gives source image IDs for leakage-safe grouping. |
| `CODEBRIM_classification_dataset.zip` | 7.9 GB | Pre-cropped patches with labels and an official train/val/test split. Use only after its filenames are checked for source IDs, because patches from one photo can land in different splits. |
| `CODEBRIM_cropped_dataset.zip` | 7.9 GB | Crops from bounding boxes. Same caveat as above. |
| `CODEBRIM_classification_balanced_dataset.zip` | 12.2 GB | **Do not use.** It replicates training images, which creates duplicates and leakage. |
| `license.md` | 2.4 kB | Read before use. Already quoted above. |

### Storage

- Downloading only the original images: 8.3 GB zip plus about the same again when extracted, roughly 17 GB in total.
- Free space on C: was 38.7 GB at the Phase 2A check. Recheck before downloading.

### Training time (ESTIMATE, not measured)

- Model at 128 px: about 0.9 GFLOP per training example (forward plus backward).
- Per 10,000 patches per epoch: about 9 TFLOP. At an assumed 30–80 GFLOP/s effective CPU throughput, that is roughly 2–5 minutes per epoch.
- The patch count is **unknown until the archive is inspected**. Total training time follows from it. Measure on a 1-epoch timed run before committing.

## 2. SDNET2018: verified facts and limits

| Item | Verified value | Source |
|---|---|---|
| Repository | Utah State University, DOI 10.15142/T3TD19 | https://digitalcommons.usu.edu/all_datasets/48 |
| Licence | CC BY 4.0 (the page badge says cc-by-3.0; the linked licence is CC BY 4.0) | same |
| File | `SDNET2018.zip`, about 504 MB | same |
| Labels | Each 256 × 256 subimage: **C** (cracked) or **U** (uncracked). No other defect annotations. | same |
| Source types | 230 original images: 54 bridge decks, 72 walls, 104 pavements | same |
| Mirror | IEEE DataPort, DOI 10.21227/jpvp-3z39 | https://ieee-dataport.org/documents/sdnet2018-concrete-crack-image-dataset-machine-learning-applications |

### Is SDNET2018 safe to use? Yes, for crack only, with masking

Treating an uncracked label as "no defect" would be a scientific error. SDNET2018 annotates only cracks. An uncracked surface can still have spalling, exposed rebar or corrosion. So:

- SDNET `crack` = 1 for cracked, 0 for uncracked.
- Every other class is **blank (unknown)**. The adapter writes blanks, and the loss and metrics ignore them. This is now implemented.
- SDNET images are useful only for the crack output. They are not used to learn the absence of other defects.
- The folder layout inside the zip has not been inspected. The adapter takes crack and uncracked folder names as **explicit arguments**. It does not guess them from names.

## 3. Leakage controls

- **Structure identifier required.** Every manifest row needs one. The grouped split uses it, so no structure appears in two splits. Adapters fail when they cannot derive one.
- **SDNET:** the structure ID is the original-image number parsed from the file name, using a regex that the caller provides. This must be checked against the real names.
- **CODEBRIM:** the source-image ID must come from the original-images archive or from the classification filenames. Unverified until inspected.
- **Augmentation** happens on the fly and writes nothing to disk.
- **Test split** is never used for training or for choosing thresholds.

## 4. Approval requested

Please approve, or amend, each item before I proceed:

1. Download **`CODEBRIM_original_images.zip`** (8.3 GB) from the Zenodo record above into a folder outside the repository, for example `D:\datasets\codebrim\`. The `D:` drive should be checked for space first.
2. Download **`SDNET2018.zip`** (504 MB) from the USU record above into `D:\datasets\sdnet2018\`.
3. Confirm the project is **non-commercial research or education**, which the CODEBRIM licence requires. A rescue-tool project may be judged commercial; if so, CODEBRIM cannot be used as-is.
4. Agree that **dataset files stay outside the git repository**, and that only manifests and trained checkpoints (which contain no data) may be shared.

After approval I will: unpack the archives, inspect the README and annotation files, verify class names and counts, write the real CODEBRIM and SDNET manifests, and only then start the timed training run.

## 5. Commands (to run after approval; the commands are not executed yet)

```powershell
# Create the dataset folders outside the repository
New-Item -ItemType Directory -Force -Path D:\datasets\codebrim, D:\datasets\sdnet2018

# Download with the browser or curl from the Zenodo record page, then verify the md5 printed there:
#   CODEBRIM_original_images.zip  md5:27baf3a036d0b7d757ff4df47c08c449
#   SDNET2018.zip  (checksum not yet verified; read it from the USU page first)
Get-FileHash D:\datasets\codebrim\CODEBRIM_original_images.zip -Algorithm MD5
```
