"""Block-removal experiments and keystone labels (rigid-body simulation, PyBullet).

Experiment for one block B in a settled scene:

1. CONTROL run: all blocks, gravity, ``sim_s`` seconds. Records each block's drift caused
   only by re-creating the scene in the solver.
2. REMOVAL run: the same scene without B, same steps and parameters.
3. Displacement of block X = max over time of the largest corner displacement of X in the
   removal run, minus X's control drift (never below 0).

Labels for this computational experiment only (never real-world safety):

* KEYSTONE (RED): some remaining block moves more than ``threshold_m`` (0.05 m in the brief).
* SAFE_UNDER_TEST (GREEN): every remaining block moves <= ``threshold_m``.
* INCONCLUSIVE (AMBER): the experiment is not valid: unstable baseline (control drift above
  ``baseline_tol_m``), the input scene was not settled, or the block is unknown.

Props (temporary supports) can be added as extra fixed or dynamic boxes via ``extra_blocks``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence

import numpy as np

from part_b.physics.settle import SettleParams, _World
from part_b.scenes.common import canonical_json, rounded
from part_b.scenes.geometry import box_corners

LABEL_RISK = {"KEYSTONE": "RED", "SAFE_UNDER_TEST": "GREEN", "INCONCLUSIVE": "AMBER"}


@dataclass
class RemovalParams:
    sim_s: float = 3.0
    threshold_m: float = 0.05          # brief: keystone if removal causes > 5 cm displacement
    baseline_tol_m: float = 0.01       # control drift above this makes the experiment INCONCLUSIVE
    max_frames: int = 120
    settle: SettleParams = field(default_factory=SettleParams)


def classify(max_net_m: Optional[float], control_drift_m: float, settle_status: Optional[str],
             rp: RemovalParams) -> tuple:
    """Label one experiment. Exactly ``threshold_m`` is SAFE_UNDER_TEST (the rule is '> threshold')."""
    if max_net_m is None or not np.isfinite(max_net_m):
        return "INCONCLUSIVE", "displacement missing or not finite"
    if control_drift_m > rp.baseline_tol_m:
        return "INCONCLUSIVE", f"unstable baseline: control drift {control_drift_m:.3f} m > {rp.baseline_tol_m} m"
    if settle_status != "CONVERGED":
        return "INCONCLUSIVE", f"input scene settle status is {settle_status!r}, not CONVERGED"
    if max_net_m > rp.threshold_m:
        return "KEYSTONE", f"max displacement {max_net_m:.3f} m > {rp.threshold_m} m"
    return "SAFE_UNDER_TEST", f"max displacement {max_net_m:.4f} m <= {rp.threshold_m} m under this test"


def _corners(block: dict, pos, quat) -> np.ndarray:
    return box_corners(pos, block["dims"], quat)


def _run(scene: dict, blocks: Sequence[dict], rp: RemovalParams, record_frames: bool):
    """Simulate ``blocks`` for sim_s seconds. Returns per-block max corner displacement and frames."""
    world = _World({**scene, "blocks": list(blocks)}, rp.settle)
    try:
        start = {b["id"]: _corners(b, b["pos"], b["quat"]) for b in blocks}
        disp = {b["id"]: 0.0 for b in blocks}
        steps = int(round(rp.sim_s / rp.settle.dt))
        every = max(1, steps // max(1, rp.max_frames - 1))
        frames: List[dict] = []
        moving = [b for b in blocks if not b["fixed"]]
        lo = np.array(scene["bounds"]["min"]) - rp.settle.bounds_margin
        hi = np.array(scene["bounds"]["max"]) + rp.settle.bounds_margin
        left = set()

        def snapshot(t):
            frames.append({"t_s": t, "poses": {b["id"]: dict(zip(("pos", "quat"), world.pose(b["id"])))
                                               for b in blocks}})

        if record_frames:
            snapshot(0.0)
        for k in range(1, steps + 1):
            world.step()
            for b in moving:
                pos, quat = world.pose(b["id"])
                d = float(np.max(np.linalg.norm(_corners(b, pos, quat) - start[b["id"]], axis=1)))
                disp[b["id"]] = max(disp[b["id"]], d)
                if np.any(np.asarray(pos) < lo) or np.any(np.asarray(pos) > hi):
                    left.add(b["id"])
            if record_frames and (k % every == 0 or k == steps) and len(frames) < rp.max_frames:
                snapshot(k * rp.settle.dt)
        return disp, frames, sorted(left)
    finally:
        world.close()


def removal_test(scene: dict, block_id: str, params: Optional[RemovalParams] = None,
                 extra_blocks: Sequence[dict] = (), record_frames: bool = True,
                 control: Optional[Dict[str, float]] = None) -> dict:
    """Run one removal experiment. ``control`` (drift per block) can be reused across blocks."""
    rp = params or RemovalParams()
    blocks = list(scene["blocks"]) + list(extra_blocks)
    ids = [b["id"] for b in blocks]
    base = {
        "removed_block_id": block_id,
        "scene_id": scene["scene_id"],
        "test": {"type": "single-block removal, rigid-body (PyBullet)", **_param_dict(rp)},
        "provenance": {"tag": "SIMULATION-DERIVED", "engine": "pybullet"},
    }
    if block_id not in ids:
        return {**base, "status": "NOT_COMPUTABLE", "label": "INCONCLUSIVE", "risk": "AMBER",
                "reason": f"block {block_id!r} is not in scene {scene['scene_id']}"}
    warnings = []
    settle_status = (scene.get("settle") or {}).get("status")
    if settle_status != "CONVERGED":
        warnings.append(f"input scene settle status is {settle_status!r}, not CONVERGED")
    if control is None:
        control, _, _ = _run(scene, blocks, rp, record_frames=False)
    remaining = [b for b in blocks if b["id"] != block_id]
    disp, frames, left = _run(scene, remaining, rp, record_frames)
    net = {k: max(0.0, v - control.get(k, 0.0)) for k, v in disp.items()}
    drift = max(control.values()) if control else 0.0
    max_id = max(net, key=net.get) if net else None
    max_net = net[max_id] if max_id else 0.0
    if max_net <= 0.0:
        max_id = None
    moved = sorted(k for k, v in net.items() if v > rp.threshold_m)
    label, reason = classify(max_net, drift, settle_status, rp)
    if label == "KEYSTONE":
        reason = f"removal moves {len(moved)} block(s) > {rp.threshold_m} m; largest {max_net:.3f} m ({max_id})"
    return rounded({
        **base,
        "status": "OK",
        "label": label,
        "risk": LABEL_RISK[label],
        "reason": reason,
        "max_displacement_m": max_net,
        "max_displacement_cm": max_net * 100.0,
        "max_displaced_block": max_id,
        "moved_blocks": moved,
        "affected_blocks": len(moved),
        "displacement_m": net,
        "control_drift_m": control,
        "max_control_drift_m": drift,
        "left_bounds": left,
        "frames": frames,
        "warnings": warnings,
    })


def _param_dict(rp: RemovalParams) -> dict:
    d = asdict(rp)
    s = d.pop("settle")
    return {**d, "dt": s["dt"], "mu": s["mu"], "solver_iterations": s["solver_iterations"], "gravity": s["gravity"]}


def keystone_report(scene: dict, params: Optional[RemovalParams] = None,
                    candidates: Optional[Sequence[str]] = None, include_fixed: bool = False) -> dict:
    """Run the removal experiment for every candidate block (frames omitted)."""
    rp = params or RemovalParams()
    blocks = scene["blocks"]
    if candidates is None:
        candidates = [b["id"] for b in blocks if include_fixed or not b["fixed"]]
    control, _, _ = _run(scene, blocks, rp, record_frames=False)
    rows = []
    for bid in candidates:
        r = removal_test(scene, bid, rp, record_frames=False, control=control)
        rows.append({k: r.get(k) for k in ("removed_block_id", "status", "label", "risk", "reason",
                                             "max_displacement_m", "max_displaced_block", "affected_blocks",
                                             "moved_blocks")})
    counts = {lab: sum(1 for r in rows if r["label"] == lab) for lab in LABEL_RISK}
    pid = hashlib.sha256(json.dumps(_param_dict(rp), sort_keys=True).encode()).hexdigest()[:8]
    return rounded({
        "scene_id": scene["scene_id"],
        "scenario_id": f"{scene['scene_id']}-removal-{pid}",
        "test": {"type": "single-block removal, rigid-body (PyBullet)", **_param_dict(rp)},
        "fixed_blocks_tested": include_fixed,
        "max_control_drift_m": max(control.values()) if control else 0.0,
        "blocks": rows,
        "counts": counts,
        "provenance": {"tag": "SIMULATION-DERIVED", "engine": "pybullet"},
        "disclaimer": "Labels describe this computational experiment only; GREEN is not real-world safety.",
    })


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m part_b.physics.removal")
    parser.add_argument("--scene", required=True, help="settled scene JSON")
    parser.add_argument("--block", default=None, help="one block id; default: keystone report for all")
    parser.add_argument("--include-fixed", action="store_true")
    parser.add_argument("--sim-s", type=float, default=3.0)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    with open(args.scene, encoding="utf-8") as handle:
        scene = json.load(handle)
    rp = RemovalParams(sim_s=args.sim_s)
    out = removal_test(scene, args.block, rp) if args.block else keystone_report(scene, rp, include_fixed=args.include_fixed)
    text = canonical_json(out)
    if args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    summary = {k: v for k, v in out.items() if k not in ("frames", "displacement_m", "control_drift_m")}
    print(json.dumps(summary, indent=1)[:4000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
