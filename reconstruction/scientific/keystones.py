"""Keystone sweep: one actual removal simulation per modelled object, ranked by simulated displacement.

The ranking uses the simulated maximum displacement of other objects only. It never uses colour, size, type
or position. Objects that cannot be simulated stay in the output as NOT_COMPUTABLE with the reason.
"""

from __future__ import annotations

from . import removal
from .physics import PhysicsConfig

MAX_SWEEP = 12


def sweep(scene, config: PhysicsConfig | None = None, max_objects: int = MAX_SWEEP) -> dict:
    config = config or PhysicsConfig()
    candidates = [oid for oid in sorted(scene.objects) if not scene.objects[oid].fixed]
    truncated = len(candidates) > max_objects
    rows = []
    for oid in candidates[:max_objects]:
        r = removal.simulate_removal(scene, oid, config)
        rows.append({
            "object_id": oid,
            "status": r["status"],
            "classification": r["classification"],
            "max_displacement_m": r.get("max_displacement_m"),
            "max_displacement_cm": r.get("max_displacement_cm"),
            "affected_object_ids": r.get("affected_object_ids", []),
            "block_modelled_supports": r.get("block_modelled_supports", []),
            "initially_unstable": r.get("classification") == "INITIALLY_UNSTABLE",
            "reason": r.get("reason"),
        })
    computed = [r for r in rows if r["max_displacement_m"] is not None]
    ranked = sorted(computed, key=lambda r: (-r["max_displacement_m"], r["object_id"]))
    for i, r in enumerate(ranked, start=1):
        r["rank_by_simulated_displacement"] = i
    return {
        "scene_id": scene.scene_id,
        "scene_revision": scene.revision,
        "analysis_mode": scene.analysis_mode,
        "candidates_total": len(candidates),
        "evaluated": len(rows),
        "truncated": truncated,
        "max_objects": max_objects,
        "rows": rows,
        "ranking_basis": "simulated maximum displacement of other objects, descending",
        "limitations": [
            "Each row is a single-object removal from the settled state under the modelled rigid-body assumptions.",
            "Classifications are modelled consequences, not safety judgements.",
        ],
    }
