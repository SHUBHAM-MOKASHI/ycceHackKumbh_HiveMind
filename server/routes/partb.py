"""Part B endpoints: scenes, voids, removal / keystones, structural assessment, shoring, routing.

Physics (PyBullet) runs in the conda env through part_b.physics.client; everything else runs
in-process. Endpoints are plain ``def`` so FastAPI runs them in its worker threads and long
simulations never block the event loop. Results are persisted under data/scenes/<scene_id>/.
Errors are explicit: 404 unknown scene, 422 invalid input, 503 physics env unavailable.
"""

from __future__ import annotations

from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from part_b.physics import client as physics
from server.services import scene_store as store

router = APIRouter(prefix="/api", tags=["part-b"])
G = 9.81


def _err(status: int, reason: str, **extra) -> JSONResponse:
    return JSONResponse(status_code=status, content={"status": "NOT_COMPUTABLE", "reason": reason, **extra})


def _guard(fn):
    """Map known failures to explicit HTTP errors (never a fake success)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except store.SceneNotFound as exc:
            return _err(404, str(exc).strip("'\""))
        except physics.PhysicsUnavailable as exc:
            return _err(503, f"physics simulation unavailable: {exc}")
        except KeyError as exc:
            return _err(422, f"unknown id: {exc}")
        except ValueError as exc:
            return _err(422, str(exc))
    return wrapper


def _ui_blocks(scene: dict, risk: Optional[Dict[str, str]] = None) -> List[dict]:
    return [{"id": b["id"], "dims": b["dims"], "pos": b["pos"], "quat": b["quat"], "role": b.get("role"),
             "fixed": b["fixed"], "mass_kg": b.get("mass"), "material": b.get("material"),
             "risk": (risk or {}).get(b["id"], "UNKNOWN")} for b in scene["blocks"]]


def _risk_map(scene_id: str) -> Dict[str, str]:
    ks = store.load(scene_id, "keystones")
    return {r["removed_block_id"]: r["risk"] for r in (ks or {}).get("blocks", [])}


# ---------------- scenes ----------------

class GenerateRequest(BaseModel):
    type: Literal["v_shape", "a_frame"] = "v_shape"
    seed: int = Field(42, ge=0, le=1_000_000)
    params: Dict[str, float | int | str | None] = Field(default_factory=dict)


@router.get("/scenes")
def get_scenes():
    return {"scenes": store.list_scenes()}


@router.post("/scenes/generate")
@_guard
def post_generate(req: GenerateRequest):
    from part_b.scenes import registry

    scene = registry.generate(req.type, dict(req.params), req.seed)
    settled = physics.run_job({"op": "settle", "scene": scene}, timeout_s=120)
    sid = settled["scene_id"]
    store.save(sid, "scene", scene)
    store.save(sid, "settled", settled)
    return _scene_payload(settled)


def _scene_payload(s: dict) -> dict:
    return {"status": "OK", "scene_id": s["scene_id"], "collapse_type": s.get("collapse_type"),
            "settle": s.get("settle"), "blocks": _ui_blocks(s, _risk_map(s["scene_id"])),
            "contacts": [{k: c[k] for k in ("id", "a", "b", "normal", "contact_type", "area", "approx_patch")}
                         for c in s.get("contacts", [])],
            "truth_valid_after_settle": (s.get("truth") or {}).get("valid_after_settle"),
            "source": s.get("source", "generated"), "provenance": s.get("provenance")}


MAX_IMPORT_BYTES = 50 * 1024 * 1024


@router.post("/scenes/import")
@_guard
def post_import(
    file: UploadFile = File(...),
    up_axis: Literal["z", "y"] = Form("z"),
    scale: float = Form(1.0),
    fixed_ids: str = Form(""),
    fix_ground_contact: bool = Form(False),
    drop_ground: bool = Form(True),
    settle: bool = Form(True),
):
    """Import block JSON, OBJ / STL / PLY meshes or XYZ / CSV / PLY point clouds as a box-block scene."""
    from part_b.scenes.importer import ImportParams, import_scene

    data = file.file.read(MAX_IMPORT_BYTES + 1)
    if len(data) > MAX_IMPORT_BYTES:
        return _err(413, f"file larger than {MAX_IMPORT_BYTES // (1024 * 1024)} MB")
    if not 0 < scale <= 1000:
        return _err(422, "scale must be in (0, 1000]")
    params = ImportParams(up_axis=up_axis, scale=scale, drop_ground=drop_ground, fix_ground_contact=fix_ground_contact,
                          fixed_ids=[x.strip() for x in fixed_ids.split(",") if x.strip()])
    scene = import_scene(file.filename or "upload", data, params)
    store.save(scene["scene_id"], "scene", scene)
    settled = physics.run_job({"op": "settle", "scene": scene}, timeout_s=180) if settle else scene
    settled["scene_id"] = scene["scene_id"]          # keep the import id as the store key
    settled.setdefault("import", scene["import"])
    settled["source"] = "imported"
    store.save(scene["scene_id"], "settled", settled)
    return {**_scene_payload(settled), "import": scene["import"]}


@router.get("/scenes/{scene_id}")
@_guard
def get_scene(scene_id: str):
    return _scene_payload(store.require(scene_id))


@router.get("/scenes/{scene_id}/blocks")
@_guard
def get_blocks(scene_id: str):
    s = store.require(scene_id)
    return {"scene_id": scene_id, "blocks": _ui_blocks(s, _risk_map(scene_id))}


# ---------------- voids ----------------

class VoidsRequest(BaseModel):
    voxel: float = Field(0.1, ge=0.05, le=0.5)
    observation: Literal["simulated_scan", "full_geometry"] = "simulated_scan"
    rescuer_radius_m: float = Field(0.30, gt=0, le=1.0)


@router.post("/scenes/{scene_id}/extract-voids")
@_guard
def post_voids(scene_id: str, req: VoidsRequest):
    from part_b.voids import analyze

    s = store.require(scene_id)
    voids, grid = analyze(s, voxel=req.voxel, observation=req.observation, rescuer_radius_m=req.rescuer_radius_m)
    _add_approach_points(voids)
    store.save(scene_id, "voids", voids)
    store.save_grid(scene_id, grid)
    return voids


APPROACH_OFFSET_M = 0.25
CRAWL_HEIGHT_M = 0.5


def _add_approach_points(voids: dict) -> None:
    """Suggested route entry per opening: 0.25 m outside its centroid along the outward normal, at crawl
    height above the cavity floor. A convenience for picking entries, labelled as an assumption."""
    floors = {c["id"]: c["bbox"][0][2] for c in voids.get("cavities", [])}
    for o in voids.get("openings", []):
        c, n = o["centroid"], o["normal"]
        z = floors.get(o["cavity"], c[2] - CRAWL_HEIGHT_M) + CRAWL_HEIGHT_M
        o["approach_point"] = [round(c[0] + n[0] * APPROACH_OFFSET_M, 3), round(c[1] + n[1] * APPROACH_OFFSET_M, 3),
                               round(max(z, c[2] + n[2] * APPROACH_OFFSET_M) if n[2] > 0.5 else z, 3)]
    voids.setdefault("assumptions", []).append(
        f"approach_point: {APPROACH_OFFSET_M} m outside each opening along its outward normal, "
        f"{CRAWL_HEIGHT_M} m above the cavity floor (UI convenience, not a surveyed entry)")


@router.get("/scenes/{scene_id}/voids")
@_guard
def get_voids(scene_id: str):
    return store.require(scene_id, "voids")


# ---------------- removal / keystones ----------------

class RemoveRequest(BaseModel):
    scene_id: str
    block_id: str
    sim_s: float = Field(3.0, gt=0, le=10)


@router.post("/remove")
@_guard
def post_remove(req: RemoveRequest):
    s = store.require(req.scene_id)
    r = physics.run_job({"op": "remove", "scene": s, "block_id": req.block_id, "params": {"sim_s": req.sim_s}})
    if r.get("status") == "NOT_COMPUTABLE":
        return _err(404, r["reason"])
    r["blocks"] = [{"id": req.block_id, "risk": r["risk"]}]
    store.save(req.scene_id, f"removal_{req.block_id}", {k: v for k, v in r.items() if k != "frames"})
    return r


@router.post("/scenes/{scene_id}/keystones")
@_guard
def post_keystones(scene_id: str, include_fixed: bool = True):
    s = store.require(scene_id)
    rep = physics.run_job({"op": "keystones", "scene": s, "include_fixed": include_fixed}, timeout_s=600)
    store.save(scene_id, "keystones", rep)
    return rep


@router.get("/scenes/{scene_id}/keystones")
@_guard
def get_keystones(scene_id: str):
    return store.require(scene_id, "keystones")


# ---------------- structural / shoring ----------------

class MaterialIn(BaseModel):
    sigma_c_pa: Optional[float] = Field(None, gt=0)
    source: Optional[str] = None
    status: Literal["MEASURED", "SOURCED", "ASSUMED", "UNKNOWN"] = "UNKNOWN"

    @field_validator("status")
    @classmethod
    def _needs_source(cls, v, info):
        if v in ("MEASURED", "SOURCED") and not info.data.get("source"):
            raise ValueError("MEASURED / SOURCED material needs a source")
        return v


class StructuralRequest(BaseModel):
    scene_id: str
    rescuer_load_n: float = Field(1962.0, gt=0, le=20000)
    block_id: Optional[str] = None
    point: Optional[List[float]] = None
    mu: float = Field(0.7, gt=0, le=2)
    material: Optional[MaterialIn] = None
    prop_capacity_n: Optional[float] = Field(None, gt=0)
    simulate: bool = True


def _load_case(s: dict, req: StructuralRequest):
    from part_b.capacity.assess import LoadCase

    bid = req.block_id
    if bid is None:   # default: the heaviest dynamic slab, else the heaviest dynamic block
        dyn = [b for b in s["blocks"] if not b["fixed"]]
        if not dyn:
            raise ValueError("scene has no movable block to load")
        slabs = [b for b in dyn if b.get("role") == "slab"] or dyn
        bid = max(slabs, key=lambda b: b["mass"])["id"]
    return LoadCase(bid, mass_kg=req.rescuer_load_n / G, point=req.point)


def _material(req: StructuralRequest):
    from part_b.capacity.assess import Material

    m = req.material
    return Material(m.sigma_c_pa, m.source, m.status) if m else Material()


@router.post("/structural")
@_guard
def post_structural(req: StructuralRequest):
    from part_b.capacity.assess import assess

    s = store.require(req.scene_id)
    r = assess(s, _load_case(s, req), mu=req.mu, material=_material(req), keystones=store.load(req.scene_id, "keystones"))
    store.save(req.scene_id, "structural", r)
    return r


@router.post("/shoring")
@_guard
def post_shoring(req: StructuralRequest):
    from part_b.capacity.shoring import recommend

    s = store.require(req.scene_id)
    run = physics.run_job if (req.simulate and physics.available()) else None
    r = recommend(s, _load_case(s, req), keystones=store.load(req.scene_id, "keystones"), mu=req.mu,
                  material=_material(req), prop_cap_n=req.prop_capacity_n, run_job=run)
    if run is None:
        r.setdefault("warnings", []).append("props ranked by LP only; simulation check not run")
    store.save(req.scene_id, "shoring", r)
    return r


# ---------------- routing ----------------

class RouteRequest(BaseModel):
    scene_id: str
    entry: List[float] = Field(min_length=3, max_length=3)
    target: List[float] = Field(min_length=3, max_length=3)
    min_clearance_m: float = Field(0.30, gt=0, le=1.0)
    allow_unknown: bool = False
    target_source: Literal["PART_A", "MANUAL", "SYNTHETIC"] = "MANUAL"
    alternatives: bool = True


@router.post("/route")
@_guard
def post_route(req: RouteRequest):
    from part_b.routing.astar import RouteParams, plan
    from part_b.routing.targets import validate_destination
    from part_b.voids import analyze

    s = store.require(req.scene_id)
    grid = store.load_grid(req.scene_id)
    if grid is None:
        voids, grid = analyze(s, voxel=0.1, observation="simulated_scan")
        store.save(req.scene_id, "voids", voids)
        store.save_grid(req.scene_id, grid)
    dest = validate_destination({"target_id": "T1", "scene_id": req.scene_id, "x": req.target[0], "y": req.target[1],
                                 "z": req.target[2], "source": req.target_source, "confidence": None,
                                 "status": "CANDIDATE"}, req.scene_id)
    rp = RouteParams(rescuer_radius_m=req.min_clearance_m, allow_unknown=req.allow_unknown)
    r = plan(s, grid, req.entry, req.target, _risk_map(req.scene_id), rp, alternatives=req.alternatives,
             target_meta={k: dest[k] for k in ("target_id", "source", "display_label")})
    store.save(req.scene_id, "route", r)
    return r


# ---------------- system ----------------

@router.get("/system/status")
def get_system_status():
    from server.config import DEFAULT_CHECKPOINT_PATH

    return {"physics_env": {"available": physics.available(), "python": str(physics.phys_python())},
            "cnn_checkpoint": {"available": DEFAULT_CHECKPOINT_PATH.is_file(), "path": str(DEFAULT_CHECKPOINT_PATH)},
            "scene_store": str(store.SCENE_STORE_DIR), "scenes": len(store.list_scenes()),
            "network": "local only; no outbound calls"}
