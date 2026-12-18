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


@router.post("/structural")
def post_structural_boundary() -> JSONResponse:
    return _not_implemented("part_b structural bearing capacity")


@router.post("/remove")
def post_remove_boundary() -> JSONResponse:
    return _not_implemented("part_b keystone removal simulation")


@router.post("/shoring")
def post_shoring_boundary() -> JSONResponse:
    return _not_implemented("part_b shoring recommendation")


@router.post("/route")
def post_route_boundary() -> JSONResponse:
    return _not_implemented("routing extraction path planner")
