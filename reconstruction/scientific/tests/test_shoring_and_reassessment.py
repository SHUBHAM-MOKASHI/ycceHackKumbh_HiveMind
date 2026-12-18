"""Hypothetical shoring and post-removal structural reassessment.

Statics bounds used (independent of solver internals), for the 80 kg entry configuration on the support scene:
  * the total slab reaction is at most the column allowances plus any declared support capacity:
        W_s + lam P <= 2 LR + C_support        (LR = L - m_c g = 52152 N per column)
  * adding a fixed support with no declared capacity only enlarges the feasible set, so no multiplier may decrease.
Everything here is HYPOTHETICAL. Nothing asserts that a support is a recommendation.
"""

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scientific import benchmarks, physics, route_structure as rs, scene_adapter
from reconstruction.scientific.contracts import ScientificError
from reconstruction.scientific.rapier import provider as rapier
from reconstruction.scientific.router import router
from reconstruction.scientific.tests.test_route_structure import (
    ENTRY, LIMITS, WALK_Z, L_LIMIT, MC_G, G, _scene, _run, BOUNDS_MIN, BOUNDS_MAX, RES, START, TARGET)

W_SLAB = 2400.0 * G
LR = L_LIMIT - MC_G
TOL = 1e-6


def _candidate(**over):
    base = {"id": "SHORE-1", "x_m": 3.0, "y_m": 2.0, "width_m": 0.6, "depth_m": 0.6, "top_z_m": 2.0,
            "member_id": "SLAB", "friction": 0.6}
    base.update(over)
    return base


def _params():
    return dict(bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX, resolution=RES, start=START, target=TARGET,
                required_radius_m=0.05, max_routes=2, max_cells=None, max_expansions=500_000,
                default_state=__import__("reconstruction.scientific.contracts", fromlist=["VoxelState"]).VoxelState.FREE)


def _engine_or_skip():
    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")


# ---- geometric admissibility (no engine needed) --------------------------------------------

@pytest.mark.parametrize("over,code", [
    ({"friction": 5.0}, "INVALID_INPUT"),
    ({"id": "COL-A"}, "INVALID_INPUT"),
    ({"x_m": 3.0, "width_m": 8.0}, "OUTSIDE_BOUNDS"),
    ({"x_m": 0.2, "width_m": 0.2}, "NO_CONTACT_WITH_MEMBER"),
    ({"top_z_m": 1.5}, "NO_CONTACT_WITH_MEMBER"),
    ({"x_m": 1.0, "y_m": 2.0, "width_m": 0.4}, "COLLISION"),
])
def test_refused_candidates_carry_a_specific_code(over, code):
    scene = _scene()
    verdict = rs.validate_support(scene, _candidate(**over), [], 0.05, BOUNDS_MIN, BOUNDS_MAX)
    assert verdict["accepted"] is False
    assert verdict["code"] == code, verdict


def test_candidate_obstructing_the_baseline_route_is_refused():
    scene = _scene()
    # A route waypoint inside the support's vertical band and within the clearance radius of its footprint.
    verdict = rs.validate_support(scene, _candidate(), [[3.0, 2.0, 1.0]], 0.05, BOUNDS_MIN, BOUNDS_MAX)
    assert verdict == {**verdict, "accepted": False, "code": "OBSTRUCTS_BASELINE_ROUTE"}


def test_candidate_clear_of_the_route_is_accepted_for_evaluation():
    scene = _scene()
    verdict = rs.validate_support(scene, _candidate(), [[3.0, 2.0, 2.4]], 0.05, BOUNDS_MIN, BOUNDS_MAX)
    assert verdict["accepted"] is True
    assert verdict["code"] == "ACCEPTED_FOR_EVALUATION"


def test_endpoint_refuses_a_shoring_request_without_candidates():
    _engine_or_skip()
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    res = client.post("/api/reconstruction/scientific/shoring-evaluation", json={
        "scene": benchmarks._support_scene(), "candidates": [], "start_m": START, "target_m": TARGET,
        "bounds_min": BOUNDS_MIN, "bounds_max": BOUNDS_MAX, "resolution": RES, "walking_surface_z_m": WALK_Z,
        "configurations": ENTRY, "contact_limits": LIMITS})
    assert res.status_code == 422


