"""Structural hypothesis scene: the editable contract shared with the scientific modules.

Rules
- AI-suggested objects are stored with verification_status UNVERIFIED. They are never promoted
  to VERIFIED automatically; only an explicit operator action changes status.
- Missing structural properties stay None and are listed in missing_properties.
- Every mutation increments the scene revision, so dependent results can be invalidated.
- Physical quantities (mass, force, clearance) are not computed here.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

from .contracts import GeometryProvenance
from .scale import ScaleAssessment

CONTRACT = "SUBSURFACE.structural_scene"
CONTRACT_VERSION = "1.0"

OBJECT_TYPES = (
    "slab", "beam", "column", "wall", "rubble_block", "ground", "obstacle",
    "opening", "proposed_support", "unknown_region",
)
VERIFICATION = ("UNVERIFIED", "OPERATOR_CONFIRMED", "VERIFIED_MEASUREMENT")
PROVENANCE = tuple(p.value for p in GeometryProvenance)
PHYSICAL_FIELDS = ("mass_kg", "density_kg_m3")
ANALYSIS_MODES = (
    "RELATIVE_VISUAL_RECONSTRUCTION",
    "OPERATOR_METRIC_HYPOTHESIS",
    "SYNTHETIC_BENCHMARK",
    "VERIFIED_MEASURED_SCENE",
)
REGION_KINDS = ("observed_free", "unknown", "ground")
UNITS = ("relative", "m")


@dataclass
class StructuralObject:
    id: str
    type: str
    position: list[float]  # world metres-or-relative, app frame (x right, y forward, z up)
    rotation: list[float]  # quaternion [x, y, z, w]
    dimensions: list[float]  # [length, width, thickness/height]
    provenance: str = GeometryProvenance.OPERATOR_DEFINED.value
    verification_status: str = "UNVERIFIED"
    material: str | None = None
    density_kg_m3: float | None = None
    mass_kg: float | None = None
    friction: float | None = None  # Coulomb friction coefficient, operator-documented
    fixed: bool = False  # fixed (immovable) in the physics model
    support_conditions: list[str] = field(default_factory=list)
    source_images: list[str] = field(default_factory=list)
    notes: str = ""

    def missing_properties(self) -> list[str]:
        missing = []
        if self.material is None:
            missing.append("material")
        if self.mass_kg is None and self.density_kg_m3 is None:
            missing.append("mass_or_density")
        if not self.support_conditions:
            missing.append("support_conditions")
        return missing

    def validate(self) -> list[str]:
        errs: list[str] = []
        if not self.id or not isinstance(self.id, str):
            errs.append("id must be a non-empty string.")
        if self.type not in OBJECT_TYPES:
            errs.append(f"{self.id}: type must be one of {', '.join(OBJECT_TYPES)}.")
        if not _finite_vec(self.position, 3):
            errs.append(f"{self.id}: position must be three finite numbers.")
        if not _finite_vec(self.rotation, 4) or abs(math.sqrt(sum(c * c for c in self.rotation)) - 1.0) > 1e-3:
            errs.append(f"{self.id}: rotation must be a unit quaternion [x, y, z, w].")
        if not _finite_vec(self.dimensions, 3) or any(d <= 0 for d in self.dimensions):
            errs.append(f"{self.id}: dimensions must be three positive finite numbers.")
        if self.provenance not in PROVENANCE:
            errs.append(f"{self.id}: unknown provenance {self.provenance}.")
        if self.verification_status not in VERIFICATION:
            errs.append(f"{self.id}: unknown verification status {self.verification_status}.")
        if self.provenance == GeometryProvenance.AI_ESTIMATED.value and self.verification_status != "UNVERIFIED":
            errs.append(f"{self.id}: AI-estimated geometry cannot be verified without operator action.")
        for name in PHYSICAL_FIELDS:
            value = getattr(self, name)
            if value is not None and (not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0):
                errs.append(f"{self.id}: {name} must be a positive finite number.")
        if self.friction is not None and (
            not isinstance(self.friction, (int, float)) or not math.isfinite(self.friction) or not 0 <= self.friction <= 2
        ):
            errs.append(f"{self.id}: friction must be a finite number in [0, 2].")
        if not isinstance(self.fixed, bool):
            errs.append(f"{self.id}: fixed must be true or false.")
        return errs

    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(v) for k, v in self.__dict__.items()}
        d["missing_properties"] = self.missing_properties()
        return d

    @classmethod
    def from_dict(cls, raw: dict) -> "StructuralObject":
        allowed = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in raw.items() if k in allowed})


def _region_errors(region: dict) -> list[str]:
    rid = region.get("id", "?")
    errs = []
    if region.get("kind") not in REGION_KINDS:
        errs.append(f"region {rid}: kind must be one of {', '.join(REGION_KINDS)}.")
    lo, hi = region.get("min"), region.get("max")
    if not _finite_vec(lo, 3) or not _finite_vec(hi, 3) or any(a >= b for a, b in zip(lo, hi)):
        errs.append(f"region {rid}: min and max must be three finite numbers with min < max.")
    return errs


def _finite_vec(v, n) -> bool:
    return (
        isinstance(v, (list, tuple))
        and len(v) == n
        and all(isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c) for c in v)
    )


@dataclass
class Scene:
    scene_id: str
    revision: int = 0
    objects: dict[str, StructuralObject] = field(default_factory=dict)
    scale: dict = field(default_factory=lambda: {"status": "RELATIVE_ONLY"})
    source_cloud_sha256: str | None = None
    analysis_mode: str = "RELATIVE_VISUAL_RECONSTRUCTION"
    units: str = "relative"
    regions: list[dict] = field(default_factory=list)  # {id, kind, min[3], max[3], provenance}
    evidence: list[dict] = field(default_factory=list)  # independent measurement records (verified mode)

    def validate(self) -> list[str]:
        errs = []
        if self.analysis_mode not in ANALYSIS_MODES:
            errs.append(f"analysis_mode must be one of {', '.join(ANALYSIS_MODES)}.")
        if self.units not in UNITS:
            errs.append(f"units must be one of {', '.join(UNITS)}.")
        for region in self.regions:
            errs.extend(_region_errors(region))
        for obj in self.objects.values():
            errs.extend(obj.validate())
        return errs

    def add(self, obj: StructuralObject) -> "Scene":
        if obj.id in self.objects:
            raise ValueError(f"Object {obj.id} already exists.")
        errs = obj.validate()
        if errs:
            raise ValueError("; ".join(errs))
        new = self._next()
        new.objects[obj.id] = obj
        return new

    def update(self, obj_id: str, changes: dict) -> "Scene":
        if obj_id not in self.objects:
            raise KeyError(obj_id)
        merged = {**self.objects[obj_id].to_dict(), **changes}
        merged.pop("missing_properties", None)
        candidate = StructuralObject.from_dict(merged)
        errs = candidate.validate()
        if errs:
            raise ValueError("; ".join(errs))
        new = self._next()
        new.objects[obj_id] = candidate
        return new

    def delete(self, obj_id: str) -> "Scene":
        if obj_id not in self.objects:
            raise KeyError(obj_id)
        new = self._next()
        del new.objects[obj_id]
        return new

    def _next(self) -> "Scene":
        clone = Scene(
            scene_id=self.scene_id,
            revision=self.revision + 1,
            objects={k: copy.deepcopy(v) for k, v in self.objects.items()},
            scale=copy.deepcopy(self.scale),
            source_cloud_sha256=self.source_cloud_sha256,
            analysis_mode=self.analysis_mode,
            units=self.units,
            regions=copy.deepcopy(self.regions),
            evidence=copy.deepcopy(self.evidence),
        )
        return clone

    def to_contract(self, scale: ScaleAssessment | None = None) -> dict:
        return {
            "contract": CONTRACT,
            "contract_version": CONTRACT_VERSION,
            "scene_id": self.scene_id,
            "scene_revision": self.revision,
            "scale": scale.to_dict() if scale else self.scale,
            "source_cloud_sha256": self.source_cloud_sha256,
            "analysis_mode": self.analysis_mode,
            "units": self.units,
            "regions": copy.deepcopy(self.regions),
            "evidence": copy.deepcopy(self.evidence),
            "objects": [o.to_dict() for o in self.objects.values()],
            "scientific_results": "NOT_COMPUTED",
            "limitations": [
                "Objects are operator hypotheses unless verification_status says otherwise.",
                "Unobserved regions are unknown, not free space.",
                "No structural capacity, displacement or route result is attached to this scene.",
            ],
        }


def scene_from_contract(payload: dict) -> Scene:
    """Strictly parses an exported scene. Raises ValueError listing every problem."""
    if not isinstance(payload, dict) or payload.get("contract") != CONTRACT:
        raise ValueError("Not a SUB-SURFACE structural scene.")
    if payload.get("contract_version") != CONTRACT_VERSION:
        raise ValueError(f"Unsupported contract version {payload.get('contract_version')}.")
    scene = Scene(
        scene_id=str(payload.get("scene_id", "")),
        revision=int(payload.get("scene_revision", 0)),
        scale=payload.get("scale", {"status": "RELATIVE_ONLY"}),
        source_cloud_sha256=payload.get("source_cloud_sha256"),
        analysis_mode=payload.get("analysis_mode", "RELATIVE_VISUAL_RECONSTRUCTION"),
        units=payload.get("units", "relative"),
        regions=list(payload.get("regions", [])),
        evidence=list(payload.get("evidence", [])),
    )
    errors: list[str] = []
    for raw in payload.get("objects", []):
        try:
            obj = StructuralObject.from_dict(raw)
        except TypeError as exc:
            errors.append(f"object could not be read: {exc}")
            continue
        if obj.id in scene.objects:
            errors.append(f"duplicate object id {obj.id}")
        scene.objects[obj.id] = obj
        errors.extend(obj.validate())
    if errors:
        raise ValueError("; ".join(errors))
    return scene
