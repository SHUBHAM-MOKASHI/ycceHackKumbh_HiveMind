"""Route-based structural assessment in the rigid-block prototype.

A route sample is structurally evaluated only when it lies on exactly one explicitly modelled movable body whose
top face is at the stated walking-surface height and whose plan footprint contains the sample. Nothing is assumed
load-bearing by proximity. Samples that cannot be mapped, or whose LP is unbounded, stay NOT_COMPUTABLE with the
reason. Results are modelled multipliers. Nothing here classifies a route as safe.

Each sample is one equilibrium solve per configuration, against the same cached contact model (see
load_assessment.context_for). Samples are evenly spaced along each geometric route, up to SAMPLE_LIMIT.
"""

from __future__ import annotations

import math

import numpy as np

from . import equilibrium as eq
from .contracts import ScientificError, VoxelState
from .load_assessment import NotComputable, validate_mass_kg

SURFACE_TOL_M = 0.02
SAMPLE_LIMIT = 30
ROLES = ("rescuer", "equipment", "victim", "stretcher")

ASSUMPTIONS = (
    "A route sample is evaluated only where exactly one movable body has its top face at the walking-surface height "
    "and its plan footprint contains the sample. Proximity alone never makes a body load-bearing.",
    "Each configuration's loads are placed together at the sample point on the supporting surface. This is a "
    "modelling choice, not a distribution, and it is not guaranteed to be conservative.",
    "Footprints use axis-aligned bounds of each body. Rotated bodies are therefore approximated.",
    "Routes are geometric candidates. Structural values are modelled rigid-block multipliers at sampled positions only.",
    "Samples between the sampled positions are not evaluated. Segments are bounded by their two sampled end points.",
)
LIMITATIONS = (
    "A sampled multiplier is not a route safety classification and not a bearing capacity.",
    "Unevaluated and unsupported segments remain NOT_COMPUTABLE. They are never treated as passable or safe.",
    "Rigid-block model only. No reinforced-concrete, bending, punching-shear or fracture behaviour.",
    "No route is certified for rescue entry or return.",
)


def supporting_candidates(scene, x: float, y: float, walking_z: float) -> list[str]:
    """Movable bodies whose top face is at walking_z and whose plan footprint contains (x, y)."""
    hits = []
    for obj in scene.objects.values():
        if obj.fixed:
            continue
        lo, hi = obj.bounds()
        if abs(hi[2] - walking_z) > SURFACE_TOL_M:
            continue
        if lo[0] - 1e-9 <= x <= hi[0] + 1e-9 and lo[1] - 1e-9 <= y <= hi[1] + 1e-9:
            hits.append(obj.id)
    return sorted(hits)


def classify_sample(scene, x: float, y: float, walking_z: float) -> dict:
    hits = supporting_candidates(scene, x, y, walking_z)
    base = {"x_m": float(x), "y_m": float(y), "walking_z_m": float(walking_z)}
    if not hits:
        if abs(walking_z) <= SURFACE_TOL_M:
            reason = ("Walking surface is the fixed ground. No modelled movable structural member carries "
                      "this sample.")
        else:
            reason = "No explicitly modelled supporting surface at the walking height under this sample."
        return {**base, "status": "NOT_COMPUTABLE", "reason": reason, "support_id": None}
    if len(hits) > 1:
        return {**base, "status": "NOT_COMPUTABLE", "support_id": None,
                "reason": f"Ambiguous supporting surfaces {hits}. Not assumed load-bearing; not evaluated."}
    return {**base, "status": "SUPPORTED", "support_id": hits[0], "reason": None}


def parse_config_items(configurations: dict, label_order=("entry", "return")) -> dict[str, list[dict]]:
    """Validated, position-free load items for each configuration. Positions come from the route samples."""
    if not isinstance(configurations, dict) or not configurations:
        raise ScientificError("INVALID_INPUT", "configurations must name at least one load configuration.")
    out = {}
    for label in label_order:
        if label not in configurations:
            continue
        items = configurations[label]
        if not isinstance(items, list) or not items:
            raise ScientificError("INVALID_INPUT", f"{label}: a configuration needs a non-empty list of loads.")
        seen, clean = set(), []
        for it in items:
            if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not it["id"] or it["id"] in seen:
                raise ScientificError("INVALID_INPUT", f"{label}: each load needs a unique non-empty 'id'.")
            seen.add(it["id"])
            if it.get("role") not in ROLES:
                raise ScientificError("INVALID_INPUT", f"{label}/{it['id']}: role must be one of {', '.join(ROLES)}.")
            clean.append({"id": it["id"], "role": it["role"],
                          "mass_kg": validate_mass_kg(it.get("mass_kg"), f"{label}/{it['id']}")})
        out[label] = clean
    if not out:
        raise ScientificError("INVALID_INPUT", "configurations must include 'entry' and/or 'return'.")
    return out


