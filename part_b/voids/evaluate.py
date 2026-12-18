"""Compare extracted cavities/openings with a generator's analytic truth (SYNTHETIC-BENCH).

Only meaningful when the truth still describes the geometry: a settled scene whose
``truth.valid_after_settle`` is false is refused, not scored.

Known definition difference: the generator's analytic prism stops where its supporting wall
ends (``y_range``). When a slab is offset in y it overhangs past the wall end; the space under
that overhang is covered and empty, so the extractor counts it as cavity and the volume comes
out larger than the analytic one. This is reported, not hidden: ``surplus_outside_truth_y_m3``.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np

from part_b.scenes.v_shape import _in_polygon
from part_b.voids.grid import VoxelGrid


def truth_mask(grid: VoxelGrid, cavity: dict) -> np.ndarray:
    """Voxels whose centre lies in the analytic prism and not in any block (debris removed)."""
    centers = grid.all_centers()
    y_lo, y_hi = cavity["y_range"]
    in_y = (centers[..., 1] >= y_lo) & (centers[..., 1] <= y_hi)
    flat = centers.reshape(-1, 3)
    in_sec = _in_polygon(flat[:, [0, 2]], np.array(cavity["section_xz"])).reshape(grid.shape)
    return in_y & in_sec & ~grid.occupied


def evaluate(scene: dict, grid: VoxelGrid, result: dict) -> dict:
    truth = scene.get("truth") or {}
    if not truth.get("cavities"):
        return {"status": "NOT_COMPUTABLE", "reason": "scene has no analytic cavity truth"}
    if truth.get("valid_after_settle") is False:
        return {"status": "NOT_COMPUTABLE", "reason": "analytic truth invalid after settling (blocks moved)"}
    masks: Dict[str, np.ndarray] = result["_masks"]
    v3 = grid.voxel ** 3
    rows: List[dict] = []
    for cav in truth["cavities"]:
        t = truth_mask(grid, cav)
        best, best_iou, best_inter = None, 0.0, 0
        for cid, m in masks.items():
            inter = int((t & m).sum())
            if inter == 0:
                continue
            iou = inter / int((t | m).sum())
            if iou > best_iou:
                best, best_iou, best_inter = cid, iou, inter
        extracted = next((c for c in result["cavities"] if c["id"] == best), None)
        surplus_outside = None
        if best is not None:
            y = grid.all_centers()[..., 1]
            outside = (y < cav["y_range"][0]) | (y > cav["y_range"][1])
            surplus_outside = float((masks[best] & ~t & outside).sum() * v3)
        truth_free = cav.get("free_volume_m3", cav["volume_m3"])
        rows.append({
            "truth_cavity": cav["id"],
            "matched": best,
            "iou": best_iou,
            "truth_free_volume_m3": truth_free,
            "truth_voxelised_m3": float(t.sum() * v3),
            "extracted_volume_m3": None if extracted is None else extracted["volume_m3"],
            "volume_error_rel": None if extracted is None else (extracted["volume_m3"] - truth_free) / truth_free,
            "surplus_outside_truth_y_m3": surplus_outside,
            "truth_inscribed_radius_m": cav.get("section_inscribed_radius_m"),
            "extracted_inscribed_radius_m": None if extracted is None else extracted["max_inscribed_radius_optimistic_m"],
        })
    opening_rows = []
    for op in truth.get("openings", []):
        cav = next(c for c in truth["cavities"] if c["id"] == op["cavity"])
        if op["plane"] == "y":
            sec = np.array(op["section_xz"])
            center = np.array([sec[:, 0].mean(), op["position"], sec[:, 1].mean()])
        else:
            center = np.array([op["position"], np.mean(cav["y_range"]), op["height_m"] / 2.0])
        dists = [(np.linalg.norm(np.array(o["centroid"]) - center), o["id"]) for o in result["openings"]]
        d, oid = min(dists) if dists else (None, None)
        opening_rows.append({"truth_opening": op["id"], "nearest_extracted": oid,
                             "centroid_distance_m": None if d is None else float(d)})
    return {
        "status": "OK",
        "tag": "SYNTHETIC-BENCH",
        "voxel_m": grid.voxel,
        "cavities": rows,
        "openings": opening_rows,
        "extracted_cavities": len(result["cavities"]),
        "extracted_openings": len(result["openings"]),
    }
