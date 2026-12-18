"""Shared vocabulary for the Photo-to-3D reconstruction pipeline.

Every value that leaves this package carries one of these explicit statuses, so the frontend
and the scientific modules can never confuse relative geometry with metric geometry.
"""

from __future__ import annotations

from enum import Enum


class DepthRepresentation(str, Enum):
    """What the raw network output physically means."""

    # Depth Anything V2 predicts relative inverse depth (disparity-like): larger = closer.
    # Its scale and shift are unknown, so it is NOT metres and NOT depth.
    RELATIVE_INVERSE_DEPTH = "RELATIVE_INVERSE_DEPTH"


class ScaleStatus(str, Enum):
    RELATIVE_ONLY = "RELATIVE_ONLY"
    OPERATOR_ESTIMATED = "OPERATOR_ESTIMATED"
    METRIC_CALIBRATED = "METRIC_CALIBRATED"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"


class ModelStatus(str, Enum):
    OK = "OK"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    INFERENCE_FAILED = "INFERENCE_FAILED"


class GeometryProvenance(str, Enum):
    AI_ESTIMATED = "AI_ESTIMATED"  # produced by the depth network from a photograph
    OPERATOR_DEFINED = "OPERATOR_DEFINED"  # typed in or placed by an operator
    VERIFIED_MEASUREMENT = "VERIFIED_MEASUREMENT"  # measured on site, with a stated method
    SYNTHETIC_BENCHMARK = "SYNTHETIC_BENCHMARK"  # generated for tests / demonstrations


DEFAULT_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_PIXELS = 40_000_000  # decompression-bomb guard (about 6300 x 6300)
ACCEPTED_FORMATS = {"JPEG": ".jpg", "PNG": ".png"}

# Explicit, documented camera assumption. Real intrinsics are unknown for a phone photo.
DEFAULT_HORIZONTAL_FOV_DEG = 60.0

LIMITATIONS = (
    "Single-view visible-surface geometry only: occluded and unobserved surfaces are unknown, not free space.",
    "Depth Anything V2 outputs relative inverse depth; scale and shift are unknown.",
    "Camera intrinsics are assumed (horizontal field of view), not calibrated.",
    "Point positions are in relative units and are not metres unless scale status is METRIC_CALIBRATED.",
    "Output is an AI estimate for engineer review; it is not a structural survey.",
)
