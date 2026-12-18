"""Cavity and opening extraction from a 3-state voxel grid.

Definitions (stated, not assumed silently):

* Non-solid voxel: not OCCUPIED (FREE or UNKNOWN).
* Covered voxel: some OCCUPIED voxel lies directly above it in the same column.
* Cavity: a 6-connected component of non-solid, covered voxels. It may contain UNKNOWN
  voxels: its ``unknown_fraction`` says how much of it was never observed. A mostly
  unobserved "cavity" may in reality be solid; its status says so.
* Exterior: non-solid voxels with nothing above them (open air).
* Opening: cavity voxels that face an exterior voxel, split by facing direction (+-x, +-y,
  +-z) and grouped into 26-connected patches; ``normal`` is that direction, outward.
* Clearance: radius of the largest ball centred in a voxel that touches no obstacle,
  from the Euclidean distance transform. CONSERVATIVE treats UNKNOWN as obstacle;
  OPTIMISTIC treats it as free. An opening is PASSABLE only if the conservative radius
  reaches the rescuer radius (an ASSUMPTION), UNCERTAIN if only the optimistic one does,
  TOO_NARROW otherwise.

Opening depth (passage length to the cavity) is a routing quantity and is not computed here.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np
from scipy import ndimage

from part_b.voids.grid import FREE, OCCUPIED, UNKNOWN, VoxelGrid

SIX = ndimage.generate_binary_structure(3, 1)
TWENTY_SIX = ndimage.generate_binary_structure(3, 3)
NEIGHBOURS = [np.array(d) for d in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]


def covered_mask(occupied: np.ndarray) -> np.ndarray:
    above_or_here = np.flip(np.logical_or.accumulate(np.flip(occupied, 2), axis=2), 2)
    covered = np.zeros_like(occupied)
    covered[:, :, :-1] = above_or_here[:, :, 1:]
    return covered


def clearance_fields(grid: VoxelGrid) -> Dict[str, np.ndarray]:
    """Ball radius (m) centred at each voxel; <= 0 inside obstacles."""
    half = grid.voxel / 2.0
    optimistic = ndimage.distance_transform_edt(~grid.occupied, sampling=grid.voxel) - half
    conservative = ndimage.distance_transform_edt(grid.state == FREE, sampling=grid.voxel) - half
    return {"optimistic": optimistic, "conservative": conservative}


def _shift(mask: np.ndarray, d: np.ndarray) -> np.ndarray:
    """out[x] = mask[x + d], False outside."""
    out = np.zeros_like(mask)
    src = tuple(slice(max(0, k), mask.shape[a] + min(0, k)) for a, k in enumerate(d))
    dst = tuple(slice(max(0, -k), mask.shape[a] + min(0, -k)) for a, k in enumerate(d))
    out[dst] = mask[src]
    return out


def _in_plane_extents(points: np.ndarray, normal: np.ndarray, voxel: float) -> Dict[str, float]:
    if abs(normal[2]) < 0.7:
        horiz = np.cross(normal, [0.0, 0.0, 1.0])
        horiz /= np.linalg.norm(horiz)
        width = float(np.ptp(points @ horiz)) + voxel
        height = float(np.ptp(points[:, 2])) + voxel
        return {"width_m": width, "height_m": height, "axes": "width horizontal, height vertical"}
    centred = points - points.mean(0)
    _, _, vt = np.linalg.svd(centred[:, :2], full_matrices=False) if len(points) > 1 else (None, None, np.eye(2))
    ext = np.ptp(centred[:, :2] @ vt.T, axis=0) + voxel if len(points) > 1 else np.array([voxel, voxel])
    return {"width_m": float(ext[0]), "height_m": float(ext[1]), "axes": "horizontal opening: principal extents"}


def extract(grid: VoxelGrid, rescuer_radius_m: float = 0.30, min_cavity_m3: float = 0.02,
            keep_masks: bool = False) -> dict:
    v3 = grid.voxel ** 3
    nonsolid = ~grid.occupied
    covered = covered_mask(grid.occupied)
    candidate = nonsolid & covered
    exterior = nonsolid & ~covered
    labels, n = ndimage.label(candidate, structure=SIX)
    clear = clearance_fields(grid)
    centers_cache = {}

    cavities: List[dict] = []
    openings: List[dict] = []
    opening_voxels: Dict[str, np.ndarray] = {}
    dropped = 0
    sizes = ndimage.sum_labels(np.ones_like(labels), labels, index=np.arange(1, n + 1)) if n else []
    for label_id, size in zip(range(1, n + 1), sizes):
        if size * v3 < min_cavity_m3:
            dropped += 1
            continue
        mask = labels == label_id
        idx = np.argwhere(mask)
        centers = grid.centers(idx)
        states = grid.state[mask]
        unknown_fraction = float((states == UNKNOWN).mean())
        cid = f"cavity_{len(cavities)}"
        bounding = sorted({grid.block_ids[i] for i in np.unique(grid.block_index[ndimage.binary_dilation(mask, SIX) & grid.occupied]) if i >= 0})
        if ndimage.binary_dilation(mask, SIX)[:, :, 0].any():
            bounding.append("floor")

        # openings: cavity voxels with an exterior 6-neighbour, split by the direction they
        # face (a corner voxel may belong to two), then grouped into connected patches. Without
        # the split, an end opening and a side gap meeting at a wall end merge into one patch.
        cavity_openings = []
        for d in NEIGHBOURS:
            face = mask & _shift(exterior, d)
            if not face.any():
                continue
            patch_labels, n_patch = ndimage.label(face, structure=TWENTY_SIX)
            normal = d.astype(float)
            for p in range(1, n_patch + 1):
                pmask = patch_labels == p
                pts = grid.centers(np.argwhere(pmask))
                r_cons = float(clear["conservative"][pmask].max())
                r_opt = float(clear["optimistic"][pmask].max())
                if r_cons >= rescuer_radius_m:
                    status = "PASSABLE"
                elif r_opt >= rescuer_radius_m:
                    status = "UNCERTAIN"
                else:
                    status = "TOO_NARROW"
                if keep_masks:
                    opening_voxels[f"{cid}_o{len(cavity_openings)}"] = np.argwhere(pmask)
                cavity_openings.append({
                    "id": f"{cid}_o{len(cavity_openings)}",
                    "cavity": cid,
                    "centroid": pts.mean(0).tolist(),
                    "normal": normal.tolist(),
                    **_in_plane_extents(pts, normal, grid.voxel),
                    "area_m2": float(len(pts) * grid.voxel ** 2),
                    "max_inscribed_radius_conservative_m": r_cons,
                    "max_inscribed_radius_optimistic_m": r_opt,
                    "unknown_fraction": float((grid.state[pmask] == UNKNOWN).mean()),
                    "depth_m": None,
                    "status": status,
                })
        openings += cavity_openings

        if unknown_fraction <= 0.05:
            obs_status = "OBSERVED"
        elif unknown_fraction < 0.95:
            obs_status = "PARTIALLY_OBSERVED"
        else:
            obs_status = "UNOBSERVED"
        cavities.append({
            "id": cid,
            "voxels": int(size),
            "volume_m3": float(size * v3),
            "observed_volume_m3": float((states == FREE).sum() * v3),
            "unknown_fraction": unknown_fraction,
            "bbox": [centers.min(0).tolist(), centers.max(0).tolist()],
            "centroid": centers.mean(0).tolist(),
            "max_height_m": float(np.ptp(centers[:, 2]) + grid.voxel),
            "max_inscribed_radius_conservative_m": float(clear["conservative"][mask].max()),
            "max_inscribed_radius_optimistic_m": float(clear["optimistic"][mask].max()),
            "bounded_by": bounding,
            "openings": [o["id"] for o in cavity_openings],
            "enclosure": "ENCLOSED" if not cavity_openings else "OPEN",
            "observation_status": obs_status,
            "status": "CANDIDATE" if obs_status == "OBSERVED" else "UNCERTAIN",
        })
        centers_cache[cid] = mask
    return {
        "cavities": cavities,
        "openings": openings,
        "dropped_small_components": dropped,
        "min_cavity_m3": min_cavity_m3,
        "rescuer_radius_m": rescuer_radius_m,
        "_masks": centers_cache,
        "_labels": labels,
        "_opening_voxels": opening_voxels,
    }
