"""Route-based structural assessment benchmarks, checked against closed-form expectations.

Scene: the stable slab-on-columns benchmark (synthetic). Slab 2400 kg, top at z = 2.2 m, centre (3, 2). Columns
800 kg at x = 1 and x = 5 (a = 2 m from the centre). Ground contacts declared at 60 kN each. Walking surface z = 2.2 m.

Closed form for a sample at horizontal offset e from the slab centre, with |e| <= a and a configuration of mass m (N = m g):
    lam(e) = (L - m_c g - W_s / 2) / (N * (1/2 + |e| / (2a)))
where L = 60000 N, m_c g = 7848 N, W_s = 23544 N. For e = 0 this gives 102.905 for an 80 kg rescuer.
"""

import copy

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scientific import benchmarks, load_assessment as la, physics, route_structure as rs, scene_adapter
from reconstruction.scientific.contracts import VoxelState
from reconstruction.scientific.rapier import provider as rapier
from reconstruction.scientific.router import router

G = 9.81
L_LIMIT = 60000.0
MC_G = 800.0 * G
WS_HALF = 2400.0 * G / 2.0
A = 2.0
WALK_Z = 2.2
BOUNDS_MIN = [0.0, 0.0, 0.0]
BOUNDS_MAX = [6.0, 4.0, 3.0]
RES = 0.1
START = [1.2, 2.0, 2.4]
TARGET = [5.8, 2.0, 2.4]
LIMITS = [{"objects": ["COL-A", "ground"], "max_normal_N": L_LIMIT},
          {"objects": ["COL-B", "ground"], "max_normal_N": L_LIMIT}]
ENTRY = {"entry": [{"id": "r1", "role": "rescuer", "mass_kg": 80.0}]}
RETURN = {"entry": ENTRY["entry"],
          "return": [{"id": "r1", "role": "rescuer", "mass_kg": 80.0},
                     {"id": "victim", "role": "victim", "mass_kg": 70.0},
                     {"id": "stretcher", "role": "stretcher", "mass_kg": 25.0}]}


def _scene():
    return scene_adapter.from_contract(benchmarks._support_scene())


H_MID = 0.4 / 6.0  # middle third of a 0.4 m column footprint (no-tension bearing rule)
W_SLAB = 2400.0 * G
LR = L_LIMIT - MC_G  # per-column limit available to the slab reaction


def _lam(e, mass_kg):
    """Closed form, two limits: total reaction 2*LR >= W + lam P, and the eccentric side's middle-third bound."""
    p = mass_kg * G
    total = (2 * LR - W_SLAB) / p
    eccentric = (2 * A * LR - W_SLAB * (A - H_MID)) / (p * (abs(e) + A - H_MID))
    return min(total, eccentric)


def _run(scene=None, configs=ENTRY, limits=LIMITS, target=TARGET, sample_limit=rs.SAMPLE_LIMIT):
    scene = scene or _scene()
    items = rs.parse_config_items(configs)
    return rs.route_assessment(
        scene, bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX, resolution=RES, start=START, target=target,
        required_radius_m=0.05, max_routes=2, walking_z=WALK_Z, config_items=items, limits=limits,
        sim_config=physics.PhysicsConfig(), max_cells=None, max_expansions=500_000,
        sample_limit=sample_limit, default_state=VoxelState.FREE)


def _engine_or_skip():
    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")


@pytest.fixture(scope="module")
def walked():
    _engine_or_skip()
    return _run()


# ---- geometric routes exist and are structurally assessed ----------------------------------

def test_geometric_route_is_found_and_assessed(walked):
    assert walked["geometric"]["status"] == "GEOMETRIC_CANDIDATE"
    assert walked["structural"]["status"] == "ASSESSED"
    routes = walked["structural"]["routes"]
    assert len(routes) >= 1
    assert routes[0]["structural"]["sampled_positions"] >= 2


# ---- benchmark 1: evaluated samples match the closed form ---------------------------------

def test_evaluated_samples_match_closed_form_for_each_position(walked):
    checked = 0
    for route in walked["structural"]["routes"]:
        for s in route["structural"]["samples"]:
            x, y = s["x_m"], s["y_m"]
            if s["status"] != "EVALUATED" or not (1.0 <= x <= 5.0):
                continue
            e = x - 3.0
            expected = _lam(e, 80.0)
            got = s["configurations"]["entry"]["multiplier"]
            assert got == pytest.approx(expected, rel=1e-4), (x, y, got, expected)
            assert s["support_id"] == "SLAB"
            checked += 1
    assert checked >= 5, "too few evaluated samples to be a benchmark"


def test_centred_sample_matches_the_scene_closed_form(walked):
    centre = [s for r in walked["structural"]["routes"] for s in r["structural"]["samples"]
              if s["status"] == "EVALUATED" and abs(s["x_m"] - 3.0) < 0.06]
    assert centre, "no sample near the slab centre"
    assert centre[0]["configurations"]["entry"]["multiplier"] == pytest.approx(_lam(0.0, 80.0), rel=1e-4)


# ---- benchmark 2: weakest evaluated segment is the furthest sample from the centre ------

def test_weakest_evaluated_segment_is_the_most_eccentric_sample(walked):
    route = walked["structural"]["routes"][0]["structural"]
    weakest = route["weakest_evaluated_segment"]
    assert weakest is not None
    evaluated = [s for s in route["samples"] if s["status"] == "EVALUATED"]
    assert len(evaluated) >= 5
    analytic_min = min(_lam(s["x_m"] - 3.0, 80.0) for s in evaluated)
    assert weakest["multiplier"] == pytest.approx(analytic_min, rel=1e-4)
    assert weakest["configuration"] == "entry"


