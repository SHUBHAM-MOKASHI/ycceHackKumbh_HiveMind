"""GCC-PHAT time-delay estimation with sub-sample refinement (numpy only).

Sign convention: ``gcc_phat(x, y, ...)`` returns ``tau`` such that ``y(t) ~ x(t - tau)``, i.e. ``y`` is delayed
by ``tau`` relative to ``x``. For a pair (p, q) the TDOA is ``tau_pq = t_q - t_p`` (arrival at q minus arrival at p).
"""

from __future__ import annotations

import numpy as np

SIGNAL_BIN_REL_DB = -20.0  # bins weaker than this (relative to the strongest in-band bin) are excluded


def _next_pow2(n: int) -> int:
    return 1 << int(max(1, n - 1)).bit_length()


def gcc_phat(x: np.ndarray, y: np.ndarray, fs: float, max_tau: float,
             band: tuple[float, float], upsample: int = 16) -> tuple[float, float]:
    """Return (tau_s, peak_height).

    peak_height is the PHAT correlation peak, normalised so that a perfectly coherent pair gives ~1 and an
    uncorrelated pair gives ~0. Sub-sample refinement: the cross-spectrum is zero-padded by ``upsample`` before
    the inverse FFT, then a parabolic fit is applied to the three samples around the peak.
    """
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if x.shape != y.shape or x.ndim != 1:
        raise ValueError("x and y must be 1-D arrays of equal length")
    n = x.size
    nfft = _next_pow2(2 * n)
    X = np.fft.rfft(x, nfft)
    Y = np.fft.rfft(y, nfft)
    cross = Y * np.conj(X)
    mag = np.abs(cross)
    freqs = np.fft.rfftfreq(nfft, d=1.0 / fs)
    lo, hi = band
    in_band = (freqs >= lo) & (freqs <= hi)
    # PHAT gives every bin unit weight, so bins with negligible signal would be driven by noise. Keep only bins whose
    # cross-spectrum magnitude is within SIGNAL_BIN_REL_DB of the strongest in-band bin.
    strongest = float(mag[in_band].max()) if in_band.any() else 0.0
    if strongest <= 0.0:
        return float("nan"), 0.0
    usable = in_band & (mag >= strongest * 10.0 ** (SIGNAL_BIN_REL_DB / 20.0))
    n_bins = int(usable.sum())
    if n_bins == 0:
        return float("nan"), 0.0
    R = np.where(usable, cross / np.maximum(mag, 1e-300), 0.0)  # PHAT weighting on the usable bins

    nup = nfft * upsample
    Rp = np.zeros(nup // 2 + 1, dtype=complex)
    Rp[: R.size] = R
    r = np.fft.irfft(Rp, nup)  # lag resolution 1 / (upsample * fs)
    max_lag = int(np.floor(max_tau * fs * upsample))
    max_lag = min(max_lag, nup // 2 - 2)
    if max_lag < 1:
        return 0.0, 0.0
    lags = np.concatenate([np.arange(0, max_lag + 1), np.arange(-max_lag, 0)])
    idx = lags % nup
    vals = r[idx]
    k_best = int(np.argmax(vals))
    k = int(lags[k_best])
    i_peak = k % nup
    y0 = r[(i_peak - 1) % nup]
    y1 = r[i_peak]
    y2 = r[(i_peak + 1) % nup]
    denom = y0 - 2.0 * y1 + y2
    delta = 0.5 * (y0 - y2) / denom if abs(denom) > 1e-15 else 0.0
    delta = float(np.clip(delta, -0.5, 0.5))
    tau = (k + delta) / (fs * upsample)
    # irfft scales by 1/nup and each in-band bin contributes twice (Hermitian), so a perfectly coherent pair
    # gives y1 = 2 * n_bins / nup. Normalising by that makes peak_height ~1 for coherent signals, ~0 otherwise.
    peak = float(y1 * nup / (2.0 * n_bins))
    return float(tau), max(0.0, peak)


def pairwise_tdoa(X: np.ndarray, fs: float, sensor_pos: np.ndarray, v_min: float,
                  band: tuple[float, float], upsample: int = 16) -> list[dict]:
    """All pairs p < q. Each entry: {p, q, tau_s, peak}. tau_s = t_q - t_p. |tau| is limited to d_pq / v_min."""
    X = np.asarray(X, dtype=float)
    pos = np.asarray(sensor_pos, dtype=float)
    n = X.shape[0]
    out = []
    for p in range(n):
        for q in range(p + 1, n):
            d = float(np.linalg.norm(pos[q] - pos[p]))
            tau, peak = gcc_phat(X[p], X[q], fs, d / v_min, band, upsample)
            out.append({"p": p, "q": q, "tau_s": tau, "peak": peak, "max_tau_s": d / v_min})
    return out