def _solve_sample(ctx, support_id: str, point, items: list[dict]) -> dict:
    loads = [eq.Load(id=it["id"], body=support_id, point=np.asarray(point, dtype=float),
                     force=np.array([0.0, 0.0, -it["mass_kg"] * eq.GRAVITY_M_S2])) for it in items]
    sol = eq.solve(ctx["bodies"], ctx["contacts"], [], loads)
    total = float(sum(it["mass_kg"] for it in items) * eq.GRAVITY_M_S2)
    if sol.status == "OK":
        return {"status": "EVALUATED", "multiplier": sol.multiplier, "limiting_mode": sol.limiting_mode,
                "active_constraints": sol.active_constraints, "configuration_force_N": total,
                "reason": None}
    if sol.status == "INFEASIBLE":
        return {"status": "INFEASIBLE_AT_SAMPLE", "multiplier": None, "limiting_mode": None,
                "configuration_force_N": total, "reason": sol.message}
    return {"status": "NOT_COMPUTABLE", "multiplier": None, "limiting_mode": None,
            "configuration_force_N": total,
            "reason": ("No declared compressive strength bounds the multiplier at this sample; no value is reported."
                       if sol.status == "UNBOUNDED" else sol.message)}


def evaluate_sample(ctx, scene, x: float, y: float, walking_z: float, config_items: dict) -> dict:
    cls = classify_sample(scene, x, y, walking_z)
    if cls["status"] != "SUPPORTED":
        return {**cls, "configurations": {}}
    point = [x, y, walking_z]
    configs = {label: _solve_sample(ctx, cls["support_id"], point, items) for label, items in config_items.items()}
    statuses = {c["status"] for c in configs.values()}
    if statuses == {"EVALUATED"}:
        status = "EVALUATED"
    elif "INFEASIBLE_AT_SAMPLE" in statuses:
        status = "INFEASIBLE_AT_SAMPLE"
    else:
        status = "NOT_COMPUTABLE"
    reason = next((c["reason"] for c in configs.values() if c["status"] != "EVALUATED"), None)
    return {**cls, "status": status, "reason": reason, "configurations": configs}


def _sample_indices(n: int, limit: int) -> list[int]:
    if n <= limit:
        return list(range(n))
    idx = np.linspace(0, n - 1, limit).round().astype(int)
    return sorted(set(int(i) for i in idx))


