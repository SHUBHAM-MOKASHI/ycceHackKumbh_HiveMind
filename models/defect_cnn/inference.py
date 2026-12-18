"""Offline single-image inference for the structural defect CNN.

Runs entirely on local files and opens no sockets. Output is a structured result that
records what was checked, what was predicted, and what is missing.

Production gate (labels are emitted only when ALL hold):
  1. the checkpoint is not a synthetic smoke model, OR the caller passed
     allow_synthetic_for_testing=True (tests and demos only; never production);
  2. thresholds.json was tuned on validation for this exact checkpoint;
  3. for real-data checkpoints, validation_record.json shows the test split was evaluated
     with those thresholds, for this exact checkpoint and thresholds file.

Otherwise the result carries scores (where computable) with status UNCALIBRATED,
NOT_VALIDATED or REFUSED_SYNTHETIC, and no labels.

    python -m models.defect_cnn.inference --image <file> --checkpoint <best.pt> \
        [--thresholds <thresholds.json>] [--mode resize|tile] [--json]
"""

from __future__ import annotations

import argparse
import json
import os
import time
from typing import List, Optional

import numpy as np
import torch
from PIL import Image

from models.defect_cnn import MODEL_VERSION
from models.defect_cnn.data import check_image, file_sha256, preprocess_pil
from models.defect_cnn.evaluate import load_checkpoint, sigmoid
from models.defect_cnn.tiling import TilingError, extract_tiles

BLUR_WARNING_LAPLACIAN_VAR = 100.0  # heuristic on a 0-255 grey scale; NOT calibrated
EXPOSURE_WARNING_FRACTION = 0.25
MAX_ANALYSIS_SIDE = 512

MODEL_LIMITATIONS: List[str] = [
    "Visible surface evidence only. Cannot see inside the structure or infer hidden cavities.",
    "Trained on the named dataset split only. Performance on other structures, lighting or cameras is unknown.",
    "Scores are uncalibrated unless thresholds were tuned on validation data for this checkpoint.",
    "A DETECTED or NOT_DETECTED decision is not a probability of structural failure.",
    "Does not establish slab bearing capacity, load paths, safety factors or whether anyone is alive.",
    "Image quality (blur, exposure, scale) can cause both missed and false defects.",
]


def _image_identifier(path: str) -> dict:
    return {"basename": os.path.basename(path), "sha256": file_sha256(path)}


def _quality_warnings(path: str) -> List[str]:
    warnings: List[str] = []
    with Image.open(path) as image:
        gray = image.convert("L")
        if max(gray.size) > MAX_ANALYSIS_SIDE:
            scale = MAX_ANALYSIS_SIDE / max(gray.size)
            gray = gray.resize((max(1, int(gray.size[0] * scale)), max(1, int(gray.size[1] * scale))))
        arr = np.asarray(gray, dtype=np.float64)
    if arr.shape[0] >= 3 and arr.shape[1] >= 3:
        lap = (
            -4 * arr[1:-1, 1:-1]
            + arr[:-2, 1:-1]
            + arr[2:, 1:-1]
            + arr[1:-1, :-2]
            + arr[1:-1, 2:]
        )
        blur_var = float(lap.var())
        if blur_var < BLUR_WARNING_LAPLACIAN_VAR:
            warnings.append(
                f"possible blur (Laplacian variance {blur_var:.1f}); heuristic threshold, not calibrated"
            )
    extreme = float(np.mean((arr < 5) | (arr > 250)))
    if extreme > EXPOSURE_WARNING_FRACTION:
        warnings.append(f"possible under/over-exposure: {extreme:.0%} of pixels are near black or white")
    return warnings


def _base_result(image_path: str) -> dict:
    return {
        "image_identifier": None,
        "model_version": MODEL_VERSION,
        "prediction_status": "UNKNOWN",
        "status_reason": "",
        "predicted_labels": None,
        "class_decisions": None,
        "model_scores_uncalibrated": None,
        "thresholds": None,
        "uncertain_bands": None,
        "scoring_mode": None,
        "input_warnings": [],
        "model_limitations": list(MODEL_LIMITATIONS),
        "execution_mode": {
            "device": "cpu",
            "network": "none: local files only, no sockets opened",
            "inference": "single image",
        },
        "data_provenance": None,
        "structural_use": "VISIBLE_OBSERVATION_ONLY",
    }


def _score(model, meta, image_path: str, mode: str, device: torch.device, tile_stride: Optional[int]):
    """Return (scores per class, scoring details). Tiles are aggregated by MAX."""
    mean = torch.tensor(meta["mean"]).view(1, 3, 1, 1)
    std = torch.tensor(meta["std"]).view(1, 3, 1, 1)
    resolution = meta["resolution"]
    with Image.open(image_path) as image:
        if mode == "resize":
            array = preprocess_pil(image, resolution)
            batch = torch.from_numpy(array).permute(2, 0, 1).unsqueeze(0)
            details = {"mode": "resize", "tile_count": 1}
        elif mode == "tile":
            stride = tile_stride or resolution // 2
            tiles, boxes = extract_tiles(image, resolution, stride)
            arrays = [np.asarray(t, dtype=np.float32) / 255.0 for t in tiles]
            batch = torch.from_numpy(np.stack(arrays)).permute(0, 3, 1, 2)
            details = {"mode": "tile", "tile_count": len(tiles), "tile_size": resolution, "stride": stride}
        else:
            raise ValueError(f"unknown mode '{mode}'")
    batch = (batch - mean) / std
    with torch.no_grad():
        logits = model(batch.to(device)).cpu().numpy()
    per_tile = sigmoid(logits)
    scores = per_tile.max(axis=0)  # one defective tile is enough to flag the image
    return scores, details


