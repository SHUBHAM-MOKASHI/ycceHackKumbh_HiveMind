"""Tests for scale status, the structural scene contract, and the HTTP router."""

from __future__ import annotations

import io
import json

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from reconstruction import router as router_module
from reconstruction.contracts import ModelStatus, ScaleStatus
from reconstruction.depth_engine import DepthResult
from reconstruction.scale import ScaleReference, assess_scale
from reconstruction.scene_editor import Scene, StructuralObject, scene_from_contract


def slab(obj_id="S1", **kw):
    base = dict(
        id=obj_id,
        type="slab",
        position=[0.0, 1.0, 0.5],
        rotation=[0.0, 0.0, 0.0, 1.0],
        dimensions=[2.0, 1.5, 0.2],
        provenance="OPERATOR_DEFINED",
    )
    base.update(kw)
    return StructuralObject(**base)


# -- scale -------------------------------------------------------------------------------


def test_no_reference_is_relative_only_and_blocks_physical_quantities():
    a = assess_scale([])
    assert a.status is ScaleStatus.RELATIVE_ONLY
    assert "entry_force_N" in a.blocked_quantities


def test_one_reference_is_operator_estimated_never_metric():
    ref = ScaleReference("slab width", 2.4, ((10, 10), (300, 12)))
    a = assess_scale([ref])
    assert a.status is ScaleStatus.OPERATOR_ESTIMATED
    assert "does not establish" in a.reason
    assert a.blocked_quantities, "physical quantities stay blocked"


def test_invalid_reference_is_insufficient_information():
    bad = ScaleReference("", -1.0, ((5, 5), (5, 5)))
    a = assess_scale([bad])
    assert a.status is ScaleStatus.INSUFFICIENT_INFORMATION
    assert bad.validate()


# -- scene contract ----------------------------------------------------------------------


def test_missing_structural_properties_are_listed_not_invented():
    obj = slab()
    assert obj.mass_kg is None and obj.material is None
    assert set(obj.missing_properties()) == {"material", "mass_or_density", "support_conditions"}


def test_ai_geometry_cannot_be_marked_verified_by_the_scene():
    ai = slab(provenance="AI_ESTIMATED", verification_status="VERIFIED_MEASUREMENT")
    assert any("cannot be verified" in e for e in ai.validate())
    assert slab(provenance="AI_ESTIMATED").validate() == []


def test_invalid_geometry_is_rejected():
    assert slab(dimensions=[0, 1, 1]).validate()
    assert slab(rotation=[0, 0, 0, 2]).validate()
    assert slab(position=[float("nan"), 0, 0]).validate()
    assert slab(type="pillar").validate()
    assert slab(mass_kg=-5).validate()


def test_every_mutation_increments_revision_and_leaves_history_intact():
    s0 = Scene(scene_id="demo")
    s1 = s0.add(slab("A"))
    s2 = s1.update("A", {"material": "reinforced concrete"})
    s3 = s2.delete("A")
    assert (s0.revision, s1.revision, s2.revision, s3.revision) == (0, 1, 2, 3)
    assert s1.objects["A"].material is None, "earlier revision must not change"
    assert s2.objects["A"].material == "reinforced concrete"


def test_duplicate_and_unknown_ids_are_rejected():
    s = Scene(scene_id="demo").add(slab("A"))
    with pytest.raises(ValueError):
        s.add(slab("A"))
    with pytest.raises(KeyError):
        s.delete("Z")


def test_contract_round_trip_preserves_objects_and_provenance():
    s = Scene(scene_id="demo").add(slab("A", material="concrete")).add(
        slab("B", type="rubble_block", provenance="AI_ESTIMATED")
    )
    payload = json.loads(json.dumps(s.to_contract()))
    back = scene_from_contract(payload)
    assert back.revision == s.revision
    assert back.objects["B"].provenance == "AI_ESTIMATED"
    assert back.objects["A"].material == "concrete"
    assert payload["scientific_results"] == "NOT_COMPUTED"


