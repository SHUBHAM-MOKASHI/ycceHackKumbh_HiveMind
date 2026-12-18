"""Deterministic, explicitly synthetic engineering benchmarks.

Each benchmark builds its scene from explicit geometry. Its expected outcome follows from that
geometry, not from the code under test. A route benchmark is cross-checked by an independent
connected-component labelling of the traversable voxels, which uses a different algorithm from A*.
A benchmark whose engine is missing reports NOT_COMPUTABLE rather than a pass.

Every benchmark is labelled SYNTHETIC. None is validation against the real world.
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage

from . import analysis_modes, physics, removal, scene_adapter
from .cavities import clearance_field
from .contracts import VoxelState
from .occupancy import build_occupancy
from .route_planner import plan_routes

BOUNDS_MIN = (0.0, 0.0, 0.0)
BOUNDS_MAX = (6.0, 4.0, 3.0)
RESOLUTION = 0.1
START = (0.5, 0.5, 1.0)
TARGET = (5.5, 3.5, 1.0)


def _box(oid, otype, center, dims, *, fixed=True, mass=None, friction=0.6, supports=("ground",)):
    return {
        "id": oid,
        "type": otype,
        "position": list(center),
        "rotation": [0.0, 0.0, 0.0, 1.0],
        "dimensions": list(dims),
        "provenance": "SYNTHETIC_BENCHMARK",
        "verification_status": "UNVERIFIED",
        "material": "benchmark material",
        "density_kg_m3": None,
        "mass_kg": mass,
        "friction": friction,
        "fixed": fixed,
        "support_conditions": list(supports),
        "source_images": [],
        "notes": "synthetic benchmark geometry",
    }


def _contract(scene_id, objects, regions=(), extra=None):
    payload = {
        "contract": "SUBSURFACE.structural_scene",
        "contract_version": "1.0",
        "scene_id": scene_id,
        "scene_revision": 0,
        "scale": {"status": "OPERATOR_ESTIMATED", "reason": "synthetic benchmark; metres by construction"},
        "source_cloud_sha256": None,
        "analysis_mode": "SYNTHETIC_BENCHMARK",
        "units": "m",
        "regions": list(regions),
        "evidence": [],
        "objects": list(objects),
        "scientific_results": "NOT_COMPUTED",
        "limitations": ["Synthetic benchmark; not validation against a real structure."],
    }
    if extra:
        payload.update(extra)
    return payload


def _wall_with_gap(gap_width: float | None):
    """Full-height wall across x at y = 2.0. gap_width None means no gap (fully blocked)."""
    if gap_width is None:
        return [_box("WALL-FULL", "wall", (3.0, 2.0, 1.5), (6.0, 0.2, 3.0))]
    left_end = 3.0 - gap_width / 2
    right_start = 3.0 + gap_width / 2
    return [
        _box("WALL-L", "wall", (left_end / 2, 2.0, 1.5), (left_end, 0.2, 3.0)),
        _box("WALL-R", "wall", ((right_start + 6.0) / 2, 2.0, 1.5), (6.0 - right_start, 0.2, 3.0)),
    ]


def _route_scene(scene_id, gap_width, extra_regions=()):
    return _contract(scene_id, _wall_with_gap(gap_width), regions=extra_regions)


def _load(contract):
    return scene_adapter.from_contract(contract)


def _reachable_6conn(occ, traversable, start, target) -> bool:
    """Independent check: start and target lie in the same 6-connected traversable component."""
    labels, _ = ndimage.label(traversable, structure=ndimage.generate_binary_structure(3, 1))
    s = occ.grid.world_to_index(start)
    t = occ.grid.world_to_index(target)
    if s is None or t is None:
        return False
    ls, lt = labels[s], labels[t]
    return bool(ls != 0 and ls == lt)


def _route_benchmark(bid, title, contract, required_radius, expect_route, label_expectation):
    scene = _load(contract)
    occ = build_occupancy(
        scene, bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX, resolution=RESOLUTION,
        default_state=VoxelState.FREE,
    )
    clear = clearance_field(occ)
    traversable = (occ.states == VoxelState.FREE) & (clear >= required_radius - 1e-12) if required_radius > 0 \
        else occ.states == VoxelState.FREE
    plan = plan_routes(occ, START, TARGET, required_radius_m=required_radius, scene_revision=scene.revision)
    observed_route = plan["status"] == "GEOMETRIC_CANDIDATE"
    independent = _reachable_6conn(occ, traversable, START, TARGET)
    return {
        "benchmark_id": bid,
        "title": title,
        "label": "SYNTHETIC",
        "expected": label_expectation,
        "observed": {
            "route_status": plan["status"],
            "route_found": observed_route,
            "independent_connectivity": independent,
            "required_radius_m": required_radius,
            "min_clearance_m": plan["candidates"][0]["min_clearance_m"] if plan["candidates"] else None,
            "route_length_m": plan["candidates"][0]["length_m"] if plan["candidates"] else None,
            "candidate_count": len(plan["candidates"]),
        },
        "agrees": bool(observed_route == expect_route and independent == expect_route),
        "limitations": ["Synthetic geometry; benchmarks check the software, not a real site."],
    }


def _physics_benchmark(bid, title, contract, block_id, expectation, check):
    """Runs the real removal workflow. `check` decides agreement from the observed result.
    agrees is None whenever the engine or inputs are unavailable, so a missing engine is never a pass."""
    scene = _load(contract)
    result = removal.simulate_removal(scene, block_id, physics.PhysicsConfig())
    if result["status"] != "OK":
        agrees = None
    else:
        agrees = bool(check(result))
    return {
        "benchmark_id": bid,
        "title": title,
        "label": "SYNTHETIC",
        "expected": expectation,
        "observed": {
            "status": result["status"],
            "classification": result["classification"],
            "reason": result.get("reason"),
            "max_displacement_cm": result.get("max_displacement_cm"),
            "affected_object_ids": result.get("affected_object_ids"),
            "initially_unstable": result.get("initially_unstable"),
            "engine": result.get("engine_version"),
        },
        "agrees": agrees,
        "limitations": result["limitations"],
    }


def _support_scene(removable_mass=500.0):
    """Slab resting on two columns on the ground. Removing one column should move the slab."""
    objs = [
        _box("COL-A", "column", (1.0, 2.0, 1.0), (0.4, 0.4, 2.0), fixed=False, mass=800.0, supports=("ground",)),
        _box("COL-B", "column", (5.0, 2.0, 1.0), (0.4, 0.4, 2.0), fixed=False, mass=800.0, supports=("ground",)),
        _box("SLAB", "slab", (3.0, 2.0, 2.1), (4.4, 1.6, 0.2), fixed=False, mass=2400.0, supports=("COL-A", "COL-B")),
    ]
    return _contract("SYNTH-SUPPORT", objs)


def _unknown_region_scene():
    return _route_scene(
        "SYNTH-UNKNOWN",
        gap_width=1.0,
        extra_regions=[{
            "id": "UNK-GAP", "kind": "unknown",
            "min": [2.5, 1.5, 0.0], "max": [3.5, 2.5, 3.0], "provenance": "SYNTHETIC_BENCHMARK",
        }],
    )


def _repeatability_benchmark() -> dict:
    """Two independent removal runs of the critical scene must agree to 1e-9 m. Repeatability is required for
    any numerical result that is reported."""
    from .rapier import provider as rapier_provider
    from .rapier import fixtures as physics_fixtures

    if not rapier_provider.engine_status()["available"]:
        return {"benchmark_id": "B12", "title": "Repeatability of the critical removal", "label": "SYNTHETIC",
                "expected": "Identical displacements across runs.", "observed": {"status": "NOT_COMPUTABLE"},
                "agrees": None, "limitations": []}
    contract, rid = physics_fixtures.critical_pier()
    a = removal.simulate_removal(_load(contract), rid, physics.PhysicsConfig())
    b = removal.simulate_removal(_load(contract), rid, physics.PhysicsConfig())
    diffs = {k: abs(a["per_object_displacement_m"][k] - b["per_object_displacement_m"][k])
             for k in a["per_object_displacement_m"]}
    worst = max(diffs.values()) if diffs else 0.0
    return {
        "benchmark_id": "B12", "title": "Repeatability of the critical removal", "label": "SYNTHETIC",
        "expected": "Two runs agree to 1e-9 m per object.",
        "observed": {"max_difference_m": worst, "runs_compared": 2},
        "agrees": bool(worst <= 1e-9 and a["classification"] == b["classification"]),
        "limitations": ["Repeatability is within one Rapier build and host; cross-host agreement is not measured."],
    }


def _relative_photo_scene():
    """A photograph-derived scene in relative mode. It must not reach any metric engine."""
    objs = [{
        "id": "AI-SLAB-1",
        "type": "slab",
        "position": [0.0, 1.0, 0.5],
        "rotation": [0.0, 0.0, 0.0, 1.0],
        "dimensions": [2.0, 1.5, 0.2],
        "provenance": "AI_ESTIMATED",
        "verification_status": "UNVERIFIED",
        "material": None, "density_kg_m3": None, "mass_kg": None,
        "support_conditions": [], "source_images": [], "notes": "",
    }]
    return {
        "contract": "SUBSURFACE.structural_scene", "contract_version": "1.0",
        "scene_id": "photo-scene-001", "scene_revision": 3,
        "scale": {"status": "RELATIVE_ONLY"}, "source_cloud_sha256": None,
        "analysis_mode": "RELATIVE_VISUAL_RECONSTRUCTION", "units": "relative",
        "regions": [], "evidence": [], "objects": objs,
    }


def run_all() -> list[dict]:
    from .rapier import fixtures as physics_fixtures
    from .rapier import provider as rapier_provider

    results = []
    stable = physics_fixtures.stable_structure()
    stable_sim = None
    if rapier_provider.engine_status()["available"]:
        stable_sim = rapier_provider.simulate(scene_adapter.from_contract(stable), remove_id=None,
                                              config=physics.PhysicsConfig())
    results.append({
        "benchmark_id": "B1", "title": "Stable supported structure (slab on two piers)", "label": "SYNTHETIC",
        "expected": "Settles without movement; not initially unstable.",
        "observed": {"initial_settle_max_m": stable_sim["initial_settle_max_m"] if stable_sim else None,
                     "initially_unstable": stable_sim["initially_unstable"] if stable_sim else None},
        "agrees": None if stable_sim is None else bool(not stable_sim["initially_unstable"]),
        "limitations": ["Rigid-body result only."],
    })
    crit_contract, crit_id = physics_fixtures.critical_pier()
    results.append(_physics_benchmark(
        "B2", "Critical pier removal", crit_contract, crit_id,
        "POTENTIALLY_CRITICAL: the slab moves more than 5 cm.",
        lambda r: r["classification"] == "POTENTIALLY_CRITICAL" and r["max_displacement_cm"] > 5.0,
    ))
    chair_contract, chair_id = physics_fixtures.non_supporting_block()
    results.append(_physics_benchmark(
        "B3", "Non-supporting block removal", chair_contract, chair_id,
        "No other object moves more than 5 cm; not classified POTENTIALLY_CRITICAL.",
        lambda r: r["classification"] != "POTENTIALLY_CRITICAL" and r["max_displacement_cm"] < 5.0,
    ))
    results.append(_physics_benchmark(
        "B11", "Initially unstable structure (floater above slab)", physics_fixtures.initially_unstable(), "FLOATER",
        "INITIALLY_UNSTABLE: the floater falls during settling.",
        lambda r: r["classification"] == "INITIALLY_UNSTABLE",
    ))
    results.append(_repeatability_benchmark())
    results.append(_route_benchmark(
        "B4", "Connected passage (1.0 m gap, 0.3 m envelope)", _route_scene("SYNTH-PASS", 1.0),
        0.3, True, "Route exists and is connected.",
    ))
    results.append(_route_benchmark(
        "B5", "Disconnected passage (no gap)", _route_scene("SYNTH-BLOCK", None),
        0.0, False, "No route exists.",
    ))
    results.append(_route_benchmark(
        "B6", "Passage below required clearance (0.6 m gap, 0.4 m envelope)", _route_scene("SYNTH-NARROW", 0.6),
        0.4, False, "No route: clearance at the gap centre is about 0.3 m.",
    ))
    results.append(_route_benchmark(
        "B6b", "Same narrow gap, smaller envelope (0.2 m)", _route_scene("SYNTH-NARROW2", 0.6),
        0.2, True, "Route exists when the envelope fits the gap.",
    ))
    results.append(_route_benchmark(
        "B7", "Unknown region blocking the gap", _unknown_region_scene(),
        0.0, False, "No route: unknown voxels are never traversable.",
    ))
    results.append({
        "benchmark_id": "B8", "title": "Entry versus return load difference", "label": "SYNTHETIC",
        "expected": "Entry and return mass differ by the victim and stretcher.",
        "observed": {"status": "NOT_COMPUTABLE", "reason": "Load-position analysis is not implemented in this build."},
        "agrees": None, "limitations": [],
    })
    results.append({
        "benchmark_id": "B9", "title": "Hypothetical support changes modelled response", "label": "SYNTHETIC",
        "expected": "Modelled response changes after a support is added.",
        "observed": {"status": "NOT_COMPUTABLE", "reason": "Shoring evaluation is not implemented in this build."},
        "agrees": None, "limitations": [],
    })
    # B10: relative photo reconstruction must be blocked from metric engines.
    rel = scene_adapter.from_contract(_relative_photo_scene(), require_valid_mode=False)
    blocked = False
    reason = None
    try:
        analysis_modes.gate(rel.analysis_mode, "physics")
    except Exception as exc:  # ScientificError
        blocked = True
        reason = getattr(exc, "message", str(exc))
    unsafe_default_blocked = False
    try:
        build_occupancy(rel, bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX, resolution=RESOLUTION,
                        default_state=VoxelState.FREE)
    except Exception:
        unsafe_default_blocked = True
    results.append({
        "benchmark_id": "B10", "title": "Relative photo reconstruction blocked from metric physics",
        "label": "SYNTHETIC",
        "expected": "Physics gate refuses; free-space default refused; routing refused.",
        "observed": {"physics_gate_blocked": blocked, "reason": reason,
                     "free_default_refused": unsafe_default_blocked},
        "agrees": bool(blocked and unsafe_default_blocked),
        "limitations": ["Gate check only."],
    })
    return results
