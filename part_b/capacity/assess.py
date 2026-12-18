"""Structural assessment: geometric checks, load cases, FoS per failure mode, shoring.

Layers (SYSTEM_ARCHITECTURE / brief section 8):
1. Geometric stability: centre of mass vs support polygon, vertical support present.
2. Rigid-body simulation: PyBullet settle and removal (part_b.physics, via the worker).
3. Equilibrium LP (part_b.capacity.lp): lambda_max for the live load. OpenSeesPy FEM is
   UNAVAILABLE: rubble blocks have no valid beam/truss/frame idealisation and no sourced
   material properties here.
4. Material: concrete strength only if supplied with a source; otherwise UNKNOWN.

FoS is reported per failure mode and never mixed. ``target_status`` is TARGET_MET only when
every relevant mode was assessed with measured/sourced inputs and the governing FoS >= 2.0.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence

import numpy as np

from part_b.capacity.lp import LAMBDA_CAP, PointLoad, Support, solve
from part_b.scenes.common import rounded
from part_b.scenes.geometry import box_corners, points_in_box, quat_to_matrix

RESCUER_MASS_KG = 200.0
G = 9.81
FOS_TARGET = 2.0


@dataclass
class LoadCase:
    block_id: str
    mass_kg: float = RESCUER_MASS_KG
    point: Optional[List[float]] = None      # default: centre of the block's top face
    patch_m: float = 0.5                     # ASSUMPTION: rescuer + kit footprint, square
    direction: List[float] = field(default_factory=lambda: [0.0, 0.0, -1.0])
    load_type: str = "static"
    load_id: str = "LC-RESCUER-200KG"

    @property
    def magnitude_n(self) -> float:
        return self.mass_kg * G


@dataclass
class Material:
    sigma_c_pa: Optional[float] = None       # concrete compressive strength for bearing
    source: Optional[str] = None
    status: str = "UNKNOWN"                  # MEASURED | SOURCED | ASSUMED | UNKNOWN


def _block(scene: dict, block_id: str) -> dict:
    for b in scene["blocks"]:
        if b["id"] == block_id:
            return b
    raise KeyError(f"block {block_id!r} not in scene {scene['scene_id']}")


def face_axis(block: dict, up: bool = True):
    """(axis, sign) of the face with the largest area-weighted upward (or downward) normal.

    Using area x verticality picks the broad face of a steep slab, not its narrow end face.
    """
    R = quat_to_matrix(block["quat"])
    d = np.asarray(block["dims"], float)
    best, best_score = 0, -np.inf
    for a in range(3):
        area = np.prod([d[k] for k in range(3) if k != a])
        for sign in (1.0, -1.0):
            z = sign * R[2, a] * (1.0 if up else -1.0)
            if z * area > best_score:
                best, best_score, best_sign = a, z * area, sign
    return best, best_sign


def top_face_frame(block: dict):
    """Centre of the block's top face (see face_axis) and its in-plane axes."""
    R = quat_to_matrix(block["quat"])
    half = np.asarray(block["dims"], float) / 2.0
    best, sign = face_axis(block, up=True)
    centre = np.asarray(block["pos"], float) + R[:, best] * sign * half[best]
    others = [a for a in range(3) if a != best]
    return centre, R[:, others[0]], R[:, others[1]], half[others]


