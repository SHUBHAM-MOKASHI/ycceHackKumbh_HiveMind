"""ISOLATED DEVELOPMENT SERVER for the Photo-to-3D workspace.

Mounts only the reconstruction router (plus a local health stub) on 127.0.0.1:8000, which the
Vite dev server proxies from /api. It does NOT replace the teammate-owned server/app.py.
The final integrated application must mount reconstruction.router inside server/app.py
(backend owner approval required).

    <venv>\\Scripts\\python.exe -m uvicorn reconstruction.dev_server:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI

from reconstruction.router import router as reconstruction_router
from reconstruction.scientific.router import router as scientific_router

app = FastAPI(title="SUB-SURFACE isolated reconstruction dev server", version="dev")
app.include_router(reconstruction_router)
app.include_router(scientific_router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "DEV_RECONSTRUCTION_ONLY", "note": "Isolated dev server; scientific engines mounted under /api/reconstruction/scientific."}


@app.get("/api/netcheck")
def netcheck() -> dict:
    # Local-only development server; it makes no outbound calls.
    return {"state": "NETWORK_STATUS_UNKNOWN", "label": "NETWORK STATUS UNKNOWN", "reachable": True, "isolated": None}
