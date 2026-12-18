"""TDOA source localization at a DECLARED propagation speed, with residuals, uncertainty and decoy rules.

Model: for sensor positions s_i and a source x, the expected TDOA of pair (p, q) is (|x - s_q| - |x - s_p|) / v,
where v is the declared effective propagation speed. Localization minimises the peak-weighted mean squared residual
over a 3-D grid (10 cm), then refines locally (1 cm). Speed is not searched; it is an explicit assumption, and the
benchmark reports the cost of getting it wrong.

The output is a likelihood cloud, not a single confident pin. A candidate is a sound-producing source. It never
confirms the presence of a person.
"""

from __future__ import annotations

import math

import numpy as np

from ..contracts import ScientificError
from . import gcc, waveform

# Thresholds are declared a priori. They are NOT tuned on any benchmark split. See limitations in the report.
# Null distribution of GCC-PHAT peaks for uncorrelated noise (300 trials, same band and window): mean 0.066,
# 99th percentile 0.095, max 0.103. Rule fixed before any knock result: threshold = 0.15, above the null max.
MIN_PEAK = 0.15              # GCC-PHAT peak height for a pair to count
MIN_VALID_PAIRS = 6          # pairs with peak >= MIN_PEAK required for an estimate
MAX_RESIDUAL_M = 0.20        # R1: RMS TDOA residual, expressed as path length, must not exceed this
MIN_DEPTH_M = 0.50           # R2: a surviving-source candidate must be buried at least this deep
EDGE_MARGIN_M = 0.10         # R2: estimate must lie at least this far inside the search volume
MAX_LOO_DEVIATION_M = 0.50   # R3: leave-one-sensor-out estimates must stay within this distance of the full estimate
COARSE_STEP_M = 0.10
FINE_STEP_M = 0.01
REFINE_CANDIDATES = 8
LOO_HALF_WINDOW_M = 1.0
REFINE_HALF_WINDOW_STEPS = 1.5
CLOUD_POINTS = 500
MIN_SPEED_M_S = 300.0
MAX_SPEED_M_S = 6000.0
MAX_GRID_CELLS = 2_000_000

DECISIONS = ("SURVIVOR CANDIDATE", "DECOY REJECTED", "NO SOURCE", "NOT COMPUTABLE")
CLAIM = ("Sound-producing source candidate for human review. This does not confirm the presence of a person, "
         "and no detection indicates that no survivors are present.")

ASSUMPTIONS = (
    "Single point source; straight-ray propagation at one declared effective speed (no velocity search).",
    "Sensor coordinates are the reported (declared) positions; their uncertainty is not propagated beyond the LOO rule.",
    "Source lies on the search-volume side of a coplanar sensor array (mirror ambiguity excluded by the volume).",
    "Thresholds are fixed a priori; no threshold was tuned on a benchmark split.",
)
LIMITATIONS = (
    "Detects a sound-producing source, not a heartbeat or an unconscious casualty.",
    "Decoy rules are physics-consistency rules only. A coherent, physically consistent generator at depth passes them.",
    "Velocity mismatch biases localization; see the velocity ablation in the benchmark report.",
    "No real-world or blind-test performance is claimed by this module.",
)


def _grid_points(bmin: np.ndarray, bmax: np.ndarray, step: float) -> np.ndarray:
    axes = [np.arange(bmin[k], bmax[k] + 0.5 * step, step) for k in range(3)]
    cells = int(np.prod([a.size for a in axes]))
    if cells > MAX_GRID_CELLS:
        raise ScientificError("GRID_TOO_LARGE", f"Search grid has {cells} cells; limit is {MAX_GRID_CELLS}. Use a smaller "
                                                "volume or a coarser step.")
    X, Y, Z = np.meshgrid(*axes, indexing="ij")
    return np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])


