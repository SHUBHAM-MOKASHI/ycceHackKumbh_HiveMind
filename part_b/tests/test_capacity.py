"""Equilibrium LP, load cases, FoS status and shoring candidates (no pybullet needed).

    python -m unittest part_b.tests.test_capacity -v
"""

from __future__ import annotations

import json
import os
import unittest

import numpy as np

from part_b.capacity.assess import (LoadCase, Material, assess, geometric_checks, load_points,
                                    prop_as_support, prop_candidates, target_status)
from part_b.capacity.lp import PointLoad, solve
from part_b.scenes.common import make_block

IDENTITY = [0.0, 0.0, 0.0, 1.0]
G = 9.81


def block_on_ground(dims, mass=None, mu_note=""):
    """One free box resting on the ground with a full-face contact (4 vertices)."""
    b = make_block("b", "debris", dims, [0.0, 0.0, dims[2] / 2.0], IDENTITY, fixed=False)
    if mass is not None:
        b["mass"] = mass
    hx, hy = dims[0] / 2.0, dims[1] / 2.0
    c = {"id": "c0", "a": "b", "b": "ground", "normal": [0.0, 0.0, -1.0], "area": dims[0] * dims[1],
         "vertices": [[-hx, -hy, 0.0], [hx, -hy, 0.0], [hx, hy, 0.0], [-hx, hy, 0.0]]}
    return {"scene_id": "t", "blocks": [b], "contacts": [c]}


class TestLPAnalytic(unittest.TestCase):
    def test_tipping_load_matches_hand_calculation(self):
        # W b / 2 = lambda F h  ->  lambda = W b / (2 F h)
        s = block_on_ground([0.4, 0.4, 2.0], mass=500.0)
        F, h = 100.0, 1.8
        r = solve(s, [PointLoad("b", [0.0, 0.0, h], [F, 0.0, 0.0])], mu=10.0)  # high mu: tipping governs
        expected = 500.0 * G * 0.4 / (2 * F * h)
        self.assertEqual(r.status, "ADMISSIBLE")
        self.assertAlmostEqual(r.lambda_max, expected, delta=expected * 1e-4)

    def test_sliding_load_matches_inscribed_pyramid(self):
        # load along a pyramid axis at the base: lambda = (mu / sqrt 2) W / F
        s = block_on_ground([2.0, 2.0, 0.2], mass=1000.0)
        F, mu = 1000.0, 0.6
        r = solve(s, [PointLoad("b", [0.0, 0.0, 0.0], [0.0, F, 0.0])], mu=mu)
        expected = (mu / np.sqrt(2)) * 1000.0 * G / F
        self.assertAlmostEqual(r.lambda_max, expected, delta=expected * 1e-4)

    def test_vertical_load_on_ground_block_has_no_mechanism(self):
        s = block_on_ground([1.0, 1.0, 0.5], mass=1200.0)
        r = solve(s, [PointLoad("b", [0.0, 0.0, 0.5], [0.0, 0.0, -1962.0])])
        self.assertTrue(r.capped)

    def test_unsupported_block_is_inadmissible(self):
        s = block_on_ground([1.0, 1.0, 1.0])
        s["contacts"] = []
        self.assertEqual(solve(s, maximize=False).status, "DEAD_LOAD_INADMISSIBLE")

    def test_bearing_cap_limits_lambda(self):
        # cap: sigma A >= W + lambda F  ->  lambda = (sigma A - W) / F
        s = block_on_ground([0.1, 0.1, 0.1], mass=10.0)
        sigma = 1e6
        r = solve(s, [PointLoad("b", [0.0, 0.0, 0.1], [0.0, 0.0, -1000.0])], sigma_c_pa=sigma)
        expected = (sigma * 0.01 - 10.0 * G) / 1000.0
        self.assertAlmostEqual(r.lambda_max, expected, delta=1e-6)

    def test_support_prop_restores_equilibrium(self):
        from part_b.capacity.lp import Support

        s = block_on_ground([1.0, 1.0, 1.0])
        s["contacts"] = []
        prop = Support("p", "b", [[-0.5, -0.5, 0.0], [0.5, -0.5, 0.0], [0.5, 0.5, 0.0], [-0.5, 0.5, 0.0]], [0, 0, 1])
        self.assertEqual(solve(s, supports=[prop], maximize=False).status, "ADMISSIBLE")


