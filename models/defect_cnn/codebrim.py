"""CODEBRIM adapter: original images + per-box XML annotations -> crop images + manifest.

Source: CODEBRIM v1.0, Zenodo record 2620293 (DOI 10.5281/zenodo.2620293), file
``CODEBRIM_original_images.zip``. Licence: non-commercial research and education only, no
redistribution (see the record's license.md). Crops written by this adapter are derived
data and must stay outside the repository.

Annotation format (verified on the real archive, 18 Dec 2026):

    <annotation>
      <filename>image_0000074.jpg</filename>
      <size><width>1972</width><height>2960</height><depth>3</depth></size>
      <object>                                   (0..n per file)
        <name>defect</name>                     ("defect"; 89 boxes say "defectww")
        <difficult>0</difficult>
        <bndbox><xmin/><ymin/><xmax/><ymax/></bndbox>
        <Defect>                                 (multi-hot, several flags can be 1)
          <Background/><Crack/><Spallation/><Efflorescence/><ExposedBars/><CorrosionStain/>
        </Defect>
      </object>
    </annotation>

Labelling rules (no guessing):

* Defect box: the five defect flags map 1:1 to canonical classes; ``none`` = 0;
  ``other_unknown`` = blank (CODEBRIM does not annotate it).
* Box flagged Background (and nothing else): ``none`` = 1, the five defects = 0. This is
  the dataset authors' own background label.
* Box with no flag at all: skipped and counted. It is never read as background.
* Background flag together with a defect flag: rejected as contradictory.
* Images without an XML file are not used. Missing annotation does not mean no defect.
* Regions outside the boxes are never sampled as background. Annotators may not have
  boxed every defect, so that would teach "absent" without evidence.

Grouping: CODEBRIM file names carry no bridge or structure ID. The minimum grouping is
the source image, so crops of one photograph never cross splits. ``group_block`` groups
runs of consecutive image numbers as a stricter, documented heuristic against
near-duplicate photographs of the same spot. Neither is a bridge-level grouping.
"""

from __future__ import annotations

import csv
import json
import os
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from PIL import Image

from models.defect_cnn.adapters import CANONICAL_CLASSES, AdapterError, write_manifest

SOURCE_NAME = "CODEBRIM"
SOURCE_FLAGS = ("Background", "Crack", "Spallation", "Efflorescence", "ExposedBars", "CorrosionStain")
FLAG_TO_CANONICAL: Dict[str, str] = {
    "Crack": "crack",
    "Spallation": "spalling",
    "Efflorescence": "efflorescence",
    "ExposedBars": "exposed_reinforcement",
    "CorrosionStain": "corrosion",
}
DEFECT_CLASSES = tuple(FLAG_TO_CANONICAL.values())
IMAGE_NUMBER = re.compile(r"^image_(\d+)$")

assert set(DEFECT_CLASSES) <= set(CANONICAL_CLASSES), "canonical classes must include all CODEBRIM defects"


@dataclass
class BoxAnnotation:
    index: int
    xmin: int
    ymin: int
    xmax: int
    ymax: int
    flags: Dict[str, int]
    difficult: int
    object_name: str


@dataclass
class ImageAnnotation:
    xml_path: str
    filename: str
    width: int
    height: int
    boxes: List[BoxAnnotation] = field(default_factory=list)


def _required_text(element: ET.Element, path: str, xml_path: str) -> str:
    value = element.findtext(path)
    if value is None or not value.strip():
        raise AdapterError(f"{xml_path}: missing <{path}>")
    return value.strip()


def _int(text: str, what: str, xml_path: str) -> int:
    try:
        number = float(text)
    except ValueError as exc:
        raise AdapterError(f"{xml_path}: {what} is not a number: {text!r}") from exc
    if number != int(number):
        raise AdapterError(f"{xml_path}: {what} is not an integer: {text!r}")
    return int(number)


