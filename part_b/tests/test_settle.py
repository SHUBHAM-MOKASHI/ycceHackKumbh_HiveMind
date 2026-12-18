"""Tests for the PyBullet settle step (skipped when pybullet is not installed).

    <env with pybullet>/python -m unittest part_b.tests.test_settle -v
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from part_b.scenes import registry
from part_b.scenes.common import canonical_json, make_block
from part_b.scenes.geometry import quat_about_axis

try:
    import pybullet  # noqa: F401
    HAVE_PYBULLET = True
except ImportError:
    HAVE_PYBULLET = False

if HAVE_PYBULLET:
    from part_b.physics.settle import SettleParams, settle

IDENTITY = [0.0, 0.0, 0.0, 1.0]


def scene_of(blocks, scene_id="test"):
    return {
        "scene_id": scene_id,
        "bounds": {"min": [-3.0, -3.0, 0.0], "max": [3.0, 3.0, 3.0]},
        "blocks": blocks,
        "contacts": [],
        "truth": {},
    }


def contact(scene, a, b):
    hits = [c for c in scene["contacts"] if {c["a"], c["b"]} == {a, b}]
    return hits[0] if hits else None


@unittest.skipUnless(HAVE_PYBULLET, "pybullet not installed (Windows: use conda-forge)")
class TestPrimitives(unittest.TestCase):
    def test_block_at_rest_stays_put(self):
        box = make_block("b0", "debris", [1.0, 0.8, 0.4], [0.0, 0.0, 0.2], IDENTITY, fixed=False)
        out = settle(scene_of([box]))
        self.assertEqual(out["settle"]["status"], "CONVERGED")
        self.assertLess(out["settle"]["max_corner_displacement_m"], 0.005)
        c = contact(out, "b0", "ground")
        self.assertIsNotNone(c)
        self.assertEqual((c["a"], c["b"]), ("b0", "ground"))
        np.testing.assert_allclose(c["normal"], [0, 0, -1], atol=1e-3)  # from block INTO ground
        self.assertFalse(c["approx_patch"])
        self.assertAlmostEqual(c["area"], 0.8, delta=0.08)  # full 1.0 x 0.8 face

    def test_dropped_block_falls_onto_ground(self):
        box = make_block("b0", "debris", [0.5, 0.5, 0.5], [0.0, 0.0, 0.35], IDENTITY, fixed=False)
        out = settle(scene_of([box]))
        self.assertEqual(out["settle"]["status"], "CONVERGED")
        self.assertAlmostEqual(out["blocks"][0]["pos"][2], 0.25, delta=0.005)
        self.assertAlmostEqual(out["settle"]["max_corner_displacement_m"], 0.10, delta=0.01)

    def test_stack_contact_graph(self):
        bottom = make_block("bottom", "debris", [1.0, 1.0, 0.3], [0.0, 0.0, 0.15], IDENTITY, fixed=False)
        top = make_block("top", "debris", [0.6, 0.6, 0.3], [0.0, 0.0, 0.45], IDENTITY, fixed=False)
        out = settle(scene_of([bottom, top]))
        self.assertIsNotNone(contact(out, "bottom", "ground"))
        c = contact(out, "bottom", "top")
        self.assertIsNotNone(c)
        self.assertAlmostEqual(c["area"], 0.36, delta=0.05)
        self.assertEqual(c["contact_type"], "area")
        self.assertIsNone(contact(out, "top", "ground"))

    def test_friction_controls_sliding_on_slope(self):
        # fixed ramp at 30 deg; tan(30) = 0.577
        q = quat_about_axis([0, 1, 0], math.radians(30))
        ramp = make_block("ramp", "wall", [4.0, 1.0, 0.2], [0.0, 0.0, 1.0], q, fixed=True)
        normal = np.array([math.sin(math.radians(30)), 0.0, math.cos(math.radians(30))])
        pos = np.array([0.0, 0.0, 1.0]) + normal * (0.1 + 0.15 + 0.002)
        box = make_block("box", "debris", [0.3, 0.3, 0.3], list(pos), q, fixed=False)
        held = settle(scene_of([ramp, box]), SettleParams(mu=0.9, max_s=4.0))
        slid = settle(scene_of([ramp, box]), SettleParams(mu=0.3, max_s=4.0))
        self.assertLess(held["settle"]["max_corner_displacement_m"], 0.02)
        self.assertGreater(slid["settle"]["max_corner_displacement_m"], 0.5)

    def test_deterministic(self):
        scene = registry.generate("a_frame", {"debris_count": 4}, seed=5)
        a = settle(scene, SettleParams(max_s=3.0))
        b = settle(scene, SettleParams(max_s=3.0))
        self.assertEqual(canonical_json(a), canonical_json(b))


@unittest.skipUnless(HAVE_PYBULLET, "pybullet not installed (Windows: use conda-forge)")
class TestGeneratedScene(unittest.TestCase):
    def test_v_scene_settle_output_is_complete_and_honest(self):
        scene = registry.generate("v_shape", {}, seed=42)
        out = settle(scene)
        s = out["settle"]
        self.assertIn(s["status"], ("CONVERGED", "TIMEOUT", "LEFT_BOUNDS"))
        self.assertEqual(out["settled_from"], scene["scene_id"])
        self.assertTrue(out["scene_id"].startswith(scene["scene_id"] + "-settled-"))
        self.assertEqual(out["truth"]["valid_after_settle"], s["max_corner_displacement_m"] <= 0.01)
        ids = {b["id"] for b in out["blocks"]} | {"ground"}
        for c in out["contacts"]:
            self.assertIn(c["a"], ids)
            self.assertIn(c["b"], ids)
            self.assertAlmostEqual(float(np.linalg.norm(c["normal"])), 1.0, places=6)
        self.assertEqual(scene["settle"]["status"], "NOT_RUN")  # input untouched

    def test_slab_edges_are_line_contacts_with_assumed_width(self):
        out = settle(registry.generate("v_shape", {}, seed=42))
        for slab, support in (("slab_left", "wall_left"), ("slab_right", "wall_right")):
            for other in ("ground", support):
                c = contact(out, slab, other)
                self.assertIsNotNone(c, f"{slab}/{other}")
                self.assertEqual(c["contact_type"], "line")
                self.assertTrue(c["approx_patch"])
                self.assertAlmostEqual(c["length_m"], 4.0, delta=0.05)  # slab width along y
                self.assertAlmostEqual(c["area"], c["length_m"] * c["assumed_width_m"], places=6)  # both rounded to 9 dp in output


if __name__ == "__main__":
    unittest.main()
