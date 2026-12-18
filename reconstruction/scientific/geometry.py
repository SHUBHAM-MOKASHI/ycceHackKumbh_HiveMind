"""Oriented-box geometry in the application frame (x right, y forward, z up).

Quaternions use [x, y, z, w] order, matching the scene contract and Three.js.
"""

from __future__ import annotations

import numpy as np


def quat_to_matrix(q) -> np.ndarray:
    x, y, z, w = (float(c) for c in q)
    n = np.sqrt(x * x + y * y + z * z + w * w)
    if n == 0 or abs(n - 1.0) > 1e-3:
        raise ValueError("quaternion must be a unit quaternion [x, y, z, w]")
    x, y, z, w = x / n, y / n, z / n, w / n
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def aabb(center, dims, quat) -> tuple[np.ndarray, np.ndarray]:
    """Axis-aligned bounding box of an oriented box."""
    c = np.asarray(center, dtype=float)
    half = np.asarray(dims, dtype=float) / 2.0
    ext = np.abs(quat_to_matrix(quat)) @ half
    return c - ext, c + ext


def points_inside_box(points: np.ndarray, center, dims, quat) -> np.ndarray:
    """Boolean mask: which world points lie inside the oriented box (boundary inclusive)."""
    rot = quat_to_matrix(quat)
    local = (points - np.asarray(center, dtype=float)) @ rot  # R^T applied row-wise
    half = np.asarray(dims, dtype=float) / 2.0
    return np.all(np.abs(local) <= half + 1e-9, axis=1)


def box_corners(center, dims, quat) -> np.ndarray:
    half = np.asarray(dims, dtype=float) / 2.0
    signs = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], dtype=float)
    rot = quat_to_matrix(quat)
    return np.asarray(center, dtype=float) + (signs * half) @ rot.T


class GridMap:
    """Maps between world coordinates (metres) and voxel indices for a regular grid."""

    def __init__(self, origin, resolution: float, shape: tuple[int, int, int]):
        if not resolution > 0:
            raise ValueError("resolution must be positive")
        self.origin = np.asarray(origin, dtype=float)
        self.resolution = float(resolution)
        self.shape = tuple(int(s) for s in shape)

    def world_to_index(self, point) -> tuple[int, int, int] | None:
        """Voxel index containing the point, or None when outside the grid."""
        rel = (np.asarray(point, dtype=float) - self.origin) / self.resolution
        idx = np.floor(rel).astype(int)
        if np.any(idx < 0) or np.any(idx >= np.array(self.shape)):
            return None
        return int(idx[0]), int(idx[1]), int(idx[2])

    def index_to_world(self, idx) -> np.ndarray:
        """World coordinates of the voxel centre."""
        return self.origin + (np.asarray(idx, dtype=float) + 0.5) * self.resolution

    def to_dict(self) -> dict:
        return {
            "origin_m": [float(v) for v in self.origin],
            "resolution_m": self.resolution,
            "shape": list(self.shape),
        }
