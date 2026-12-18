"""Bounded rigid-block equilibrium by linear programming (scipy.optimize.linprog, HiGHS).

This is a simplified rigid-block model. It does NOT establish reinforced-concrete slab capacity,
reinforcement integrity, bending, punching shear, fracture or real-world rescue safety. Its output is a
load multiplier on a stated load configuration, under the constraints listed in ASSUMPTIONS and
LIMITATIONS. Nothing here is a Factor of Safety.

Formulation (per call):
- Movable rigid bodies. Each has a self-weight m*g at its centre of mass and any applied rescue loads.
- Contacts are candidate supports, not assumed load paths. Each contact k has a unilateral normal force
  f_k >= 0 and tangential forces (t_x, t_y) acting on its upper body along the contact normal n_k.
  Reaction on the lower body is equal and opposite.
- Force equilibrium (3 rows) and moment equilibrium about each body's centre of mass (3 rows) for every
  movable body.
- Coulomb friction is approximated by an inscribed diamond |t_x| + |t_y| <= mu f_k. The diamond lies inside
  the Coulomb circle, so the approximation is conservative.
- An optional compressive limit applies to the SUM of an interface's points (its group), where declared.
- Middle-third bearing rule: for every interface with more than one point, the resultant of its normal forces must
  lie within the middle third of its footprint (no-tension rule). This allows the reaction to shift within the
  footprint, but not to the edge. It is a stated modelling rule, not a measured pressure distribution.
- lambda >= 0 scales the scaled-load configuration. It is maximised. A finite maximum is reported only when
  the LP is bounded by the declared constraints. An unbounded LP is reported as UNBOUNDED, with no value.

Results are classified by the active constraints at the solution: COMPRESSIVE_CONTACT_LIMIT,
SLIDING_FRICTION_LIMIT, or CONTACT_SEPARATION (a contact about to lose compression, i.e. overturning).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np
import scipy
from scipy.optimize import linprog

from .contracts import ScientificError

GRAVITY_M_S2 = 9.81
ENGINE_VERSION = "rigid-block-lp/1.0"
RESIDUAL_TOL_REL = 1e-6
ACTIVE_TOL_REL = 1e-7
GROUND_ID = "ground"

ASSUMPTIONS = (
    "Rigid bodies: no deformation, cracking or crushing of material in the model.",
    "Self-weight is m*g at each body's centre of mass, with g = 9.81 m/s^2.",
    "Contacts are unilateral: they can push but not pull (normal force >= 0).",
    "A contact is a candidate support. The solver decides how much load it carries; geometric contact is not load transfer.",
    "Friction uses an inscribed diamond |t_x|+|t_y| <= mu*f, which is conservative against the Coulomb cone.",
    "Contact friction is the minimum of the two bodies' declared friction coefficients (ground uses the worker's documented constant).",
    "Loads are static point forces at the stated positions. No dynamic, impact or inertial effects.",
)
LIMITATIONS = (
    "Middle-third bearing rule: the reaction resultant of each multi-point interface is limited to the middle third of its footprint. The rule is a stated bearing model, not a measured pressure distribution.",
    "Rigid-block equilibrium only. It is not a reinforced-concrete, bending, punching-shear or fracture capacity.",
    "A multiplier from this model is not a bearing capacity and not a Factor of Safety.",
    "Compressive strength is used only where a limit was declared. Where none was declared, no bearing capacity is reported.",
    "Statically indeterminate supports: the solver returns a feasible reaction distribution, not a unique physical one.",
    "A feasible result is not a safety certification of the structure, of any route, or of any rescue action.",
)


@dataclass(frozen=True)
class Body:
    id: str
    mass_kg: float | None  # None only for fixed bodies, which need no self-weight
    centre: np.ndarray
    movable: bool


@dataclass(frozen=True)
class Contact:
    id: str
    upper: str  # body id receiving +f*n; may be fixed
    lower: str  # body id giving the reaction; GROUND_ID or a body id
    point: np.ndarray
    normal: np.ndarray  # unit vector from lower to upper
    mu: float
    f_max: float | None = None  # declared compressive limit (N) for the whole group, or None (not declared)
    group: str | None = None  # contacts sharing a group are one interface; the limit applies to their SUM


@dataclass(frozen=True)
class Load:
    id: str
    body: str
    point: np.ndarray
    force: np.ndarray  # N, global frame


@dataclass
class Solution:
    status: str
    multiplier: float | None
    self_weight_feasible: bool | None
    message: str
    contact_forces: list = field(default_factory=list)
    active_constraints: list = field(default_factory=list)
    limiting_mode: str | None = None
    residual_force_N: float | None = None
    residual_moment_Nm: float | None = None
    residual_valid: bool | None = None
    solver_status_code: int | None = None
    solver_message: str | None = None
    compute_ms: float | None = None


def _basis(n: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    helper = np.array([0.0, 1.0, 0.0]) if abs(n[0]) > 0.9 else np.array([1.0, 0.0, 0.0])
    e1 = np.cross(n, helper)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(n, e1)
    return e1, e2


def _validate(bodies: dict[str, Body], contacts: list[Contact], loads: list[Load], scaled: list[Load]):
    for b in bodies.values():
        if b.movable and (b.mass_kg is None or not np.isfinite(b.mass_kg) or b.mass_kg <= 0):
            raise ScientificError("MISSING_MASS", f"Body {b.id} has no positive mass; equilibrium cannot be formed.")
    ids = [c.id for c in contacts]
    if len(ids) != len(set(ids)):
        raise ScientificError("INVALID_INPUT", "Contact ids must be unique.")
    for c in contacts:
        if c.upper not in bodies or (c.lower != GROUND_ID and c.lower not in bodies):
            raise ScientificError("INVALID_INPUT", f"Contact {c.id} references an unknown body.")
        if not (np.isfinite(c.mu) and c.mu >= 0):
            raise ScientificError("MISSING_FRICTION", f"Contact {c.id} has no valid friction coefficient.")
        if c.f_max is not None and not (np.isfinite(c.f_max) and c.f_max > 0):
            raise ScientificError("INVALID_INPUT", f"Contact {c.id}: declared compressive limit must be positive.")
        n = np.linalg.norm(c.normal)
        if not np.isclose(n, 1.0, atol=1e-6):
            raise ScientificError("INVALID_INPUT", f"Contact {c.id}: normal must be a unit vector.")
    for ld in list(loads) + list(scaled):
        if ld.body not in bodies or not bodies[ld.body].movable:
            raise ScientificError("INVALID_LOAD", f"Load {ld.id} must act on a movable body.")
    if not scaled:
        raise ScientificError("INVALID_INPUT", "At least one scaled load is required to evaluate a multiplier.")
    limits_by_group: dict[str, float | None] = {}
    for c in contacts:
        g = c.group or c.id
        if g in limits_by_group and limits_by_group[g] != c.f_max:
            raise ScientificError("INVALID_INPUT", f"Interface {g}: all points must share one compressive limit.")
        limits_by_group[g] = c.f_max


def solve(bodies: dict[str, Body], contacts: list[Contact], loads: list[Load], scaled: list[Load]) -> Solution:
    """Maximises the multiplier lambda on `scaled` loads, subject to equilibrium of `bodies` with
    self-weight and fixed `loads`. Returns a Solution with an explicit status."""
    t0 = time.perf_counter()
    _validate(bodies, contacts, loads, scaled)
    movable = [b for b in bodies.values() if b.movable]
    row_of = {b.id: 6 * i for i, b in enumerate(movable)}
    n_c = len(contacts)
    n_var = 3 * n_c + 1
    lam = 3 * n_c

    if not movable:
        return Solution("NOT_APPLICABLE", None, None, "No movable bodies: nothing to balance.",
                        compute_ms=(time.perf_counter() - t0) * 1000)

    A = np.zeros((6 * len(movable), n_var))
    b = np.zeros(6 * len(movable))
    basis = []
    for k, c in enumerate(contacts):
        e1, e2 = _basis(c.normal)
        basis.append((e1, e2))

    def add_force(row_block, body_id, point, vec, col_sign, col_index):
        """Adds the contribution of a force vector (already signed) at a point to a body's six rows."""
        r = point - bodies[body_id].centre
        A[row_block:row_block + 3, col_index] += col_sign * vec
        A[row_block + 3:row_block + 6, col_index] += col_sign * np.cross(r, vec)

    # Contact unknown columns: f, t1, t2 for each contact.
    for k, c in enumerate(contacts):
        e1, e2 = basis[k]
        for body_id, sign in ((c.upper, +1.0), (c.lower, -1.0)):
            if body_id == GROUND_ID or not bodies[body_id].movable:
                continue
            rb = row_of[body_id]
            add_force(rb, body_id, c.point, c.normal, sign, k)
            add_force(rb, body_id, c.point, e1, sign, n_c + k)
            add_force(rb, body_id, c.point, e2, sign, 2 * n_c + k)

    # Scaled loads contribute lambda * F. Fixed loads and self-weight go on the right-hand side as -F.
    for ld in scaled:
        r_b = row_of[ld.body]
        r = ld.point - bodies[ld.body].centre
        A[r_b:r_b + 3, lam] += ld.force
        A[r_b + 3:r_b + 6, lam] += np.cross(r, ld.force)
    rhs_loads = list(loads)
    for body in movable:
        rb = row_of[body.id]
        weight = np.array([0.0, 0.0, -body.mass_kg * GRAVITY_M_S2])
        b[rb:rb + 3] -= weight
    for ld in rhs_loads:
        rb = row_of[ld.body]
        r = ld.point - bodies[ld.body].centre
        b[rb:rb + 3] -= ld.force
        b[rb + 3:rb + 6] -= np.cross(r, ld.force)

    # Every movable body needs at least one contact, otherwise it is unsupported.
    for body in movable:
        touching = [c for c in contacts if body.id in (c.upper, c.lower)]
        if not touching:
            return Solution("INFEASIBLE", None, False,
                            f"Body {body.id} has no modelled supporting contact; no equilibrium exists.",
                            compute_ms=(time.perf_counter() - t0) * 1000)

    # Inequalities: friction diamond per contact, and optional compressive limit per contact.
    ub_rows, ub_b, ub_names = [], [], []
    for k, c in enumerate(contacts):
        for sx, sy, label in ((1, 1, "+x+y"), (1, -1, "+x-y"), (-1, 1, "-x+y"), (-1, -1, "-x-y")):
            row = np.zeros(n_var)
            row[n_c + k] = sx
            row[2 * n_c + k] = sy
            row[k] = -c.mu
            ub_rows.append(row)
            ub_b.append(0.0)
            ub_names.append(f"friction[{c.id}] {label}")
    # Middle-third bearing rule per interface: resultant of its normal forces within [centre - w/6, centre + w/6].
    spans: dict[str, list[int]] = {}
    for k, c in enumerate(contacts):
        spans.setdefault(c.group or c.id, []).append(k)
    for g, members in spans.items():
        if len(members) < 2:
            continue
        pts = np.array([contacts[k].point[:2] for k in members])
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        if np.all(hi - lo <= 1e-12):
            continue
        for axis in (0, 1):
            third = (hi[axis] - lo[axis]) / 6.0
            centre = (hi[axis] + lo[axis]) / 2.0
            low_b, high_b = centre - third, centre + third
            row_lo = np.zeros(n_var)
            row_hi = np.zeros(n_var)
            for k in members:
                x = contacts[k].point[axis]
                row_lo[k] = -(x - low_b)   # sum f (x - low) >= 0
                row_hi[k] = (x - high_b)   # sum f (x - high) <= 0
            ub_rows.append(row_lo)
            ub_b.append(0.0)
            ub_names.append(f"middle_third[{g}] low axis{axis}")
            ub_rows.append(row_hi)
            ub_b.append(0.0)
            ub_names.append(f"middle_third[{g}] high axis{axis}")

    # One compressive limit per interface (group): the sum of its points' normal forces is bounded.
    groups: dict[str, list[int]] = {}
    for k, c in enumerate(contacts):
        groups.setdefault(c.group or c.id, []).append(k)
    for g, members in groups.items():
        f_max = contacts[members[0]].f_max
        if f_max is None:
            continue
        row = np.zeros(n_var)
        row[members] = 1.0
        ub_rows.append(row)
        ub_b.append(f_max)
        ub_names.append(f"compressive_limit[{g}]")
    A_ub = np.array(ub_rows) if ub_rows else None
    b_ub = np.array(ub_b) if ub_rows else None

    # Row-scale equality rows so force (N) and moment (N*m) rows are comparable for the solver.
    scale = np.maximum(np.abs(A).max(axis=1), 1e-12)
    A_s = A / scale[:, None]
    b_s = b / scale

    bounds = [(0.0, None)] * n_c + [(None, None)] * (2 * n_c) + [(0.0, None)]

    # Self-weight-only feasibility (lambda fixed to zero).
    bounds_zero = list(bounds)
    bounds_zero[lam] = (0.0, 0.0)
    feas = linprog(np.zeros(n_var), A_ub=A_ub, b_ub=b_ub, A_eq=A_s, b_eq=b_s, bounds=bounds_zero, method="highs")
    self_weight_feasible = feas.status == 0

    c_obj = np.zeros(n_var)
    c_obj[lam] = -1.0
    res = linprog(c_obj, A_ub=A_ub, b_ub=b_ub, A_eq=A_s, b_eq=b_s, bounds=bounds, method="highs")
    elapsed = (time.perf_counter() - t0) * 1000

    code_map = {2: "INFEASIBLE", 3: "UNBOUNDED"}
    if res.status in code_map:
        status = code_map[res.status]
        msg = ("No load multiplier >= 0 satisfies equilibrium with the declared constraints."
               if status == "INFEASIBLE" else
               "The multiplier is unbounded under the declared constraints. No finite modelled limit exists; "
               "a compressive contact limit or other constraint would be needed to bound it.")
        return Solution(status, None, self_weight_feasible, msg, solver_status_code=res.status,
                        solver_message=res.message, compute_ms=elapsed)
    if res.status != 0 or res.x is None:
        return Solution("NOT_COMPUTABLE", None, self_weight_feasible,
                        f"Solver did not return a valid solution (status {res.status}).",
                        solver_status_code=res.status, solver_message=res.message, compute_ms=elapsed)

    x = res.x
    residual = A @ x - b  # unscaled residual
    f_part = residual.reshape(-1, 6)[:, :3]
    m_part = residual.reshape(-1, 6)[:, 3:]
    applied_force = max(1.0, float(sum(np.linalg.norm(ld.force) for ld in loads + scaled)) +
                        sum(body.mass_kg * GRAVITY_M_S2 for body in movable))
    applied_moment = max(1.0, float(sum(np.linalg.norm(np.cross(ld.point - bodies[ld.body].centre, ld.force))
                                        for ld in loads + scaled)) + 1.0)
    res_force = float(np.abs(f_part).max()) if f_part.size else 0.0
    res_moment = float(np.abs(m_part).max()) if m_part.size else 0.0
    valid = res_force <= RESIDUAL_TOL_REL * applied_force and res_moment <= RESIDUAL_TOL_REL * applied_moment

    if not valid:
        return Solution("NUMERICAL_INVALID", None, self_weight_feasible,
                        "The solver's residuals exceed tolerance. The result is rejected, not reported.",
                        residual_force_N=res_force, residual_moment_Nm=res_moment, residual_valid=False,
                        solver_status_code=res.status, solver_message=res.message, compute_ms=elapsed)

    f_active_tol = ACTIVE_TOL_REL * applied_force
    slack = np.asarray(res.slack) if getattr(res, "slack", None) is not None else np.zeros(len(ub_b))
    # Friction and compressive rows count as limits only where the contact carries load. A zero-force contact
    # satisfies its friction rows trivially; that is not a sliding limit.
    loaded = {c.id: x[k] > f_active_tol for k, c in enumerate(contacts)}
    active = []
    for i, name in enumerate(ub_names):
        if slack[i] > f_active_tol:
            continue
        if name.startswith("compressive_limit") or name.startswith("middle_third"):
            active.append(name)  # a group limit is active only when its total is at the limit, so it carries load
            continue
        contact_id = name[name.index("[") + 1:name.index("]")]
        if loaded.get(contact_id, False):
            active.append(name)
    for k, c in enumerate(contacts):
        if x[k] <= f_active_tol:
            active.append(f"unilateral[{c.id}] (contact separating)")

    reactions = []
    for k, c in enumerate(contacts):
        f_k = float(x[k])
        t = np.array([x[n_c + k], x[2 * n_c + k]])
        util = None
        if f_k > f_active_tol and c.mu > 0:
            util = float(np.hypot(*t) / (c.mu * f_k))
        reactions.append({
            "contact_id": c.id, "group": c.group or c.id, "upper": c.upper, "lower": c.lower, "point_m": c.point.tolist(),
            "normal_force_N": f_k, "tangential_N": t.tolist(),
            "friction_utilisation": util,
            "compressive_limit_N": c.f_max,
            "carries_load": f_k > f_active_tol,
        })

    if any(a.startswith("compressive_limit") for a in active):
        mode = "COMPRESSIVE_CONTACT_LIMIT"
    elif any(a.startswith("middle_third") for a in active):
        mode = "BEARING_RESULTANT_LIMIT"
    elif any("friction" in a for a in active):
        mode = "SLIDING_FRICTION_LIMIT"
    elif any("unilateral" in a for a in active):
        mode = "CONTACT_SEPARATION"
    else:
        mode = "NO_ACTIVE_CONSTRAINT"

    return Solution(
        status="OK", multiplier=float(x[lam]), self_weight_feasible=self_weight_feasible,
        message="Bounded rigid-block equilibrium solved.", contact_forces=reactions,
        active_constraints=active, limiting_mode=mode, residual_force_N=res_force,
        residual_moment_Nm=res_moment, residual_valid=True, solver_status_code=res.status,
        solver_message=res.message, compute_ms=elapsed,
    )


def engine_info() -> dict:
    return {"name": "scipy.optimize.linprog (HiGHS)", "scipy_version": scipy.__version__,
            "formulation": "bounded rigid-block LP: force and moment equilibrium, unilateral contacts, "
                           "inscribed-diamond friction, optional compressive limits",
            "version": ENGINE_VERSION, "gravity_m_s2": GRAVITY_M_S2,
            "residual_tolerance_relative": RESIDUAL_TOL_REL}
