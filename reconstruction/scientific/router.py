"""Independent scientific API. Mounted under /api/reconstruction/scientific/.

Every response carries the scene revision it was computed for, the analysis mode, and its
limitations. Gate failures return HTTP 422 with a stable code. Requests that name an expected scene
revision are rejected with 409 when the scene has changed, so stale results are never shown as
current. NOT_COMPUTABLE is a normal 200 result, because it is a correct and honest answer.
"""

from __future__ import annotations

import math
import time

import numpy as np
import scipy
from fastapi import APIRouter, Body, HTTPException

from . import analysis_modes, benchmarks, contact_graph, keystones, physics, reassessment, removal, scene_adapter, validation
from .validation import check_expected_identity
from . import equilibrium, load_assessment
from .rapier import provider as rapier
from .cavities import analyse_cavities
from .contracts import BASE_LIMITATIONS, ScientificError, Status, VoxelState
from .occupancy import DEFAULT_MAX_CELLS, build_occupancy
from .route_planner import plan_routes

router = APIRouter(prefix="/api/reconstruction/scientific", tags=["scientific"])


def _error(status_code: int, code: str, message: str, **extra):
    raise HTTPException(status_code=status_code, detail={"status": Status.INVALID_INPUT.value, "code": code,
                                                         "message": message, **extra})


def _load(contract: dict | None):
    if not isinstance(contract, dict):
        _error(422, "INVALID_INPUT", "Body must contain a 'scene' object (structural scene contract).")
    try:
        return scene_adapter.from_contract(contract, require_valid_mode=True)
    except ScientificError as exc:
        _error(422, exc.code, exc.message)


def _check_revision(scene, body: dict):
    try:
        check_expected_identity(scene, body.get("expected_scene_id"))
    except ScientificError as exc:
        _error(409, exc.code, exc.message, scene_id=scene.scene_id)
    expected = body.get("expected_revision")
    if expected is not None and int(expected) != scene.revision:
        raise HTTPException(
            status_code=409,
            detail={"status": "STALE_SCENE_REVISION", "code": "STALE_SCENE_REVISION",
                    "message": f"Scene is at revision {scene.revision}; the request was built for {expected}. "
                               "Recompute against the current scene.",
                    "scene_revision": scene.revision},
        )


def _gate(scene, capability: str):
    try:
        analysis_modes.gate(scene.analysis_mode, capability)
        if capability in analysis_modes.METRIC_CAPABILITIES:
            # Metric scale, provenance and units are enforced here, independently of the frontend.
            validation.require_metric_scene(scene)
    except ScientificError as exc:
        _error(422, exc.code, exc.message, analysis_mode=scene.analysis_mode, scale_status=scene.scale_status)


def _bounds(body: dict):
    try:
        lo = np.asarray(body["bounds_min"], dtype=float)
        hi = np.asarray(body["bounds_max"], dtype=float)
        res = float(body["resolution_m"])
    except (KeyError, TypeError, ValueError):
        _error(422, "INVALID_INPUT", "bounds_min, bounds_max (3-vectors, metres) and resolution_m are required.")
    return lo, hi, res


def _grid(scene, body: dict, *, default_state: VoxelState = VoxelState.UNKNOWN):
    lo, hi, res = _bounds(body)
    max_cells = int(body.get("max_cells", DEFAULT_MAX_CELLS))
    default = body.get("default_state", "UNKNOWN")
    if default not in ("UNKNOWN", "FREE"):
        _error(422, "INVALID_INPUT", "default_state must be UNKNOWN or FREE.")
    state = VoxelState.FREE if default == "FREE" else VoxelState.UNKNOWN
    try:
        return build_occupancy(scene, bounds_min=lo, bounds_max=hi, resolution=res,
                               default_state=state, max_cells=max_cells)
    except ScientificError as exc:
        _error(422, exc.code, exc.message)


