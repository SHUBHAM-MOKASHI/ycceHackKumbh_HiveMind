"""3D route planning on a controlled scene: a wall across a room, with or without a doorway.

    python -m unittest part_b.tests.test_routing -v
"""

from __future__ import annotations

import unittest

import numpy as np

from part_b.routing.astar import RouteParams, plan
from part_b.scenes.common import make_block
from part_b.voids.grid import UNKNOWN, build_grid
from part_b.voids.observe import observe

I = [0.0, 0.0, 0.0, 1.0]
ENTRY, TARGET = [-1.2, 0.0, 0.4], [1.2, 0.0, 0.4]


def wall_scene(door_width=None, door_height=1.2):
    """Wall at x = 0 (0.2 thick, 3 m wide in y, 2 m high) with an optional centred doorway."""
    blocks = []
    if door_width is None:
        blocks.append(make_block("wall", "wall", [0.2, 3.0, 2.0], [0, 0, 1.0], I, fixed=True))
    else:
        side = (3.0 - door_width) / 2.0
        blocks.append(make_block("wall_a", "wall", [0.2, side, 2.0], [0, -(door_width + side) / 2, 1.0], I, fixed=True))
        blocks.append(make_block("wall_b", "wall", [0.2, side, 2.0], [0, (door_width + side) / 2, 1.0], I, fixed=True))
        blocks.append(make_block("lintel", "wall", [0.2, door_width, 2.0 - door_height],
                                 [0, 0, door_height + (2.0 - door_height) / 2], I, fixed=True))
    # marker blocks so the grid extends to the endpoints
    blocks.append(make_block("m1", "debris", [0.1, 0.1, 0.1], [-1.9, 1.4, 0.05], I, fixed=False))
    blocks.append(make_block("m2", "debris", [0.1, 0.1, 0.1], [1.9, -1.4, 0.05], I, fixed=False))
    scene = {"scene_id": "wall", "blocks": blocks}
    grid, _ = build_grid(scene, voxel=0.1, pad=0.3, top_pad=0.3)
    observe(grid, "full_geometry")
    return scene, grid


class TestRouting(unittest.TestCase):
    def test_valid_path_through_doorway(self):
        scene, grid = wall_scene(door_width=1.0)
        r = plan(scene, grid, ENTRY, TARGET, {"lintel": "RED"})
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["label"], "CANDIDATE_RESCUE_ROUTE")
        self.assertEqual(r["collisions"], 0)
        self.assertGreaterEqual(r["min_clearance_m"], 0.3)
        self.assertTrue(r["validation"]["continuous"])
        path = np.array(r["path"])
        self.assertTrue(np.all(np.abs(path[np.abs(path[:, 0]) < 0.15][:, 1]) < 0.5))  # crosses x = 0 inside the door
        self.assertGreaterEqual(r["length_m"], 2.4)
        self.assertIn("lintel", r["overhead_hazards"])          # passes under the RED lintel
        self.assertEqual(r["structural_risk"], "POTENTIALLY_CRITICAL")

    def test_alternatives_pass_hard_constraints(self):
        scene, grid = wall_scene(door_width=1.0)
        r = plan(scene, grid, ENTRY, TARGET)
        self.assertTrue(r["alternatives"])
        for alt in r["alternatives"]:
            self.assertEqual(alt["status"], "OK")
            self.assertEqual(alt["collisions"], 0)
            self.assertGreaterEqual(alt["min_clearance_m"], 0.3)

    def test_blocked_wall_has_no_route(self):
        scene, grid = wall_scene(door_width=None)
        r = plan(scene, grid, ENTRY, TARGET)
        self.assertEqual(r["status"], "NO_FEASIBLE_ROUTE")
        self.assertNotIn("path", r)

    def test_doorway_narrower_than_rescuer_is_rejected(self):
        scene, grid = wall_scene(door_width=0.5)       # needs 2 x 0.3 m clearance
        self.assertEqual(plan(scene, grid, ENTRY, TARGET)["status"], "NO_FEASIBLE_ROUTE")
        r = plan(scene, grid, ENTRY, TARGET, params=RouteParams(rescuer_radius_m=0.15))
        self.assertEqual(r["status"], "OK")

    def test_unknown_space_is_not_traversable_by_default(self):
        scene, grid = wall_scene(door_width=1.0)
        c = grid.all_centers()
        door = (np.abs(c[..., 0]) < 0.5) & (np.abs(c[..., 1]) < 0.6) & (c[..., 2] > 0) & ~grid.occupied
        grid.state[door] = UNKNOWN
        self.assertEqual(plan(scene, grid, ENTRY, TARGET)["status"], "NO_FEASIBLE_ROUTE")
        r = plan(scene, grid, ENTRY, TARGET, params=RouteParams(allow_unknown=True))
        self.assertEqual(r["status"], "OK")
        self.assertGreater(r["unknown_exposure"], 0)
        self.assertTrue(any("UNKNOWN" in w for w in r["warnings"]))

    def test_start_equals_target(self):
        scene, grid = wall_scene(door_width=1.0)
        self.assertEqual(plan(scene, grid, ENTRY, ENTRY)["status"], "NOT_COMPUTABLE")

    def test_endpoint_inside_block_fails(self):
        scene, grid = wall_scene(door_width=1.0)
        r = plan(scene, grid, ENTRY, [0.0, 1.2, 1.0])   # inside wall_b
        self.assertEqual(r["status"], "NOT_COMPUTABLE")
        self.assertIn("target point lies inside block wall_b", r["reason"])


if __name__ == "__main__":
    unittest.main()


class TestDestinationContract(unittest.TestCase):
    def test_synthetic_is_labelled_and_valid(self):
        from part_b.routing.targets import synthetic_destination

        d = synthetic_destination("s1", [1.0, 2.0, 0.5])
        self.assertEqual(d["display_label"], "SYNTHETIC TARGET (not a detection)")
        self.assertIsNone(d["confidence"])

    def test_invalid_records_rejected(self):
        from part_b.routing.targets import DestinationError, validate_destination

        good = {"target_id": "t", "scene_id": "s1", "x": 0, "y": 0, "z": 0, "source": "PART_A",
                "confidence": 0.7, "status": "CANDIDATE"}
        validate_destination(good, "s1")
        for bad in ({**good, "source": "GUESS"}, {**good, "confidence": 1.5}, {**good, "status": "REJECTED"},
                    {**good, "source": "MANUAL"}, {k: v for k, v in good.items() if k != "x"}):
            with self.assertRaises(DestinationError):
                validate_destination(bad, "s1")
        with self.assertRaises(DestinationError):
            validate_destination(good, "other-scene")