def assess_route(ctx, scene, waypoints_m, walking_z: float, config_items: dict, sample_limit: int = SAMPLE_LIMIT) -> dict:
    """Evaluates sampled positions along one geometric route and segments between them."""
    n = len(waypoints_m)
    idx = _sample_indices(n, sample_limit)
    samples = [evaluate_sample(ctx, scene, waypoints_m[i][0], waypoints_m[i][1], walking_z, config_items)
               for i in idx]
    for s, i in zip(samples, idx):
        s["waypoint_index"] = i

    segments = []
    for k in range(len(samples) - 1):
        a, b = samples[k], samples[k + 1]
        seg = {"from_sample": k, "to_sample": k + 1,
               "from_waypoint": a["waypoint_index"], "to_waypoint": b["waypoint_index"]}
        if a["status"] == "EVALUATED" and b["status"] == "EVALUATED":
            per_label = {}
            for label in config_items:
                ma = a["configurations"][label]["multiplier"]
                mb = b["configurations"][label]["multiplier"]
                lo_sample = a if ma <= mb else b
                per_label[label] = {"min_multiplier": min(ma, mb),
                                    "limiting_sample_waypoint": lo_sample["waypoint_index"],
                                    "limiting_mode": lo_sample["configurations"][label]["limiting_mode"]}
            seg.update(status="EVALUATED", per_configuration=per_label)
        else:
            bad = [s for s in (a, b) if s["status"] != "EVALUATED"]
            seg.update(status=("INFEASIBLE_AT_SAMPLE" if any(s["status"] == "INFEASIBLE_AT_SAMPLE" for s in bad)
                               else "NOT_COMPUTABLE"),
                       per_configuration={},
                       reason="; ".join(f"sample at waypoint {s['waypoint_index']}: {s.get('reason')}" for s in bad))
        segments.append(seg)

    evaluated = [s for s in segments if s["status"] == "EVALUATED"]
    weakest = None
    for seg in evaluated:
        for label, info in seg["per_configuration"].items():
            if weakest is None or info["min_multiplier"] < weakest["multiplier"]:
                weakest = {"segment_index": seg["from_sample"], "configuration": label,
                           "multiplier": info["min_multiplier"], "limiting_waypoint": info["limiting_sample_waypoint"],
                           "limiting_mode": info["limiting_mode"]}
    n_eval = sum(1 for s in samples if s["status"] == "EVALUATED")
    if n_eval == 0:
        route_status = "NOT_ASSESSED"
    elif len(evaluated) == len(segments):
        route_status = "FULLY_EVALUATED"
    else:
        route_status = "PARTIALLY_EVALUATED"
    below_unity = sum(1 for s in samples if s["status"] == "EVALUATED"
                      for c in s["configurations"].values() if c["multiplier"] is not None and c["multiplier"] < 1.0)
    return {
        "route_status": route_status,
        "sampled_positions": len(samples),
        "waypoints_total": n,
        "samples": samples,
        "segments": segments,
        "segments_evaluated": len(evaluated),
        "segments_not_computable": len(segments) - len(evaluated),
        "weakest_evaluated_segment": weakest,
        "samples_below_unit_multiplier": below_unity,
        "note": "Structural values are modelled multipliers at sampled positions. No segment is classified as safe.",
    }


def assess_routes(ctx, scene, candidates: list[dict], walking_z: float, config_items: dict,
                  sample_limit: int = SAMPLE_LIMIT) -> dict:
    """Structural assessment of each geometric candidate, plus a side-by-side comparison. Ordering is not a
    recommendation."""
    per_route = []
    for cand in candidates:
        wps = cand["waypoints_m"]
        struct = assess_route(ctx, scene, wps, walking_z, config_items, sample_limit)
        per_route.append({"route_index": cand["route_index"], "geometric": {
            "length_m": cand["length_m"], "min_clearance_m": cand["min_clearance_m"],
            "classification": cand["classification"]}, "structural": struct})
    comparison = []
    for r in per_route:
        w = r["structural"]["weakest_evaluated_segment"]
        comparison.append({
            "route_index": r["route_index"],
            "length_m": r["geometric"]["length_m"],
            "min_clearance_m": r["geometric"]["min_clearance_m"],
            "route_status": r["structural"]["route_status"],
            "segments_evaluated": r["structural"]["segments_evaluated"],
            "segments_not_computable": r["structural"]["segments_not_computable"],
            "weakest_evaluated_multiplier": None if w is None else w["multiplier"],
            "weakest_configuration": None if w is None else w["configuration"],
        })
    return {"routes": per_route, "comparison": comparison,
            "comparison_note": "Side-by-side modelled values. This table does not rank routes as safe or recommend one."}


