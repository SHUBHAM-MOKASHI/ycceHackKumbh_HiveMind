"""Opening depth and accessible region of each cavity (M8).

Passable space is the route planner's definition (``part_b.routing.astar.build_field``):
observed free space (UNKNOWN only if allowed), conservative clearance >= rescuer radius, and a solid
surface within the support gap below. Accessibility is therefore consistent with routing.

Per opening:
* ``straight_depth_m``   distance from the opening face along the inward normal to the first solid
                         voxel (line-of-sight penetration);
* ``reachable_depth_m``  largest shortest-path distance (26-connected voxel graph) from the opening
                         to any cavity voxel a rescuer can reach without leaving the cavity;
* ``accessible_volume_m3`` / ``accessible_fraction`` of the cavity reached from this opening;
* ``depth_m`` = reachable_depth_m (how far in a rescuer can get), None if not enterable.

Per cavity: union over its openings (``accessible_volume_m3``, ``inaccessible_volume_m3``,
``accessible_fraction``) and ``access_status``. Voxel resolution limits every figure (± one voxel).
"""

from __future__ import annotations

from typing import Dict

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from part_b.voids.grid import VoxelGrid

HALF_OFFSETS = [d for d in np.ndindex(3, 3, 3) if d > (1, 1, 1)]   # 13 of the 26 neighbours, offset by +1


def _graph(mask: np.ndarray, voxel: float):
    idx = np.argwhere(mask)
    lookup = np.full(mask.shape, -1, np.int64)
    lookup[mask] = np.arange(len(idx))
    rows, cols, w = [], [], []
    shape = np.array(mask.shape)
    for d in HALF_OFFSETS:
        off = np.array(d) - 1
        nb = idx + off
        ok = np.all((nb >= 0) & (nb < shape), axis=1)
        a = np.where(ok)[0]
        b = lookup[nb[ok, 0], nb[ok, 1], nb[ok, 2]]
        keep = b >= 0
        rows.append(a[keep]); cols.append(b[keep])
        w.append(np.full(keep.sum(), np.linalg.norm(off) * voxel))
    rows, cols, w = np.concatenate(rows), np.concatenate(cols), np.concatenate(w)
    g = coo_matrix((w, (rows, cols)), shape=(len(idx), len(idx))).tocsr()
    return g, idx, lookup


def straight_depth(grid: VoxelGrid, start: np.ndarray, normal: np.ndarray, max_m: float = 50.0):
    """March from the opening face inward (against the outward normal) to the first occupied voxel.
    Returns (distance, hit_solid); hit_solid False means the line leaves the grid (open through)."""
    inward = -np.asarray(normal, float)
    face = np.asarray(start, float) + 0.5 * grid.voxel * np.asarray(normal, float)
    step = grid.voxel / 4.0
    shape = np.array(grid.shape)
    t = 0.0
    while t < max_m:
        t += step
        i = grid.index_of((face + inward * t)[None, :])[0]
        if np.any(i < 0) or np.any(i >= shape):
            return float(t), False     # left the grid: open through
        if grid.occupied[tuple(i)]:
            return float(t - step / 2), True
    return float(max_m), False


def annotate(grid: VoxelGrid, result: dict, rescuer_radius_m: float, allow_unknown: bool = False) -> None:
    """Add depth and accessibility fields to result['openings'] and result['cavities'] in place."""
    from part_b.routing.astar import RouteParams, build_field

    field = build_field(grid, {}, RouteParams(rescuer_radius_m=rescuer_radius_m, allow_unknown=allow_unknown))
    v3 = grid.voxel ** 3
    masks: Dict[str, np.ndarray] = result["_masks"]
    opening_voxels: Dict[str, np.ndarray] = result.get("_opening_voxels", {})
    by_cavity = {c["id"]: c for c in result["cavities"]}
    reached_by_cavity: Dict[str, np.ndarray] = {}
    graphs = {}

    for o in result["openings"]:
        cid = o["cavity"]
        cmask = masks[cid]
        region = cmask & field.passable
        if cid not in graphs:
            graphs[cid] = _graph(region, grid.voxel) if region.any() else None
        vox = opening_voxels.get(o["id"])
        sd, hit = straight_depth(grid, np.asarray(o["centroid"]), np.asarray(o["normal"]))
        o["straight_depth_m"] = sd if hit else None        # no solid along the line of sight
        o["open_through"] = not hit
        o["access_rule"] = (f"passable = {'observed or unknown' if allow_unknown else 'observed'} free space, "
                            f"clearance >= {rescuer_radius_m} m, solid surface within 1.2 m below; "
                            "distances inside the cavity only")
        if graphs[cid] is None or vox is None:
            o.update(reachable_depth_m=None, depth_m=None, accessible_volume_m3=0.0, accessible_fraction=0.0,
                     enterable=False)
            continue
        g, idx, lookup = graphs[cid]
        seeds = lookup[vox[:, 0], vox[:, 1], vox[:, 2]]
        seeds = seeds[seeds >= 0]
        if len(seeds) == 0:
            o.update(reachable_depth_m=None, depth_m=None, accessible_volume_m3=0.0, accessible_fraction=0.0,
                     enterable=False)
            continue
        dist = dijkstra(g, directed=False, indices=seeds, min_only=True)
        reach = np.isfinite(dist)
        depth = float(dist[reach].max() + grid.voxel / 2.0)
        o.update(reachable_depth_m=depth, depth_m=depth, enterable=True,
                 accessible_volume_m3=float(reach.sum() * v3),
                 accessible_fraction=float(reach.sum() / cmask.sum()))
        r = np.zeros(cmask.shape, bool)
        r[tuple(idx[reach].T)] = True
        reached_by_cavity[cid] = reached_by_cavity.get(cid, np.zeros(cmask.shape, bool)) | r

    for cid, c in by_cavity.items():
        reached = reached_by_cavity.get(cid)
        n = int(reached.sum()) if reached is not None else 0
        total = int(masks[cid].sum())
        c["accessible_volume_m3"] = float(n * v3)
        c["inaccessible_volume_m3"] = float((total - n) * v3)
        c["accessible_fraction"] = float(n / total) if total else 0.0
        if not c["openings"]:
            c["access_status"] = "ENCLOSED"
        elif n == 0:
            c["access_status"] = "NOT_ENTERABLE_AT_RADIUS"
        elif n < total * 0.5:
            c["access_status"] = "PARTLY_ACCESSIBLE"
        else:
            c["access_status"] = "ACCESSIBLE"
