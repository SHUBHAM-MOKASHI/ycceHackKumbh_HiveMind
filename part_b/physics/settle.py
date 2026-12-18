"""Settle a generated scene under gravity in PyBullet and extract the contact graph.

Procedure (fixed, recorded in the output):

1. DIRECT client, gravity -9.81 m/s^2, fixed timestep dt, fixed solver iterations,
   deterministic overlapping pairs. Ground = static plane z = 0. Fixed blocks have mass 0.
2. Every block: friction mu (ASSUMPTION, same for all surfaces), restitution 0, no
   rolling or spinning friction. Masses come from scene.json (density x volume).
3. Step until every dynamic block has linear speed < v_tol and angular speed < w_tol
   continuously for hold_s (CONVERGED), or until max_s (TIMEOUT), or until a block leaves
   the scene bounds by more than bounds_margin (LEFT_BOUNDS).
4. Contacts: after settling, step a few more times and take the union of PyBullet
   contact points per body pair within contact_tol. Per pair: mean normal, polygon =
   2D convex hull of the points on the contact plane, area. Fewer than 3 distinct points
   gives an area contact; points along a line (edge on face) give a LINE contact of
   true length x an ASSUMED width; a single spot gives a POINT contact. Line and point
   contacts are flagged ``approx_patch`` with ``assumed_width_m``.

Normal convention: contact ``normal`` points FROM block ``a`` INTO block ``b``
(IMPLEMENTATION_PLAN.md §4.1). PyBullet's contactNormalOnB points from B to A, so it is
negated.

The output is a new scene ("<scene_id>-settled-<hash8>"). If any block moved more than
truth_tol, the generator's analytic cavity truth no longer describes the settled
geometry, and the scene says so (``truth.valid_after_settle = false``). Nothing is
nudged back into place.
"""

from __future__ import annotations

import copy
import math
from dataclasses import asdict, dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

from part_b.scenes.common import params_hash, rounded
from part_b.scenes.geometry import box_corners

try:
    import pybullet as pb
except ImportError as exc:  # pragma: no cover - environment dependent
    pb = None
    _IMPORT_ERROR = exc


@dataclass(frozen=True)
class SettleParams:
    dt: float = 1.0 / 240.0
    solver_iterations: int = 100
    gravity: float = 9.81
    mu: float = 0.7                 # ASSUMPTION: concrete-on-concrete friction, to be swept 0.5-0.9
    restitution: float = 0.0
    v_tol: float = 1e-3             # m/s
    w_tol: float = 1e-2             # rad/s
    hold_s: float = 1.0
    max_s: float = 10.0
    bounds_margin: float = 2.0      # m beyond the scene bounds
    contact_tol: float = 2e-3       # m, contactDistance threshold
    contact_extra_steps: int = 10
    approx_patch_side: float = 0.05 # m, ASSUMED bearing width for line/point contacts
    thin_contact_m: float = 0.005   # extent below which a contact is treated as a line or point
    truth_tol: float = 0.01         # m; above this the analytic truth is marked invalid


def _require_pybullet() -> None:
    if pb is None:
        raise RuntimeError(
            "pybullet is not importable in this environment. On Windows install it from "
            f"conda-forge (no PyPI wheel). Original error: {_IMPORT_ERROR}"
        )


