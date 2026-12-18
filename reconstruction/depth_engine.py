"""Local monocular depth estimation with Depth Anything V2 Small.

Honesty rules enforced here:
- Weights are loaded only from a local directory. Nothing is downloaded at runtime.
- If weights are missing or inference fails, the result carries MODEL_UNAVAILABLE or
  INFERENCE_FAILED and NO depth array. Synthetic depth is never produced in its place.
- The raw output is relative inverse depth. It is returned as such, never as metres.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .contracts import DepthRepresentation, ModelStatus

MODEL_ID = "depth-anything/Depth-Anything-V2-Small-hf"
MODEL_LICENCE = "Apache-2.0"
ENV_MODEL_DIR = "SUBSURFACE_DEPTH_MODEL_DIR"
ENV_CACHE_DIR = "SUBSURFACE_DEPTH_CACHE_DIR"
DEFAULT_MODEL_DIR = Path.home() / ".cache" / "subsurface" / "models" / "depth-anything-v2-small"
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "subsurface" / "depth-cache"
REQUIRED_FILES = ("config.json", "preprocessor_config.json", "model.safetensors")


@dataclass
class DepthResult:
    status: ModelStatus
    reason: str
    representation: DepthRepresentation = DepthRepresentation.RELATIVE_INVERSE_DEPTH
    disparity: np.ndarray | None = None  # float32 (H, W), raw relative inverse depth, original size
    valid_mask: np.ndarray | None = None  # bool (H, W), False where the output was non-finite
    inference_ms: float | None = None
    cache_hit: bool = False
    model_id: str = MODEL_ID
    model_licence: str = MODEL_LICENCE
    model_fingerprint: str | None = None
    device: str = "cpu"
    input_size: tuple[int, int] | None = None
    warnings: list[str] = field(default_factory=list)

    def to_meta(self) -> dict:
        """JSON-safe provenance (no arrays)."""
        return {
            "status": self.status.value,
            "reason": self.reason,
            "representation": self.representation.value,
            "model_id": self.model_id,
            "model_licence": self.model_licence,
            "model_fingerprint": self.model_fingerprint,
            "device": self.device,
            "inference_ms": None if self.inference_ms is None else round(self.inference_ms, 1),
            "cache_hit": self.cache_hit,
            "input_size": list(self.input_size) if self.input_size else None,
            "valid_pixel_fraction": (
                None if self.valid_mask is None else round(float(self.valid_mask.mean()), 4)
            ),
            "warnings": list(self.warnings),
        }


def model_dir() -> Path:
    return Path(os.environ.get(ENV_MODEL_DIR, DEFAULT_MODEL_DIR))


def cache_dir() -> Path:
    return Path(os.environ.get(ENV_CACHE_DIR, DEFAULT_CACHE_DIR))


def check_model_files(path: Path) -> list[str]:
    """Returns the names of missing required files (empty list means present)."""
    return [name for name in REQUIRED_FILES if not (path / name).is_file()]


def model_fingerprint(path: Path) -> str:
    """Identifies the exact weights: hash of config plus the weights file's size and sha256 prefix."""
    h = hashlib.sha256()
    h.update((path / "config.json").read_bytes())
    weights = path / "model.safetensors"
    st = weights.stat()
    h.update(str(st.st_size).encode())
    with weights.open("rb") as fh:
        h.update(fh.read(1 << 20))  # first MiB is enough to distinguish checkpoints in practice
    return "da-v2-small:" + h.hexdigest()[:16]


