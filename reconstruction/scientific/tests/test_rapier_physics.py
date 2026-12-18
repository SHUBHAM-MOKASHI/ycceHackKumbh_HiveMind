"""Rapier3D physics tests. Each expected value is derived from geometry or mass, stated in fixtures.py."""

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from reconstruction.scientific import benchmarks, physics, reassessment, removal, scene_adapter
from reconstruction.scientific import contact_graph, keystones
from reconstruction.scientific.contracts import ScientificError, VoxelState
from reconstruction.scientific.rapier import fixtures as F
from reconstruction.scientific.rapier import provider

WORKER = Path(provider.WORKER_PATH)
CFG = physics.PhysicsConfig()

pytestmark = pytest.mark.skipif(not provider.engine_status()["available"], reason="Rapier3D not installed")


def _scene(contract):
    return scene_adapter.from_contract(contract)


def test_engine_reports_pinned_version_and_node():
    st = provider.engine_status()
    assert st["available"] is True
    assert st["version"] == "0.21.0"
    assert st["node"].startswith("v")


def test_worker_resolves_package_from_any_working_directory():
    with tempfile.TemporaryDirectory() as tmp:
        out = subprocess.run(["node", str(WORKER)], input=json.dumps({"protocol": provider.PROTOCOL, "op": "version"}).encode(),
                             capture_output=True, cwd=tmp, timeout=60)
    body = json.loads(out.stdout)
    assert body["ok"] is True and body["engine"]["version"] == "0.21.0"


def test_stable_structure_is_not_initially_unstable():
    sim = provider.simulate(_scene(F.stable_structure()), remove_id=None, config=CFG)
    assert sim["initially_unstable"] is False
    assert sim["initial_settle_max_m"] < physics.INITIAL_SETTLE_TOL_M


def test_critical_pier_removal_moves_slab_more_than_5cm():
    contract, rid = F.critical_pier()
    res = removal.simulate_removal(_scene(contract), rid, CFG)
    assert res["status"] == "OK"
    assert res["classification"] == "POTENTIALLY_CRITICAL"
    assert res["max_displacement_cm"] > 5.0
    assert res["affected_object_ids"] == ["SLAB"]


def test_non_supporting_block_removal_moves_nothing():
    contract, rid = F.non_supporting_block()
    res = removal.simulate_removal(_scene(contract), rid, CFG)
    assert res["status"] == "OK"
    assert res["max_displacement_cm"] < 0.01
    assert res["affected_object_ids"] == []
    assert res["classification"] != "POTENTIALLY_CRITICAL"


def test_initially_unstable_floater_is_detected_and_falls_its_gap():
    res = removal.simulate_removal(_scene(F.initially_unstable()), "FLOATER", CFG)
    assert res["classification"] == "INITIALLY_UNSTABLE"
    # The floater starts 0.35 m above the slab top and comes to rest on it, so it moves about 0.35 m.
    assert abs(res["initial_settle_max_m"] - 0.35) < 0.02


def test_rotation_and_height_of_rotated_block_are_physically_consistent():
    sim = provider.simulate(_scene(F.rotated_block()), remove_id=None, config=CFG)
    pose = sim["settled_poses"]["ROT"]
    assert abs(pose["position"][2] - 0.3) < 2e-3          # half the 0.6 m height, resting on the ground
    assert abs(pose["position"][0]) < 1e-3 and abs(pose["position"][1]) < 1e-3
    # Yaw of 45 degrees must survive settling: the orientation changes by less than 0.5 degrees.
    init = _scene(F.rotated_block()).objects["ROT"].quat
    dot = abs(sum(a * b for a, b in zip(pose["quat"], init)))
    assert math.degrees(2 * math.acos(min(1.0, dot))) < 0.5


