"""Rule-gated detection decision. No trained model is invented or claimed."""

from __future__ import annotations

import numpy as np


def evaluate(channels: np.ndarray, fs: float, estimate: dict,
             tdoas: list[dict] | None = None,
             subset_spreads: list[float] | None = None) -> tuple[str, str, dict]:
    channels = np.asarray(channels, dtype=float)
    if channels.size == 0 or channels.shape[-1] < 16:
        return "NOT_COMPUTABLE", "Insufficient waveform samples", {}
    rms = float(np.sqrt(np.mean(channels**2)))
    peak = float(np.max(np.abs(channels)))
    residual = float(estimate["residual_rms_s"])

    r1 = residual < 5e-4
    closure_errors = []
    delay_map = {(int(row["p"]), int(row["q"])): float(row["tau_s"]) for row in (tdoas or [])}
    sensor_ids = sorted({idx for pair in delay_map for idx in pair})
    for i in sensor_ids:
        for j in sensor_ids:
            for k in sensor_ids:
                if i < j < k and (i, j) in delay_map and (j, k) in delay_map and (i, k) in delay_map:
                    closure_errors.append(delay_map[i, j] + delay_map[j, k] - delay_map[i, k])
    closure_rms = float(np.sqrt(np.mean(np.square(closure_errors)))) if closure_errors else None
    r2 = closure_rms is not None and closure_rms <= 3.0 / fs
    spread = max(subset_spreads) if subset_spreads else None
    r3 = spread is not None and spread < 1.0
    spectrum = np.abs(np.fft.rfft(channels.mean(axis=0)))
    freqs = np.fft.rfftfreq(channels.shape[-1], d=1 / fs)
    band = (freqs >= 100) & (freqs <= min(4000, fs / 2))
    band_power = np.square(spectrum[band]) + 1e-12
    # R4 "not harmonic": reject when a few narrow peaks carry most of the in-band energy (generator,
    # pump or motor tones). Spectral flatness was used before, but it also rejected clean impulsive
    # taps, whose smooth low-pass spectrum is not flat; it measured noise-likeness, not tonality.
    if band_power.size:
        k = max(3, int(0.01 * band_power.size))
        tonal_share = float(np.sort(band_power)[-k:].sum() / band_power.sum())
    else:
        tonal_share = 1.0
    r4 = tonal_share < 0.5  # ASSUMPTION: provisional threshold, not calibrated on field recordings
    solver_disagreement = estimate.get("solver_disagreement_m")
    r5 = solver_disagreement is not None and float(solver_disagreement) <= 1.0

    rules = {
        "R1_residual": bool(r1),
        "R2_closure": bool(r2),
        "R3_subset_stable": bool(r3),
        "R4_not_harmonic": bool(r4),
        "R5_solver_agree": bool(r5),
    }
    if peak < 1e-6 or rms < 1e-7:
        return "NO_SOURCE", "No measurable source signal above the local noise floor", rules
    if closure_rms is None or spread is None or solver_disagreement is None:
        return "NOT_COMPUTABLE", "TDOA closure, subset stability, or independent grid agreement was unavailable", rules
    if not all(rules.values()):
        failed = [key for key, passed in rules.items() if not passed]
        return "DECOY_REJECTED", f"Physics/rule gate rejected: {', '.join(failed)}", rules
    return "SURVIVOR_CANDIDATE", "R1-R5 rule gate passed", rules
