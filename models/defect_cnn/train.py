"""Training pipeline for the structural defect CNN.

Run from the repository root:

    python -m models.defect_cnn.train --manifest <path/manifest.csv> --out <dir> [options]

Key guarantees:
* The test split is written to split.json but is never loaded during training.
* Class labels come only from manifest columns, filtered by minimum positives in
  train AND validation. Excluded labels are recorded with the reason.
* Normalisation statistics are computed from the training split only.
* Early stopping and checkpoint selection use validation loss only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import time
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from models.defect_cnn import MODEL_VERSION
from models.defect_cnn.data import (
    DefectDataset,
    Sample,
    class_distribution,
    compute_channel_stats,
    derive_label_space,
    grouped_split,
    load_manifest,
    set_global_seed,
    validate_manifest,
)
from models.defect_cnn.evaluate import compute_metrics, predict_scores
from models.defect_cnn.model import DefectCNN, count_parameters


@dataclass
class TrainConfig:
    manifest: str
    out_dir: str
    image_root: Optional[str] = None
    resolution: int = 128
    batch_size: int = 32
    learning_rate: float = 2e-3
    weight_decay: float = 5e-4
    epochs: int = 30
    warmup_epochs: int = 2
    patience: int = 5
    seed: int = 42
    device: str = "auto"
    dropout: float = 0.3
    min_positives: int = 20
    max_pos_weight: float = 10.0
    augment: bool = True
    val_fraction: float = 0.15
    test_fraction: float = 0.15
    time_budget_minutes: Optional[float] = None
    dataset_name: str = "UNSPECIFIED"
    synthetic_smoke: bool = False


def resolve_device(name: str) -> torch.device:
    if name == "auto":
        return torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if name == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("device 'cuda' requested but CUDA is not available")
    if name not in ("cpu", "cuda"):
        raise ValueError(f"unknown device '{name}'")
    return torch.device(name)


def compute_pos_weight(train: Sequence[Sample], classes: Sequence[str], max_weight: float) -> torch.Tensor:
    """neg/pos ratio per class from the training split, clipped to [1, max_weight]."""
    weights: List[float] = []
    for name in classes:
        pos = sum(1 for sample in train if sample.labels[name] == 1)
        neg = sum(1 for sample in train if sample.labels[name] == 0)  # unknown cells excluded
        ratio = neg / pos if pos > 0 else 1.0
        weights.append(min(max(ratio, 1.0), max_weight))
    return torch.tensor(weights, dtype=torch.float32)


def masked_bce(logits: torch.Tensor, targets: torch.Tensor, pos_weight: torch.Tensor) -> torch.Tensor:
    """Weighted BCE that ignores unknown targets (value -1). Mean over known entries only."""
    mask = (targets >= 0).float()
    clean = targets.clamp(min=0.0, max=1.0)
    raw = nn.functional.binary_cross_entropy_with_logits(
        logits, clean, pos_weight=pos_weight, reduction="none"
    )
    return (raw * mask).sum() / mask.sum().clamp(min=1.0)


def lr_factor(epoch: int, total_epochs: int, warmup_epochs: int) -> float:
    """Linear warm-up followed by cosine decay. epoch is 0-based."""
    if warmup_epochs > 0 and epoch < warmup_epochs:
        return (epoch + 1) / warmup_epochs
    progress = (epoch - warmup_epochs) / max(1, total_epochs - warmup_epochs)
    return 0.5 * (1.0 + math.cos(math.pi * min(progress, 1.0)))


def save_checkpoint(path: str, model: nn.Module, meta: Dict) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    torch.save({"model_state": model.state_dict(), "meta": meta}, path)
    return sha256_of_file(path)


def sha256_of_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _split_payload(splits: Dict[str, List[Sample]], rejected: List[dict], excluded: Dict[str, str]) -> dict:
    return {
        "splits": {
            name: [
                {"image_path": s.image_path, "structure_id": s.structure_id, "labels": s.labels}
                for s in samples
            ]
            for name, samples in splits.items()
        },
        "rejected_images": rejected,
        "excluded_labels": excluded,
        "structure_leakage_between_splits": 0,
    }


def run_training(cfg: TrainConfig) -> dict:
    """Train the model and return a summary. Writes artefacts into cfg.out_dir."""
    started = time.time()
    set_global_seed(cfg.seed)
    device = resolve_device(cfg.device)
    os.makedirs(cfg.out_dir, exist_ok=True)

    manifest = load_manifest(cfg.manifest, cfg.image_root)
    validation = validate_manifest(manifest)
    valid_samples = validation["valid_samples"]
    if not valid_samples:
        raise ValueError("no valid images remain after integrity checks")

    splits = grouped_split(valid_samples, cfg.seed, cfg.val_fraction, cfg.test_fraction)
    classes, excluded = derive_label_space(
        splits["train"], splits["val"], manifest.label_names, cfg.min_positives
    )
    if len(classes) < 1:
        raise ValueError("no trainable classes")

    mean, std = compute_channel_stats(splits["train"], cfg.resolution)
    pos_weight = compute_pos_weight(splits["train"], classes, cfg.max_pos_weight)

    train_ds = DefectDataset(splits["train"], classes, cfg.resolution, mean, std, augment=cfg.augment)
    val_ds = DefectDataset(splits["val"], classes, cfg.resolution, mean, std, augment=False)
    loader_gen = torch.Generator().manual_seed(cfg.seed)
    train_loader = DataLoader(
        train_ds, batch_size=cfg.batch_size, shuffle=True, generator=loader_gen, num_workers=0
    )
    val_loader = DataLoader(val_ds, batch_size=cfg.batch_size, shuffle=False, num_workers=0)

    model = DefectCNN(
        num_classes=len(classes), resolution=cfg.resolution, dropout=cfg.dropout
    ).to(device)
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=cfg.learning_rate, weight_decay=cfg.weight_decay
    )
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda e: lr_factor(e, cfg.epochs, cfg.warmup_epochs)
    )
    pos_weight_dev = pos_weight.to(device)

    split_payload = _split_payload(splits, validation["rejected"], excluded)
    split_path = os.path.join(cfg.out_dir, "split.json")
    with open(split_path, "w", encoding="utf-8") as handle:
        json.dump(split_payload, handle, indent=2)
    split_sha = sha256_of_file(split_path)

    checkpoint_path = os.path.join(cfg.out_dir, "best.pt")
    history: List[dict] = []
    best_val = float("inf")
    best_epoch = -1
    stale = 0
    stop_reason = "max_epochs"
    budget_s = None if cfg.time_budget_minutes is None else cfg.time_budget_minutes * 60.0

    for epoch in range(cfg.epochs):
        epoch_start = time.time()
        model.train()
        running = 0.0
        seen = 0
        for x, y in train_loader:
            x = x.to(device)
            y = y.to(device)
            optimizer.zero_grad(set_to_none=True)
            loss = masked_bce(model(x), y, pos_weight_dev)
            loss.backward()
            optimizer.step()
            running += float(loss.item()) * x.size(0)
            seen += x.size(0)
        scheduler.step()
        train_loss = running / max(seen, 1)

        val_logits, val_targets = predict_scores(model, val_loader, device)
        val_logits_loss = _weighted_bce(val_logits, val_targets, pos_weight_dev)
        val_probs = 1.0 / (1.0 + np.exp(-val_logits))
        monitor = compute_metrics(val_probs, val_targets, {c: 0.5 for c in classes}, classes)
        record = {
            "epoch": epoch + 1,
            "learning_rate": optimizer.param_groups[0]["lr"],
            "train_loss": train_loss,
            "val_loss": val_logits_loss,
            "val_macro_f1_at_0.5_monitoring_only": monitor["macro_f1"],
            "epoch_seconds": time.time() - epoch_start,
        }
        history.append(record)

        if val_logits_loss < best_val - 1e-6:
            best_val = val_logits_loss
            best_epoch = epoch + 1
            stale = 0
            meta = {
                "model_version": MODEL_VERSION,
                "architecture": "DefectCNN-4stage-GAP-v1",
                "classes": classes,
                "resolution": cfg.resolution,
                "channels": list(model.channels),
                "dropout": cfg.dropout,
                "mean": mean,
                "std": std,
                "pos_weight": pos_weight.tolist(),
                "best_epoch": best_epoch,
                "best_val_loss": best_val,
                "seed": cfg.seed,
                "dataset_name": cfg.dataset_name,
                "synthetic_smoke": cfg.synthetic_smoke,
                "manifest_sha256": manifest.sha256,
                "split_sha256": split_sha,
                "excluded_labels": excluded,
                "trained_on": "train split only; checkpoint selected on validation loss",
                "label_policy": "blank label cells are UNKNOWN: masked from loss, weights and metrics",
                "validation_status": "NOT_VALIDATED",
                "thresholds": None,
                "threshold_status": "NOT_TUNED",
            }
            save_checkpoint(checkpoint_path, model, meta)
        else:
            stale += 1

        if stale >= cfg.patience:
            stop_reason = "early_stopping"
            break
        if budget_s is not None and (time.time() - started) > budget_s:
            stop_reason = "time_budget"
            break

    _write_history(cfg.out_dir, history)
    checkpoint_sha = sha256_of_file(checkpoint_path) if os.path.exists(checkpoint_path) else None

    summary = {
        "model_version": MODEL_VERSION,
        "config": asdict(cfg),
        "device": str(device),
        "classes": classes,
        "excluded_labels": excluded,
        "parameter_count": count_parameters(model),
        "best_epoch": best_epoch,
        "best_val_loss": best_val,
        "epochs_run": len(history),
        "stop_reason": stop_reason,
        "wall_clock_seconds": time.time() - started,
        "checkpoint": checkpoint_path,
        "checkpoint_sha256": checkpoint_sha,
        "manifest_sha256": manifest.sha256,
        "split_sha256": split_sha,
        "split_counts": {
            name: class_distribution(samples, classes) for name, samples in splits.items()
        },
        "rejected_images": len(validation["rejected"]),
        "test_images_loaded_during_training": 0,
        "normalisation_source": "train split only",
    }
    with open(os.path.join(cfg.out_dir, "train_summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    return summary


def _weighted_bce(scores_logits, targets, pos_weight: torch.Tensor) -> float:
    """Validation loss in the same weighting as training. scores_logits are raw logits."""
    logits = torch.as_tensor(scores_logits, dtype=torch.float32)
    tgt = torch.as_tensor(targets, dtype=torch.float32)
    return float(masked_bce(logits, tgt, pos_weight.cpu()))


def _write_history(out_dir: str, history: List[dict]) -> None:
    with open(os.path.join(out_dir, "history.json"), "w", encoding="utf-8") as handle:
        json.dump(history, handle, indent=2)
    if history:
        with open(os.path.join(out_dir, "history.csv"), "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(history[0].keys()))
            writer.writeheader()
            writer.writerows(history)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Train the structural defect CNN (offline).")
    parser.add_argument("--manifest", help="annotation CSV (see data.py for the format)")
    parser.add_argument("--image-root", default=None)
    parser.add_argument("--out", required=True, help="output folder for checkpoint and reports")
    parser.add_argument("--resolution", type=int, default=128)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=2e-3)
    parser.add_argument("--weight-decay", type=float, default=5e-4)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--warmup-epochs", type=int, default=2)
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    parser.add_argument("--dropout", type=float, default=0.3)
    parser.add_argument("--min-positives", type=int, default=20)
    parser.add_argument("--no-augment", action="store_true")
    parser.add_argument("--time-budget-min", type=float, default=None)
    parser.add_argument("--dataset-name", default="UNSPECIFIED")
    parser.add_argument(
        "--synthetic-smoke",
        metavar="DIR",
        default=None,
        help="SOFTWARE SMOKE TEST ONLY: generate synthetic data into DIR and train on it",
    )
    args = parser.parse_args(argv)

    manifest_path = args.manifest
    dataset_name = args.dataset_name
    min_positives = args.min_positives
    synthetic = False
    if args.synthetic_smoke:
        from models.defect_cnn.synthetic import write_smoke_dataset

        manifest_path = write_smoke_dataset(args.synthetic_smoke, resolution=max(args.resolution, 32))
        dataset_name = "SYNTHETIC_SMOKE (not scientific data)"
        synthetic = True
        min_positives = min(min_positives, 3)
    if not manifest_path:
        parser.error("provide --manifest or --synthetic-smoke DIR")

    cfg = TrainConfig(
        manifest=manifest_path,
        out_dir=args.out,
        image_root=args.image_root,
        resolution=args.resolution,
        batch_size=args.batch_size,
        learning_rate=args.lr,
        weight_decay=args.weight_decay,
        epochs=args.epochs,
        warmup_epochs=args.warmup_epochs,
        patience=args.patience,
        seed=args.seed,
        device=args.device,
        dropout=args.dropout,
        min_positives=min_positives,
        augment=not args.no_augment,
        time_budget_minutes=args.time_budget_min,
        dataset_name=dataset_name,
        synthetic_smoke=synthetic,
    )
    summary = run_training(cfg)
    print(json.dumps({k: summary[k] for k in (
        "classes", "parameter_count", "best_epoch", "best_val_loss", "epochs_run",
        "stop_reason", "wall_clock_seconds", "checkpoint")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