def test_frames_are_ordered_and_cover_the_removal_phase():
    contract, rid = F.critical_pier()
    res = removal.simulate_removal(_scene(contract), rid, CFG)
    frames = res["frames"]
    times = [f["t_s"] for f in frames]
    assert times[0] == 0.0
    assert times == sorted(times)
    assert abs(times[-1] - CFG.removal_steps * CFG.timestep_s) < 1e-9
    assert len(frames) == CFG.removal_steps // CFG.record_every + 1
    assert rid not in frames[-1]["poses"]


def test_repeatability_within_1e9_m():
    contract, rid = F.critical_pier()
    a = removal.simulate_removal(_scene(contract), rid, CFG)
    b = removal.simulate_removal(_scene(contract), rid, CFG)
    for k in a["per_object_displacement_m"]:
        assert abs(a["per_object_displacement_m"][k] - b["per_object_displacement_m"][k]) <= 1e-9


def test_translated_scene_gives_same_displacements():
    """Rapier computes in f32. A 5 m offset changes the last digits, so the comparison is relative for
    large motions and absolute (0.1 mm) for the rest. Measured differences are reported in the test log."""
    contract, rid = F.critical_pier()
    shifted = json.loads(json.dumps(contract))
    for obj in shifted["objects"]:
        obj["position"] = [obj["position"][0] + 5.0, obj["position"][1] - 3.0, obj["position"][2]]
    a = removal.simulate_removal(_scene(contract), rid, CFG)
    b = removal.simulate_removal(_scene(shifted), rid, CFG)
    for k, v in a["per_object_displacement_m"].items():
        other = b["per_object_displacement_m"][k]
        if v > 1e-3:
            assert abs(v - other) / v < 0.01, (k, v, other)
        else:
            assert abs(v - other) < 1e-4, (k, v, other)
    # Positions shift exactly with the input frame (settle-only run, which reports initial positions).
    sim_a = provider.simulate(_scene(contract), remove_id=None, config=CFG)
    sim_b = provider.simulate(_scene(shifted), remove_id=None, config=CFG)
    assert abs(sim_b["initial_positions"]["SLAB"][0] - (sim_a["initial_positions"]["SLAB"][0] + 5.0)) < 1e-12


def test_relative_geometry_is_rejected_by_worker_and_provider():
    contract = F.stable_structure()
    scene = _scene(contract)
    scene.units = "relative"
    with pytest.raises(ScientificError) as exc:
        provider.build_request(scene, None, settle_steps=1, removal_steps=1, record_every=1, max_wall_s=5)
    assert exc.value.code == "RELATIVE_GEOMETRY"


def test_worker_rejects_relative_units_directly():
    payload = {"protocol": provider.PROTOCOL, "op": "simulate", "units": "relative", "objects": [], "remove_id": None}
    out = subprocess.run(["node", str(WORKER)], input=json.dumps(payload).encode(), capture_output=True, timeout=60)
    body = json.loads(out.stdout)
    assert body["ok"] is False and body["error"]["code"] == "RELATIVE_GEOMETRY"


def test_missing_mass_is_not_invented():
    res = removal.simulate_removal(_scene(F.missing_mass()), "NOMASS", CFG)
    assert res["status"] == "NOT_COMPUTABLE"
    assert res["missing_inputs"] == {"NOMASS": ["mass_or_density"]}


def test_negative_mass_is_refused_before_simulation():
    contract = F.stable_structure()
    for obj in contract["objects"]:
        if obj["id"] == "SLAB":
            obj["mass_kg"] = -5.0
    with pytest.raises(ScientificError) as exc:
        provider.simulate(_scene(contract), remove_id=None, config=CFG)
    assert exc.value.code in ("INVALID_SCENE", "INVALID_INPUT")


def test_worker_itself_refuses_negative_mass_and_bad_solver_setting():
    base = {"protocol": provider.PROTOCOL, "op": "simulate", "units": "m", "remove_id": None,
            "objects": [{"id": "B", "center": [0, 0, 1], "dimensions": [1, 1, 1], "quat": [0, 0, 0, 1],
                         "fixed": False, "mass_kg": -1.0, "friction": 0.5}]}
    out = subprocess.run(["node", str(WORKER)], input=json.dumps(base).encode(), capture_output=True, timeout=60)
    assert json.loads(out.stdout)["error"]["code"] == "INVALID_INPUT"
    base["objects"][0]["mass_kg"] = 10.0
    base["config"] = {"solver_iterations": 0}
    out = subprocess.run(["node", str(WORKER)], input=json.dumps(base).encode(), capture_output=True, timeout=60)
    assert json.loads(out.stdout)["error"]["code"] == "LIMIT"


