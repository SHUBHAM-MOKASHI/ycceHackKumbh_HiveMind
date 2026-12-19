"""Void-extraction truth check, accessibility and routing benchmark (EVAL_REPORT.md sections B, F).

    python -m part_b.eval.bench_voids_routes <dir with sweep/*/scene_settled.json>

Writes <dir>/bench_m14.json.
"""
import glob, json, sys, time
import numpy as np
from part_b.scenes import registry
from part_b.voids import analyze
from part_b.routing.astar import plan
from server.routes.partb import _add_approach_points

S = sys.argv[1]
out = {"voids_truth": [], "access": [], "routes": [], "timing": {}}

# A. void extraction against analytic truth: unsettled generator output (truth valid before settling)
t0 = time.time()
for kind in ("v_shape", "a_frame"):
    for seed in range(20):
        sc = registry.generate(kind, {}, seed)
        v, _ = analyze(sc, voxel=0.1, observation="full_geometry", with_truth=True)
        ev = v["evaluation"]
        out["voids_truth"].append({"scene": sc["scene_id"], "type": kind, "status": ev["status"],
                                   "cavities": ev.get("cavities", []), "openings": ev.get("openings", []),
                                   "extracted_cavities": ev.get("extracted_cavities")})
out["timing"]["voids_truth_s"] = time.time() - t0

# B/C. accessibility + routing on settled scenes, simulated scan (what the API uses)
t0 = time.time()
for f in sorted(glob.glob(f"{S}/sweep/*/scene_settled.json")):
    sc = json.load(open(f))
    tv = time.time(); v, grid = analyze(sc, voxel=0.1, observation="simulated_scan"); tv = time.time() - tv
    _add_approach_points(v)
    risk = {k: "RED" for k in ((sc.get("truth") or {}).get("keystones") or []) if isinstance(k, str)}
    for c in v["cavities"]:
        out["access"].append({"scene": sc["scene_id"], "cavity": c["id"], "volume_m3": c["volume_m3"],
                              "accessible_fraction": c["accessible_fraction"], "access_status": c["access_status"],
                              "observation_status": c["observation_status"]})
        target = [c["centroid"][0], c["centroid"][1], c["bbox"][0][2] + 0.5]
        for o in v["openings"]:
            if o["cavity"] != c["id"]:
                continue
            tr = time.time()
            r = plan(sc, grid, o["approach_point"], target, block_risk=risk, alternatives=False)
            out["routes"].append({"scene": sc["scene_id"], "opening": o["id"], "opening_status": o["status"],
                                  "enterable": o["enterable"], "crawl_depth_m": o["reachable_depth_m"],
                                  "status": r["status"], "reason": r.get("reason"), "length_m": r.get("length_m"),
                                  "min_clearance_m": r.get("min_clearance_m"), "collisions": r.get("collisions"),
                                  "unknown_exposure": r.get("unknown_exposure"), "t_s": time.time() - tr, "voids_t_s": tv})
out["timing"]["sweep_s"] = time.time() - t0
json.dump(out, open(f"{S}/bench_m14.json", "w"), indent=1, default=float)
print("done", out["timing"])
