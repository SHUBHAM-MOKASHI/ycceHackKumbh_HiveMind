import io
import json
import unittest
import wave

import numpy as np

from part_a.io import read_positions, read_waveform
from part_a.decoy import evaluate
from part_a.locate import locate
from part_a.tdoa import gcc_phat


def wav_bytes(samples: np.ndarray, fs: int = 48000) -> bytes:
    pcm = np.clip(samples * 32767, -32768, 32767).astype("<i2").tobytes()
    out = io.BytesIO()
    with wave.open(out, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(fs)
        handle.writeframes(pcm)
    return out.getvalue()


class PartAIOTests(unittest.TestCase):
    def test_positions_json_and_m(self):
        pos, ids = read_positions(json.dumps([
            {"id": "a", "pos": [0, 0, 0]},
            {"id": "b", "pos": [1, 0, 0]},
        ]).encode(), "positions.json")
        self.assertEqual(ids, ["a", "b"])
        self.assertEqual(pos[1], [1.0, 0.0, 0.0])

    def test_wav_round_trip(self):
        fs = 48000
        samples = np.random.default_rng(7).normal(0, 0.1, fs // 10)
        channel, got_fs = read_waveform(wav_bytes(samples, fs), "ch.wav")
        self.assertEqual(got_fs, fs)
        self.assertEqual(channel.shape, samples.shape)


class TDOATests(unittest.TestCase):
    def test_delayed_copy_subsample(self):
        rng = np.random.default_rng(11)
        fs = 48000
        samples = rng.normal(0, 1, fs // 5)
        delay = 10.37
        shift = int(round(delay))
        delayed = np.zeros_like(samples)
        delayed[shift:] = samples[:-shift]
        tau, peak = gcc_phat(samples, delayed, fs, max_tau_s=0.01)
        self.assertLess(abs(abs(tau) * fs - delay), 0.5)
        self.assertGreater(peak, 0.1)

    def test_multilateration_recovers_synthetic_source_with_documented_tdoa_sign(self):
        positions = np.array([
            [0.0, 0.0, 4.0],
            [4.0, 0.0, 4.0],
            [0.0, 4.0, 4.0],
            [4.0, 4.0, 4.0],
            [2.0, 2.0, 5.0],
        ])
        source = np.array([1.2, 2.1, 1.4])
        velocity = 3000.0
        arrivals = np.linalg.norm(positions - source, axis=1) / velocity
        tdoas = [
            {"p": i, "q": j, "tau_s": float(arrivals[j] - arrivals[i]), "peak": 1.0}
            for i in range(len(positions))
            for j in range(i + 1, len(positions))
        ]
        result = locate(
            np.zeros((len(positions), 32)),
            48000,
            positions,
            tdoas,
            bounds={"min": [-1, -1, 0], "max": [5, 5, 5]},
        )
        self.assertLess(np.linalg.norm(np.asarray(result["pos"]) - source), 0.05)

    def test_rule_gate_does_not_claim_candidate_without_subset_evidence(self):
        channels = np.random.default_rng(4).normal(size=(4, 256))
        decision, reason, rules = evaluate(
            channels,
            48000,
            {"residual_rms_s": 1e-5, "solver_disagreement_m": 0.1},
            tdoas=[
                {"p": 0, "q": 1, "tau_s": 1e-4, "peak": 0.9},
                {"p": 1, "q": 2, "tau_s": 2e-4, "peak": 0.9},
                {"p": 0, "q": 2, "tau_s": 3e-4, "peak": 0.9},
            ],
        )
        self.assertEqual(decision, "NOT_COMPUTABLE")
        self.assertIn("subset stability", reason)
        self.assertFalse(rules["R3_subset_stable"])

    def test_r4_accepts_clean_impulse_and_rejects_generator_tone(self):
        # Regression: spectral flatness rejected clean, high-SNR taps as "harmonic".
        fs, n = 48000, 4096
        t = np.arange(n) / fs
        good = {"residual_rms_s": 1e-5, "solver_disagreement_m": 0.1}
        tdoas = [{"p": 0, "q": 1, "tau_s": 1e-4, "peak": 0.9}, {"p": 1, "q": 2, "tau_s": 2e-4, "peak": 0.9},
                 {"p": 0, "q": 2, "tau_s": 3e-4, "peak": 0.9}]
        pulse = np.array([np.exp(-0.5 * ((t - 0.01 - d) / 0.00025) ** 2) for d in (0, 1e-4, 3e-4)])
        _, _, rules = evaluate(pulse, fs, good, tdoas=tdoas, subset_spreads=[0.1])
        self.assertTrue(rules["R4_not_harmonic"])
        tone = np.array([np.sin(2 * np.pi * 1400 * t + ph) for ph in (0.0, 0.7, 1.9)])
        decision, _, rules = evaluate(tone, fs, good, tdoas=tdoas, subset_spreads=[0.1])
        self.assertFalse(rules["R4_not_harmonic"])
        self.assertEqual(decision, "DECOY_REJECTED")


if __name__ == "__main__":
    unittest.main()