def _cost(points: np.ndarray, pos: np.ndarray, pairs: list[dict], v: float):
    """Peak-weighted mean squared TDOA residual (s^2) at each point. Returns (cost, total_weight).
    Distances are computed one sensor at a time to keep memory at O(points)."""
    n = pos.shape[0]
    dist = []
    for i in range(n):
        dx = points[:, 0] - pos[i, 0]
        dy = points[:, 1] - pos[i, 1]
        dz = points[:, 2] - pos[i, 2]
        dist.append(np.sqrt(dx * dx + dy * dy + dz * dz))
    wsum = 0.0
    acc = np.zeros(points.shape[0])
    for pr in pairs:
        pred = (dist[pr["q"]] - dist[pr["p"]]) / v
        r = pr["tau_s"] - pred
        acc += pr["peak"] * r * r
        wsum += pr["peak"]
    return acc / wsum, wsum


def _search(pos: np.ndarray, pairs: list[dict], v: float, bmin: np.ndarray, bmax: np.ndarray) -> dict:
    """Coarse grid, then local refinement at 1 cm around the best REFINE_CANDIDATES coarse cells. The cost surface is
    flat along depth for planar arrays, so refining only the single best coarse cell can miss the true minimum."""
    grid = _grid_points(bmin, bmax, COARSE_STEP_M)
    cost, _ = _cost(grid, pos, pairs, v)
    order = np.argsort(cost)[:REFINE_CANDIDATES]
    best_cost, best_x = np.inf, None
    for k in order:
        centre = grid[k]
        lo = np.maximum(centre - REFINE_HALF_WINDOW_STEPS * COARSE_STEP_M, bmin)
        hi = np.minimum(centre + REFINE_HALF_WINDOW_STEPS * COARSE_STEP_M, bmax)
        fine = _grid_points(lo, hi, FINE_STEP_M)
        fcost, _ = _cost(fine, pos, pairs, v)
        j = int(np.argmin(fcost))
        if fcost[j] < best_cost:
            best_cost, best_x = float(fcost[j]), fine[j]
    return {"x": best_x, "cost_s2": best_cost, "coarse_grid": grid, "coarse_cost": cost}


def _local_search(pos, pairs, v, centre, half_m):
    """Leave-one-sensor-out check: refine only inside +-half_m of the full estimate (cheap local stability test).
    It does not search for distant alternative minima."""
    bmin = centre - half_m
    bmax = centre + half_m
    grid = _grid_points(bmin, bmax, COARSE_STEP_M)
    cost, _ = _cost(grid, pos, pairs, v)
    best_c = grid[int(np.argmin(cost))]
    fine = _grid_points(best_c - COARSE_STEP_M, best_c + COARSE_STEP_M, FINE_STEP_M)
    fcost, _ = _cost(fine, pos, pairs, v)
    return fine[int(np.argmin(fcost))]


def _check_clock(c) -> float | None:
    if c is None:
        return None
    if isinstance(c, bool) or not isinstance(c, (int, float, np.floating, np.integer)) or not math.isfinite(float(c)) \
            or not (0.0 <= float(c) <= 1e-2):
        raise ScientificError("INVALID_CLOCK_SIGMA", "clock_sigma_s must be a finite time in [0, 10 ms] or omitted.")
    return float(c)


def _check_speed(v) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float, np.floating, np.integer)) or not math.isfinite(float(v)):
        raise ScientificError("MISSING_PROPAGATION_SPEED", "A propagation speed (m/s) must be declared. It is never assumed.")
    v = float(v)
    if not (MIN_SPEED_M_S <= v <= MAX_SPEED_M_S):
        raise ScientificError("INVALID_PROPAGATION_SPEED",
                              f"Declared speed {v} m/s is outside the admissible range {MIN_SPEED_M_S}-{MAX_SPEED_M_S} m/s.")
    return v


def _not_computable(reason: str, code: str, extra: dict | None = None) -> dict:
    out = {"status": "NOT_COMPUTABLE", "decision": "NOT COMPUTABLE", "claim": None, "reason": reason,
           "reason_code": code, "estimate": None, "rules": None, "cloud": [], "assumptions": list(ASSUMPTIONS),
           "limitations": list(LIMITATIONS)}
    if extra:
        out.update(extra)
    return out


