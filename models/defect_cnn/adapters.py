"""Dataset conversion adapters that produce the CSV manifest used by data.py.

Rules shared by all adapters:
* A class the source does not annotate is written as a BLANK cell (UNKNOWN), never 0.
* Every row needs a source structure identifier, which becomes structure_id. Grouped
  splitting depends on it, so an adapter fails loudly when it cannot derive one.
* Manifests reference images in place. Dataset files are never copied into the repository.

Dataset-specific layouts are configured by explicit arguments. Defaults that depend on
an unverified layout are documented as such and must be checked against the real files
before use.
"""

from __future__ import annotations

import csv
import os
import re
from collections import Counter
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp")
CANONICAL_CLASSES: Tuple[str, ...] = (
    "none",
    "crack",
    "spalling",
    "efflorescence",
    "exposed_reinforcement",
    "corrosion",
    "other_unknown",
)


class AdapterError(ValueError):
    """The source layout or annotations cannot be converted without guessing."""


def _relpath_for_manifest(image_path: str, manifest_path: str) -> str:
    try:
        return os.path.relpath(os.path.abspath(image_path), os.path.dirname(os.path.abspath(manifest_path)))
    except ValueError:  # different drive on Windows
        return os.path.abspath(image_path)


def write_manifest(
    rows: Sequence[dict],
    label_names: Sequence[str],
    manifest_path: str,
) -> dict:
    """rows: dicts with image_path (absolute), structure_id, labels {name: 1|0|None}."""
    if not rows:
        raise AdapterError("no rows to write")
    os.makedirs(os.path.dirname(os.path.abspath(manifest_path)), exist_ok=True)
    seen = set()
    with open(manifest_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["image_path", "structure_id", *label_names])
        for row in rows:
            key = os.path.normcase(os.path.abspath(row["image_path"]))
            if key in seen:
                raise AdapterError(f"duplicate image: {row['image_path']}")
            seen.add(key)
            if not str(row["structure_id"]).strip():
                raise AdapterError(f"empty structure_id for {row['image_path']}")
            cells = []
            for name in label_names:
                value = row["labels"].get(name)
                if value is None:
                    cells.append("")
                elif value in (0, 1):
                    cells.append(str(int(value)))
                else:
                    raise AdapterError(f"label {name} must be 0, 1 or None, got {value!r}")
            writer.writerow([_relpath_for_manifest(row["image_path"], manifest_path), row["structure_id"], *cells])
    return {"rows": len(rows), "manifest": os.path.abspath(manifest_path)}


def sdnet2018_manifest(
    root: str,
    manifest_path: str,
    crack_folders: Iterable[str],
    nocrack_folders: Iterable[str],
    group_pattern: str,
    source_name: str = "SDNET2018",
) -> dict:
    """Convert an extracted SDNET2018 tree into a manifest.

    * crack_folders / nocrack_folders: folder NAMES (any path component) that mean
      'cracked' or 'uncracked'. They must be supplied after inspecting the extracted tree.
      Nothing is inferred from names.
    * crack = 1 for cracked, 0 for uncracked. Every other class is BLANK, because SDNET2018
      does not annotate spalling, exposed reinforcement, corrosion or other damage. An
      uncracked surface may still show those defects.
    * structure_id = source_name + the first capture group of group_pattern applied to the
      file stem. Required, or the adapter fails.
    """
    crack_set = {f.lower() for f in crack_folders}
    nocrack_set = {f.lower() for f in nocrack_folders}
    if not crack_set or not nocrack_set:
        raise AdapterError("both crack_folders and nocrack_folders must be given explicitly")
    if crack_set & nocrack_set:
        raise AdapterError(f"folder listed as both cracked and uncracked: {sorted(crack_set & nocrack_set)}")
    pattern = re.compile(group_pattern)

    rows: List[dict] = []
    unmapped: Counter = Counter()
    bad_names: List[str] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        parts = {p.lower() for p in os.path.relpath(dirpath, root).split(os.sep)}
        for filename in filenames:
            if os.path.splitext(filename)[1].lower() not in IMAGE_EXTENSIONS:
                continue
            is_crack = bool(parts & crack_set)
            is_nocrack = bool(parts & nocrack_set)
            if is_crack == is_nocrack:
                unmapped[os.path.relpath(dirpath, root).replace(os.sep, "/")] += 1
                continue
            stem = os.path.splitext(filename)[0]
            match = pattern.match(stem)
            if not match or not match.groups():
                bad_names.append(filename)
                continue
            rows.append(
                {
                    "image_path": os.path.join(dirpath, filename),
                    "structure_id": f"{source_name}-{match.group(1)}",
                    "labels": {"crack": 1 if is_crack else 0},
                }
            )
    if bad_names:
        raise AdapterError(
            f"{len(bad_names)} file names do not match group_pattern {group_pattern!r}; "
            f"examples: {bad_names[:5]}"
        )
    if not rows:
        raise AdapterError("no images matched the crack/uncracked folder lists")

    label_names = list(CANONICAL_CLASSES)
    for row in rows:
        full = {name: None for name in label_names}
        full.update(row["labels"])
        row["labels"] = full
    info = write_manifest(rows, label_names, manifest_path)
    info["unmapped_folders"] = dict(unmapped)
    return info


