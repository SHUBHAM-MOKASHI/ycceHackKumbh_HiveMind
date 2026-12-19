"""Tests for the SUB-SURFACE offline FastAPI backend and defect CNN endpoint."""

from __future__ import annotations

import io
import json
import os
import tempfile
from pathlib import Path
from unittest import mock
import wave

import pytest
import torch
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from server.app import create_app
from server.services import defect_service


def _make_png_bytes(size=(64, 64)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=(120, 120, 120)).save(buf, format="PNG")
    return buf.getvalue()


def _part_a_files() -> list[tuple[str, tuple[str, bytes, str]]]:
    rng = np.random.default_rng(23)
    files = []
    for i in range(4):
        pcm = np.clip(rng.normal(0, 0.1, 2400) * 32767, -32768, 32767).astype("<i2").tobytes()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(48000)
            handle.writeframes(pcm)
        files.append(("waveforms", ("ch%d.wav" % i, buf.getvalue(), "audio/wav")))
    positions = json.dumps([
        {"id": "s0", "pos": [0, 0, 0]},
        {"id": "s1", "pos": [1, 0, 0]},
        {"id": "s2", "pos": [0, 1, 0]},
        {"id": "s3", "pos": [1, 1, 0]},
    ]).encode("utf-8")
    files.insert(0, ("positions", ("positions.json", positions, "application/json")))
    return files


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
    assert body["execution_readiness"]["structural"] == "READY"
    assert body["execution_readiness"]["routing"] == "READY"
    assert body["execution_readiness"]["detection"] == "READY"
    assert "structural" in body["supported_capabilities"]


def test_netcheck_reports_isolated_when_both_probes_fail(client: TestClient) -> None:
    with mock.patch("server.routes.health.socket.setdefaulttimeout"), \
         mock.patch("server.routes.health.socket.getaddrinfo", side_effect=OSError("isolated")), \
         mock.patch("server.routes.health.socket.create_connection", side_effect=OSError("isolated")), \
         mock.patch("server.routes.health.subprocess.run") as git:
        git.return_value.stdout = "deadbeef"
        res = client.get("/api/netcheck")
    assert res.status_code == 200
    assert res.json()["isolated"] is True
    assert res.json()["dns_ok"] is False
    assert res.json()["outbound_ok"] is False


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


def test_part_a_missing_upload_returns_validation_error(client: TestClient) -> None:
    res = client.post("/api/detect", json={})
    assert res.status_code == 422
    assert "detail" in res.json()


def test_part_a_accepts_four_wav_channels_and_positions(client: TestClient) -> None:
    # TestClient requires each repeated multipart field to be represented by a list of tuples.
    res = client.post(
        "/api/detect",
        data={"fs": "48000"},
        files=_part_a_files(),
    )
    assert res.status_code == 200
    body = res.json()
    assert body["n_sensors"] == 4
    assert body["decision"] in ("NO_SOURCE", "DECOY_REJECTED", "NOT_COMPUTABLE", "SURVIVOR_CANDIDATE")


def test_part_a_unexpected_failure_is_not_converted_to_input_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("server.routes.stubs.pairwise_tdoa", mock.Mock(side_effect=RuntimeError("pipeline failure")))
    with pytest.raises(RuntimeError, match="pipeline failure"):
        client.post("/api/detect", data={"fs": "48000"}, files=_part_a_files())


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