def localize(samples, fs, sensor_positions, *, units: str, frame: str, assumed_speed_m_s,
             bounds_min, bounds_max, band_hz=(300.0, 4000.0), window_half_s: float | None = None,
             clock_sigma_s: float | None = None,
             min_peak: float = MIN_PEAK, max_residual_m: float = MAX_RESIDUAL_M,
             min_depth_m: float = MIN_DEPTH_M, max_loo_m: float = MAX_LOO_DEVIATION_M) -> dict:
    """Inference entry point. Takes only observable inputs (waveforms, sensor positions, declared fs, units, frame,
    declared speed, search volume). It never receives ground truth.

    Invalid or insufficient evidence returns status NOT_COMPUTABLE with a reason code. It never returns a fabricated
    estimate. Malformed request structure is handled by the caller (HTTP 422)."""
    try:
        return _localize(samples, fs, sensor_positions, units=units, frame=frame, assumed_speed_m_s=assumed_speed_m_s,
                         bounds_min=bounds_min, bounds_max=bounds_max, band_hz=band_hz,
                         window_half_s=window_half_s, clock_sigma_s=clock_sigma_s, min_peak=min_peak,
                         max_residual_m=max_residual_m, min_depth_m=min_depth_m, max_loo_m=max_loo_m)
    except ScientificError as exc:
        return _not_computable(exc.message, exc.code)
    except (TypeError, ValueError, IndexError) as exc:
        return _not_computable(f"Invalid input: {exc}", "INVALID_INPUT")


