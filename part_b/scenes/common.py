"""Shared helpers for scene generators: IDs, block records, deterministic JSON."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any, Dict, Optional, Sequence

SCHEMA_VERSION = "1.0"
FRAME = "z-up, ground plane z=0"
CONCRETE_DENSITY_KG_M3 = 2400.0  # ASSUMPTION: typical normal-weight reinforced concrete
DECIMALS = 9


class SceneError(ValueError):
    """Parameters describe a geometrically impossible or contradictory scene."""


def rounded(value: Any) -> Any:
    """Round floats recursively so the JSON is byte-identical across runs and platforms."""
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SceneError(f"non-finite number in scene: {value}")
        r = round(value, DECIMALS)
        return 0.0 if r == 0 else r
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [rounded(v) for v in value]
    if hasattr(value, "tolist"):
        return rounded(value.tolist())
    return value


def canonical_json(obj: Any) -> str:
    return json.dumps(rounded(obj), sort_keys=True, indent=1, ensure_ascii=True) + "\n"


def params_hash(params: Dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(params).encode("utf-8")).hexdigest()[:8]


def scenario_id(collapse_type: str, generator_version: int, seed: int, params: Dict[str, Any]) -> str:
    """<collapse_type>-g<version>-s<seed:04d>-<params sha8> (DATASET_INVENTORY.md §4.1)."""
    return f"{collapse_type}-g{generator_version}-s{seed:04d}-{params_hash(params)}"


def make_block(
    block_id: str,
    role: str,
    dims: Sequence[float],
    pos: Sequence[float],
    quat: Sequence[float],
    fixed: bool,
    density: Optional[float] = CONCRETE_DENSITY_KG_M3,
) -> dict:
    if min(dims) <= 0:
        raise SceneError(f"{block_id}: non-positive dimension {list(dims)}")
    volume = float(dims[0]) * float(dims[1]) * float(dims[2])
    return {
        "id": block_id,
        "shape": "box",
        "role": role,
        "dims": [float(d) for d in dims],
        "pos": [float(p) for p in pos],
        "quat": [float(q) for q in quat],
        "fixed": bool(fixed),
        "volume_m3": volume,
        # Fixed supports are boundary conditions; their mass is not part of the model.
        "mass": None if fixed else volume * density,
        "density_kg_m3": None if fixed else density,
        "material": "concrete",
        "geometry_source": "parametric",
        "sigma_c_pa": None,  # not assumed here; set only through the materials interface
        "defect": "unassessed",
        "defect_factor": None,
        "defect_evidence": [],
    }
