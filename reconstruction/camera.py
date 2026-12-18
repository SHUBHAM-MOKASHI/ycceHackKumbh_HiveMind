"""Pinhole camera model, back-projection and coordinate conversion.

Conventions
- Image pixels: u to the right, v downwards, origin at the top-left pixel centre.
- Camera frame (OpenCV): x right, y down, z forward (into the scene).
- World frame used by the app (Three.js, z-up, right-handed): x right, y forward (depth), z up.
  Conversion: world = (x_cam, z_cam, -y_cam).

Intrinsics are ASSUMED from a horizontal field of view unless the operator supplies a calibration.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

from .contracts import DEFAULT_HORIZONTAL_FOV_DEG


@dataclass(frozen=True)
class Intrinsics:
    fx: float
    fy: float
    cx: float
    cy: float
    width: int
    height: int
    source: str  # "ASSUMED_FOV" or "OPERATOR_CALIBRATED"

    def to_dict(self) -> dict:
        return asdict(self)


def intrinsics_from_fov(width: int, height: int, horizontal_fov_deg: float = DEFAULT_HORIZONTAL_FOV_DEG) -> Intrinsics:
    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive.")
    if not (10.0 <= horizontal_fov_deg <= 120.0):
        raise ValueError("Horizontal field of view must be between 10 and 120 degrees.")
    fx = (width / 2.0) / math.tan(math.radians(horizontal_fov_deg) / 2.0)
    return Intrinsics(
        fx=fx,
        fy=fx,  # square pixels assumed
        cx=(width - 1) / 2.0,
        cy=(height - 1) / 2.0,
        width=width,
        height=height,
        source="ASSUMED_FOV",
    )


def backproject(depth: np.ndarray, mask: np.ndarray, k: Intrinsics) -> np.ndarray:
    """Pinhole back-projection of a depth map into camera coordinates.

    depth: (H, W) float, positive where valid; mask: (H, W) bool.
    Returns (N, 3) camera-frame points for the masked pixels, in row-major order.
    """
    if depth.shape != (k.height, k.width) or mask.shape != depth.shape:
        raise ValueError("Depth and mask must match the intrinsics' image size.")
    v, u = np.nonzero(mask)
    z = depth[v, u].astype(np.float64)
    if not np.all(np.isfinite(z)) or np.any(z <= 0):
        raise ValueError("Back-projection requires finite, positive depth on masked pixels.")
    x = (u - k.cx) * z / k.fx
    y = (v - k.cy) * z / k.fy
    return np.stack([x, y, z], axis=1)


def camera_to_world(points_cam: np.ndarray) -> np.ndarray:
    """OpenCV camera frame (x right, y down, z forward) to app world frame (x right, y forward, z up)."""
    pts = np.asarray(points_cam, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("Expected an (N, 3) array.")
    return np.stack([pts[:, 0], pts[:, 2], -pts[:, 1]], axis=1)


def world_to_camera(points_world: np.ndarray) -> np.ndarray:
    """Inverse of camera_to_world."""
    pts = np.asarray(points_world, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("Expected an (N, 3) array.")
    return np.stack([pts[:, 0], -pts[:, 2], pts[:, 1]], axis=1)


def project(points_cam: np.ndarray, k: Intrinsics) -> np.ndarray:
    """Camera-frame points to pixel coordinates (u, v). Points with z <= 0 yield NaN."""
    pts = np.asarray(points_cam, dtype=np.float64)
    z = pts[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = k.fx * pts[:, 0] / z + k.cx
        v = k.fy * pts[:, 1] / z + k.cy
    uv = np.stack([u, v], axis=1)
    uv[z <= 0] = np.nan
    return uv