def parse_annotation(xml_path: str) -> ImageAnnotation:
    """Parse one CODEBRIM XML file strictly. Raises AdapterError on any structural fault."""
    try:
        root = ET.parse(xml_path).getroot()
    except ET.ParseError as exc:
        raise AdapterError(f"{xml_path}: not valid XML ({exc})") from exc
    if root.tag != "annotation":
        raise AdapterError(f"{xml_path}: root element is <{root.tag}>, expected <annotation>")
    filename = _required_text(root, "filename", xml_path)
    width = _int(_required_text(root, "size/width", xml_path), "width", xml_path)
    height = _int(_required_text(root, "size/height", xml_path), "height", xml_path)
    if width <= 0 or height <= 0:
        raise AdapterError(f"{xml_path}: invalid image size {width}x{height}")

    result = ImageAnnotation(xml_path=xml_path, filename=filename, width=width, height=height)
    for index, obj in enumerate(root.findall("object")):
        where = f"object {index}"
        box = obj.find("bndbox")
        defect = obj.find("Defect")
        if box is None or defect is None:
            raise AdapterError(f"{xml_path}: {where} lacks <bndbox> or <Defect>")
        coords = [_int(_required_text(box, k, xml_path), f"{where} {k}", xml_path) for k in ("xmin", "ymin", "xmax", "ymax")]
        xmin, ymin, xmax, ymax = coords
        if not (0 <= xmin < xmax <= width and 0 <= ymin < ymax <= height):
            raise AdapterError(f"{xml_path}: {where} box {coords} outside image {width}x{height}")
        flags: Dict[str, int] = {}
        for flag in SOURCE_FLAGS:
            raw = _required_text(defect, flag, xml_path)
            if raw not in ("0", "1"):
                raise AdapterError(f"{xml_path}: {where} flag {flag} must be 0 or 1, got {raw!r}")
            flags[flag] = int(raw)
        difficult_raw = (obj.findtext("difficult") or "0").strip()
        if difficult_raw not in ("0", "1"):
            raise AdapterError(f"{xml_path}: {where} difficult must be 0 or 1, got {difficult_raw!r}")
        result.boxes.append(
            BoxAnnotation(index, xmin, ymin, xmax, ymax, flags, int(difficult_raw), (obj.findtext("name") or "").strip())
        )
    return result


def box_labels(box: BoxAnnotation) -> Optional[Dict[str, Optional[int]]]:
    """Canonical labels for one box, or None when the box carries no flag (skipped)."""
    defects_on = [f for f in FLAG_TO_CANONICAL if box.flags[f] == 1]
    background = box.flags["Background"] == 1
    if background and defects_on:
        raise AdapterError(f"box {box.index}: Background flagged together with {defects_on}")
    if not background and not defects_on:
        return None
    labels: Dict[str, Optional[int]] = {name: None for name in CANONICAL_CLASSES}
    for flag, canonical in FLAG_TO_CANONICAL.items():
        labels[canonical] = box.flags[flag]
    labels["none"] = 1 if background else 0
    return labels


def crop_box(width: int, height: int, box: BoxAnnotation, margin: float) -> tuple:
    """Box expanded by `margin` x its size on every side, clamped to the image."""
    if margin < 0:
        raise ValueError("margin must be >= 0")
    dx = int(round((box.xmax - box.xmin) * margin))
    dy = int(round((box.ymax - box.ymin) * margin))
    return (max(0, box.xmin - dx), max(0, box.ymin - dy), min(width, box.xmax + dx), min(height, box.ymax + dy))


def structure_id_for(filename: str, group_block: int) -> str:
    stem = os.path.splitext(os.path.basename(filename))[0]
    if group_block <= 1:
        return f"{SOURCE_NAME}-{stem}"
    match = IMAGE_NUMBER.match(stem)
    if not match:
        raise AdapterError(f"group_block needs names like image_0000123.jpg, got {filename!r}")
    return f"{SOURCE_NAME}-block{int(match.group(1)) // group_block:05d}x{group_block}"