class DepthEngine:
    """Lazily loads the local model once and runs CPU inference on demand."""

    def __init__(self, directory: Path | None = None, cache: Path | None = None):
        self.directory = Path(directory) if directory else model_dir()
        self.cache = Path(cache) if cache else cache_dir()
        self._processor = None
        self._model = None
        self._fingerprint: str | None = None
        self._load_error: str | None = None

    # -- availability -------------------------------------------------------------------
    def status(self) -> dict:
        missing = check_model_files(self.directory)
        if missing:
            return {
                "status": ModelStatus.MODEL_UNAVAILABLE.value,
                "reason": f"Model weights not found in {self.directory}: missing {', '.join(missing)}.",
                "model_id": MODEL_ID,
                "model_licence": MODEL_LICENCE,
                "loaded": False,
            }
        return {
            "status": ModelStatus.OK.value if self._load_error is None else ModelStatus.INFERENCE_FAILED.value,
            "reason": "Local weights present." if self._load_error is None else self._load_error,
            "model_id": MODEL_ID,
            "model_licence": MODEL_LICENCE,
            "loaded": self._model is not None,
        }

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        import torch  # noqa: F401  (ensures the import error surfaces here, not mid-inference)
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation

        self._processor = AutoImageProcessor.from_pretrained(str(self.directory), local_files_only=True)
        model = AutoModelForDepthEstimation.from_pretrained(str(self.directory), local_files_only=True)
        model.eval()
        self._model = model
        self._fingerprint = model_fingerprint(self.directory)

    # -- inference ----------------------------------------------------------------------
    def estimate(self, image: Image.Image, *, sha256: str | None = None) -> DepthResult:
        missing = check_model_files(self.directory)
        if missing:
            return DepthResult(
                status=ModelStatus.MODEL_UNAVAILABLE,
                reason=f"Model weights not found in {self.directory}. No depth map was generated.",
            )

        try:
            self._ensure_loaded()
        except Exception as exc:  # broken weights, missing transformers, etc.
            self._load_error = f"Model could not be loaded: {exc.__class__.__name__}: {exc}"
            return DepthResult(status=ModelStatus.INFERENCE_FAILED, reason=self._load_error)

        width, height = image.size
        cache_key = None
        if sha256:
            cache_key = hashlib.sha256(f"{sha256}|{self._fingerprint}".encode()).hexdigest()
            cached = self._read_cache(cache_key)
            if cached is not None:
                cached.cache_hit = True
                return cached

        import torch

        try:
            t0 = time.perf_counter()
            inputs = self._processor(images=image.convert("RGB"), return_tensors="pt")
            with torch.no_grad():
                outputs = self._model(**inputs)
            predicted = outputs.predicted_depth  # (1, h, w) at network resolution
            predicted = torch.nn.functional.interpolate(
                predicted.unsqueeze(1).float(), size=(height, width), mode="bilinear", align_corners=False
            )[0, 0]
            disparity = predicted.cpu().numpy().astype(np.float32)
            elapsed = (time.perf_counter() - t0) * 1000.0
        except Exception as exc:
            return DepthResult(
                status=ModelStatus.INFERENCE_FAILED,
                reason=f"Inference failed: {exc.__class__.__name__}: {exc}",
                model_fingerprint=self._fingerprint,
            )

        valid = np.isfinite(disparity)
        warnings: list[str] = []
        if not valid.all():
            warnings.append(f"{int((~valid).sum())} non-finite output pixels were excluded.")
        if valid.any() and float(np.ptp(disparity[valid])) < 1e-6:
            warnings.append("The output is nearly constant; the photograph may lack depth cues.")
            valid = np.zeros_like(valid)  # a flat output carries no geometry

        result = DepthResult(
            status=ModelStatus.OK,
            reason="Relative inverse depth estimated locally on CPU.",
            disparity=disparity,
            valid_mask=valid,
            inference_ms=elapsed,
            model_fingerprint=self._fingerprint,
            input_size=(width, height),
            warnings=warnings,
        )
        if cache_key:
            self._write_cache(cache_key, result)
        return result

    # -- cache --------------------------------------------------------------------------
    def _read_cache(self, key: str) -> DepthResult | None:
        path = self.cache / f"{key}.npz"
        if not path.is_file():
            return None
        try:
            with np.load(path, allow_pickle=False) as data:
                meta = json.loads(str(data["meta"]))
                disparity = data["disparity"].astype(np.float32)
                valid = data["valid"].astype(bool)
        except (OSError, KeyError, ValueError):
            return None  # corrupted cache entry: recompute instead of trusting it
        return DepthResult(
            status=ModelStatus(meta["status"]),
            reason=meta["reason"] + " (cached)",
            disparity=disparity,
            valid_mask=valid,
            inference_ms=meta.get("inference_ms"),
            model_fingerprint=meta.get("model_fingerprint"),
            input_size=tuple(meta["input_size"]) if meta.get("input_size") else None,
            warnings=meta.get("warnings", []),
        )

    def _write_cache(self, key: str, result: DepthResult) -> None:
        self.cache.mkdir(parents=True, exist_ok=True)
        meta = {
            "status": result.status.value,
            "reason": result.reason,
            "inference_ms": result.inference_ms,
            "model_fingerprint": result.model_fingerprint,
            "input_size": list(result.input_size) if result.input_size else None,
            "warnings": result.warnings,
        }
        tmp = self.cache / f"{key}.tmp.npz"
        np.savez_compressed(
            tmp,
            disparity=result.disparity,
            valid=result.valid_mask,
            meta=np.array(json.dumps(meta)),
        )
        os.replace(tmp, self.cache / f"{key}.npz")


def disparity_to_preview(disparity: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Colourisable 0..1 preview of relative inverse depth (near = bright). Not a depth in metres."""
    out = np.zeros(disparity.shape, dtype=np.float32)
    if not valid.any():
        return out
    lo, hi = np.percentile(disparity[valid], [2, 98])
    if hi - lo < 1e-9:
        return out
    out[valid] = np.clip((disparity[valid] - lo) / (hi - lo), 0.0, 1.0)
    return out
