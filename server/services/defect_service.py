"""Defect CNN inference service with strict upload validation and temp-file cleanup."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Optional

from PIL import Image, UnidentifiedImageError

from models.defect_cnn.inference import infer_image
from server.config import (
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_PIL_FORMATS,
    DEFAULT_CHECKPOINT_PATH,
    DEFAULT_THRESHOLDS_PATH,
    MAX_IMAGE_UPLOAD_BYTES,
)


class DefectUploadError(Exception):
    """Raised when an uploaded image fails size, extension, or content validation."""

    def __init__(self, status_code: int, reason: str) -> None:
        super().__init__(reason)
        self.status_code = status_code
        self.reason = reason


def sanitize_image_extension(filename: Optional[str]) -> str:
    """Extracts a safe lowercase extension without using any user path components."""
    base = os.path.basename(filename or "")
    ext = Path(base).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise DefectUploadError(
            422,
            f"Unsupported image format '{base}'. Allowed formats: JPG, JPEG, PNG.",
        )
    return ext


def validate_image_bytes(temp_path: str) -> None:
    """Validates actual image binary headers/content using Pillow."""
    try:
        with Image.open(temp_path) as img:
            fmt = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise DefectUploadError(422, f"Malformed or unreadable image content: {exc}") from exc

    if fmt not in ALLOWED_PIL_FORMATS:
        raise DefectUploadError(
            422,
            f"Image content format '{fmt}' is not allowed. Expected JPEG or PNG.",
        )


def run_defect_inference(
    raw_bytes: bytes,
    filename: Optional[str],
    checkpoint_path: Optional[Path] = None,
    thresholds_path: Optional[Path] = None,
) -> dict:
    """Validates image bytes, runs offline CNN inference, and cleans up temp files."""
    if not raw_bytes:
        raise DefectUploadError(422, "Uploaded image file is empty (0 bytes).")
    if len(raw_bytes) > MAX_IMAGE_UPLOAD_BYTES:
        raise DefectUploadError(
            413,
            f"Uploaded image ({len(raw_bytes)} bytes) exceeds 20 MB limit.",
        )

    ext = sanitize_image_extension(filename)
    ckpt = Path(checkpoint_path) if checkpoint_path else DEFAULT_CHECKPOINT_PATH
    thresh = Path(thresholds_path) if thresholds_path else DEFAULT_THRESHOLDS_PATH

    tmp_path: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = tmp.name

        validate_image_bytes(tmp_path)

        result = infer_image(
            image_path=tmp_path,
            checkpoint_path=str(ckpt),
            thresholds_path=str(thresh) if thresh.is_file() else None,
            device_name="cpu",
            allow_synthetic_for_testing=False,
        )

        # Never expose synthetic smoke predictions as real-world predictions
        if result.get("prediction_status") == "REFUSED_SYNTHETIC":
            result["prediction_status"] = "UNKNOWN"
            result["status_reason"] = (
                "Synthetic smoke checkpoint refused for production use; "
                "no verified real-world model checkpoint is available."
            )
            result["predicted_labels"] = None
            result["class_decisions"] = None
            result["model_scores_uncalibrated"] = None

        return result
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