def generic_table_manifest(
    source_csv: str,
    image_root: str,
    manifest_path: str,
    image_column: str,
    group_column: str,
    label_map: Dict[str, str],
) -> dict:
    """Convert a source annotation table into a manifest.

    label_map: source column name -> canonical class name. Source cells must be 0, 1 or
    blank. Canonical classes not in the map are BLANK (unknown) for every row.
    """
    bad = [c for c in label_map.values() if c not in CANONICAL_CLASSES]
    if bad:
        raise AdapterError(f"label_map targets unknown classes: {bad}")
    with open(source_csv, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        for column in [image_column, group_column, *label_map.keys()]:
            if column not in header:
                raise AdapterError(f"source table is missing column '{column}'")
        rows: List[dict] = []
        for line_no, record in enumerate(reader, start=2):
            name = (record[image_column] or "").strip()
            group = (record[group_column] or "").strip()
            if not name or not group:
                raise AdapterError(f"line {line_no}: image or group value is empty")
            labels = {c: None for c in CANONICAL_CLASSES}
            for source_col, canon in label_map.items():
                raw = (record[source_col] or "").strip()
                if raw == "":
                    labels[canon] = None
                elif raw in ("0", "1"):
                    labels[canon] = int(raw)
                else:
                    raise AdapterError(f"line {line_no}: column '{source_col}' must be 0, 1 or blank, got {raw!r}")
            rows.append(
                {
                    "image_path": os.path.join(image_root, name),
                    "structure_id": group,
                    "labels": labels,
                }
            )
    missing_files = [r["image_path"] for r in rows if not os.path.isfile(r["image_path"])]
    if missing_files:
        raise AdapterError(f"{len(missing_files)} listed images are missing; examples: {missing_files[:3]}")
    return write_manifest(rows, list(CANONICAL_CLASSES), manifest_path)


def summarize_manifest(manifest_path: str) -> dict:
    """Counts per class (positive / negative / unknown) and structure count."""
    with open(manifest_path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        names = [c for c in (reader.fieldnames or []) if c not in ("image_path", "structure_id")]
        counts = {n: {"positive": 0, "negative": 0, "unknown": 0} for n in names}
        structures = set()
        n_rows = 0
        for record in reader:
            n_rows += 1
            structures.add(record["structure_id"])
            for n in names:
                raw = (record[n] or "").strip()
                key = "positive" if raw == "1" else "negative" if raw == "0" else "unknown"
                counts[n][key] += 1
    return {"rows": n_rows, "structures": len(structures), "classes": counts}
