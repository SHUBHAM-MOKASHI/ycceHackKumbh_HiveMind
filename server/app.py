"""Main FastAPI application entry point for SUB-SURFACE."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from server.config import BACKEND_VERSION, UI_DIST_DIR
from server.routes.defects import router as defects_router
from server.routes.health import router as health_router
from server.routes.stubs import router as stubs_router
from reconstruction.router import router as reconstruction_router
from reconstruction.scientific.router import router as scientific_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="SUB-SURFACE Offline Rescue Decision Support API",
        version=BACKEND_VERSION,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    # Allow local Vite dev server only
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5180",
            "http://127.0.0.1:5180",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(defects_router)
    app.include_router(reconstruction_router)
    app.include_router(scientific_router)
    app.include_router(stubs_router)

    if UI_DIST_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(UI_DIST_DIR), html=True), name="ui-dist")

    return app


app = create_app()
