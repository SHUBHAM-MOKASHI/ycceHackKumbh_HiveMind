"""Independent FastAPI router for the reconstruction pipeline.

Not mounted automatically. The backend owner mounts it in server/app.py:

    from reconstruction.router import router as reconstruction_router
    app.include_router(reconstruction_router)

Status codes: 422 invalid input, 503 model weights unavailable, 500 inference failure.
Failures return a structured body with status and reason; no fabricated output is returned.
"""

from __future__ import annotations

import base64
import io

import numpy as np
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, Field

from .contracts import DEFAULT_MAX_UPLOAD_BYTES, LIMITATIONS, ModelStatus
from .depth_engine import DepthEngine, disparity_to_preview
from .image_loader import ImageRejected, load_image
from .point_cloud import (
    DEFAULT_MAX_POINTS,
    build_point_cloud,
    to_json_bytes,
    to_ply_bytes,
    to_xyz_bytes,
)
from .scene_editor import Scene, scene_from_contract

router = APIRouter(prefix="/api/reconstruction", tags=["photo-to-3d"])

_engine: DepthEngine | None = None


def get_engine() -> DepthEngine:
    global _engine
    if _engine is None:
        _engine = DepthEngine()
    return _engine


def _png_base64(array_u8: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(array_u8).save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read(DEFAULT_MAX_UPLOAD_BYTES + 1)
    if len(data) > DEFAULT_MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422, detail={"status": "INVALID_INPUT", "reason": "File exceeds the upload limit."})
    return data


def _load_or_422(data: bytes, filename: str):
    try:
        return load_image(data, filename=filename or "upload")
    except ImageRejected as exc:
        raise HTTPException(status_code=422, detail={"status": "INVALID_INPUT", "reason": str(exc)}) from exc


def _depth_or_error(engine: DepthEngine, loaded) -> object:
    result = engine.estimate(loaded.image, sha256=loaded.sha256)
    if result.status is ModelStatus.MODEL_UNAVAILABLE:
        raise HTTPException(status_code=503, detail={"status": result.status.value, "reason": result.reason})
    if result.status is not ModelStatus.OK:
        raise HTTPException(status_code=500, detail={"status": result.status.value, "reason": result.reason})
    return result


@router.get("/status")
def reconstruction_status() -> dict:
    return {"depth_model": get_engine().status(), "limitations": list(LIMITATIONS)}


@router.post("/depth")
async def post_depth(file: UploadFile = File(...)) -> dict:
    data = await _read_upload(file)
    loaded = _load_or_422(data, file.filename or "upload")
    result = _depth_or_error(get_engine(), loaded)
    preview = disparity_to_preview(result.disparity, result.valid_mask)
    preview_u8 = (preview * 255).astype(np.uint8)
    return {
        "image": {
            "sha256": loaded.sha256,
            "source_format": loaded.source_format,
            "size": list(loaded.size),
            "orientation_corrected": loaded.orientation_corrected,
            "warnings": loaded.warnings,
        },
        "depth": {
            **result.to_meta(),
            "preview_png_base64": _png_base64(preview_u8),
            "preview_note": "Normalised relative inverse depth for display only. Not metres.",
        },
    }


@router.post("/pointcloud")
async def post_pointcloud(
    file: UploadFile = File(...),
    max_points: int = Query(DEFAULT_MAX_POINTS, ge=1000, le=500_000),
    horizontal_fov_deg: float = Query(60.0, ge=10.0, le=120.0),
    format: str = Query("json", pattern="^(json|ply|xyz)$"),
) -> Response:
    data = await _read_upload(file)
    loaded = _load_or_422(data, file.filename or "upload")
    result = _depth_or_error(get_engine(), loaded)
    try:
        cloud = build_point_cloud(
            np.asarray(loaded.image),
            result.disparity,
            result.valid_mask,
            horizontal_fov_deg=horizontal_fov_deg,
            max_points=max_points,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"status": "INVALID_INPUT", "reason": str(exc)}) from exc
    cloud.metadata["depth"] = result.to_meta()
    cloud.metadata["image_sha256"] = loaded.sha256

    if format == "ply":
        return Response(to_ply_bytes(cloud), media_type="text/plain", headers={"Content-Disposition": "attachment; filename=cloud.ply"})
    if format == "xyz":
        return Response(to_xyz_bytes(cloud), media_type="text/plain", headers={"Content-Disposition": "attachment; filename=cloud.xyz"})
    return Response(to_json_bytes(cloud), media_type="application/json")


class SceneValidateRequest(BaseModel):
    scene: dict = Field(..., description="A SUBSURFACE.structural_scene document")


@router.post("/scene/validate")
def post_scene_validate(body: SceneValidateRequest) -> dict:
    try:
        scene: Scene = scene_from_contract(body.scene)
    except ValueError as exc:
        return {"valid": False, "errors": str(exc).split("; ")}
    return {
        "valid": True,
        "errors": [],
        "object_count": len(scene.objects),
        "scene_revision": scene.revision,
    }
