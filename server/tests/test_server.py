"""Tests for the SUB-SURFACE offline FastAPI backend and defect CNN endpoint."""

from __future__ import annotations

import io
import os
import tempfile
from pathlib import Path
from unittest import mock

import pytest
import torch
from fastapi.testclient import TestClient
from PIL import Image

from server.app import create_app
from server.services import defect_service


def _make_png_bytes(size=(64, 64)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(120, 120, 120)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture()
def no_checkpoint(tmp_path, monkeypatch):
    """Point the default checkpoint paths at a missing file, independent of what is on disk."""
    from server.routes import health

    missing = tmp_path / "absent" / "best.pt"
    for module in (health, defect_service):
        monkeypatch.setattr(module, "DEFAULT_CHECKPOINT_PATH", missing, raising=False)
        monkeypatch.setattr(module, "DEFAULT_THRESHOLDS_PATH", missing.with_name("thresholds.json"), raising=False)
    return missing


def test_health_endpoint_separates_backend_and_model_readiness(client: TestClient, no_checkpoint) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["backend_available"] is True
    assert body["scientific_modules"]["defect_cnn"] is True
    assert body["model_available"] is False
    assert body["execution_readiness"]["backend"] == "READY"
    assert body["execution_readiness"]["defect_cnn"] == "MODEL_UNAVAILABLE"


def test_valid_image_upload_with_missing_checkpoint_returns_unknown(client: TestClient, no_checkpoint) -> None:
    res = client.post(
        "/api/defects",
        files={"image": ("slab.png", _make_png_bytes(), "image/png")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["prediction_status"] == "UNKNOWN"
    assert body["predicted_labels"] is None
    assert body["structural_use"] == "VISIBLE_OBSERVATION_ONLY"


def test_invalid_image_upload_returns_422_not_computable(client: TestClient) -> None:
    res = client.post(
        "/api/defects",
        files={"image": ("not_an_image.png", b"not-a-valid-png", "image/png")},
    )
    assert res.status_code == 422
    body = res.json()
    assert body["prediction_status"] == "NOT_COMPUTABLE"


def test_path_traversal_and_bad_extension_rejected(client: TestClient) -> None:
    res = client.post(
        "/api/defects",
        files={"image": ("../../etc/passwd.txt", b"hello", "text/plain")},
    )
    assert res.status_code == 422
    assert res.json()["prediction_status"] == "NOT_COMPUTABLE"


def test_oversized_image_rejected_with_413(client: TestClient) -> None:
    with mock.patch("server.routes.defects.MAX_IMAGE_UPLOAD_BYTES", 100):
        res = client.post(
            "/api/defects",
            files={"image": ("big.png", _make_png_bytes(), "image/png")},
        )
    assert res.status_code == 413
    assert res.json()["prediction_status"] == "NOT_COMPUTABLE"


def test_synthetic_checkpoint_is_refused_for_production(tmp_path: Path) -> None:
    # Checkpoint in the format written by models.defect_cnn.train (model_state + meta).
    from models.defect_cnn.model import DefectCNN
    from models.defect_cnn.train import save_checkpoint

    model = DefectCNN(num_classes=2, resolution=64)
    ckpt = tmp_path / "smoke.pt"
    save_checkpoint(
        str(ckpt),
        model,
        {
            "classes": ["crack", "spalling"],
            "resolution": 64,
            "channels": list(model.channels),
            "dropout": 0.3,
            "mean": [0.485, 0.456, 0.406],
            "std": [0.229, 0.224, 0.225],
            "synthetic_smoke": True,
            "dataset_name": "SYNTHETIC_SMOKE (not scientific data)",
        },
    )
    res = defect_service.run_defect_inference(
        raw_bytes=_make_png_bytes(),
        filename="slab.png",
        checkpoint_path=ckpt,
    )
    assert res["prediction_status"] == "UNKNOWN"
    assert res["predicted_labels"] is None
    assert "synthetic" in res["status_reason"].lower()


def test_temp_files_are_cleaned_up_even_on_error() -> None:
    before = set(os.listdir(tempfile.gettempdir()))
    with pytest.raises(defect_service.DefectUploadError):
        defect_service.run_defect_inference(raw_bytes=b"bad", filename="bad.png")
    after = set(os.listdir(tempfile.gettempdir()))
    assert before == after


def test_part_a_boundary_returns_not_implemented(client: TestClient) -> None:
    res = client.post("/api/detect", json={})
    assert res.status_code == 501
    assert res.json()["status"] == "NOT_COMPUTABLE"


def test_part_b_endpoints_validate_and_reject_unknown_scenes(client: TestClient) -> None:
    for ep in ("/api/structural", "/api/remove", "/api/shoring", "/api/route"):
        assert client.post(ep, json={}).status_code == 422          # missing fields
    res = client.post("/api/structural", json={"scene_id": "no-such-scene"})
    assert res.status_code == 404
    assert res.json()["status"] == "NOT_COMPUTABLE"


def test_local_ui_dist_serving(client: TestClient) -> None:
    res = client.get("/")
    assert res.status_code in (200, 404)
    if (Path(__file__).resolve().parent.parent.parent / "ui" / "dist" / "index.html").is_file():
        assert res.status_code == 200
        assert "SUB-SURFACE" in res.text
