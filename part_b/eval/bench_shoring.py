"""Structural assessment (200 kg rescuer) and shoring benchmark (EVAL_REPORT.md sections D, E).
Needs the physics env on PATH. Writes <dir>/bench_shoring.json.

    python -m part_b.eval.bench_shoring <dir with sweep/*/scene_settled.json>
"""
import glob, json, sys, time
from part_b.physics.client import run_job
from part_b.capacity.assess import assess, LoadCase, Material
from part_b.capacity.shoring import recommend
S = sys.argv[1]; G = 9.81
files = sorted(glob.glob(f"{S}/sweep/v_shape*/scene_settled.json"))[:4] + sorted(glob.glob(f"{S}/sweep/a_frame*/scene_settled.json"))[:4]
rows = []
for f in files:
    s = json.load(open(f)); t0 = time.time()
    ks = run_job({"op": "keystones", "scene": s, "include_fixed": True}, timeout_s=600)
    dyn = [b for b in s["blocks"] if not b["fixed"]]
    bid = max([b for b in dyn if b.get("role") == "slab"] or dyn, key=lambda b: b["mass"])["id"]
    lc = LoadCase(bid, mass_kg=1962.0 / G)
    a = assess(s, lc, mu=0.7, material=Material(), keystones=ks)
    t1 = time.time()
    sh = recommend(s, lc, keystones=ks, mu=0.7, material=Material(), run_job=run_job)
    rows.append({"scene": s["scene_id"], "loaded_block": bid, "keystones_s": None, "assess": {k: a.get(k) for k in ("lp_status", "lambda_max", "lambda_capped", "target_status", "target_reason", "fos_modes")},
                 "shoring": {k: sh.get(k) for k in ("status", "props", "removal_check", "max_displacement_cm_before", "max_displacement_cm", "simulation_checks", "cross_block_checks", "configurations_considered", "conditional_status")},
                 "n_keystones": sum(1 for b in ks["blocks"] if b["label"] == "KEYSTONE"), "n_blocks": len(ks["blocks"]),
                 "t_assess_s": t1 - t0, "t_shoring_s": time.time() - t1})
    print(s["scene_id"], rows[-1]["n_keystones"], a.get("target_status"), sh.get("max_displacement_cm_before"), sh.get("max_displacement_cm"), round(time.time() - t0), flush=True)
json.dump(rows, open(f"{S}/bench_shoring.json", "w"), indent=1, default=float)
