"""Evaluation: per-class and aggregate multi-label metrics, threshold tuning, latency.

Rules enforced here:
* Thresholds are tuned on the VALIDATION split only.
* The TEST split can be evaluated only with a thresholds.json tuned on validation for
  the same checkpoint. Evaluating test without it is refused.
* Undefined metrics (for example precision with no predicted positives) are reported
  as null with a reason, never as 0.
"""

from __future__ import annotations

import json
import os
import time
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
from sklearn.metrics import average_precision_score
from torch import nn
from torch.utils.data import DataLoader

from models.defect_cnn import MODEL_VERSION
from models.defect_cnn.data import DefectDataset, Sample, class_distribution, file_sha256
from models.defect_cnn.model import DefectCNN, count_parameters

THRESHOLD_GRID = np.round(np.arange(0.05, 0.961, 0.01), 2)
DECISION_BAND = 0.10  # half-width of the UNCERTAIN band around each threshold


@torch.no_grad()
def predict_scores(model: nn.Module, loader: DataLoader, device: torch.device) -> Tuple[np.ndarray, np.ndarray]:
    """Raw logits and binary targets for every sample in the loader."""
    model.eval()
    logits_all: List[np.ndarray] = []
    targets_all: List[np.ndarray] = []
    for x, y in loader:
        logits_all.append(model(x.to(device)).cpu().numpy())
        targets_all.append(y.numpy())
    return np.concatenate(logits_all, axis=0), np.concatenate(targets_all, axis=0)


def sigmoid(logits: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-logits))


def load_checkpoint(path: str, device: torch.device) -> Tuple[nn.Module, dict]:
    """Rebuild the model from checkpoint metadata and load its weights."""
    payload = torch.load(path, map_location=device, weights_only=True)
    meta = payload["meta"]
    model = DefectCNN(
        num_classes=len(meta["classes"]),
        resolution=meta["resolution"],
        channels=tuple(meta["channels"]),
        dropout=meta["dropout"],
    ).to(device)
    model.load_state_dict(payload["model_state"])
    model.eval()
    return model, meta


def _safe_div(numerator: float, denominator: float) -> Optional[float]:
    return None if denominator == 0 else float(numerator / denominator)


def compute_metrics(
    probs: np.ndarray,
    targets: np.ndarray,
    thresholds: Dict[str, float],
    classes: Sequence[str],
) -> dict:
    """Per-class precision, recall, F1, confusion, average precision; macro and micro F1."""
    if probs.shape != targets.shape or probs.shape[1] != len(classes):
        raise ValueError(f"shape mismatch: probs {probs.shape}, targets {targets.shape}, classes {len(classes)}")
    n_samples = probs.shape[0]
    per_class: List[dict] = []
    total_tp = total_fp = total_fn = 0
    f1_values: List[float] = []
    for j, name in enumerate(classes):
        thr = float(thresholds[name])
        known = targets[:, j] >= 0  # unknown (blank) cells are not evidence of absence
        y = targets[known, j].astype(int)
        p = probs[known, j]
        pred = (p >= thr).astype(int)
        tp = int(np.sum((pred == 1) & (y == 1)))
        fp = int(np.sum((pred == 1) & (y == 0)))
        fn = int(np.sum((pred == 0) & (y == 1)))
        tn = int(np.sum((pred == 0) & (y == 0)))
        precision = _safe_div(tp, tp + fp)
        recall = _safe_div(tp, tp + fn)
        f1 = _safe_div(2 * tp, 2 * tp + fp + fn)
        n_pos = int(y.sum())
        n_neg = int(len(y) - n_pos)
        ap = None
        if n_pos > 0 and n_neg > 0:
            ap = float(average_precision_score(y, p))
        notes = []
        if precision is None:
            notes.append("precision undefined: no predicted positives")
        if recall is None:
            notes.append("recall undefined: no true positives in this split")
        per_class.append(
            {
                "class": name,
                "threshold": thr,
                "support_positive": n_pos,
                "support_negative": n_neg,
                "support_unknown": int(n_samples - int(known.sum())),
                "predicted_positive": tp + fp,
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "average_precision": ap,
                "confusion_matrix": [[tn, fp], [fn, tp]],
                "notes": notes,
            }
        )
        total_tp += tp
        total_fp += fp
        total_fn += fn
        if f1 is not None:
            f1_values.append(f1)
    macro_f1 = float(np.mean(f1_values)) if f1_values else None
    micro_f1 = _safe_div(2 * total_tp, 2 * total_tp + total_fp + total_fn)
    return {
        "n_samples": int(n_samples),
        "per_class": per_class,
        "macro_f1": macro_f1,
        "macro_f1_classes_defined": len(f1_values),
        "macro_f1_classes_total": len(classes),
        "micro_f1": micro_f1,
    }


