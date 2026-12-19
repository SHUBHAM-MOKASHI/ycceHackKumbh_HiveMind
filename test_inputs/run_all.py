"""Runs every test input in this folder against a running SUB-SURFACE backend and records the results.

    D:/venvs/subsurface/Scripts/python.exe run_all.py [http://127.0.0.1:8765]

Writes results.json next to this file. Expected outcomes are in README.md.
"""
import json
import sys
import time
from pathlib import Path

import httpx

HERE = Path(__file__).parent
API = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765").rstrip("/") + "/api"
c = httpx.Client(timeout=600)
results = []


def rec(case, inp, res, summary):
    results.append({"case": case, "input": inp, "http": res.status_code, "summary": summary})
    print(f"{case:<34} HTTP {res.status_code}  {summary}")


def body(res):
    try:
        return res.json()
    except Exception:
        return {}


# ---- 1. Photos: defect CNN ----
for p in sorted((HERE / "photos").glob("*.jpg")):
    r = c.post(f"{API}/defects", files={"image": (p.name, p.read_bytes(), "image/jpeg")})
    b = body(r)
    rec(f"photo/{p.stem}", p.name, r, f"{b.get('prediction_status')} labels={b.get('predicted_labels')} "
        f"uncertain={[k for k, v in (b.get('class_decisions') or {}).items() if v == 'UNCERTAIN']}")

# ---- 2. Scene generation + full Part B chain ----
scenes = {}
for kind in ("v_shape", "a_frame"):
    t0 = time.time()
    r = c.post(f"{API}/scenes/generate", json={"type": kind, "seed": 42})
    b = body(r)
    sid = b.get("scene_id")
    scenes[kind] = sid
    rec(f"generate/{kind}_seed42", {"type": kind, "seed": 42}, r, f"{sid} blocks={len(b.get('blocks', []))} settle={b.get('settle', {}).get('status')}")
    r = c.post(f"{API}/scenes/{sid}/keystones")
    b = body(r)
    rec(f"keystones/{kind}", sid, r, f"counts={b.get('counts')} RED={[x['removed_block_id'] for x in b.get('blocks', []) if x['label'] == 'KEYSTONE']}")
    r = c.post(f"{API}/scenes/{sid}/extract-voids", json={})
    v = body(r)
    rec(f"voids/{kind}", sid, r, f"cavities={len(v.get('cavities', []))} openings={len(v.get('openings', []))} "
        f"passable={[o['id'] for o in v.get('openings', []) if o['status'] == 'PASSABLE' and o.get('enterable')]}")
    ops = [o for o in v.get("openings", []) if o["status"] == "PASSABLE" and o.get("enterable")]
    o = max(ops, key=lambda x: x.get("reachable_depth_m") or 0)
    cav = next(x for x in v["cavities"] if x["id"] == o["cavity"])
    tgt = [round(cav["centroid"][0], 2), round(cav["centroid"][1], 2), round(cav["bbox"][0][2] + 0.5, 2)]
    inp = {"scene_id": sid, "entry": o["approach_point"], "target": tgt, "target_source": "SYNTHETIC"}
    r = c.post(f"{API}/route", json=inp)
    b = body(r)
    rec(f"route/{kind}_valid", inp, r, f"{b.get('label')} {b.get('status')} len={b.get('length_m')} clear={b.get('min_clearance_m')} collisions={b.get('collisions')}")
    blocks = c.get(f"{API}/scenes/{sid}").json()["blocks"]
    wall = next(x for x in blocks if x["fixed"])
    inp = {"scene_id": sid, "entry": o["approach_point"], "target": wall["pos"], "target_source": "SYNTHETIC"}
    r = c.post(f"{API}/route", json=inp)
    b = body(r)
    rec(f"route/{kind}_target_inside_block", inp, r, f"{b.get('status')} {b.get('reason')}")
    r = c.post(f"{API}/structural", json={"scene_id": sid, "rescuer_load_n": 1962})
    b = body(r)
    rec(f"structural/{kind}_200kg_no_material", {"rescuer_load_n": 1962}, r, f"target={b.get('target_status')} lambda={b.get('lambda_max')}")
    mat = {"sigma_c_pa": 20e6, "source": "operator test value (not measured)", "status": "SOURCED"}
    r = c.post(f"{API}/structural", json={"scene_id": sid, "rescuer_load_n": 1962, "material": mat})
    b = body(r)
    rec(f"structural/{kind}_200kg_sigma20MPa", {"rescuer_load_n": 1962, "material": mat}, r,
        f"target={b.get('target_status')} modes={[(m.get('mode', '')[:18], m.get('status'), m.get('fos')) for m in b.get('fos_modes', [])]}")
    r = c.post(f"{API}/shoring", json={"scene_id": sid, "rescuer_load_n": 1962})
    b = body(r)
    rec(f"shoring/{kind}", sid, r, "; ".join(f"{x['removed_block_id']}: {x['without_props_m']:.2f} m -> {x['with_props_m']:.3f} m {x['label_with']}"
                                            for x in b.get("removal_check", [])))

