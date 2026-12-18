"""Parametric V-shape and A-frame collapse scenes with analytic void ground truth.

Interpretation (PROJECT_UNDERSTANDING.md §7.1, to be confirmed with the judges):

* ``mode="v"``: a floor slab has failed near mid-span. Each half still bears on the top
  edge of an outer wall at height H and slopes down toward the middle. The potentially
  survivable voids are the triangular prisms between each wall, the floor and the
  underside of the slab, i.e. next to the walls, not at the bottom of the V.
* ``mode="a_frame"``: the inverse. Both halves bear on a central support of height H and
  slope down toward the outside. The voids are on both sides of the central support.

The two modes are one parametric family, so the cavity is never placed by assumption:
it follows from where the slabs are. Whether a void is survivable or reachable is not
decided here.

Coordinates: metres, z up, floor z = 0, x across the span, y along the walls.

Ground truth is ANALYTIC and refers to the generated (pre-settle) configuration. The
generator does not check static stability. That is the PyBullet settle step's job, and a
scene that does not settle must be reported, not adjusted.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, fields
from typing import Dict, List, Optional

import numpy as np

from part_b.scenes.common import (
    CONCRETE_DENSITY_KG_M3,
    FRAME,
    SCHEMA_VERSION,
    SceneError,
    make_block,
    rounded,
    scenario_id,
)
from part_b.scenes.geometry import boxes_overlap, box_corners, points_in_box, quat_about_axis

GENERATOR_VERSION = 1
MODES = ("v", "a_frame")
END_WALLS = ("none", "both")
FLOOR_TOL = 1e-9


@dataclass(frozen=True)
class VShapeParams:
    mode: str = "v"
    span_m: float = 6.0                  # clear distance between outer wall faces
    depth_m: float = 4.0                 # room length along y (wall length)
    storey_height_m: float = 3.0         # height of the slab bearing edge above the floor
    wall_thickness_m: float = 0.25
    slab_thickness_m: float = 0.20
    bearing_m: float = 0.15              # slab length beyond the support edge
    gap_m: float = 0.50                  # V: gap between underside tips (must exceed ~2*t*sin(theta),
                                         # or the upper tip corners collide); A-frame: tip to outer boundary
    theta_left_deg: Optional[float] = None   # None: tip exactly reaches the floor at the gap
    theta_right_deg: Optional[float] = None
    slab_offset_y_m: float = 0.0         # relative displacement of the right slab along y
    end_walls: str = "none"              # "both" closes the prism ends (no end openings)
    debris_count: int = 0
    debris_size_min_m: float = 0.15
    debris_size_max_m: float = 0.50

    def validate(self) -> None:
        if self.mode not in MODES:
            raise SceneError(f"mode must be one of {MODES}, got {self.mode!r}")
        if self.end_walls not in END_WALLS:
            raise SceneError(f"end_walls must be one of {END_WALLS}, got {self.end_walls!r}")
        for name in ("span_m", "depth_m", "storey_height_m", "wall_thickness_m", "slab_thickness_m"):
            if getattr(self, name) <= 0:
                raise SceneError(f"{name} must be > 0")
        if self.bearing_m < 0 or self.gap_m < 0:
            raise SceneError("bearing_m and gap_m must be >= 0")
        if self.slab_thickness_m >= self.storey_height_m:
            raise SceneError("slab_thickness_m must be smaller than storey_height_m")
        for name in ("theta_left_deg", "theta_right_deg"):
            value = getattr(self, name)
            if value is not None and not 0.0 < value < 90.0:
                raise SceneError(f"{name} must be in (0, 90) degrees, got {value}")
        if self.debris_count < 0:
            raise SceneError("debris_count must be >= 0")
        if not 0 < self.debris_size_min_m <= self.debris_size_max_m:
            raise SceneError("need 0 < debris_size_min_m <= debris_size_max_m")
        if self.end_walls == "both" and self.slab_offset_y_m != 0.0:
            raise SceneError("slab_offset_y_m must be 0 when end_walls='both' (the slab would cut the end wall)")
        if self.available_run_m() <= 0:
            raise SceneError("span too small for the gap and support thickness")

    def available_run_m(self) -> float:
        """Horizontal distance from the support edge to the tip limit set by the gap."""
        if self.mode == "v":
            return self.span_m / 2.0 - self.gap_m / 2.0
        return self.span_m / 2.0 - self.wall_thickness_m / 2.0 - self.gap_m


def _slab(side: str, p: VShapeParams, theta_deg: Optional[float], y0: float) -> dict:
    """One inclined slab bearing on a support edge; returns block + analytic cavity data."""
    d = (1 if side == "left" else -1) if p.mode == "v" else (-1 if side == "left" else 1)
    if p.mode == "v":
        xc = -p.span_m / 2.0 if side == "left" else p.span_m / 2.0
    else:
        xc = -p.wall_thickness_m / 2.0 if side == "left" else p.wall_thickness_m / 2.0
    H = p.storey_height_m
    run = p.available_run_m()
    if theta_deg is None:
        theta = math.atan2(H, run)
        theta_source = "derived: tip reaches the floor at the gap"
    else:
        theta = math.radians(theta_deg)
        theta_source = "parameter"
    z_tip = H - run * math.tan(theta)
    if z_tip < -FLOOR_TOL:
        # The slab cannot pass through the floor: the tip lands earlier and the gap widens.
        run = H / math.tan(theta)
        z_tip = 0.0
    z_tip = max(z_tip, 0.0)
    tip_on_floor = z_tip <= FLOOR_TOL

    u = np.array([d * math.cos(theta), 0.0, -math.sin(theta)])
    n = np.array([d * math.sin(theta), 0.0, math.cos(theta)])
    corner = np.array([xc, y0, H])
    underside_len = run / math.cos(theta)
    length = underside_len + p.bearing_m
    center = corner + u * ((underside_len - p.bearing_m) / 2.0) + n * (p.slab_thickness_m / 2.0)
    quat = quat_about_axis([0.0, 1.0, 0.0], d * theta)
    block = make_block(
        f"slab_{side}", "slab", [length, p.depth_m, p.slab_thickness_m], center, quat, fixed=False
    )
    tip_x = xc + d * run
    return {
        "block": block,
        "side": side,
        "direction": d,
        "support_x": xc,
        "theta_rad": theta,
        "theta_source": theta_source,
        "run": run,
        "tip_x": tip_x,
        "z_tip": z_tip,
        "tip_on_floor": tip_on_floor,
        "y_range": (y0 - p.depth_m / 2.0, y0 + p.depth_m / 2.0),
    }


def _supports(p: VShapeParams) -> List[dict]:
    H, tw, D = p.storey_height_m, p.wall_thickness_m, p.depth_m
    identity = [0.0, 0.0, 0.0, 1.0]
    blocks = []
    if p.mode == "v":
        for side, sign in (("left", -1), ("right", 1)):
            x = sign * (p.span_m / 2.0 + tw / 2.0)
            blocks.append(make_block(f"wall_{side}", "wall", [tw, D, H], [x, 0.0, H / 2.0], identity, fixed=True))
        x_extent = p.span_m + 2 * tw
    else:
        blocks.append(make_block("support_center", "wall", [tw, D, H], [0.0, 0.0, H / 2.0], identity, fixed=True))
        x_extent = p.span_m
    if p.end_walls == "both":
        for side, sign in (("front", -1), ("back", 1)):
            y = sign * (D / 2.0 + tw / 2.0)
            blocks.append(make_block(f"end_wall_{side}", "wall", [x_extent, tw, H], [0.0, y, H / 2.0], identity, fixed=True))
    return blocks


def _cavity_truth(s: dict, p: VShapeParams, cavity_id: str) -> dict:
    H, d, xc, run, z_tip = p.storey_height_m, s["direction"], s["support_x"], s["run"], s["z_tip"]
    y_lo = max(s["y_range"][0], -p.depth_m / 2.0)
    y_hi = min(s["y_range"][1], p.depth_m / 2.0)
    length_y = max(0.0, y_hi - y_lo)
    if s["tip_on_floor"]:
        section = [[xc, 0.0], [xc, H], [xc + d * run, 0.0]]
        area = 0.5 * run * H
        hyp = math.hypot(run, H)
        inscribed = run * H / (run + H + hyp)
        centroid_xz = [xc + d * run / 3.0, H / 3.0]
        enclosure = "triangle_closed_at_floor"
    else:
        section = [[xc, 0.0], [xc, H], [xc + d * run, z_tip], [xc + d * run, 0.0]]
        area = 0.5 * run * (H + z_tip)
        inscribed = None  # trapezoid open on one side; computed from voxels later
        centroid_xz = None
        enclosure = "open_side_under_hanging_tip"
    return {
        "id": cavity_id,
        "bounded_by": [s["block"]["id"], "floor", "support"],
        "section_xz": section,
        "y_range": [y_lo, y_hi],
        "section_area_m2": area,
        "volume_m3": area * length_y,
        "max_height_m": H,
        "base_width_m": run,
        "section_inscribed_radius_m": inscribed,
        "centroid": None if centroid_xz is None else [centroid_xz[0], (y_lo + y_hi) / 2.0, centroid_xz[1]],
        "enclosure": enclosure,
        "method": "analytic",
    }


def _opening_truth(cavity: dict, p: VShapeParams, s: dict) -> List[dict]:
    openings = []
    if p.end_walls == "none":
        for end, y in (("front", cavity["y_range"][0]), ("back", cavity["y_range"][1])):
            openings.append({
                "id": f"{cavity['id']}_{end}",
                "cavity": cavity["id"],
                "plane": "y",
                "position": y,
                "normal": [0.0, -1.0 if end == "front" else 1.0, 0.0],
                "section_xz": cavity["section_xz"],
                "width_m": cavity["base_width_m"],
                "height_m": cavity["max_height_m"],
                "inscribed_radius_m": cavity["section_inscribed_radius_m"],
            })
    if not s["tip_on_floor"]:
        openings.append({
            "id": f"{cavity['id']}_side",
            "cavity": cavity["id"],
            "plane": "x",
            "position": s["tip_x"],
            "normal": [float(s["direction"]), 0.0, 0.0],
            "width_m": cavity["y_range"][1] - cavity["y_range"][0],
            "height_m": s["z_tip"],
            "inscribed_radius_m": None,
        })
    return openings


def _place_debris(p: VShapeParams, rng: np.random.Generator, occupied: List[dict]) -> List[dict]:
    debris: List[dict] = []
    x_half = p.span_m / 2.0
    attempts = 0
    while len(debris) < p.debris_count and attempts < 200 * max(1, p.debris_count):
        attempts += 1
        dims = rng.uniform(p.debris_size_min_m, p.debris_size_max_m, size=3)
        yaw = rng.uniform(0.0, math.pi)
        pos = [rng.uniform(-x_half, x_half), rng.uniform(-p.depth_m / 2.0, p.depth_m / 2.0), dims[2] / 2.0]
        candidate = make_block(f"debris_{len(debris):02d}", "debris", dims, pos,
                               quat_about_axis([0, 0, 1], yaw), fixed=False)
        if np.any(np.abs(box_corners(pos, dims, candidate["quat"])[:, 0]) > x_half + 1e-9):
            continue  # stay inside the room
        if any(boxes_overlap(candidate, other) for other in occupied + debris):
            continue
        debris.append(candidate)
    return debris


def _debris_in_cavity(cavity: dict, debris: List[dict], step: float = 0.02) -> float:
    """Volume of debris inside a cavity, by grid sampling (numerical, step reported)."""
    if not debris or cavity["section_area_m2"] <= 0:
        return 0.0
    sec = np.array(cavity["section_xz"])
    xs = np.arange(sec[:, 0].min() + step / 2, sec[:, 0].max(), step)
    zs = np.arange(step / 2, sec[:, 1].max(), step)
    ys = np.arange(cavity["y_range"][0] + step / 2, cavity["y_range"][1], step)
    X, Z = np.meshgrid(xs, zs, indexing="ij")
    inside = _in_polygon(np.stack([X.ravel(), Z.ravel()], 1), sec)
    pts_xz = np.stack([X.ravel(), Z.ravel()], 1)[inside]
    total = 0
    for y in ys:
        pts = np.column_stack([pts_xz[:, 0], np.full(len(pts_xz), y), pts_xz[:, 1]])
        hit = np.zeros(len(pts), dtype=bool)
        for block in debris:
            hit |= points_in_box(pts, block["pos"], block["dims"], block["quat"])
        total += int(hit.sum())
    return total * step ** 3


def _in_polygon(points: np.ndarray, polygon: np.ndarray) -> np.ndarray:
    """Even-odd rule point-in-polygon for 2D points."""
    x, y = points[:, 0], points[:, 1]
    inside = np.zeros(len(points), dtype=bool)
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        crosses = (y1 > y) != (y2 > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            x_at = (x2 - x1) * (y - y1) / (y2 - y1) + x1
        inside ^= crosses & (x < x_at)
    return inside


def generate(params: Optional[Dict] = None, seed: int = 0) -> dict:
    """Build a scene.json dictionary. Deterministic for a given (params, seed)."""
    allowed = {f.name for f in fields(VShapeParams)}
    unknown = set(params or {}) - allowed
    if unknown:
        raise SceneError(f"unknown parameters: {sorted(unknown)}")
    p = VShapeParams(**(params or {}))
    p.validate()
    rng = np.random.default_rng(seed)

    supports = _supports(p)
    slabs = [
        _slab("left", p, p.theta_left_deg, 0.0),
        _slab("right", p, p.theta_right_deg, p.slab_offset_y_m),
    ]
    blocks = supports + [s["block"] for s in slabs]
    for i, a in enumerate(blocks):
        if min(box_corners(a["pos"], a["dims"], a["quat"])[:, 2]) < -1e-7:
            raise SceneError(f"{a['id']} penetrates the floor")
        for b in blocks[i + 1:]:
            if boxes_overlap(a, b, tol=1e-7):
                raise SceneError(f"{a['id']} overlaps {b['id']}: increase gap_m or change angles")
    debris = _place_debris(p, rng, blocks)
    blocks += debris

    cavities, openings = [], []
    for k, s in enumerate(slabs):
        cavity = _cavity_truth(s, p, f"cavity_{s['side']}")
        inside = _debris_in_cavity(cavity, debris)
        cavity["debris_volume_m3"] = inside
        cavity["free_volume_m3"] = cavity["volume_m3"] - inside
        cavity["debris_method"] = "grid sampling, 0.02 m" if debris else "no debris"
        cavities.append(cavity)
        openings += _opening_truth(cavity, p, s)

    all_corners = np.vstack([box_corners(b["pos"], b["dims"], b["quat"]) for b in blocks])
    params_dict = asdict(p)
    collapse_type = "v_shape" if p.mode == "v" else "a_frame"
    scene = {
        "schema_version": SCHEMA_VERSION,
        "scene_id": scenario_id(collapse_type, GENERATOR_VERSION, seed, params_dict),
        "seed": seed,
        "units": "m",
        "frame": FRAME,
        "collapse_type": collapse_type,
        "generator": {"name": "part_b.scenes.v_shape", "version": GENERATOR_VERSION, "params": params_dict, "seed": seed},
        "bounds": {"min": [*all_corners[:, :2].min(0), 0.0], "max": list(all_corners.max(0))},
        "blocks": blocks,
        "contacts": [],
        "settle": {"status": "NOT_RUN", "reason": "initial generated configuration; static stability not checked"},
        "observation": {"method": "none", "scan_origins": []},
        "entry_hint": None if not openings else _opening_center(openings[0], cavities),
        "sensors": [],
        "slabs": [
            {
                "block": s["block"]["id"],
                "theta_deg": math.degrees(s["theta_rad"]),
                "theta_source": s["theta_source"],
                "run_m": s["run"],
                "tip_height_m": s["z_tip"],
                "tip_on_floor": s["tip_on_floor"],
            }
            for s in slabs
        ],
        "debris_requested": p.debris_count,
        "debris_placed": len(debris),
        "truth": {
            "label_source": "SYNTHETIC-BENCH: analytic generator geometry, pre-settle",
            "cavities": cavities,
            "openings": openings,
            "keystones": None,
            "note": "Geometric voids only. Survivability, reachability and stability are not asserted.",
        },
        "assumptions": [
            f"concrete density {CONCRETE_DENSITY_KG_M3:.0f} kg/m3 (ASSUMPTION)",
            "walls and central support are fixed boundary blocks",
            "slabs are rigid boxes; slab breakage, rebar and crushing are not modelled",
            "slab bears on the support edge only (line contact)",
        ],
        "provenance": {"tag": "SYNTHETIC-BENCH", "seed": seed},
    }
    return rounded(scene)


def _opening_center(opening: dict, cavities: List[dict]) -> List[float]:
    if opening["plane"] == "y":
        sec = np.array(opening["section_xz"])
        return [float(sec[:, 0].mean()), float(opening["position"]), float(sec[:, 1].mean())]
    cavity = next(c for c in cavities if c["id"] == opening["cavity"])
    return [float(opening["position"]), float(sum(cavity["y_range"]) / 2.0), float(opening["height_m"] / 2.0)]


def sample_params(rng: np.random.Generator, mode: str = "v") -> Dict:
    """Random but bounded parameter set for variation sweeps (ranges are stored with the scene)."""
    params = {
        "mode": mode,
        "span_m": float(rng.uniform(5.0, 8.0)),
        "depth_m": float(rng.uniform(3.0, 6.0)),
        "storey_height_m": float(rng.uniform(2.8, 3.5)),
        "slab_thickness_m": float(rng.uniform(0.15, 0.25)),
        "gap_m": float(rng.uniform(0.6, 1.2)),
        "slab_offset_y_m": float(rng.uniform(-0.3, 0.3)),
        "debris_count": int(rng.integers(0, 9)),
    }
    base = math.degrees(math.atan2(params["storey_height_m"], VShapeParams(**params).available_run_m()))
    if rng.random() < 0.5:  # half of the scenes use a perturbed angle: hanging tip or shortened run
        params["theta_left_deg"] = float(base + rng.uniform(-6.0, 6.0))
        params["theta_right_deg"] = float(base + rng.uniform(-6.0, 6.0))
    return params