def test_invalid_block_id_is_refused():
    res = removal.simulate_removal(_scene(F.stable_structure()), "NOPE", CFG)
    assert res["status"] == "INVALID_INPUT"


def test_worker_wall_clock_limit_is_enforced():
    payload = provider.build_request(_scene(F.stable_structure()), None, settle_steps=2400, removal_steps=4800,
                                     record_every=1, max_wall_s=0.001)
    with pytest.raises(ScientificError) as exc:
        provider._run_worker(payload, timeout_s=60)
    assert exc.value.code == "SIMULATION_TIMEOUT"


def test_oversized_input_is_refused_before_running():
    big = {"protocol": provider.PROTOCOL, "op": "simulate", "pad": "x" * (provider.MAX_INPUT_BYTES + 10)}
    with pytest.raises(ScientificError) as exc:
        provider._run_worker(big, timeout_s=30)
    assert exc.value.code == "INPUT_TOO_LARGE"


def test_missing_engine_reports_not_computable(monkeypatch):
    monkeypatch.setattr(provider, "engine_status", lambda: {"available": False, "reason": "forced"})
    contract, rid = F.critical_pier()
    res = removal.simulate_removal(_scene(contract), rid, CFG)
    assert res["status"] == "NOT_COMPUTABLE"
    assert "forced" in res["reason"]


def test_global_equilibrium_of_the_stack_is_conserved():
    """Vertical equilibrium: total ground reaction equals total weight (5500 kg) to 0.1 %."""
    sim = provider.simulate(_scene(F.stable_structure()), remove_id=None, config=CFG)
    total_weight = (2000.0 + 2000.0 + 1500.0) * 9.81
    ground = sum(c["normal_force_N"] for c in sim["initial_contacts"] if "ground" in c["objects"])
    assert abs(ground - total_weight) / total_weight < 1e-3


def test_slab_load_is_carried_by_both_piers_with_documented_split_tolerance():
    """Slab weight (1500 kg) is carried by the two piers. The solver's split between them is not exactly equal
    (about 5 % here, independent of iteration count); the sum is conserved to 2 %. See the reported limitation."""
    sim = provider.simulate(_scene(F.stable_structure()), remove_id=None, config=CFG)
    slab_weight = 1500.0 * 9.81
    forces = {tuple(c["objects"]): c["normal_force_N"] for c in sim["initial_contacts"] if "SLAB" in c["objects"]}
    left = forces[("PIER-L", "SLAB")]
    right = forces[("PIER-R", "SLAB")]
    assert abs(left + right - slab_weight) / slab_weight < 0.02
    assert abs(left - right) / (left + right) < 0.10


def test_contact_graph_separates_load_transfer_from_declared_hypotheses():
    scene = _scene(F.stable_structure())
    sim = provider.simulate(scene, remove_id=None, config=CFG)
    graph = contact_graph.build(scene, sim)
    kinds = {tuple(e["objects"]): e["kind"] for e in graph["edges"]}
    assert kinds[("PIER-L", "SLAB")] == "MODELLED_LOAD_TRANSFER"
    assert all(h["verified"] is False for h in graph["declared_support_hypotheses"])
    deps = contact_graph.dependents(graph, "PIER-L")
    assert deps["direct_dependents"] == ["SLAB"]
    assert deps["indirect_dependents"] == []


