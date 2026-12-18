"""Explicit integration boundaries for upcoming scientific modules (part_a, part_b, routing).

Never fabricates scientific results; returns structured NOT_COMPUTABLE / NOT_IMPLEMENTED responses.
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api", tags=["scientific-boundaries"])


def _not_implemented(capability: str) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={
            "status": "NOT_COMPUTABLE",
            "decision": "NOT COMPUTABLE",
            "implemented": False,
            "reason": f"{capability} engine is not yet integrated on this backend.",
        },
    )


@router.post("/detect")
def post_detect_boundary() -> JSONResponse:
    return _not_implemented("part_a acoustic/seismic localization")


# /api/structural, /api/remove, /api/shoring and /api/route are implemented in routes/partb.py.
