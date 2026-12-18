"""API and integration tests for equilibrium and rescue-load assessment.

Expected values are closed-form, derived from the stated geometry (see comments). Nothing is taken from the solver.
Support scene: slab (2400 kg, 4.4 x 1.6 x 0.2 m, centre (3, 2, 2.1)) on two columns (800 kg, 0.4 x 0.4 x 2 m, centres
(1, 2, 1) and (5, 2, 1)) on the ground. Slab top surface z = 2.2 m.
Ground contact capacity is declared as 60 kN on each column, so the total ground reaction is capped at 120 kN.
Total self-weight = (800 + 800 + 2400) * 9.81 = 39240 N.
"""

import copy
import re
from pathlib import Path

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scientific import benchmarks, equilibrium as eq, load_assessment as la
from reconstruction.scientific.router import router
from reconstruction.scientific.rapier import provider as rapier

BASE = "/api/reconstruction/scientific"
G = 9.81
SELF_WEIGHT = (800.0 + 800.0 + 2400.0) * G
COLUMN_LIMITS = [{"objects": ["COL-A", "ground"], "max_normal_N": 60000.0},
                 {"objects": ["COL-B", "ground"], "max_normal_N": 60000.0}]
ROOT = Path(__file__).resolve().parents[3]


def _app():
    app = FastAPI()
    app.include_router(router)
    return app


client = TestClient(_app())


def _engine_or_skip():
    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")


def _scene(scale="OPERATOR_ESTIMATED", mode="OPERATOR_METRIC_HYPOTHESIS", provenance="OPERATOR_DEFINED"):
    c = copy.deepcopy(benchmarks._support_scene())
    c.update(analysis_mode=mode, scene_id="OP-LA-1" if mode == "OPERATOR_METRIC_HYPOTHESIS" else "SYNTH-LA-1",
             scale={"status": scale, "reason": "test"})
    for o in c["objects"]:
        o["provenance"] = provenance
    return c


def _rescuer(mass=80.0, x=3.0, y=2.0, z=2.2, rid="rescuer-1", block="SLAB"):
    return {"id": rid, "role": "rescuer", "block_id": block, "position_m": [x, y, z], "mass_kg": mass}


def _post(path, body):
    return client.post(f"{BASE}/{path}", json=body)


def _detail(res):
    b = res.json()
    return b.get("detail", b)


# ---- gate: the metric validation applies to the new endpoints too -----------------------

@pytest.mark.parametrize("path", ["equilibrium", "load-assessment"])
def test_relative_photo_geometry_is_refused_by_new_endpoints(path):
    relative = copy.deepcopy(benchmarks._relative_photo_scene())
    body = {"scene": relative, "loads": [_rescuer()],
            "configurations": {"entry": [_rescuer()], "return": [_rescuer()]}}
    res = _post(path, body)
    assert res.status_code == 422
    assert _detail(res)["code"] == "MODE_GATE"


@pytest.mark.parametrize("path", ["equilibrium", "load-assessment"])
def test_relative_scale_is_refused_by_new_endpoints_when_mode_is_metric(path):
    body = {"scene": _scene(scale="RELATIVE_ONLY"), "loads": [_rescuer()],
            "configurations": {"entry": [_rescuer()], "return": [_rescuer()]}}
    res = _post(path, body)
    assert res.status_code == 422
    assert _detail(res)["code"] == "SCALE_GATE"


# ---- real Rapier contacts, closed-form multipliers -------------------------------------

def test_unbounded_without_declared_compressive_strength():
    _engine_or_skip()
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()]})
    assert res.status_code == 200, res.text
    ev = res.json()["evaluation"]
    assert ev["status"] == "UNBOUNDED"
    assert ev["multiplier"] is None
    assert ev["bearing_capacity"]["status"] == "NOT_COMPUTABLE"


def test_centred_rescuer_multiplier_matches_closed_form():
    # Total ground reaction = 39240 + lam * 784.8 <= 120000  =>  lam = 80760 / 784.8 = 102.9052
    _engine_or_skip()
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()], "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 200, res.text
    ev = res.json()["evaluation"]
    assert ev["status"] == "OK"
    assert ev["multiplier"] == pytest.approx(80760.0 / (80.0 * G), rel=1e-6)
    assert ev["bearing_capacity"]["status"] == "DECLARED_CONTACT_LIMITS_APPLIED"
    assert ev["limiting_mode"] == "COMPRESSIVE_CONTACT_LIMIT"