# ---- 3. Single block removal ----
sid = scenes["v_shape"]
for blk in ("wall_left", "slab_left", "no_such_block"):
    r = c.post(f"{API}/remove", json={"scene_id": sid, "block_id": blk})
    b = body(r)
    rec(f"remove/{blk}", blk, r, f"{b.get('label')} max_disp={b.get('max_displacement_m')} {b.get('reason', '') if r.status_code != 200 else ''}")

# ---- 4. Scene import ----
opts = {"01_table_with_block.obj": {"fixed_ids": "block_001,block_002"},
        "02_lean_to_blocks.json": {},
        "03_wall_and_slab.stl": {"fix_ground_contact": "true"},
        "04_two_boxes_cloud.xyz": {"fix_ground_contact": "true"}}
for p in sorted((HERE / "scene_import").iterdir()):
    r = c.post(f"{API}/scenes/import", files={"file": (p.name, p.read_bytes())}, data=opts.get(p.name, {}))
    b = body(r)
    if r.status_code == 200:
        sid = b["scene_id"]
        k = body(c.post(f"{API}/scenes/{sid}/keystones"))
        rec(f"import/{p.name}", p.name, r, f"{sid} blocks={len(b['blocks'])} dropped={len(b['import'].get('dropped', []))} "
            f"warnings={len(b['import'].get('warnings', []))} keystones={k.get('counts')}")
    else:
        rec(f"import/{p.name}", p.name, r, str(b.get("reason") or b.get("detail"))[:120])

# ---- 5. Part A detection ----
for d in sorted((HERE / "part_a").iterdir()):
    meta = json.loads((d / "README.json").read_text())
    files = [("waveforms", (f.name, f.read_bytes(), "audio/wav")) for f in sorted(d.glob("ch*.wav"))]
    files.insert(0, ("positions", ("positions.json", (d / "positions.json").read_bytes(), "application/json")))
    r = c.post(f"{API}/detect", files=files, data={"bounds": json.dumps(meta["bounds"])})
    b = body(r)
    est = (b.get("estimate") or {}).get("pos")
    err = None
    if est and meta.get("true_source_m"):
        err = round(sum((a - t) ** 2 for a, t in zip(est, meta["true_source_m"])) ** 0.5, 3)
    rec(f"detect/{d.name}", d.name, r, f"{b.get('decision')} est={est} error_m={err} reason={str(b.get('reason'))[:80]}")
files = [("waveforms", (f.name, f.read_bytes(), "audio/wav")) for f in sorted((HERE / "part_a/01_tapping_source").glob("ch*.wav"))[:3]]
files.insert(0, ("positions", ("positions.json", (HERE / "part_a/01_tapping_source/positions.json").read_bytes(), "application/json")))
r = c.post(f"{API}/detect", files=files)
rec("detect/bad_only_3_channels", "3 wav + 6 positions", r, str(body(r).get("reason"))[:120])

(HERE / "results.json").write_text(json.dumps(results, indent=1, default=str))
print(f"\n{len(results)} cases written to results.json")
