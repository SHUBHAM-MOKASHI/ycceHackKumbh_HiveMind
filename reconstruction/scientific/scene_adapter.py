"""Adapts the reconstruction scene contract into the scientific engine's input.

Missing physical properties are reported by name and are never invented. Callers decide whether a
missing input makes a computation NOT_COMPUTABLE.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ..scene_editor import Scene, scene_from_contract
from .analysis_modes import check_scene_for_mode
from .contracts import ScientificError
from .geometry import aabb

# Object types that occupy space in the occupancy grid.
SOLID_TYPES = frozenset({"slab", "beam", "column", "wall", "rubble_block", "ground", "obstacle", "proposed_support"})
# Object types that mark space as unknown rather than solid.
UNKNOWN_TYPES = frozenset({"unknown_region"})
# Types that are openings (neither solid nor unknown; they do not block traversal by themselves).
OPENING_TYPES = frozenset({"opening"})


@dataclass
class SceneObject:
    id: str
    type: str
    center: np.ndarray
    dims: np.ndarray
    quat: np.ndarray
    provenance: str
    verification: str
    fixed: bool
    mass_kg: float | None
    density_kg_m3: float | None
    friction: float | None
    support_conditions: list[str]

    def bounds(self) -> tuple[np.ndarray, np.ndarray]:
        return aabb(self.center, self.dims, self.quat)

    def missing_physical(self) -> list[str]:
        """Physical inputs needed for rigid-body simulation that this object lacks."""
        missing = []
        if not self.fixed:
            if self.mass_kg is None and self.density_kg_m3 is None:
                missing.append("mass_or_density")
            if self.friction is None:
                missing.append("friction")
        return missing

    def mass(self) -> float | None:
        if self.mass_kg is not None:
            return float(self.mass_kg)
        if self.density_kg_m3 is not None:
            return float(self.density_kg_m3 * np.prod(self.dims))
        return None


@dataclass
class ScientificScene:
    scene_id: str
    revision: int
    analysis_mode: str
    units: str
    objects: dict[str, SceneObject]
    regions: list[dict]
    evidence: list[dict]
    scale: dict = field(default_factory=lambda: {"status": "RELATIVE_ONLY"})
    source: Scene = field(repr=False, default=None)

    @property
    def scale_status(self) -> str | None:
        """The declared scale status. Missing or malformed scale is treated as RELATIVE_ONLY, never as metric."""
        status = self.scale.get("status") if isinstance(self.scale, dict) else None
        return status if isinstance(status, str) else "RELATIVE_ONLY"

    def object_ids(self) -> list[str]:
        return list(self.objects)

    def regions_of(self, kind: str) -> list[dict]:
        return [r for r in self.regions if r.get("kind") == kind]


def from_contract(payload: dict, *, require_valid_mode: bool = True) -> ScientificScene:
    """Parses and validates a scene contract. Raises ScientificError with every problem found."""
    try:
        scene = scene_from_contract(payload)
    except ValueError as exc:
        raise ScientificError("INVALID_SCENE", str(exc)) from exc
    errors = scene.validate()
    if require_valid_mode:
        errors.extend(check_scene_for_mode(scene))
    if errors:
        raise ScientificError("INVALID_SCENE", "; ".join(errors))
    objects: dict[str, SceneObject] = {}
    for obj in scene.objects.values():
        objects[obj.id] = SceneObject(
            id=obj.id,
            type=obj.type,
            center=np.asarray(obj.position, dtype=float),
            dims=np.asarray(obj.dimensions, dtype=float),
            quat=np.asarray(obj.rotation, dtype=float),
            provenance=obj.provenance,
            verification=obj.verification_status,
            fixed=bool(obj.fixed),
            mass_kg=obj.mass_kg,
            density_kg_m3=obj.density_kg_m3,
            friction=obj.friction,
            support_conditions=list(obj.support_conditions),
        )
    _validate_regions(scene.regions)
    return ScientificScene(
        scene_id=scene.scene_id,
        revision=scene.revision,
        analysis_mode=scene.analysis_mode,
        units=scene.units,
        objects=objects,
        regions=[dict(r) for r in scene.regions],
        evidence=[dict(e) for e in scene.evidence],
        scale=dict(scene.scale) if isinstance(scene.scale, dict) else {"status": "RELATIVE_ONLY"},
        source=scene,
    )


def _validate_regions(regions: list[dict]) -> None:
    ids = [r.get("id") for r in regions]
    if len(ids) != len(set(ids)):
        raise ScientificError("INVALID_SCENE", "region ids must be unique.")
    for r in regions:
        lo, hi = np.asarray(r["min"], dtype=float), np.asarray(r["max"], dtype=float)
        if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi)) and np.all(lo < hi)):
            raise ScientificError("INVALID_SCENE", f"region {r.get('id')}: invalid bounds.")
