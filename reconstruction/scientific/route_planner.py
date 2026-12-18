"""3D A* route planning on an occupancy grid.

Guarantees
- Only FREE voxels with clearance >= required radius are traversable. UNKNOWN is never traversable.
- 26-connected moves. A diagonal move is allowed only if every axis-aligned sub-step it implies
  is traversable (no corner cutting through blocked edges or corners).
- Heuristic: Euclidean distance to the target, which never overestimates the true cost.
- Start and target must be inside the grid, FREE, and clear enough. Otherwise the result says why.
- An exhausted search budget is reported as SEARCH_LIMIT_REACHED, never as "no route".
- Every returned path is re-verified step by step before it is reported.

A route here is a GEOMETRIC candidate only. It is not a safety or rescue authorisation.
"""

from __future__ import annotations

import heapq
import itertools
import math
import time

import numpy as np

from .cavities import clearance_field
from .contracts import RouteStatus, VoxelState
from .occupancy import OccupancyGrid

NEIGHBOURS = [
    (dx, dy, dz)
    for dx in (-1, 0, 1)
    for dy in (-1, 0, 1)
    for dz in (-1, 0, 1)
    if (dx, dy, dz) != (0, 0, 0)
]


def _subsets_of_moves(offset):
    """All non-empty axis-aligned sub-moves implied by a (possibly diagonal) offset."""
    comps = [(i, v) for i, v in enumerate(offset) if v != 0]
    out = []
    for r in range(1, len(comps) + 1):
        for combo in itertools.combinations(comps, r):
            sub = [0, 0, 0]
            for i, v in combo:
                sub[i] = v
            out.append(tuple(sub))
    return out


SUBMOVES = {off: _subsets_of_moves(off) for off in NEIGHBOURS}


def _move_allowed(idx, off, traversable, shape) -> bool:
    x, y, z = idx
    for sub in SUBMOVES[off]:
        cx, cy, cz = x + sub[0], y + sub[1], z + sub[2]
        if not (0 <= cx < shape[0] and 0 <= cy < shape[1] and 0 <= cz < shape[2]):
            return False
        if not traversable[cx, cy, cz]:
            return False
    return True


def _astar(start, goal, traversable, banned, max_expansions, res):
    shape = traversable.shape
    gx, gy, gz = goal

    def h(p):
        return math.dist(p, goal) * res

    counter = itertools.count()
    open_heap = [(h(start), 0.0, next(counter), start)]
    g_score = {start: 0.0}
    parent: dict = {}
    closed: set = set()
    explored = 0
    while open_heap:
        _, g, _, node = heapq.heappop(open_heap)
        if node in closed:
            continue
        if node == goal:
            path = [node]
            while path[-1] in parent:
                path.append(parent[path[-1]])
            path.reverse()
            return path, explored, "FOUND"
        closed.add(node)
        explored += 1
        if explored > max_expansions:
            return None, explored, "LIMIT"
        for off in NEIGHBOURS:
            nb = (node[0] + off[0], node[1] + off[1], node[2] + off[2])
            if not (0 <= nb[0] < shape[0] and 0 <= nb[1] < shape[1] and 0 <= nb[2] < shape[2]):
                continue  # bounds first: arrays must never be indexed out of range
            if nb in closed or banned[nb]:
                continue
            if not _move_allowed(node, off, traversable, shape):
                continue
            step = math.sqrt(off[0] ** 2 + off[1] ** 2 + off[2] ** 2) * res
            ng = g + step
            if ng < g_score.get(nb, math.inf):
                g_score[nb] = ng
                parent[nb] = node
                heapq.heappush(open_heap, (ng + h(nb), ng, next(counter), nb))
    return None, explored, "NONE"


def verify_path(path, traversable) -> dict:
    """Independent step-by-step check of a voxel path."""
    shape = traversable.shape
    for a, b in zip(path, path[1:]):
        off = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
        if off not in SUBMOVES:
            return {"ok": False, "reason": f"non-adjacent step {a}->{b}"}
        if not _move_allowed(a, off, traversable, shape):
            return {"ok": False, "reason": f"blocked or cut-corner step {a}->{b}"}
    if not all(traversable[p] for p in path):
        return {"ok": False, "reason": "path contains a non-traversable voxel"}
    return {"ok": True, "reason": "every step traversable; no corner cutting"}