def test_import_reports_every_problem_at_once():
    payload = {
        "contract": "SUBSURFACE.structural_scene",
        "contract_version": "1.0",
        "scene_id": "x",
        "objects": [
            {"id": "A", "type": "pillar", "position": [0, 0, 0], "rotation": [0, 0, 0, 1], "dimensions": [1, 1, 1]},
            {"id": "A", "type": "slab", "position": [0, 0, 0], "rotation": [0, 0, 0, 1], "dimensions": [1, 1, 1]},
        ],
    }
    with pytest.raises(ValueError) as exc:
        scene_from_contract(payload)
    message = str(exc.value)
    assert "type must be one of" in message and "duplicate object id A" in message


def test_import_rejects_foreign_or_wrong_version_documents():
    with pytest.raises(ValueError, match="Not a SUB-SURFACE"):
        scene_from_contract({"contract": "other"})
    with pytest.raises(ValueError, match="version"):
        scene_from_contract({"contract": "SUBSURFACE.structural_scene", "contract_version": "9.9"})


# -- HTTP router -------------------------------------------------------------------------


@pytest.fixture()
def client(monkeypatch, tmp_path):
    from reconstruction.depth_engine import DepthEngine

    # No weights at this path: the router must report MODEL_UNAVAILABLE, never invent depth.
    monkeypatch.setattr(router_module, "_engine", DepthEngine(directory=tmp_path / "none", cache=tmp_path / "c"))
    app = FastAPI()
    app.include_router(router_module.router)
    return TestClient(app)


def _png(size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (20, 90, 160)).save(buf, format="PNG")
    return buf.getvalue()


def test_status_endpoint_reports_missing_model(client):
    r = client.get("/api/reconstruction/status")
    assert r.status_code == 200
    assert r.json()["depth_model"]["status"] == "MODEL_UNAVAILABLE"


def test_depth_endpoint_returns_503_without_fabricating_a_map(client):
    r = client.post("/api/reconstruction/depth", files={"file": ("a.png", _png(), "image/png")})
    assert r.status_code == 503
    body = r.json()["detail"]
    assert body["status"] == ModelStatus.MODEL_UNAVAILABLE.value
    assert "preview_png_base64" not in json.dumps(body)


def test_pointcloud_endpoint_refuses_when_model_unavailable(client):
    r = client.post("/api/reconstruction/pointcloud", files={"file": ("a.png", _png(), "image/png")})
    assert r.status_code == 503


def test_invalid_upload_is_422_with_reason(client):
    r = client.post("/api/reconstruction/depth", files={"file": ("bad.txt", b"hello world" * 5, "text/plain")})
    assert r.status_code == 422
    assert r.json()["detail"]["status"] == "INVALID_INPUT"


def test_pointcloud_pipeline_through_router_with_stubbed_depth(client, monkeypatch):
    """Exercises the HTTP path and point-cloud export using a clearly synthetic stub model result."""
    h, w = 48, 64
    disparity = np.linspace(0.5, 4.0, h)[:, None] * np.ones((1, w), dtype=np.float32)
    stub = DepthResult(
        status=ModelStatus.OK,
        reason="stub for router test",
        disparity=disparity,
        valid_mask=np.ones((h, w), dtype=bool),
        model_fingerprint="test-stub",
    )
    monkeypatch.setattr(router_module.DepthEngine, "estimate", lambda self, image, sha256=None: stub)
    r = client.post(
        "/api/reconstruction/pointcloud?max_points=5000&format=json",
        files={"file": ("a.png", _png((w, h)), "image/png")},
    )
    assert r.status_code == 200
    payload = r.json()
    assert len(payload["positions"]) == len(payload["colors"]) == payload["metadata"]["point_count"]
    assert payload["metadata"]["scale_status"] == "RELATIVE_ONLY"
    assert payload["metadata"]["depth"]["model_fingerprint"] == "test-stub"

    ply = client.post(
        "/api/reconstruction/pointcloud?format=ply", files={"file": ("a.png", _png((w, h)), "image/png")}
    )
    assert ply.status_code == 200 and ply.text.startswith("ply\n")


def test_scene_validate_endpoint(client):
    good = Scene(scene_id="demo").add(slab("A")).to_contract()
    ok = client.post("/api/reconstruction/scene/validate", json={"scene": good}).json()
    assert ok["valid"] is True and ok["object_count"] == 1
    bad = client.post("/api/reconstruction/scene/validate", json={"scene": {"contract": "nope"}}).json()
    assert bad["valid"] is False and bad["errors"]
