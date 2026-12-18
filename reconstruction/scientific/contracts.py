"""Shared vocabulary for the scientific engine. Every result carries one of these statuses.

Statuses are deliberately conservative. GEOMETRIC_CANDIDATE means only that a collision-free path
exists in the modelled grid; it never means the route is safe.
"""

from __future__ import annotations

from enum import Enum


class Status(str, Enum):
    OK = "OK"
    NOT_COMPUTABLE = "NOT_COMPUTABLE"  # required inputs or engines are missing
    INVALID_INPUT = "INVALID_INPUT"  # the request is malformed or violates a gate
    NO_FEASIBLE_ROUTE = "NO_FEASIBLE_ROUTE"


class RemovalClass(str, Enum):
    POTENTIALLY_CRITICAL = "POTENTIALLY_CRITICAL"
    LOWER_MODELED_REMOVAL_IMPACT = "LOWER_MODELED_REMOVAL_IMPACT"
    INITIALLY_UNSTABLE = "INITIALLY_UNSTABLE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    NOT_COMPUTABLE = "NOT_COMPUTABLE"


class RouteStatus(str, Enum):
    GEOMETRIC_CANDIDATE = "GEOMETRIC_CANDIDATE"
    NO_FEASIBLE_ROUTE = "NO_FEASIBLE_ROUTE"
    INVALID_START = "INVALID_START"
    INVALID_TARGET = "INVALID_TARGET"
    SEARCH_LIMIT_REACHED = "SEARCH_LIMIT_REACHED"  # budget exhausted; NOT a proof of infeasibility


class VoxelState(int, Enum):
    FREE = 0
    OCCUPIED = 1
    UNKNOWN = 2


class ScientificError(Exception):
    """Raised for invalid input or a failed gate. Carries a stable machine-readable code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


# Benchmark displacement threshold from the problem statement (metres).
DISPLACEMENT_THRESHOLD_M = 0.05

BASE_LIMITATIONS = (
    "Rigid-body modelling only: no reinforced-concrete fracture, bending or punching-shear behaviour.",
    "Unknown space is never treated as free or traversable.",
    "Results are hypothetical engineering computations and require qualified engineering review.",
    "Nothing here certifies a rescue route, a slab removal or a survivor location.",
)
