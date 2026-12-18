import math

import numpy as np
import pytest

from reconstruction.scientific import analysis_modes as am
from reconstruction.scientific import geometry, scene_adapter
from reconstruction.scientific.contracts import ScientificError
from reconstruction.scientific.benchmarks import _contract, _box, _relative_photo_scene, _route_scene


def test_relative_mode_has_no_metric_capabilities():
    caps = am.capabilities("RELATIVE_VISUAL_RECONSTRUCTION")
    assert caps == {"visual"}
    for cap in ("physics", "occupancy", "routing", "clearance", "metric_geometry"):
        with pytest.raises(ScientificError) as exc:
            am.gate("RELATIVE_VISUAL_RECONSTRUCTION", cap)
        assert exc.value.code == "MODE_GATE"


def test_metric_modes_allow_physics_and_routing():
    for mode in ("OPERATOR_METRIC_HYPOTHESIS", "SYNTHETIC_BENCHMARK", "VERIFIED_MEASURED_SCENE"):
        am.gate(mode, "physics")
        am.gate(mode, "routing")


def test_unknown_mode_rejected():
    with pytest.raises(ScientificError) as exc:
        am.validate_mode("AUTO_PROMOTED")
    assert exc.value.code == "INVALID_MODE"


def test_ai_geometry_refused_in_metric_mode():
    contract = _relative_photo_scene()
    contract["analysis_mode"] = "OPERATOR_METRIC_HYPOTHESIS"
    contract["units"] = "m"
    scene = scene_adapter.from_contract(contract, require_valid_mode=False)
    problems = am.check_scene_for_mode(scene)
    assert any("AI-estimated" in p for p in problems)


def test_metric_mode_requires_metre_units():
    contract = _route_scene("SYNTH-U", 1.0)
    contract["units"] = "relative"
    scene = scene_adapter.from_contract(contract, require_valid_mode=False)
    assert any("units 'm'" in p for p in am.check_scene_for_mode(scene))


def test_synthetic_scene_id_must_be_labelled():
    contract = _route_scene("NOT-LABELLED", 1.0)
    scene = scene_adapter.from_contract(contract, require_valid_mode=False)
    assert any("SYNTH" in p for p in am.check_scene_for_mode(scene))


def test_relative_scene_cannot_be_promoted_to_verified_or_synthetic():
    scene = scene_adapter.from_contract(_relative_photo_scene(), require_valid_mode=False)
    with pytest.raises(ScientificError) as exc:
        am.promote(scene, "VERIFIED_MEASURED_SCENE")
    assert exc.value.code == "PROMOTION_REFUSED"
    with pytest.raises(ScientificError):
        am.promote(scene, "SYNTHETIC_BENCHMARK")


def test_verified_mode_needs_measurement_evidence():
    contract = _route_scene("SYNTH-V", 1.0)
    contract["analysis_mode"] = "VERIFIED_MEASURED_SCENE"
    contract["scene_id"] = "MEASURED-1"
    scene = scene_adapter.from_contract(contract, require_valid_mode=False)
    problems = am.verification_problems(scene)
    assert any("measurement record" in p for p in problems)


def test_operator_hypothesis_promotion_from_relative_is_explicit():
    contract = _route_scene("OPERATOR-1", 1.0)
    contract["analysis_mode"] = "RELATIVE_VISUAL_RECONSTRUCTION"
    scene = scene_adapter.from_contract(contract, require_valid_mode=False)
    scene.analysis_mode = "RELATIVE_VISUAL_RECONSTRUCTION"
    scene.units = "m"
    promoted = am.promote(scene, "OPERATOR_METRIC_HYPOTHESIS")
    assert promoted.analysis_mode == "OPERATOR_METRIC_HYPOTHESIS"
    assert scene.analysis_mode == "RELATIVE_VISUAL_RECONSTRUCTION"  # original untouched


def test_invalid_dimensions_and_masses_rejected_by_adapter():
    bad = _contract("SYNTH-BAD", [_box("A", "wall", (1, 1, 1), (0.0, 1, 1))])
    with pytest.raises(ScientificError):
        scene_adapter.from_contract(bad)
    neg = _contract("SYNTH-NEG", [_box("B", "slab", (1, 1, 1), (1, 1, 1), fixed=False, mass=-5.0)])
    with pytest.raises(ScientificError):
        scene_adapter.from_contract(neg)


def test_unit_quaternion_yaw_and_rotated_aabb():
    q90 = [0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)]
    rot = geometry.quat_to_matrix(q90)
    assert np.allclose(rot @ [1, 0, 0], [0, 1, 0], atol=1e-9)
    lo, hi = geometry.aabb((0, 0, 0), (2.0, 1.0, 1.0), q90)
    assert np.allclose(hi - lo, [1.0, 2.0, 1.0], atol=1e-9)


def test_quaternion_rejects_non_unit():
    with pytest.raises(ValueError):
        geometry.quat_to_matrix([0, 0, 0, 2])


def test_point_in_rotated_box():
    q45 = [0, 0, math.sin(math.pi / 8), math.cos(math.pi / 8)]
    # Cube half-extent 0.5 rotated 45 degrees: along x the box reaches 0.5 / cos(45) = 0.707.
    pts = np.array([[0.0, 0.0, 0.0], [0.6, 0.0, 0.0], [0.75, 0.0, 0.0], [0.0, 0.0, 0.6]])
    inside = geometry.points_inside_box(pts, (0, 0, 0), (1.0, 1.0, 1.0), q45)
    assert list(inside) == [True, True, False, False]


def test_grid_world_index_round_trip():
    g = geometry.GridMap((0, 0, 0), 0.25, (8, 8, 8))
    idx = g.world_to_index((0.6, 1.1, 1.9))
    assert idx == (2, 4, 7)
    centre = g.index_to_world(idx)
    assert np.allclose(centre, [0.625, 1.125, 1.875])
    assert g.world_to_index((2.5, 0, 0)) is None  # outside
    assert g.world_to_index((-0.01, 0, 0)) is None
