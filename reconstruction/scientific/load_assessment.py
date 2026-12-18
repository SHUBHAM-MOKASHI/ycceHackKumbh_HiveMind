"""Adapts a validated scene and Rapier's settled contacts into the rigid-block equilibrium engine, and evaluates
rescue load configurations (entry and return).

Contacts come from the settled Rapier state. A geometric contact is only a candidate support: the LP decides
how much load it carries. A contact is excluded, with its reason recorded, when its normal or point cannot be
resolved. Nothing is invented to fill a gap.

Rescue load mass to force mirrors the existing frontend calculator (ui/src/structural.js
validateRescuerMassKg): positive finite mass, force = mass * 9.81 N. The frontend's 200 kg default is NOT used.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
from collections import OrderedDict
from pathlib import Path

import numpy as np

from . import equilibrium as eq
from .contracts import ScientificError
from .geometry import quat_to_matrix
from .rapier import provider as rapier

# Mirrors the Rapier worker's documented GROUND_FRICTION. A test reads worker.mjs to keep the two equal.
GROUND_FRICTION = 0.6
WORKER_PATH = Path(__file__).resolve().parent / "rapier" / "worker.mjs"
POSITION_TOL_M = 1e-3
NORMAL_ORIENTATION_MIN_COS = 0.2
ROLES = ("rescuer", "equipment", "victim", "stretcher")

ASSUMPTIONS_EXTRA = (
    "Each configuration's loads are applied together and scaled by one multiplier. Loads are not distributed or "
    "assumed to act on every structural object at once.",
    "Load positions must be stated explicitly and lie inside the named body. No default position or distribution is invented.",
    "Contact pairs come from the settled Rapier state. Contact points are the plan-view centre of the overlapping faces "
    "in the scene geometry. Rapier's settled positions are NOT used for equilibrium: they carry sub-millimetre settling "
    "offsets that make a rigid equilibrium inconsistent. Rapier's normal forces are reported only as a cross-check.",
    "Only horizontal face-to-face contacts are modelled. Side contacts and contacts with non-horizontal faces are excluded and listed.",
)


def validate_mass_kg(mass_kg, label: str) -> float:
    """Mirrors validateRescuerMassKg in ui/src/structural.js: positive finite numbers only."""
    if isinstance(mass_kg, bool) or not isinstance(mass_kg, (int, float)) or not math.isfinite(mass_kg) or mass_kg <= 0:
        raise ScientificError("INVALID_LOAD", f"{label}: mass_kg must be a positive finite number.")
    return float(mass_kg)


def build_bodies(scene) -> dict[str, eq.Body]:
    bodies = {}
    for obj in scene.objects.values():
        mass = obj.mass() if not obj.fixed else None
        bodies[obj.id] = eq.Body(obj.id, mass, np.asarray(obj.center, dtype=float), movable=not obj.fixed)
    return bodies


def parse_contact_limits(scene, items) -> dict[str, float]:
    """Declared compressive limits, keyed by the sorted pair of object ids (ground is 'ground')."""
    limits: dict[str, float] = {}
    if items in (None, []):
        return limits
    if not isinstance(items, list):
        raise ScientificError("INVALID_INPUT", "contact_limits must be a list.")
    known = set(scene.objects) | {eq.GROUND_ID}
    for item in items:
        objs = item.get("objects") if isinstance(item, dict) else None
        value = item.get("max_normal_N") if isinstance(item, dict) else None
        if not isinstance(objs, list) or len(objs) != 2 or not all(isinstance(o, str) for o in objs):
            raise ScientificError("INVALID_INPUT", "Each contact limit needs 'objects': [id, id].")
        if any(o not in known for o in objs):
            raise ScientificError("INVALID_INPUT", f"Contact limit references an unknown object: {objs}.")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ScientificError("INVALID_INPUT", f"Contact limit {objs}: max_normal_N must be a positive number.")
        limits["|".join(sorted(objs))] = float(value)
    return limits


INTERFACE_TOL_M = 0.02


def _stacked_points(scene, lower_id: str, upper_id: str):
    """Points for a horizontal face-to-face contact: the four corners of the plan-view overlap of the two faces.
    Returns (points, None) or (None, reason). Corners let normal forces resist moments within the footprint.
    The scene geometry is exact; Rapier's settled positions are not used because their sub-millimetre settling
    offsets make the rigid equilibrium inconsistent."""
    lo_lower, hi_lower = scene.objects[lower_id].bounds()
    lo_upper, _ = scene.objects[upper_id].bounds()
    z_face = hi_lower[2]
    if abs(lo_upper[2] - z_face) > INTERFACE_TOL_M:
        return None, "faces are not horizontal and in contact in the scene geometry; side contacts are not modelled"
    ov_lo = np.maximum(lo_lower[:2], lo_upper[:2])
    ov_hi = np.minimum(hi_lower[:2], scene.objects[upper_id].bounds()[1][:2])
    if np.any(ov_hi - ov_lo <= 0):
        return None, "no plan-view footprint overlap in the scene geometry"
    return _rectangle_corners(ov_lo, ov_hi, z_face), None


def _rectangle_corners(lo2, hi2, z):
    return [np.array([x, y, z]) for x in (lo2[0], hi2[0]) for y in (lo2[1], hi2[1])]


def _ground_points(scene, body_id: str):
    lo, hi = scene.objects[body_id].bounds()
    if abs(lo[2]) > INTERFACE_TOL_M:
        return None, "body bottom is not on the ground in the scene geometry"
    return _rectangle_corners(lo[:2], hi[:2], 0.0), None


def contacts_from_rapier(scene, sim: dict, limits: dict[str, float]):
    """Returns (contacts, excluded, cross_check). Rapier supplies the contact PAIRS and its settled normal forces
    (cross-check only). Each contact's point and normal come from the scene geometry. A pair that cannot be
    represented as a horizontal face contact is excluded, with its reason recorded."""
    contacts: list[eq.Contact] = []
    excluded: list[dict] = []
    cross_check: list[dict] = []
    for c in sim.get("initial_contacts", []):
        objs = list(c.get("objects", []))
        pair = "|".join(sorted(objs))
        normal_force = c.get("normal_force_N")
        if "ground" in objs:
            other = next((o for o in objs if o != "ground"), None)
            if other is None or other not in scene.objects:
                excluded.append({"pair": pair, "reason": "unrecognised ground contact"})
                continue
            body = scene.objects[other]
            if body.fixed:
                excluded.append({"pair": pair, "reason": "fixed-to-fixed contact; no movable body"})
                continue
            points, why = _ground_points(scene, other)
            if points is None:
                excluded.append({"pair": pair, "reason": why})
                continue
            upper, lower = other, eq.GROUND_ID
            friction_values = [body.friction, GROUND_FRICTION]
            normal = np.array([0.0, 0.0, 1.0])
        else:
            lo, up = c.get("lower_body"), c.get("upper_body")
            if lo is None or up is None or lo not in scene.objects or up not in scene.objects:
                excluded.append({"pair": pair, "reason": "lower/upper body not resolved; orientation unknown"})
                continue
            if scene.objects[lo].fixed and scene.objects[up].fixed:
                excluded.append({"pair": pair, "reason": "fixed-to-fixed contact; no movable body"})
                continue
            points, why = _stacked_points(scene, lo, up)
            if points is None:
                excluded.append({"pair": pair, "reason": why})
                continue
            upper, lower = up, lo
            normal = np.array([0.0, 0.0, 1.0])
            friction_values = [scene.objects[lo].friction, scene.objects[up].friction]
        if any(v is None for v in friction_values):
            raise ScientificError("MISSING_FRICTION", f"Contact {pair}: friction is not declared for a body in contact.")
        mu = min(friction_values)
        for i, point in enumerate(points):
            contacts.append(eq.Contact(id=f"{pair}#{i}", upper=upper, lower=lower, point=point, normal=normal,
                                       mu=float(mu), f_max=limits.get(pair), group=pair))
        cross_check.append({"pair": pair, "geometric_points_m": [p.tolist() for p in points],
                            "rapier_point_m": c.get("position_m"), "rapier_normal_force_N": normal_force,
                            "rapier_load_transferring": c.get("load_transferring")})
    return contacts, excluded, cross_check


def parse_loads(scene, items, label: str) -> list[eq.Load]:
    """Explicit loads for one configuration. Each needs a body, a position inside that body and a mass."""
    if not isinstance(items, list) or not items:
        raise ScientificError("INVALID_INPUT", f"{label}: a configuration needs a non-empty list of loads.")
    seen = set()
    loads = []
    for item in items:
        if not isinstance(item, dict):
            raise ScientificError("INVALID_INPUT", f"{label}: each load must be an object.")
        lid = item.get("id")
        if not isinstance(lid, str) or not lid or lid in seen:
            raise ScientificError("INVALID_INPUT", f"{label}: each load needs a unique non-empty 'id'.")
        seen.add(lid)
        role = item.get("role")
        if role not in ROLES:
            raise ScientificError("INVALID_INPUT", f"{label}/{lid}: role must be one of {', '.join(ROLES)}.")
        block = item.get("block_id")
        if block not in scene.objects:
            raise ScientificError("INVALID_LOAD", f"{label}/{lid}: block_id {block!r} is not in the scene.")
        obj = scene.objects[block]
        if obj.fixed:
            raise ScientificError("INVALID_LOAD", f"{label}/{lid}: loads must act on a movable body.")
        pos = item.get("position_m")
        if not isinstance(pos, list) or len(pos) != 3 or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in pos):
            raise ScientificError("INVALID_LOAD", f"{label}/{lid}: position_m must be three finite numbers.")
        point = np.asarray(pos, dtype=float)
        local = (point - obj.center) @ quat_to_matrix(obj.quat)  # express the point in the body's own frame
        half = np.asarray(obj.dims, dtype=float) / 2.0
        if not np.all(np.abs(local) <= half + POSITION_TOL_M):
            raise ScientificError("INVALID_LOAD_POSITION",
                                  f"{label}/{lid}: position {pos} is outside body {block}.")
        mass = validate_mass_kg(item.get("mass_kg"), f"{label}/{lid}")
        force = np.array([0.0, 0.0, -mass * eq.GRAVITY_M_S2])
        loads.append(eq.Load(id=lid, body=block, point=point, force=force))
    return loads


def describe_loads(loads: list[eq.Load], items: list[dict]) -> list[dict]:
    by_id = {i["id"]: i for i in items}
    out = []
    for ld in loads:
        item = by_id[ld.id]
        out.append({"id": ld.id, "role": item["role"], "block_id": ld.body, "position_m": ld.point.tolist(),
                    "mass_kg": float(item["mass_kg"]), "force_N": float(-ld.force[2])})
    return out


def evaluate(scene, bodies, contacts, excluded, load_items, label, baseline) -> dict:
    loads = parse_loads(scene, load_items, label)
    sol = eq.solve(bodies, contacts, [], loads)
    total_force = float(sum(np.linalg.norm(ld.force) for ld in loads))
    declared = [c for c in contacts if c.f_max is not None]
    bearing = {
        "compressive_strength_declared": bool(declared),
        "status": "DECLARED_CONTACT_LIMITS_APPLIED" if declared else "NOT_COMPUTABLE",
        "reason": ("Multiplier is bounded by the declared contact compressive limits. This is a modelled limit, "
                   "not a material or slab bearing capacity." if declared else
                   "No compressive strength was declared for any contact. No bearing capacity is reported."),
        "slab_bearing_capacity": "NOT_COMPUTABLE: rigid-block model; no reinforced-concrete bending, shear, punching or fracture result.",
    }
    missing = []
    if not declared:
        missing.append("Contact compressive strength for each support (no bearing capacity reported).")
    if excluded:
        missing.append(f"{len(excluded)} geometric contact(s) excluded because they could not be modelled.")
    missing += ["Reinforcement and material properties of concrete members.",
                "Support details beyond the modelled geometry (bearing area, grouting, fixings)."]
    return {
        "status": sol.status,
        "configuration": label,
        "configuration_loads": describe_loads(loads, load_items),
        "configuration_force_N": total_force,
        "multiplier": sol.multiplier,
        "limiting_configuration_force_N": (sol.multiplier * total_force) if sol.status == "OK" else None,
        "self_weight_feasible": sol.self_weight_feasible,
        "limiting_mode": sol.limiting_mode,
        "active_constraints": sol.active_constraints,
        "contact_reactions": sol.contact_forces,
        "residuals": {"force_N": sol.residual_force_N, "moment_Nm": sol.residual_moment_Nm,
                      "valid": sol.residual_valid, "tolerance_relative": eq.RESIDUAL_TOL_REL},
        "solver": {"status_code": sol.solver_status_code, "message": sol.solver_message,
                   "compute_ms": sol.compute_ms},
        "reason": sol.message,
        "bearing_capacity": bearing,
        "rapier_baseline": baseline,
        "missing_evidence": missing,
    }


def baseline_from(scene, sim) -> dict:
    ground = [c["normal_force_N"] for c in sim.get("initial_contacts", []) if "ground" in c.get("objects", [])]
    total = sum(o.mass() or 0.0 for o in scene.objects.values() if not o.fixed) * eq.GRAVITY_M_S2
    return {"ground_normal_sum_N": float(sum(ground)), "movable_self_weight_N": float(total),
            "source": "Rapier settled state, initial_contacts"}


_CONTEXT_CACHE: "OrderedDict[str, dict]" = OrderedDict()
_CONTEXT_CACHE_MAX = 8


def _context_key(scene, limits: dict, sim_config) -> str:
    """Identifies a validated scene revision and every input that changes its contact model."""
    objs = sorted(
        [o.id, [round(float(v), 9) for v in o.center], [round(float(v), 9) for v in o.dims],
         [round(float(v), 9) for v in o.quat], bool(o.fixed), o.mass(), o.friction]
        for o in scene.objects.values())
    payload = {"id": scene.scene_id, "rev": scene.revision, "objs": objs,
               "limits": sorted(limits.items()), "physics": dataclasses.asdict(sim_config)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def context_for(scene, limits_in, sim_config) -> dict:
    """Rapier contact extraction and rigid-block model for one validated scene revision. Cached, so every route
    sample, configuration and candidate evaluated against the same revision shares one settling run."""
    if not rapier.engine_status()["available"]:
        raise NotComputable(rapier.engine_status()["reason"])
    limits = parse_contact_limits(scene, limits_in)
    missing = {o.id: o.missing_physical() for o in scene.objects.values() if o.missing_physical()}
    if missing:
        raise NotComputable("Required physical inputs are missing; nothing was invented.", missing)
    key = _context_key(scene, limits, sim_config)
    if key in _CONTEXT_CACHE:
        _CONTEXT_CACHE.move_to_end(key)
        return {**_CONTEXT_CACHE[key], "cache_hit": True}
    try:
        sim = rapier.simulate(scene, remove_id=None, config=sim_config)
    except ScientificError as exc:
        # A failed physics run is a missing result, not a bad request.
        raise NotComputable(f"{exc.code}: {exc.message}") from exc
    contacts, excluded, cross_check = contacts_from_rapier(scene, sim, limits)
    ctx = {"key": key, "bodies": build_bodies(scene), "contacts": contacts, "excluded": excluded,
           "cross_check": cross_check, "baseline": baseline_from(scene, sim), "limits": limits,
           "scene_id": scene.scene_id, "scene_revision": scene.revision}
    _CONTEXT_CACHE[key] = ctx
    while len(_CONTEXT_CACHE) > _CONTEXT_CACHE_MAX:
        _CONTEXT_CACHE.popitem(last=False)
    return {**ctx, "cache_hit": False}


def run(scene, configurations: dict[str, list[dict]], limits_in, sim_config) -> dict:
    """Evaluates each named configuration against the same settled contact model. Entry and return are
    independent evaluations. Raises ScientificError for refused inputs and NotComputable for missing results."""
    ctx = context_for(scene, limits_in, sim_config)
    results = {}
    for label, items in configurations.items():
        results[label] = evaluate(scene, ctx["bodies"], ctx["contacts"], ctx["excluded"], items, label,
                                  ctx["baseline"])
    return {"results": results, "contacts": {"considered": len(ctx["contacts"]), "excluded": ctx["excluded"],
                                             "rapier_cross_check": ctx["cross_check"]},
            "engine": eq.engine_info(), "cache_hit": ctx["cache_hit"]}


class NotComputable(Exception):
    def __init__(self, reason, missing=None):
        super().__init__(reason)
        self.reason = reason
        self.missing = missing or {}


def worker_ground_friction() -> float | None:
    """Reads the Rapier worker's documented GROUND_FRICTION so the mirrored constant can be checked."""
    text = WORKER_PATH.read_text(encoding="utf-8")
    m = re.search(r"export const GROUND_FRICTION\s*=\s*([0-9.]+)", text)
    return float(m.group(1)) if m else None