# ---- evaluated hypothetical support (engine required) ----------------------------------------

@pytest.fixture(scope="module")
def shored_declared():
    _engine_or_skip()
    scene = _scene()
    base = _run(scene)
    cand = _candidate(capacity_N=10000.0)
    result = rs.shoring_evaluation(scene, params=_params(), candidates=[cand], limits=LIMITS,
                                   sim_config=physics.PhysicsConfig(), walking_z=WALK_Z,
                                   config_items=rs.parse_config_items(ENTRY))
    return base, result["candidates"][0]


def test_declared_capacity_is_a_contact_limit_and_bounded_by_statics(shored_declared):
    base, entry = shored_declared
    assert entry["validation"]["accepted"] is True, entry
    assert entry["support_capacity"]["declared"] is True
    before = entry["structural_before"]["weakest_evaluated_multiplier_over_routes"]
    after = entry["structural_after"]["weakest_evaluated_multiplier_over_routes"]
    assert before is not None and after is not None
    p = 80.0 * G
    ceiling = (2 * LR + 10000.0 - W_SLAB) / p
    assert after <= ceiling + 1e-4, (after, ceiling)
    assert after >= before - 1e-6, (before, after)


def test_undeclared_capacity_is_reported_as_not_bounded_and_withheld_from_ranking():
    _engine_or_skip()
    scene = _scene()
    result = rs.shoring_evaluation(scene, params=_params(), candidates=[_candidate()], limits=LIMITS,
                                   sim_config=physics.PhysicsConfig(), walking_z=WALK_Z,
                                   config_items=rs.parse_config_items(ENTRY))
    entry = result["candidates"][0]
    assert entry["validation"]["accepted"] is True
    assert entry["support_capacity"]["declared"] is False
    assert "No support capacity declared" in entry["support_capacity"]["reason"]
    # An undeclared support is treated as unbounded, so its gain is withheld from the result and from ranking.
    assert entry["modelled_change_in_weakest_multiplier"] is None
    assert entry["unbounded_support_gain_withheld"] is True
    assert result["ranking_by_modelled_change"] == []
    assert entry["structural_after"]["status"] == "WITHHELD"
    assert "weakest_evaluated_multiplier_over_routes" not in entry["structural_after"]
    assert entry["note"].lower().startswith("hypothetical")
    assert result["ranking_note"].startswith("Ordering by the modelled change")


def test_hypothetical_scene_revision_advances_and_original_is_untouched():
    _engine_or_skip()
    scene = _scene()
    original_ids = set(scene.objects)
    hyp = rs.add_support(scene, _candidate())
    assert hyp.revision == scene.revision + 1
    assert "SHORE-1" in hyp.objects and "SHORE-1" not in scene.objects
    assert set(scene.objects) == original_ids
    assert hyp.objects["SHORE-1"].fixed is True


# ---- post-removal structural reassessment (engine required) ---------------------------------

def test_removal_reassessment_endpoint_reports_before_and_after_structure():
    _engine_or_skip()
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    res = client.post("/api/reconstruction/scientific/removal/reassess-structural", json={
        "scene": benchmarks._support_scene(), "block_id": "COL-B", "start_m": START, "target_m": TARGET,
        "bounds_min": BOUNDS_MIN, "bounds_max": BOUNDS_MAX, "resolution_m": RES, "walking_surface_z_m": WALK_Z, "default_state": "FREE",
        "configurations": ENTRY, "contact_limits": LIMITS, "required_radius_m": 0.05, "max_routes": 2})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["hypothetical"] is True
    assert body["removed_id"] == "COL-B"
    assert set(body["structural"]) == {"before", "after", "change"}
    assert body["structural"]["before"]["structural"]["status"] == "ASSESSED"
    assert body["structural"]["change"]["note"].startswith("Modelled values only")
