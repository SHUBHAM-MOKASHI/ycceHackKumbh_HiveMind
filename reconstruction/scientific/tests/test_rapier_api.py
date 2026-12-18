"""Scientific API tests for the Rapier-backed endpoints: reassessment, contacts, keystones, removal."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from reconstruction.scientific.rapier import fixtures as F
from reconstruction.scientific.rapier import provider
from reconstruction.scientific.benchmarks import _relative_photo_scene
from reconstruction.scientific.router import router

pytestmark = pytest.mark.skipif(not provider.engine_status()["available"], reason="Rapier3D not installed")

app = FastAPI()
app.include_router(router)
client = TestClient(app)
P = "/api/reconstruction/scientific"
BOUNDS = {"bounds_min": [-3, -2, 0], "bounds_max": [3, 2, 2.5], "resolution_m": 0.1,
          "start_m": [-2.8, 0, 0.3], "target_m": [2.8, 0, 0.3], "required_radius_m": 0.0,
          "max_routes": 2, "default_state": "FREE"}


def test_status_reports_rapier_and_optional_pybullet():
    body = client.get(f"{P}/status").json()
    assert body["engines"]["physics"]["available"] is True
    assert body["engines"]["physics"]["version"] == "0.21.0"
    assert body["engines"]["removal"]["provider"] == "rapier3d-compat"
    assert "physics_pybullet_optional" in body["engines"]


def test_reassessment_returns_before_after_and_leaves_original_unchanged():
    contract, rid = F.critical_pier()
    res = client.post(f"{P}/removal/reassess", json={"scene": contract, "block_id": rid, **BOUNDS})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "OK"
    assert body["removal"]["classification"] == "POTENTIALLY_CRITICAL"
    assert body["reassessment"]["before"]["status"] in ("GEOMETRIC_CANDIDATE", "NO_FEASIBLE_ROUTE", "SEARCH_LIMIT_REACHED")
    assert body["reassessment"]["after"]["status"] in ("GEOMETRIC_CANDIDATE", "NO_FEASIBLE_ROUTE", "SEARCH_LIMIT_REACHED")
    assert body["reassessment"]["occupancy_changed_voxels"] > 0
    assert body["hypothetical_scene_id"].endswith("+REMOVED-PIER-L")
    assert any(o["id"] == "PIER-L" for o in contract["objects"])


def test_reassessment_refuses_stale_revision():
    contract, rid = F.critical_pier()
    res = client.post(f"{P}/removal/reassess", json={"scene": contract, "block_id": rid,
                                                    "expected_revision": 99, **BOUNDS})
    assert res.status_code == 409
    assert res.json()["detail"]["status"] == "STALE_SCENE_REVISION"


def test_reassessment_refuses_relative_scene_at_gate():
    res = client.post(f"{P}/removal/reassess", json={"scene": _relative_photo_scene(), "block_id": "AI-SLAB-1", **BOUNDS})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "MODE_GATE"


def test_reassessment_rejects_unknown_block_id():
    contract, _ = F.critical_pier()
    res = client.post(f"{P}/removal/reassess", json={"scene": contract, "block_id": "NOPE", **BOUNDS})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "INVALID_BLOCK_ID"


def test_contacts_endpoint_separates_load_transfer_and_names_dependents():
    res = client.post(f"{P}/contacts", json={"scene": F.stable_structure(), "dependents_of": "PIER-L"})
    assert res.status_code == 200, res.text
    body = res.json()
    kinds = {tuple(e["objects"]): e["kind"] for e in body["edges"]}
    assert kinds[("PIER-L", "SLAB")] == "MODELLED_LOAD_TRANSFER"
    assert body["dependents"]["direct_dependents"] == ["SLAB"]
    assert all(h["verified"] is False for h in body["declared_support_hypotheses"])


def test_contacts_reports_missing_mass_without_inventing():
    res = client.post(f"{P}/contacts", json={"scene": F.missing_mass()})
    assert res.status_code == 200
    assert res.json()["status"] == "NOT_COMPUTABLE"
    assert res.json()["missing_inputs"] == {"NOMASS": ["mass_or_density"]}


def test_keystone_sweep_ranks_and_caps_objects():
    contract, _ = F.critical_pier()
    res = client.post(f"{P}/keystones", json={"scene": contract, "max_objects": 3})
    assert res.status_code == 200
    body = res.json()
    assert body["evaluated"] == 3
    ranks = sorted(r["rank_by_simulated_displacement"] for r in body["rows"] if r["max_displacement_m"] is not None)
    assert ranks == list(range(1, len(ranks) + 1))
    bad = client.post(f"{P}/keystones", json={"scene": contract, "max_objects": 99})
    assert bad.status_code == 422


def test_removal_endpoint_returns_engine_version_and_final_poses():
    contract, rid = F.critical_pier()
    body = client.post(f"{P}/removal", json={"scene": contract, "block_id": rid}).json()
    assert body["status"] == "OK"
    assert body["engine_version"] == "0.21.0"
    assert body["final_poses"]
    assert "frames" not in body or body["frames"]
