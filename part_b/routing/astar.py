"""3D rescue-route planning on the voids voxel grid (A*, 26-connected).

Hard constraints (never traded against cost):
* entry and target must not lie inside a block or below ground (rejected, not moved);
* a route voxel is FREE_OBSERVED with conservative clearance >= rescuer radius
  (UNKNOWN counts as obstacle; ``allow_unknown`` relaxes this and is reported);
* it lies within ``max_support_gap_m`` above a solid voxel (a rescuer crawls or climbs,
  does not fly);
* endpoints snap to the nearest valid voxel within ``snap_m`` or the request fails.

Soft cost per step = length x (1 + w_clear * tightness + w_risk * overhead risk + w_unknown * unknown nearby)
where tightness = max(0, preferred clearance - clearance) / preferred clearance and overhead risk
comes from the keystone label of the first block above the voxel (RED 1.0, AMBER / UNKNOWN 0.5).

Every route is re-checked by sampling its segments every 5 cm. Output is labelled
CANDIDATE_RESCUE_ROUTE and is never a field-approved route.
"""

from __future__ import annotations

import heapq
import itertools
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Sequence

import numpy as np
from scipy import ndimage

from part_b.scenes.common import rounded
from part_b.voids.extract import clearance_fields
from part_b.voids.grid import FREE, UNKNOWN, VoxelGrid

RISK_WEIGHT = {"RED": 1.0, "AMBER": 0.5, "UNKNOWN": 0.5, "GREEN": 0.0}
OFFSETS = [d for d in itertools.product((-1, 0, 1), repeat=3) if d != (0, 0, 0)]


@dataclass
class RouteParams:
    rescuer_radius_m: float = 0.30        # ASSUMPTION, configurable
    preferred_clearance_m: float = 0.60
    max_support_gap_m: float = 1.2        # max height above a solid surface
    snap_m: float = 0.6
    w_clear: float = 2.0
    w_risk: float = 3.0
    w_unknown: float = 1.0
    allow_unknown: bool = False


@dataclass
class RouteField:
    grid: VoxelGrid
    passable: np.ndarray
    clearance: np.ndarray
    risk: np.ndarray
    unknown_near: np.ndarray
    overhead_block: np.ndarray


def build_field(grid: VoxelGrid, block_risk: Dict[str, str], rp: RouteParams) -> RouteField:
    clear = clearance_fields(grid)
    c = clear["optimistic"] if rp.allow_unknown else clear["conservative"]
    ok_state = (grid.state == FREE) | ((grid.state == UNKNOWN) if rp.allow_unknown else False)
    # support: a solid voxel within max_support_gap below
    gap = int(np.ceil(rp.max_support_gap_m / grid.voxel))
    occ = grid.occupied
    support = np.zeros_like(occ)
    for k in range(1, gap + 1):
        support[:, :, k:] |= occ[:, :, :-k]
    passable = ok_state & (c >= rp.rescuer_radius_m) & support
    # overhead block: first occupied voxel above each voxel, in the same column
    nz = occ.shape[2]
    overhead = np.full(occ.shape, -1, np.int32)
    current = np.full(occ.shape[:2], -1, np.int32)
    for k in range(nz - 1, -1, -1):
        overhead[:, :, k] = current
        here = occ[:, :, k]
        current = np.where(here, grid.block_index[:, :, k], current)
    risk = np.zeros(occ.shape, np.float32)
    for idx, bid in enumerate(grid.block_ids):
        w = RISK_WEIGHT.get(block_risk.get(bid, "UNKNOWN"), 0.5)
        if w:
            risk[overhead == idx] = w
    r_vox = int(np.ceil(rp.rescuer_radius_m / grid.voxel))
    unknown_near = ndimage.maximum_filter((grid.state == UNKNOWN).astype(np.uint8), size=2 * r_vox + 1) > 0
    return RouteField(grid, passable, c, risk, unknown_near, overhead)


