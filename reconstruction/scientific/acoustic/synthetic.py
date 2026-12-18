"""SYNTHETIC forward model for benchmarking. Ground truth is returned separately and is never passed to inference.

Forward model (deliberately richer than the inverse, to avoid an inverse crime):
  * two-layer velocity field: top layer (rubble / water) of thickness H at v1, concrete below at v2. Straight-ray
    travel time through the layers is exact for a horizontal interface;
  * Ricker knock wavelet (f0 = 1000 Hz) with fractional-sample arrival times;
  * geometric spreading 1/r (normalised to the nearest sensor);
  * per-sensor clock jitter (sigma 50 us) and reported-position jitter (sigma 2 cm, applied to the reported
    positions only; the truth stays at the true positions);
  * white Gaussian noise at a stated SNR, measured on the signal-bearing samples of each sensor.

Decoy kinds:
  * 'diffuse'            independent bursts at each sensor (no common source)      -> should be rejected
  * 'surface_generator'  coherent harmonic comb at 0.2 m depth                     -> should be rejected (not buried)
  * 'buried_generator'   coherent harmonic comb at depth, physically consistent     -> passes physics (limitation)
"""

from __future__ import annotations

import numpy as np

FS = 48_000.0
DURATION_S = 1.0
TRUE_LAYER_H_M = 1.5
TRUE_V1_M_S = 1600.0    # top layer (rubble / water-saturated)
TRUE_V2_M_S = 3500.0    # concrete below
FRAME = "scene:SYNTH-ACOUSTIC"
F0_HZ = 1000.0
SENSOR_JITTER_M = 0.02
CLOCK_JITTER_S = 50e-6
SENSOR_XY = np.array([[-2, -2], [2, -2], [-2, 2], [2, 2], [-2, 0], [2, 0], [0, -2], [0, 2]], dtype=float)


def sensors(half_aperture_m: float = 4.0) -> np.ndarray:
    """Surface array. The plan requires the aperture to be at least as wide as the expected depth (8 m), so the
    default half-aperture is 4 m (an 8 m array). 2 m is the earlier, too-narrow layout kept for comparison."""
    xy = SENSOR_XY * (half_aperture_m / 2.0)
    return np.column_stack([xy, np.zeros(xy.shape[0])])


def travel_time(src: np.ndarray, rec: np.ndarray, homogeneous_v: float | None = None) -> float:
    """Exact straight-ray time through the two-layer field (or a homogeneous field when homogeneous_v is given).
    src is below the surface (z < 0)."""
    L = float(np.linalg.norm(src - rec))
    if homogeneous_v is not None:
        return L / homogeneous_v
    depth = float(-src[2])
    frac1 = min(TRUE_LAYER_H_M, depth) / depth
    return L * (frac1 / TRUE_V1_M_S + (1.0 - frac1) / TRUE_V2_M_S)


def _ricker(t: np.ndarray, f0: float) -> np.ndarray:
    a = (np.pi * f0 * t) ** 2
    return (1.0 - 2.0 * a) * np.exp(-a)


def _comb(t: np.ndarray, f_fire: float = 50.0) -> np.ndarray:
    out = np.zeros_like(t)
    for k in range(6, 81):
        out += np.cos(2 * np.pi * k * f_fire * t) / k
    env = np.exp(-0.5 * ((t - 0.25) / 0.2) ** 2)
    return out * env


def make_case(seed: int, kind: str = "knock", depth_m: float | None = None, snr_db: float = -5.0,
              n_samples: int = int(FS * DURATION_S), homogeneous_v: float | None = None,
              clock_sigma_s: float = CLOCK_JITTER_S, taps: int = 1, tap_interval_s: float = 0.2,
              sensor_jitter_m: float = SENSOR_JITTER_M, half_aperture_m: float = 4.0):
    """Returns (inference_inputs, truth). inference_inputs contains only observables.

    homogeneous_v: if given, the truth uses one homogeneous speed (a control case, not the default forward model).
    clock_sigma_s: per-sensor clock jitter (truth-side). taps: number of knock impacts (a tap train for taps > 1).
    """
    rng = np.random.default_rng(seed)
    rec = sensors(half_aperture_m)
    n = rec.shape[0]
    t = np.arange(n_samples) / FS
    if kind == "knock":
        depth = float(depth_m if depth_m is not None else rng.uniform(2.0, 8.0))
        xy = rng.uniform(-1.5, 1.5, size=2)
        src = np.array([xy[0], xy[1], -depth])
    elif kind == "surface_generator":
        depth = 0.2
        xy = rng.uniform(-1.5, 1.5, size=2)
        src = np.array([xy[0], xy[1], -depth])
    elif kind == "buried_generator":
        depth = float(depth_m if depth_m is not None else rng.uniform(2.0, 8.0))
        xy = rng.uniform(-1.5, 1.5, size=2)
        src = np.array([xy[0], xy[1], -depth])
    elif kind == "diffuse":
        depth = None
        src = None
    else:
        raise ValueError(f"unknown kind {kind}")

    X = np.zeros((n, n_samples))
    arrivals = np.zeros(n)
    clock = rng.normal(0.0, clock_sigma_s, size=n)  # per-sensor clock offset (truth-side)
    if kind == "diffuse":
        for i in range(n):
            t0 = rng.uniform(0.2, 0.8)
            arrivals[i] = t0 + clock[i]
            X[i] = rng.uniform(0.6, 1.0) * _ricker(t - arrivals[i], F0_HZ)
    else:
        dist = np.linalg.norm(src - rec, axis=1)
        amp = dist.min() / dist  # geometric spreading, normalised to the nearest sensor
        t_src = 0.3
        for i in range(n):
            arrivals[i] = t_src + travel_time(src, rec[i], homogeneous_v) + clock[i]
            if kind == "knock":
                wave = sum(_ricker(t - arrivals[i] - j * tap_interval_s, F0_HZ) for j in range(max(1, taps)))
            else:  # both generators
                wave = _comb(t - arrivals[i])
            X[i] = amp[i] * wave

    # white Gaussian noise at the requested SNR, measured on each sensor's signal-bearing samples
    for i in range(n):
        s_i = X[i]
        peak = float(np.max(np.abs(s_i)))
        mask = np.abs(s_i) > 0.01 * max(peak, 1e-30)
        p_sig = float(np.mean(s_i[mask] ** 2)) if mask.any() else 1.0
        sigma = np.sqrt(p_sig / (10 ** (snr_db / 10.0)))
        X[i] = s_i + rng.normal(0.0, sigma, size=n_samples)

    reported = rec + rng.normal(0.0, sensor_jitter_m, size=rec.shape)
    inference_inputs = {"samples": X, "fs": FS, "sensor_positions": reported.tolist(), "units": "m", "frame": FRAME}
    truth = {"kind": kind, "source_pos_m": None if src is None else src.tolist(), "depth_m": depth,
             "snr_db": snr_db, "arrivals_s": arrivals.tolist(), "true_layers": {"H_m": TRUE_LAYER_H_M,
             "v1_m_s": TRUE_V1_M_S, "v2_m_s": TRUE_V2_M_S}, "homogeneous_v_m_s": homogeneous_v,
             "clock_sigma_s": clock_sigma_s, "sensor_jitter_m": sensor_jitter_m, "half_aperture_m": half_aperture_m,
             "taps": taps, "seed": seed}
    return inference_inputs, truth
