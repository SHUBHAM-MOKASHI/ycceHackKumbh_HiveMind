"""The four explicit analysis modes and their capability gates.

Rules enforced here
- RELATIVE_VISUAL_RECONSTRUCTION: visual inspection and editing only. No metric, physics, occupancy,
  routing or clearance computation is ever allowed.
- OPERATOR_METRIC_HYPOTHESIS: operator-entered metric geometry with documented assumptions.
  Hypothetical calculations only. AI-estimated geometry is never accepted in a metric mode.
- SYNTHETIC_BENCHMARK: deterministic engineering test scenes with known geometry. The scene_id
  must start with SYNTH so provenance is visible everywhere.
- VERIFIED_MEASURED_SCENE: requires independent measurement evidence for every object and must
  never be selected automatically from depth output. Promotion is an explicit call that refuses
  anything without evidence.
"""

from __future__ import annotations

import copy
from enum import Enum

from ..scene_editor import ANALYSIS_MODES
from .contracts import ScientificError


class Mode(str, Enum):
    RELATIVE_VISUAL_RECONSTRUCTION = "RELATIVE_VISUAL_RECONSTRUCTION"
    OPERATOR_METRIC_HYPOTHESIS = "OPERATOR_METRIC_HYPOTHESIS"
    SYNTHETIC_BENCHMARK = "SYNTHETIC_BENCHMARK"
    VERIFIED_MEASURED_SCENE = "VERIFIED_MEASURED_SCENE"


METRIC_CAPABILITIES = frozenset(
    {"metric_geometry", "physics", "occupancy", "routing", "clearance", "equilibrium"}
)
CAPABILITIES: dict[str, frozenset[str]] = {
    Mode.RELATIVE_VISUAL_RECONSTRUCTION.value: frozenset({"visual"}),
    Mode.OPERATOR_METRIC_HYPOTHESIS.value: frozenset({"visual"}) | METRIC_CAPABILITIES,
    Mode.SYNTHETIC_BENCHMARK.value: frozenset({"visual"}) | METRIC_CAPABILITIES,
    Mode.VERIFIED_MEASURED_SCENE.value: frozenset({"visual"}) | METRIC_CAPABILITIES,
}
METRIC_MODES = frozenset(
    {Mode.OPERATOR_METRIC_HYPOTHESIS.value, Mode.SYNTHETIC_BENCHMARK.value, Mode.VERIFIED_MEASURED_SCENE.value}
)


def validate_mode(mode: str) -> str:
    if mode not in ANALYSIS_MODES:
        raise ScientificError("INVALID_MODE", f"Unknown analysis mode {mode!r}.")
    return mode


def capabilities(mode: str) -> frozenset[str]:
    return CAPABILITIES[validate_mode(mode)]


def gate(mode: str, capability: str) -> None:
    """Raises a ScientificError when the mode does not allow the capability."""
    if capability not in capabilities(mode):
        raise ScientificError(
            "MODE_GATE",
            f"'{capability}' is not available in {mode}. "
            + ("Use an operator metric hypothesis or synthetic benchmark for metric analysis."
               if capability in METRIC_CAPABILITIES else ""),
        )


def check_scene_for_mode(scene) -> list[str]:
    """Returns mode-specific problems for a scene (empty list when acceptable)."""
    problems: list[str] = []
    mode = scene.analysis_mode
    if mode not in METRIC_MODES:
        return problems
    if scene.units != "m":
        problems.append(f"{mode} requires units 'm'; scene units are '{scene.units}'.")
    ai_ids = [o.id for o in scene.objects.values() if o.provenance == "AI_ESTIMATED"]
    if ai_ids:
        problems.append(
            "AI-estimated geometry cannot be used in a metric mode (relative depth is not metric): "
            + ", ".join(sorted(ai_ids))
        )
    if mode == Mode.SYNTHETIC_BENCHMARK.value and not scene.scene_id.startswith("SYNTH"):
        problems.append("Synthetic benchmark scenes must have a scene_id starting with 'SYNTH'.")
    if mode == Mode.VERIFIED_MEASURED_SCENE.value:
        problems.extend(verification_problems(scene))
    return problems


def verification_problems(scene) -> list[str]:
    problems = []
    if not scene.evidence:
        problems.append("Verified measured scene requires at least one independent measurement record.")
    for obj in scene.objects.values():
        # Accepts both the editor's StructuralObject (verification_status) and the adapter's SceneObject (verification).
        status = getattr(obj, "verification_status", None) or getattr(obj, "verification", None)
        if status != "VERIFIED_MEASUREMENT":
            problems.append(f"{obj.id}: not verified by measurement.")
    for rec in scene.evidence:
        for key in ("id", "method", "operator", "measured_objects", "uncertainty_m"):
            if key not in rec:
                problems.append(f"evidence record missing '{key}'.")
    return problems


def promote(scene, target: str):
    """Returns a NEW scene in the target mode, or raises. Never called automatically."""
    validate_mode(target)
    if scene.analysis_mode == Mode.RELATIVE_VISUAL_RECONSTRUCTION.value and target != scene.analysis_mode:
        if target != Mode.OPERATOR_METRIC_HYPOTHESIS.value:
            raise ScientificError(
                "PROMOTION_REFUSED",
                "Relative reconstruction can only become an explicit operator metric hypothesis; "
                "verified or synthetic status cannot be reached from it.",
            )
    if target == Mode.VERIFIED_MEASURED_SCENE.value:
        problems = verification_problems(scene)
        if problems:
            raise ScientificError("PROMOTION_REFUSED", "; ".join(problems))
    promoted = copy.deepcopy(scene)
    promoted.analysis_mode = target
    problems = check_scene_for_mode(promoted)
    if problems:
        raise ScientificError("PROMOTION_REFUSED", "; ".join(problems))
    promoted.revision = scene.revision + 1
    return promoted
