"""Band-limited GCC-PHAT with sub-sample peak refinement."""

from __future__ import annotations

import numpy as np
from scipy import signal


def gcc_phat(reference: np.ndarray, delayed: np.ndarray, fs: float,
             max_tau_s: float, band: tuple[float, float] = (100.0, 4000.0),
             upsample: int = 16) -> tuple[float, float]:
    x = np.asarray(reference, dtype=float).reshape(-1)
    y = np.asarray(delayed, dtype=float).reshape(-1)
    n = max(len(x), len(y))
    if n < 64:
        raise ValueError("waveforms must contain at least 64 samples")
    if fs <= 200:
        raise ValueError("sample rate must exceed 200 Hz")
    x = signal.resample(x, n)
    y = signal.resample(y, n)
    nyq = fs / 2.0
    lo = max(1.0, min(band[0], nyq * 0.99))
    hi = max(lo + 1.0, min(band[1], nyq * 0.99))
    if hi <= lo:
        return 0.0, 0.0
    sos = signal.butter(4, [lo, hi], btype="bandpass", fs=fs, output="sos")
    x = signal.sosfiltfilt(sos, x)
    y = signal.sosfiltfilt(sos, y)
    if upsample < 1:
        raise ValueError("upsample must be a positive integer")
    max_lag = min(n - 1, int(np.ceil(max_tau_s * fs)))

    def peak_lag(correlation: np.ndarray, lags: np.ndarray, search_limit: int) -> tuple[float, float]:
        mask = np.abs(lags) <= search_limit
        local = correlation[mask]
        local_lags = lags[mask]
        peak_idx = int(np.argmax(np.abs(local)))
        lag = float(local_lags[peak_idx])
        if 0 < peak_idx < len(local) - 1:
            y0, y1, y2 = local[peak_idx - 1:peak_idx + 2]
            denom = y0 - 2 * y1 + y2
            if abs(denom) > 1e-12:
                lag += float((y0 - y2) / (2 * denom))
        local_rms = float(np.sqrt(np.mean(np.square(local))) + 1e-12)
        quality = float(abs(local[peak_idx]) / local_rms)
        return lag, quality

    raw_corr = signal.correlate(x, y, mode="full", method="fft")
    raw_lags = signal.correlation_lags(len(x), len(y), mode="full")
    raw_lag, raw_quality = peak_lag(raw_corr, raw_lags, max_lag)

    size = 2 ** int(np.ceil(np.log2(2 * n)))
    cross = np.fft.rfft(x, size) * np.conj(np.fft.rfft(y, size))
    cross /= np.maximum(np.abs(cross), 1e-12)
    phat_corr = np.fft.irfft(cross, size)
    phat_corr = signal.resample(phat_corr, size * upsample)
    max_lag_up = max_lag * upsample
    phat_local = np.concatenate((phat_corr[-max_lag_up:] if max_lag_up else np.array([]),
                                 phat_corr[:max_lag_up + 1]))
    phat_lags_up = np.arange(-max_lag_up, max_lag_up + 1)
    phat_lag_up, phat_quality = peak_lag(phat_local, phat_lags_up, max_lag_up)
    phat_lag = phat_lag_up / upsample

    # PHAT can amplify uncorrelated noise. Prefer the amplitude correlation when its peak
    # disagrees by more than one sample; the rule gate will reject inconsistent pairs.
    disagreement = abs(raw_lag - phat_lag)
    selected_lag = raw_lag if disagreement > 1.0 else phat_lag
    quality = min(raw_quality, phat_quality) if disagreement > 1.0 else max(raw_quality, phat_quality)
    confidence = quality / (quality + 1.0)
    # Positive tau means sensor q (the delayed argument) arrived after sensor p.
    return float(-selected_lag / fs), float(np.clip(confidence, 0.0, 1.0))


def pairwise_tdoa(channels: np.ndarray, fs: float, positions: np.ndarray,
                  v_min_mps: float = 300.0) -> list[dict]:
    channels = np.asarray(channels, dtype=float)
    positions = np.asarray(positions, dtype=float)
    if channels.ndim != 2 or channels.shape[0] != len(positions):
        raise ValueError("channels must have shape (sensor_count, sample_count)")
    if channels.shape[1] >= int(fs * 0.03):
        window = min(channels.shape[1], max(64, int(round(fs * 0.03))))
        energy = np.mean(np.square(channels), axis=0)
        score = np.convolve(energy, np.ones(window) / window, mode="same")
        center = int(np.argmax(score))
        start = max(0, min(channels.shape[1] - window, center - window // 2))
        channels = channels[:, start:start + window]
    out = []
    for i in range(len(positions)):
        for j in range(i + 1, len(positions)):
            max_tau = float(np.linalg.norm(positions[i] - positions[j]) / v_min_mps)
            tau, peak = gcc_phat(channels[i], channels[j], fs, max_tau)
            out.append({"p": i, "q": j, "tau_s": tau, "peak": peak})
    return out
