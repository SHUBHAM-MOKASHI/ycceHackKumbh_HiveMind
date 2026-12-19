"""Transparent multilateration and bounded 3-D grid search."""

from __future__ import annotations

import numpy as np
from scipy.optimize import least_squares


def locate(channels: np.ndarray, fs: float, positions: np.ndarray,
           tdoas: list[dict], bounds: dict | None = None,
           velocity_mps: float | None = None, make_cloud: bool = True) -> dict:
    positions = np.asarray(positions, dtype=float)
    if len(positions) < 3:
        raise ValueError("at least 3 sensor positions are required")
    if bounds:
        lo = np.asarray(bounds["min"], dtype=float)
        hi = np.asarray(bounds["max"], dtype=float)
    else:
        lo = positions.min(axis=0)
        hi = positions.max(axis=0)
        horizontal_margin = max(float(np.ptp(positions[:, :2], axis=0).max()) * 0.5, 2.0)
        lo[:2] -= horizontal_margin
        hi[:2] += horizontal_margin
        lo[2] = 0.0
        hi[2] = max(float(positions[:, 2].max()), 8.0)
    lo = lo.copy()
    hi = hi.copy()
    lo[2] = max(0.0, lo[2])
    if np.allclose(lo, hi):
        hi = lo + 1.0

    observations = []
    for row in tdoas:
        i, j = int(row["p"]), int(row["q"])
        observations.append((i, j, float(row["tau_s"]), float(row["peak"])))
    if not observations:
        raise ValueError("no pairwise delay observations")

    def residual(p):
        point = p[:3]
        velocity = p[3] if velocity_mps is None else velocity_mps
        vals = []
        weights = []
        for i, j, tau, peak in observations:
            predicted = (np.linalg.norm(positions[j] - point) - np.linalg.norm(positions[i] - point)) / velocity
            vals.append(predicted - tau)
            weights.append(max(0.05, peak))
        vals = np.asarray(vals)
        weights = np.asarray(weights)
        return vals * weights

    center = (lo + hi) / 2.0
    p0 = np.array([center[0], center[1], max(0.2, center[2]), 3000.0])
    lower = np.array([lo[0], lo[1], lo[2], 300.0])
    upper = np.array([hi[0], hi[1], max(20.0, hi[2]), 5000.0])
    if velocity_mps is not None:
        p0 = p0[:3]
        lower = lower[:3]
        upper = upper[:3]
    starts = [p0]
    for fx in (0.25, 0.75):
        for fy in (0.25, 0.75):
            for fz in (0.25, 0.75):
                start = np.array([
                    lo[0] + fx * (hi[0] - lo[0]),
                    lo[1] + fy * (hi[1] - lo[1]),
                    lo[2] + fz * (hi[2] - lo[2]),
                    p0[3] if velocity_mps is None else velocity_mps,
                ])
                starts.append(start if velocity_mps is None else start[:3])
    candidates = [
        least_squares(residual, start, bounds=(lower, upper), loss="huber", max_nfev=500)
        for start in starts
    ]
    fit = min(candidates, key=lambda candidate: float(np.dot(residual(candidate.x), residual(candidate.x))))
    point = fit.x[:3]
    velocity = float(fit.x[3]) if velocity_mps is None else float(velocity_mps)
    residual_rms = float(np.sqrt(np.mean(np.square(residual(fit.x)))))

    if not make_cloud:
        return {
            "pos": point.tolist(),
            "velocity_mps": velocity,
            "residual_rms_s": residual_rms,
            "cloud": [],
            "solver_disagreement_m": None,
        }

    span = np.maximum(hi - lo, 0.5)
    step = max(float(min(span) / 8.0), 0.1)
    axis_lo = np.maximum(lo, point - span * 0.25)
    axis_hi = np.minimum(hi, point + span * 0.25)
    cloud = []
    xs = np.arange(axis_lo[0], axis_hi[0] + step * 0.5, step)
    ys = np.arange(axis_lo[1], axis_hi[1] + step * 0.5, step)
    zs = np.arange(axis_lo[2], axis_hi[2] + step * 0.5, step)
    raw = []
    for x in xs:
        for y in ys:
            for z in zs:
                q = np.array([x, y, z])
                err = []
                for i, j, tau, peak in [(r["p"], r["q"], r["tau_s"], r["peak"]) for r in tdoas]:
                    predicted = (np.linalg.norm(positions[j] - q) - np.linalg.norm(positions[i] - q)) / velocity
                    err.append(((predicted - tau) * max(0.05, peak)) ** 2)
                raw.append((q, float(np.mean(err))))
    if raw:
        err = np.array([v for _, v in raw])
        weights = np.exp(-0.5 * (err / (np.percentile(err, 25) + 1e-12)))
        weights /= weights.max() + 1e-12
        cloud = [[float(q[0]), float(q[1]), float(q[2]), float(w)] for (q, _), w in zip(raw, weights)]
        cloud = sorted(cloud, key=lambda row: row[3], reverse=True)[:5000]

    grid_pos = np.asarray(cloud[0][:3], dtype=float) if cloud else point
    return {
        "pos": point.tolist(),
        "velocity_mps": velocity,
        "residual_rms_s": residual_rms,
        "cloud": cloud,
        "solver_disagreement_m": float(np.linalg.norm(grid_pos - point)),
    }


def subset_position_spreads(positions: np.ndarray, tdoas: list[dict], estimate: dict,
                            bounds: dict | None = None) -> list[float]:
    """Leave-one-sensor-out position differences with fitted wave speed held fixed."""
    positions = np.asarray(positions, dtype=float)
    if len(positions) < 4:
        return []
    results = []
    for omitted in range(len(positions)):
        keep = [i for i in range(len(positions)) if i != omitted]
        remap = {old: new for new, old in enumerate(keep)}
        rows = [
            {"p": remap[row["p"]], "q": remap[row["q"]], "tau_s": row["tau_s"], "peak": row["peak"]}
            for row in tdoas if row["p"] in remap and row["q"] in remap
        ]
        if len(rows) < 3:
            continue
        subset = locate(
            np.zeros((len(keep), 8)),
            1.0,
            positions[keep],
            rows,
            bounds=bounds,
            velocity_mps=float(estimate["velocity_mps"]),
            make_cloud=False,
        )
        results.append(np.asarray(subset["pos"], dtype=float))
    if len(results) < 2:
        return []
    return [
        float(np.linalg.norm(results[i] - results[j]))
        for i in range(len(results))
        for j in range(i + 1, len(results))
    ]
