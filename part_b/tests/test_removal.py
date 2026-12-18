"""Block-removal experiments and keystone labels.

Pure labelling tests always run; simulation tests need pybullet (conda env, activated):
    python -m unittest part_b.tests.test_removal -v
"""

from __future__ import annotations

import unittest

from part_b.physics.removal import RemovalParams, classify

try:
    import pybullet  # noqa: F401
    HAVE_PB = True
except ImportError:
    HAVE_PB = False

IDENTITY = [0.0, 0.0, 0.0, 1.0]


class TestClassify(unittest.TestCase):
    rp = RemovalParams()

    def test_exactly_at_threshold_is_safe_under_test(self):
        self.assertEqual(classify(0.05, 0.0, "CONVERGED", self.rp)[0], "SAFE_UNDER_TEST")

    def test_above_and_below(self):
        self.assertEqual(classify(0.0501, 0.0, "CONVERGED", self.rp)[0], "KEYSTONE")
        self.assertEqual(classify(0.0499, 0.0, "CONVERGED", self.rp)[0], "SAFE_UNDER_TEST")

    def test_missing_or_invalid_is_inconclusive(self):
        self.assertEqual(classify(None, 0.0, "CONVERGED", self.rp)[0], "INCONCLUSIVE")
        self.assertEqual(classify(float("nan"), 0.0, "CONVERGED", self.rp)[0], "INCONCLUSIVE")
        self.assertEqual(classify(0.2, 0.0, "TIMEOUT", self.rp)[0], "INCONCLUSIVE")
        self.assertEqual(classify(0.2, 0.05, "CONVERGED", self.rp)[0], "INCONCLUSIVE")  # unstable baseline


def _scene(blocks, settled=True):
    from part_b.scenes.common import make_block

    made = [make_block(b[0], "debris", b[1], b[2], IDENTITY, fixed=False) for b in blocks]
    return {"scene_id": "t", "bounds": {"min": [-3, -3, 0], "max": [3, 3, 3]}, "blocks": made,
            "contacts": [], "truth": {}, "settle": {"status": "CONVERGED" if settled else "NOT_RUN"}}


@unittest.skipUnless(HAVE_PB, "pybullet not installed (use the conda env)")
class TestRemoval(unittest.TestCase):
    def setUp(self):
        from part_b.physics.settle import settle

        stack = _scene([("bottom", [1.0, 1.0, 0.5], [0, 0, 0.25]), ("top", [0.6, 0.6, 0.4], [0, 0, 0.7]),
                        ("free", [0.4, 0.4, 0.4], [2.0, 0, 0.2])])
        self.stack = settle(stack)

    def test_removing_support_is_keystone(self):
        from part_b.physics.removal import removal_test

        r = removal_test(self.stack, "bottom")
        self.assertEqual(r["label"], "KEYSTONE")
        self.assertEqual(r["risk"], "RED")
        self.assertEqual(r["moved_blocks"], ["top"])
        self.assertGreater(r["max_displacement_m"], 0.4)  # top falls by about the bottom block's height
        self.assertLess(r["displacement_m"]["free"], 0.005)
        self.assertTrue(0 < len(r["frames"]) <= 120)
        self.assertNotIn("bottom", r["frames"][-1]["poses"])

    def test_removing_unloaded_block_is_safe_under_test(self):
        from part_b.physics.removal import removal_test

        for bid in ("top", "free"):
            r = removal_test(self.stack, bid, record_frames=False)
            self.assertEqual(r["label"], "SAFE_UNDER_TEST", bid)
            self.assertLess(r["max_displacement_m"], 0.005)
            self.assertEqual(r["moved_blocks"], [])

    def test_unstable_baseline_is_inconclusive(self):
        from part_b.physics.removal import removal_test

        floating = _scene([("a", [0.5, 0.5, 0.5], [0, 0, 1.5]), ("b", [0.5, 0.5, 0.5], [2, 0, 0.25])])
        r = removal_test(floating, "b", record_frames=False)  # 'a' falls in the control run too
        self.assertEqual(r["label"], "INCONCLUSIVE")
        self.assertIn("unstable baseline", r["reason"])

    def test_unknown_block_not_computable(self):
        from part_b.physics.removal import removal_test

        r = removal_test(self.stack, "nope")
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertEqual(r["risk"], "AMBER")

    def test_reproducible_and_report(self):
        from part_b.physics.removal import keystone_report

        a, b = keystone_report(self.stack), keystone_report(self.stack)
        self.assertEqual(a, b)
        labels = {r["removed_block_id"]: r["label"] for r in a["blocks"]}
        self.assertEqual(labels, {"bottom": "KEYSTONE", "top": "SAFE_UNDER_TEST", "free": "SAFE_UNDER_TEST"})
        self.assertEqual(a["counts"], {"KEYSTONE": 1, "SAFE_UNDER_TEST": 2, "INCONCLUSIVE": 0})

    def test_v_scene_walls_are_keystones(self):
        from part_b.physics.removal import keystone_report
        from part_b.physics.settle import settle
        from part_b.scenes import registry

        rep = keystone_report(settle(registry.generate("v_shape", {}, 42)), include_fixed=True)
        labels = {r["removed_block_id"]: r["label"] for r in rep["blocks"]}
        self.assertEqual(labels["wall_left"], "KEYSTONE")
        self.assertEqual(labels["wall_right"], "KEYSTONE")
        self.assertEqual(labels["slab_left"], "SAFE_UNDER_TEST")


if __name__ == "__main__":
    unittest.main()


class TestWorkerClient(unittest.TestCase):
    """Runs from the venv: the client starts the conda physics env as a subprocess."""

    def setUp(self):
        from part_b.physics import client

        if not client.available():
            self.skipTest("physics env not installed")
        self.client = client

    def test_settle_and_remove_round_trip(self):
        from part_b.scenes import registry

        s = self.client.run_job({"op": "settle", "scene": registry.generate("v_shape", {}, 42)})
        self.assertEqual(s["settle"]["status"], "CONVERGED")
        r = self.client.run_job({"op": "remove", "scene": s, "block_id": "wall_left", "frames": False})
        self.assertEqual(r["label"], "KEYSTONE")

    def test_errors_are_raised_with_reason(self):
        with self.assertRaises(self.client.PhysicsUnavailable) as ctx:
            self.client.run_job({"op": "bogus", "scene": {}})
        self.assertIn("unknown op", str(ctx.exception))
