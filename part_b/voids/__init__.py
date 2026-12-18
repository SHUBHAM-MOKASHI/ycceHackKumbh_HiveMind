"""Module 4: 3-state occupancy, cavity and entry-opening extraction.

    from part_b.voids import analyze
    voids, grid = analyze(scene, voxel=0.1, observation="simulated_scan")
"""

from __future__ import annotations

import hashlib
from typing import List, Optional, Tuple

import numpy as np

from part_b.scenes.common import rounded
from part_b.voids.evaluate import evaluate
from part_b.voids.extract import extract
from part_b.voids.grid import VoxelGrid, build_grid
from part_b.voids.observe import observe, state_counts

VOIDS_SCHEMA_VERSION = "1.0"


def grid_sha256(grid: VoxelGrid) -> str:
    h = hashlib.sha256()
    h.update(np.asarray(grid.shape, np.int64).tobytes())
    h.update(np.round(grid.origin, 9).tobytes())
    h.update(np.float64(grid.voxel).tobytes())
    h.update(np.ascontiguousarray(grid.state).tobytes())
    return h.hexdigest()


def analyze(
    scene: dict,
    voxel: float = 0.1,
    observation: str = "simulated_scan",
    stations: Optional[List[List[float]]] = None,
    rescuer_radius_m: float = 0.30,
    min_cavity_m3: float = 0.02,
    with_truth: bool = True,
) -> Tuple[dict, VoxelGrid]:
    grid, grid_info = build_grid(scene, voxel)
    obs = observe(grid, observation, stations)
    result = extract(grid, rescuer_radius_m=rescuer_radius_m, min_cavity_m3=min_cavity_m3, keep_masks=True)
    from part_b.voids.access import annotate

    annotate(grid, result, rescuer_radius_m)       # opening depth + accessible region (M8)
    evaluation = evaluate(scene, grid, result) if with_truth else None
    voids = {
        "schema_version": VOIDS_SCHEMA_VERSION,
        "scene_id": scene["scene_id"],
        "grid": {**grid_info, "encoding": "uint8 0=UNKNOWN 1=FREE_OBSERVED 2=OCCUPIED", "sha256": grid_sha256(grid)},
        "observation": obs,
        "counts": state_counts(grid),
        "cavities": result["cavities"],
        "openings": result["openings"],
        "dropped_small_components": result["dropped_small_components"],
        "assumptions": [
            f"rescuer clearance radius {rescuer_radius_m} m (ASSUMPTION, configurable)",
            f"cavities smaller than {min_cavity_m3} m3 are dropped and counted",
            "cavity = non-solid space with solid directly above (overhead cover)",
            "voxel occupied if its centre lies inside a block",
            "opening depth_m = reachable crawl depth inside the cavity at the rescuer radius; "
            "straight_depth_m = line of sight along the inward normal; +/- one voxel",
        ],
        "evaluation": evaluation,
        "provenance": {"tag": "LIVE" if observation != "full_geometry" else "SYNTHETIC-BENCH",
                       "inputs": [{"name": "scene", "scene_id": scene["scene_id"]}]},
    }
    if grid_info["leak_risk"]:
        voids["warnings"] = [f"voxel {voxel} m exceeds half the thinnest block ({grid_info['thinnest_block_m']} m): free space may leak through thin blocks"]
    return rounded(voids), grid
