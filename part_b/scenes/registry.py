"""Collapse-type registry. New patterns (pancake, lean-to, cantilever, irregular) register here."""

from __future__ import annotations

from typing import Callable, Dict, Optional

import numpy as np

from part_b.scenes import v_shape
from part_b.scenes.common import SceneError


def _v(params: Optional[Dict], seed: int) -> dict:
    return v_shape.generate({**(params or {}), "mode": "v"}, seed)


def _a(params: Optional[Dict], seed: int) -> dict:
    return v_shape.generate({**(params or {}), "mode": "a_frame"}, seed)


GENERATORS: Dict[str, Callable[[Optional[Dict], int], dict]] = {
    "v_shape": _v,
    "a_frame": _a,
}

SAMPLERS: Dict[str, Callable[[np.random.Generator], Dict]] = {
    "v_shape": lambda rng: v_shape.sample_params(rng, "v"),
    "a_frame": lambda rng: v_shape.sample_params(rng, "a_frame"),
}


def generate(collapse_type: str, params: Optional[Dict] = None, seed: int = 0) -> dict:
    if collapse_type not in GENERATORS:
        raise SceneError(f"unknown collapse_type {collapse_type!r}; available: {sorted(GENERATORS)}")
    if params and "mode" in params:
        raise SceneError("'mode' is set by collapse_type; do not pass it as a parameter")
    return GENERATORS[collapse_type](params, seed)


def sample(collapse_type: str, seed: int) -> dict:
    """Random parameter set drawn from the type's stored ranges, then generated, same seed."""
    if collapse_type not in SAMPLERS:
        raise SceneError(f"no sampler for {collapse_type!r}")
    params = SAMPLERS[collapse_type](np.random.default_rng(10_000 + seed))
    params.pop("mode", None)
    return generate(collapse_type, params, seed)
