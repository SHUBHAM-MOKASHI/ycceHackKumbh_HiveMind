"""Tests for parametric V-shape / A-frame scenes.

    python -m unittest part_b.tests.test_scenes -v
"""

from __future__ import annotations

import math
import unittest

import numpy as np

from part_b.scenes import registry
from part_b.scenes.common import SceneError, canonical_json
from part_b.scenes.geometry import box_corners, boxes_overlap, points_in_box, quat_to_matrix
from part_b.scenes.v_shape import _in_polygon


def blocks_by_id(scene):
    return {b["id"]: b for b in scene["blocks"]}


def cavity_grid(cavity, step=0.05, shrink=0.02):
    """Points strictly inside the analytic cavity prism (shrunk away from its boundary)."""
    sec = np.array(cavity["section_xz"])
    xs = np.arange(sec[:, 0].min(), sec[:, 0].max(), step)
    zs = np.arange(0.0, sec[:, 1].max(), step)
    ys = np.arange(cavity["y_range"][0] + shrink, cavity["y_range"][1] - shrink, step * 4)
    X, Z = np.meshgrid(xs, zs, indexing="ij")
    xz = np.stack([X.ravel(), Z.ravel()], 1)
    inside = _in_polygon(xz, sec)
    # shrink: keep points whose 4 neighbours at distance `shrink` are also inside
    for dx, dz in ((shrink, 0), (-shrink, 0), (0, shrink), (0, -shrink)):
        inside &= _in_polygon(xz + [dx, dz], sec)
    xz = xz[inside]
    return np.vstack([np.column_stack([xz[:, 0], np.full(len(xz), y), xz[:, 1]]) for y in ys])


class TestDefaultV(unittest.TestCase):
    def setUp(self):
        self.scene = registry.generate("v_shape", {}, seed=42)

    def test_deterministic_bytes(self):
        again = registry.generate("v_shape", {}, seed=42)
        self.assertEqual(canonical_json(self.scene), canonical_json(again))

    def test_analytic_cavity_matches_hand_calculation(self):
        # span 6, wall faces at x=+-3, gap 0.5 -> run 2.75; H 3; depth 4
        run, H, D = 2.75, 3.0, 4.0
        hyp = math.hypot(run, H)
        for cavity in self.scene["truth"]["cavities"]:
            self.assertAlmostEqual(cavity["volume_m3"], 0.5 * run * H * D, places=6)
            self.assertAlmostEqual(cavity["section_inscribed_radius_m"], run * H / (run + H + hyp), places=6)
            self.assertEqual(cavity["enclosure"], "triangle_closed_at_floor")
        self.assertEqual(len(self.scene["truth"]["openings"]), 4)

    def test_slab_bears_on_wall_edge_and_tip_on_floor(self):
        blocks = blocks_by_id(self.scene)
        for side, xc in (("left", -3.0), ("right", 3.0)):
            slab = blocks[f"slab_{side}"]
            local = (np.array([xc, 0.0, 3.0]) - slab["pos"]) @ quat_to_matrix(slab["quat"])
            self.assertAlmostEqual(local[2], -slab["dims"][2] / 2.0, places=6)  # on the underside
            self.assertLessEqual(abs(local[0]), slab["dims"][0] / 2.0)
            zmin = box_corners(slab["pos"], slab["dims"], slab["quat"])[:, 2].min()
            self.assertAlmostEqual(zmin, 0.0, places=6)

    def test_cavity_is_empty_and_covered_by_its_slab(self):
        blocks = blocks_by_id(self.scene)
        for cavity in self.scene["truth"]["cavities"]:
            points = cavity_grid(cavity)
            self.assertGreater(len(points), 1000)
            for block in self.scene["blocks"]:
                hit = points_in_box(points, block["pos"], block["dims"], block["quat"])
                self.assertFalse(hit.any(), f"{block['id']} intrudes into {cavity['id']}")
            slab = blocks[cavity["bounded_by"][0]]
            # just above the cavity's sloped edge, the slab must be there
            sec = np.array(cavity["section_xz"])
            mid = (sec[1] + sec[2]) / 2.0
            normal = np.array([-(sec[2] - sec[1])[1], (sec[2] - sec[1])[0]])
            normal = normal / np.linalg.norm(normal) * (1 if normal[1] > 0 else -1)
            probe = mid + normal * slab["dims"][2] / 2.0
            pt = np.array([[probe[0], float(np.mean(cavity["y_range"])), probe[1]]])
            self.assertTrue(points_in_box(pt, slab["pos"], slab["dims"], slab["quat"])[0])

    def test_blocks_are_ui_compatible(self):
        for block in self.scene["blocks"]:
            self.assertIsInstance(block["id"], str)
            self.assertEqual((len(block["dims"]), len(block["pos"]), len(block["quat"])), (3, 3, 4))
            self.assertAlmostEqual(float(np.linalg.norm(block["quat"])), 1.0, places=6)
        self.assertEqual(self.scene["frame"], "z-up, ground plane z=0")