def test_keystone_sweep_ranks_by_simulated_displacement_only():
    scene = _scene(F.critical_pier()[0])
    out = keystones.sweep(scene, CFG)
    evaluated = [r for r in out["rows"] if r["max_displacement_m"] is not None]
    assert out["evaluated"] == 3
    top = out["rows"][0] if False else sorted(evaluated, key=lambda r: r["rank_by_simulated_displacement"])[0]
    assert top["max_displacement_m"] == max(r["max_displacement_m"] for r in evaluated)
    assert top["object_id"] in ("PIER-L", "PIER-R")


def test_post_removal_scene_preserves_original_and_moves_slab():
    contract, rid = F.critical_pier()
    before = scene_adapter.from_contract(contract)
    res = removal.simulate_removal(before, rid, CFG)
    hyp = reassessment.hypothetical_contract(contract, res)
    after = scene_adapter.from_contract(hyp)
    assert "PIER-L" in before.objects and "PIER-L" not in after.objects
    assert before.objects["SLAB"].center[2] == pytest.approx(1.15)        # original untouched
    assert after.objects["SLAB"].center[2] < 1.0                           # slab has fallen in the hypothetical
    assert hyp["scene_id"].endswith("+REMOVED-PIER-L")


def test_post_removal_route_comparison_reports_occupancy_change():
    contract, rid = F.critical_pier()
    before = scene_adapter.from_contract(contract)
    res = removal.simulate_removal(before, rid, CFG)
    after = scene_adapter.from_contract(reassessment.hypothetical_contract(contract, res))
    cmp = reassessment.compare(before, after, bounds_min=[-3, -2, 0], bounds_max=[3, 2, 2.5], resolution=0.1,
                               default_state=VoxelState.FREE, start=[-2.8, 0, 0.3], target=[2.8, 0, 0.3],
                               required_radius_m=0.0, max_routes=3, max_cells=2_000_000, max_expansions=500_000)
    assert cmp["occupancy_changed_voxels"] > 0
    assert cmp["voxel_transitions"]["FREE_to_OCCUPIED"] > 0
    assert cmp["scene_revision_before"] == before.revision
    assert cmp["verdict"] in ("ROUTE_CHANGED", "ROUTE_STILL_AVAILABLE", "ROUTE_BLOCKED_BY_REMOVAL",
                              "ROUTE_AVAILABLE_AFTER_REMOVAL", "NO_ROUTE_BEFORE_OR_AFTER")


def test_unknown_removed_volume_stays_unknown_under_default_state():
    contract, rid = F.critical_pier()
    before = scene_adapter.from_contract(contract)
    res = removal.simulate_removal(before, rid, CFG)
    after = scene_adapter.from_contract(reassessment.hypothetical_contract(contract, res))
    cmp = reassessment.compare(before, after, bounds_min=[-3, -2, 0], bounds_max=[3, 2, 2.5], resolution=0.1,
                               default_state=VoxelState.UNKNOWN, start=[-2.8, 0, 0.3], target=[2.8, 0, 0.3],
                               required_radius_m=0.0, max_routes=2, max_cells=2_000_000, max_expansions=500_000)
    assert cmp["voxel_transitions"]["OCCUPIED_to_UNKNOWN"] > 0
    assert cmp["voxel_transitions"]["OCCUPIED_to_FREE"] == 0


def test_benchmark_repeatability_and_stability_pass():
    results = {r["benchmark_id"]: r for r in benchmarks.run_all()}
    for bid in ("B1", "B2", "B3", "B11", "B12"):
        assert results[bid]["agrees"] is True, results[bid]["observed"]


def test_removal_result_reports_engine_version_and_assumptions():
    contract, rid = F.critical_pier()
    res = removal.simulate_removal(_scene(contract), rid, CFG)
    assert res["engine_version"] == "0.21.0"
    assert res["gravity_z_m_s2"] == -9.81  # signed: gravity acts along -z in the z-up frame
    assert res["ground_friction"] == 0.6
    assert res["timestep_s"] == pytest.approx(1 / 240)
    assert res["max_displacement_cm"] > 0
    assert res["final_poses"] and rid not in res["final_poses"]
    assert res["end_state_motion_m"] is not None
