"""Opening depth and accessible region (M8) on a controlled tunnel.

    python -m unittest part_b.tests.test_access -v
"""

from __future__ import annotations

import unittest

from part_b.scenes.common import make_block
from part_b.voids import analyze

I = [0.0, 0.0, 0.0, 1.0]


def tunnel(inner_width=1.2, length=3.0, height=1.0, back_wall=True):
    """Walls along y from 0 to length, roof on top, optional back wall at y = length.
    Open end at y = 0 (outward normal -y)."""
    t = 0.2
    hw = inner_width / 2 + t / 2
    blocks = [
        make_block("wall_a", "wall", [t, length, height], [-hw, length / 2, height / 2], I, fixed=True),
        make_block("wall_b", "wall", [t, length, height], [hw, length / 2, height / 2], I, fixed=True),
        make_block("roof", "slab", [inner_width + 2 * t, length, t], [0, length / 2, height + t / 2], I, fixed=True),
    ]
    if back_wall:
        blocks.append(make_block("back", "wall", [inner_width + 2 * t, t, height + t],
                                 [0, length + t / 2, (height + t) / 2], I, fixed=True))
    return {"scene_id": "tunnel", "blocks": blocks, "truth": {}}


def front_opening(voids):
    return next(o for o in voids["openings"] if o["normal"] == [0.0, -1.0, 0.0])


class TestAccess(unittest.TestCase):
    def test_dead_end_tunnel_depths(self):
        voids, _ = analyze(tunnel(), voxel=0.1, observation="full_geometry")
        o = front_opening(voids)
        self.assertTrue(o["enterable"])
        self.assertFalse(o["open_through"])
        self.assertAlmostEqual(o["straight_depth_m"], 3.0, delta=0.15)       # to the back wall
        self.assertAlmostEqual(o["reachable_depth_m"], 3.0, delta=0.4)       # crawl to the far end
        self.assertEqual(o["depth_m"], o["reachable_depth_m"])
        c = next(c for c in voids["cavities"] if c["id"] == o["cavity"])
        self.assertGreater(c["accessible_fraction"], 0.0)
        self.assertLessEqual(c["accessible_fraction"], 1.0)
        self.assertAlmostEqual(c["accessible_volume_m3"] + c["inaccessible_volume_m3"], c["volume_m3"], places=6)
        self.assertIn(c["access_status"], ("ACCESSIBLE", "PARTLY_ACCESSIBLE"))

    def test_open_through_tunnel_has_no_straight_depth(self):
        voids, _ = analyze(tunnel(back_wall=False), voxel=0.1, observation="full_geometry")
        o = front_opening(voids)
        self.assertTrue(o["open_through"])
        self.assertIsNone(o["straight_depth_m"])
        self.assertGreater(o["reachable_depth_m"], 2.5)

    def test_narrow_tunnel_is_not_enterable(self):
        voids, _ = analyze(tunnel(inner_width=0.4), voxel=0.05, observation="full_geometry")
        o = front_opening(voids)
        self.assertFalse(o["enterable"])
        self.assertIsNone(o["depth_m"])
        self.assertEqual(o["accessible_volume_m3"], 0.0)
        c = next(c for c in voids["cavities"] if c["id"] == o["cavity"])
        self.assertEqual(c["access_status"], "NOT_ENTERABLE_AT_RADIUS")

    def test_smaller_rescuer_can_enter(self):
        voids, _ = analyze(tunnel(inner_width=0.4), voxel=0.05, observation="full_geometry", rescuer_radius_m=0.15)
        self.assertTrue(front_opening(voids)["enterable"])


if __name__ == "__main__":
    unittest.main()