def tune_thresholds(probs: np.ndarray, targets: np.ndarray, classes: Sequence[str]) -> dict:
    """Pick one threshold per class on validation data by maximising F1.

    Ties go to the threshold closest to 0.5. A class with no validation positives keeps
    0.5 and is flagged, not tuned.
    """
    thresholds: Dict[str, float] = {}
    bands: Dict[str, List[float]] = {}
    status: Dict[str, str] = {}
    for j, name in enumerate(classes):
        known = targets[:, j] >= 0
        y = targets[known, j].astype(int)
        p = probs[known, j]
        if y.sum() == 0:
            thresholds[name] = 0.5
            status[name] = "NO_VALIDATION_POSITIVES: default 0.5, not tuned"
        else:
            best_f1 = -1.0
            best_thr = 0.5
            for thr in THRESHOLD_GRID:
                pred = (p >= thr).astype(int)
                tp = int(np.sum((pred == 1) & (y == 1)))
                fp = int(np.sum((pred == 1) & (y == 0)))
                fn = int(np.sum((pred == 0) & (y == 1)))
                denom = 2 * tp + fp + fn
                f1 = (2 * tp / denom) if denom else 0.0
                better = f1 > best_f1 + 1e-12
                tie = abs(f1 - best_f1) <= 1e-12 and abs(thr - 0.5) < abs(best_thr - 0.5)
                if better or tie:
                    best_f1, best_thr = f1, float(thr)
            thresholds[name] = best_thr
            status[name] = f"tuned on validation (F1={best_f1:.4f})"
        bands[name] = [
            float(max(0.0, thresholds[name] - DECISION_BAND)),
            float(min(1.0, thresholds[name] + DECISION_BAND)),
        ]
    return {"thresholds": thresholds, "uncertain_bands": bands, "status": status}


def measure_latency(model: nn.Module, resolution: int, device: torch.device, runs: int = 50, warmup: int = 5) -> dict:
    """Single-image forward latency on the given device, after warm-up."""
    model.eval()
    dummy = torch.rand(1, model.in_channels, resolution, resolution, device=device)
    with torch.no_grad():
        for _ in range(warmup):
            model(dummy)
        times_ms: List[float] = []
        for _ in range(runs):
            start = time.perf_counter()
            model(dummy)
            times_ms.append((time.perf_counter() - start) * 1000.0)
    arr = np.array(times_ms)
    return {
        "device": str(device),
        "batch_size": 1,
        "resolution": resolution,
        "runs": runs,
        "mean_ms": float(arr.mean()),
        "median_ms": float(np.median(arr)),
        "p95_ms": float(np.percentile(arr, 95)),
        "note": "measured on this machine only; not a general performance claim",
    }


def load_split_samples(split_json_path: str, split_name: str) -> List[Sample]:
    with open(split_json_path, encoding="utf-8") as handle:
        payload = json.load(handle)
    if split_name not in payload["splits"]:
        raise ValueError(f"split '{split_name}' not in {split_json_path}")
    return [
        Sample(image_path=item["image_path"], structure_id=item["structure_id"], labels=item["labels"])
        for item in payload["splits"][split_name]
    ]


