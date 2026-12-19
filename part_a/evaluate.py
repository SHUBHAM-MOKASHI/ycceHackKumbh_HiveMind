"""Reproducible synthetic smoke benchmark for the local Part A pipeline.

This simplified direct-path benchmark is for regression checks only; it is not field or
blind-file calibration and must not be used to claim real-world recall or false-alarm rates.
"""

from __future__ import annotations

import argparse
import json
from time import perf_counter

import numpy as np

from part_a.decoy import evaluate
from part_a.locate import locate, subset_position_spreads
from part_a.tdoa import pairwise_tdoa

FS = 48_000
VELOCITY_MPS = 3_000.0
SENSOR_POSITIONS = np.array([
    [0.0, 0.0, 4.0],
    [4.0, 0.0, 4.0],
    [0.0, 4.0, 4.0],
    [4.0, 4.0, 4.0],
    [2.0, 0.0, 4.0],
    [2.0, 4.0, 4.0],
])
SEARCH_BOUNDS = {"min": [0.0, 0.0, 0.0], "max": [4.0, 4.0, 4.0]}


def _case(rng: np.random.Generator, snr_db: float) -> tuple[np.ndarray, np.ndarray]:
    source = np.array([rng.uniform(0.6, 3.4), rng.uniform(0.6, 3.4), rng.uniform(0.5, 2.0)])
    distances = np.linalg.norm(SENSOR_POSITIONS - source, axis=1)
    delays = distances / VELOCITY_MPS
    n_samples = 4096
    t = np.arange(n_samples) / FS
    channels = []
    for delay in delays:
        center = 0.01 + delay
        local_t = t - center
        pulse = np.exp(-0.5 * (local_t / 0.00025) ** 2)
        signal_rms = float(np.sqrt(np.mean(pulse**2)))
        noise_rms = signal_rms / (10 ** (snr_db / 20))
        channels.append(pulse + rng.normal(0.0, noise_rms, n_samples))
    return source, np.asarray(channels)


def _decoy_case(rng: np.random.Generator, kind: str) -> np.ndarray:
    n_samples = 4096
    if kind == "noise":
        return rng.normal(0.0, 0.1, (len(SENSOR_POSITIONS), n_samples))
    t = np.arange(n_samples) / FS
    phases = rng.uniform(-0.02, 0.02, len(SENSOR_POSITIONS))
    return np.asarray([
        np.sin(2 * np.pi * 1400 * t + phase) + rng.normal(0.0, 0.01, n_samples)
        for phase in phases
    ])


def run(trials: int = 20, snr_db: float = -5.0, seed: int = 20261219) -> dict:
    if trials < 1:
        raise ValueError("trials must be positive")
    rng = np.random.default_rng(seed)
    errors = []
    decisions: dict[str, int] = {}
    decoy_decisions = {"noise": {}, "generator_tone": {}}
    started = perf_counter()
    for _ in range(trials):
        source, channels = _case(rng, snr_db)
        tdoas = pairwise_tdoa(channels, FS, SENSOR_POSITIONS)
        estimate = locate(channels, FS, SENSOR_POSITIONS, tdoas, bounds=SEARCH_BOUNDS)
        spreads = subset_position_spreads(SENSOR_POSITIONS, tdoas, estimate, bounds=SEARCH_BOUNDS)
        decision, _, _ = evaluate(channels, FS, estimate, tdoas=tdoas, subset_spreads=spreads)
        decisions[decision] = decisions.get(decision, 0) + 1
        errors.append(float(np.linalg.norm(np.asarray(estimate["pos"]) - source)))
        for kind in decoy_decisions:
            negative = _decoy_case(rng, kind)
            neg_tdoas = pairwise_tdoa(negative, FS, SENSOR_POSITIONS)
            neg_estimate = locate(negative, FS, SENSOR_POSITIONS, neg_tdoas, bounds=SEARCH_BOUNDS)
            neg_spreads = subset_position_spreads(SENSOR_POSITIONS, neg_tdoas, neg_estimate, bounds=SEARCH_BOUNDS)
            neg_decision, _, _ = evaluate(
                negative,
                FS,
                neg_estimate,
                tdoas=neg_tdoas,
                subset_spreads=neg_spreads,
            )
            counts = decoy_decisions[kind]
            counts[neg_decision] = counts.get(neg_decision, 0) + 1
    return {
        "schema_version": "1.0",
        "provenance": "SYNTHETIC-BENCH",
        "benchmark": "direct-path pulsed signal with additive white noise",
        "limitations": [
            "no rubble propagation, multipath, sensor transfer functions, or field noise",
            "not blind-file calibration and not evidence for real-world recall or false alarms",
        ],
        "parameters": {
            "trials": trials,
            "seed": seed,
            "snr_db": snr_db,
            "fs_hz": FS,
            "true_velocity_mps": VELOCITY_MPS,
            "sensors": SENSOR_POSITIONS.tolist(),
        },
        "localization_error_m": {
            "mean": float(np.mean(errors)),
            "median": float(np.median(errors)),
            "max": float(np.max(errors)),
        },
        "decisions": decisions,
        "decoy_cases": {
            "trials_per_kind": trials,
            "decisions": decoy_decisions,
            "limitations": "synthetic noise and stationary tone only; not a field FAR estimate",
        },
        "elapsed_s": round(perf_counter() - started, 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--snr-db", type=float, default=-5.0)
    parser.add_argument("--seed", type=int, default=20261219)
    args = parser.parse_args(argv)
    print(json.dumps(run(args.trials, args.snr_db, args.seed), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