def _hull_2d(points: np.ndarray) -> np.ndarray:
    pts = sorted(set(map(tuple, np.round(points, 9))))
    if len(pts) < 3:
        return np.array(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return np.array(lower[:-1] + upper[:-1])


def _polygon_area(poly: np.ndarray) -> float:
    if len(poly) < 3:
        return 0.0
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _tangent_basis(normal: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    helper = np.array([1.0, 0.0, 0.0]) if abs(normal[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    t1 = np.cross(normal, helper)
    t1 /= np.linalg.norm(t1)
    return t1, np.cross(normal, t1)


def _contact_polygon(points: np.ndarray, normal: np.ndarray, side: float, thin: float) -> dict:
    """Classify a contact as area, line or point and build its polygon.

    PyBullet reports points, not patches. An edge resting on a face (a slab tip on the
    floor, a slab on a wall's top edge) gives points along a line: its true area is not
    known from rigid geometry. Line and point contacts therefore get an ASSUMED width
    (``side``) and are flagged, never silently given ~0 or an arbitrary area.
    """
    t1, t2 = _tangent_basis(normal)
    origin = points.mean(axis=0)
    uv = np.column_stack([(points - origin) @ t1, (points - origin) @ t2])
    if len(uv) >= 2:
        _, _, axes = np.linalg.svd(uv - uv.mean(axis=0), full_matrices=False)
        extents = np.ptp((uv - uv.mean(axis=0)) @ axes.T, axis=0)
        major = axes[0]
        length = float(extents[0])
        width = float(extents[1]) if len(extents) > 1 else 0.0
    else:
        major, length, width = np.array([1.0, 0.0]), 0.0, 0.0
    to_world = lambda pts: [list(origin + u * t1 + v * t2) for u, v in pts]
    if length >= thin and width >= thin:
        hull = _hull_2d(uv)
        return {"vertices": to_world(hull), "area": _polygon_area(hull), "contact_type": "area",
                "approx_patch": False, "length_m": length, "assumed_width_m": None}
    center = uv.mean(axis=0) if len(uv) else np.zeros(2)
    minor = np.array([-major[1], major[0]])
    if length >= thin:  # line contact: true length x assumed width
        half_l, half_w = length / 2.0, side / 2.0
        kind, area = "line", length * side
    else:               # point contact: assumed square
        half_l = half_w = side / 2.0
        kind, area = "point", side * side
    rect = [center + sl * half_l * major + sw * half_w * minor for sl, sw in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    return {"vertices": to_world(rect), "area": area, "contact_type": kind, "approx_patch": True,
            "length_m": length, "assumed_width_m": side}


class _World:
    def __init__(self, scene: dict, sp: SettleParams):
        _require_pybullet()
        self.client = pb.connect(pb.DIRECT)
        c = self.client
        pb.resetSimulation(physicsClientId=c)
        pb.setGravity(0, 0, -sp.gravity, physicsClientId=c)
        pb.setPhysicsEngineParameter(
            fixedTimeStep=sp.dt,
            numSolverIterations=sp.solver_iterations,
            numSubSteps=0,
            deterministicOverlappingPairs=1,
            physicsClientId=c,
        )
        plane = pb.createCollisionShape(pb.GEOM_PLANE, physicsClientId=c)
        self.ground = pb.createMultiBody(0, plane, physicsClientId=c)
        self._dyn(self.ground, sp)
        self.body_of: Dict[str, int] = {}
        self.id_of: Dict[int, str] = {self.ground: "ground"}
        for block in scene["blocks"]:
            shape = pb.createCollisionShape(
                pb.GEOM_BOX, halfExtents=[d / 2.0 for d in block["dims"]], physicsClientId=c
            )
            mass = 0.0 if block["fixed"] else float(block["mass"])
            body = pb.createMultiBody(
                mass, shape, basePosition=block["pos"], baseOrientation=block["quat"], physicsClientId=c
            )
            self._dyn(body, sp)
            self.body_of[block["id"]] = body
            self.id_of[body] = block["id"]
        self.dynamic = [self.body_of[b["id"]] for b in scene["blocks"] if not b["fixed"]]

    def _dyn(self, body: int, sp: SettleParams) -> None:
        pb.changeDynamics(
            body, -1, lateralFriction=sp.mu, restitution=sp.restitution,
            rollingFriction=0.0, spinningFriction=0.0, physicsClientId=self.client,
        )

    def step(self) -> None:
        pb.stepSimulation(physicsClientId=self.client)

    def speeds(self) -> Tuple[float, float]:
        v = w = 0.0
        for body in self.dynamic:
            lin, ang = pb.getBaseVelocity(body, physicsClientId=self.client)
            v = max(v, float(np.linalg.norm(lin)))
            w = max(w, float(np.linalg.norm(ang)))
        return v, w

    def pose(self, block_id: str) -> Tuple[List[float], List[float]]:
        pos, quat = pb.getBasePositionAndOrientation(self.body_of[block_id], physicsClientId=self.client)
        return list(pos), list(quat)

    def close(self) -> None:
        pb.disconnect(physicsClientId=self.client)


def settle(scene: dict, params: Optional[SettleParams] = None) -> dict:
    """Return a new, settled scene dict. The input scene is not modified."""
    sp = params or SettleParams()
    world = _World(scene, sp)
    try:
        lo = np.array(scene["bounds"]["min"]) - sp.bounds_margin
        hi = np.array(scene["bounds"]["max"]) + sp.bounds_margin
        hold_steps = int(round(sp.hold_s / sp.dt))
        max_steps = int(round(sp.max_s / sp.dt))
        quiet, steps, status = 0, 0, "TIMEOUT"
        max_v = max_w = 0.0
        if not world.dynamic:
            status = "CONVERGED"
        while world.dynamic and steps < max_steps:
            world.step()
            steps += 1
            max_v, max_w = world.speeds()
            quiet = quiet + 1 if (max_v < sp.v_tol and max_w < sp.w_tol) else 0
            if steps % 24 == 0:
                for body in world.dynamic:
                    pos, _ = pb.getBasePositionAndOrientation(body, physicsClientId=world.client)
                    if np.any(np.array(pos) < lo) or np.any(np.array(pos) > hi):
                        status = "LEFT_BOUNDS"
                        break
                if status == "LEFT_BOUNDS":
                    break
            if quiet >= hold_steps:
                status = "CONVERGED"
                break

        settled = copy.deepcopy(scene)
        moves: Dict[str, float] = {}
        for block in settled["blocks"]:
            if block["fixed"]:
                continue
            pos, quat = world.pose(block["id"])
            before = box_corners(block["pos"], block["dims"], block["quat"])
            after = box_corners(pos, block["dims"], quat)
            moves[block["id"]] = float(np.max(np.linalg.norm(after - before, axis=1)))
            block["pos"], block["quat"] = pos, quat

        contacts = _extract_contacts(world, sp)
    finally:
        world.close()

    sp_dict = asdict(sp)
    max_move = max(moves.values()) if moves else 0.0
    settled["scene_id"] = f"{scene['scene_id']}-settled-{params_hash(sp_dict)}"
    settled["settled_from"] = scene["scene_id"]
    settled["contacts"] = contacts
    settled["settle"] = {
        "status": status,
        "engine": "pybullet",
        "engine_api": pb.getAPIVersion() if pb else None,
        "steps": steps,
        "t_s": steps * sp.dt,
        "final_max_linear_speed_mps": max_v,
        "final_max_angular_speed_radps": max_w,
        "block_max_corner_displacement_m": moves,
        "max_corner_displacement_m": max_move,
        "params": sp_dict,
        "label_source": "SIMULATION-DERIVED",
    }
    truth = settled.get("truth")
    if isinstance(truth, dict):
        truth["valid_after_settle"] = max_move <= sp.truth_tol
        truth["settle_note"] = (
            "analytic truth refers to the generated configuration; settling moved blocks by "
            f"up to {max_move:.4f} m (tolerance {sp.truth_tol} m)"
        )
    settled.setdefault("assumptions", []).append(
        f"settle: friction mu={sp.mu} on all surfaces (ASSUMPTION), restitution {sp.restitution}, "
        f"dt={sp.dt:.6f} s, {sp.solver_iterations} solver iterations"
    )
    settled["provenance"] = {**settled.get("provenance", {}), "settle_tag": "SIMULATION-DERIVED"}
    return rounded(settled)


def _extract_contacts(world: _World, sp: SettleParams) -> List[dict]:
    pairs: Dict[Tuple[int, int], Dict] = {}
    for _ in range(sp.contact_extra_steps + 1):
        for point in pb.getContactPoints(physicsClientId=world.client):
            body_a, body_b = point[1], point[2]
            if body_a == body_b or body_a not in world.id_of or body_b not in world.id_of:
                continue
            if point[8] > sp.contact_tol:
                continue
            # normal from A into B (PyBullet's contactNormalOnB points from B to A)
            normal = -np.array(point[7])
            pos_on_b = np.array(point[6])
            key = (body_a, body_b)
            if (body_b, body_a) in pairs:  # keep one orientation per pair
                key, normal = (body_b, body_a), -normal
            entry = pairs.setdefault(key, {"points": [], "normals": [], "force": 0.0, "n": 0})
            entry["points"].append(pos_on_b)
            entry["normals"].append(normal)
            entry["force"] += float(point[9])
            entry["n"] += 1
        world.step()

    contacts = []
    for (body_a, body_b), entry in sorted(pairs.items(), key=lambda kv: (world.id_of[kv[0][0]], world.id_of[kv[0][1]])):
        a, b = world.id_of[body_a], world.id_of[body_b]
        if a == "ground":  # ground is always side b
            a, b = b, a
            entry["normals"] = [-n for n in entry["normals"]]
        normal = np.mean(entry["normals"], axis=0)
        normal /= np.linalg.norm(normal)
        points = np.array(entry["points"])
        patch = _contact_polygon(points, normal, sp.approx_patch_side, sp.thin_contact_m)
        contacts.append({
            "id": f"c{len(contacts)}",
            "a": a,
            "b": b,
            "normal": list(normal),
            **patch,
            "mu": sp.mu,
            "n_points": len(points),
            "mean_normal_force_N": entry["force"] / (sp.contact_extra_steps + 1),
        })
    return contacts


def main(argv: Optional[List[str]] = None) -> int:
    import argparse
    import json
    import os

    from part_b.scenes.common import canonical_json

    parser = argparse.ArgumentParser(description="Settle a scene.json in PyBullet.")
    parser.add_argument("--scene", required=True)
    parser.add_argument("--out", default=None, help="default: scene_settled.json next to the input")
    parser.add_argument("--mu", type=float, default=SettleParams.mu)
    parser.add_argument("--dt", type=float, default=SettleParams.dt)
    parser.add_argument("--max-s", type=float, default=SettleParams.max_s)
    args = parser.parse_args(argv)
    with open(args.scene, encoding="utf-8") as handle:
        scene = json.load(handle)
    result = settle(scene, SettleParams(mu=args.mu, dt=args.dt, max_s=args.max_s))
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.scene)), "scene_settled.json")
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_json(result))
    s = result["settle"]
    print(json.dumps({
        "scene_id": result["scene_id"], "status": s["status"], "t_s": round(s["t_s"], 3),
        "max_corner_displacement_m": round(s["max_corner_displacement_m"], 4),
        "contacts": len(result["contacts"]),
        "approx_patches": sum(c["approx_patch"] for c in result["contacts"]),
        "truth_valid_after_settle": result.get("truth", {}).get("valid_after_settle"),
        "out": out,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