def load_points(scene: dict, lc: LoadCase) -> List[PointLoad]:
    """Distribute the load over four points at the corners of a square patch on the top face."""
    blk = _block(scene, lc.block_id)
    centre, u, v, half = top_face_frame(blk)
    p0 = np.asarray(lc.point, float) if lc.point is not None else centre
    h = min(lc.patch_m / 2.0, *(half * 0.95))
    d = np.asarray(lc.direction, float)
    f = d / np.linalg.norm(d) * lc.magnitude_n / 4.0
    return [PointLoad(lc.block_id, (p0 + su * h * u + sv * h * v).tolist(), f.tolist())
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _hull(points: np.ndarray) -> np.ndarray:
    pts = sorted(set(map(tuple, np.round(points, 9))))
    if len(pts) < 3:
        return np.array(pts)
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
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


def _signed_margin(p: np.ndarray, hull: np.ndarray) -> float:
    """Distance from p to the hull boundary; positive inside, negative outside."""
    if len(hull) < 3:
        return -float("inf")
    d_min, inside = float("inf"), True
    for i in range(len(hull)):
        a, b = hull[i], hull[(i + 1) % len(hull)]
        e = b - a
        cr = e[0] * (p[1] - a[1]) - e[1] * (p[0] - a[0])
        if cr < 0:
            inside = False
        t = np.clip(np.dot(p - a, e) / np.dot(e, e), 0, 1)
        d_min = min(d_min, float(np.linalg.norm(p - (a + t * e))))
    return d_min if inside else -d_min


def geometric_checks(scene: dict) -> Dict[str, dict]:
    """Layer 1: is each dynamic block's centre of mass over the polygon of its supporting contacts?"""
    out = {}
    for b in scene["blocks"]:
        if b["fixed"]:
            out[b["id"]] = {"status": "FIXED_SUPPORT"}
            continue
        pts = []
        for c in scene.get("contacts", []):
            n = np.asarray(c["normal"], float)
            if c["a"] == b["id"] and -n[2] > 0.5 or c["b"] == b["id"] and n[2] > 0.5:
                pts += [v[:2] for v in c["vertices"]]
        com = np.asarray(b["pos"], float)[:2]
        if not pts:
            out[b["id"]] = {"status": "NO_VERTICAL_SUPPORT", "com_margin_m": None}
            continue
        margin = _signed_margin(com, _hull(np.asarray(pts)))
        out[b["id"]] = {"status": "COM_OVER_SUPPORT" if margin >= 0 else "COM_OUTSIDE_SUPPORT",
                        "com_margin_m": margin}
    return out


def _mode_from_lp(r, label: str) -> dict:
    if r.status == "DEAD_LOAD_INADMISSIBLE":
        return {"mode": label, "status": "ASSESSED", "fos": 0.0,
                "note": "no admissible equilibrium even without the rescuer: the configuration is not stable under these assumptions"}
    if r.status != "ADMISSIBLE":
        return {"mode": label, "status": "NOT_ASSESSABLE", "fos": None, "note": r.message}
    return {"mode": label, "status": "ASSESSED", "fos": r.lambda_max, "capped": r.capped,
            "note": (f"no mechanism found up to lambda = {LAMBDA_CAP:g}; reported as >= {LAMBDA_CAP:g}"
                     if r.capped else "largest admissible live-load factor")}


def target_status(modes: List[dict], material: Material, rigid_assumptions: bool = True) -> dict:
    assessed = [m for m in modes if m["status"] == "ASSESSED" and m["fos"] is not None]
    missing = [m["mode"] for m in modes if m["status"] != "ASSESSED"]
    governing = min(assessed, key=lambda m: m["fos"]) if assessed else None
    gov = governing["fos"] if governing else None
    conditional = None if gov is None else ("TARGET_MET" if gov >= FOS_TARGET else "TARGET_NOT_MET")
    if gov is not None and gov < FOS_TARGET:
        status, why = "TARGET_NOT_MET", f"governing FoS {gov:.2f} < {FOS_TARGET} ({governing['mode']})"
    elif missing:
        status, why = "NOT_ASSESSABLE", "not assessed: " + ", ".join(missing)
    elif material.status not in ("MEASURED", "SOURCED"):
        status, why = "NOT_ASSESSABLE", f"material strength is {material.status}, not measured or sourced"
    else:
        status, why = conditional, f"governing FoS {gov:.2f} ({governing['mode']})"
    return {"target": FOS_TARGET, "target_status": status, "reason": why,
            "governing_mode": governing["mode"] if governing else None, "governing_fos": gov,
            "conditional_status_if_assumptions_hold": conditional}


def assess(scene: dict, lc: LoadCase, mu: float = 0.7, material: Optional[Material] = None,
           supports: Sequence[Support] = (), keystones: Optional[dict] = None) -> dict:
    material = material or Material()
    loads = load_points(scene, lc)
    rigid = solve(scene, loads, supports, mu=mu)
    modes = [_mode_from_lp(rigid, "rigid_equilibrium (sliding + tipping, LP)")]
    if material.sigma_c_pa is not None:
        modes.append(_mode_from_lp(solve(scene, loads, supports, mu=mu, sigma_c_pa=material.sigma_c_pa),
                                   "contact_bearing (LP with crushing caps)"))
    else:
        modes.append({"mode": "contact_bearing", "status": "NOT_ASSESSABLE", "fos": None,
                      "note": "no measured or sourced concrete strength"})
    for s in supports:
        if s.cap_n is None:
            modes.append({"mode": f"prop_capacity ({s.id})", "status": "NOT_ASSESSABLE", "fos": None,
                          "note": "no sourced prop capacity"})
    modes.append({"mode": "fem_member_check", "status": "UNAVAILABLE", "fos": None,
                  "note": "no valid beam/truss/frame idealisation for these rubble blocks (OpenSeesPy not used)"})
    ts = target_status([m for m in modes if m["status"] != "UNAVAILABLE"], material)
    # forces at the actual load (lambda = 1) for display, if admissible
    shown = solve(scene, [PointLoad(p.block, p.point, p.force) for p in loads], supports, mu=mu)
    geo = geometric_checks(scene)
    kmap = {r["removed_block_id"]: r for r in (keystones or {}).get("blocks", [])}
    blocks = []
    for b in scene["blocks"]:
        g = geo.get(b["id"], {})
        k = kmap.get(b["id"])
        if k is not None:
            risk, basis = k["risk"], f"removal test: {k['label']}"
        elif g.get("status") in ("COM_OUTSIDE_SUPPORT", "NO_VERTICAL_SUPPORT"):
            risk, basis = "AMBER", f"geometric check: {g['status']}"
        else:
            risk, basis = "UNKNOWN", "no removal test run"
        blocks.append({"id": b["id"], "risk": risk, "basis": basis, "geometric": g,
                       "loaded": b["id"] == lc.block_id})
    forces = []
    for f in shown.contact_forces if shown.status == "ADMISSIBLE" else []:
        mag = float(np.linalg.norm(f["force_on_b_N"]))
        if mag > 1.0:
            forces.append({"id": f["contact"], "pos": f["point"], "dir": (np.asarray(f["force_on_b_N"]) / mag).tolist(),
                           "magnitude_n": mag, "between": [f["a"], f["b"]]})
    critical = max(shown.contact_forces, key=lambda f: f["friction_utilisation"], default=None) \
        if shown.status == "ADMISSIBLE" else None
    return rounded({
        "status": "OK",
        "scene_id": scene["scene_id"],
        "load_case": {**asdict(lc), "magnitude_n": lc.magnitude_n,
                      "distribution": "4 equal point loads at the corners of the patch on the top face"},
        "rescuer": {"mass_kg": lc.mass_kg, "load_n": lc.magnitude_n, "block_id": lc.block_id},
        "fos_modes": modes,
        **ts,
        "lambda_max": modes[0]["fos"],
        "lambda_capped": bool(modes[0].get("capped")),
        "blocks": blocks,
        "forces": forces,
        "critical_contact": None if critical is None else
            {"contact": critical["contact"], "between": [critical["a"], critical["b"]],
             "friction_utilisation": critical["friction_utilisation"]},
        "parameters": [
            {"name": "geometry", "status": "SYNTHETIC" if scene.get("generator") else "IMPORTED"},
            {"name": "density", "value": 2400, "unit": "kg/m3", "status": "ASSUMED"},
            {"name": "friction mu", "value": mu, "status": "ASSUMED"},
            {"name": "line-contact width", "value": 0.05, "unit": "m", "status": "ASSUMED"},
            {"name": "concrete strength", "value": material.sigma_c_pa, "unit": "Pa",
             "status": material.status, "source": material.source},
            {"name": "rescuer patch", "value": lc.patch_m, "unit": "m", "status": "ASSUMED"},
        ],
        "assumptions": [
            "rigid blocks; contact forces only at contact-polygon vertices; no tension",
            "Coulomb friction linearised (inscribed pyramid); static LP is not a strict lower bound with non-associative friction",
            "static load; no dynamic amplification",
        ],
        "provenance": {"tag": "SIMULATION-DERIVED", "method": "rigid-block equilibrium LP (SciPy HiGHS)"},
        "disclaimer": "Computational result under stated assumptions; not a field structural assessment.",
    })


# ---------------- shoring ----------------

def prop_candidates(scene: dict, block_id: str, grid: int = 3, plate_m: float = 0.15,
                    min_height_m: float = 0.3) -> List[dict]:
    """Vertical props from the floor to points on the underside of ``block_id`` with a clear line."""
    blk = _block(scene, block_id)
    R = quat_to_matrix(blk["quat"])
    half = np.asarray(blk["dims"], float) / 2.0
    axis, sign = face_axis(blk, up=False)                   # underside face
    others = [a for a in range(3) if a != axis]
    out = []
    fr = np.linspace(-0.6, 0.6, grid)
    for i, s1 in enumerate(fr):
        for j, s2 in enumerate(fr):
            local = np.zeros(3)
            local[axis] = sign * half[axis]
            local[others[0]] = s1 * half[others[0]]
            local[others[1]] = s2 * half[others[1]]
            top = np.asarray(blk["pos"], float) + R @ local
            if top[2] < min_height_m:
                continue
            seg = np.array([[top[0], top[1], z] for z in np.linspace(0.02, top[2] - 0.02, 25)])
            clear = all(not points_in_box(seg, o["pos"], o["dims"], o["quat"], tol=plate_m / 2.0).any()
                        for o in scene["blocks"] if o["id"] != block_id)
            if not clear:
                continue
            u, v = R[:, others[0]], R[:, others[1]]
            h = plate_m / 2.0
            plate = [(top + a * h * u + b * h * v).tolist() for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            out.append({"id": f"PROP-{block_id}-{i}{j}", "block_id": block_id, "base": [top[0], top[1], 0.0],
                        "top": top.tolist(), "length_m": float(top[2]), "plate": plate,
                        "normal_into_block": (-sign * R[:, axis]).tolist(), "orientation": "vertical"})
    return out


def prop_as_support(p: dict, cap_n: Optional[float] = None) -> Support:
    return Support(p["id"], p["block_id"], p["plate"], p["normal_into_block"], cap_n)


def prop_as_block(p: dict, side: float = 0.15) -> dict:
    """A fixed box for the PyBullet re-run (props are idealised as rigid, fixed to the floor)."""
    from part_b.scenes.common import make_block

    h = p["length_m"]
    return make_block(p["id"], "prop", [side, side, h], [p["base"][0], p["base"][1], h / 2.0], [0, 0, 0, 1], fixed=True)
