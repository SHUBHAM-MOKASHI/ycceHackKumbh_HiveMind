"""Visible-surface point cloud from a relative-inverse-depth map.

Depth Anything gives relative inverse depth D (larger = nearer) with unknown scale and shift.
We normalise D with robust percentiles to d in [0, 1] and use z = 1 / (d + EPS) as a RELATIVE
depth. This is an affine-ambiguous approximation: the output is in relative units, never metres,
and carries scale_status RELATIVE_ONLY unless an operator calibration is attached elsewhere.
"""

from __future__ import annotations

import io
import json
import math
from dataclasses import dataclass, field

import numpy as np

from .camera import Intrinsics, backproject, camera_to_world, intrinsics_from_fov
from .contracts import LIMITATIONS, DepthRepresentation, GeometryProvenance, ScaleStatus

DEPTH_EPS = 0.05  # keeps z bounded (max relative depth 1 / EPS = 20 units)
DEFAULT_MAX_POINTS = 150_000
OUTLIER_RATIO = 0.15  # depth jump vs. local median that marks a point as a flying pixel


@dataclass
class PointCloud:
    positions: np.ndarray  # (N, 3) float32, app world frame, relative units
    colors: np.ndarray  # (N, 3) uint8
    intrinsics: Intrinsics
    metadata: dict = field(default_factory=dict)

    @property
    def count(self) -> int:
        return int(self.positions.shape[0])

    def bounding_box(self) -> dict | None:
        if self.count == 0:
            return None
        lo = self.positions.min(axis=0)
        hi = self.positions.max(axis=0)
        return {"min": [float(v) for v in lo], "max": [float(v) for v in hi], "units": "relative"}


