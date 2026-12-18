"""Tests for the photo-to-point-cloud pipeline. Run from the repository root:

    <venv>/Scripts/python.exe -m pytest reconstruction/tests -q

Tests that need the real Depth Anything weights are skipped (not faked) when the weights are absent.
Set SUBSURFACE_TEST_IMAGE to a legitimate local photograph to run the real-inference test.
"""

from __future__ import annotations

import io
import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from reconstruction.camera import (
    Intrinsics,
    backproject,
    camera_to_world,
    intrinsics_from_fov,
    project,
    world_to_camera,
)
from reconstruction.contracts import DepthRepresentation, ModelStatus, ScaleStatus
from reconstruction.depth_engine import (
    DepthEngine,
    check_model_files,
    disparity_to_preview,
)
from reconstruction.image_loader import DuplicateTracker, ImageRejected, load_image
from reconstruction.point_cloud import (
    build_point_cloud,
    normalise_disparity,
    to_json_dict,
    to_ply_bytes,
    to_xyz_bytes,
)

REAL_WEIGHTS = Path(os.environ.get("SUBSURFACE_DEPTH_MODEL_DIR", Path.home() / ".cache/subsurface/models/depth-anything-v2-small"))
HAS_WEIGHTS = not check_model_files(REAL_WEIGHTS)


