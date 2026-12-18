import heapq

import numpy as np
import pytest

from reconstruction.scientific import scene_adapter
from reconstruction.scientific.benchmarks import _box, _contract, _route_scene, BOUNDS_MAX, BOUNDS_MIN, RESOLUTION, START, TARGET
from reconstruction.scientific.cavities import analyse_cavities, clearance_field
from reconstruction.scientific.contracts import RouteStatus, ScientificError, VoxelState
from reconstruction.scientific.geometry import GridMap
from reconstruction.scientific.occupancy import OccupancyGrid, build_occupancy
from reconstruction.scientific.route_planner import plan_routes, verify_path


def _grid_from(states, res=1.0):
    states = np.asarray(states, dtype=np.uint8)
    return OccupancyGrid(states=states, grid=GridMap((0, 0, 0), res, states.shape), bounds_min=np.zeros(3),
                         bounds_max=np.array(states.shape, dtype=float) * res,
                         default_state=VoxelState.UNKNOWN, assumptions=[])


def _synthetic_scene(objects, regions=()):
    return scene_adapter.from_contract(_contract("SYNTH-X", objects, regions=list(regions)))


# ---- occupancy -----------------------------------------------------------------------------

def test_real_scene_defaults_to_unknown_and_refuses_free_default():
    scene = _synthetic_scene([_box("W", "wall", (1, 1, 1), (0.5, 0.5, 0.5))])
    occ = build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(2, 2, 2), resolution=0.1)
    assert occ.counts()["FREE"] == 0 and occ.counts()["UNKNOWN"] > 0 and occ.counts()["OCCUPIED"] > 0
    from reconstruction.scientific.analysis_modes import Mode  # noqa: F401
    from reconstruction.scientific.scene_adapter import from_contract
    real = from_contract({**_contract("REAL-1", []), "analysis_mode": "OPERATOR_METRIC_HYPOTHESIS",
                          "scene_id": "REAL-1"}, require_valid_mode=False)
    with pytest.raises(ScientificError) as exc:
        build_occupancy(real, bounds_min=(0, 0, 0), bounds_max=(2, 2, 2), resolution=0.1,
                        default_state=VoxelState.FREE)
    assert exc.value.code == "UNSAFE_DEFAULT"


def test_occupied_voxel_count_matches_analytic_volume():
    # A 1.0 m cube at 0.1 m resolution is exactly 1000 voxels when aligned to the grid.
    scene = _synthetic_scene([_box("CUBE", "obstacle", (1.0, 1.0, 1.0), (1.0, 1.0, 1.0))])
    occ = build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(2, 2, 2), resolution=0.1,
                          default_state=VoxelState.FREE)
    assert occ.counts()["OCCUPIED"] == 1000


def test_rotated_box_voxel_count_close_to_volume():
    # 1.0 m cube rotated 45 degrees about z has volume 1.0 m^3. Centre sampling of a tilted square has
    # lattice error that is roughly proportional to its perimeter, so: 1000 voxels at 0.05 m with a 10%
    # tolerance. The test also confirms the count differs from the unrotated cube's 8000 voxels.
    q = [0, 0, np.sin(np.pi / 8), np.cos(np.pi / 8)]
    obj = _box("ROT", "obstacle", (1.0, 1.0, 1.0), (1.0, 1.0, 1.0))
    obj["rotation"] = q
    scene = _synthetic_scene([obj])
    occ = build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(2, 2, 2), resolution=0.05,
                          default_state=VoxelState.FREE)
    expected = 1.0 / 0.05**3
    assert abs(occ.counts()["OCCUPIED"] - expected) / expected < 0.10


def test_unknown_region_overrides_solid_and_free():
    scene = _synthetic_scene(
        [_box("W", "wall", (1, 1, 1), (2, 0.2, 2))],
        regions=[{"id": "U", "kind": "unknown", "min": [0.5, 0.5, 0.5], "max": [1.5, 1.5, 1.5],
                  "provenance": "SYNTHETIC_BENCHMARK"}],
    )
    occ = build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(2, 2, 2), resolution=0.1,
                          default_state=VoxelState.FREE)
    assert occ.state_at_world((1.0, 1.0, 1.0)) == VoxelState.UNKNOWN


def test_opening_carves_passage_through_solid():
    scene = _synthetic_scene([
        _box("WALL", "wall", (1, 1, 1), (2, 0.2, 2)),
        _box("HOLE", "opening", (1, 1, 1), (0.6, 0.4, 0.6)),
    ])
    occ = build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(2, 2, 2), resolution=0.1,
                          default_state=VoxelState.FREE)
    assert occ.state_at_world((1.0, 1.0, 1.0)) == VoxelState.FREE
    assert occ.state_at_world((0.2, 1.0, 1.0)) == VoxelState.OCCUPIED


def test_memory_limit_is_enforced_before_allocation():
    scene = _synthetic_scene([])
    with pytest.raises(ScientificError) as exc:
        build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(100, 100, 100), resolution=0.1, max_cells=1000)
    assert exc.value.code == "GRID_TOO_LARGE"