def _snap(field: RouteField, point: Sequence[float], snap_m: float) -> Optional[tuple]:
    g = field.grid
    idx = g.index_of(np.array([point]))[0]
    r = int(np.ceil(snap_m / g.voxel))
    lo = np.maximum(idx - r, 0)
    hi = np.minimum(idx + r + 1, np.array(g.shape))
    sub = field.passable[lo[0]:hi[0], lo[1]:hi[1], lo[2]:hi[2]]
    cand = np.argwhere(sub)
    if len(cand) == 0:
        return None
    cand = cand + lo
    d = np.linalg.norm(g.centers(cand) - np.asarray(point, float), axis=1)
    k = int(np.argmin(d))
    return tuple(int(v) for v in cand[k]) if d[k] <= snap_m else None


def astar(field: RouteField, start: tuple, goal: tuple, rp: RouteParams, w_clear: float, w_risk: float,
          w_unknown: float) -> Optional[List[tuple]]:
    g = field.grid
    shape = g.shape
    pref = rp.preferred_clearance_m
    tight = np.clip((pref - field.clearance) / pref, 0.0, 1.0)
    step_cost = 1.0 + w_clear * tight + w_risk * field.risk + w_unknown * field.unknown_near
    goal_c = np.array(goal, float)
    h = lambda n: float(np.linalg.norm(np.array(n, float) - goal_c))
    dist = {start: 0.0}
    came: Dict[tuple, tuple] = {}
    heap = [(h(start), 0.0, start)]
    lengths = {d: float(np.linalg.norm(d)) for d in OFFSETS}
    while heap:
        _, gcost, node = heapq.heappop(heap)
        if node == goal:
            path = [node]
            while node in came:
                node = came[node]
                path.append(node)
            return path[::-1]
        if gcost > dist.get(node, np.inf):
            continue
        for d in OFFSETS:
            nb = (node[0] + d[0], node[1] + d[1], node[2] + d[2])
            if not (0 <= nb[0] < shape[0] and 0 <= nb[1] < shape[1] and 0 <= nb[2] < shape[2]):
                continue
            if not field.passable[nb]:
                continue
            ng = gcost + lengths[d] * 0.5 * (step_cost[node] + step_cost[nb])
            if ng < dist.get(nb, np.inf):
                dist[nb] = ng
                came[nb] = node
                heapq.heappush(heap, (ng + h(nb), ng, nb))
    return None


def _validate(field: RouteField, pts: np.ndarray, scene: dict, rp: RouteParams) -> dict:
    """Sample every 5 cm; check blocks are not entered and clearance holds."""
    from part_b.scenes.geometry import points_in_box

    samples = []
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(2, int(np.ceil(np.linalg.norm(b - a) / 0.05)) + 1)
        samples.append(a + (b - a) * np.linspace(0, 1, n)[:, None])
    s = np.vstack(samples)
    collisions = int(sum(points_in_box(s, b["pos"], b["dims"], b["quat"]).sum() for b in scene["blocks"]))
    collisions += int((s[:, 2] < 0).sum())
    g = field.grid
    idx = np.clip(g.index_of(s), 0, np.array(g.shape) - 1)
    clear = field.clearance[idx[:, 0], idx[:, 1], idx[:, 2]]
    unknown = field.unknown_near[idx[:, 0], idx[:, 1], idx[:, 2]]
    steps = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    return {"collisions": collisions, "min_clearance_m": float(clear.min()),
            "unknown_exposure": float(unknown.mean()), "continuous": bool((steps <= g.voxel * np.sqrt(3) + 1e-9).all()),
            "samples": int(len(s))}


