"""Candidate shoring: vertical props, ranked, then checked by LP and (optionally) simulation.

Computational candidates only, not an approved field shoring design.

Rigid-LP ranking alone is not enough: a single prop's head plate resists rotation in the LP
but not in reality, so the top configurations are re-run in PyBullet and the simulation
decides. Disagreements are reported (``lp_sim_agree``).

Candidates come from the underside of (a) the loaded block and (b) blocks that moved in a
RED keystone removal. Each candidate is scored by, in order:
1. whether the equilibrium LP admits the scene with the keystone removed and the prop in place;
2. the rigid-equilibrium load factor lambda with the prop;
3. prop length (shorter is preferred: lower buckling risk).
Props are idealised as rigid, fixed to the floor, with an assumed 0.15 m head plate and an
assumed adjustable range of 0.3-4.0 m. Prop capacity is NOT_ASSESSABLE without a sourced rating.
"""

from __future__ import annotations

from typing import List, Optional, Sequence

from part_b.capacity.assess import (LoadCase, Material, assess, load_points, prop_as_block, prop_as_support,
                                    prop_candidates)
from part_b.capacity.lp import solve
from part_b.scenes.common import rounded

PROP_RANGE_M = (0.3, 4.0)   # ASSUMPTION: adjustable steel prop range


def recommend(scene: dict, lc: LoadCase, keystones: Optional[dict] = None, mu: float = 0.7,
              material: Optional[Material] = None, max_props: int = 4,
              prop_cap_n: Optional[float] = None, run_job=None, sim_top_k: int = 3) -> dict:
    material = material or Material()
    reds = [r for r in (keystones or {}).get("blocks", []) if r["label"] == "KEYSTONE"]
    targets = [lc.block_id] + sorted({m for r in reds for m in r["moved_blocks"]} - {lc.block_id})
    loads = load_points(scene, lc)
    cands = []
    for t in targets:
        for p in prop_candidates(scene, t):
            if PROP_RANGE_M[0] <= p["length_m"] <= PROP_RANGE_M[1]:
                cands.append(p)
    # configurations: single props and same-row pairs (two props side by side) per target block
    by_block = {}
    for p in cands:
        by_block.setdefault(p["block_id"], []).append(p)
    configs = []
    for blk, ps in by_block.items():
        configs += [[p] for p in ps]
        configs += [[a, b] for i, a in enumerate(ps) for b in ps[i + 1:] if a["id"][:-1] == b["id"][:-1]]
    scored = []
    for cfg in configs:
        sups = [prop_as_support(p, prop_cap_n) for p in cfg]
        lam = solve(scene, loads, sups, mu=mu)
        holds = [r["removed_block_id"] for r in reds
                 if cfg[0]["block_id"] in r["moved_blocks"]
                 and solve(scene, supports=sups, removed=[r["removed_block_id"]], mu=mu, maximize=False).status == "ADMISSIBLE"]
        scored.append({"props": cfg, "block_id": cfg[0]["block_id"], "lambda_with_props": lam.lambda_max,
                       "lp_holds_if_removed": holds,
                       "lp_score": (len(holds), lam.lambda_max or 0.0, -len(cfg), -max(p["length_m"] for p in cfg))})
    scored.sort(key=lambda c: c["lp_score"], reverse=True)

    # simulation check (authoritative for keystone removal): top configurations per block
    sim_rows = []
    if run_job is not None and reds:
        for blk in by_block:
            tried = [c for c in scored if c["block_id"] == blk][:sim_top_k]
            for c in tried:
                ks = [r["removed_block_id"] for r in reds if blk in r["moved_blocks"]]
                c["sim"] = simulate_with_props(scene, c["props"], ks, run_job) if ks else []
                c["sim_safe"] = bool(c["sim"]) and all(r["with_props"]["label"] == "SAFE_UNDER_TEST" for r in c["sim"])
                c["sim_max_m"] = max((r["with_props"]["max_displacement_m"] for r in c["sim"]), default=None)
                c["lp_sim_agree"] = (bool(c["lp_holds_if_removed"]) == c["sim_safe"]) if c["sim"] else None
                sim_rows.append({"config": [p["id"] for p in c["props"]], "lp_holds_if_removed": c["lp_holds_if_removed"],
                                 "simulation": c["sim"], "lp_sim_agree": c["lp_sim_agree"]})
    def final_key(c):
        sim_known = "sim" in c and c["sim"]
        return (c.get("sim_safe", False), -(c.get("sim_max_m") or 0.0) if sim_known else -1e9, c["lp_score"])
    chosen_cfgs = []
    for blk in by_block:
        cs = sorted([c for c in scored if c["block_id"] == blk], key=final_key, reverse=True)
        if cs:
            chosen_cfgs.append(cs[0])
    chosen_cfgs.sort(key=final_key, reverse=True)
    chosen = []
    for c in chosen_cfgs:
        if len(chosen) + len(c["props"]) > max_props:
            continue
        for p in c["props"]:
            chosen.append({**p, "holds_if_removed": c["lp_holds_if_removed"], "lambda_with_prop": c["lambda_with_props"],
                           "sim_safe": c.get("sim_safe"), "sim_max_m": c.get("sim_max_m")})
    props = []
    for c in chosen:
        if c.get("sim_safe"):
            reason = f"under {c['block_id']}; simulation: removal becomes SAFE_UNDER_TEST (max {c['sim_max_m']:.3f} m)"
        elif c.get("sim_max_m") is not None:
            reason = f"under {c['block_id']}; simulation: removal still moves {c['sim_max_m']:.3f} m (target not reached)"
        elif c["holds_if_removed"]:
            reason = f"under {c['block_id']}; LP equilibrium holds with {', '.join(c['holds_if_removed'])} removed (not simulated)"
        else:
            reason = f"under loaded block {c['block_id']}"
        props.append({"id": c["id"], "block_id": c["block_id"], "base": c["base"], "top": c["top"],
                      "length_m": c["length_m"], "orientation": "vertical",
                      "dimensions": "0.15 m head plate (ASSUMED), rigid", "capacity_N": prop_cap_n,
                      "capacity_status": "SOURCED" if prop_cap_n else "NOT_ASSESSABLE",
                      "reason": reason, "simulated": c.get("sim_max_m") is not None, "status": "CANDIDATE",
                      "simulation_safe": c.get("sim_safe"), "simulation_max_displacement_m": c.get("sim_max_m"),
                      "lambda_with_prop": c["lambda_with_prop"], "holds_if_removed": c["holds_if_removed"],
                      "plate": c["plate"], "normal_into_block": c["normal_into_block"]})
    before = assess(scene, lc, mu=mu, material=material, keystones=keystones)
    after = assess(scene, lc, mu=mu, material=material, keystones=keystones,
                   supports=[prop_as_support(p, prop_cap_n) for p in props])
    return rounded({
        "status": "OK" if props else "NO_CANDIDATE",
        "scene_id": scene["scene_id"],
        "candidates_considered": len(cands),
        "configurations_considered": len(configs),
        "simulation_checks": sim_rows,
        **_removal_summary(chosen_cfgs, max_props),
        "targets": targets,
        "props": props,
        "shoring": {
            "props": props,
            "lambda_before": before["lambda_max"],
            "lambda_after": after["lambda_max"],
            "target_status_before": before["target_status"],
            "target_status_after": after["target_status"],
            "achieved": after["target_status"] == "TARGET_MET",
            "reason": after["reason"],
        },
        "before": {k: before[k] for k in ("fos_modes", "target_status", "reason", "governing_fos",
                                         "conditional_status_if_assumptions_hold")},
        "after": {k: after[k] for k in ("fos_modes", "target_status", "reason", "governing_fos",
                                        "conditional_status_if_assumptions_hold")},
        "blocks": after["blocks"],
        "forces": after["forces"],
        "rescuer": after["rescuer"],
        "lambda_max": after["lambda_max"],
        "lambda_before": before["lambda_max"],
        "lambda_after": after["lambda_max"],
        "assumptions": after["assumptions"] + [
            f"props vertical, rigid, fixed to the floor; adjustable range {PROP_RANGE_M[0]}-{PROP_RANGE_M[1]} m (ASSUMED)",
            "prop capacity NOT_ASSESSABLE without a sourced rating" if not prop_cap_n else "prop capacity from supplied rating",
        ],
        "provenance": {"tag": "SIMULATION-DERIVED", "method": "equilibrium LP ranking of candidate props"},
        "disclaimer": "Computational candidate recommendation; not an approved field shoring design.",
    })