class TestLoadCaseAndStatus(unittest.TestCase):
    def test_rescuer_load_conversion(self):
        lc = LoadCase("b")
        self.assertAlmostEqual(lc.magnitude_n, 1962.0)
        pts = load_points(block_on_ground([1.0, 1.0, 0.5]), lc)
        self.assertEqual(len(pts), 4)
        self.assertAlmostEqual(sum(p.force[2] for p in pts), -1962.0)
        self.assertTrue(all(abs(p.point[2] - 0.5) < 1e-9 for p in pts))  # on the top face

    def test_target_status_rules(self):
        unknown = Material()
        ok = {"mode": "rigid", "status": "ASSESSED", "fos": 5.0}
        low = {"mode": "rigid", "status": "ASSESSED", "fos": 1.4}
        missing = {"mode": "bearing", "status": "NOT_ASSESSABLE", "fos": None}
        self.assertEqual(target_status([low, missing], unknown)["target_status"], "TARGET_NOT_MET")
        self.assertEqual(target_status([ok, missing], unknown)["target_status"], "NOT_ASSESSABLE")
        bearing = {"mode": "bearing", "status": "ASSESSED", "fos": 3.0}
        self.assertEqual(target_status([ok, bearing], Material(2e7, "lab", "ASSUMED"))["target_status"], "NOT_ASSESSABLE")
        sourced = target_status([ok, bearing], Material(2e7, "core test #12", "MEASURED"))
        self.assertEqual(sourced["target_status"], "TARGET_MET")
        self.assertEqual(sourced["governing_mode"], "bearing")
        exact = {"mode": "bearing", "status": "ASSESSED", "fos": 2.0}
        self.assertEqual(target_status([ok, exact], Material(2e7, "s", "SOURCED"))["target_status"], "TARGET_MET")

    def test_assess_unknown_material_is_not_assessable(self):
        r = assess(block_on_ground([1.0, 1.0, 0.5]), LoadCase("b"))
        self.assertEqual(r["target_status"], "NOT_ASSESSABLE")
        modes = {m["mode"].split(" ")[0]: m for m in r["fos_modes"]}
        self.assertEqual(modes["contact_bearing"]["status"], "NOT_ASSESSABLE")
        self.assertEqual(modes["fem_member_check"]["status"], "UNAVAILABLE")
        self.assertEqual(r["rescuer"]["load_n"], 1962.0)

    def test_geometric_check_flags_overhang(self):
        s = block_on_ground([1.0, 1.0, 0.5])
        s["contacts"][0]["vertices"] = [[0.6, -0.5, 0], [1.0, -0.5, 0], [1.0, 0.5, 0], [0.6, 0.5, 0]]
        self.assertEqual(geometric_checks(s)["b"]["status"], "COM_OUTSIDE_SUPPORT")


class TestShoringCandidates(unittest.TestCase):
    def test_props_under_raised_slab(self):
        slab = make_block("slab", "slab", [3.0, 2.0, 0.2], [0.0, 0.0, 2.1], IDENTITY, fixed=False)
        post = make_block("post", "debris", [0.3, 0.3, 2.0], [1.0, 0.0, 1.0], IDENTITY, fixed=False)
        s = {"scene_id": "t", "blocks": [slab, post], "contacts": []}
        cands = prop_candidates(s, "slab")
        self.assertTrue(cands)
        for p in cands:
            self.assertAlmostEqual(p["top"][2], 2.0, places=6)        # underside of the slab
            # the prop's footprint (0.15 m plate) must not overlap the post (0.3 m square at x = 1)
            self.assertFalse(abs(p["top"][0] - 1.0) < 0.225 and abs(p["top"][1]) < 0.225, p["id"])
            self.assertEqual(prop_as_support(p).normal_into_block, [0.0, 0.0, 1.0])
        self.assertNotIn("PROP-slab-21", [p["id"] for p in cands])