@router.get("/status")
def status():
    return {
        "engines": {
            "physics": rapier.engine_status(),
            "physics_pybullet_optional": physics.engine_status(),
            "removal": {"available": rapier.engine_status()["available"],
                        "provider": "rapier3d-compat", "timestep_s": 1 / 240, "gravity_z_m_s2": -9.81},
            "occupancy": {"available": True},
            "cavities": {"available": True, "library": f"scipy {scipy.__version__}"},
            "route_planner": {"available": True, "algorithm": "3D A*, 26-connected, corner-cut check"},
            "equilibrium": {"available": True, "engine": equilibrium.engine_info(),
                            "scope": "Bounded rigid-block LP. Not reinforced-concrete capacity, not a Factor of Safety."},
            "load_assessment": {"available": True, "scope": "Entry and return configurations, rigid-block contacts "
                                "from Rapier. Each configuration is evaluated separately."},
            "route_structure": {"available": True, "scope": "A* samples mapped to one explicit supporting surface; "
                                "others NOT_COMPUTABLE. Not a safety classification."},
            "shoring": {"available": True, "scope": "Hypothetical evaluation of explicit candidates only. Undeclared "
                        "capacity is withheld. Not a recommendation."},
            "contact_graph": {"available": rapier.engine_status()["available"],
                              "basis": "settled-state solver contacts from Rapier"},
            "keystone_sweep": {"available": rapier.engine_status()["available"], "max_objects": keystones.MAX_SWEEP},
            "post_removal_reassessment": {"available": True, "basis": "occupancy + A* on hypothetical scene; "
                                          "structural before/after via /removal/reassess-structural"},
        },
        "analysis_modes": sorted(analysis_modes.CAPABILITIES),
        "capabilities": {m: sorted(c) for m, c in analysis_modes.CAPABILITIES.items()},
        "limitations": list(BASE_LIMITATIONS),
    }