def route_assessment(scene, *, bounds_min, bounds_max, resolution, start, target, required_radius_m,
                     max_routes, walking_z, config_items, limits, sim_config, max_cells, max_expansions,
                     sample_limit=SAMPLE_LIMIT, default_state=VoxelState.UNKNOWN) -> dict:
    """Geometric routes (A*) plus their structural assessment. If the physics context is unavailable, the geometric
    result is still returned and the structural part is NOT_COMPUTABLE with the reason."""
    from .occupancy import build_occupancy, DEFAULT_MAX_CELLS  # local import keeps module load light
    from .route_planner import plan_routes
    from .load_assessment import context_for

    occ = build_occupancy(scene, bounds_min=bounds_min, bounds_max=bounds_max, resolution=resolution,
                          default_state=default_state, max_cells=max_cells or DEFAULT_MAX_CELLS)
    plan = plan_routes(occ, start, target, required_radius_m=required_radius_m, max_routes=max_routes,
                       max_expansions=max_expansions, scene_revision=scene.revision)
    result = {"geometric": {"status": plan["status"], "candidates": [
        {k: c[k] for k in ("route_index", "length_m", "min_clearance_m", "classification", "waypoints_m")}
        for c in plan.get("candidates", [])], "reason": plan.get("reason")},
        "occupancy": occ.counts()}
    if not plan.get("candidates"):
        result["structural"] = {"status": "NOT_ASSESSED", "reason": "No geometric route to assess."}
        return result
    try:
        ctx = context_for(scene, limits, sim_config)
    except NotComputable as exc:
        result["structural"] = {"status": "NOT_COMPUTABLE", "reason": exc.reason, "missing_inputs": exc.missing}
        return result
    routes = assess_routes(ctx, scene, plan["candidates"], walking_z, config_items, sample_limit)
    result["structural"] = {"status": "ASSESSED", "contact_cache_hit": ctx["cache_hit"], **routes}
    result["contacts"] = {"considered": len(ctx["contacts"]), "excluded": ctx["excluded"]}
    return result


# ---- hypothetical shoring -----------------------------------------------------------------

SUPPORT_TOL_M = 0.02
SHORING_LIMITATIONS = (
    "Hypothetical shoring is an evaluation of explicitly defined candidate placements. It is NOT an installation design, "
    "a recommendation, or an approved real-world shoring plan.",
    "Support capacity is used only where the operator declares it. No support rating or material property is assumed.",
    "Support geometry is checked for contact with a stated member, for collisions and for route obstruction. "
    "Nothing else about the support (base, fixings, ground bearing) is modelled.",
)


def _rect_distance(px, py, lo, hi) -> float:
    dx = max(lo[0] - px, 0.0, px - hi[0])
    dy = max(lo[1] - py, 0.0, py - hi[1])
    return math.hypot(dx, dy)


def validate_support(scene, cand: dict, baseline_waypoints, required_radius_m: float, bounds_min, bounds_max) -> dict:
    """Geometric admissibility of one candidate. Returns {accepted, reason, code}."""
    def refuse(code, reason):
        return {"accepted": False, "code": code, "reason": reason}
    try:
        cid = cand["id"]
        x, y = float(cand["x_m"]), float(cand["y_m"])
        w, d, top = float(cand["width_m"]), float(cand["depth_m"]), float(cand["top_z_m"])
        friction = float(cand["friction"])
    except (KeyError, TypeError, ValueError):
        return refuse("INVALID_INPUT", "Each candidate needs id, x_m, y_m, width_m, depth_m, top_z_m and friction.")
    if not isinstance(cid, str) or not cid or cid in scene.objects:
        return refuse("INVALID_INPUT", f"Candidate id {cid!r} must be unique and not already in the scene.")
    if not all(math.isfinite(v) for v in (x, y, w, d, top, friction)) or min(w, d, top) <= 0 or not 0 <= friction <= 2:
        return refuse("INVALID_INPUT", "Dimensions must be positive finite numbers and friction in [0, 2].")
    member_id = cand.get("member_id")
    if member_id not in scene.objects or scene.objects[member_id].fixed:
        return refuse("NO_CONTACT_WITH_MEMBER", "member_id must name a movable object in the scene.")
    lo_s = np.array([x - w / 2, y - d / 2, 0.0])
    hi_s = np.array([x + w / 2, y + d / 2, top])
    bmin, bmax = np.asarray(bounds_min, float), np.asarray(bounds_max, float)
    if np.any(lo_s[:2] < bmin[:2]) or np.any(hi_s[:2] > bmax[:2]):
        return refuse("OUTSIDE_BOUNDS", "Candidate footprint lies outside the reconstruction bounds.")
    member_lo, member_hi = scene.objects[member_id].bounds()
    if abs(member_lo[2] - top) > SUPPORT_TOL_M:
        return refuse("NO_CONTACT_WITH_MEMBER",
                      f"Support top {top} m does not meet the underside of {member_id} ({member_lo[2]:.3f} m).")
    ov = np.minimum(hi_s[:2], member_hi[:2]) - np.maximum(lo_s[:2], member_lo[:2])
    if np.any(ov <= 0):
        return refuse("NO_CONTACT_WITH_MEMBER", f"Support footprint does not overlap {member_id} in plan.")
    for oid, obj in scene.objects.items():
        if oid == member_id:
            continue
        olo, ohi = obj.bounds()
        inter = np.minimum(hi_s, ohi) - np.maximum(lo_s, olo)
        if np.all(inter > 1e-9):
            return refuse("COLLISION", f"Candidate intersects existing object {oid}.")
    if baseline_waypoints:
        for wp in baseline_waypoints:
            if lo_s[2] - required_radius_m <= wp[2] <= hi_s[2] + required_radius_m and \
                    _rect_distance(wp[0], wp[1], lo_s, hi_s) <= required_radius_m:
                return refuse("OBSTRUCTS_BASELINE_ROUTE",
                              "Candidate lies within the required clearance of the baseline route at its height.")
    return {"accepted": True, "code": "ACCEPTED_FOR_EVALUATION",
            "reason": "Geometric checks passed. This is a hypothetical evaluation only."}


