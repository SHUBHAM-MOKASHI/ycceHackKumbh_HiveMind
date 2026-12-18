"""Physics worker: runs PyBullet jobs in the conda env, called by the server as a subprocess.

    python -m part_b.physics.worker <job.json> <result.json>

Job: {"op": "settle" | "remove" | "keystones", "scene": {...}, "block_id": str,
      "params": {"sim_s": float, "mu": float}, "extra_blocks": [...], "include_fixed": bool}
Result: the operation's output, or {"status": "ERROR", "reason": ...}. Exit code 0 even on a
handled error, so the caller always gets a JSON reason.
"""

from __future__ import annotations

import json
import sys
import traceback


def run(job: dict) -> dict:
    from part_b.physics.removal import RemovalParams, keystone_report, removal_test
    from part_b.physics.settle import SettleParams, settle

    params = job.get("params") or {}
    sp = SettleParams(**{k: params[k] for k in ("mu", "dt", "max_s") if k in params})
    op = job.get("op")
    if op == "settle":
        return settle(job["scene"], sp)
    rp = RemovalParams(settle=sp, **{k: params[k] for k in ("sim_s", "threshold_m", "baseline_tol_m") if k in params})
    if op == "remove":
        return removal_test(job["scene"], job["block_id"], rp, extra_blocks=job.get("extra_blocks") or [],
                            record_frames=bool(job.get("frames", True)))
    if op == "keystones":
        return keystone_report(job["scene"], rp, candidates=job.get("candidates"),
                               include_fixed=bool(job.get("include_fixed", False)))
    return {"status": "ERROR", "reason": f"unknown op {op!r}"}


def main() -> int:
    job_path, out_path = sys.argv[1], sys.argv[2]
    try:
        with open(job_path, encoding="utf-8") as handle:
            result = run(json.load(handle))
    except Exception as exc:  # reported to the caller, never swallowed
        result = {"status": "ERROR", "reason": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()[-2000:]}
    with open(out_path, "w", encoding="utf-8") as handle:
        json.dump(result, handle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
