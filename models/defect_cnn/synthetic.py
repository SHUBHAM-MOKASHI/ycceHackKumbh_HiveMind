"""SYNTHETIC SMOKE DATA. For software verification only.

These images are drawn procedurally. Their labels describe the drawn shapes, not real
damage. A model that scores well on this data has shown only that the code runs and
can fit simple patterns. It is NOT scientific validation and must never be reported as
one. The generated folder carries a DATA_NOTICE.txt that says so.
"""

from __future__ import annotations

import csv
import os
from typing import Tuple

import numpy as np
from PIL import Image, ImageDraw

SMOKE_CLASSES: Tuple[str, ...] = (
    "none",
    "crack",
    "spalling",
    "exposed_reinforcement",
    "corrosion",
    "other_unknown",
)

NOTICE = (
    "SYNTHETIC SMOKE DATA. Procedurally drawn shapes, not real structural damage.\n"
    "Use only to verify that the software runs. It is not scientific validation,\n"
    "and no metric computed on this data may be reported as model performance.\n"
)


def _concrete_background(rng: np.random.Generator, size: int) -> np.ndarray:
    base = rng.normal(loc=0.55, scale=0.05, size=(size, size, 1))
    noise = rng.normal(loc=0.0, scale=0.03, size=(size, size, 3))
    rgb = np.clip(base + noise, 0.0, 1.0)
    return (rgb * 255).astype(np.uint8)


def _draw_crack(draw: ImageDraw.ImageDraw, rng: np.random.Generator, size: int) -> None:
    x, y = rng.uniform(0, size, 2)
    points = [(x, y)]
    for _ in range(8):
        x = float(np.clip(x + rng.normal(0, size * 0.06), 0, size - 1))
        y = float(np.clip(y + rng.normal(0, size * 0.06), 0, size - 1))
        points.append((x, y))
    draw.line(points, fill=(40, 40, 40), width=max(1, size // 64))


def _draw_spalling(draw: ImageDraw.ImageDraw, rng: np.random.Generator, size: int) -> None:
    cx, cy = rng.uniform(size * 0.2, size * 0.8, 2)
    r = rng.uniform(size * 0.08, size * 0.16)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(200, 200, 195))


def _draw_rebar(draw: ImageDraw.ImageDraw, rng: np.random.Generator, size: int) -> None:
    for _ in range(int(rng.integers(2, 4))):
        y = rng.uniform(size * 0.1, size * 0.9)
        draw.line([(0, y), (size, y + rng.normal(0, size * 0.03))], fill=(70, 60, 50), width=max(2, size // 40))


def _draw_corrosion(draw: ImageDraw.ImageDraw, rng: np.random.Generator, size: int) -> None:
    cx, cy = rng.uniform(size * 0.2, size * 0.8, 2)
    r = rng.uniform(size * 0.1, size * 0.2)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(150, 90, 40))


def _draw_other(draw: ImageDraw.ImageDraw, rng: np.random.Generator, size: int) -> None:
    for _ in range(int(rng.integers(20, 40))):
        x, y = rng.uniform(0, size, 2)
        draw.point((x, y), fill=(230, 230, 220))


DRAWERS = {
    "crack": _draw_crack,
    "spalling": _draw_spalling,
    "exposed_reinforcement": _draw_rebar,
    "corrosion": _draw_corrosion,
    "other_unknown": _draw_other,
}


def write_smoke_dataset(
    out_dir: str,
    n_structures: int = 8,
    per_structure: int = 8,
    resolution: int = 64,
    seed: int = 0,
    feature_probability: float = 0.4,
) -> str:
    """Write SYNTHETIC images and a manifest CSV. Returns the manifest path."""
    if n_structures < 3:
        raise ValueError("need at least 3 structures for a grouped split")
    images_dir = os.path.join(out_dir, "images")
    os.makedirs(images_dir, exist_ok=True)
    with open(os.path.join(out_dir, "DATA_NOTICE.txt"), "w", encoding="utf-8") as handle:
        handle.write(NOTICE)

    rng = np.random.default_rng(seed)
    manifest_path = os.path.join(out_dir, "manifest_SYNTHETIC_SMOKE.csv")
    with open(manifest_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["image_path", "structure_id", *SMOKE_CLASSES])
        for structure in range(n_structures):
            structure_id = f"SYN{structure:02d}"
            structure_rng = np.random.default_rng(seed * 1000 + structure)
            for index in range(per_structure):
                labels = {name: 0 for name in SMOKE_CLASSES}
                background = _concrete_background(structure_rng, resolution)
                image = Image.fromarray(background, mode="RGB")
                draw = ImageDraw.Draw(image)
                for name, drawer in DRAWERS.items():
                    if rng.random() < feature_probability:
                        drawer(draw, rng, resolution)
                        labels[name] = 1
                if not any(labels[name] for name in DRAWERS):
                    labels["none"] = 1
                filename = f"{structure_id}_{index:03d}.png"
                image.save(os.path.join(images_dir, filename))
                writer.writerow(
                    [f"images/{filename}", structure_id, *[labels[name] for name in SMOKE_CLASSES]]
                )
    return manifest_path