def run_evaluation(
    checkpoint_path: str,
    split_json_path: str,
    split_name: str,
    out_dir: str,
    device_name: str = "cpu",
    tune: bool = False,
    batch_size: int = 32,
    latency_runs: int = 50,
) -> dict:
    """Evaluate one split. Tuning is allowed only on 'val'. Test needs validation thresholds."""
    if split_name not in ("val", "test", "train"):
        raise ValueError(f"unknown split '{split_name}'")
    if tune and split_name != "val":
        raise ValueError("thresholds may only be tuned on the 'val' split")
    device = torch.device(device_name)
    os.makedirs(out_dir, exist_ok=True)

    model, meta = load_checkpoint(checkpoint_path, device)
    split_sha = file_sha256(split_json_path)
    if meta.get("split_sha256") and meta["split_sha256"] != split_sha:
        raise ValueError("split.json does not match the split this checkpoint was trained with")
    ckpt_sha = file_sha256(checkpoint_path)

    classes = meta["classes"]
    samples = load_split_samples(split_json_path, split_name)
    dataset = DefectDataset(samples, classes, meta["resolution"], meta["mean"], meta["std"], augment=False)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False, num_workers=0)
    logits, targets = predict_scores(model, loader, device)
    probs = sigmoid(logits)
    known_mask = torch.as_tensor(targets >= 0, dtype=torch.float32)
    clean_targets = torch.as_tensor(np.clip(targets, 0, 1), dtype=torch.float32)
    raw_bce = nn.functional.binary_cross_entropy_with_logits(
        torch.as_tensor(logits), clean_targets, reduction="none"
    )
    bce_unweighted = float((raw_bce * known_mask).sum() / known_mask.sum().clamp(min=1.0))

    thresholds_path = os.path.join(out_dir, "thresholds.json")
    if tune:
        tuned = tune_thresholds(probs, targets, classes)
        payload = {
            "classes": classes,
            "thresholds": tuned["thresholds"],
            "uncertain_bands": tuned["uncertain_bands"],
            "status": tuned["status"],
            "uncertain_band_half_width": DECISION_BAND,
            "tuned_on": "val",
            "checkpoint_sha256": ckpt_sha,
            "split_sha256": split_sha,
            "model_version": MODEL_VERSION,
        }
        with open(thresholds_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
    else:
        if not os.path.exists(thresholds_path):
            raise FileNotFoundError(
                f"no thresholds.json in {out_dir}. Tune on the validation split first; "
                "the test split is never used to choose thresholds."
            )
        with open(thresholds_path, encoding="utf-8") as handle:
            payload = json.load(handle)
        if payload["checkpoint_sha256"] != ckpt_sha:
            raise ValueError("thresholds.json was tuned for a different checkpoint")
        if payload["tuned_on"] != "val":
            raise ValueError("thresholds must be tuned on validation data")

    metrics = compute_metrics(probs, targets, payload["thresholds"], classes)
    latency = measure_latency(model, meta["resolution"], device, runs=latency_runs)
    report = {
        "model_version": MODEL_VERSION,
        "split": split_name,
        "checkpoint_sha256": ckpt_sha,
        "split_sha256": split_sha,
        "thresholds_tuned_on": payload["tuned_on"],
        "classes": classes,
        "excluded_labels": meta.get("excluded_labels", {}),
        "parameter_count": count_parameters(model),
        "synthetic_smoke": meta.get("synthetic_smoke", False),
        "dataset_name": meta.get("dataset_name"),
        "class_distribution": class_distribution(samples, classes),
        "loss_bce_unweighted": bce_unweighted,
        "metrics": metrics,
        "inference_latency": latency,
        "data_notice": (
            "SYNTHETIC SMOKE DATA: software check only, not scientific validation"
            if meta.get("synthetic_smoke")
            else "Metrics are on the named dataset split only; not a field-performance claim"
        ),
    }
    report_path = os.path.join(out_dir, f"eval_{split_name}.json")
    with open(report_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    report["report_path"] = report_path

    if split_name == "test" and not meta.get("synthetic_smoke", False):
        # Record that the real test split was evaluated with validation-tuned thresholds.
        # The inference gate requires this record before it will emit labels.
        record = {
            "checkpoint_sha256": ckpt_sha,
            "split_sha256": split_sha,
            "thresholds_sha256": file_sha256(thresholds_path),
            "dataset_name": meta.get("dataset_name"),
            "status": "TEST_EVALUATED_WITH_VALIDATION_THRESHOLDS",
            "note": "Record of one evaluation. It is not a claim of field performance.",
        }
        with open(os.path.join(out_dir, "validation_record.json"), "w", encoding="utf-8") as handle:
            json.dump(record, handle, indent=2)
    return report
