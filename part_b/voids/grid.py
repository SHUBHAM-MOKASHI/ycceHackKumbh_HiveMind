"""Three-state voxel grid built from a scene's oriented boxes.

States (uint8): UNKNOWN = 0, FREE = 1 (observed empty), OCCUPIED = 2.
The floor (z < 0) is solid and is represented by the extra layer k = 0.
A voxel is OCCUPIED when its centre lies inside a block. Voxels larger than about half the
thinnest block can let free space leak through inclined slabs; ``leak_risk`` reports it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

from part_b.scenes.geometry import box_corners, points_in_box

UNKNOWN, FREE, OCCUPIED = 0, 1, 2


@dataclass
class VoxelGrid:
    origin: np.ndarray          # world coordinate of the corner of voxel (0, 0, 0); z = -voxel
    voxel: float
    shape: Tuple[int, int, int]
    occupied: np.ndarray        # bool
    state: np.ndarray           # uint8, UNKNOWN / FREE / OCCUPIED
    block_index: np.ndarray     # int16, index into scene blocks, -1 = none, -2 = floor
    block_ids: List[str]

    def centers(self, idx: np.ndarray) -> np.ndarray:
        return self.origin + (np.asarray(idx, dtype=float) + 0.5) * self.voxel

    def all_centers(self) -> np.ndarray:
        i, j, k = np.indices(self.shape)
        return self.centers(np.stack([i, j, k], -1).reshape(-1, 3)).reshape(*self.shape, 3)

    def index_of(self, points: np.ndarray) -> np.ndarray:
        return np.floor((np.asarray(points, float) - self.origin) / self.voxel).astype(int)


def build_grid(scene: dict, voxel: float = 0.1, pad: float = 0.6, top_pad: float = 0.6) -> Tuple[VoxelGrid, dict]:
    """Rasterise all blocks. Every non-floor voxel starts UNKNOWN; observation sets FREE."""
    if voxel <= 0:
        raise ValueError("voxel must be > 0")
    corners = np.vstack([box_corners(b["pos"], b["dims"], b["quat"]) for b in scene["blocks"]])
    lo = np.array([corners[:, 0].min() - pad, corners[:, 1].min() - pad, -voxel])
    hi = np.array([corners[:, 0].max() + pad, corners[:, 1].max() + pad, corners[:, 2].max() + top_pad])
    shape = tuple(int(n) for n in np.ceil((hi - lo) / voxel))
    origin = lo
    grid = VoxelGrid(origin, voxel, shape, np.zeros(shape, bool), np.zeros(shape, np.uint8),
                     np.full(shape, -1, np.int16), [b["id"] for b in scene["blocks"]])
    centers = grid.all_centers().reshape(-1, 3)
    flat_occ = grid.occupied.reshape(-1)
    flat_idx = grid.block_index.reshape(-1)
    for n, block in enumerate(scene["blocks"]):
        bc = box_corners(block["pos"], block["dims"], block["quat"])
        sel = np.all((centers >= bc.min(0) - voxel) & (centers <= bc.max(0) + voxel), axis=1)
        inside = np.zeros(len(centers), bool)
        inside[sel] = points_in_box(centers[sel], block["pos"], block["dims"], block["quat"])
        flat_occ |= inside
        flat_idx[inside] = n
    grid.occupied[:, :, 0] = True               # floor layer
    grid.block_index[:, :, 0] = -2
    grid.state[grid.occupied] = OCCUPIED
    thinnest = min(min(b["dims"]) for b in scene["blocks"])
    info = {
        "voxel_m": voxel,
        "origin": origin.tolist(),
        "shape": list(shape),
        "floor_layer": "k=0 is solid floor (z in [-voxel, 0))",
        "thinnest_block_m": thinnest,
        "leak_risk": bool(voxel > thinnest / 2.0),
    }
    return grid, info
