"""Post-removal route reassessment.

The original scene is never modified. A separate hypothetical scene is built from the original contract with:
- the removed object dropped, and
- every remaining dynamic object moved to its actual final pose from the Rapier removal run.

Occupancy, clearance and the existing A* planner are then run on the original and the hypothetical scene with
identical bounds, resolution, default state, clearance radius, start and target. The comparison reports what
changed. It does not assume removal improves a route. Space freed by a removed object takes the default state
of the grid (UNKNOWN unless the caller explicitly chooses FREE), because it was never observed as free.
"""

from __future__ import annotations

import copy

import numpy as np

from . import scene_adapter
from .cavities import clearance_field
from .contracts import ScientificError, VoxelState
from .occupancy import build_occupancy
from .route_planner import plan_routes


def hypothetical_contract(original: dict, removal: dict) -> dict:
    """Builds the post-removal scene from the actual final poses. Does not mutate the input."""
    if removal.get("status") != "OK" or not removal.get("final_poses"):
        raise ScientificError("NOT_COMPUTABLE", "Post-removal scene needs a completed removal simulation.")
    removed = removal["removed_id"]
    poses = removal["final_poses"]
    out = copy.deepcopy(original)
    kept = []
    for obj in out["objects"]:
        if obj["id"] == removed:
            continue
        if obj["id"] in poses and not obj.get("fixed", False):
            pose = poses[obj["id"]]
            obj["position"] = [float(v) for v in pose["position"]]
            obj["rotation"] = [float(v) for v in pose["quat"]]
        kept.append(obj)
    out["objects"] = kept
    out["scene_id"] = f"{original['scene_id']}+REMOVED-{removed}"
    out["evidence"] = list(out.get("evidence", [])) + [{
        "kind": "HYPOTHETICAL_POST_REMOVAL",
        "removed_id": removed,
        "source": "Rapier3D removal run, final poses at end of simulated time",
        "end_state_motion_m": removal.get("end_state_motion_m"),
    }]
    out["limitations"] = list(out.get("limitations", [])) + [
        "Hypothetical post-removal scene. Object poses are modelled rigid-body results, not observations.",
    ]
    return out


def _route_summary(plan: dict) -> dict:
    cands = plan.get("candidates", [])
    return {
        "status": plan["status"],
        "candidate_count": len(cands),
        "primary_length_m": cands[0]["length_m"] if cands else None,
        "primary_min_clearance_m": cands[0]["min_clearance_m"] if cands else None,
        "primary_collision_ok": cands[0]["collision_check"]["ok"] if cands else None,
        "routes": [
            {"index": i, "length_m": c["length_m"], "min_clearance_m": c["min_clearance_m"],
             "waypoints_m": c["waypoints_m"]}
            for i, c in enumerate(cands)
        ],
        "reason": plan.get("reason"),
    }


def _min_finite(values) -> float | None:
    finite = values[np.isfinite(values)]
    return float(finite.min()) if finite.size else None


def _route_signature(c: dict) -> tuple:
    return tuple(round(v, 3) for wp in c["waypoints_m"] for v in wp)


def compare(original_scene, hypothetical_scene, *, bounds_min, bounds_max, resolution, default_state,
            start, target, required_radius_m, max_routes, max_cells, max_expansions) -> dict:
    kw = dict(bounds_min=bounds_min, bounds_max=bounds_max, resolution=resolution, default_state=default_state,
              max_cells=max_cells)
    before_occ = build_occupancy(original_scene, **kw)
    after_occ = build_occupancy(hypothetical_scene, **kw)
    route_kw = dict(required_radius_m=required_radius_m, max_routes=max_routes, max_expansions=max_expansions)
    clear_before = clearance_field(before_occ)
    clear_after = clearance_field(after_occ)
    before = plan_routes(before_occ, start, target, scene_revision=original_scene.revision, **route_kw)
    after = plan_routes(after_occ, start, target, scene_revision=hypothetical_scene.revision, **route_kw)

    b, a = before_occ.states, after_occ.states
    changed = b != a
    transitions = {
        "FREE_to_OCCUPIED": int(np.count_nonzero((b == VoxelState.FREE) & (a == VoxelState.OCCUPIED))),
        "OCCUPIED_to_FREE": int(np.count_nonzero((b == VoxelState.OCCUPIED) & (a == VoxelState.FREE))),
        "OCCUPIED_to_UNKNOWN": int(np.count_nonzero((b == VoxelState.OCCUPIED) & (a == VoxelState.UNKNOWN))),
        "FREE_to_UNKNOWN": int(np.count_nonzero((b == VoxelState.FREE) & (a == VoxelState.UNKNOWN))),
        "UNKNOWN_to_FREE": int(np.count_nonzero((b == VoxelState.UNKNOWN) & (a == VoxelState.FREE))),
        "UNKNOWN_to_OCCUPIED": int(np.count_nonzero((b == VoxelState.UNKNOWN) & (a == VoxelState.OCCUPIED))),
    }

    before_sigs = {_route_signature(c) for c in before.get("candidates", [])}
    after_sigs = {_route_signature(c) for c in after.get("candidates", [])}
    if before["status"] == "GEOMETRIC_CANDIDATE" and after["status"] != "GEOMETRIC_CANDIDATE":
        verdict = "ROUTE_BLOCKED_BY_REMOVAL"
    elif before["status"] != "GEOMETRIC_CANDIDATE" and after["status"] == "GEOMETRIC_CANDIDATE":
        verdict = "ROUTE_AVAILABLE_AFTER_REMOVAL"
    elif before["status"] == "GEOMETRIC_CANDIDATE" and after["status"] == "GEOMETRIC_CANDIDATE":
        verdict = "ROUTE_STILL_AVAILABLE" if before_sigs & after_sigs else "ROUTE_CHANGED"
    else:
        verdict = "NO_ROUTE_BEFORE_OR_AFTER"
    return {
        "verdict": verdict,
        "verdict_note": "Geometric feasibility of a modelled path only. Not a structural safety or rescue-route "
                        "certification.",
        "before": _route_summary(before),
        "after": _route_summary(after),
        "occupancy_changed_voxels": int(np.count_nonzero(changed)),
        "voxel_transitions": transitions,
        "occupancy_before": before_occ.counts(),
        "occupancy_after": after_occ.counts(),
        "routes_newly_available": len(after_sigs - before_sigs),
        "routes_no_longer_available": len(before_sigs - after_sigs),
        "clearance_before_min_m": _min_finite(clear_before),
        "clearance_after_min_m": _min_finite(clear_after),
        "scene_revision_before": original_scene.revision,
        "scene_revision_after": hypothetical_scene.revision,
    }
