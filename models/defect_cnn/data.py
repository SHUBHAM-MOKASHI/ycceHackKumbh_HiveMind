"""Annotation manifests, image integrity checks, grouped splits and the PyTorch dataset.

Manifest format (CSV, UTF-8, one row per image):

    image_path,structure_id,<label_1>,<label_2>,...
    images/0001.jpg,S03,1,0,0,0,0
    images/0002.jpg,S03,0,0,0,0,1

* image_path   path to the image, relative to the manifest folder (or absolute)
* structure_id identifier of the physical structure or source photo session.
               Every split is grouped by this column, so related images never
               appear in two splits. Rows without it are rejected.
* label columns binary 0/1 only. Any other value is a hard error, never repaired.

Label columns are the only source of classes. Nothing is assumed beyond the file.
"""

from __future__ import annotations

import csv
import hashlib
import os
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
from PIL import Image
from torch.utils.data import Dataset

REQUIRED_COLUMNS: Tuple[str, ...] = ("image_path", "structure_id")
UNKNOWN = -1  # label value for a blank cell: excluded from loss, metrics and class counts
IMAGE_EXTENSIONS: Tuple[str, ...] = (".jpg", ".jpeg", ".png", ".bmp")
MIN_SIDE_PX = 32
MAX_ASPECT_RATIO = 4.0


class ManifestError(ValueError):
    """The annotation manifest is structurally invalid. It is never silently repaired."""


@dataclass
class Sample:
    image_path: str
    structure_id: str
    labels: Dict[str, int]


@dataclass
class Manifest:
    samples: List[Sample]
    label_names: List[str]
    csv_path: str
    sha256: str


@dataclass
class ImageCheck:
    ok: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    size: Optional[Tuple[int, int]] = None


def file_sha256(path: str, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(chunk_size), b""):
            digest.update(block)
    return digest.hexdigest()