def add_support(scene, cand: dict):
    """Returns a NEW scientific scene (revision + 1) with the candidate inserted as a fixed proposed support."""
    from .scene_adapter import from_contract
    from ..scene_editor import StructuralObject
    x, y = float(cand["x_m"]), float(cand["y_m"])
    w, d, top = float(cand["width_m"]), float(cand["depth_m"]), float(cand["top_z_m"])
    obj = StructuralObject(
        id=cand["id"], type="proposed_support", position=[x, y, top / 2.0], rotation=[0.0, 0.0, 0.0, 1.0],
        dimensions=[w, d, top],
        # Provenance must be one the scene's analysis mode accepts (validation.PROVENANCE_OK_FOR_MODE).
        provenance=("SYNTHETIC_BENCHMARK" if scene.analysis_mode == "SYNTHETIC_BENCHMARK" else "OPERATOR_DEFINED"),
        verification_status="UNVERIFIED",
        material=None, density_kg_m3=None, mass_kg=None, friction=float(cand["friction"]), fixed=True,
        support_conditions=["ground"], source_images=[],
        notes="HYPOTHETICAL SHORING candidate. Not an installation design.")
    new_src = scene.source.add(obj)
    return from_contract(new_src.to_contract())


def filter_limits(limits, scene) -> list:
    """Keeps only declared limits whose objects exist in this scene (limits of removed objects are dropped)."""
    if not limits:
        return []
    keep = []
    for item in limits:
        objs = item.get("objects", []) if isinstance(item, dict) else []
        if all(o == "ground" or o in scene.objects for o in objs):
            keep.append(item)
    return keep


def support_capacity_status(cand: dict) -> dict:
    if cand.get("capacity_N") is None:
        return {"declared": False, "status": "NOT_DECLARED",
                "reason": "No support capacity declared. The support adds geometry only; no capacity bound is assumed."}
    cap = float(cand["capacity_N"])
    if not (math.isfinite(cap) and cap > 0):
        raise ScientificError("INVALID_INPUT", "capacity_N must be a positive finite number when declared.")
    return {"declared": True, "status": "DECLARED_OPERATOR_VALUE", "capacity_N": cap,
            "reason": "Operator-declared capacity used as a contact limit. Not verified."}