def _localize(samples, fs, sensor_positions, *, units, frame, assumed_speed_m_s, bounds_min, bounds_max, band_hz,
              window_half_s, clock_sigma_s, min_peak, max_residual_m, min_depth_m, max_loo_m) -> dict:
    try:
        X, _ = waveform.validate_waveform(samples, None)
        lo_hz, hi_hz = float(band_hz[0]), float(band_hz[1])
        fs = waveform.validate_sampling_rate(fs, band_hi_hz=hi_hz)
        v = _check_speed(assumed_speed_m_s)
        pos_info = waveform.validate_positions(sensor_positions, units, frame)
        pos = pos_info["positions_m"]
        bmin = np.asarray(bounds_min, dtype=float)
        bmax = np.asarray(bounds_max, dtype=float)
        if bmin.shape != (3,) or bmax.shape != (3,) or not np.all(bmax > bmin):
            raise ScientificError("INVALID_BOUNDS", "bounds_min and bounds_max must be 3-vectors with max > min.")
        geom = waveform.geometry_check(pos, bmin, bmax)
        clock = _check_clock(clock_sigma_s)
    except ScientificError as exc:
        return _not_computable(exc.message, exc.code)

    pre = waveform.preprocess(X, fs, (lo_hz, hi_hz), window_half_s)
    base = {"sampling": {"fs_hz": fs, "band_hz": [lo_hz, hi_hz]}, "geometry": geom,
            "window": {k: pre[k] for k in ("start_s", "stop_s", "window_s") if k in pre} if pre["event"] else None,
            "event_peak_sta_lta": pre["peak_sta_lta"], "units": "m", "frame": pos_info["frame"],
            "assumed_speed_m_s": v}
    if not pre["event"]:
        return {**base, "status": "OK", "decision": "NO SOURCE", "claim": None,
                "reason": "No event exceeded the STA/LTA trigger. Absence of a detected event is not evidence that "
                          "no survivors are present.", "reason_code": "NO_EVENT",
                "estimate": None, "rules": None, "cloud": [], "tdoa": None,
                "assumptions": list(ASSUMPTIONS), "limitations": list(LIMITATIONS)}

    Xw = pre["filtered"]  # already band-passed; GCC-PHAT is applied on the event window
    pairs = _pairs(Xw, fs, pos, v, (lo_hz, hi_hz))
    valid = [p for p in pairs if p["peak"] >= min_peak]
    max_peak = max(p["peak"] for p in pairs)
    tdoa_info = {"pairs": pairs, "valid_pairs": len(valid), "min_peak": min_peak, "max_peak": max_peak}
    if max_peak < min_peak:
        return {**base, "status": "OK", "decision": "NO SOURCE", "claim": None,
                "reason": f"No coherent cross-sensor signal (max GCC-PHAT peak {max_peak:.3f} < {min_peak}).",
                "reason_code": "NO_COHERENT_SIGNAL", "estimate": None, "rules": None, "cloud": [],
                "tdoa": tdoa_info, "assumptions": list(ASSUMPTIONS), "limitations": list(LIMITATIONS)}
    if len(valid) < MIN_VALID_PAIRS or pos.shape[0] < 6:
        return _not_computable(f"Insufficient evidence: {len(valid)} valid pairs (need {MIN_VALID_PAIRS}) and "
                               f"{pos.shape[0]} sensors (need 6 for the leave-one-sensor-out rule).",
                               "INSUFFICIENT_EVIDENCE", {"tdoa": tdoa_info, **base})

    # R1 limit: a declared clock accuracy sigma_clock gives a pair-difference path error of sqrt(2) * sigma_clock * v.
    # The limit is the larger of the fixed floor and 3 such sigmas. Without a declared clock, the floor applies.
    r1_limit = max_residual_m if clock is None else max(max_residual_m, 3.0 * math.sqrt(2.0) * clock * v)

    full = _search(pos, valid, v, bmin, bmax)
    x_hat = full["x"]
    cost = full["cost_s2"]
    rms_s = math.sqrt(max(cost, 0.0))
    rms_m = rms_s * v

    # uncertainty: likelihood over the coarse grid, sigma = max(residual RMS, one sample period)
    sigma = max(rms_s, 1.0 / fs, clock or 0.0)
    L = np.exp(-0.5 * (full["coarse_cost"] - full["coarse_cost"].min()) / (sigma * sigma))
    w = L / L.sum()
    grid = full["coarse_grid"]
    mean = (w[:, None] * grid).sum(axis=0)
    std = np.sqrt((w[:, None] * (grid - mean) ** 2).sum(axis=0))
    top = np.argsort(-L)[:CLOUD_POINTS]
    cloud = [{"x_m": round(float(grid[i, 0]), 3), "y_m": round(float(grid[i, 1]), 3),
              "z_m": round(float(grid[i, 2]), 3), "likelihood": float(L[i] / L.max())} for i in top]

    # leave-one-sensor-out stability (R3)
    loo_dev = []
    for i in range(pos.shape[0]):
        keep = [p for p in valid if p["p"] != i and p["q"] != i]
        if len(keep) < 3:
            continue
        keep_idx = [k for k in range(pos.shape[0]) if k != i]
        remap = {old: new for new, old in enumerate(keep_idx)}
        pairs_r = [{**p, "p": remap[p["p"]], "q": remap[p["q"]]} for p in keep]
        est_i = _local_search(pos[keep_idx], pairs_r, v, full["x"], LOO_HALF_WINDOW_M)
        loo_dev.append(float(np.linalg.norm(est_i - x_hat)))
    loo_max = max(loo_dev) if loo_dev else None

    z_plane = float(pos[:, 2].mean())
    depth = z_plane - float(x_hat[2])
    edge_ok = bool(np.all(x_hat >= bmin + EDGE_MARGIN_M) and np.all(x_hat <= bmax - EDGE_MARGIN_M))
    rules = {
        "R1_residual": {"passed": rms_m <= r1_limit, "rms_residual_m": rms_m, "limit_m": r1_limit,
                        "declared_clock_sigma_s": clock},
        "R2_buried_inside_volume": {"passed": edge_ok and depth >= min_depth_m, "inside_volume_with_margin": edge_ok,
                                    "depth_below_sensor_plane_m": depth, "min_depth_m": min_depth_m,
                                    "edge_margin_m": EDGE_MARGIN_M},
        "R3_leave_one_sensor_out": {"passed": (loo_max is not None and loo_max <= max_loo_m),
                                    "max_deviation_m": loo_max, "limit_m": max_loo_m, "estimates": len(loo_dev)},
    }
    estimate = {"x_m": float(x_hat[0]), "y_m": float(x_hat[1]), "z_m": float(x_hat[2]),
                "sigma_m": {"x": float(std[0]), "y": float(std[1]), "z": float(std[2])},
                "residual_rms_s": rms_s, "residual_rms_m": rms_m,
                "depth_below_sensor_plane_m": depth, "loo_max_deviation_m": loo_max}
    if all(r["passed"] for r in rules.values()):
        decision = "SURVIVOR CANDIDATE"
        reason = "Coherent TDOA evidence is consistent with one buried point source inside the search volume."
        code = "CANDIDATE_CONSISTENT"
    else:
        failed = [k for k, r in rules.items() if not r["passed"]]
        decision = "DECOY REJECTED"
        reason = "Failed physics rules: " + ", ".join(failed) + "."
        code = "RULES_FAILED"
    return {**base, "status": "OK", "decision": decision, "reason_code": code, "reason": reason,
            "claim": CLAIM if decision == "SURVIVOR CANDIDATE" else None,
            "estimate": estimate, "rules": rules, "cloud": cloud, "tdoa": tdoa_info,
            "thresholds": {"min_peak": min_peak, "min_valid_pairs": MIN_VALID_PAIRS, "max_residual_m": max_residual_m,
                           "r1_limit_m": r1_limit, "declared_clock_sigma_s": clock,
                           "min_depth_m": min_depth_m, "max_loo_m": max_loo_m, "coarse_step_m": COARSE_STEP_M,
                           "fine_step_m": FINE_STEP_M},
            "assumptions": list(ASSUMPTIONS) + list(geom.get("assumptions", [])) + list(pos_info["assumptions"]),
            "limitations": list(LIMITATIONS)}