def codebrim_manifest(
    dataset_root: str,
    crops_dir: str,
    manifest_path: str,
    margin: float = 0.1,
    min_side_px: int = 32,
    include_difficult: bool = True,
    group_block: int = 1,
    max_side_px: Optional[int] = None,
    allow_missing_images: bool = False,
    skip_size_mismatch: bool = False,
    groups_csv: Optional[str] = None,
    jpeg_quality: int = 95,
) -> dict:
    """Write one crop per usable box and a manifest for data.py.

    dataset_root: folder containing ``annotations/`` and ``images/`` (the archive's
    ``original_dataset`` folder). crops_dir and manifest_path must be outside the repo.
    """
    ann_dir = os.path.join(dataset_root, "annotations")
    img_dir = os.path.join(dataset_root, "images")
    if not os.path.isdir(ann_dir) or not os.path.isdir(img_dir):
        raise AdapterError(f"{dataset_root} must contain annotations/ and images/")
    if max_side_px is not None and max_side_px < min_side_px:
        raise ValueError("max_side_px must be >= min_side_px")
    os.makedirs(crops_dir, exist_ok=True)

    xml_files = sorted(f for f in os.listdir(ann_dir) if f.lower().endswith(".xml"))
    if not xml_files:
        raise AdapterError(f"no XML files in {ann_dir}")

    stats: Counter = Counter()
    groups: Optional[Dict[str, str]] = None
    if groups_csv is not None:
        if group_block > 1:
            raise AdapterError("use either groups_csv or group_block, not both")
        from models.defect_cnn.codebrim_groups import read_groups

        groups = read_groups(groups_csv)
    missing: List[str] = []
    size_mismatch: List[dict] = []
    rows: List[dict] = []
    meta: List[dict] = []
    for xml_name in xml_files:
        annotation = parse_annotation(os.path.join(ann_dir, xml_name))
        stats["xml_files"] += 1
        if os.path.splitext(annotation.filename)[0] != os.path.splitext(xml_name)[0]:
            raise AdapterError(f"{xml_name}: <filename> {annotation.filename!r} does not match the XML name")
        if not annotation.boxes:
            stats["xml_without_boxes"] += 1
            continue
        image_path = os.path.join(img_dir, annotation.filename)
        if not os.path.isfile(image_path):
            missing.append(annotation.filename)
            continue
        with Image.open(image_path) as image:
            image.load()
            if image.size != (annotation.width, annotation.height):
                if skip_size_mismatch:
                    # Boxes cannot be placed reliably: the XML may describe another photo.
                    # Excluded and listed, never rescaled by guesswork.
                    size_mismatch.append({"image": annotation.filename, "file_size": list(image.size),
                                          "xml_size": [annotation.width, annotation.height],
                                          "boxes": len(annotation.boxes)})
                    continue
                raise AdapterError(
                    f"{annotation.filename}: file is {image.size[0]}x{image.size[1]}, "
                    f"XML says {annotation.width}x{annotation.height}"
                )
            rgb = image.convert("RGB")
        stats["images_used"] += 1
        if groups is not None:
            # Checked when a crop is written: an image whose boxes are all skipped needs no group.
            structure_id = groups.get(annotation.filename)
        else:
            structure_id = structure_id_for(annotation.filename, group_block)
        for box in annotation.boxes:
            stats["boxes_total"] += 1
            labels = box_labels(box)
            if labels is None:
                stats["skipped_no_flag"] += 1
                continue
            if box.difficult and not include_difficult:
                stats["skipped_difficult"] += 1
                continue
            left, top, right, bottom = crop_box(annotation.width, annotation.height, box, margin)
            if min(right - left, bottom - top) < min_side_px:
                stats["skipped_too_small"] += 1
                continue
            if structure_id is None:
                raise AdapterError(f"{annotation.filename} is not in {groups_csv}; rebuild the groups for this image set")
            crop = rgb.crop((left, top, right, bottom))
            if max_side_px is not None and max(crop.size) > max_side_px:
                scale = max_side_px / max(crop.size)
                crop = crop.resize((max(1, round(crop.size[0] * scale)), max(1, round(crop.size[1] * scale))), Image.BILINEAR)
            stem = os.path.splitext(annotation.filename)[0]
            crop_path = os.path.join(crops_dir, f"{stem}_o{box.index:03d}.jpg")
            crop.save(crop_path, quality=jpeg_quality)
            stats["crops_written"] += 1
            stats["background_crops" if labels["none"] == 1 else "defect_crops"] += 1
            rows.append({"image_path": crop_path, "structure_id": structure_id, "labels": labels})
            meta.append(
                {
                    "crop_path": crop_path,
                    "source_image": annotation.filename,
                    "object_index": box.index,
                    "bbox_xyxy": f"{box.xmin} {box.ymin} {box.xmax} {box.ymax}",
                    "crop_xyxy": f"{left} {top} {right} {bottom}",
                    "difficult": box.difficult,
                    "object_name": box.object_name,
                    "structure_id": structure_id,
                }
            )

    if missing and not allow_missing_images:
        raise AdapterError(
            f"{len(missing)} annotated images are missing from {img_dir}; examples: {missing[:5]}. "
            "Pass allow_missing_images=True only for a documented partial build."
        )
    if not rows:
        raise AdapterError("no usable boxes")

    info = write_manifest(rows, list(CANONICAL_CLASSES), manifest_path)
    meta_path = os.path.splitext(manifest_path)[0] + "_crops_meta.csv"
    with open(meta_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(meta[0].keys()))
        writer.writeheader()
        writer.writerows(meta)

    positives = {name: sum(1 for r in rows if r["labels"][name] == 1) for name in CANONICAL_CLASSES}
    report = {
        "source": SOURCE_NAME,
        "dataset_root": os.path.abspath(dataset_root),
        "params": {
            "margin": margin,
            "min_side_px": min_side_px,
            "include_difficult": include_difficult,
            "group_block": group_block,
            "max_side_px": max_side_px,
            "jpeg_quality": jpeg_quality,
            "skip_size_mismatch": skip_size_mismatch,
            "groups_csv": os.path.abspath(groups_csv) if groups_csv else None,
        },
        "counts": dict(stats),
        "missing_images": len(missing),
        "missing_examples": missing[:10],
        "structures": len({r["structure_id"] for r in rows}),
        "positives_per_class": positives,
        "manifest": info["manifest"],
        "crops_meta": os.path.abspath(meta_path),
        "partial_build": bool(missing),
        "size_mismatch_excluded_images": len(size_mismatch),
        "size_mismatch_excluded_boxes": sum(m["boxes"] for m in size_mismatch),
        "size_mismatch_excluded": size_mismatch,
    }
    with open(os.path.splitext(manifest_path)[0] + "_report.json", "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    return report


def annotation_statistics(annotations_dir: str, image_names: Optional[List[str]] = None) -> dict:
    """Counts from the XML files alone (no images needed). Uses the strict parser."""
    import itertools
    import statistics

    per_flag: Counter = Counter()
    combos: Counter = Counter()
    pairs: Counter = Counter()
    names: Counter = Counter()
    stats: Counter = Counter()
    min_sides: List[int] = []
    area_fractions: List[float] = []
    boxes_per_image: List[int] = []
    annotated = set()
    for xml_name in sorted(f for f in os.listdir(annotations_dir) if f.lower().endswith(".xml")):
        ann = parse_annotation(os.path.join(annotations_dir, xml_name))
        annotated.add(ann.filename)
        stats["xml_files"] += 1
        boxes_per_image.append(len(ann.boxes))
        if not ann.boxes:
            stats["xml_without_boxes"] += 1
        for box in ann.boxes:
            stats["boxes"] += 1
            stats["difficult"] += box.difficult
            names[box.object_name] += 1
            on = tuple(f for f in SOURCE_FLAGS if box.flags[f])
            combos[" + ".join(on) or "<no flag>"] += 1
            per_flag.update(on)
            pairs.update(f"{a}&{b}" for a, b in itertools.combinations(on, 2))
            min_sides.append(min(box.xmax - box.xmin, box.ymax - box.ymin))
            area_fractions.append((box.xmax - box.xmin) * (box.ymax - box.ymin) / (ann.width * ann.height))

    def deciles(values):
        q = statistics.quantiles(values, n=10)
        return {"p10": round(q[0], 4), "p50": round(q[4], 4), "p90": round(q[8], 4)}

    result = {
        "counts": dict(stats),
        "object_names": dict(names),
        "boxes_per_flag": {f: per_flag.get(f, 0) for f in SOURCE_FLAGS},
        "label_combinations": dict(sorted(combos.items(), key=lambda kv: -kv[1])),
        "pairwise_cooccurrence": dict(sorted(pairs.items())),
        "boxes_per_image": deciles(boxes_per_image),
        "box_min_side_px": deciles(min_sides),
        "box_area_fraction": deciles(area_fractions),
    }
    if image_names is not None:
        images = set(image_names)
        result["images_listed"] = len(images)
        result["images_without_xml"] = len(images - annotated)
        result["xml_without_image"] = len(annotated - images)
    return result


def main(argv: Optional[List[str]] = None) -> int:
    import argparse

    if argv is None:
        import sys

        argv = sys.argv[1:]
    if argv and argv[0] == "stats":
        stats_parser = argparse.ArgumentParser(description="CODEBRIM annotation statistics (XML only).")
        stats_parser.add_argument("cmd")
        stats_parser.add_argument("--annotations", required=True)
        stats_parser.add_argument("--images", default=None, help="optional images folder to count unannotated images")
        stats_args = stats_parser.parse_args(argv)
        names = sorted(os.listdir(stats_args.images)) if stats_args.images else None
        print(json.dumps(annotation_statistics(stats_args.annotations, names), indent=2))
        return 0

    parser = argparse.ArgumentParser(description="Build a CODEBRIM crop manifest (data stays outside the repo).")
    parser.add_argument("--root", required=True, help="the archive's original_dataset folder")
    parser.add_argument("--crops", required=True, help="output folder for crop images")
    parser.add_argument("--manifest", required=True, help="output manifest CSV path")
    parser.add_argument("--margin", type=float, default=0.1)
    parser.add_argument("--min-side", type=int, default=32)
    parser.add_argument("--exclude-difficult", action="store_true")
    parser.add_argument("--group-block", type=int, default=1)
    parser.add_argument("--max-side", type=int, default=None)
    parser.add_argument("--allow-missing-images", action="store_true")
    parser.add_argument("--groups", default=None, help="groups CSV from codebrim_groups (sets structure_id)")
    parser.add_argument("--skip-size-mismatch", action="store_true",
                        help="exclude (and list) images whose pixel size differs from the XML instead of failing")
    args = parser.parse_args(argv)
    report = codebrim_manifest(
        args.root,
        args.crops,
        args.manifest,
        margin=args.margin,
        min_side_px=args.min_side,
        include_difficult=not args.exclude_difficult,
        group_block=args.group_block,
        max_side_px=args.max_side,
        allow_missing_images=args.allow_missing_images,
        skip_size_mismatch=args.skip_size_mismatch,
        groups_csv=args.groups,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
