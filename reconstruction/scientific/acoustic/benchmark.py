"""Synthetic benchmark for the acoustic localization chain. ALL RESULTS ARE SYNTHETIC.

Ground truth is produced by ``synthetic.make_case`` and is held separately. Inference receives only the observable
inputs that a real client would send (waveforms, fs, reported sensor positions, units, frame, declared speed, declared
clock accuracy, search volume). Truth is read only after inference has returned.

Splits: dev = seeds 0..49 (sanity checks only); test = seeds 100..149 (reported once). No threshold was tuned on either.
"""

from __future__ import annotations

import statistics

import numpy as np
from scipy import stats

from . import localize as loc
from . import synthetic as syn

DEV_SEEDS = range(0, 50)
TEST_SEEDS = range(100, 150)
BOUNDS_MIN = [-5.0, -5.0, -10.0]
BOUNDS_MAX = [5.0, 5.0, -0.5]  # search volume stops at the minimum burial depth (R2); avoids the sensor plane
KNOCK_DEPTHS = (2.0, 5.0, 8.0)
KNOCK_SNRS = (10.0, 5.0, 0.0, -5.0, -8.0, -10.0)


def _infer(inputs: dict, assumed_v: float, clock_sigma_s: float | None) -> dict:
    """The only call into inference. It receives observables, never truth."""
    return loc.localize(inputs["samples"], inputs["fs"], inputs["sensor_positions"], units=inputs["units"],
                        frame=inputs["frame"], assumed_speed_m_s=assumed_v, bounds_min=BOUNDS_MIN,
                        bounds_max=BOUNDS_MAX, clock_sigma_s=clock_sigma_s)


def run_case(seed: int, kind: str, depth_m, snr_db: float, *, assumed_v: float, declared_clock_s: float | None,
             truth_clock_s: float = syn.CLOCK_JITTER_S, homogeneous_v: float | None = None,
             sensor_jitter_m: float = syn.SENSOR_JITTER_M) -> dict:
    inputs, truth = syn.make_case(seed, kind, depth_m=depth_m, snr_db=snr_db, homogeneous_v=homogeneous_v,
                                  clock_sigma_s=truth_clock_s, sensor_jitter_m=sensor_jitter_m)
    out = _infer(inputs, assumed_v, declared_clock_s)
    # scoring only below this line
    err = None
    if out.get("estimate") and truth["source_pos_m"] is not None:
        e = out["estimate"]
        err = float(np.linalg.norm(np.array([e["x_m"], e["y_m"], e["z_m"]]) - np.array(truth["source_pos_m"])))
    return {"seed": seed, "kind": kind, "depth_m": truth["depth_m"], "snr_db": snr_db,
            "decision": out["decision"], "reason_code": out.get("reason_code"), "error_m": err,
            "failed_rules": [k for k, r in (out.get("rules") or {}).items() if not r["passed"]],
            "max_peak": (out.get("tdoa") or {}).get("max_peak")}


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    lo = 0.0 if k == 0 else float(stats.beta.ppf(alpha / 2, k, n - k + 1))
    hi = 1.0 if k == n else float(stats.beta.ppf(1 - alpha / 2, k + 1, n - k))
    return lo, hi


def _summarise_knocks(rows: list[dict]) -> dict:
    n = len(rows)
    dec = {}
    for r in rows:
        dec[r["decision"]] = dec.get(r["decision"], 0) + 1
    cands = [r for r in rows if r["decision"] == "SURVIVOR CANDIDATE" and r["error_m"] is not None]
    errs = [r["error_m"] for r in cands]
    by_depth, by_snr = {}, {}
    for r in cands:
        by_depth.setdefault(r["depth_m"], []).append(r["error_m"])
        by_snr.setdefault(r["snr_db"], []).append(r["error_m"])
    k = len(cands)
    lo, hi = clopper_pearson(k, n)
    summary = {"n": n, "decisions": dec, "recall_candidate_rate": k / n if n else None,
               "recall_95ci": [lo, hi],
               "error_m": {"mean": statistics.fmean(errs) if errs else None,
                           "median": statistics.median(errs) if errs else None,
                           "p90": float(np.percentile(errs, 90)) if errs else None,
                           "max": max(errs) if errs else None},
               "error_by_depth_m": {str(d): {"n": len(v), "median": statistics.median(v)} for d, v in sorted(by_depth.items())},
               "error_by_snr_db": {str(s): {"n": len(v), "median": statistics.median(v)} for s, v in sorted(by_snr.items(), reverse=True)},
               "rejected_by_rule": _count_rules(rows)}
    snr_rows = {}
    for r in rows:
        snr_rows.setdefault(r["snr_db"], []).append(r)
    summary["detection_by_snr"] = {str(s): {"n": len(v), "candidate": sum(1 for x in v if x["decision"] == "SURVIVOR CANDIDATE"),
                                            "no_source": sum(1 for x in v if x["decision"] == "NO SOURCE"),
                                            "decoy_rejected": sum(1 for x in v if x["decision"] == "DECOY REJECTED")}
                                   for s, v in sorted(snr_rows.items(), reverse=True)}
    return summary


def _count_rules(rows):
    out = {}
    for r in rows:
        for k in r["failed_rules"]:
            out[k] = out.get(k, 0) + 1
    return out


def _summarise_decoys(rows: list[dict]) -> dict:
    by_kind = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r)
    out = {}
    for kind, v in by_kind.items():
        n = len(v)
        fa = sum(1 for r in v if r["decision"] == "SURVIVOR CANDIDATE")
        lo, hi = clopper_pearson(fa, n)
        out[kind] = {"n": n, "false_alarms": fa, "false_alarm_rate": fa / n if n else None, "fa_95ci": [lo, hi],
                     "decisions": {d: sum(1 for r in v if r["decision"] == d)
                                   for d in ("SURVIVOR CANDIDATE", "DECOY REJECTED", "NO SOURCE", "NOT COMPUTABLE")}}
    total_n = len(rows)
    total_fa = sum(1 for r in rows if r["decision"] == "SURVIVOR CANDIDATE")
    lo, hi = clopper_pearson(total_fa, total_n)
    out["ALL_DECOYS"] = {"n": total_n, "false_alarms": total_fa,
                         "false_alarm_rate": total_fa / total_n if total_n else None, "fa_95ci": [lo, hi]}
    return out


def run_arm(seeds, *, assumed_v: float, declared_clock_s, truth_clock_s=syn.CLOCK_JITTER_S, homogeneous_v=None,
            sensor_jitter_m=syn.SENSOR_JITTER_M, decoys: bool = True, depths=KNOCK_DEPTHS, snrs=KNOCK_SNRS) -> dict:
    knock_rows, decoy_rows = [], []
    for s in seeds:
        for d in depths:
            for snr in snrs:
                knock_rows.append(run_case(s, "knock", d, snr, assumed_v=assumed_v, declared_clock_s=declared_clock_s,
                                           truth_clock_s=truth_clock_s, homogeneous_v=homogeneous_v,
                                           sensor_jitter_m=sensor_jitter_m))
        if decoys:
            for kind in ("diffuse", "surface_generator", "buried_generator"):
                for snr in (0.0, -5.0):
                    decoy_rows.append(run_case(s, kind, None, snr, assumed_v=assumed_v,
                                               declared_clock_s=declared_clock_s, truth_clock_s=truth_clock_s,
                                               homogeneous_v=homogeneous_v, sensor_jitter_m=sensor_jitter_m))
    out = {"knocks": _summarise_knocks(knock_rows)}
    if decoys:
        out["decoys"] = _summarise_decoys(decoy_rows)
    return out