def infer_image(
    image_path: str,
    checkpoint_path: str,
    thresholds_path: Optional[str] = None,
    device_name: str = "cpu",
    allow_synthetic_for_testing: bool = False,
    mode: str = "resize",
    tile_stride: Optional[int] = None,
) -> dict:
    result = _base_result(image_path)

    if not os.path.isfile(image_path):
        result["prediction_status"] = "NOT_COMPUTABLE"
        result["status_reason"] = f"input image not found: {os.path.basename(image_path)}"
        return result

    check = check_image(image_path)
    if not check.ok:
        result["prediction_status"] = "NOT_COMPUTABLE"
        result["status_reason"] = "invalid input image: " + "; ".join(check.errors)
        result["input_warnings"] = list(check.warnings)
        return result

    result["image_identifier"] = _image_identifier(image_path)
    result["input_warnings"] = list(check.warnings) + _quality_warnings(image_path)

    if not os.path.isfile(checkpoint_path):
        result["prediction_status"] = "UNKNOWN"
        result["status_reason"] = "model checkpoint is not available; no prediction was made"
        return result

    device = torch.device(device_name)
    model, meta = load_checkpoint(checkpoint_path, device)
    ckpt_sha = file_sha256(checkpoint_path)
    classes = meta["classes"]
    is_synthetic = bool(meta.get("synthetic_smoke", False))
    result["data_provenance"] = {
        "checkpoint_sha256": ckpt_sha,
        "training_manifest_sha256": meta.get("manifest_sha256"),
        "split_sha256": meta.get("split_sha256"),
        "dataset_name": meta.get("dataset_name"),
        "synthetic_smoke": is_synthetic,
        "best_epoch": meta.get("best_epoch"),
        "excluded_labels": meta.get("excluded_labels", {}),
    }

    if is_synthetic and not allow_synthetic_for_testing:
        result["prediction_status"] = "REFUSED_SYNTHETIC"
        result["status_reason"] = (
            "checkpoint was trained on SYNTHETIC SMOKE data and is refused for production use. "
            "No scores or labels are returned."
        )
        return result
    if is_synthetic:
        result["input_warnings"].append("model trained on SYNTHETIC SMOKE data: software check only")

    try:
        scores, details = _score(model, meta, image_path, mode, device, tile_stride)
    except TilingError as exc:
        result["prediction_status"] = "NOT_COMPUTABLE"
        result["status_reason"] = f"tiling not possible: {exc}"
        return result
    except ValueError as exc:
        result["prediction_status"] = "NOT_COMPUTABLE"
        result["status_reason"] = str(exc)
        return result

    result["scoring_mode"] = details
    result["model_scores_uncalibrated"] = {c: float(s) for c, s in zip(classes, scores)}

    if not thresholds_path or not os.path.isfile(thresholds_path):
        result["prediction_status"] = "UNCALIBRATED"
        result["status_reason"] = (
            "no validation-tuned thresholds available; scores are shown but no labels are predicted"
        )
        return result

    with open(thresholds_path, encoding="utf-8") as handle:
        tpayload = json.load(handle)
    if tpayload.get("checkpoint_sha256") != ckpt_sha or tpayload.get("tuned_on") != "val":
        result["prediction_status"] = "UNCALIBRATED"
        result["status_reason"] = "thresholds file does not match this checkpoint or was not tuned on validation"
        return result

    if not is_synthetic:
        record_path = os.path.join(os.path.dirname(os.path.abspath(thresholds_path)), "validation_record.json")
        ok_record = False
        if os.path.isfile(record_path):
            with open(record_path, encoding="utf-8") as handle:
                record = json.load(handle)
            ok_record = (
                record.get("checkpoint_sha256") == ckpt_sha
                and record.get("thresholds_sha256") == file_sha256(thresholds_path)
                and record.get("status") == "TEST_EVALUATED_WITH_VALIDATION_THRESHOLDS"
            )
        if not ok_record:
            result["prediction_status"] = "NOT_VALIDATED"
            result["status_reason"] = (
                "no matching test-split validation record for this checkpoint and thresholds; "
                "scores are shown, no labels are predicted"
            )
            return result

    decisions = {}
    predicted: List[str] = []
    any_uncertain = False
    for name, score in zip(classes, scores):
        low, high = tpayload["uncertain_bands"][name]
        if score >= high:
            decision = "DETECTED"
            predicted.append(name)
        elif score < low:
            decision = "NOT_DETECTED"
        else:
            decision = "UNCERTAIN"
            any_uncertain = True
        decisions[name] = decision

    if decisions.get("none") == "DETECTED" and predicted and predicted != ["none"]:
        result["input_warnings"].append("conflicting labels: 'none' and a defect class were both detected")

    result["class_decisions"] = decisions
    result["predicted_labels"] = predicted
    result["thresholds"] = tpayload["thresholds"]
    result["uncertain_bands"] = tpayload["uncertain_bands"]
    result["prediction_status"] = "UNCERTAIN" if any_uncertain else "OK"
    result["status_reason"] = (
        "one or more classes fall inside the uncertain band; engineer review required"
        if any_uncertain
        else "predictions made with validation-tuned thresholds"
    )
    return result


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Offline structural defect CNN inference (one image).")
    parser.add_argument("--image", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--thresholds", default=None)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--mode", default="resize", choices=["resize", "tile"])
    parser.add_argument("--tile-stride", type=int, default=None)
    parser.add_argument("--json", action="store_true", help="print JSON only")
    args = parser.parse_args(argv)
    started = time.perf_counter()
    result = infer_image(
        args.image, args.checkpoint, args.thresholds, args.device,
        mode=args.mode, tile_stride=args.tile_stride,
    )
    result["wall_clock_ms"] = (time.perf_counter() - started) * 1000.0
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
