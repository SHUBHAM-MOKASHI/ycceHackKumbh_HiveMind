"""Backend metric gate tests. These post scenes directly to the API, bypassing all frontend validation.

Every test here sends a request the frontend would refuse. The backend must refuse it independently.
"""

import copy

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scientific import benchmarks, removal, scene_adapter, validation
from reconstruction.scientific.contracts import ScientificError
from reconstruction.scientific.router import router
from reconstruction.scientific.rapier import provider as rapier

BASE = "/api/reconstruction/scientific"
BOUNDS = {"bounds_min": [0, 0, 0], "bounds_max": [6, 4, 3], "resolution_m": 0.1,
          "start_m": [0.5, 0.5, 1.0], "target_m": [5.5, 3.5, 1.0], "block_id": "COL-A"}

METRIC_ENDPOINTS = ["occupancy", "route", "removal", "removal/reassess", "contacts", "keystones"]


def _app():
    app = FastAPI()
    app.include_router(router)
    return app


client = TestClient(_app())


def _synthetic_contract():
    return benchmarks._support_scene()


def _operator_contract(scale_status="OPERATOR_ESTIMATED", provenance="OPERATOR_DEFINED",
                       verification="UNVERIFIED", scene_id="OP-GATE-1"):
    c = copy.deepcopy(_synthetic_contract())
    c["analysis_mode"] = "OPERATOR_METRIC_HYPOTHESIS"
    c["scene_id"] = scene_id
    c["scale"] = {"status": scale_status, "reason": "test scale"}
    for obj in c["objects"]:
        obj["provenance"] = provenance
        obj["verification_status"] = verification
    return c


def _post(endpoint, contract, **extra):
    return client.post(f"{BASE}/{endpoint}", json={"scene": contract, **BOUNDS, **extra})


def _detail(res):
    body = res.json()
    return body.get("detail", body)


# ---- 1. Relative photographic geometry never reaches a metric engine ------------------------

@pytest.mark.parametrize("endpoint", METRIC_ENDPOINTS)
def test_relative_photo_scene_refused_by_every_metric_endpoint(endpoint):
    res = _post(endpoint, benchmarks._relative_photo_scene())
    assert res.status_code == 422
    assert _detail(res)["code"] == "MODE_GATE"


# ---- 2. Scale status is enforced even when the mode says metric ----------------------------

@pytest.mark.parametrize("endpoint", METRIC_ENDPOINTS)
@pytest.mark.parametrize("scale", ["RELATIVE_ONLY", "INSUFFICIENT_INFORMATION"])
def test_metric_mode_without_operator_scale_is_refused(endpoint, scale):
    res = _post(endpoint, _operator_contract(scale_status=scale))
    assert res.status_code == 422, res.text
    detail = _detail(res)
    assert detail["code"] == "SCALE_GATE"
    assert detail["scale_status"] == scale


def test_missing_scale_block_is_treated_as_relative_and_refused():
    c = _operator_contract()
    del c["scale"]
    res = _post("removal", c)
    assert res.status_code == 422
    assert _detail(res)["code"] in ("SCALE_GATE", "INVALID_SCENE")


def test_malformed_scale_status_is_refused_not_guessed():
    c = _operator_contract(scale_status="METRIC_GUESS")
    res = _post("route", c)
    assert res.status_code == 422
    assert _detail(res)["code"] == "SCALE_GATE"


# ---- 3. A recorded scale reference does not verify geometry ---------------------------------

def test_scale_reference_does_not_license_ai_estimated_geometry():
    c = _operator_contract(provenance="AI_ESTIMATED")
    res = _post("removal", c)
    assert res.status_code == 422
    assert "AI" in _detail(res)["message"] or "AI_ESTIMATED" in _detail(res)["message"]


def test_scale_reference_does_not_promote_operator_geometry_to_measured():
    c = _operator_contract(provenance="VERIFIED_MEASUREMENT", verification="VERIFIED_MEASUREMENT")
    res = _post("removal", c)
    assert res.status_code == 422
    assert _detail(res)["code"] == "PROVENANCE_GATE"