def shoring_evaluation(scene, *, params: dict, candidates: list[dict], limits, sim_config,
                       walking_z: float, config_items: dict, sample_limit: int = SAMPLE_LIMIT) -> dict:
    """Baseline route assessment, then each explicitly defined candidate: geometric admissibility, then (if admissible)
    recomputed equilibrium, occupancy, clearance, candidate routes and structural assessment on the hypothetical scene."""
    base = route_assessment(scene, **params, walking_z=walking_z, config_items=config_items,
                            limits=limits, sim_config=sim_config, sample_limit=sample_limit)
    baseline_wps = []
    if base["geometric"]["candidates"]:
        baseline_wps = base["geometric"]["candidates"][0]["waypoints_m"]
    out = []
    for cand in candidates:
        verdict = validate_support(scene, cand, baseline_wps, params["required_radius_m"],
                                   params["bounds_min"], params["bounds_max"]) if cand.get("id") else \
            {"accepted": False, "code": "INVALID_INPUT", "reason": "Candidate has no id."}
        entry = {"candidate_id": cand.get("id"), "validation": verdict}
        if not verdict["accepted"]:
            out.append(entry)
            continue
        try:
            cap = support_capacity_status(cand)
            cap_limits = list(filter_limits(limits, scene)) + (
                [{"objects": [cand["id"], cand["member_id"]], "max_normal_N": cap["capacity_N"]}]
                if cap["declared"] else [])
            hyp = add_support(scene, cand)
            after = route_assessment(hyp, **params, walking_z=walking_z, config_items=config_items,
                                     limits=cap_limits, sim_config=sim_config, sample_limit=sample_limit)
        except ScientificError as exc:
            out.append({**entry, "validation": {"accepted": False, "code": exc.code, "reason": exc.message}})
            continue
        entry.update(
            support_capacity=cap,
            hypothetical_scene_revision=hyp.revision,
            # The hypothetical scene, so the client can re-run /equilibrium and /route-structure on it.
            # Its support limit key is "<candidate id>|<member id>" and must be passed in contact_limits.
            hypothetical_scene=hyp.source.to_contract(),
            support_limit_key=("|".join(sorted([cand["id"], cand["member_id"]]))
                               if cap["declared"] else None),
            occupancy_before=base["occupancy"],
            occupancy_after=after["occupancy"],
            geometric_before=_geo_summary(base),
            geometric_after=_geo_summary(after),
            structural_before=_struct_summary(base),
            # An undeclared support is treated as unbounded by the solver, so no post-shoring multiplier is reported.
            structural_after=(_struct_summary(after) if cap["declared"] else
                              {"status": "WITHHELD",
                               "reason": "Support capacity not declared. No post-shoring multiplier is reported."}),
            # Undeclared capacity is treated as unbounded by the solver, so its change is not a meaningful result
            # and is withheld from ranking.
            modelled_change_in_weakest_multiplier=_delta(base, after) if cap["declared"] else None,
            unbounded_support_gain_withheld=(not cap["declared"]) and _delta(base, after) is not None,
            note="Hypothetical. Not an installation recommendation.",
        )
        out.append(entry)
    ranked = sorted([e for e in out if e.get("modelled_change_in_weakest_multiplier") is not None],
                    key=lambda e: -e["modelled_change_in_weakest_multiplier"])
    return {"baseline": {"geometric": _geo_summary(base), "structural": _struct_summary(base),
                         "occupancy": base["occupancy"]},
            "candidates": out,
            "ranking_by_modelled_change": [e["candidate_id"] for e in ranked],
            "ranking_note": "Ordering by the modelled change in the weakest evaluated multiplier only. Not a safety "
                            "ranking and not a recommendation.",
            "limitations": list(SHORING_LIMITATIONS)}


def _geo_summary(res) -> dict:
    return {"status": res["geometric"]["status"],
            "routes": [{"route_index": c["route_index"], "length_m": c["length_m"],
                        "min_clearance_m": c["min_clearance_m"]} for c in res["geometric"]["candidates"]]}


def _struct_summary(res) -> dict:
    st = res.get("structural", {})
    if st.get("status") != "ASSESSED":
        return {"status": st.get("status"), "reason": st.get("reason")}
    weakest = [r["structural"]["weakest_evaluated_segment"] for r in st["routes"]
               if r["structural"]["weakest_evaluated_segment"]]
    best = min(weakest, key=lambda w: w["multiplier"]) if weakest else None
    return {"status": "ASSESSED",
            "routes": [{"route_index": r["route_index"], "route_status": r["structural"]["route_status"],
                        "segments_evaluated": r["structural"]["segments_evaluated"],
                        "segments_not_computable": r["structural"]["segments_not_computable"],
                        "weakest_evaluated_multiplier": (r["structural"]["weakest_evaluated_segment"] or {}).get("multiplier")}
                       for r in st["routes"]],
            "weakest_evaluated_multiplier_over_routes": None if best is None else best["multiplier"]}


def _delta(base, after):
    b = _struct_summary(base).get("weakest_evaluated_multiplier_over_routes")
    a = _struct_summary(after).get("weakest_evaluated_multiplier_over_routes")
    if b is None or a is None:
        return None
    return a - b