def test_eccentric_rescuer_multiplier_matches_closed_form():
    # Offset e = 0.5 m from slab centre x = 3, columns at a = 2 m, middle-third half-width h = 0.4/6 m.
    # Two limits: total reaction 2 LR >= W + lam P gives 102.905; the eccentric side gives
    # lam = (2 a LR - W (a - h)) / (P (e + a - h)) = 85.4015. The smaller governs.
    _engine_or_skip()
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer(x=3.5)], "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 200, res.text
    ev = res.json()["evaluation"]
    assert ev["status"] == "OK"
    lr, w, a, h, p = 60000.0 - 800.0 * G, 2400.0 * G, 2.0, 0.4 / 6.0, 80.0 * G
    expected = min((2 * lr - w) / p, (2 * a * lr - w * (a - h)) / (p * (0.5 + a - h)))
    assert ev["multiplier"] == pytest.approx(expected, rel=1e-4)
    assert ev["multiplier"] < 102.9  # eccentricity reduces the multiplier
    # Both the compressive limit and the middle-third rule are at their bound at this optimum.
    assert any(a.startswith("middle_third") for a in ev["active_constraints"])
    assert any(a.startswith("compressive_limit") for a in ev["active_constraints"])


def test_limit_below_self_weight_is_infeasible_and_says_so():
    _engine_or_skip()
    limits = [{"objects": ["COL-A", "ground"], "max_normal_N": 5000.0},
              {"objects": ["COL-B", "ground"], "max_normal_N": 5000.0}]
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()], "contact_limits": limits})
    ev = res.json()["evaluation"]
    assert ev["status"] == "INFEASIBLE"
    assert ev["self_weight_feasible"] is False
    assert ev["multiplier"] is None


def test_residuals_are_reported_with_tolerance():
    _engine_or_skip()
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()], "contact_limits": COLUMN_LIMITS})
    r = res.json()["evaluation"]["residuals"]
    assert r["valid"] is True
    assert r["tolerance_relative"] == eq.RESIDUAL_TOL_REL
    assert r["force_N"] <= eq.RESIDUAL_TOL_REL * 1e6


# ---- entry versus return --------------------------------------------------------------

def test_return_configuration_has_lower_multiplier_than_entry_by_load_ratio():
    # Multiplier = 80760 / F_config. Entry: one 80 kg rescuer. Return: + 70 kg victim + 25 kg stretcher.
    _engine_or_skip()
    entry = [_rescuer(mass=80.0, rid="r1")]
    ret = [_rescuer(mass=80.0, rid="r1"),
           {"id": "victim", "role": "victim", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2], "mass_kg": 70.0},
           {"id": "stretcher", "role": "stretcher", "block_id": "SLAB", "position_m": [3.0, 2.0, 2.2],
            "mass_kg": 25.0}]
    res = _post("load-assessment", {"scene": _scene(), "configurations": {"entry": entry, "return": ret},
                                    "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 200, res.text
    body = res.json()
    e, r = body["entry"], body["return"]
    assert e["multiplier"] == pytest.approx(80760.0 / (80.0 * G), rel=1e-6)
    assert r["multiplier"] == pytest.approx(80760.0 / (175.0 * G), rel=1e-6)
    assert body["comparison"]["more_limiting_configuration"] == "return"
    assert r["configuration_force_N"] == pytest.approx(175.0 * G)


def test_each_configuration_is_evaluated_independently_and_route_is_not_assessed():
    _engine_or_skip()
    res = _post("load-assessment", {"scene": _scene(), "configurations": {"entry": [_rescuer()],
                                                                           "return": [_rescuer(mass=100.0)]},
                                    "contact_limits": COLUMN_LIMITS})
    body = res.json()
    assert body["route_structural_assessment"]["status"] == "NOT_COMPUTABLE"
    assert "not a structural result" in body["route_structural_assessment"]["reason"]
    assert body["entry"]["configuration"] == "entry" and body["return"]["configuration"] == "return"


# ---- explicit input refusals ----------------------------------------------------------

@pytest.mark.parametrize("bad_position", [[3.0, 2.0, 2.5], [9.0, 2.0, 2.2], [3.0, 9.0, 2.2]])
def test_load_position_outside_the_body_is_refused(bad_position):
    _engine_or_skip()
    load = _rescuer()
    load["position_m"] = bad_position
    res = _post("equilibrium", {"scene": _scene(), "loads": [load], "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 422
    assert _detail(res)["code"] == "INVALID_LOAD_POSITION"


@pytest.mark.parametrize("bad_mass", [0, -5, "80", None])
def test_invalid_mass_is_refused_and_never_defaulted(bad_mass):
    load = _rescuer()
    load["mass_kg"] = bad_mass
    res = _post("equilibrium", {"scene": _scene(), "loads": [load], "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 422
    assert _detail(res)["code"] == "INVALID_LOAD"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), True])
def test_non_finite_or_boolean_mass_is_refused_by_validator(bad):
    # JSON cannot carry NaN or Infinity, so this is checked on the validator directly.
    with pytest.raises(eq.ScientificError) as exc:
        la.validate_mass_kg(bad, "rescuer-1")
    assert exc.value.code == "INVALID_LOAD"


def test_load_on_unknown_block_is_refused():
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer(block="NOPE")],
                                "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 422
    assert _detail(res)["code"] == "INVALID_LOAD"


def test_contact_limit_for_unknown_object_is_refused():
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()],
                                "contact_limits": [{"objects": ["GHOST", "ground"], "max_normal_N": 1000}]})
    assert res.status_code == 422
    assert _detail(res)["code"] == "INVALID_INPUT"


