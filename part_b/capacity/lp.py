"""Rigid-block equilibrium LP (lower-bound limit analysis, SciPy HiGHS).

Model (stated, not hidden):

* Blocks are rigid. Fixed blocks and the ground are supports and need no equilibrium.
* Each contact transmits forces only at its polygon vertices. At vertex k:
  F_k = fn_k n + ft1_k t1 + ft2_k t2 with fn_k >= 0 (no tension).
* Friction: inscribed pyramid |ft1|, |ft2| <= (mu / sqrt 2) fn (conservative linearisation
  of Coulomb's cone). mu is an ASSUMPTION unless supplied with a source.
* Contact normal n points from block a INTO block b, so a compression fn pushes b along +n
  and a along -n.
* Every dynamic block satisfies force and moment equilibrium under its weight (dead load,
  factor 1) plus lambda times the live load.
* Optional bearing caps: fn_k <= sigma_c * A_contact / n_vertices (needs a material strength).
* lambda_max is the largest live-load factor with an admissible force field.

Limitation: with non-associative (Coulomb) friction, the static LP is not a strict lower
bound on the collapse load; results are labelled accordingly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np
from scipy.optimize import linprog

LAMBDA_CAP = 1000.0
G = 9.81


@dataclass
class PointLoad:
    block: str
    point: Sequence[float]
    force: Sequence[float]          # N, world frame (the live load, multiplied by lambda)


@dataclass
class Support:
    """An added support (e.g. a prop head) acting on ``block`` with outward normal into the block."""
    id: str
    block: str
    vertices: List[Sequence[float]]
    normal_into_block: Sequence[float]
    cap_n: Optional[float] = None    # total compression capacity, if known


@dataclass
class LPResult:
    status: str                      # ADMISSIBLE | DEAD_LOAD_INADMISSIBLE | ERROR
    lambda_max: Optional[float]
    capped: bool = False
    message: str = ""
    contact_forces: List[dict] = field(default_factory=list)
    blocks_in_equilibrium: List[str] = field(default_factory=list)


def _basis(n: np.ndarray):
    h = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    t1 = np.cross(n, h)
    t1 /= np.linalg.norm(t1)
    return t1, np.cross(n, t1)


def solve(scene: dict, loads: Iterable[PointLoad] = (), supports: Iterable[Support] = (),
          removed: Iterable[str] = (), mu: float = 0.7, sigma_c_pa: Optional[float] = None,
          maximize: bool = True) -> LPResult:
    removed = set(removed)
    blocks = {b["id"]: b for b in scene["blocks"] if b["id"] not in removed}
    dynamic = [bid for bid, b in blocks.items() if not b["fixed"]]
    dyn_index = {bid: i for i, bid in enumerate(dynamic)}
    if not dynamic:
        return LPResult("ADMISSIBLE", None, message="no dynamic blocks")

    # contact vertices: (owner_a, owner_b, point, n, cap, contact_id)
    verts = []
    for c in scene.get("contacts", []):
        if c["a"] in removed or c["b"] in removed:
            continue
        n = np.asarray(c["normal"], float)
        cap = None
        if sigma_c_pa is not None:
            cap = sigma_c_pa * float(c["area"]) / len(c["vertices"])
        for v in c["vertices"]:
            verts.append((c["a"], c["b"], np.asarray(v, float), n, cap, c["id"]))
    for s in supports:
        if s.block in removed:
            continue
        n = np.asarray(s.normal_into_block, float)
        n = n / np.linalg.norm(n)
        cap = None if s.cap_n is None else s.cap_n / len(s.vertices)
        for v in s.vertices:
            verts.append((s.id, s.block, np.asarray(v, float), n, cap, s.id))

    nv = len(verts)
    nvar = 3 * nv + 1                              # (fn, ft1, ft2) per vertex, then lambda
    lam = 3 * nv
    A_eq = np.zeros((6 * len(dynamic), nvar))
    b_eq = np.zeros(6 * len(dynamic))
    k_mu = mu / np.sqrt(2.0)
    A_ub, b_ub = [], []
    bounds = []
    for k, (a, b, p, n, cap, _) in enumerate(verts):
        t1, t2 = _basis(n)
        dirs = (n, t1, t2)
        for owner, sign in ((b, +1.0), (a, -1.0)):
            if owner not in dyn_index:
                continue
            i = dyn_index[owner]
            c_i = np.asarray(blocks[owner]["pos"], float)
            r = p - c_i
            for j, d in enumerate(dirs):
                f = sign * d
                A_eq[6 * i:6 * i + 3, 3 * k + j] += f
                A_eq[6 * i + 3:6 * i + 6, 3 * k + j] += np.cross(r, f)
        bounds += [(0.0, cap), (None, None), (None, None)]
        for j in (1, 2):                           # |ft| <= k_mu fn
            for s_ in (1.0, -1.0):
                row = np.zeros(nvar)
                row[3 * k + j] = s_
                row[3 * k] = -k_mu
                A_ub.append(row)
                b_ub.append(0.0)
    bounds.append((0.0, LAMBDA_CAP if maximize else 0.0))

    # weight (dead load) on the right-hand side; live load on the lambda column
    for bid in dynamic:
        i = dyn_index[bid]
        w = np.array([0.0, 0.0, -G * float(blocks[bid]["mass"])])
        b_eq[6 * i:6 * i + 3] -= w                 # sum(contact) + W + lam L = 0
    for ld in loads:
        if ld.block not in dyn_index:
            continue                               # load on a support: carried directly
        i = dyn_index[ld.block]
        f = np.asarray(ld.force, float)
        r = np.asarray(ld.point, float) - np.asarray(blocks[ld.block]["pos"], float)
        A_eq[6 * i:6 * i + 3, lam] += f
        A_eq[6 * i + 3:6 * i + 6, lam] += np.cross(r, f)

    c = np.zeros(nvar)
    c[lam] = -1.0 if maximize else 0.0
    res = linprog(c, A_ub=np.array(A_ub) if A_ub else None, b_ub=np.array(b_ub) if b_ub else None,
                  A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if res.status == 2:
        return LPResult("DEAD_LOAD_INADMISSIBLE", None,
                        message="no admissible force field even without the live load")
    if res.status != 0:
        return LPResult("ERROR", None, message=res.message)
    x = res.x
    lam_v = float(x[lam]) if maximize else 0.0
    forces: Dict[str, dict] = {}
    for k, (a, b, p, n, cap, cid) in enumerate(verts):
        t1, t2 = _basis(n)
        F = x[3 * k] * n + x[3 * k + 1] * t1 + x[3 * k + 2] * t2
        e = forces.setdefault(cid, {"contact": cid, "a": a, "b": b, "fn_N": 0.0, "force_on_b_N": np.zeros(3),
                                    "points": [], "friction_utilisation": 0.0})
        e["fn_N"] += float(x[3 * k])
        e["force_on_b_N"] = e["force_on_b_N"] + F
        e["points"].append(p)
        if x[3 * k] > 1e-6:
            util = max(abs(x[3 * k + 1]), abs(x[3 * k + 2])) / (k_mu * x[3 * k])
            e["friction_utilisation"] = max(e["friction_utilisation"], float(util))
    out = []
    for e in forces.values():
        out.append({"contact": e["contact"], "a": e["a"], "b": e["b"], "fn_N": e["fn_N"],
                    "force_on_b_N": e["force_on_b_N"].tolist(),
                    "point": np.mean(e["points"], axis=0).tolist(),
                    "friction_utilisation": e["friction_utilisation"]})
    return LPResult("ADMISSIBLE", lam_v, capped=bool(maximize and lam_v >= LAMBDA_CAP - 1e-6),
                    contact_forces=out, blocks_in_equilibrium=dynamic)
