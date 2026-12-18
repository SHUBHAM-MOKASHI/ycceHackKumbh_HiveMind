"""Scale status for a reconstruction.

A single known measurement does NOT make a monocular depth map metric: the network output has an
unknown scale AND shift. So METRIC_CALIBRATED is never produced here; it is reserved for a future
fitted-depth calibration with independent references, and no current input can reach it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contracts import ScaleStatus


@dataclass
class ScaleReference:
    description: str
    measured_m: float  # operator-measured length in metres
    image_points: tuple[tuple[float, float], tuple[float, float]]  # two pixel endpoints
    method: str = "operator tape measure"

    def validate(self) -> list[str]:
        errors = []
        if not (isinstance(self.measured_m, (int, float)) and 0 < self.measured_m < 1000):
            errors.append("measured_m must be a positive length below 1000 m.")
        if len(self.image_points) != 2:
            errors.append("A scale reference needs exactly two image points.")
        elif any(not all(isinstance(c, (int, float)) for c in p) for p in self.image_points):
            errors.append("Image points must be numeric.")
        elif self.image_points[0] == self.image_points[1]:
            errors.append("Image points must be distinct.")
        if not self.description.strip():
            errors.append("Describe what the reference measures.")
        return errors


@dataclass
class ScaleAssessment:
    status: ScaleStatus
    reason: str
    blocked_quantities: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "reason": self.reason,
            "blocked_quantities": list(self.blocked_quantities),
        }


PHYSICAL_QUANTITIES = ["metric_clearance_m", "entry_force_N", "return_force_N", "passage_width_m"]


def assess_scale(references: list[ScaleReference], *, intrinsics_calibrated: bool = False) -> ScaleAssessment:
    """Returns the honest scale status for the supplied operator input."""
    valid = [r for r in references if not r.validate()]
    if not references:
        status = ScaleStatus.RELATIVE_ONLY
        reason = "No scale reference supplied. Distances are relative and physical loads/clearances are blocked."
    elif not valid:
        status = ScaleStatus.INSUFFICIENT_INFORMATION
        reason = "Scale references were supplied but failed validation; fix them before use."
    else:
        status = ScaleStatus.OPERATOR_ESTIMATED
        reason = (
            f"{len(valid)} operator-estimated reference(s). This does not establish that the monocular "
            "depth is metrically accurate; metric calibration needs independent verification."
        )
        if intrinsics_calibrated:
            reason += " Camera intrinsics are operator-supplied but not verified."
    return ScaleAssessment(
        status=status,
        reason=reason,
        blocked_quantities=list(PHYSICAL_QUANTITIES) if status is not ScaleStatus.METRIC_CALIBRATED else [],
    )
