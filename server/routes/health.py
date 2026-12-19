"""Health and local network-isolation routes."""

import importlib
import socket
import subprocess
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


@router.get("/health")
def get_health() -> dict:
    """Reports backend availability separately from scientific model readiness."""
    defect_cnn_avail = _module_available("models.defect_cnn.inference")
    part_a_avail = (
        _module_available("part_a.tdoa")
        and _module_available("part_a.locate")
        and _module_available("part_a.decoy")
        and _module_available("part_a.io")
    )
    part_b_avail = _module_available("part_b") and _module_available("part_b.capacity.assess")
    routing_avail = _module_available("part_b.routing.astar")

    checkpoint_present = DEFAULT_CHECKPOINT_PATH.is_file()
    thresholds_present = DEFAULT_THRESHOLDS_PATH.is_file()

    missing_deps = []
    if not part_a_avail:
        missing_deps.append("part_a (acoustic/seismic localization)")
    if not part_b_avail:
        missing_deps.append("part_b (structural capacity & shoring)")
    if not routing_avail:
        missing_deps.append("routing (extraction path planner)")
    if not checkpoint_present:
        missing_deps.append("models/defect_cnn/checkpoints/best.pt (verified real-world checkpoint)")

    return {
        "backend_available": True,
        "software_version": BACKEND_VERSION,
        "scientific_modules": {
            "defect_cnn": defect_cnn_avail,
            "part_a": part_a_avail,
            "part_b": part_b_avail,
            "routing": routing_avail,
        },
        "model_available": checkpoint_present,
        "thresholds_available": thresholds_present,
        "ui_dist_available": UI_DIST_DIR.is_dir(),
        "supported_capabilities": [
            "health",
            "netcheck",
            "defect_cnn_inference",
            "scene_generation",
            "scene_import",
            "voids",
            "removal",
            "keystones",
            "structural",
            "shoring",
            "routing",
        ] if part_a_avail is False else [
            "health",
            "netcheck",
            "defect_cnn_inference",
            "detection",
            "scene_generation",
            "scene_import",
            "voids",
            "removal",
            "keystones",
            "structural",
            "shoring",
            "routing",
        ],
        "missing_dependencies": missing_deps,
        "execution_readiness": {
            "backend": "READY",
            "defect_cnn": "READY" if (defect_cnn_avail and checkpoint_present) else "MODEL_UNAVAILABLE",
            "detection": "READY" if part_a_avail else "NOT_IMPLEMENTED",
            "structural": "READY" if part_b_avail else "NOT_IMPLEMENTED",
            "routing": "READY" if routing_avail else "NOT_IMPLEMENTED",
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

    interfaces = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            address = info[4][0]
            if address not in interfaces:
                interfaces.append(address)
    except OSError:
        pass

    git_hash = None
    try:
        git_hash = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=1,
            check=True,
        ).stdout.strip()[:12] or None
    except (OSError, subprocess.SubprocessError):
        pass

    return {
        "isolated": (not dns_ok) and (not outbound_ok),
        "dns_ok": dns_ok,
        "outbound_ok": outbound_ok,
        "interfaces": interfaces,
        "git_hash": git_hash,
    }
