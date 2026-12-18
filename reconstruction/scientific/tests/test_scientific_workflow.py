"""End-to-end verification of the scientific workflow on ONE deterministic benchmark (synthetic slab on two columns).

Each step runs through the HTTP API, and each uses the output of the previous step. Expected values come from the
closed forms in test_route_structure.py and the statics bounds in test_shoring_and_reassessment.py.
Everything is HYPOTHETICAL and rigid-block. Nothing here is a safety classification.
"""

import math

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scientific import benchmarks
from reconstruction.scientific.rapier import provider as rapier
from reconstruction.scientific.router import router
from reconstruction.scientific.tests.test_route_structure import (
    ENTRY, RETURN, LIMITS, WALK_Z, G, L_LIMIT, MC_G, START, TARGET, BOUNDS_MIN, BOUNDS_MAX, RES, _lam)

P = "/api/reconstruction/scientific"
LR = L_LIMIT - MC_G
W = 2400.0 * G
RESCUER = {"id": "rescuer-1", "role": "rescuer", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2], "mass_kg": 80.0}
SHORE = {"id": "SHORE-1", "x_m": 3.0, "y_m": 2.0, "width_m": 0.6, "depth_m": 0.6, "top_z_m": 2.0,
         "member_id": "SLAB", "friction": 0.6, "capacity_N": 10000.0}
SHORE_KEY = "SHORE-1|SLAB"


@pytest.fixture(scope="module")
def client():
    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _route_body(scene, limits, configs=ENTRY, default="FREE"):
    return {"scene": scene, "start_m": START, "target_m": TARGET, "bounds_min": BOUNDS_MIN,
            "bounds_max": BOUNDS_MAX, "resolution_m": RES, "walking_surface_z_m": WALK_Z,
            "default_state": default, "configurations": configs, "contact_limits": limits,
            "required_radius_m": 0.05, "max_routes": 2}


@pytest.fixture(scope="module")
def chain(client):
    """Runs the chain once and stores the artefacts for the individual assertions."""
    out = {}
    base_scene = benchmarks._support_scene()

    # 1. Initial equilibrium on the centred rescuer.
    r = client.post(f"{P}/equilibrium", json={"scene": base_scene, "loads": [RESCUER], "contact_limits": LIMITS})
    assert r.status_code == 200, r.text
    out["equilibrium"] = r.json()

    # 2. Entry and return load assessment.
    ret = [{"id": "rescuer-1", "role": "rescuer", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2], "mass_kg": 80.0},
           {"id": "victim", "role": "victim", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2], "mass_kg": 70.0},
           {"id": "stretcher", "role": "stretcher", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2], "mass_kg": 25.0}]
    r = client.post(f"{P}/load-assessment", json={
        "scene": base_scene, "configurations": {"entry": [RESCUER], "return": ret}, "contact_limits": LIMITS})
    assert r.status_code == 200, r.text
    out["load"] = r.json()

    # 3. Candidate route assessment on the intact scene.
    r = client.post(f"{P}/route-structure", json=_route_body(base_scene, LIMITS, RETURN))
    assert r.status_code == 200, r.text
    out["route"] = r.json()

    # 4 + 5. Hypothetical removal of COL-B, then post-removal structural and geometric reassessment.
    r = client.post(f"{P}/removal/reassess-structural",
                    json={**_route_body(base_scene, LIMITS, ENTRY), "block_id": "COL-B"})
    assert r.status_code == 200, r.text
    out["removal"] = r.json()

    # 6. Explicit hypothetical shoring.
    r = client.post(f"{P}/shoring-evaluation", json={**_route_body(base_scene, LIMITS, ENTRY), "candidates": [SHORE]})
    assert r.status_code == 200, r.text
    out["shoring"] = r.json()
    out["shore_entry"] = out["shoring"]["candidates"][0]
    return out


def test_1_initial_equilibrium_matches_closed_form(chain):
    ev = chain["equilibrium"]["evaluation"]
    assert ev["status"] == "OK"
    assert ev["multiplier"] == pytest.approx((2 * LR - W) / (80 * G), rel=1e-4)
    assert chain["equilibrium"]["hypothetical"] is False  # SYNTHETIC_BENCHMARK is a benchmark, not a hypothesis


def test_2_entry_and_return_are_evaluated_independently(chain):
    body = chain["load"]
    assert body["entry"]["status"] == "OK" and body["return"]["status"] == "OK"
    assert body["entry"]["multiplier"] == pytest.approx((2 * LR - W) / (80 * G), rel=1e-4)
    # Return carries 80 + 70 + 25 kg on the same slab: lower multiplier, not summed with entry.
    assert body["return"]["multiplier"] == pytest.approx((2 * LR - W) / (175 * G), rel=1e-4)
    assert body["comparison"]["more_limiting_configuration"] == "return"