def normalise_disparity(disparity: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """Robust 2nd-98th percentile normalisation to [0, 1]. Invalid pixels return 0."""
    out = np.zeros(disparity.shape, dtype=np.float64)
    if not valid.any():
        return out
    lo, hi = np.percentile(disparity[valid], [2, 98])
    span = max(hi - lo, 1e-9)
    out[valid] = np.clip((disparity[valid] - lo) / span, 0.0, 1.0)
    return out


def relative_depth(disparity: np.ndarray, valid: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Returns (depth, mask): relative depth z = 1/(d+EPS) where valid, mask of usable pixels."""
    d = normalise_disparity(disparity, valid)
    depth = 1.0 / (d + DEPTH_EPS)
    usable = valid & np.isfinite(depth) & (depth > 0)
    return depth, usable


def _stride_for(height: int, width: int, max_points: int) -> int:
    if max_points <= 0:
        raise ValueError("max_points must be positive.")
    return max(1, int(math.ceil(math.sqrt(height * width / max_points))))


def _remove_flying_pixels(depth: np.ndarray, mask: np.ndarray, ratio: float) -> np.ndarray:
    """Drops pixels whose depth differs from the median of their 3x3 valid neighbourhood by > ratio."""
    h, w = depth.shape
    padded = np.pad(np.where(mask, depth, np.nan), 1, mode="constant", constant_values=np.nan)
    stack = np.stack([padded[dy : dy + h, dx : dx + w] for dy in range(3) for dx in range(3)], axis=0)
    with np.errstate(all="ignore"):
        med = np.nanmedian(stack, axis=0)
    jump = np.abs(depth - med) / np.maximum(med, 1e-9)
    keep = mask & ~(np.isfinite(jump) & (jump > ratio))
    return keep


def build_point_cloud(
    rgb: np.ndarray,
    disparity: np.ndarray,
    valid: np.ndarray,
    *,
    horizontal_fov_deg: float | None = None,
    intrinsics: Intrinsics | None = None,
    max_points: int = DEFAULT_MAX_POINTS,
    outlier_filter: bool = True,
    depth_representation: DepthRepresentation = DepthRepresentation.RELATIVE_INVERSE_DEPTH,
) -> PointCloud:
    """Builds the visible-surface cloud. rgb: (H, W, 3) uint8, disparity/valid: (H, W)."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError("rgb must be a (H, W, 3) uint8 array.")
    h, w = disparity.shape
    if rgb.shape[:2] != (h, w) or valid.shape != (h, w):
        raise ValueError("rgb, disparity and valid must share the same height and width.")

    if intrinsics is None:
        intrinsics = intrinsics_from_fov(
            w, h, horizontal_fov_deg if horizontal_fov_deg is not None else 60.0
        )
    elif (intrinsics.width, intrinsics.height) != (w, h):
        raise ValueError("Intrinsics do not match the image size.")

    depth, usable = relative_depth(disparity, valid)

    stride = _stride_for(h, w, max_points)
    depth_s = depth[::stride, ::stride]
    usable_s = usable[::stride, ::stride]
    rgb_s = rgb[::stride, ::stride]
    # Intrinsics for the sub-sampled grid: pixel (i, j) of the subgrid sits at full-res (i*s, j*s).
    k_s = Intrinsics(
        fx=intrinsics.fx / stride,
        fy=intrinsics.fy / stride,
        cx=intrinsics.cx / stride,
        cy=intrinsics.cy / stride,
        width=depth_s.shape[1],
        height=depth_s.shape[0],
        source=intrinsics.source,
    )

    before_filter = int(usable_s.sum())
    removed_flying = 0
    if outlier_filter:
        keep = _remove_flying_pixels(depth_s, usable_s, OUTLIER_RATIO)
        removed_flying = int(usable_s.sum() - keep.sum())
        usable_s = keep

    cam_pts = backproject(depth_s, usable_s, k_s)
    positions = camera_to_world(cam_pts).astype(np.float32)
    colors = rgb_s[usable_s].astype(np.uint8)

    finite = np.all(np.isfinite(positions), axis=1)
    positions, colors = positions[finite], colors[finite]

    meta = {
        "contract": "SUBSURFACE.photo_point_cloud",
        "contract_version": "1.0",
        "scale_status": ScaleStatus.RELATIVE_ONLY.value,
        "units": "relative",
        "geometry_provenance": GeometryProvenance.AI_ESTIMATED.value,
        "depth_representation": depth_representation.value,
        "depth_mapping": f"z = 1 / (d + {DEPTH_EPS}), d = percentile-normalised relative inverse depth",
        "coordinate_system": "world: x right, y forward (depth), z up; right-handed",
        "camera": intrinsics.to_dict(),
        "image_size": [w, h],
        "downsample_stride": stride,
        "max_points": max_points,
        "valid_source_pixels": int(valid.sum()),
        "points_before_outlier_filter": before_filter,
        "removed_flying_pixels": removed_flying,
        "point_count": int(positions.shape[0]),
        "outlier_filter": outlier_filter,
        "limitations": list(LIMITATIONS),
    }
    cloud = PointCloud(positions=positions, colors=colors, intrinsics=intrinsics, metadata=meta)
    cloud.metadata["bounding_box"] = cloud.bounding_box()
    return cloud


# -- export -------------------------------------------------------------------------------


def to_ply_bytes(cloud: PointCloud) -> bytes:
    n = cloud.count
    header = (
        "ply\nformat ascii 1.0\n"
        f"comment SUB-SURFACE relative units; scale RELATIVE_ONLY\n"
        f"element vertex {n}\n"
        "property float x\nproperty float y\nproperty float z\n"
        "property uchar red\nproperty uchar green\nproperty uchar blue\n"
        "end_header\n"
    )
    buf = io.StringIO()
    buf.write(header)
    for (x, y, z), (r, g, b) in zip(cloud.positions.tolist(), cloud.colors.tolist()):
        buf.write(f"{x:.6f} {y:.6f} {z:.6f} {r} {g} {b}\n")
    return buf.getvalue().encode("ascii")


def to_xyz_bytes(cloud: PointCloud) -> bytes:
    lines = [
        f"{x:.6f} {y:.6f} {z:.6f} {r} {g} {b}"
        for (x, y, z), (r, g, b) in zip(cloud.positions.tolist(), cloud.colors.tolist())
    ]
    return ("\n".join(lines) + ("\n" if lines else "")).encode("ascii")


def to_json_dict(cloud: PointCloud) -> dict:
    return {
        "metadata": cloud.metadata,
        "positions": [[round(float(c), 5) for c in p] for p in cloud.positions],
        "colors": cloud.colors.tolist(),
    }


def to_json_bytes(cloud: PointCloud) -> bytes:
    return json.dumps(to_json_dict(cloud), separators=(",", ":")).encode("utf-8")
