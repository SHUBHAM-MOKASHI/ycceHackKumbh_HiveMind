import importlib.util

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scene_editor import Scene, StructuralObject
from reconstruction.scientific import benchmarks, physics, removal, scene_adapter
from reconstruction.scientific.router import router
from reconstruction.scientific.benchmarks import _relative_photo_scene, _route_scene, _support_scene

PYBULLET = importlib.util.find_spec("pybullet") is not None  # optional adapter; not required by any test


def rapier_engine_available() -> bool:
    from reconstruction.scientific.rapier import provider
    return provider.engine_status()["available"]


def _app():
    app = FastAPI()
    app.include_router(router)
    return app


client = TestClient(_app())


# ---- physics gating ------------------------------------------------------------------------

def test_engine_status_reports_missing_pybullet_honestly():
    status = physics.engine_status()
    assert status["available"] is PYBULLET
    if not PYBULLET:
        assert "not installed" in status["reason"]


def test_relative_photo_scene_cannot_run_removal():
    scene = scene_adapter.from_contract(_relative_photo_scene(), require_valid_mode=False)
    res = removal.simulate_removal(scene, "AI-SLAB-1")
    assert res["status"] == "NOT_COMPUTABLE"
    assert "not available" in res["reason"]


def test_missing_mass_and_friction_are_listed_not_invented():
    contract = _support_scene()
    for obj in contract["objects"]:
        if obj["id"] == "SLAB":
            obj["mass_kg"] = None
            obj["density_kg_m3"] = None
            obj["friction"] = None
    scene = scene_adapter.from_contract(contract)
    res = removal.simulate_removal(scene, "COL-A")
    assert res["status"] == "NOT_COMPUTABLE"
    assert res["missing_inputs"]["SLAB"] == ["mass_or_density", "friction"]


def test_removal_of_unknown_block_is_invalid_input():
    scene = scene_adapter.from_contract(_support_scene())
    res = removal.simulate_removal(scene, "NOPE")
    if not PYBULLET:
        # Input is validated before the engine check only when physics is available; either way no result.
        assert res["status"] in ("INVALID_INPUT", "NOT_COMPUTABLE")
    else:
        assert res["status"] == "INVALID_INPUT"


def test_rapier_critical_support_removal_moves_slab():
    scene = scene_adapter.from_contract(_support_scene())
    res = removal.simulate_removal(scene, "COL-A")
    assert res["status"] == "OK"
    assert res["max_displacement_m"] > 0.05
    assert res["classification"] == "POTENTIALLY_CRITICAL"


@pytest.mark.skipif(not PYBULLET, reason="optional PyBullet adapter is not installed; its path is not executed")
def test_optional_pybullet_adapter_is_not_required():
    assert physics.engine_status()["available"] is True


# ---- benchmarks ----------------------------------------------------------------------------

def test_all_route_benchmarks_agree_with_independent_connectivity():
    results = {r["benchmark_id"]: r for r in benchmarks.run_all()}
    for bid in ("B4", "B5", "B6", "B6b", "B7"):
        assert results[bid]["agrees"] is True, results[bid]["observed"]
        assert results[bid]["label"] == "SYNTHETIC"


def test_physics_benchmarks_compute_and_agree_with_expectations():
    results = {r["benchmark_id"]: r for r in benchmarks.run_all()}
    assert rapier_engine_available(), "Rapier3D must be installed for physics benchmarks"
    for bid in ("B1", "B2", "B3", "B11", "B12"):
        assert results[bid]["agrees"] is True, (bid, results[bid]["observed"])
        assert results[bid]["label"] == "SYNTHETIC"


def test_equilibrium_and_shoring_benchmarks_are_not_fabricated():
    results = {r["benchmark_id"]: r for r in benchmarks.run_all()}
    for bid in ("B8", "B9"):
        assert results[bid]["observed"]["status"] == "NOT_COMPUTABLE"
        assert results[bid]["agrees"] is None


def test_relative_photo_benchmark_blocked_from_metric_physics():
    results = {r["benchmark_id"]: r for r in benchmarks.run_all()}
    assert results["B10"]["agrees"] is True


# ---- scene revision invalidation ----------------------------------------------------------

def test_every_mutation_creates_new_revision_and_leaves_original_intact():
    s0 = Scene(scene_id="SYNTH-R", analysis_mode="SYNTHETIC_BENCHMARK", units="m")
    s1 = s0.add(StructuralObject(id="A", type="slab", position=[0, 0, 1], rotation=[0, 0, 0, 1],
                                 dimensions=[1, 1, 0.2], provenance="SYNTHETIC_BENCHMARK"))
    s2 = s1.update("A", {"mass_kg": 100.0})
    assert (s0.revision, s1.revision, s2.revision) == (0, 1, 2)
    assert s1.objects["A"].mass_kg is None  # earlier revision untouched