def test_3_candidate_route_is_assessed_and_samples_match_closed_form(chain):
    route = chain["route"]["structural"]["routes"][0]
    assert route["structural"]["route_status"] in ("FULLY_EVALUATED", "PARTIALLY_EVALUATED")
    for s in route["structural"]["samples"]:
        if s["status"] == "EVALUATED" and 1.0 <= s["x_m"] <= 5.0:
            ret_mult = s["configurations"]["return"]["multiplier"]
            assert ret_mult == pytest.approx(_lam(s["x_m"] - 3.0, 175.0), rel=1e-4)


def test_4_weakest_evaluated_segment_is_the_minimum_over_samples_and_configurations(chain):
    route = chain["route"]["structural"]["routes"][0]["structural"]
    weakest = route["weakest_evaluated_segment"]
    evaluated = [s for s in route["samples"] if s["status"] == "EVALUATED"]
    assert evaluated, "the candidate route must have evaluated samples"
    per_sample = [min(c["multiplier"] for c in s["configurations"].values()) for s in evaluated]
    assert weakest["multiplier"] == pytest.approx(min(per_sample), rel=1e-9)
    assert weakest["multiplier"] > 0


def test_5_removal_gives_before_and_after_structure(chain):
    body = chain["removal"]
    assert body["removed_id"] == "COL-B"
    assert body["hypothetical"] is True
    assert body["structural"]["before"]["structural"]["status"] == "ASSESSED"
    assert body["structural"]["after"]["geometric"] is not None


def test_6_shoring_candidate_is_accepted_with_declared_capacity(chain):
    e = chain["shore_entry"]
    assert e["validation"]["accepted"] is True, e
    assert e["support_capacity"]["declared"] is True
    assert e["support_limit_key"] == SHORE_KEY
    assert e["hypothetical_scene"]["scene_revision"] > chain["shoring"]["scene_revision"]


def test_7_shoring_improvement_respects_statics_ceiling(chain):
    e = chain["shore_entry"]
    before = e["structural_before"]["weakest_evaluated_multiplier_over_routes"]
    after = e["structural_after"]["weakest_evaluated_multiplier_over_routes"]
    ceiling = (2 * LR + 10000.0 - W) / (80 * G)
    assert before is not None and after is not None
    assert before - 1e-6 <= after <= ceiling + 1e-4


def test_8_post_shoring_equilibrium_uses_declared_support_limit(client, chain):
    """Re-runs equilibrium on the hypothetical scene returned by the shoring endpoint."""
    hyp = chain["shore_entry"]["hypothetical_scene"]
    limits = LIMITS + [{"objects": ["SHORE-1", "SLAB"], "max_normal_N": 10000.0}]
    r = client.post(f"{P}/equilibrium", json={"scene": hyp, "loads": [RESCUER], "contact_limits": limits})
    assert r.status_code == 200, r.text
    ev = r.json()["evaluation"]
    assert ev["status"] == "OK"
    ceiling = (2 * LR + 10000.0 - W) / (80 * G)
    assert ev["multiplier"] <= ceiling + 1e-4
    assert ev["multiplier"] > (2 * LR - W) / (80 * G)  # the support raises the centred multiplier


def test_9_post_shoring_route_reassessment(client, chain):
    hyp = chain["shore_entry"]["hypothetical_scene"]
    limits = LIMITS + [{"objects": ["SHORE-1", "SLAB"], "max_normal_N": 10000.0}]
    r = client.post(f"{P}/route-structure", json=_route_body(hyp, limits, ENTRY))
    assert r.status_code == 200, r.text
    st = r.json()["structural"]
    assert st["status"] == "ASSESSED"


def test_10_undeclared_capacity_never_yields_a_finite_improvement_claim(client):
    base_scene = benchmarks._support_scene()
    undeclared = {k: v for k, v in SHORE.items() if k != "capacity_N"}
    r = client.post(f"{P}/shoring-evaluation", json={**_route_body(base_scene, LIMITS, ENTRY), "candidates": [undeclared]})
    assert r.status_code == 200, r.text
    e = r.json()["candidates"][0]
    assert e["validation"]["accepted"] is True
    assert e["support_capacity"]["declared"] is False
    assert e["modelled_change_in_weakest_multiplier"] is None
    assert e["unbounded_support_gain_withheld"] is True
    assert e["support_limit_key"] is None
    assert r.json()["ranking_by_modelled_change"] == []
    # No post-shoring multiplier is reported, so no finite improvement can be read from the response.
    assert e["structural_after"]["status"] == "WITHHELD"
    assert "weakest_evaluated_multiplier_over_routes" not in e["structural_after"]
    assert "65.2" not in r.text and "65.21" not in r.text