@router.post("/validate")
def validate(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    return {
        "status": Status.OK.value,
        "valid": True,
        "scene_id": scene.scene_id,
        "scene_revision": scene.revision,
        "analysis_mode": scene.analysis_mode,
        "units": scene.units,
        "object_count": len(scene.objects),
        "missing_physical_inputs": {o.id: o.missing_physical() for o in scene.objects.values() if o.missing_physical()},
        "limitations": list(BASE_LIMITATIONS),
    }


@router.post("/occupancy")
def occupancy(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    _gate(scene, "occupancy")
    _check_revision(scene, body)
    t0 = time.perf_counter()
    grid = _grid(scene, body)
    return {
        "status": Status.OK.value,
        "scene_revision": scene.revision,
        "analysis_mode": scene.analysis_mode,
        "occupancy": grid.summary(),
        "compute_ms": (time.perf_counter() - t0) * 1000.0,
        "limitations": list(BASE_LIMITATIONS),
    }


@router.post("/cavities")
def cavities(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    _gate(scene, "occupancy")
    _check_revision(scene, body)
    grid = _grid(scene, body)
    result = analyse_cavities(grid)
    return {"status": Status.OK.value, "scene_revision": scene.revision, "analysis_mode": scene.analysis_mode,
            **result}


@router.post("/route")
def route(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    _gate(scene, "routing")
    _check_revision(scene, body)
    grid = _grid(scene, body)
    try:
        start = [float(v) for v in body["start_m"]]
        target = [float(v) for v in body["target_m"]]
        radius = float(body.get("required_radius_m", 0.0))
        max_routes = int(body.get("max_routes", 3))
        max_expansions = int(body.get("max_expansions", 500_000))
    except (KeyError, TypeError, ValueError):
        _error(422, "INVALID_INPUT", "start_m and target_m (3-vectors), required_radius_m, max_routes must be valid.")
    if not 1 <= max_routes <= 10:
        _error(422, "INVALID_INPUT", "max_routes must be between 1 and 10.")
    if not 1_000 <= max_expansions <= 5_000_000:
        _error(422, "INVALID_INPUT", "max_expansions must be between 1,000 and 5,000,000.")
    try:
        result = plan_routes(grid, start, target, required_radius_m=radius, max_routes=max_routes,
                             max_expansions=max_expansions, scene_revision=scene.revision)
    except ValueError as exc:
        _error(422, "INVALID_INPUT", str(exc))
    result["analysis_mode"] = scene.analysis_mode
    # Structural assessment is kept separate from geometric feasibility.
    result["structural_assessment"] = {
        "status": "STRUCTURAL_ASSESSMENT_NOT_COMPUTABLE",
        "reason": "Equilibrium and load-position analysis are not integrated. A collision-free path is not "
                  "a statement of structural safety.",
    }
    return result


def _block_id(scene, body: dict) -> str:
    block_id = body.get("block_id")
    if not isinstance(block_id, str):
        _error(422, "INVALID_INPUT", "block_id must be a string.")
    if block_id not in scene.objects:
        _error(422, "INVALID_BLOCK_ID", f"No object with id {block_id!r} in the scene.")
    return block_id


@router.post("/removal")
def removal_endpoint(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    _gate(scene, "physics")
    _check_revision(scene, body)
    block_id = _block_id(scene, body)
    try:
        config = physics.PhysicsConfig(**{k: v for k, v in body.get("physics", {}).items()
                                          if k in physics.PhysicsConfig.__dataclass_fields__})
        config.validate()
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    return removal.simulate_removal(scene, block_id, config)


def _physics_config(body: dict):
    try:
        config = physics.PhysicsConfig(**{k: v for k, v in body.get("physics", {}).items()
                                          if k in physics.PhysicsConfig.__dataclass_fields__})
        config.validate()
    except (ScientificError, TypeError) as exc:
        _error(422, getattr(exc, "code", "INVALID_INPUT"), str(exc))
    return config


@router.post("/removal/reassess")
def removal_reassess(body: dict = Body(...)):
    original_contract = body.get("scene")
    scene = _load(original_contract)
    _gate(scene, "physics")
    _gate(scene, "routing")
    _check_revision(scene, body)
    block_id = _block_id(scene, body)
    config = _physics_config(body)
    removal_result = removal.simulate_removal(scene, block_id, config)
    if removal_result["status"] != Status.OK.value:
        return {"status": removal_result["status"], "scene_revision": scene.revision, "removal": removal_result,
                "reassessment": None, "reason": removal_result.get("reason")}
    try:
        hyp_contract = reassessment.hypothetical_contract(original_contract, removal_result)
        hyp_scene = scene_adapter.from_contract(hyp_contract)
        lo, hi, res = _bounds(body)
        start = [float(v) for v in body["start_m"]]
        target = [float(v) for v in body["target_m"]]
        radius = float(body.get("required_radius_m", 0.0))
        default = body.get("default_state", "UNKNOWN")
        if default not in ("UNKNOWN", "FREE"):
            _error(422, "INVALID_INPUT", "default_state must be UNKNOWN or FREE.")
        state = VoxelState.FREE if default == "FREE" else VoxelState.UNKNOWN
        comparison = reassessment.compare(
            scene, hyp_scene, bounds_min=lo, bounds_max=hi, resolution=res, default_state=state,
            start=start, target=target, required_radius_m=radius,
            max_routes=int(body.get("max_routes", 3)), max_cells=int(body.get("max_cells", DEFAULT_MAX_CELLS)),
            max_expansions=int(body.get("max_expansions", 500_000)),
        )
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    except (KeyError, TypeError, ValueError) as exc:
        _error(422, "INVALID_INPUT", f"start_m, target_m, bounds and resolution are required: {exc}")
    return {
        "status": Status.OK.value,
        "scene_revision": scene.revision,
        "hypothetical_scene_id": hyp_scene.scene_id,
        "analysis_mode": scene.analysis_mode,
        "removal": removal_result,
        "reassessment": comparison,
        "limitations": list(BASE_LIMITATIONS) + [
            "The after-scene uses modelled final poses from a rigid-body run, not observations.",
            "Space freed by the removed object takes the grid default state, not FREE, unless default_state is FREE.",
        ],
    }


def _scene_envelope(scene, result_status):
    return {"status": result_status, "scene_id": scene.scene_id, "scene_revision": scene.revision,
            "analysis_mode": scene.analysis_mode, "scale_status": scene.scale_status, "units": scene.units}


@router.post("/equilibrium")
def equilibrium_endpoint(body: dict = Body(...)):
    """Maximum modelled multiplier on the stated loads under bounded rigid-block equilibrium."""
    scene = _load(body.get("scene"))
    _gate(scene, "equilibrium")
    _check_revision(scene, body)
    config = _physics_config(body)
    try:
        out = load_assessment.run(scene, {"loads": body.get("loads")}, body.get("contact_limits"), config)
    except load_assessment.NotComputable as exc:
        return {**_scene_envelope(scene, Status.NOT_COMPUTABLE.value), "reason": exc.reason,
                "missing_inputs": exc.missing}
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    evaluation = out["results"]["loads"]
    return {
        **_scene_envelope(scene, evaluation["status"]),
        "readiness": validation.require_metric_scene(scene),
        "hypothetical": scene.analysis_mode != "SYNTHETIC_BENCHMARK",
        "evaluation": evaluation,
        "contacts": out["contacts"],
        "engine": out["engine"],
        "assumptions": list(equilibrium.ASSUMPTIONS) + list(load_assessment.ASSUMPTIONS_EXTRA),
        "limitations": list(equilibrium.LIMITATIONS) + list(BASE_LIMITATIONS),
    }


@router.post("/load-assessment")
def load_assessment_endpoint(body: dict = Body(...)):
    """Entry and return configurations, each evaluated independently against the same contact model."""
    scene = _load(body.get("scene"))
    _gate(scene, "equilibrium")
    _check_revision(scene, body)
    configs = body.get("configurations")
    if not isinstance(configs, dict) or set(configs) != {"entry", "return"}:
        _error(422, "INVALID_INPUT", "configurations must be an object with exactly 'entry' and 'return' load lists.")
    config = _physics_config(body)
    try:
        out = load_assessment.run(scene, {"entry": configs["entry"], "return": configs["return"]},
                                  body.get("contact_limits"), config)
    except load_assessment.NotComputable as exc:
        return {**_scene_envelope(scene, Status.NOT_COMPUTABLE.value), "reason": exc.reason,
                "missing_inputs": exc.missing}
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    entry, ret = out["results"]["entry"], out["results"]["return"]
    if entry["status"] == "OK" and ret["status"] == "OK":
        if abs(entry["multiplier"] - ret["multiplier"]) <= 1e-9:
            more = "equal"
        else:
            more = "return" if ret["multiplier"] < entry["multiplier"] else "entry"
    else:
        more = None
    return {
        **_scene_envelope(scene, "OK"),
        "readiness": validation.require_metric_scene(scene),
        "hypothetical": scene.analysis_mode != "SYNTHETIC_BENCHMARK",
        "entry": entry,
        "return": ret,
        "comparison": {"entry_status": entry["status"], "return_status": ret["status"],
                       "entry_multiplier": entry["multiplier"], "return_multiplier": ret["multiplier"],
                       "more_limiting_configuration": more,
                       "note": "Each configuration is evaluated separately. The full rescue load is never applied "
                               "to every object at once."},
        "route_structural_assessment": {
            "status": Status.NOT_COMPUTABLE.value,
            "reason": "Associating sampled route positions with supporting surfaces is not implemented in this "
                      "milestone. A geometric route is not a structural result.",
        },
        "contacts": out["contacts"],
        "engine": out["engine"],
        "assumptions": list(equilibrium.ASSUMPTIONS) + list(load_assessment.ASSUMPTIONS_EXTRA),
        "limitations": list(equilibrium.LIMITATIONS) + list(BASE_LIMITATIONS),
    }


def _structure_params(body: dict, scene):
    """Parses the shared route-structure request fields. Raises HTTPException on invalid input."""
    from . import route_structure
    lo, hi, res = _bounds(body)
    try:
        start = [float(v) for v in body["start_m"]]
        target = [float(v) for v in body["target_m"]]
        walking_z = float(body["walking_surface_z_m"])
    except (KeyError, TypeError, ValueError):
        _error(422, "INVALID_INPUT", "start_m, target_m, walking_surface_z_m are required numbers.")
    if not math.isfinite(walking_z) or walking_z < 0:
        _error(422, "INVALID_INPUT", "walking_surface_z_m must be a finite number >= 0.")
    try:
        items = route_structure.parse_config_items(body.get("configurations"))
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    default = body.get("default_state", "UNKNOWN")
    if default not in ("UNKNOWN", "FREE"):
        _error(422, "INVALID_INPUT", "default_state must be UNKNOWN or FREE.")
    if default == "FREE" and scene.analysis_mode != "SYNTHETIC_BENCHMARK":
        _error(422, "UNSAFE_DEFAULT", "Free default space is permitted only in SYNTHETIC_BENCHMARK scenes.")
    params = dict(bounds_min=lo, bounds_max=hi, resolution=res, start=start, target=target,
                  required_radius_m=float(body.get("required_radius_m", 0.0)),
                  max_routes=int(body.get("max_routes", 3)),
                  max_cells=int(body.get("max_cells", DEFAULT_MAX_CELLS)),
                  max_expansions=int(body.get("max_expansions", 500_000)),
                  default_state=VoxelState.FREE if default == "FREE" else VoxelState.UNKNOWN)
    return params, walking_z, items


@router.post("/route-structure")
def route_structure_endpoint(body: dict = Body(...)):
    """Geometric routes with modelled structural assessment at sampled positions on explicit supporting surfaces."""
    from . import route_structure
    scene = _load(body.get("scene"))
    _gate(scene, "equilibrium")
    _check_revision(scene, body)
    params, walking_z, items = _structure_params(body, scene)
    try:
        result = route_structure.route_assessment(
            scene, **params, walking_z=walking_z, config_items=items, limits=body.get("contact_limits"),
            sim_config=_physics_config(body))
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    return {
        **_scene_envelope(scene, "OK"),
        "readiness": validation.require_metric_scene(scene),
        "hypothetical": scene.analysis_mode != "SYNTHETIC_BENCHMARK",
        "walking_surface_z_m": walking_z,
        **result,
        "engine": equilibrium.engine_info(),
        "assumptions": list(route_structure.ASSUMPTIONS) + list(equilibrium.ASSUMPTIONS),
        "limitations": list(route_structure.LIMITATIONS) + list(equilibrium.LIMITATIONS) + list(BASE_LIMITATIONS),
    }


@router.post("/removal/reassess-structural")
def removal_reassess_structural(body: dict = Body(...)):
    """Post-removal reassessment with route structure before and after the modelled removal. The existing
    /removal/reassess endpoint is unchanged."""
    from . import route_structure
    original = body.get("scene")
    scene = _load(original)
    _gate(scene, "physics")
    _gate(scene, "routing")
    _gate(scene, "equilibrium")
    _check_revision(scene, body)
    block_id = _block_id(scene, body)
    config = _physics_config(body)
    removal_result = removal.simulate_removal(scene, block_id, config)
    if removal_result["status"] != Status.OK.value:
        return {"status": removal_result["status"], "scene_revision": scene.revision, "removal": removal_result,
                "structural": None, "reason": removal_result.get("reason")}
    params, walking_z, items = _structure_params(body, scene)
    try:
        hyp_contract = reassessment.hypothetical_contract(original, removal_result)
        hyp_scene = scene_adapter.from_contract(hyp_contract)
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    limits_in = body.get("contact_limits")
    before = route_structure.route_assessment(scene, **params, walking_z=walking_z, config_items=items,
                                              limits=limits_in, sim_config=config)
    after = route_structure.route_assessment(hyp_scene, **params, walking_z=walking_z, config_items=items,
                                             limits=route_structure.filter_limits(limits_in, hyp_scene),
                                             sim_config=config)
    b_sum, a_sum = route_structure._struct_summary(before), route_structure._struct_summary(after)
    return {
        **_scene_envelope(scene, Status.OK.value),
        "readiness": validation.require_metric_scene(scene),
        "hypothetical": True,
        "removed_id": block_id,
        "hypothetical_scene_id": hyp_scene.scene_id,
        "removal_classification": removal_result.get("classification"),
        "removal": removal_result,
        "structural": {
            "before": {"geometric": before["geometric"], "structural": b_sum, "occupancy": before["occupancy"]},
            "after": {"geometric": after["geometric"], "structural": a_sum, "occupancy": after["occupancy"]},
            "change": {"weakest_evaluated_multiplier_before": b_sum.get("weakest_evaluated_multiplier_over_routes"),
                       "weakest_evaluated_multiplier_after": a_sum.get("weakest_evaluated_multiplier_over_routes"),
                       "route_status_before": [r["route_status"] for r in b_sum.get("routes", [])],
                       "route_status_after": [r["route_status"] for r in a_sum.get("routes", [])],
                       "after_reason": None if a_sum.get("weakest_evaluated_multiplier_over_routes") is not None else
                       "No evaluated segment after removal. See route_status_after: NOT_ASSESSED means every "
                       "sample lacked a modelled supporting surface, not that the route is safe or unsafe.",
                       "note": "Modelled values only. Changes are not a safety classification."},
        },
        "assumptions": list(route_structure.ASSUMPTIONS) + list(equilibrium.ASSUMPTIONS),
        "limitations": list(route_structure.LIMITATIONS) + list(BASE_LIMITATIONS),
    }


@router.post("/shoring-evaluation")
def shoring_evaluation_endpoint(body: dict = Body(...)):
    """Evaluates explicitly defined hypothetical support candidates. Never an installation plan."""
    from . import route_structure
    scene = _load(body.get("scene"))
    _gate(scene, "equilibrium")
    _check_revision(scene, body)
    params, walking_z, items = _structure_params(body, scene)
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates or len(candidates) > 10:
        _error(422, "INVALID_INPUT", "candidates must be a list of 1 to 10 explicit placements.")
    try:
        result = route_structure.shoring_evaluation(
            scene, params=params, candidates=candidates, limits=body.get("contact_limits"),
            sim_config=_physics_config(body), walking_z=walking_z, config_items=items)
    except ScientificError as exc:
        _error(422, exc.code, exc.message)
    return {
        **_scene_envelope(scene, "OK"),
        "readiness": validation.require_metric_scene(scene),
        "hypothetical": True,
        "walking_surface_z_m": walking_z,
        **result,
        "engine": equilibrium.engine_info(),
        "assumptions": list(route_structure.ASSUMPTIONS) + list(equilibrium.ASSUMPTIONS),
    }


@router.post("/acoustic/localize")
def acoustic_localize_endpoint(body: dict = Body(...)):
    """Survivor-source localization from local waveforms. SYNTHETIC and operator data are both accepted; the response
    states the decision, the rules, the uncertainty cloud and whether the candidate may be used as a route target.
    A candidate never confirms the presence of a person. Malformed request structure returns 422; invalid or
    insufficient evidence returns status NOT_COMPUTABLE with a reason code."""
    from .acoustic import localize as acoustic_loc
    if not isinstance(body, dict):
        _error(422, "INVALID_INPUT", "Request body must be a JSON object.")
    band = body.get("band_hz", [300.0, 4000.0])
    if not (isinstance(band, list) and len(band) == 2):
        _error(422, "INVALID_INPUT", "band_hz must be [low, high] in Hz.")
    scene = body.get("scene")
    if scene is not None and not isinstance(scene, dict):
        _error(422, "INVALID_INPUT", "scene must be a structural scene contract object when supplied.")
    result = acoustic_loc.localize(
        body.get("samples"), body.get("fs"), body.get("sensor_positions"), units=body.get("units"),
        frame=body.get("frame"), assumed_speed_m_s=body.get("assumed_speed_m_s"),
        bounds_min=body.get("bounds_min"), bounds_max=body.get("bounds_max"),
        band_hz=(band[0], band[1]), window_half_s=body.get("window_half_s"),
        clock_sigma_s=body.get("clock_sigma_s"))
    if scene is not None and body.get("expected_scene_id") not in (None, scene.get("scene_id")):
        _error(409, "SCENE_IDENTITY_MISMATCH", "expected_scene_id does not match the supplied scene.")
    return {"contract": "SUBSURFACE.acoustic_localization", "contract_version": "1.0",
            **result,
            "route_target_eligibility": acoustic_loc.route_target_eligibility(result, scene, body.get("frame")),
            "synthetic_or_operator_data": "as supplied by the client; no real-world detection performance is claimed"}


@router.post("/contacts")
def contacts(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    _gate(scene, "physics")
    _check_revision(scene, body)
    if not rapier.engine_status()["available"]:
        return {"status": Status.NOT_COMPUTABLE.value, "scene_revision": scene.revision,
                "reason": rapier.engine_status()["reason"]}
    missing = {o.id: o.missing_physical() for o in scene.objects.values() if o.missing_physical()}
    if missing:
        return {"status": Status.NOT_COMPUTABLE.value, "scene_revision": scene.revision,
                "reason": "Required physical inputs are missing; nothing was invented.", "missing_inputs": missing}
    try:
        sim = rapier.simulate(scene, remove_id=None, config=_physics_config(body))
    except ScientificError as exc:
        return {"status": Status.NOT_COMPUTABLE.value, "scene_revision": scene.revision,
                "reason": f"{exc.code}: {exc.message}"}
    graph = contact_graph.build(scene, sim)
    graph["status"] = Status.OK.value
    graph["initially_unstable"] = sim["initially_unstable"]
    graph["analysis_mode"] = scene.analysis_mode
    if body.get("dependents_of"):
        try:
            graph["dependents"] = contact_graph.dependents(graph, str(body["dependents_of"]))
        except ScientificError as exc:
            _error(422, exc.code, exc.message)
    return graph


@router.post("/keystones")
def keystone_sweep(body: dict = Body(...)):
    scene = _load(body.get("scene"))
    _gate(scene, "physics")
    _check_revision(scene, body)
    if not rapier.engine_status()["available"]:
        return {"status": Status.NOT_COMPUTABLE.value, "scene_revision": scene.revision,
                "reason": rapier.engine_status()["reason"]}
    max_objects = int(body.get("max_objects", keystones.MAX_SWEEP))
    if not 1 <= max_objects <= keystones.MAX_SWEEP:
        _error(422, "INVALID_INPUT", f"max_objects must be between 1 and {keystones.MAX_SWEEP}.")
    result = keystones.sweep(scene, _physics_config(body), max_objects=max_objects)
    result["status"] = Status.OK.value
    return result


@router.get("/benchmarks")
def benchmark_results():
    results = benchmarks.run_all()
    return {"label": "SYNTHETIC", "benchmarks": results,
            "summary": {"total": len(results),
                        "agreeing": sum(1 for r in results if r["agrees"] is True),
                        "not_computable": sum(1 for r in results if r["agrees"] is None)}}