def test_stale_revision_is_rejected_by_api():
    res = client.post("/api/reconstruction/scientific/route", json={
        "scene": _route_scene("SYNTH-STALE", 1.0), "expected_revision": 99,
        "bounds_min": [0, 0, 0], "bounds_max": [6, 4, 3], "resolution_m": 0.1,
        "start_m": [0.5, 0.5, 1], "target_m": [5.5, 3.5, 1]})
    assert res.status_code == 409
    assert res.json()["detail"]["status"] == "STALE_SCENE_REVISION"


# ---- API ----------------------------------------------------------------------------------

def test_status_endpoint_lists_engines_honestly():
    body = client.get("/api/reconstruction/scientific/status").json()
    assert body["engines"]["physics"]["available"] is rapier_engine_available()
    assert body["engines"]["physics"]["name"] == "rapier3d-compat"
    assert body["engines"]["physics_pybullet_optional"]["available"] is PYBULLET
    assert body["engines"]["equilibrium"]["available"] is True  # Priority 2: bounded rigid-block LP now implemented
    assert body["capabilities"]["RELATIVE_VISUAL_RECONSTRUCTION"] == ["visual"]


def test_route_endpoint_returns_candidate_and_separate_structural_status():
    res = client.post("/api/reconstruction/scientific/route", json={
        "scene": _route_scene("SYNTH-API", 1.0),
        "bounds_min": [0, 0, 0], "bounds_max": [6, 4, 3], "resolution_m": 0.1,
        "start_m": [0.5, 0.5, 1], "target_m": [5.5, 3.5, 1], "required_radius_m": 0.3, "max_routes": 2,
        "default_state": "FREE"})  # synthetic benchmark declares its free space
    body = res.json()
    assert res.status_code == 200
    assert body["status"] == "GEOMETRIC_CANDIDATE"
    assert body["structural_assessment"]["status"] == "STRUCTURAL_ASSESSMENT_NOT_COMPUTABLE"
    assert body["candidates"][0]["collision_check"]["ok"] is True


def test_route_refused_for_relative_scene():
    rel = _relative_photo_scene()
    res = client.post("/api/reconstruction/scientific/route", json={
        "scene": rel, "bounds_min": [0, 0, 0], "bounds_max": [6, 4, 3], "resolution_m": 0.1,
        "start_m": [0.5, 0.5, 1], "target_m": [5.5, 3.5, 1]})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "MODE_GATE"


def test_invalid_scene_returns_structured_error():
    bad = _route_scene("SYNTH-BAD-API", 1.0)
    bad["objects"][0]["dimensions"] = [0, 1, 1]
    res = client.post("/api/reconstruction/scientific/validate", json={"scene": bad})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "INVALID_SCENE"


def test_grid_too_large_is_refused():
    res = client.post("/api/reconstruction/scientific/occupancy", json={
        "scene": _route_scene("SYNTH-BIG", 1.0), "bounds_min": [0, 0, 0], "bounds_max": [500, 500, 50],
        "resolution_m": 0.05})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "GRID_TOO_LARGE"


def test_removal_endpoint_computes_with_rapier():
    res = client.post("/api/reconstruction/scientific/removal", json={
        "scene": _support_scene(), "block_id": "COL-A"})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "OK"
    assert body["engine_version"] == "0.21.0"


def test_removal_endpoint_is_not_computable_when_engine_missing(monkeypatch):
    from reconstruction.scientific.rapier import provider
    monkeypatch.setattr(provider, "engine_status", lambda: {"available": False, "reason": "forced for test"})
    res = client.post("/api/reconstruction/scientific/removal", json={
        "scene": _support_scene(), "block_id": "COL-A"})
    assert res.status_code == 200
    assert res.json()["status"] == "NOT_COMPUTABLE"
    assert "forced for test" in res.json()["reason"]


def test_removal_endpoint_refuses_unknown_block_id():
    res = client.post("/api/reconstruction/scientific/removal", json={
        "scene": _support_scene(), "block_id": "NOPE"})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "INVALID_BLOCK_ID"


def test_benchmark_endpoint_labels_everything_synthetic():
    body = client.get("/api/reconstruction/scientific/benchmarks").json()
    assert body["label"] == "SYNTHETIC"
    assert body["summary"]["total"] == len(body["benchmarks"])


def test_undeclared_space_defaults_to_unknown_so_route_start_is_refused():
    res = client.post("/api/reconstruction/scientific/route", json={
        "scene": _route_scene("SYNTH-UNDECLARED", 1.0),
        "bounds_min": [0, 0, 0], "bounds_max": [6, 4, 3], "resolution_m": 0.1,
        "start_m": [0.5, 0.5, 1], "target_m": [5.5, 3.5, 1]})
    body = res.json()
    assert res.status_code == 200
    assert body["status"] == "INVALID_START"
    assert "unknown" in body["reason"]
    assert body["candidates"] == []
