"""Import external geometry as a Part B box-block scene.

Supported inputs (numpy only; no new dependencies):
* block JSON   ``{"blocks": [{"id", "dims", "pos", "quat", "fixed"?, "role"?, "density_kg_m3"?}]}``
* triangle meshes: OBJ (text), STL (ASCII or binary), PLY (ASCII or binary little-endian)
  -> one oriented box per connected component;
* point clouds: XYZ / CSV (x,y,z per line) or vertex-only PLY -> DBSCAN clusters -> one box each.
GLB/GLTF and other formats are read only if ``trimesh`` is installed; otherwise refused.

Every block of a mesh or point-cloud import is an APPROXIMATION of the input shape by its
oriented bounding box. The fill ratio (component volume / box volume, meshes only) is reported per
block and low values are flagged. Interpenetrating boxes are reported (the PyBullet settle step
pushes them apart and records how far blocks moved). Nothing about materials is known from
geometry: density defaults to an ASSUMED concrete value and material status is UNKNOWN.

Frame: z-up, metres. ``up_axis="y"`` converts y-up files (common for OBJ/GLB). The lowest point
becomes z = 0 (ground); a flat, wide bottom component can be treated as the ground and dropped.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import struct
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from part_b.scenes.common import CONCRETE_DENSITY_KG_M3, SceneError, make_block, rounded
from part_b.scenes.geometry import box_corners, quat_to_matrix

MESH_FORMATS = ("obj", "stl", "ply")
CLOUD_FORMATS = ("xyz", "csv", "ply_points")
IMPORT_SCHEMA_VERSION = "1.0"


@dataclass
class ImportParams:
    up_axis: str = "z"                 # "z" or "y" (y-up files are rotated to z-up)
    scale: float = 1.0                 # file units -> metres
    drop_ground: bool = True           # drop a flat, wide component at the bottom
    ground_tol_m: float = 0.05
    ground_max_thickness_m: float = 0.3   # a bottom component thinner than this and wide is ground
    fixed_ids: List[str] = field(default_factory=list)
    fix_ground_contact: bool = False   # mark blocks touching the ground as fixed supports
    density_kg_m3: float = CONCRETE_DENSITY_KG_M3
    min_block_m: float = 0.05          # components smaller than this in any box dimension are dropped
    cluster_eps_m: float = 0.15        # point clouds: DBSCAN neighbourhood
    cluster_min_points: int = 10
    low_fill_ratio: float = 0.6


# ---------------------------------------------------------------- readers

def _read_obj(data: bytes) -> Tuple[np.ndarray, np.ndarray]:
    verts, faces = [], []
    for line in data.decode("utf-8", errors="replace").splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] == "v" and len(parts) >= 4:
            verts.append([float(p) for p in parts[1:4]])
        elif parts[0] == "f" and len(parts) >= 4:
            idx = []
            for p in parts[1:]:
                k = int(p.split("/")[0])
                idx.append(k - 1 if k > 0 else len(verts) + k)
            for i in range(1, len(idx) - 1):          # fan-triangulate polygons
                faces.append([idx[0], idx[i], idx[i + 1]])
    return np.asarray(verts, float).reshape(-1, 3), np.asarray(faces, int).reshape(-1, 3)


def _read_stl(data: bytes) -> Tuple[np.ndarray, np.ndarray]:
    if len(data) >= 84:
        n = struct.unpack("<I", data[80:84])[0]
        if 84 + 50 * n == len(data):                 # binary STL
            rec = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                                count=n, offset=84)
            tri = rec["v"].astype(float).reshape(-1, 3)
            return tri, np.arange(len(tri)).reshape(-1, 3)
    text = data.decode("utf-8", errors="replace")
    pts = [[float(x) for x in m.groups()] for m in
           re.finditer(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", text)]
    if not pts or len(pts) % 3:
        raise SceneError("STL: no triangles found (neither binary nor ASCII)")
    tri = np.asarray(pts, float)
    return tri, np.arange(len(tri)).reshape(-1, 3)


def _read_ply(data: bytes) -> Tuple[np.ndarray, np.ndarray]:
    end = data.find(b"end_header")
    if not data.startswith(b"ply") or end < 0:
        raise SceneError("PLY: missing header")
    header = data[:end].decode("ascii", errors="replace").splitlines()
    body = data[data.index(b"\n", end) + 1:]
    fmt = next((l.split()[1] for l in header if l.startswith("format")), "ascii")
    elements, cur = [], None
    for l in header:
        p = l.split()
        if p and p[0] == "element":
            cur = {"name": p[1], "count": int(p[2]), "props": []}
            elements.append(cur)
        elif p and p[0] == "property" and cur is not None:
            cur["props"].append(p[1:])
    types = {"char": "i1", "uchar": "u1", "short": "i2", "ushort": "u2", "int": "i4", "uint": "u4",
             "float": "f4", "double": "f8", "int8": "i1", "uint8": "u1", "int16": "i2", "uint16": "u2",
             "int32": "i4", "uint32": "u4", "float32": "f4", "float64": "f8"}
    verts = np.zeros((0, 3)); faces = []
    if fmt == "ascii":
        lines = body.decode("ascii", errors="replace").splitlines()
        pos = 0
        for el in elements:
            rows = lines[pos:pos + el["count"]]; pos += el["count"]
            if el["name"] == "vertex":
                names = [p[-1] for p in el["props"]]
                ix = [names.index(c) for c in ("x", "y", "z")]
                verts = np.asarray([[float(r.split()[i]) for i in ix] for r in rows], float).reshape(-1, 3)
            elif el["name"] == "face":
                for r in rows:
                    v = [int(x) for x in r.split()]
                    idx = v[1:1 + v[0]]
                    faces += [[idx[0], idx[i], idx[i + 1]] for i in range(1, len(idx) - 1)]
    elif fmt == "binary_little_endian":
        off = 0
        for el in elements:
            if el["name"] == "vertex":
                dt = np.dtype([(p[-1], "<" + types[p[0]]) for p in el["props"]])
                arr = np.frombuffer(body, dtype=dt, count=el["count"], offset=off)
                off += dt.itemsize * el["count"]
                verts = np.stack([arr["x"], arr["y"], arr["z"]], axis=1).astype(float)
            elif el["name"] == "face":
                (_, cnt_t, idx_t, *_), = [p for p in el["props"] if p[0] == "list"]
                ct, it = np.dtype("<" + types[cnt_t]), np.dtype("<" + types[idx_t])
                for _ in range(el["count"]):
                    k = int(np.frombuffer(body, ct, 1, off)[0]); off += ct.itemsize
                    idx = np.frombuffer(body, it, k, off).astype(int); off += it.itemsize * k
                    faces += [[idx[0], idx[i], idx[i + 1]] for i in range(1, k - 1)]
            else:
                raise SceneError(f"PLY: unsupported element '{el['name']}' in binary file")
    else:
        raise SceneError(f"PLY: unsupported format {fmt}")
    return verts, np.asarray(faces, int).reshape(-1, 3)


def _read_cloud(data: bytes) -> np.ndarray:
    pts = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        parts = re.split(r"[,\s;]+", line.strip())
        try:
            pts.append([float(p) for p in parts[:3]])
        except ValueError:
            continue                                   # header or comment line
    arr = np.asarray([p for p in pts if len(p) == 3], float)
    if len(arr) == 0:
        raise SceneError("point cloud: no x y z rows found")
    return arr


# ---------------------------------------------------------------- geometry

def matrix_to_quat(r: np.ndarray) -> List[float]:
    """Rotation matrix -> quaternion [x, y, z, w]."""
    t = np.trace(r)
    if t > 0:
        s = np.sqrt(t + 1.0) * 2
        q = [(r[2, 1] - r[1, 2]) / s, (r[0, 2] - r[2, 0]) / s, (r[1, 0] - r[0, 1]) / s, 0.25 * s]
    else:
        i = int(np.argmax(np.diag(r)))
        j, k = (i + 1) % 3, (i + 2) % 3
        s = np.sqrt(1.0 + r[i, i] - r[j, j] - r[k, k]) * 2
        q = [0.0, 0.0, 0.0, (r[k, j] - r[j, k]) / s]
        q[i] = 0.25 * s
        q[j] = (r[j, i] + r[i, j]) / s
        q[k] = (r[k, i] + r[i, k]) / s
    q = np.asarray(q) / np.linalg.norm(q)
    return (q if q[3] >= 0 else -q).tolist()


def _orthonormal(a1: np.ndarray, a2: np.ndarray) -> np.ndarray:
    a1 = a1 / np.linalg.norm(a1)
    a2 = a2 - (a2 @ a1) * a1
    a2 /= np.linalg.norm(a2)
    r = np.stack([a1, a2, np.cross(a1, a2)], axis=1)
    return r


def obb_from_mesh(verts: np.ndarray, faces: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Box axes from area-weighted face normals (exact for box-like meshes), PCA fallback."""
    tri = verts[faces]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = np.linalg.norm(n, axis=1)
    ok = area > 1e-12
    r = None
    if ok.sum() >= 2:
        un = n[ok] / area[ok, None]
        # cluster directions up to sign: greedy by area
        dirs, weights = [], []
        for v, w in sorted(zip(un, area[ok]), key=lambda t: -t[1]):
            for k, d in enumerate(dirs):
                if abs(v @ d) > 0.98:
                    weights[k] += w
                    break
            else:
                dirs.append(v); weights.append(w)
        order = np.argsort(weights)[::-1]
        a1 = dirs[order[0]]
        a2 = next((dirs[k] for k in order[1:] if abs(dirs[k] @ a1) < 0.2), None)
        if a2 is not None:
            r = _orthonormal(a1, a2)
    used = verts[np.unique(faces)]          # only this component's vertices
    if r is None:
        return obb_from_points(used)
    return _fit_in_frame(used, r)


