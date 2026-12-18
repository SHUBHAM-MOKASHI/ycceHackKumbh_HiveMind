"""Keystone evaluation: metrics and LP prediction on a hand-built stack (no pybullet needed).

    python -m unittest part_b.tests.test_eval -v
"""

from __future__ import annotations

import unittest

from part_b.eval.keystones import evaluate, lp_predict, metrics
from part_b.scenes.common import make_block

I = [0.0, 0.0, 0.0, 1.0]


def square(z, h=0.5):
    return [[-h, -h, z], [h, -h, z], [h, h, z], [-h, h, z]]


def stack_scene():
    """'top' rests on 'base', which rests on the ground; 'side' rests on the ground alone."""
    base = make_block("base", "debris", [1.0, 1.0, 1.0], [0, 0, 0.5], I, fixed=False)
    top = make_block("top", "debris", [1.0, 1.0, 1.0], [0, 0, 1.5], I, fixed=False)
    side = make_block("side", "debris", [1.0, 1.0, 1.0], [3, 0, 0.5], I, fixed=False)
    contacts = [
        {"id": "c0", "a": "base", "b": "ground", "normal": [0, 0, -1], "area": 1.0, "vertices": square(0.0)},
        {"id": "c1", "a": "top", "b": "base", "normal": [0, 0, -1], "area": 1.0, "vertices": square(1.0)},
        {"id": "c2", "a": "side", "b": "ground", "normal": [0, 0, -1], "area": 1.0,
         "vertices": [[x + 3, y, z] for x, y, z in square(0.0)]},
    ]
    return {"scene_id": "stack", "collapse_type": "test", "blocks": [base, top, side], "contacts": contacts}


class TestMetrics(unittest.TestCase):
    def test_values(self):
        m = metrics(tp=3, fp=1, fn=1, tn=5)
        self.assertAlmostEqual(m["precision"], 0.75)
        self.assertAlmostEqual(m["recall"], 0.75)
        self.assertAlmostEqual(m["f1"], 0.75)
        self.assertAlmostEqual(m["accuracy"], 0.8)

    def test_undefined_is_none_not_zero(self):
        m = metrics(tp=0, fp=0, fn=0, tn=4)        # no positives at all
        self.assertIsNone(m["precision"])
        self.assertIsNone(m["recall"])
        self.assertIsNone(m["f1"])
        self.assertEqual(metrics(tp=0, fp=2, fn=1, tn=0)["f1"], 0.0)


class TestLPPrediction(unittest.TestCase):
    def test_support_is_keystone_top_is_not(self):
        p = lp_predict(stack_scene(), ["base", "top", "side"])
        self.assertEqual(p["baseline"], "ADMISSIBLE")
        self.assertEqual(p["predictions"], {"base": "KEYSTONE", "top": "SAFE", "side": "SAFE"})

    def test_evaluate_confusion_and_inconclusive_excluded(self):
        def fake_job(job, timeout_s=0):
            return {"blocks": [
                {"removed_block_id": "base", "label": "KEYSTONE", "max_displacement_m": 0.9},
                {"removed_block_id": "top", "label": "KEYSTONE", "max_displacement_m": 0.06},   # disagreement
                {"removed_block_id": "side", "label": "INCONCLUSIVE", "max_displacement_m": None},
            ]}

        rep = evaluate([stack_scene()], fake_job)
        o = rep["overall"]
        self.assertEqual((o["tp"], o["fp"], o["fn"], o["tn"]), (1, 0, 1, 0))
        self.assertEqual(rep["reference_counts"]["INCONCLUSIVE"], 1)
        self.assertEqual([d["block_id"] for d in rep["disagreements"]], ["top"])
        self.assertIn("not validated", rep["not"])

    def test_inadmissible_baseline_scene_excluded(self):
        s = stack_scene()
        s["contacts"] = [c for c in s["contacts"] if c["id"] != "c0"]   # base floats
        rep = evaluate([s], lambda job, timeout_s=0: {"blocks": [{"removed_block_id": "top", "label": "SAFE_UNDER_TEST"}]})
        self.assertEqual(rep["scenes_evaluated"], 0)
        self.assertEqual(len(rep["scenes_excluded"]), 1)


if __name__ == "__main__":
    unittest.main()