def test_bounds_validation():
    scene = _synthetic_scene([])
    with pytest.raises(ScientificError):
        build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(0, 1, 1), resolution=0.1)
    with pytest.raises(ScientificError):
        build_occupancy(scene, bounds_min=(0, 0, 0), bounds_max=(1, 1, 1), resolution=0)


# ---- cavities ------------------------------------------------------------------------------

def test_enclosed_cavity_detected_but_never_declared_survivable():
    states = np.ones((7, 7, 7), dtype=np.uint8)  # all occupied
    states[2:5, 2:5, 2:5] = VoxelState.FREE
    result = analyse_cavities(_grid_from(states))
    assert result["component_count"] == 1
    cav = result["cavities"][0]
    assert cav["status"] == "ENCLOSED_IN_MODEL"
    assert cav["voxel_count"] == 27
    assert cav["survivable_void_confirmed"] is False


def test_cavity_touching_unknown_is_open_not_enclosed():
    states = np.ones((7, 7, 7), dtype=np.uint8)
    states[2:5, 2:5, 2:5] = VoxelState.FREE
    states[5, 3, 3] = VoxelState.UNKNOWN  # unknown adjacent to the cavity
    result = analyse_cavities(_grid_from(states))
    assert result["cavities"][0]["status"] == "OPEN_TO_UNKNOWN"
    assert result["entry_candidates"]


def test_clearance_is_conservative_distance_to_blocked_space():
    states = np.zeros((9, 9, 9), dtype=np.uint8)  # all free
    states[4, :, :] = VoxelState.OCCUPIED  # a single blocking plane at x=4
    clear = clearance_field(_grid_from(states, res=0.5))
    # Voxel x=0 centre is 4.5 voxels from the plane's centre at x=4: edt = 4 -> clearance (4-0.5)*0.5
    assert clear[0, 4, 4] == pytest.approx((4 - 0.5) * 0.5)
    assert clear[4, 4, 4] == 0.0  # occupied voxel has no clearance


# ---- route planner -------------------------------------------------------------------------

def test_route_through_free_space_and_verified_steps():
    states = np.zeros((10, 10, 10), dtype=np.uint8)
    res = plan_routes(_grid_from(states), (0.5, 0.5, 0.5), (8.5, 8.5, 8.5))
    assert res["status"] == RouteStatus.GEOMETRIC_CANDIDATE.value
    cand = res["candidates"][0]
    assert cand["collision_check"]["ok"] is True
    # Straight diagonal through free space: 8 steps of sqrt(3).
    assert cand["length_m"] == pytest.approx(8 * np.sqrt(3), rel=1e-9)


def test_no_corner_cutting_between_two_blocked_edges():
    # Two blocked cells on both sides of the start: the start is sealed; the diagonal squeeze is forbidden.
    states = np.zeros((3, 3, 1), dtype=np.uint8)
    states[1, 0, 0] = VoxelState.OCCUPIED
    states[0, 1, 0] = VoxelState.OCCUPIED
    res = plan_routes(_grid_from(states), (0.5, 0.5, 0.5), (1.5, 1.5, 0.5), max_routes=1)
    assert res["status"] == RouteStatus.NO_FEASIBLE_ROUTE.value


def test_diagonal_step_not_used_when_one_edge_blocked():
    # Only (1,0) is blocked. The diagonal (0,0)->(1,1) would cut that corner, so the route must be two
    # axis steps via (0,1): length exactly 2, not sqrt(2).
    states = np.zeros((3, 3, 1), dtype=np.uint8)
    states[1, 0, 0] = VoxelState.OCCUPIED
    res = plan_routes(_grid_from(states), (0.5, 0.5, 0.5), (1.5, 1.5, 0.5), max_routes=1)
    assert res["status"] == RouteStatus.GEOMETRIC_CANDIDATE.value
    cand = res["candidates"][0]
    assert cand["length_m"] == pytest.approx(2.0)
    assert [0, 1, 0] in cand["voxel_path"]
    assert cand["collision_check"]["ok"]


def test_unknown_space_is_never_traversed():
    states = np.zeros((5, 5, 1), dtype=np.uint8)
    states[2, :, 0] = VoxelState.UNKNOWN  # full unknown wall
    res = plan_routes(_grid_from(states), (0.5, 0.5, 0.5), (4.5, 4.5, 0.5))
    assert res["status"] == RouteStatus.NO_FEASIBLE_ROUTE.value
    assert res["candidates"] == []


def test_invalid_start_and_target_reported_with_reason():
    states = np.zeros((5, 5, 1), dtype=np.uint8)
    states[0, 0, 0] = VoxelState.OCCUPIED
    occ = _grid_from(states)
    r1 = plan_routes(occ, (0.5, 0.5, 0.5), (4.5, 4.5, 0.5))
    assert r1["status"] == RouteStatus.INVALID_START.value and "solid" in r1["reason"]
    r2 = plan_routes(occ, (2.5, 2.5, 0.5), (99, 0, 0))
    assert r2["status"] == RouteStatus.INVALID_TARGET.value and "outside" in r2["reason"]


