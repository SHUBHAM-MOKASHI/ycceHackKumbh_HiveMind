"""Which empty voxels have actually been observed.

* ``full_geometry``: every non-occupied voxel is FREE. Use only when the geometry is fully
  known (generated scenes, algorithm validation). It is labelled as such in the output.
* ``simulated_scan``: a voxel is FREE only if the straight segment from at least one scan
  station to its centre crosses no occupied voxel. This models a line-of-sight scanner
  (LiDAR / photogrammetry). Everything else stays UNKNOWN, never assumed empty.
"""

from __future__ import annotations

from typing import List, Optional

import numpy as np

from part_b.voids.grid import FREE, OCCUPIED, UNKNOWN, VoxelGrid


def default_stations(grid: VoxelGrid, ring: int = 8, standoff: float = 2.0, eye_height: float = 1.5) -> List[List[float]]:
    """Stations a field team could plausibly use: a ground ring plus four elevated points."""
    lo = grid.origin
    hi = grid.origin + np.array(grid.shape) * grid.voxel
    center = (lo + hi) / 2.0
    radius = float(np.linalg.norm((hi - lo)[:2]) / 2.0 + standoff)
    top = float(hi[2] + standoff)
    stations = []
    for n in range(ring):
        a = 2 * np.pi * n / ring
        stations.append([center[0] + radius * np.cos(a), center[1] + radius * np.sin(a), eye_height])
    for n in range(4):
        a = 2 * np.pi * n / 4 + np.pi / 4
        stations.append([center[0] + 0.5 * radius * np.cos(a), center[1] + 0.5 * radius * np.sin(a), top])
    return stations


def observe(grid: VoxelGrid, method: str, stations: Optional[List[List[float]]] = None, chunk: int = 4096) -> dict:
    empty = ~grid.occupied
    if method == "full_geometry":
        grid.state[empty] = FREE
        return {"method": method, "stations": [], "note": "ideal observation: all empty space treated as observed"}
    if method != "simulated_scan":
        raise ValueError(f"unknown observation method {method!r}")
    stations = stations if stations is not None else default_stations(grid)
    hi = grid.origin + np.array(grid.shape) * grid.voxel
    for s in stations:
        if np.all(np.asarray(s) > grid.origin) and np.all(np.asarray(s) < hi):
            idx = tuple(grid.index_of(np.array([s]))[0])
            if grid.occupied[idx]:
                raise ValueError(f"station {s} is inside an occupied voxel")
    # Work in voxel units on a grid padded by one empty layer: any sample outside the grid is
    # clipped into the padding and reads as empty, so no bounds mask is needed.
    padded = np.pad(grid.occupied, 1).ravel()
    pshape = np.array(grid.shape) + 2
    strides = np.array([pshape[1] * pshape[2], pshape[2], 1])
    step = 0.5                                                  # half a voxel between samples
    targets = np.argwhere(empty)
    target_v = (targets + 0.5).astype(np.float32)               # voxel-unit centres
    observed = np.zeros(len(targets), bool)
    for station in np.asarray(stations, dtype=float):
        s_v = ((station - grid.origin) / grid.voxel).astype(np.float32)
        todo = np.flatnonzero(~observed)
        for start in range(0, len(todo), chunk):
            sel = todo[start:start + chunk]
            vec = target_v[sel] - s_v
            dist = np.linalg.norm(vec, axis=1)
            frac = np.arange(1, int(np.ceil(dist.max() / step)), dtype=np.float32) * step
            # sample distance along each ray; samples at or past the target voxel collapse to
            # the station itself (never occupied), so they cannot block
            t = frac[None, :] * (frac[None, :] < (dist[:, None] - 0.75))
            pts = s_v + (vec / dist[:, None])[:, None, :] * t[:, :, None]
            ijk = np.clip(np.floor(pts).astype(np.int32) + 1, 0, pshape - 1)
            blocked = padded[ijk @ strides]
            observed[sel] |= ~blocked.any(axis=1)
    free_idx = targets[observed]
    grid.state[free_idx[:, 0], free_idx[:, 1], free_idx[:, 2]] = FREE
    return {
        "method": method,
        "stations": np.asarray(stations).tolist(),
        "model": "straight line of sight from each station to each voxel centre; occlusion by occupied voxels",
    }


def state_counts(grid: VoxelGrid) -> dict:
    interior = (slice(None), slice(None), slice(1, None))  # exclude the floor layer
    s = grid.state[interior]
    return {
        "occupied": int((s == OCCUPIED).sum()),
        "free_observed": int((s == FREE).sum()),
        "unknown": int((s == UNKNOWN).sum()),
    }