def jpeg_bytes(img: Image.Image, quality: int = 92) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def gradient_rgb(h: int, w: int) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    return np.stack([xx * 255 // max(w - 1, 1), yy * 255 // max(h - 1, 1), np.full((h, w), 128)], axis=-1).astype(np.uint8)


# -- image loading ------------------------------------------------------------------------


def test_loads_valid_jpeg_and_png_as_rgb():
    img = Image.new("RGB", (120, 90), (10, 200, 30))
    for data in (jpeg_bytes(img), png_bytes(img)):
        loaded = load_image(data)
        assert loaded.image.mode == "RGB"
        assert loaded.size == (120, 90)
        assert len(loaded.sha256) == 64


def test_rejects_empty_oversized_and_non_images():
    with pytest.raises(ImageRejected, match="empty"):
        load_image(b"")
    with pytest.raises(ImageRejected, match="exceeds"):
        load_image(jpeg_bytes(Image.new("RGB", (200, 200))), max_bytes=100)
    with pytest.raises(ImageRejected, match="not a readable image"):
        load_image(b"this is definitely not an image" * 10)


def test_rejects_unsupported_format_and_pixel_bombs():
    gif = io.BytesIO()
    Image.new("P", (50, 50)).save(gif, format="GIF")
    with pytest.raises(ImageRejected, match="GIF"):
        load_image(gif.getvalue())
    with pytest.raises(ImageRejected, match="pixel limit"):
        load_image(png_bytes(Image.new("RGB", (300, 300))), max_pixels=1000)


def test_rejects_truncated_jpeg():
    data = jpeg_bytes(Image.fromarray(gradient_rgb(200, 200)))
    with pytest.raises(ImageRejected):
        load_image(data[: len(data) // 3])


def test_exif_orientation_is_applied_and_reported():
    img = Image.new("RGB", (120, 60), (255, 0, 0))
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90 degrees: stored landscape, displayed portrait
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    loaded = load_image(buf.getvalue())
    assert loaded.orientation_corrected is True
    assert loaded.size == (60, 120)
    assert any("EXIF" in w for w in loaded.warnings)


def test_duplicate_tracker_flags_identical_content_only():
    tracker = DuplicateTracker()
    data = png_bytes(Image.new("RGB", (70, 70), (1, 2, 3)))
    a = load_image(data).sha256
    assert tracker.check(a, "first.png") is None
    assert tracker.check(a, "copy.png") == "first.png"
    other = load_image(png_bytes(Image.new("RGB", (70, 70), (9, 9, 9)))).sha256
    assert tracker.check(other, "other.png") is None


# -- depth engine: availability and honesty ---------------------------------------------


def test_missing_weights_report_model_unavailable_without_depth(tmp_path):
    engine = DepthEngine(directory=tmp_path / "absent", cache=tmp_path / "cache")
    status = engine.status()
    assert status["status"] == ModelStatus.MODEL_UNAVAILABLE.value
    assert "config.json" in status["reason"]

    result = engine.estimate(Image.new("RGB", (64, 64)), sha256="abc")
    assert result.status is ModelStatus.MODEL_UNAVAILABLE
    assert result.disparity is None and result.valid_mask is None
    assert result.representation is DepthRepresentation.RELATIVE_INVERSE_DEPTH
    assert not (tmp_path / "cache").exists(), "nothing may be cached for an unavailable model"


def test_partially_present_weights_are_reported_as_missing(tmp_path):
    (tmp_path / "config.json").write_text("{}")
    missing = check_model_files(tmp_path)
    assert "model.safetensors" in missing and "config.json" not in missing


def test_flat_or_nonfinite_disparity_is_normalised_safely():
    d = np.array([[1.0, np.nan], [3.0, 2.0]])
    valid = np.isfinite(d)
    out = normalise_disparity(d, valid)
    assert np.all(np.isfinite(out))
    assert out[0, 1] == 0.0  # invalid pixel never receives a value

    flat = np.full((8, 8), 4.0)
    preview = disparity_to_preview(flat, np.ones_like(flat, dtype=bool))
    assert float(preview.max()) == 0.0


@pytest.mark.skipif(not HAS_WEIGHTS, reason="Depth Anything weights not installed locally")
def test_real_cpu_inference_produces_relative_depth_and_caches(tmp_path):
    img_path = os.environ.get("SUBSURFACE_TEST_IMAGE")
    if img_path:
        img = load_image(Path(img_path).read_bytes()).image
    else:
        img = Image.fromarray(gradient_rgb(240, 320))
    loaded_sha = load_image(jpeg_bytes(img)).sha256
    engine = DepthEngine(directory=REAL_WEIGHTS, cache=tmp_path / "cache")
    first = engine.estimate(img, sha256=loaded_sha)
    assert first.status is ModelStatus.OK, first.reason
    assert first.disparity.shape == (img.height, img.width)
    assert first.representation is DepthRepresentation.RELATIVE_INVERSE_DEPTH
    assert first.valid_mask.mean() > 0.5
    assert first.inference_ms and first.inference_ms > 0
    second = engine.estimate(img, sha256=loaded_sha)
    assert second.cache_hit is True
    assert np.allclose(first.disparity, second.disparity)


# -- camera geometry ----------------------------------------------------------------------


def test_fov_intrinsics_match_the_pinhole_formula():
    k = intrinsics_from_fov(800, 600, horizontal_fov_deg=60)
    assert math.isclose(k.fx, 400 / math.tan(math.radians(30)), rel_tol=1e-12)
    assert k.fx == k.fy and k.cx == 399.5 and k.cy == 299.5
    assert k.source == "ASSUMED_FOV"
    with pytest.raises(ValueError):
        intrinsics_from_fov(100, 100, horizontal_fov_deg=170)


def test_backprojection_then_projection_round_trips_pixels():
    k = intrinsics_from_fov(64, 48, 70)
    depth = np.full((48, 64), 3.0)
    mask = np.ones((48, 64), dtype=bool)
    pts = backproject(depth, mask, k)
    uv = project(pts, k)
    v, u = np.nonzero(mask)
    assert np.allclose(uv[:, 0], u) and np.allclose(uv[:, 1], v)


def test_backprojection_rejects_invalid_depth_and_shape_mismatch():
    k = intrinsics_from_fov(10, 10, 60)
    depth = np.ones((10, 10))
    depth[0, 0] = np.nan
    mask = np.ones((10, 10), dtype=bool)
    with pytest.raises(ValueError, match="positive"):
        backproject(depth, mask, k)
    with pytest.raises(ValueError):
        backproject(np.ones((5, 5)), np.ones((5, 5), dtype=bool), k)


def test_coordinate_conversion_is_invertible_and_maps_axes_as_documented():
    cam = np.array([[1.0, 2.0, 3.0]])  # x right, y down, z forward
    world = camera_to_world(cam)
    assert np.allclose(world, [[1.0, 3.0, -2.0]])  # x right, y forward, z up
    assert np.allclose(world_to_camera(world), cam)
    # Image "down" (camera +y) must become world "down" (negative z), so scenes are not flipped.
    assert camera_to_world(np.array([[0.0, 1.0, 0.0]]))[0, 2] < 0


# -- point cloud --------------------------------------------------------------------------


def _synthetic_inputs(h=60, w=80):
    rgb = gradient_rgb(h, w)
    disparity = np.linspace(0.5, 5.0, h)[:, None] * np.ones((1, w))  # nearer toward the bottom
    valid = np.ones((h, w), dtype=bool)
    return rgb, disparity, valid


def test_point_cloud_is_labelled_relative_and_carries_camera_and_provenance():
    rgb, disp, valid = _synthetic_inputs()
    pc = build_point_cloud(rgb, disp, valid, horizontal_fov_deg=60, outlier_filter=False)
    m = pc.metadata
    assert m["scale_status"] == ScaleStatus.RELATIVE_ONLY.value
    assert m["units"] == "relative"
    assert m["geometry_provenance"] == "AI_ESTIMATED"
    assert m["camera"]["source"] == "ASSUMED_FOV"
    assert m["point_count"] == pc.count == 60 * 80
    assert pc.colors.dtype == np.uint8 and pc.positions.dtype == np.float32


def test_invalid_pixels_produce_no_points_and_are_never_filled():
    rgb, disp, valid = _synthetic_inputs()
    valid[:30, :] = False
    pc = build_point_cloud(rgb, disp, valid, outlier_filter=False)
    assert pc.count == 30 * 80
    assert np.all(np.isfinite(pc.positions))


def test_downsampling_respects_max_points_and_is_reported():
    rgb, disp, valid = _synthetic_inputs(120, 160)
    pc = build_point_cloud(rgb, disp, valid, max_points=1000, outlier_filter=False)
    assert pc.count <= 1000
    assert pc.metadata["downsample_stride"] > 1
    assert pc.metadata["max_points"] == 1000


def test_flying_pixel_spike_is_removed_by_outlier_filter():
    rgb, disp, valid = _synthetic_inputs(40, 40)
    disp[20, 20] = 1000.0  # an isolated, wildly different disparity: a flying pixel
    before = build_point_cloud(rgb, disp, valid, outlier_filter=False)
    after = build_point_cloud(rgb, disp, valid, outlier_filter=True)
    assert after.count < before.count
    assert after.metadata["removed_flying_pixels"] >= 1


def test_point_colours_come_from_the_matching_source_pixels():
    rgb, disp, valid = _synthetic_inputs(20, 20)
    pc = build_point_cloud(rgb, disp, valid, outlier_filter=False)
    # Every colour in the cloud must exist in the source image.
    src = {tuple(c) for c in rgb.reshape(-1, 3).tolist()}
    assert all(tuple(c) in src for c in pc.colors.tolist())


def test_shape_and_intrinsics_mismatches_are_rejected():
    rgb, disp, valid = _synthetic_inputs(20, 20)
    with pytest.raises(ValueError):
        build_point_cloud(rgb[:10], disp, valid)
    wrong = intrinsics_from_fov(30, 30, 60)
    with pytest.raises(ValueError):
        build_point_cloud(rgb, disp, valid, intrinsics=wrong)


def test_exports_are_consistent_with_the_cloud():
    rgb, disp, valid = _synthetic_inputs(25, 25)
    pc = build_point_cloud(rgb, disp, valid, outlier_filter=False)
    ply = to_ply_bytes(pc).decode("ascii")
    header, body = ply.split("end_header\n")
    assert f"element vertex {pc.count}" in header
    assert len([line for line in body.splitlines() if line]) == pc.count
    xyz_lines = to_xyz_bytes(pc).decode("ascii").strip().splitlines()
    assert len(xyz_lines) == pc.count and len(xyz_lines[0].split()) == 6
    payload = json.loads(json.dumps(to_json_dict(pc)))
    assert len(payload["positions"]) == pc.count
    assert payload["metadata"]["scale_status"] == "RELATIVE_ONLY"


def test_depth_representation_is_recorded_as_inverse_depth():
    rgb, disp, valid = _synthetic_inputs(20, 20)
    pc = build_point_cloud(rgb, disp, valid)
    assert pc.metadata["depth_representation"] == DepthRepresentation.RELATIVE_INVERSE_DEPTH.value
    assert pc.metadata["units"] == "relative"


@pytest.mark.skipif(not HAS_WEIGHTS, reason="Depth Anything weights not installed locally")
def test_full_pipeline_on_real_photograph_records_timing_and_counts(tmp_path):
    img_path = os.environ.get("SUBSURFACE_TEST_IMAGE")
    if not img_path:
        pytest.skip("Set SUBSURFACE_TEST_IMAGE to a legitimate local photograph")
    loaded = load_image(Path(img_path).read_bytes())
    engine = DepthEngine(directory=REAL_WEIGHTS, cache=tmp_path / "cache")
    result = engine.estimate(loaded.image, sha256=loaded.sha256)
    assert result.status is ModelStatus.OK, result.reason
    pc = build_point_cloud(np.asarray(loaded.image), result.disparity, result.valid_mask, max_points=150_000)
    assert 0 < pc.count <= 150_000
    assert pc.metadata["scale_status"] == "RELATIVE_ONLY"
    print(f"\nLATENCY_MS={result.inference_ms:.1f} POINTS={pc.count} IMAGE={loaded.size}")
