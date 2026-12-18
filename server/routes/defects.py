"""CNN structural surface defect inspection route."""

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import JSONResponse

from models.defect_cnn import MODEL_VERSION
from models.defect_cnn.inference import MODEL_LIMITATIONS
from server.config import MAX_IMAGE_UPLOAD_BYTES
from server.services.defect_service import DefectUploadError, run_defect_inference

router = APIRouter(prefix="/api", tags=["defects"])


def _not_computable_payload(reason: str) -> dict:
    return {
        "image_identifier": None,
        "model_version": MODEL_VERSION,
        "prediction_status": "NOT_COMPUTABLE",
        "status_reason": reason,
        "predicted_labels": None,
        "class_decisions": None,
        "model_scores_uncalibrated": None,
        "thresholds": None,
        "uncertain_bands": None,
        "input_warnings": [],
        "model_limitations": list(MODEL_LIMITATIONS),
        "execution_mode": {
            "device": "cpu",
            "network": "none: local files only, no sockets opened",
            "inference": "single image",
        },
        "data_provenance": None,
        "structural_use": "VISIBLE_OBSERVATION_ONLY",
    }


@router.post("/defects")
async def post_defects(image: UploadFile = File(...)):
    """Runs offline defect CNN inference on an uploaded JPG/JPEG/PNG image (<= 20 MB)."""
    try:
        chunks = []
        total = 0
        while True:
            chunk = await image.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_IMAGE_UPLOAD_BYTES:
                raise DefectUploadError(
                    413,
                    f"Uploaded image exceeds {MAX_IMAGE_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
                )
            chunks.append(chunk)

        raw_bytes = b"".join(chunks)
        result = run_defect_inference(raw_bytes=raw_bytes, filename=image.filename)
        if result.get("prediction_status") == "NOT_COMPUTABLE":
            return JSONResponse(status_code=422, content=result)
        return result
    except DefectUploadError as exc:
        return JSONResponse(status_code=exc.status_code, content=_not_computable_payload(exc.reason))
    finally:
        await image.close()