def snug_height(p: dict, side: float = 0.15, gap: float = 0.002) -> float:
    """Prop box height whose highest top corner stays just below an inclined underside.

    The box top is flat; under a slope its corners would cut into the slab and push it.
    """
    n = p["normal_into_block"]
    drop = (side / 2.0) * (abs(n[0]) + abs(n[1])) / max(abs(n[2]), 1e-6)
    return p["length_m"] - drop - gap


def _removal_summary(chosen_cfgs: Sequence[dict], max_props: int) -> dict:
    """Keystone-removal displacement without vs with the recommended props (simulation results only)."""
    rows, used = [], 0
    for c in chosen_cfgs:
        if used + len(c["props"]) > max_props:
            continue
        used += len(c["props"])
        for r in c.get("sim") or []:
            rows.append({"removed_block_id": r["removed_block_id"], "props": [p["id"] for p in c["props"]],
                         "without_props_m": r["without_props"]["max_displacement_m"],
                         "with_props_m": r["with_props"]["max_displacement_m"],
                         "label_without": r["without_props"]["label"], "label_with": r["with_props"]["label"]})
    if not rows:
        return {"removal_check": [], "max_displacement_cm_before": None, "max_displacement_cm": None}
    return {"removal_check": rows,
            "max_displacement_cm_before": round(100 * max(r["without_props_m"] for r in rows), 2),
            "max_displacement_cm": round(100 * max(r["with_props_m"] for r in rows), 2)}


def simulate_with_props(scene: dict, props: Sequence[dict], keystone_ids: Sequence[str], run_job) -> List[dict]:
    """Re-run removal of each keystone without and with the props (PyBullet via ``run_job``)."""
    extra = [prop_as_block({**p, "length_m": snug_height(p)}) for p in props]
    rows = []
    for k in keystone_ids:
        base = run_job({"op": "remove", "scene": scene, "block_id": k, "frames": False})
        shored = run_job({"op": "remove", "scene": scene, "block_id": k, "frames": False, "extra_blocks": extra})
        rows.append({"removed_block_id": k,
                     "without_props": {"label": base["label"], "max_displacement_m": base["max_displacement_m"]},
                     "with_props": {"label": shored["label"], "max_displacement_m": shored["max_displacement_m"]},
                     "displacement_reduction_m": base["max_displacement_m"] - shored["max_displacement_m"]})
    return rows