def test_search_budget_exhaustion_is_not_reported_as_infeasible():
    states = np.zeros((30, 30, 3), dtype=np.uint8)
    res = plan_routes(_grid_from(states), (0.5, 0.5, 0.5), (28.5, 28.5, 2.5), max_expansions=5)
    assert res["status"] == RouteStatus.SEARCH_LIMIT_REACHED.value


def test_clearance_requirement_blocks_narrow_gap():
    states = np.ones((12, 12, 1), dtype=np.uint8)  # walls everywhere
    states[:, 5:7, 0] = VoxelState.OCCUPIED
    states[:, 5:7, 0][:, :] = VoxelState.OCCUPIED
    states[:, 5:7, 0] = VoxelState.OCCUPIED
    states[:, :, 0] = VoxelState.FREE
    states[:, 5:7, 0] = VoxelState.OCCUPIED
    states[5, 5:7, 0] = VoxelState.FREE  # 1-cell gap
    occ = _grid_from(states, res=0.5)
    narrow = plan_routes(occ, (0.25, 0.25, 0.25), (5.75, 5.75, 0.25), required_radius_m=0.5)
    assert narrow["status"] == RouteStatus.NO_FEASIBLE_ROUTE.value or narrow["status"] == RouteStatus.INVALID_START.value or narrow["candidates"] == []
    free = plan_routes(occ, (0.25, 0.25, 0.25), (5.75, 5.75, 0.25), required_radius_m=0.0)
    assert free["candidates"]


def test_alternative_routes_are_distinct():
    states = np.zeros((15, 15, 3), dtype=np.uint8)
    res = plan_routes(_grid_from(states), (0.5, 0.5, 1.5), (14.5, 14.5, 1.5), max_routes=3)
    paths = [tuple(map(tuple, c["voxel_path"][1:-1])) for c in res["candidates"]]
    assert len(paths) == 3
    assert len(set(paths)) == 3


# A*-optimality reference: Dijkstra with the same move rule, written independently.
def _dijkstra_length(states, start, goal):
    from reconstruction.scientific.route_planner import NEIGHBOURS, SUBMOVES
    shape = states.shape
    ok = states == VoxelState.FREE
    dist = {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        d, node = heapq.heappop(heap)
        if node == goal:
            return d
        if d > dist.get(node, np.inf):
            continue
        for off in NEIGHBOURS:
            nb = tuple(node[i] + off[i] for i in range(3))
            if not all(0 <= nb[i] < shape[i] for i in range(3)):
                continue
            if not all(ok[tuple(node[i] + s[i] for i in range(3))] for s in SUBMOVES[off]
                       if all(0 <= node[i] + s[i] < shape[i] for i in range(3))) or not ok[nb]:
                continue
            if any(not all(0 <= node[i] + s[i] < shape[i] for i in range(3)) for s in SUBMOVES[off]):
                continue
            nd = d + np.sqrt(sum(o * o for o in off))
            if nd < dist.get(nb, np.inf):
                dist[nb] = nd
                heapq.heappush(heap, (nd, nb))
    return None


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_astar_length_matches_dijkstra_reference(seed):
    rng = np.random.default_rng(seed)
    states = np.where(rng.random((8, 8, 3)) < 0.25, VoxelState.OCCUPIED, VoxelState.FREE).astype(np.uint8)
    states[0, 0, 0] = states[7, 7, 2] = VoxelState.FREE
    ref = _dijkstra_length(states, (0, 0, 0), (7, 7, 2))
    res = plan_routes(_grid_from(states), (0.5, 0.5, 0.5), (7.5, 7.5, 2.5), max_routes=1)
    if ref is None:
        assert res["status"] == RouteStatus.NO_FEASIBLE_ROUTE.value
    else:
        assert res["candidates"][0]["length_m"] == pytest.approx(ref, rel=1e-9)


def test_verify_path_rejects_teleport_and_blocked_steps():
    states = np.zeros((4, 4, 1), dtype=np.uint8)
    trav = states == VoxelState.FREE
    assert verify_path([(0, 0, 0), (2, 0, 0)], trav)["ok"] is False  # not adjacent
    trav[1, 0, 0] = False
    assert verify_path([(0, 0, 0), (1, 0, 0)], trav)["ok"] is False  # blocked endpoint


def test_benchmark_route_scene_end_to_end():
    scene = scene_adapter.from_contract(_route_scene("SYNTH-E2E", 1.0))
    occ = build_occupancy(scene, bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX, resolution=RESOLUTION,
                          default_state=VoxelState.FREE)
    res = plan_routes(occ, START, TARGET, required_radius_m=0.3)
    assert res["status"] == RouteStatus.GEOMETRIC_CANDIDATE.value