def _pairs(Xw, fs, pos, v, band):
    # |tau| is bounded by d / MIN_SPEED_M_S (the slowest admissible speed), not by the assumed speed.
    return gcc.pairwise_tdoa(Xw, fs, pos, v_min=MIN_SPEED_M_S, band=band)


ELIGIBLE_SCALE_STATUSES = ("OPERATOR_ESTIMATED", "SYNTHETIC_BENCHMARK")


def route_target_eligibility(result: dict, scene: dict | None, frame: str | None) -> dict:
    """Whether a candidate may be offered as a route target or drawn in the 3-D viewport.

    Eligible only when ALL hold: the decision is SURVIVOR CANDIDATE; the sensor frame names the scene's identity
    ('scene:<scene_id>'); the scene is metric (its scale is operator-estimated or a synthetic benchmark); the candidate
    lies inside the scene's bounds. Otherwise the reasons are listed. A candidate is never a survivor confirmation.
    """
    reasons = []
    if result.get("decision") != "SURVIVOR CANDIDATE":
        reasons.append(f"decision is '{result.get('decision')}', not SURVIVOR CANDIDATE")
    if scene is None:
        reasons.append("no scene supplied, so the coordinate frame cannot be bound to a scene")
    else:
        sid = scene.get("scene_id")
        if frame != f"scene:{sid}":
            reasons.append(f"sensor frame '{frame}' does not name scene '{sid}'")
        scale = (scene.get("scale") or {}).get("status")
        if scale not in ELIGIBLE_SCALE_STATUSES:
            reasons.append(f"scene scale '{scale}' is not metric")
        if scene.get("units") not in (None, "m", "metre", "meter", "metres", "meters"):
            reasons.append(f"scene units '{scene.get('units')}' are not metres")
        est = result.get("estimate")
        if est is not None:
            bounds = _scene_bounds(scene)
            if bounds is None:
                reasons.append("scene bounds are unavailable")
            else:
                bmin, bmax = bounds
                p = np.array([est["x_m"], est["y_m"], est["z_m"]])
                if np.any(p < bmin) or np.any(p > bmax):
                    reasons.append("candidate lies outside the scene bounds")
    return {"eligible": not reasons, "reasons": reasons,
            "note": "Eligibility is a coordinate-compatibility check only. It is not a rescue confirmation."}


def _scene_bounds(scene: dict):
    """Union of object bounding boxes from a structural scene contract, in metres. None if unavailable."""
    objs = scene.get("objects") or []
    lo, hi = [], []
    for o in objs:
        c, d = o.get("position"), o.get("dimensions")
        if not c or not d or len(c) != 3 or len(d) != 3:
            continue
        c = np.asarray(c, dtype=float)
        d = np.asarray(d, dtype=float)
        lo.append(c - d / 2.0)
        hi.append(c + d / 2.0)
    if not lo:
        return None
    return np.min(lo, axis=0), np.max(hi, axis=0)