def test_negative_contact_limit_is_refused():
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()],
                                "contact_limits": [{"objects": ["COL-A", "ground"], "max_normal_N": -1}]})
    assert res.status_code == 422


def test_missing_mass_returns_not_computable_with_names_not_invented_values():
    scene = _scene()
    for o in scene["objects"]:
        if o["id"] == "SLAB":
            o["mass_kg"] = None
            o["density_kg_m3"] = None
    res = _post("equilibrium", {"scene": scene, "loads": [_rescuer()], "contact_limits": COLUMN_LIMITS})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "NOT_COMPUTABLE"
    assert "SLAB" in body["missing_inputs"]


def test_configurations_must_name_entry_and_return():
    res = _post("load-assessment", {"scene": _scene(), "configurations": {"entry": [_rescuer()]}})
    assert res.status_code == 422


# ---- Rapier cross-check and worker constant --------------------------------------------

def test_ground_friction_mirror_matches_the_rapier_worker():
    assert la.worker_ground_friction() == pytest.approx(la.GROUND_FRICTION)


def test_contacts_report_geometric_points_and_rapier_cross_check():
    _engine_or_skip()
    res = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()], "contact_limits": COLUMN_LIMITS})
    checks = res.json()["contacts"]["rapier_cross_check"]
    assert len(checks) == 4
    by_pair = {c["pair"]: c for c in checks}
    corners = np.array(by_pair["COL-A|ground"]["geometric_points_m"])
    assert len(corners) == 4
    assert corners[:, 0].min() == pytest.approx(0.8) and corners[:, 0].max() == pytest.approx(1.2)
    assert corners[:, 1].min() == pytest.approx(1.8) and corners[:, 1].max() == pytest.approx(2.2)
    assert np.allclose(corners[:, 2], 0.0)
    ground_sum = sum(c["rapier_normal_force_N"] for c in checks if "ground" in c["pair"])
    assert ground_sum == pytest.approx(SELF_WEIGHT, rel=0.02)


def test_response_contains_contract_fields_and_assumptions():
    _engine_or_skip()
    body = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()],
                                 "contact_limits": COLUMN_LIMITS}).json()
    for key in ("status", "scene_id", "scene_revision", "analysis_mode", "scale_status", "units", "readiness",
                "hypothetical", "evaluation", "contacts", "engine", "assumptions", "limitations"):
        assert key in body, key
    assert body["hypothetical"] is True
    assert body["engine"]["name"].startswith("scipy.optimize.linprog")
    ev = body["evaluation"]
    for key in ("multiplier", "limiting_configuration_force_N", "contact_reactions", "residuals", "solver",
                "active_constraints", "missing_evidence", "bearing_capacity", "configuration_loads"):
        assert key in ev, key
    joined = " ".join(body["limitations"])
    assert "rigid-block" in joined.lower()
    assert "not a Factor of Safety" in joined


def test_synthetic_scene_is_labelled_not_hypothetical():
    _engine_or_skip()
    body = _post("equilibrium", {"scene": _scene(mode="SYNTHETIC_BENCHMARK", provenance="SYNTHETIC_BENCHMARK"),
                                 "loads": [_rescuer()], "contact_limits": COLUMN_LIMITS}).json()
    assert body["hypothetical"] is False
    assert body["readiness"]["synthetic"] is True


def test_no_bearing_capacity_is_reported_without_declared_strength():
    _engine_or_skip()
    ev = _post("equilibrium", {"scene": _scene(), "loads": [_rescuer()]}).json()["evaluation"]
    assert ev["bearing_capacity"]["compressive_strength_declared"] is False
    assert "No bearing capacity is reported" in ev["bearing_capacity"]["reason"]
    assert ev["bearing_capacity"]["slab_bearing_capacity"].startswith("NOT_COMPUTABLE")