if __name__ == "__main__":
    unittest.main()


class TestShoringRecommend(unittest.TestCase):
    def _v_scene(self):
        from part_b.physics import client
        from part_b.scenes import registry

        if not client.available():
            self.skipTest("physics env not installed")
        return client, client.run_job({"op": "settle", "scene": registry.generate("v_shape", {}, 42)})

    def test_lp_only_recommendation_is_marked_not_simulated(self):
        from part_b.capacity.shoring import recommend

        _, s = self._v_scene()
        ks = {"blocks": [{"removed_block_id": "wall_left", "label": "KEYSTONE", "moved_blocks": ["slab_left"], "risk": "RED"}]}
        r = recommend(s, LoadCase("slab_left"), keystones=ks)
        self.assertEqual(r["status"], "OK")
        self.assertTrue(all(not p["simulated"] for p in r["props"]))
        self.assertTrue(all(p["capacity_status"] == "NOT_ASSESSABLE" for p in r["props"]))
        self.assertIn(r["shoring"]["target_status_after"], ("NOT_ASSESSABLE", "TARGET_NOT_MET", "TARGET_MET"))
        self.assertFalse(r["shoring"]["achieved"])  # no sourced material or prop rating

    def test_simulation_picks_props_that_stop_the_slab(self):
        from part_b.capacity.shoring import recommend

        client, s = self._v_scene()
        ks = {"blocks": [{"removed_block_id": "wall_left", "label": "KEYSTONE", "moved_blocks": ["slab_left"], "risk": "RED"}]}
        r = recommend(s, LoadCase("slab_left"), keystones=ks, run_job=client.run_job, sim_top_k=3)
        left = [p for p in r["props"] if p["block_id"] == "slab_left"]
        self.assertTrue(left)
        self.assertTrue(all(p["simulation_safe"] for p in left))
        self.assertTrue(all(p["simulation_max_displacement_m"] <= 0.05 for p in left))
        self.assertTrue(any(row["lp_sim_agree"] is False for row in r["simulation_checks"]))  # disagreement reported

    def test_central_support_needs_props_under_both_slabs(self):
        # A-frame: removing support_center drops both slabs; props under one slab cannot hold it.
        from part_b.capacity.shoring import recommend
        from part_b.physics import client
        from part_b.scenes import registry

        if not client.available():
            self.skipTest("physics env not installed")
        s = client.run_job({"op": "settle", "scene": registry.generate("a_frame", {}, 0)})
        ks = {"blocks": [{"removed_block_id": "support_center", "label": "KEYSTONE",
                          "moved_blocks": ["slab_left", "slab_right"], "risk": "RED"}]}
        r = recommend(s, LoadCase("slab_left"), keystones=ks, run_job=client.run_job, sim_top_k=3)
        self.assertEqual(len(r["cross_block_checks"]), 1)
        chk = r["cross_block_checks"][0]
        self.assertEqual(chk["keystone"], "support_center")
        self.assertEqual({p["block_id"] for p in r["props"]}, {"slab_left", "slab_right"})
        row = next(x for x in r["removal_check"] if x["removed_block_id"] == "support_center")
        self.assertEqual(row["label_without"], "KEYSTONE")
        self.assertLess(row["with_props_m"], row["without_props_m"] / 5)   # simulated, not asserted safe by fiat
        self.assertTrue(all(p["combined_for"] == "support_center" for p in r["props"]))