# ---- benchmark 3: unknown / unsupported samples stay NOT_COMPUTABLE --------------------

def test_samples_beyond_the_slab_are_not_computable_and_never_safe(walked):
    route = walked["structural"]["routes"][0]["structural"]
    beyond = [s for s in route["samples"] if s["x_m"] > 5.3]
    assert beyond, "route did not extend beyond the slab"
    for s in beyond:
        assert s["status"] == "NOT_COMPUTABLE"
        assert "No explicitly modelled supporting surface" in s["reason"]
    assert route["route_status"] == "PARTIALLY_EVALUATED"
    unknown_segments = [g for g in route["segments"] if g["status"] != "EVALUATED"]
    assert unknown_segments and all(g["status"] == "NOT_COMPUTABLE" for g in unknown_segments)
    assert all(r["structural"]["route_status"] not in {"SAFE", "SAFE_ROUTE"} for r in walked["structural"]["routes"])


# ---- benchmark 4: no declared strength -> unbounded samples, no value ----------------------

def test_without_declared_strength_only_eccentricity_bounds_samples():
    """With no compressive limit, a central sample is UNBOUNDED. Only the middle-third eccentricity rule can bound a
    sample, and then it is reported as BEARING_RESULTANT_LIMIT, never as a strength capacity."""
    _engine_or_skip()
    res = _run(limits=[])
    route = res["structural"]["routes"][0]["structural"]
    central = [s for s in route["samples"] if abs(s["x_m"] - 3.0) < 1.0 and s["status"] != "NOT_COMPUTABLE" or
               (abs(s["x_m"] - 3.0) < 1.0)]
    for s in route["samples"]:
        if abs(s["x_m"] - 3.0) < 1.0:
            assert s["status"] == "NOT_COMPUTABLE", s
            assert "No declared compressive strength" in s["reason"]
    for s in route["samples"]:
        if s["status"] == "EVALUATED":
            assert s["configurations"]["entry"]["limiting_mode"] == "BEARING_RESULTANT_LIMIT"
    assert central
    assert route["weakest_evaluated_segment"] is None or route["weakest_evaluated_segment"]["multiplier"] > 0


# ---- benchmark 5: ambiguous supports are not assumed load-bearing -------------------------

def test_two_overlapping_supports_at_walking_height_are_ambiguous():
    contract = copy.deepcopy(benchmarks._support_scene())
    twin = copy.deepcopy(next(o for o in contract["objects"] if o["id"] == "SLAB"))
    twin.update(id="SLAB2", dimensions=[1.0, 1.0, 0.2], position=[3.0, 2.0, 2.1], mass_kg=100.0)
    contract["objects"].append(twin)
    scene = scene_adapter.from_contract(contract)
    cls = rs.classify_sample(scene, 3.0, 2.0, WALK_Z)
    assert cls["status"] == "NOT_COMPUTABLE"
    assert "Ambiguous" in cls["reason"]


def test_sample_on_ground_walking_surface_is_not_structural():
    cls = rs.classify_sample(_scene(), 3.0, 2.0, 0.0)
    assert cls["status"] == "NOT_COMPUTABLE"
    assert "fixed ground" in cls["reason"]


# ---- benchmark 6: entry and return are independent and scale with mass ---------------------

def test_return_configuration_scales_inversely_with_its_mass_at_every_sample():
    res = _run(configs=RETURN)
    route = res["structural"]["routes"][0]["structural"]
    checked = 0
    for s in route["samples"]:
        if s["status"] != "EVALUATED":
            continue
        entry = s["configurations"]["entry"]["multiplier"]
        ret = s["configurations"]["return"]["multiplier"]
        e = s["x_m"] - 3.0
        assert ret == pytest.approx(_lam(e, 175.0), rel=1e-4)
        assert entry == pytest.approx(_lam(e, 80.0), rel=1e-4)
        checked += 1
    assert checked >= 5


# ---- contact cache reuse across samples of one revision -------------------------------

def test_contact_model_is_built_once_per_scene_revision():
    _engine_or_skip()
    scene = _scene()
    first = la.context_for(scene, LIMITS, physics.PhysicsConfig())
    second = la.context_for(scene, LIMITS, physics.PhysicsConfig())
    assert second["cache_hit"] is True
    assert second["key"] == first["key"]
    changed = scene_adapter.from_contract(scene.source.update("SLAB", {"mass_kg": 2500.0}).to_contract())
    assert changed.revision == scene.revision + 1  # new revision: must not reuse the old model
    third = la.context_for(changed, LIMITS, physics.PhysicsConfig())
    assert third["key"] != first["key"]
    assert third["cache_hit"] is False


# ---- gate: relative geometry never reaches the structural model ---------------------------

def test_route_structure_endpoint_refuses_relative_geometry():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    body = {"scene": benchmarks._relative_photo_scene(), "bounds_min": BOUNDS_MIN, "bounds_max": BOUNDS_MAX,
            "resolution_m": RES, "start_m": START, "target_m": TARGET, "walking_surface_z_m": WALK_Z,
            "configurations": ENTRY}
    res = client.post("/api/reconstruction/scientific/route-structure", json=body)
    assert res.status_code == 422
    detail = res.json().get("detail", res.json())
    assert detail["code"] == "MODE_GATE"
