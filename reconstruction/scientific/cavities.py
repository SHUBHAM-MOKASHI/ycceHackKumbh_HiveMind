"""Free-space connectivity, clearance and cavity identification on an occupancy grid.

Terminology
- A "modelled cavity" is a 6-connected component of FREE voxels in the model.
- It is NOT a confirmed survivable void. Only a component fully enclosed by OCCUPIED voxels is
  reported as ENCLOSED_IN_MODEL, and even then survivability is never asserted.
- Clearance is conservative: the distance to the nearest OCCUPIED or UNKNOWN voxel, because
  unseen space cannot be assumed to be solid or empty.
"""

from __future__ import annotations

import time

import numpy as np
from scipy import ndimage

from .contracts import VoxelState
from .occupancy import OccupancyGrid

FACE_STRUCTURE = ndimage.generate_binary_structure(3, 1)  # 6-connectivity


def clearance_field(occ: OccupancyGrid) -> np.ndarray:
    """Per-voxel clearance in metres for FREE voxels (0 elsewhere).

    Uses the centre of a free voxel to the centre of the nearest blocked voxel, minus half a voxel:
    a conservative estimate of the distance to the blocked voxel's surface.
    """
    free = occ.states == VoxelState.FREE
    if not free.any():
        return np.zeros(occ.states.shape, dtype=float)
    dist_vox = ndimage.distance_transform_edt(free)  # distance to nearest non-free voxel
    clear = np.maximum(dist_vox - 0.5, 0.0) * occ.grid.resolution
    clear[~free] = 0.0
    return clear


def analyse_cavities(occ: OccupancyGrid, *, max_entry_candidates: int = 10) -> dict:
    t0 = time.perf_counter()
    free = occ.states == VoxelState.FREE
    unknown = occ.states == VoxelState.UNKNOWN
    labels, n = ndimage.label(free, structure=FACE_STRUCTURE)
    clear = clearance_field(occ)
    res = occ.grid.resolution
    unknown_near = ndimage.binary_dilation(unknown, structure=FACE_STRUCTURE)

    cavities = []
    entries: list[dict] = []
    for label_id in range(1, n + 1):
        mask = labels == label_id
        idx = np.argwhere(mask)
        lo_idx, hi_idx = idx.min(axis=0), idx.max(axis=0)
        touches_grid_edge = bool(
            (idx == 0).any() or (idx == np.array(occ.states.shape) - 1).any()
        )
        touches_unknown = bool((mask & unknown_near).any())
        open_to_unknown = touches_unknown or touches_grid_edge
        max_clear = float(clear[mask].max())
        centre = occ.grid.origin + (idx.mean(axis=0) + 0.5) * res
        cavities.append(
            {
                "component_id": int(label_id),
                "voxel_count": int(idx.shape[0]),
                "volume_m3": float(idx.shape[0] * res**3),
                "bbox_min_m": [float(v) for v in occ.grid.origin + (lo_idx + 0.5) * res - res / 2],
                "bbox_max_m": [float(v) for v in occ.grid.origin + (hi_idx + 0.5) * res + res / 2],
                "centroid_m": [float(v) for v in centre],
                "max_clearance_m": max_clear,
                "touches_unknown": touches_unknown,
                "touches_grid_edge": touches_grid_edge,
                "status": "OPEN_TO_UNKNOWN" if open_to_unknown else "ENCLOSED_IN_MODEL",
                "survivable_void_confirmed": False,
            }
        )
        if open_to_unknown:
            # Entry candidates: free voxels on the open boundary, ranked by clearance.
            boundary = mask & (unknown_near | _grid_edge_mask(occ.states.shape))
            b_idx = np.argwhere(boundary)
            if b_idx.size:
                order = np.argsort(-clear[boundary])[:max_entry_candidates]
                for pos in b_idx[order]:
                    entries.append(
                        {
                            "component_id": int(label_id),
                            "index": [int(v) for v in pos],
                            "position_m": [float(v) for v in occ.grid.index_to_world(pos)],
                            "clearance_m": float(clear[tuple(pos)]),
                        }
                    )
    cavities.sort(key=lambda c: -c["voxel_count"])
    entries.sort(key=lambda e: -e["clearance_m"])
    return {
        "component_count": int(n),
        "cavities": cavities,
        "entry_candidates": entries[:max_entry_candidates],
        "max_clearance_m": float(clear.max()) if clear.size else 0.0,
        "compute_ms": (time.perf_counter() - t0) * 1000.0,
        "limitations": [
            "Connectivity is computed on the modelled grid only. Unknown voxels are treated as blocking.",
            "OPEN_TO_UNKNOWN components may connect to unobserved space; they are not confirmed voids.",
            "No component is declared survivable. Survivable voids require independent verification.",
        ],
    }


def _grid_edge_mask(shape) -> np.ndarray:
    m = np.zeros(shape, dtype=bool)
    m[0, :, :] = m[-1, :, :] = True
    m[:, 0, :] = m[:, -1, :] = True
    m[:, :, 0] = m[:, :, -1] = True
    return m