def plan(scene: dict, grid: VoxelGrid, entry: Sequence[float], target: Sequence[float],
         block_risk: Optional[Dict[str, str]] = None, params: Optional[RouteParams] = None,
         alternatives: bool = True, target_meta: Optional[dict] = None) -> dict:
    rp = params or RouteParams()
    field = build_field(grid, block_risk or {}, rp)
    base = {"scene_id": scene["scene_id"], "label": "CANDIDATE_RESCUE_ROUTE", "entry": list(entry),
            "target": list(target), "target_meta": target_meta, "params": asdict(rp),
            "provenance": {"tag": "SIMULATION-DERIVED", "method": "3D A* on voxel clearance field"},
            "disclaimer": "Candidate route only; not field-approved or guaranteed safe."}
    from part_b.scenes.geometry import points_in_box

    for name, pt in (("entry", entry), ("target", target)):
        inside = [b["id"] for b in scene["blocks"] if points_in_box(np.array([pt], float), b["pos"], b["dims"], b["quat"])[0]]
        if inside or pt[2] < 0:
            where = f"inside block {inside[0]}" if inside else "below the ground"
            return {**base, "status": "NOT_COMPUTABLE", "reason": f"{name} point lies {where}; choose a point in open space"}
    s = _snap(field, entry, rp.snap_m)
    t = _snap(field, target, rp.snap_m)
    if s is None or t is None:
        which = " and ".join(n for n, v in (("entry", s), ("target", t)) if v is None)
        return {**base, "status": "NO_FEASIBLE_ROUTE", "reason":
                f"{which} has no passable voxel within {rp.snap_m} m (clearance >= {rp.rescuer_radius_m} m, observed, supported)"}
    if s == t:
        return {**base, "status": "NOT_COMPUTABLE", "reason": "entry and target snap to the same voxel"}
    variants = [("lowest-modelled-risk", rp.w_clear, rp.w_risk, rp.w_unknown)]
    if alternatives:
        variants += [("shortest", 0.0, 0.0, 0.0), ("highest-clearance", rp.w_clear * 5, rp.w_risk, rp.w_unknown)]
    routes, seen = [], set()
    for name, wc, wr, wu in variants:
        path = astar(field, s, t, rp, wc, wr, wu)
        if path is None:
            continue
        key = tuple(path)
        if key in seen:
            continue
        seen.add(key)
        pts = grid.centers(np.array(path))
        pts = np.vstack([np.asarray(entry, float), pts, np.asarray(target, float)])
        v = _validate(field, pts[1:-1], scene, rp)
        idx = np.array(path)
        over = field.overhead_block[idx[:, 0], idx[:, 1], idx[:, 2]]
        hazards = sorted({grid.block_ids[o] for o in over if o >= 0 and (block_risk or {}).get(grid.block_ids[o]) in ("RED", "AMBER")})
        risk_mean = float(field.risk[idx[:, 0], idx[:, 1], idx[:, 2]].mean())
        level = "POTENTIALLY_CRITICAL" if any((block_risk or {}).get(h) == "RED" for h in hazards) else \
            ("ELEVATED_RISK" if hazards else ("UNKNOWN_RISK" if not block_risk else "LOWER_ASSESSED_RISK"))
        warnings = []
        if v["collisions"]:
            warnings.append(f"{v['collisions']} sampled points inside blocks")
        if v["unknown_exposure"] > 0:
            warnings.append(f"{v['unknown_exposure']:.0%} of the route passes within one rescuer radius of UNKNOWN space")
        valid = v["collisions"] == 0 and v["continuous"] and v["min_clearance_m"] >= rp.rescuer_radius_m - 1e-9
        routes.append({
            "id": f"ROUTE-{name}", "variant": name, "status": "OK" if valid else "NOT_COMPUTABLE",
            "reason": None if valid else "route failed re-validation",
            "path": pts.tolist(), "waypoints": len(pts),
            "length_m": float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()),
            "min_clearance_m": v["min_clearance_m"], "collisions": v["collisions"],
            "unknown_exposure": v["unknown_exposure"], "unknown_regions": int(v["unknown_exposure"] > 0),
            "overhead_hazards": hazards, "risk_score": risk_mean, "structural_risk": level,
            "validation": {**v, "valid": valid}, "warnings": warnings,
            "snap_distance_m": {"entry": float(np.linalg.norm(pts[1] - pts[0])), "target": float(np.linalg.norm(pts[-1] - pts[-2]))},
            "min_fos": None,
        })
    if not routes:
        return {**base, "status": "NO_FEASIBLE_ROUTE",
                "reason": f"no connected passable corridor (clearance >= {rp.rescuer_radius_m} m, observed space)"}
    primary, alts = routes[0], routes[1:]
    return rounded({**base, **primary, "alternatives": alts})
