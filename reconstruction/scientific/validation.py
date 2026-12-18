"""Backend metric-readiness gate. Every metric scientific capability passes through here.

The frontend also blocks these cases, but it is not trusted. A direct API call must be refused by the
same rules. The gate checks, in order: analysis mode, scene identity, units, scale status, and the
provenance and verification of every object.

Four distinct things are kept apart:
- RELATIVE_VISUAL_RECONSTRUCTION: photographic geometry with unknown metric scale. Never metric.
- OPERATOR_METRIC_HYPOTHESIS: operator-defined geometry plus a recorded scale reference. A hypothesis
  only. Results stay hypothetical.
- SYNTHETIC_BENCHMARK: deterministic test geometry with known dimensions. Labelled SYNTH everywhere.
- VERIFIED_MEASURED_SCENE: measured structural geometry. No scale status in this build can reach
  METRIC_CALIBRATED, so this mode is refused for every metric computation.

A recorded scale reference never upgrades provenance. A scene that is OPERATOR_ESTIMATED can still not
contain AI_ESTIMATED or VERIFIED_MEASUREMENT geometry, and it can never be treated as verified.
"""

from __future__ import annotations

from .analysis_modes import METRIC_MODES, Mode
from .contracts import ScientificError

# Scale statuses that may support metric computation in each mode. RELATIVE_ONLY and
# INSUFFICIENT_INFORMATION never do.
SCALE_OK_FOR_MODE: dict[str, frozenset[str]] = {
    Mode.OPERATOR_METRIC_HYPOTHESIS.value: frozenset({"OPERATOR_ESTIMATED"}),
    Mode.SYNTHETIC_BENCHMARK.value: frozenset({"OPERATOR_ESTIMATED"}),
    Mode.VERIFIED_MEASURED_SCENE.value: frozenset({"METRIC_CALIBRATED"}),
}

# Geometry provenance each object must carry in each metric mode.
PROVENANCE_OK_FOR_MODE: dict[str, frozenset[str]] = {
    Mode.OPERATOR_METRIC_HYPOTHESIS.value: frozenset({"OPERATOR_DEFINED"}),
    Mode.SYNTHETIC_BENCHMARK.value: frozenset({"SYNTHETIC_BENCHMARK"}),
    Mode.VERIFIED_MEASURED_SCENE.value: frozenset({"VERIFIED_MEASUREMENT"}),
}

VERIFICATION_OK_FOR_MODE: dict[str, frozenset[str]] = {
    Mode.OPERATOR_METRIC_HYPOTHESIS.value: frozenset({"UNVERIFIED", "OPERATOR_CONFIRMED"}),
    Mode.SYNTHETIC_BENCHMARK.value: frozenset({"UNVERIFIED"}),
    Mode.VERIFIED_MEASURED_SCENE.value: frozenset({"VERIFIED_MEASUREMENT"}),
}

MAX_SCENE_ID_LENGTH = 128


def require_metric_scene(scene) -> dict:
    """Raises ScientificError unless the scene may enter a metric computation.

    Returns a readiness record for inclusion in responses. The record always says the result is
    hypothetical unless the scene is a synthetic benchmark, which is labelled SYNTHETIC instead.
    """
    mode = scene.analysis_mode
    if mode not in METRIC_MODES:
        raise ScientificError(
            "MODE_GATE",
            f"Metric computation is refused in {mode}: its geometry has no metric scale. "
            "Use an operator metric hypothesis with a recorded scale reference, or a synthetic benchmark.",
        )

    if mode == Mode.VERIFIED_MEASURED_SCENE.value:
        raise ScientificError(
            "VERIFIED_SCENE_UNAVAILABLE",
            "Verified measured scenes cannot be computed in this build: no scale status here can reach "
            "METRIC_CALIBRATED, and no independent calibration is implemented. Nothing was promoted.",
        )

    scale_status = scene.scale_status
    if scale_status not in SCALE_OK_FOR_MODE[mode]:
        raise ScientificError(
            "SCALE_GATE",
            f"Scale status {scale_status!r} does not support metric computation in {mode}. "
            "A recorded scale reference is required; relative geometry is never treated as metric.",
        )

    if scene.units != "m":
        raise ScientificError("UNITS_GATE", f"{mode} requires units 'm'; scene units are {scene.units!r}.")

    if not isinstance(scene.scene_id, str) or not scene.scene_id.strip() or len(scene.scene_id) > MAX_SCENE_ID_LENGTH:
        raise ScientificError("IDENTITY_GATE", "scene_id must be a non-empty string of at most 128 characters.")

    allowed_prov = PROVENANCE_OK_FOR_MODE[mode]
    allowed_ver = VERIFICATION_OK_FOR_MODE[mode]
    bad_provenance = sorted(o.id for o in scene.objects.values() if o.provenance not in allowed_prov)
    if bad_provenance:
        ai = sorted(o.id for o in scene.objects.values() if o.provenance == "AI_ESTIMATED")
        detail = (f" AI-estimated geometry ({', '.join(ai)}) is relative depth and is never metric."
                  if ai else "")
        raise ScientificError(
            "PROVENANCE_GATE",
            f"Objects {', '.join(bad_provenance)} do not have provenance allowed in {mode} "
            f"({', '.join(sorted(allowed_prov))}).{detail} A scale reference does not change provenance.",
        )
    bad_verification = sorted(o.id for o in scene.objects.values() if o.verification not in allowed_ver)
    if bad_verification:
        raise ScientificError(
            "PROVENANCE_GATE",
            f"Objects {', '.join(bad_verification)} have a verification status not allowed in {mode}.",
        )

    return {
        "analysis_mode": mode,
        "scale_status": scale_status,
        "units": scene.units,
        "object_provenance": {o.id: o.provenance for o in scene.objects.values()},
        "hypothetical": mode != Mode.SYNTHETIC_BENCHMARK.value,
        "synthetic": mode == Mode.SYNTHETIC_BENCHMARK.value,
    }


def check_expected_identity(scene, expected_scene_id) -> None:
    """Raises when a request names a scene identity that differs from the scene it was sent with."""
    if expected_scene_id is not None and str(expected_scene_id) != scene.scene_id:
        raise ScientificError(
            "SCENE_IDENTITY_MISMATCH",
            f"Request was built for scene {expected_scene_id!r} but the scene is {scene.scene_id!r}.",
        )