def _check_endpoint(occ: OccupancyGrid, point, traversable, label: str):
    idx = occ.grid.world_to_index(point)
    if idx is None:
        return None, {"status": RouteStatus.INVALID_START if label == "start" else RouteStatus.INVALID_TARGET,
                      "reason": f"{label} is outside the scene bounds."}
    state = VoxelState(int(occ.states[idx]))
    if state != VoxelState.FREE:
        reason = {VoxelState.OCCUPIED: "is inside a solid (occupied) voxel",
                  VoxelState.UNKNOWN: "is in an unknown region and cannot be used"}[state]
        return None, {"status": RouteStatus.INVALID_START if label == "start" else RouteStatus.INVALID_TARGET,
                      "reason": f"{label} {reason}."}
    if not traversable[idx]:
        return None, {"status": RouteStatus.INVALID_START if label == "start" else RouteStatus.INVALID_TARGET,
                      "reason": f"{label} has insufficient clearance for the required envelope."}
    return idx, None


def plan_routes(
    occ: OccupancyGrid,
    start_m,
    target_m,
    *,
    required_radius_m: float = 0.0,
    max_routes: int = 3,
    max_expansions: int = 500_000,
    scene_revision: int | None = None,
) -> dict:
    t0 = time.perf_counter()
    if required_radius_m < 0 or not math.isfinite(required_radius_m):
        raise ValueError("required_radius_m must be a non-negative finite number")
    clear = clearance_field(occ)
    free = occ.states == VoxelState.FREE
    traversable = free & (clear >= required_radius_m - 1e-12) if required_radius_m > 0 else free.copy()
    res = occ.grid.resolution

    base = {
        "scene_revision": scene_revision,
        "grid": occ.grid.to_dict(),
        "required_radius_m": float(required_radius_m),
        "traversable_voxels": int(traversable.sum()),
        "limitations": [
            "Geometric candidate only. Structural stability along the path is not assessed here.",
            "Unknown voxels are never traversable; a route cannot pass through unobserved space.",
            "No route is authorised for real rescue entry.",
        ],
    }

    s_idx, s_err = _check_endpoint(occ, start_m, traversable, "start")
    if s_err:
        return {**base, **s_err, "candidates": [], "compute_ms": _ms(t0)}
    t_idx, t_err = _check_endpoint(occ, target_m, traversable, "target")
    if t_err:
        return {**base, **t_err, "candidates": [], "compute_ms": _ms(t0)}

    if s_idx == t_idx:
        path = [s_idx]
        return {
            **base,
            "status": RouteStatus.GEOMETRIC_CANDIDATE.value,
            "candidates": [_candidate(occ, path, clear, 0, 0.0, 0.0, traversable)],
            "compute_ms": _ms(t0),
        }

    banned = np.zeros(occ.states.shape, dtype=bool)
    candidates = []
    total_explored = 0
    limit_hit = False
    for k in range(max_routes):
        t_search = time.perf_counter()
        path, explored, outcome = _astar(s_idx, t_idx, traversable, banned, max_expansions, res)
        total_explored += explored
        if outcome == "LIMIT":
            limit_hit = True
            break
        if outcome == "NONE":
            break
        check = verify_path(path, traversable)
        if not check["ok"]:
            raise RuntimeError(f"internal error: A* produced an invalid path: {check['reason']}")
        candidates.append(_candidate(occ, path, clear, k, explored, (time.perf_counter() - t_search) * 1000.0, traversable))
        # Ban this route's interior (not the endpoints' immediate neighbourhood) for the next search.
        for p in path[1:-1]:
            banned[p] = True
        if len(path) <= 2:
            break

    result = {**base, "candidates": candidates, "total_explored": total_explored, "compute_ms": _ms(t0)}
    if candidates:
        result["status"] = RouteStatus.GEOMETRIC_CANDIDATE.value
    elif limit_hit:
        result["status"] = RouteStatus.SEARCH_LIMIT_REACHED.value
        result["reason"] = f"Search budget of {max_expansions:,} expansions exhausted before a route was proven."
    else:
        result["status"] = RouteStatus.NO_FEASIBLE_ROUTE.value
        result["reason"] = "Search completed: no collision-free, clearance-compliant path exists in the modelled free space."
    return result


def _candidate(occ, path, clear, index, explored, ms, traversable):
    pts = np.array([occ.grid.index_to_world(p) for p in path])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1) if len(pts) > 1 else np.zeros(0)
    min_clear = float(min(clear[p] for p in path))
    return {
        "route_index": index,
        "waypoints_m": [[float(v) for v in p] for p in pts],
        "voxel_path": [list(map(int, p)) for p in path],
        "length_m": float(seg.sum()),
        "min_clearance_m": min_clear,
        "explored": int(explored),
        "compute_ms": float(ms),
        "collision_check": verify_path(path, traversable),
        "classification": RouteStatus.GEOMETRIC_CANDIDATE.value,
    }


def _ms(t0):
    return (time.perf_counter() - t0) * 1000.0
