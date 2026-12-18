"""Hypothetical block removal: gated, physics-based, with explicit classifications.

Classifications never say "safe". The vocabulary is:
- POTENTIALLY_CRITICAL: modelled movement of another object above the 5 cm benchmark.
- LOWER_MODELED_REMOVAL_IMPACT: no modelled movement above the benchmark. This is NOT a safety claim.
- INITIALLY_UNSTABLE: the modelled initial state moved during settling; removal results are not trusted.
- INSUFFICIENT_EVIDENCE: the removed block has no modelled supporting contact, so its role is unknown.
- NOT_COMPUTABLE: a gate, input or engine is missing.
"""

from __future__ import annotations

from . import physics, validation
from .rapier import provider as rapier
from .analysis_modes import Mode, capabilities
from .contracts import BASE_LIMITATIONS, DISPLACEMENT_THRESHOLD_M, RemovalClass, ScientificError, Status
from .scene_adapter import ScientificScene


def simulate_removal(scene: ScientificScene, block_id: str, config: physics.PhysicsConfig | None = None) -> dict:
    config = config or physics.PhysicsConfig()
    base = {
        "removed_id": block_id,
        "scene_revision": scene.revision,
        "analysis_mode": scene.analysis_mode,
        "displacement_threshold_m": DISPLACEMENT_THRESHOLD_M,
        "limitations": list(BASE_LIMITATIONS) + [
            "Rigid-body model with the documented friction, mass and contact assumptions.",
            "Displacement is measured in metres only for metric scenes.",
        ],
    }
    if "physics" not in capabilities(scene.analysis_mode):
        return {**base, "status": Status.NOT_COMPUTABLE.value, "classification": RemovalClass.NOT_COMPUTABLE.value,
                "reason": f"Physics is not available in {scene.analysis_mode}. Use an operator metric hypothesis "
                          "or a synthetic benchmark."}
    if block_id not in scene.objects:
        return {**base, "status": Status.INVALID_INPUT.value, "classification": RemovalClass.NOT_COMPUTABLE.value,
                "reason": f"No object with id {block_id!r} in the scene."}
    try:
        readiness = validation.require_metric_scene(scene)
    except ScientificError as exc:
        return {**base, "status": Status.NOT_COMPUTABLE.value, "classification": RemovalClass.NOT_COMPUTABLE.value,
                "reason": f"{exc.code}: {exc.message}"}
    base["readiness"] = readiness

    missing = {oid: obj.missing_physical() for oid, obj in scene.objects.items() if obj.missing_physical()}
    if missing:
        return {**base, "status": Status.NOT_COMPUTABLE.value, "classification": RemovalClass.NOT_COMPUTABLE.value,
                "reason": "Required physical inputs are missing; nothing was invented.",
                "missing_inputs": missing}

    # Rapier3D is the primary engine. PyBullet is an optional adapter and is used only if Rapier is unavailable.
    engine = rapier.engine_status()
    if engine["available"]:
        try:
            raw = rapier.simulate(scene, remove_id=block_id, config=config)
        except ScientificError as exc:
            return {**base, "status": Status.NOT_COMPUTABLE.value, "classification": RemovalClass.NOT_COMPUTABLE.value,
                    "reason": f"{exc.code}: {exc.message}", "engine": engine}
    else:
        return {**base, "status": Status.NOT_COMPUTABLE.value, "classification": RemovalClass.NOT_COMPUTABLE.value,
                "reason": f"Rapier3D engine unavailable: {engine['reason']}", "engine": engine}
    displacement = raw["displacement_m"]
    rotation = raw["rotation_rad"]
    max_disp = max(displacement.values()) if displacement else 0.0
    affected = sorted(oid for oid, d in displacement.items() if d > 1e-4)
    init_pairs = {tuple(sorted(c["objects"])) for c in raw["initial_contacts"]}
    final_pairs = {tuple(sorted(c["objects"])) for c in raw["final_contacts"]}
    changed = sorted(
        {"-".join(p) for p in init_pairs ^ final_pairs}
    )
    block_supports = [p for p in init_pairs if block_id in p]

    if raw["initially_unstable"]:
        klass = RemovalClass.INITIALLY_UNSTABLE
    elif not block_supports:
        klass = RemovalClass.INSUFFICIENT_EVIDENCE
    elif max_disp > DISPLACEMENT_THRESHOLD_M:
        klass = RemovalClass.POTENTIALLY_CRITICAL
    else:
        klass = RemovalClass.LOWER_MODELED_REMOVAL_IMPACT

    return {
        **base,
        "status": Status.OK.value,
        "classification": klass.value,
        "evidence_level": _evidence_level(scene),
        "max_displacement_m": max_disp if scene.units == "m" else None,
        "max_displacement_cm": max_disp * 100.0 if scene.units == "m" else None,
        "per_object_displacement_m": displacement,
        "per_object_rotation_rad": rotation,
        "affected_object_ids": affected,
        "initial_contacts": raw["initial_contacts"],
        "initial_positions": raw["initial_positions"],
        "changed_contact_pairs": changed,
        "block_modelled_supports": ["-".join(p) for p in block_supports],
        "initial_settle_max_m": raw["initial_settle_max_m"],
        "simulation_duration_ms": raw["simulation_duration_ms"],
        "frames": raw["frames"],
        "baseline_frames": raw["baseline_frames"],
        "engine": raw["engine"],
        "engine_version": raw["engine_version"],
        "timestep_s": raw["timestep_s"],
        "solver_iterations": raw["solver_iterations"],
        "gravity_z_m_s2": raw["gravity_z_m_s2"],
        "ground_friction": raw["ground_friction"],
        "initial_settle_max_rad": raw["initial_settle_max_rad"],
        "initially_unstable": raw["initially_unstable"],
        "final_contacts": raw["final_contacts"],
        "final_poses": raw.get("final_poses"),
        "end_state_motion_m": raw.get("end_state_motion_m"),
        "end_state_at_rest": (raw.get("end_state_motion_m") or 1.0) < 1e-3,
        "per_object_displacement_threshold_m": DISPLACEMENT_THRESHOLD_M,
        "reason": "Modelled consequence only. Not a certification that the block can or cannot be removed.",
    }


def _evidence_level(scene: ScientificScene) -> str:
    if scene.analysis_mode == Mode.SYNTHETIC_BENCHMARK.value:
        return "SYNTHETIC_BENCHMARK"
    if scene.analysis_mode == Mode.VERIFIED_MEASURED_SCENE.value:
        return "VERIFIED_MEASUREMENT_INPUTS"
    return "OPERATOR_HYPOTHESIS"