class TestVariants(unittest.TestCase):
    def test_a_frame_cavities_flank_central_support(self):
        scene = registry.generate("a_frame", {}, seed=0)
        support = blocks_by_id(scene)["support_center"]
        self.assertEqual(support["pos"][0], 0.0)
        left, right = scene["truth"]["cavities"]
        self.assertLess(left["centroid"][0], 0)
        self.assertGreater(right["centroid"][0], 0)
        self.assertAlmostEqual(left["volume_m3"], right["volume_m3"], places=6)

    def test_steeper_angle_shortens_run(self):
        scene = registry.generate("v_shape", {"theta_left_deg": 60.0}, seed=0)
        left = next(s for s in scene["slabs"] if s["block"] == "slab_left")
        self.assertTrue(left["tip_on_floor"])
        self.assertAlmostEqual(left["run_m"], 3.0 / math.tan(math.radians(60.0)), places=6)

    def test_shallower_angle_leaves_hanging_tip_and_side_opening(self):
        scene = registry.generate("v_shape", {"theta_left_deg": 35.0}, seed=0)
        left = next(s for s in scene["slabs"] if s["block"] == "slab_left")
        self.assertFalse(left["tip_on_floor"])
        self.assertAlmostEqual(left["tip_height_m"], 3.0 - 2.75 * math.tan(math.radians(35.0)), places=6)
        cavity = next(c for c in scene["truth"]["cavities"] if c["id"] == "cavity_left")
        self.assertEqual(cavity["enclosure"], "open_side_under_hanging_tip")
        self.assertIn("cavity_left_side", {o["id"] for o in scene["truth"]["openings"]})

    def test_end_walls_close_prism_ends(self):
        scene = registry.generate("v_shape", {"end_walls": "both"}, seed=0)
        self.assertEqual(scene["truth"]["openings"], [])
        with self.assertRaises(SceneError):
            registry.generate("v_shape", {"end_walls": "both", "slab_offset_y_m": 0.2}, seed=0)

    def test_offset_reduces_right_cavity_length(self):
        scene = registry.generate("v_shape", {"slab_offset_y_m": 0.5}, seed=0)
        right = next(c for c in scene["truth"]["cavities"] if c["id"] == "cavity_right")
        self.assertAlmostEqual(right["y_range"][1] - right["y_range"][0], 3.5, places=6)

    def test_debris_volume_bounded(self):
        scene = registry.generate("a_frame", {"debris_count": 8}, seed=3)
        debris_total = sum(b["volume_m3"] for b in scene["blocks"] if b["role"] == "debris")
        inside = sum(c["debris_volume_m3"] for c in scene["truth"]["cavities"])
        self.assertGreater(scene["debris_placed"], 0)
        self.assertLessEqual(inside, debris_total * 1.05)  # grid sampling tolerance
        for c in scene["truth"]["cavities"]:
            self.assertAlmostEqual(c["free_volume_m3"], c["volume_m3"] - c["debris_volume_m3"], places=9)


class TestSweepsAndValidation(unittest.TestCase):
    def test_sweep_scenes_are_physical(self):
        rejected = 0
        for collapse_type in ("v_shape", "a_frame"):
            for seed in range(20):
                try:
                    scene = registry.sample(collapse_type, seed)
                except SceneError:
                    rejected += 1
                    continue
                blocks = scene["blocks"]
                for i, a in enumerate(blocks):
                    self.assertGreaterEqual(box_corners(a["pos"], a["dims"], a["quat"])[:, 2].min(), -1e-6, a["id"])
                    for b in blocks[i + 1:]:
                        self.assertFalse(boxes_overlap(a, b, tol=1e-6), f"{scene['scene_id']}: {a['id']}/{b['id']}")
        self.assertLess(rejected, 8, "sampler ranges reject too many scenes")

    def test_ids_depend_on_params_and_seed(self):
        a = registry.generate("v_shape", {}, seed=1)["scene_id"]
        b = registry.generate("v_shape", {"gap_m": 0.6}, seed=1)["scene_id"]
        c = registry.generate("v_shape", {}, seed=2)["scene_id"]
        self.assertEqual(len({a, b, c}), 3)
        self.assertTrue(a.startswith("v_shape-g1-s0001-"))

    def test_invalid_inputs(self):
        for params in ({"gap_m": 0.0}, {"theta_left_deg": 95}, {"slab_thickness_m": 4.0}, {"span_m": -1}, {"bogus": 1}):
            with self.assertRaises(SceneError, msg=str(params)):
                registry.generate("v_shape", params, seed=0)
        with self.assertRaises(SceneError):
            registry.generate("pancake", {}, seed=0)
        with self.assertRaises(SceneError):
            registry.generate("v_shape", {"mode": "a_frame"}, seed=0)


if __name__ == "__main__":
    unittest.main()
