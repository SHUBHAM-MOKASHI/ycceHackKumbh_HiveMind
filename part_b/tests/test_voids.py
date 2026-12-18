"""Tests for 3-state occupancy, cavity and opening extraction.

    python -m unittest part_b.tests.test_voids -v
"""

from __future__ import annotations

import unittest

import numpy as np

from part_b.scenes import registry
from part_b.scenes.common import canonical_json, make_block
from part_b.voids import analyze
from part_b.voids.grid import FREE, OCCUPIED, UNKNOWN, build_grid
from part_b.voids.observe import observe

IDENTITY = [0.0, 0.0, 0.0, 1.0]


def scene_of(blocks):
    return {"scene_id": "t", "blocks": blocks, "truth": {}}


class TestGrid(unittest.TestCase):
    def test_rasterised_volume(self):
        box = make_block("b", "debris", [1.0, 0.8, 0.6], [0.0, 0.0, 0.3], IDENTITY, fixed=False)
        grid, info = build_grid(scene_of([box]), voxel=0.1)
        interior = grid.occupied[:, :, 1:]
        self.assertAlmostEqual(interior.sum() * 0.001, 0.48, delta=0.02)
        self.assertTrue(grid.occupied[:, :, 0].all())  # floor layer
        self.assertFalse(info["leak_risk"])

    def test_leak_warning_for_coarse_voxels(self):
        voids, _ = analyze(registry.generate("v_shape", {}, 0), voxel=0.15, observation="full_geometry")
        self.assertIn("warnings", voids)

    def test_occlusion_leaves_unknown_behind_a_wall(self):
        wall = make_block("w", "wall", [0.2, 3.0, 2.0], [0.0, 0.0, 1.0], IDENTITY, fixed=True)
        grid, _ = build_grid(scene_of([wall]), voxel=0.1)
        observe(grid, "simulated_scan", stations=[[-3.0, 0.0, 1.0]])
        near = grid.index_of(np.array([[-0.5, 0.0, 1.0]]))[0]
        behind = grid.index_of(np.array([[0.4, 0.0, 1.0]]))[0]
        self.assertEqual(grid.state[tuple(near)], FREE)
        self.assertEqual(grid.state[tuple(behind)], UNKNOWN)
        self.assertTrue(np.all(grid.state[grid.occupied] == OCCUPIED))

    def test_station_inside_block_rejected(self):
        box = make_block("b", "debris", [1.0, 1.0, 1.0], [0.0, 0.0, 0.5], IDENTITY, fixed=False)
        grid, _ = build_grid(scene_of([box]), voxel=0.1)
        with self.assertRaises(ValueError):
            observe(grid, "simulated_scan", stations=[[0.0, 0.0, 0.5]])


class TestExtractionVsTruth(unittest.TestCase):
    def test_default_v_full_geometry(self):
        voids, _ = analyze(registry.generate("v_shape", {}, 42), voxel=0.1, observation="full_geometry")
        ev = voids["evaluation"]
        self.assertEqual(ev["status"], "OK")
        self.assertEqual(ev["extracted_cavities"], 2)
        for row in ev["cavities"]:
            self.assertGreaterEqual(row["iou"], 0.95)
            self.assertLess(abs(row["volume_error_rel"]), 0.06)
            self.assertLess(abs(row["extracted_inscribed_radius_m"] - row["truth_inscribed_radius_m"]), 0.1)
        self.assertEqual(ev["extracted_openings"], 4)
        for row in ev["openings"]:
            self.assertLess(row["centroid_distance_m"], 0.15)
        self.assertTrue(all(o["status"] == "PASSABLE" for o in voids["openings"]))
        self.assertTrue(all(c["unknown_fraction"] == 0.0 for c in voids["cavities"]))

    def test_a_frame_with_debris(self):
        scene = registry.generate("a_frame", {"debris_count": 6}, 42)
        voids, _ = analyze(scene, voxel=0.1, observation="full_geometry")
        for row in voids["evaluation"]["cavities"]:
            self.assertGreaterEqual(row["iou"], 0.9)

    def test_enclosed_cavity_has_no_openings_and_scan_cannot_see_inside(self):
        scene = registry.generate("v_shape", {"end_walls": "both"}, 0)
        full, _ = analyze(scene, voxel=0.1, observation="full_geometry")
        self.assertEqual(full["openings"], [])
        self.assertTrue(all(c["enclosure"] == "ENCLOSED" for c in full["cavities"]))
        scan, _ = analyze(scene, voxel=0.1, observation="simulated_scan")
        self.assertTrue(all(c["observation_status"] == "UNOBSERVED" for c in scan["cavities"]))
        self.assertTrue(all(c["status"] == "UNCERTAIN" for c in scan["cavities"]))

    def test_small_triangle_opening_is_too_narrow(self):
        # run 1.25 m, H 0.8 m -> incircle 0.283 m < 0.30 m rescuer radius
        scene = registry.generate("v_shape", {"span_m": 3.0, "storey_height_m": 0.8, "slab_thickness_m": 0.2}, 0)
        voids, _ = analyze(scene, voxel=0.05, observation="full_geometry")
        self.assertTrue(voids["openings"])
        self.assertTrue(all(o["status"] == "TOO_NARROW" for o in voids["openings"]))

    def test_offset_slab_openings_split_and_overhang_reported(self):
        scene = registry.generate("v_shape", {"slab_offset_y_m": -0.3}, 0)
        voids, _ = analyze(scene, voxel=0.1, observation="full_geometry")
        ev = voids["evaluation"]
        for row in ev["openings"]:
            self.assertLess(row["centroid_distance_m"], 0.3, row)
        for o in voids["openings"]:
            self.assertEqual(sorted(abs(x) for x in o["normal"]), [0.0, 0.0, 1.0])
        right = next(r for r in ev["cavities"] if r["truth_cavity"] == "cavity_right")
        self.assertGreater(right["surplus_outside_truth_y_m3"], 0.3)  # overhang counted, and said so
        self.assertGreaterEqual(right["iou"], 0.9)

    def test_truth_refused_when_invalid_after_settle(self):
        scene = registry.generate("v_shape", {}, 0)
        scene["truth"]["valid_after_settle"] = False
        voids, _ = analyze(scene, voxel=0.1, observation="full_geometry")
        self.assertEqual(voids["evaluation"]["status"], "NOT_COMPUTABLE")

    def test_deterministic(self):
        scene = registry.generate("a_frame", {"debris_count": 3}, 7)
        a, _ = analyze(scene, voxel=0.1, observation="simulated_scan")
        b, _ = analyze(scene, voxel=0.1, observation="simulated_scan")
        self.assertEqual(canonical_json(a), canonical_json(b))


if __name__ == "__main__":
    unittest.main()