def obb_from_points(points: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Smaller of two boxes: upright at the minimum-footprint yaw (gravity is known for scans),
    and PCA-aligned (for tilted parts). PCA alone is ambiguous when two spreads are equal."""
    candidates = [_fit_in_frame(points, _upright_frame(points))]
    c = points - points.mean(axis=0)
    _, v = np.linalg.eigh(np.cov(c.T) + 1e-12 * np.eye(3))
    candidates.append(_fit_in_frame(points, v[:, ::-1].copy()))
    return min(candidates, key=lambda t: float(np.prod(t[1])))


def _upright_frame(points: np.ndarray) -> np.ndarray:
    """z-up frame whose x axis gives the minimum-area footprint rectangle (rotating calipers)."""
    from scipy.spatial import ConvexHull

    xy = points[:, :2]
    try:
        hull = xy[ConvexHull(xy).vertices]
    except Exception:                 # degenerate footprint (collinear points)
        hull = xy
    best, best_area = 0.0, np.inf
    edges = np.diff(np.vstack([hull, hull[:1]]), axis=0)
    for e in edges:
        if np.linalg.norm(e) < 1e-12:
            continue
        a = np.arctan2(e[1], e[0])
        rot = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        loc = hull @ rot.T
        area = np.ptp(loc[:, 0]) * np.ptp(loc[:, 1])
        if area < best_area:
            best, best_area = a, area
    x = np.array([np.cos(best), np.sin(best), 0.0])
    return _orthonormal(x, np.array([-x[1], x[0], 0.0]))


def _fit_in_frame(points: np.ndarray, r: np.ndarray):
    if np.linalg.det(r) < 0:
        r[:, 2] *= -1
    local = points @ r
    lo, hi = local.min(axis=0), local.max(axis=0)
    center = r @ ((lo + hi) / 2.0)
    return center, hi - lo, r


def mesh_volume(verts: np.ndarray, faces: np.ndarray) -> Optional[float]:
    """Enclosed volume by the divergence theorem; None if the mesh is visibly open."""
    tri = verts[faces]
    vol = np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum() / 6.0
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    closed = bool(np.all(counts == 2))
    return abs(float(vol)) if closed else None


def _weld(verts: np.ndarray, faces: np.ndarray, tol: float = 1e-6):
    key = np.round(verts / tol).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    newv = np.zeros((inv.max() + 1, 3))
    newv[inv] = verts
    return newv, inv[faces]


def mesh_components(verts: np.ndarray, faces: np.ndarray) -> List[np.ndarray]:
    """Face-index arrays of connected components (faces sharing a welded vertex)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    nv = len(verts)
    rows = np.repeat(np.arange(len(faces)), 3)
    m = coo_matrix((np.ones(len(rows)), (rows, faces.ravel())), shape=(len(faces), nv)).tocsr()
    adj = (m.T @ m)          # vertex-vertex via shared faces
    _, labels = connected_components(adj, directed=False)
    face_lab = labels[faces[:, 0]]
    comps = [np.where(face_lab == k)[0] for k in np.unique(face_lab)]
    return sorted(comps, key=lambda c: int(c.min()))       # file order -> predictable block ids


def penetration(a: dict, b: dict) -> float:
    """Smallest SAT overlap between two oriented boxes (0 if separated or touching)."""
    ra, rb = quat_to_matrix(a["quat"]), quat_to_matrix(b["quat"])
    ha, hb = np.asarray(a["dims"]) / 2.0, np.asarray(b["dims"]) / 2.0
    t = np.asarray(b["pos"]) - np.asarray(a["pos"])
    axes = [ra[:, i] for i in range(3)] + [rb[:, i] for i in range(3)]
    for i in range(3):
        for j in range(3):
            c = np.cross(ra[:, i], rb[:, j])
            if np.linalg.norm(c) > 1e-9:
                axes.append(c / np.linalg.norm(c))
    depth = np.inf
    for ax in axes:
        o = np.sum(ha * np.abs(ra.T @ ax)) + np.sum(hb * np.abs(rb.T @ ax)) - abs(t @ ax)
        if o <= 1e-6:
            return 0.0
        depth = min(depth, o)
    return float(depth)


# ---------------------------------------------------------------- main entry

def _to_z_up(p: np.ndarray, up_axis: str) -> np.ndarray:
    if up_axis == "z":
        return p
    if up_axis == "y":                       # (x, y, z)_y-up -> (x, -z, y)_z-up
        return np.stack([p[:, 0], -p[:, 2], p[:, 1]], axis=1)
    raise SceneError(f"up_axis must be 'z' or 'y', got {up_axis!r}")


def detect_format(filename: str, data: bytes) -> str:
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if ext == "json":
        return "json"
    if ext == "ply":
        head = data[:2000].decode("ascii", errors="replace")
        return "ply" if re.search(r"element face\s+[1-9]", head) else "ply_points"
    if ext in ("obj", "stl", "xyz", "csv", "txt"):
        return "xyz" if ext == "txt" else ext
    if ext in ("glb", "gltf", "off", "3mf"):
        return "trimesh"
    raise SceneError(f"unsupported file type '.{ext}' (use JSON blocks, OBJ, STL, PLY, XYZ or CSV)")


def import_scene(filename: str, data: bytes, params: Optional[ImportParams] = None) -> dict:
    p = params or ImportParams()
    fmt = detect_format(filename, data)
    sha = hashlib.sha256(data).hexdigest()
    stem = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.splitext(os.path.basename(filename))[0])[:40] or "scene"
    warnings: List[str] = []
    dropped: List[dict] = []
    approx: Dict[str, dict] = {}

    if fmt == "json":
        payload = json.loads(data.decode("utf-8"))
        raw_blocks = payload["blocks"] if isinstance(payload, dict) else payload
        blocks = []
        for i, b in enumerate(raw_blocks):
            try:
                bid = str(b.get("id") or f"block_{i:03d}")
                blk = make_block(bid, b.get("role", "imported"), [v * p.scale for v in b["dims"]],
                                 [v * p.scale for v in b["pos"]], b.get("quat", [0, 0, 0, 1]),
                                 fixed=bool(b.get("fixed", False)) or bid in p.fixed_ids,
                                 density=b.get("density_kg_m3", p.density_kg_m3))
            except (KeyError, TypeError) as exc:
                raise SceneError(f"block {i}: needs dims, pos (and optional quat): {exc}") from exc
            blk["geometry_source"] = "imported-blocks"
            blocks.append(blk)
        method = "block list (exact boxes)"
    else:
        if fmt == "trimesh":
            try:
                import trimesh  # optional
            except ImportError as exc:
                raise SceneError("GLB/GLTF/OFF/3MF need the optional 'trimesh' package; export OBJ, STL or PLY instead") from exc
            m = trimesh.load(io.BytesIO(data), file_type=os.path.splitext(filename)[1][1:], force="mesh")
            verts, faces = np.asarray(m.vertices, float), np.asarray(m.faces, int)
            fmt_kind = "mesh"
        elif fmt in MESH_FORMATS:
            verts, faces = {"obj": _read_obj, "stl": _read_stl, "ply": _read_ply}[fmt](data)
            fmt_kind = "mesh"
        else:
            verts = _read_ply(data)[0] if fmt == "ply_points" else _read_cloud(data)
            faces = None
            fmt_kind = "cloud"
        if len(verts) == 0:
            raise SceneError("no geometry found in the file")
        verts = _to_z_up(verts * p.scale, p.up_axis)
        verts[:, 2] -= verts[:, 2].min()                  # lowest point -> ground z = 0

        parts: List[Tuple[np.ndarray, Optional[np.ndarray]]] = []
        if fmt_kind == "mesh":
            if len(faces) == 0:
                raise SceneError("mesh has no faces")
            verts, faces = _weld(verts, faces)
            for comp in mesh_components(verts, faces):
                parts.append((verts, faces[comp]))
            method = "mesh connected components -> oriented bounding boxes (face-normal axes)"
        else:
            from sklearn.cluster import DBSCAN

            labels = DBSCAN(eps=p.cluster_eps_m, min_samples=p.cluster_min_points).fit_predict(verts)
            noise = int((labels < 0).sum())
            if noise:
                warnings.append(f"{noise} of {len(verts)} points not in any cluster (DBSCAN noise), ignored")
            for k in sorted(set(labels) - {-1}):
                parts.append((verts[labels == k], None))
            method = f"point cloud DBSCAN (eps {p.cluster_eps_m} m, min {p.cluster_min_points}) -> PCA oriented boxes"

        footprint = np.ptp(verts[:, 0]) * np.ptp(verts[:, 1])
        blocks = []
        for i, (v, f) in enumerate(parts):
            pts = v[np.unique(f)] if f is not None else v
            center, dims, r = obb_from_mesh(v, f) if f is not None else obb_from_points(pts)
            bid = f"block_{i:03d}"
            if p.drop_ground and pts[:, 2].min() <= p.ground_tol_m and np.ptp(pts[:, 2]) <= p.ground_max_thickness_m \
                    and np.ptp(pts[:, 0]) * np.ptp(pts[:, 1]) > 0.5 * footprint:
                dropped.append({"part": i, "reason": "ground: flat, wide and at the bottom", "dims": dims.tolist()})
                continue
            if dims.min() < p.min_block_m:
                dropped.append({"part": i, "reason": f"thinner than {p.min_block_m} m", "dims": dims.tolist()})
                continue
            blk = make_block(bid, "imported", dims.tolist(), center.tolist(), matrix_to_quat(r),
                             fixed=bid in p.fixed_ids, density=p.density_kg_m3)
            blk["geometry_source"] = f"imported-{fmt_kind}-obb"
            info = {"points": int(len(pts))}
            if f is not None:
                vol = mesh_volume(v, f)
                info["mesh_volume_m3"] = vol
                info["fill_ratio"] = (vol / float(np.prod(dims))) if vol else None
                if vol is None:
                    warnings.append(f"{bid}: mesh component is open; volume and fill ratio unknown")
                elif info["fill_ratio"] < p.low_fill_ratio:
                    warnings.append(f"{bid}: box covers its mesh poorly (fill ratio {info['fill_ratio']:.2f})")
            approx[bid] = info
            blocks.append(blk)

    if not blocks:
        raise SceneError("no usable blocks after import")
    zmin = min(box_corners(b["pos"], b["dims"], b["quat"])[:, 2].min() for b in blocks)
    if zmin < -1e-6 or zmin > p.ground_tol_m:
        for b in blocks:                                # rest the lowest block on the ground
            b["pos"][2] = float(b["pos"][2] - zmin)
    if p.fix_ground_contact:
        for b in blocks:
            if box_corners(b["pos"], b["dims"], b["quat"])[:, 2].min() <= p.ground_tol_m:
                b["fixed"], b["mass"], b["density_kg_m3"] = True, None, None

    overlaps = []
    for i in range(len(blocks)):
        for j in range(i + 1, len(blocks)):
            d = penetration(blocks[i], blocks[j])
            if d > 0.005:
                overlaps.append({"a": blocks[i]["id"], "b": blocks[j]["id"], "depth_m": d})
    if overlaps:
        warnings.append(f"{len(overlaps)} block pairs interpenetrate (max {max(o['depth_m'] for o in overlaps):.3f} m); "
                        "settling will push them apart and report the movement")
    corners = np.vstack([box_corners(b["pos"], b["dims"], b["quat"]) for b in blocks])
    if not any(not b["fixed"] for b in blocks):
        warnings.append("all blocks are fixed; nothing can move in removal or structural checks")

    return rounded({
        "schema_version": IMPORT_SCHEMA_VERSION,
        "scene_id": f"import-{stem}-{sha[:8]}",
        "units": "m",
        "frame": "z-up, ground plane z=0",
        "collapse_type": "imported",
        "generator": {"name": "part_b.scenes.importer", "version": 1, "params": asdict(p)},
        "bounds": {"min": corners.min(axis=0).tolist(), "max": corners.max(axis=0).tolist()},
        "blocks": blocks,
        "contacts": [],
        "settle": {"status": "NOT_RUN", "reason": "imported geometry; static stability not checked"},
        "observation": {"method": "none", "scan_origins": []},
        "truth": None,
        "import": {"filename": os.path.basename(filename), "format": fmt, "sha256": sha, "method": method,
                   "blocks": len(blocks), "dropped": dropped, "approximation": approx, "overlaps": overlaps,
                   "warnings": warnings},
        "assumptions": [
            "each imported part is represented by one rigid box (its oriented bounding box)"
            if fmt != "json" else "blocks taken as given",
            f"density {p.density_kg_m3} kg/m3 for every movable block (ASSUMED; material UNKNOWN)",
            "no ground truth for cavities or keystones: evaluation against truth is not possible",
        ],
        "provenance": {"tag": "IMPORTED", "source_sha256": sha, "format": fmt},
    })