def test_operator_geometry_claiming_verified_status_is_refused():
    c = _operator_contract(verification="VERIFIED_MEASUREMENT")
    res = _post("occupancy", c)
    assert res.status_code == 422
    assert _detail(res)["code"] == "PROVENANCE_GATE"


def test_verified_measured_scene_is_never_computable_here():
    c = _operator_contract(scale_status="METRIC_CALIBRATED", provenance="VERIFIED_MEASUREMENT",
                           verification="VERIFIED_MEASUREMENT")
    c["analysis_mode"] = "VERIFIED_MEASURED_SCENE"
    c["evidence"] = [{"id": "EV-1", "method": "tape", "operator": "test", "measured_objects": ["COL-A"],
                      "uncertainty_m": 0.01}]
    res = _post("removal", c)
    assert res.status_code == 422
    assert _detail(res)["code"] == "VERIFIED_SCENE_UNAVAILABLE"


def test_units_other_than_metres_refused_in_metric_mode():
    c = _operator_contract()
    c["units"] = "relative"
    res = _post("route", c)
    assert res.status_code == 422


# ---- 4. Scene identity and revision --------------------------------------------------------

def test_request_for_a_different_scene_identity_is_rejected():
    res = _post("route", _operator_contract(scene_id="OP-GATE-1"), expected_scene_id="OP-OTHER")
    assert res.status_code == 409
    assert _detail(res)["code"] == "SCENE_IDENTITY_MISMATCH"


def test_matching_scene_identity_is_accepted():
    res = _post("occupancy", _operator_contract(scene_id="OP-GATE-1"), expected_scene_id="OP-GATE-1")
    assert res.status_code == 200, res.text


def test_stale_revision_is_still_rejected_before_computation():
    res = _post("occupancy", _operator_contract(), expected_revision=999)
    assert res.status_code == 409
    assert _detail(res)["code"] == "STALE_SCENE_REVISION"


# ---- 5. Operator hypothesis with explicit inputs computes, and stays hypothetical -----------

def test_operator_hypothesis_with_explicit_inputs_computes_and_is_labelled_hypothetical():
    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")
    res = _post("removal", _operator_contract(), block_id="COL-A")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "OK"
    assert body["readiness"]["hypothetical"] is True
    assert body["readiness"]["synthetic"] is False
    assert body["readiness"]["scale_status"] == "OPERATOR_ESTIMATED"
    assert body["evidence_level"] == "OPERATOR_HYPOTHESIS"


def test_synthetic_benchmark_is_labelled_synthetic_not_hypothetical():
    if not rapier.engine_status()["available"]:
        pytest.skip("Rapier engine unavailable")
    res = _post("removal", _synthetic_contract(), block_id="COL-A")
    assert res.status_code == 200, res.text
    assert res.json()["readiness"]["synthetic"] is True
    assert res.json()["readiness"]["hypothetical"] is False


# ---- 6. Direct Python calls bypass the router, so the engine must refuse on its own --------

def test_removal_engine_refuses_relative_scale_without_touching_rapier(monkeypatch):
    def _must_not_run(*_a, **_k):
        raise AssertionError("Rapier was reached for a scene that failed the metric gate")

    monkeypatch.setattr(rapier, "simulate", _must_not_run)
    scene = scene_adapter.from_contract(_operator_contract(scale_status="RELATIVE_ONLY"))
    result = removal.simulate_removal(scene, "COL-A")
    assert result["status"] == "NOT_COMPUTABLE"
    assert result["classification"] == "NOT_COMPUTABLE"
    assert result["reason"].startswith("SCALE_GATE")


def test_validation_module_rejects_relative_scale_directly():
    scene = scene_adapter.from_contract(_operator_contract(scale_status="RELATIVE_ONLY"))
    with pytest.raises(ScientificError) as exc:
        validation.require_metric_scene(scene)
    assert exc.value.code == "SCALE_GATE"


def test_validation_module_accepts_operator_scale_with_operator_geometry():
    scene = scene_adapter.from_contract(_operator_contract())
    readiness = validation.require_metric_scene(scene)
    assert readiness["scale_status"] == "OPERATOR_ESTIMATED"
    assert set(readiness["object_provenance"].values()) == {"OPERATOR_DEFINED"}
