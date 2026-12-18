"""python -m part_b.voids --scene <scene.json> [--voxel 0.1] [--observation simulated_scan|full_geometry]"""

from __future__ import annotations

import argparse
import json
import os
from typing import List, Optional

import numpy as np

from part_b.scenes.common import canonical_json
from part_b.voids import analyze


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m part_b.voids")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--voxel", type=float, default=0.1)
    parser.add_argument("--observation", default="simulated_scan", choices=["simulated_scan", "full_geometry"])
    parser.add_argument("--rescuer-radius", type=float, default=0.30)
    parser.add_argument("--out", default=None, help="folder; default: next to the scene")
    args = parser.parse_args(argv)
    with open(args.scene, encoding="utf-8") as handle:
        scene = json.load(handle)
    voids, grid = analyze(scene, voxel=args.voxel, observation=args.observation, rescuer_radius_m=args.rescuer_radius)
    out = args.out or os.path.dirname(os.path.abspath(args.scene))
    os.makedirs(out, exist_ok=True)
    stem = f"voids_{args.observation}_{args.voxel:g}"
    np.savez_compressed(os.path.join(out, stem + "_grid.npz"), state=grid.state, origin=grid.origin, voxel=grid.voxel)
    voids["grid"]["file"] = stem + "_grid.npz"
    with open(os.path.join(out, stem + ".json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(voids))
    summary = {
        "scene_id": voids["scene_id"],
        "counts": voids["counts"],
        "cavities": [{k: c[k] for k in ("id", "volume_m3", "unknown_fraction", "max_inscribed_radius_conservative_m",
                                           "enclosure", "status")} for c in voids["cavities"]],
        "openings": [{k: o[k] for k in ("id", "width_m", "height_m", "max_inscribed_radius_conservative_m",
                                           "unknown_fraction", "status")} for o in voids["openings"]],
        "evaluation": voids["evaluation"],
        "out": os.path.join(out, stem + ".json"),
    }
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
