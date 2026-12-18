"""Health and local network-isolation routes."""

import importlib
import socket
from fastapi import APIRouter

from server.config import (
    BACKEND_VERSION,
    DEFAULT_CHECKPOINT_PATH,
    DEFAULT_THRESHOLDS_PATH,
    UI_DIST_DIR,
)

router = APIRouter(prefix="/api", tags=["health"])


def _module_available(name: str) -> bool:
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _scientific_engines() -> dict:
    """Engine readiness from the same status the scientific API reports. Empty if the engines cannot be read."""
    try:
        from reconstruction.scientific.router import status as scientific_status

        return scientific_status()["engines"]
    except Exception:
        return {}


@router.get("/health")
def get_health() -> dict:
    """Reports backend availability separately from scientific engine readiness.

    Flags come from the real engines (reconstruction.scientific) and the real modules, not from
    placeholder package names. A capability is reported as available only when its engine reports
    available, so this endpoint and /api/reconstruction/scientific/status never disagree.
    """
    engines = _scientific_engines()

    def engine_on(name: str) -> bool:
        return bool(engines.get(name, {}).get("available"))

    defect_cnn_avail = _module_available("models.defect_cnn.inference")
    physics_avail = engine_on("physics")
    routing_avail = engine_on("route_planner")
    structural_avail = engine_on("equilibrium") and engine_on("load_assessment") and engine_on("shoring")
    acoustic_avail = _module_available("reconstruction.scientific.acoustic.localize")
    depth_avail = _module_available("reconstruction.depth_engine")

    checkpoint_present = DEFAULT_CHECKPOINT_PATH.is_file()
    thresholds_present = DEFAULT_THRESHOLDS_PATH.is_file()

    missing_deps = []
    if not physics_avail:
        missing_deps.append("Rapier physics engine (Node.js and @dimforge/rapier3d-compat)")
    if not structural_avail:
        missing_deps.append("structural assessment engines (equilibrium, load assessment, shoring)")
    if not routing_avail:
        missing_deps.append("route planner")
    if not acoustic_avail:
        missing_deps.append("acoustic localization module")
    if not depth_avail:
        missing_deps.append("depth estimation module")
    if not checkpoint_present:
        missing_deps.append("models/defect_cnn/checkpoints/best.pt (verified real-world checkpoint)")

    optional_unavailable = []
    if not engine_on("physics_pybullet_optional"):
        optional_unavailable.append("PyBullet physics adapter (optional; not required by Rescue Mode)")

    def readiness(ok: bool) -> str:
        return "READY" if ok else "NOT_AVAILABLE"

    capabilities = ["health", "netcheck"]
    for flag, name in [
        (defect_cnn_avail and checkpoint_present, "defect_cnn_inference"),
        (depth_avail, "depth_estimation"),
        (physics_avail, "physics_removal"),
        (routing_avail, "route_planning"),
        (structural_avail, "structural_assessment"),
        (acoustic_avail, "acoustic_localization"),
    ]:
        if flag:
            capabilities.append(name)

    return {
        "backend_available": True,
        "software_version": BACKEND_VERSION,
        "scientific_modules": {
            "defect_cnn": defect_cnn_avail,
            "depth_estimation": depth_avail,
            "physics_rapier": physics_avail,
            "route_planner": routing_avail,
            "structural_assessment": structural_avail,
            "acoustic_localization": acoustic_avail,
        },
        "model_available": checkpoint_present,
        "thresholds_available": thresholds_present,
        "ui_dist_available": UI_DIST_DIR.is_dir(),
        "supported_capabilities": capabilities,
        "missing_dependencies": missing_deps,
        "optional_unavailable": optional_unavailable,
        "execution_readiness": {
            "backend": "READY",
            "defect_cnn": "READY" if (defect_cnn_avail and checkpoint_present) else "MODEL_UNAVAILABLE",
            "depth": readiness(depth_avail),
            "physics": readiness(physics_avail),
            "detection": readiness(acoustic_avail),
            "structural": readiness(structural_avail),
            "routing": readiness(routing_avail),
        },
    }


@router.get("/netcheck")
def get_netcheck() -> dict:
    """Checks whether DNS/outbound TCP is isolated (1 s timeout)."""
    dns_ok = False
    outbound_ok = False
    try:
        socket.setdefaulttimeout(1.0)
        socket.getaddrinfo("example.com", 80)
        dns_ok = True
    except OSError:
        dns_ok = False

    try:
        with socket.create_connection(("1.1.1.1", 53), timeout=1.0):
            outbound_ok = True
    except OSError:
        outbound_ok = False

    return {
        "isolated": (not dns_ok) and (not outbound_ok),
        "dns_ok": dns_ok,
        "outbound_ok": outbound_ok,
    }
