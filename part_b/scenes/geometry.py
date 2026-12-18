"""Small, dependency-free (NumPy only) geometry helpers for oriented boxes.

Conventions (IMPLEMENTATION_PLAN.md §2): SI metres, z up, ground plane z = 0.
Quaternions are [x, y, z, w], the order the UI passes to THREE.Quaternion.set.
"""

from __future__ import annotations

import math
from typing import Sequence

import numpy as np


def quat_about_axis(axis: Sequence[float], angle_rad: float) -> np.ndarray:
    a = np.asarray(axis, dtype=float)
    a = a / np.linalg.norm(a)
    s = math.sin(angle_rad / 2.0)
    return np.array([a[0] * s, a[1] * s, a[2] * s, math.cos(angle_rad / 2.0)])


def quat_multiply(q1: Sequence[float], q2: Sequence[float]) -> np.ndarray:
    """Hamilton product q1 * q2 (apply q2 first, then q1), [x, y, z, w]."""
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    return np.array([
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
    ])


def quat_to_matrix(q: Sequence[float]) -> np.ndarray:
    x, y, z, w = np.asarray(q, dtype=float) / np.linalg.norm(q)
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def box_corners(pos: Sequence[float], dims: Sequence[float], quat: Sequence[float]) -> np.ndarray:
    """8 x 3 world-frame corners of an oriented box."""
    half = np.asarray(dims, dtype=float) / 2.0
    signs = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], dtype=float)
    return np.asarray(pos, dtype=float) + (signs * half) @ quat_to_matrix(quat).T


def points_in_box(points: np.ndarray, pos, dims, quat, tol: float = 0.0) -> np.ndarray:
    """Boolean mask of points (N x 3) inside an oriented box (inflated by tol)."""
    local = (np.asarray(points, dtype=float) - np.asarray(pos, dtype=float)) @ quat_to_matrix(quat)
    return np.all(np.abs(local) <= np.asarray(dims, dtype=float) / 2.0 + tol, axis=1)


def boxes_overlap(a: dict, b: dict, tol: float = 1e-6) -> bool:
    """Separating-axis test for two oriented boxes. Touching (within tol) is NOT overlap."""
    ra, rb = quat_to_matrix(a["quat"]), quat_to_matrix(b["quat"])
    ha, hb = np.asarray(a["dims"], float) / 2.0, np.asarray(b["dims"], float) / 2.0
    t = np.asarray(b["pos"], float) - np.asarray(a["pos"], float)
    axes = [ra[:, i] for i in range(3)] + [rb[:, i] for i in range(3)]
    for i in range(3):
        for j in range(3):
            cross = np.cross(ra[:, i], rb[:, j])
            n = np.linalg.norm(cross)
            if n > 1e-9:
                axes.append(cross / n)
    for axis in axes:
        proj_a = np.sum(ha * np.abs(ra.T @ axis))
        proj_b = np.sum(hb * np.abs(rb.T @ axis))
        if abs(t @ axis) >= proj_a + proj_b - tol:
            return False
    return True