def load_manifest(csv_path: str, image_root: Optional[str] = None) -> Manifest:
    """Parse and strictly validate the manifest. Raises ManifestError on any structural fault."""
    base = image_root or os.path.dirname(os.path.abspath(csv_path))
    with open(csv_path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ManifestError("manifest has no header row")
        header = [name.strip() for name in reader.fieldnames]
        missing = [name for name in REQUIRED_COLUMNS if name not in header]
        if missing:
            raise ManifestError(f"manifest is missing required columns: {missing}")
        label_names = [name for name in header if name not in REQUIRED_COLUMNS]
        if not label_names:
            raise ManifestError("manifest has no label columns")
        if len(set(header)) != len(header):
            raise ManifestError("manifest has duplicate column names")

        samples: List[Sample] = []
        seen_paths = set()
        for line_no, row in enumerate(reader, start=2):
            row = {key.strip(): (value or "") for key, value in row.items() if key is not None}
            raw_path = row["image_path"].strip()
            structure_id = row["structure_id"].strip()
            if not raw_path:
                raise ManifestError(f"line {line_no}: empty image_path")
            if not structure_id:
                raise ManifestError(
                    f"line {line_no}: empty structure_id. Grouped splitting requires it."
                )
            full_path = raw_path if os.path.isabs(raw_path) else os.path.join(base, raw_path)
            full_path = os.path.normpath(full_path)
            key = os.path.normcase(full_path)
            if key in seen_paths:
                raise ManifestError(f"line {line_no}: duplicate image_path {raw_path}")
            seen_paths.add(key)

            labels: Dict[str, int] = {}
            for name in label_names:
                value = row[name].strip()
                if value == "":
                    # Blank = UNKNOWN. Never read as negative: a source that does not
                    # annotate a class (e.g. SDNET2018 for spalling) must not teach "absent".
                    labels[name] = UNKNOWN
                elif value in ("0", "1"):
                    labels[name] = int(value)
                else:
                    raise ManifestError(
                        f"line {line_no}: label '{name}' must be 0, 1 or blank (unknown), got '{value}'"
                    )
            samples.append(Sample(image_path=full_path, structure_id=structure_id, labels=labels))

    if not samples:
        raise ManifestError("manifest contains no rows")
    return Manifest(
        samples=samples,
        label_names=label_names,
        csv_path=os.path.abspath(csv_path),
        sha256=file_sha256(csv_path),
    )


def check_image(path: str) -> ImageCheck:
    """Integrity check for one image file. Invalid files are reported, not raised."""
    if not os.path.isfile(path):
        return ImageCheck(ok=False, errors=["file not found"])
    extension = os.path.splitext(path)[1].lower()
    if extension not in IMAGE_EXTENSIONS:
        return ImageCheck(ok=False, errors=[f"unsupported extension '{extension}'"])

    try:
        with Image.open(path) as probe:
            probe.verify()  # detects truncated or corrupt files without decoding fully
        with Image.open(path) as image:
            width, height = image.size
            mode = image.mode
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        return ImageCheck(ok=False, errors=[f"cannot decode image ({type(exc).__name__})"])

    errors: List[str] = []
    warnings: List[str] = []
    if min(width, height) < MIN_SIDE_PX:
        errors.append(f"image too small: {width}x{height}, minimum side is {MIN_SIDE_PX} px")
    if max(width, height) / max(min(width, height), 1) > MAX_ASPECT_RATIO:
        warnings.append(f"extreme aspect ratio {width}x{height}; square resizing will distort it")
    if mode not in ("RGB",):
        warnings.append(f"image mode {mode} will be converted to RGB")
    return ImageCheck(ok=not errors, errors=errors, warnings=warnings, size=(width, height))


def validate_manifest(manifest: Manifest) -> dict:
    """Check every image. Returns valid samples plus a rejection and warning report."""
    valid: List[Sample] = []
    rejected: List[dict] = []
    warnings: List[dict] = []
    for sample in manifest.samples:
        check = check_image(sample.image_path)
        if check.ok:
            valid.append(sample)
            if check.warnings:
                warnings.append({"image_path": sample.image_path, "warnings": check.warnings})
        else:
            rejected.append({"image_path": sample.image_path, "errors": check.errors})
    return {
        "valid_samples": valid,
        "rejected": rejected,
        "warnings": warnings,
        "total_rows": len(manifest.samples),
    }


def grouped_split(
    samples: Sequence[Sample],
    seed: int,
    val_fraction: float = 0.15,
    test_fraction: float = 0.15,
) -> Dict[str, List[Sample]]:
    """Split by structure_id so no structure contributes images to two splits.

    Augmentation is applied on the fly to training samples only. No augmented copies
    are written to disk, so augmented images cannot cross splits.
    """
    from sklearn.model_selection import GroupShuffleSplit

    if not 0 < val_fraction < 1 or not 0 < test_fraction < 1 or val_fraction + test_fraction >= 1:
        raise ValueError("val_fraction and test_fraction must be in (0,1) and sum to less than 1")

    groups = np.array([sample.structure_id for sample in samples])
    unique_groups = np.unique(groups)
    if len(unique_groups) < 3:
        raise ValueError(
            f"grouped split needs at least 3 distinct structure_id values, found {len(unique_groups)}"
        )

    indices = np.arange(len(samples))
    outer = GroupShuffleSplit(n_splits=1, test_size=test_fraction, random_state=seed)
    trainval_idx, test_idx = next(outer.split(indices, groups=groups))
    inner = GroupShuffleSplit(
        n_splits=1,
        test_size=val_fraction / (1.0 - test_fraction),
        random_state=seed + 1,
    )
    train_rel, val_rel = next(inner.split(trainval_idx, groups=groups[trainval_idx]))
    train_idx = trainval_idx[train_rel]
    val_idx = trainval_idx[val_rel]

    splits = {
        "train": [samples[i] for i in sorted(train_idx)],
        "val": [samples[i] for i in sorted(val_idx)],
        "test": [samples[i] for i in sorted(test_idx)],
    }
    for name, group_set in (
        ("train", {s.structure_id for s in splits["train"]}),
        ("val", {s.structure_id for s in splits["val"]}),
        ("test", {s.structure_id for s in splits["test"]}),
    ):
        if not group_set:
            raise ValueError(f"the {name} split is empty; provide more structures or images")
    overlap = (
        {s.structure_id for s in splits["train"]} & {s.structure_id for s in splits["val"]}
    ) | (
        {s.structure_id for s in splits["train"]} & {s.structure_id for s in splits["test"]}
    ) | (
        {s.structure_id for s in splits["val"]} & {s.structure_id for s in splits["test"]}
    )
    if overlap:  # defensive: GroupShuffleSplit should never produce this
        raise RuntimeError(f"structure leakage between splits: {sorted(overlap)}")
    return splits


def derive_label_space(
    train: Sequence[Sample],
    val: Sequence[Sample],
    label_names: Sequence[str],
    min_positives: int,
) -> Tuple[List[str], Dict[str, str]]:
    """Keep only labels with enough positives in both train and val.

    Returns (kept_classes, excluded_with_reason). A label that cannot be learned or
    evaluated is excluded and reported, not guessed.
    """
    kept: List[str] = []
    excluded: Dict[str, str] = {}
    for name in label_names:
        pos_train = sum(1 for sample in train if sample.labels[name] == 1)
        pos_val = sum(1 for sample in val if sample.labels[name] == 1)
        if pos_train >= min_positives and pos_val >= min_positives:
            kept.append(name)
        else:
            excluded[name] = (
                f"train positives={pos_train}, val positives={pos_val}; "
                f"need at least {min_positives} in each split"
            )
    if not kept:
        raise ValueError("no label has enough positives in both train and val splits")
    return kept, excluded


def class_distribution(samples: Sequence[Sample], classes: Sequence[str]) -> dict:
    """Known positives, known negatives and unknown (blank) counts per class."""
    positives = {name: 0 for name in classes}
    negatives = {name: 0 for name in classes}
    unknown = {name: 0 for name in classes}
    for sample in samples:
        for name in classes:
            value = sample.labels[name]
            if value == 1:
                positives[name] += 1
            elif value == 0:
                negatives[name] += 1
            else:
                unknown[name] += 1
    return {
        "n_images": len(samples),
        "n_structures": len({s.structure_id for s in samples}),
        "positives": positives,
        "negatives": negatives,
        "unknown": unknown,
    }


def preprocess_pil(image: Image.Image, resolution: int) -> np.ndarray:
    """RGB, square resize (documented distortion), float32 HWC in [0, 1]."""
    rgb = image.convert("RGB").resize((resolution, resolution), Image.BILINEAR)
    return np.asarray(rgb, dtype=np.float32) / 255.0


def compute_channel_stats(samples: Sequence[Sample], resolution: int) -> Tuple[List[float], List[float]]:
    """Per-channel mean and std from the TRAINING split only (never val or test)."""
    total = np.zeros(3, dtype=np.float64)
    total_sq = np.zeros(3, dtype=np.float64)
    count = 0
    for sample in samples:
        with Image.open(sample.image_path) as image:
            array = preprocess_pil(image, resolution).reshape(-1, 3).astype(np.float64)
        total += array.sum(axis=0)
        total_sq += (array ** 2).sum(axis=0)
        count += array.shape[0]
    if count == 0:
        raise ValueError("cannot compute statistics from an empty split")
    mean = total / count
    std = np.sqrt(np.maximum(total_sq / count - mean ** 2, 1e-12))
    return mean.tolist(), np.maximum(std, 1e-3).tolist()


class DefectDataset(Dataset):
    """Loads, resizes, normalises and (optionally) augments samples.

    Augmentation uses the global torch RNG. Use num_workers=0 and a fixed seed for
    reproducible epochs.
    """

    def __init__(
        self,
        samples: Sequence[Sample],
        classes: Sequence[str],
        resolution: int,
        mean: Sequence[float],
        std: Sequence[float],
        augment: bool = False,
    ) -> None:
        self.samples = list(samples)
        self.classes = list(classes)
        self.resolution = resolution
        self.augment = augment
        self.mean = torch.tensor(mean, dtype=torch.float32).view(3, 1, 1)
        self.std = torch.tensor(std, dtype=torch.float32).view(3, 1, 1)

    def __len__(self) -> int:
        return len(self.samples)

    def _random_crop(self, image: Image.Image) -> Image.Image:
        width, height = image.size
        scale = float(torch.empty(1).uniform_(0.7, 1.0))
        side = int(round(min(width, height) * scale ** 0.5))
        side = max(side, 1)
        left = int(torch.randint(0, width - side + 1, (1,)))
        top = int(torch.randint(0, height - side + 1, (1,)))
        return image.crop((left, top, left + side, top + side))

    def _augment_tensor(self, x: torch.Tensor) -> torch.Tensor:
        # Geometric: flips and 90-degree rotations (defect textures are roughly isotropic).
        if float(torch.rand(1)) < 0.5:
            x = torch.flip(x, dims=[2])
        if float(torch.rand(1)) < 0.5:
            x = torch.flip(x, dims=[1])
        k = int(torch.randint(0, 4, (1,)))
        if k:
            x = torch.rot90(x, k, dims=[1, 2])
        # Photometric: brightness and contrast only. Hue is not changed, because rust
        # colour is evidence for corrosion.
        brightness = float(torch.empty(1).uniform_(0.8, 1.2))
        contrast = float(torch.empty(1).uniform_(0.8, 1.2))
        mean_level = x.mean()
        x = (x - mean_level) * contrast + mean_level
        x = x * brightness
        return x.clamp(0.0, 1.0)

    def __getitem__(self, index: int) -> Tuple[torch.Tensor, torch.Tensor]:
        sample = self.samples[index]
        with Image.open(sample.image_path) as image:
            image = image.convert("RGB")
            if self.augment:
                image = self._random_crop(image)
            array = preprocess_pil(image, self.resolution)
        x = torch.from_numpy(array).permute(2, 0, 1).contiguous()
        if self.augment:
            x = self._augment_tensor(x)
        x = (x - self.mean) / self.std
        y = torch.tensor([float(sample.labels[name]) for name in self.classes], dtype=torch.float32)
        return x, y


def set_global_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
