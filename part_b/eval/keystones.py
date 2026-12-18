"""Keystone predictor evaluation: equilibrium-LP prediction vs PyBullet removal reference.

For every settled scene and every block (fixed walls included):
* reference  = single-block removal test in PyBullet (part_b.physics.removal): KEYSTONE if the
               rest moves > 5 cm net, SAFE_UNDER_TEST if not, INCONCLUSIVE if the control run drifts;
* prediction = rigid equilibrium LP with that block removed (part_b.capacity.lp): KEYSTONE if no
               compression-only, friction-limited force set holds the remaining dynamic blocks.

The reference is itself a simulation, not physical ground truth: the numbers measure agreement
between two models of the same synthetic scenes. INCONCLUSIVE reference rows are excluded from
the confusion matrix and counted separately. Scenes whose dead load is LP-inadmissible before any
removal are excluded from prediction (reported).

    python -m part_b.eval.keystones <scenes_dir> <out.json> [--md out.md]
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import time
from collections import defaultdict
from typing import Dict, List, Optional

from part_b.capacity.lp import solve


def lp_predict(scene: dict, block_ids: List[str], mu: float = 0.7) -> dict:
    base = solve(scene, mu=mu, maximize=False)
    if base.status != "ADMISSIBLE":
        return {"baseline": base.status, "predictions": {}}
    preds = {}
    for b in block_ids:
        r = solve(scene, removed=[b], mu=mu, maximize=False)
        preds[b] = "KEYSTONE" if r.status == "DEAD_LOAD_INADMISSIBLE" else ("SAFE" if r.status == "ADMISSIBLE" else "ERROR")
    return {"baseline": base.status, "predictions": preds}


def metrics(tp: int, fp: int, fn: int, tn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if (p == 0 or r == 0) else None)
    n = tp + fp + fn + tn
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "n": n, "precision": p, "recall": r, "f1": f1,
            "accuracy": (tp + tn) / n if n else None}


def evaluate(scenes: List[dict], run_job, mu: float = 0.7) -> dict:
    rows, per_scene, excluded = [], [], []
    for s in scenes:
        t0 = time.time()
        ref = run_job({"op": "keystones", "scene": s, "include_fixed": True}, timeout_s=900)
        ids = [r["removed_block_id"] for r in ref["blocks"]]
        pred = lp_predict(s, ids, mu)
        if pred["baseline"] != "ADMISSIBLE":
            excluded.append({"scene_id": s["scene_id"], "reason": f"LP baseline {pred['baseline']}"})
            continue
        sc = {"scene_id": s["scene_id"], "collapse_type": s.get("collapse_type"), "seconds": round(time.time() - t0, 1),
              "blocks": []}
        for r in ref["blocks"]:
            b = r["removed_block_id"]
            row = {"scene_id": s["scene_id"], "collapse_type": s.get("collapse_type"), "block_id": b,
                   "reference": r["label"], "reference_displacement_m": r.get("max_displacement_m"),
                   "prediction": pred["predictions"].get(b)}
            rows.append(row)
            sc["blocks"].append({k: row[k] for k in ("block_id", "reference", "reference_displacement_m", "prediction")})
        per_scene.append(sc)

    def confusion(sel):
        c = defaultdict(int)
        for r in sel:
            if r["reference"] == "INCONCLUSIVE" or r["prediction"] not in ("KEYSTONE", "SAFE"):
                continue
            k = r["reference"] == "KEYSTONE"
            pk = r["prediction"] == "KEYSTONE"
            c["tp" if k and pk else "fn" if k else "fp" if pk else "tn"] += 1
        return metrics(c["tp"], c["fp"], c["fn"], c["tn"])

    by_type = {t: confusion([r for r in rows if r["collapse_type"] == t]) for t in sorted({r["collapse_type"] for r in rows})}
    disagreements = [r for r in rows if r["reference"] != "INCONCLUSIVE" and r["prediction"] in ("KEYSTONE", "SAFE")
                     and (r["reference"] == "KEYSTONE") != (r["prediction"] == "KEYSTONE")]
    return {
        "what": "agreement of the rigid-equilibrium LP keystone predictor with the PyBullet single-block removal test",
        "not": "not validated against physical ground truth; both are models of synthetic scenes",
        "mu": mu,
        "scenes_evaluated": len(per_scene), "scenes_excluded": excluded,
        "blocks_evaluated": len(rows),
        "reference_counts": {lab: sum(1 for r in rows if r["reference"] == lab) for lab in ("KEYSTONE", "SAFE_UNDER_TEST", "INCONCLUSIVE")},
        "prediction_errors": sum(1 for r in rows if r["prediction"] not in ("KEYSTONE", "SAFE")),
        "overall": confusion(rows), "by_collapse_type": by_type,
        "disagreements": disagreements, "per_scene": per_scene,
        "provenance": {"tag": "SIMULATION-DERIVED", "reference": "pybullet removal test", "predictor": "scipy HiGHS LP"},
    }


def _fmt(v):
    return "n/a" if v is None else f"{v:.3f}"


def to_markdown(rep: dict) -> str:
    o = rep["overall"]
    lines = [
        "# Keystone predictor evaluation (LP vs removal simulation)", "",
        f"**What this measures:** {rep['what']}.  ",
        f"**What it is not:** {rep['not']}.", "",
        f"Scenes evaluated: {rep['scenes_evaluated']} (excluded: {len(rep['scenes_excluded'])}); "
        f"blocks: {rep['blocks_evaluated']}; reference labels: {rep['reference_counts']}; mu = {rep['mu']}.", "",
        "| Subset | TP | FP | FN | TN | Precision | Recall | F1 | Accuracy |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, m in [("all", o)] + list(rep["by_collapse_type"].items()):
        lines.append(f"| {name} | {m['tp']} | {m['fp']} | {m['fn']} | {m['tn']} | {_fmt(m['precision'])} | "
                     f"{_fmt(m['recall'])} | {_fmt(m['f1'])} | {_fmt(m['accuracy'])} |")
    lines += ["", "Positive class = KEYSTONE. INCONCLUSIVE reference rows are excluded.", ""]
    if rep["disagreements"]:
        lines += ["## Disagreements", "", "| Scene | Block | Reference | Ref. displacement (m) | LP |", "|---|---|---|---|---|"]
        for d in rep["disagreements"]:
            lines.append(f"| {d['scene_id']} | {d['block_id']} | {d['reference']} | {_fmt(d['reference_displacement_m'])} | {d['prediction']} |")
    else:
        lines += ["No disagreements on the evaluated blocks."]
    if rep["scenes_excluded"]:
        lines += ["", "## Excluded scenes", ""] + [f"- {e['scene_id']}: {e['reason']}" for e in rep["scenes_excluded"]]
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    from part_b.physics.client import run_job

    ap = argparse.ArgumentParser()
    ap.add_argument("scenes_dir")
    ap.add_argument("out")
    ap.add_argument("--md")
    ap.add_argument("--mu", type=float, default=0.7)
    a = ap.parse_args(argv)
    files = sorted(glob.glob(os.path.join(a.scenes_dir, "*", "scene_settled.json")))
    scenes = [json.load(open(f, encoding="utf-8")) for f in files]
    t = time.time()
    rep = evaluate(scenes, run_job, a.mu)
    rep["wall_time_s"] = round(time.time() - t, 1)
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as fh:
            fh.write(to_markdown(rep))
    print(json.dumps({"overall": rep["overall"], "by_type": rep["by_collapse_type"], "refs": rep["reference_counts"],
                      "excluded": len(rep["scenes_excluded"]), "disagreements": len(rep["disagreements"]),
                      "s": rep["wall_time_s"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
