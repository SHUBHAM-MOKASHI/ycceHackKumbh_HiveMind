"""Rapier3D physics provider. Runs the isolated Node worker as a subprocess.

The worker (worker.mjs) is the only code that touches Rapier. This module builds a normalised, size-limited
JSON request from a validated ScientificScene, runs the worker with a wall-clock timeout and a V8 heap
limit, validates the response, and returns the dictionary shape that removal.py consumes.

Failure modes are explicit: a missing Node or package, a timeout, an oversized input, a worker crash or a
malformed response each raise ScientificError with a stable code. Nothing is silently substituted.

Limits: --max-old-space-size bounds the JavaScript heap only. WebAssembly linear memory is not counted
against it, so the memory limit is a documented bound, not a hard cap.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import time
from pathlib import Path

import numpy as np

from ..contracts import ScientificError
from ..scene_adapter import OPENING_TYPES, UNKNOWN_TYPES, ScientificScene

PROTOCOL = "subsurface.rapier.v1"
WORKER_PATH = Path(__file__).with_name("worker.mjs")
# repo root / ui / node_modules / @dimforge / rapier3d-compat. Anchored to this file, not the cwd.
RAPIER_PACKAGE_JSON = Path(__file__).resolve().parents[3] / "ui" / "node_modules" / "@dimforge" / "rapier3d-compat" / "package.json"
FIXED_TIMESTEP_S = 1.0 / 240.0
MAX_INPUT_BYTES = 2_000_000
MAX_OUTPUT_BYTES = 20_000_000
HEAP_LIMIT_MB = 256
WALL_LIMIT_S = 30
INITIAL_SETTLE_TOL_M = 0.01

_status_cache: dict | None = None


def _node() -> str | None:
    return shutil.which("node")


def _run_worker(payload: dict, timeout_s: float) -> dict:
    node = _node()
    if node is None:
        raise ScientificError("ENGINE_MISSING", "Node.js is not on PATH; the Rapier worker cannot run.")
    body = json.dumps(payload).encode("utf-8")
    if len(body) > MAX_INPUT_BYTES:
        raise ScientificError("INPUT_TOO_LARGE", f"Physics request is {len(body)} bytes; the limit is {MAX_INPUT_BYTES}.")
    cmd = [node, f"--max-old-space-size={HEAP_LIMIT_MB}", str(WORKER_PATH)]
    try:
        proc = subprocess.run(cmd, input=body, capture_output=True, timeout=timeout_s, check=False, cwd=str(WORKER_PATH.parent))
    except subprocess.TimeoutExpired as exc:
        raise ScientificError("SIMULATION_TIMEOUT", f"Rapier worker exceeded {timeout_s:.0f} s and was stopped.") from exc
    if len(proc.stdout) > MAX_OUTPUT_BYTES:
        raise ScientificError("ENGINE_ERROR", "Rapier worker output exceeded the size limit.")
    if proc.returncode != 0 and not proc.stdout:
        tail = proc.stderr.decode("utf-8", "replace")[-400:]
        raise ScientificError("ENGINE_ERROR", f"Rapier worker exited with code {proc.returncode}: {tail}")
    try:
        out = json.loads(proc.stdout.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise ScientificError("ENGINE_ERROR", "Rapier worker returned malformed output.") from exc
    if not isinstance(out, dict):
        raise ScientificError("ENGINE_ERROR", "Rapier worker returned a non-object response.")
    if not out.get("ok"):
        err = out.get("error") or {}
        raise ScientificError(err.get("code", "ENGINE_ERROR"), err.get("message", "Rapier worker failed."))
    return out


def engine_status() -> dict:
    """Readiness of the Rapier engine: Node, the locally installed package, and a worker round trip."""
    global _status_cache
    if _status_cache is not None:
        return _status_cache
    base = {"name": "rapier3d-compat", "worker": str(WORKER_PATH), "pinned_version": "0.21.0"}
    if _node() is None:
        _status_cache = {**base, "available": False, "reason": "Node.js is not on PATH."}
        return _status_cache
    if not RAPIER_PACKAGE_JSON.exists():
        _status_cache = {**base, "available": False,
                         "reason": "@dimforge/rapier3d-compat is not installed in ui/node_modules."}
        return _status_cache
    try:
        out = _run_worker({"protocol": PROTOCOL, "op": "version"}, timeout_s=60)
    except ScientificError as exc:
        _status_cache = {**base, "available": False, "reason": f"{exc.code}: {exc.message}"}
        return _status_cache
    _status_cache = {**base, "available": True, "version": out["engine"]["version"],
                     "node": _node_version(), "reason": "ok"}
    return _status_cache


def _node_version() -> str:
    try:
        proc = subprocess.run([_node(), "--version"], capture_output=True, timeout=10, check=False)
        return proc.stdout.decode().strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _normalised_quat(q, oid: str) -> list[float]:
    arr = np.asarray(q, dtype=float)
    n = float(np.linalg.norm(arr))
    if not math.isfinite(n) or abs(n - 1.0) > 1e-3:
        raise ScientificError("INVALID_INPUT", f"{oid}: rotation quaternion is not unit length.")
    return (arr / n).tolist()


def build_request(scene: ScientificScene, remove_id: str | None, *, settle_steps: int, removal_steps: int,
                  record_every: int, max_wall_s: float, solver_iterations: int = 50) -> dict:
    if scene.units != "m":
        raise ScientificError("RELATIVE_GEOMETRY", "Rapier simulation requires a metric scene (units 'm').")
    objects = []
    for oid in sorted(scene.objects):
        obj = scene.objects[oid]
        if oid == "ground":
            raise ScientificError("INVALID_INPUT", "'ground' is a reserved id.")
        if obj.type in UNKNOWN_TYPES or obj.type in OPENING_TYPES:
            continue  # not physical bodies: unknown space and openings are not simulated
        objects.append({
            "id": oid,
            "type": obj.type,
            "center": [float(v) for v in obj.center],
            "dimensions": [float(v) for v in obj.dims],
            "quat": _normalised_quat(obj.quat, oid),
            "fixed": bool(obj.fixed),
            "mass_kg": None if obj.fixed else float(obj.mass()),
            "friction": None if obj.friction is None else float(obj.friction),
        })
    if remove_id is not None and remove_id not in {o["id"] for o in objects}:
        raise ScientificError("INVALID_INPUT", f"No simulated object with id {remove_id!r}.")
    return {
        "protocol": PROTOCOL,
        "op": "simulate",
        "units": "m",
        "scene_id": scene.scene_id,
        "scene_revision": scene.revision,
        "remove_id": remove_id,
        "objects": objects,
        "config": {"settle_steps": settle_steps, "removal_steps": removal_steps,
                   "record_every": record_every, "max_wall_ms": int(max_wall_s * 1000),
                   "solver_iterations": solver_iterations},
    }


def simulate(scene: ScientificScene, *, remove_id: str | None, config) -> dict:
    """Settles the structure, then (optionally) removes one body. Returns the same shape as physics.simulate."""
    if abs(config.timestep_s - FIXED_TIMESTEP_S) > 1e-12:
        raise ScientificError("INVALID_INPUT", "The Rapier worker uses a fixed timestep of 1/240 s.")
    t0 = time.perf_counter()
    payload = build_request(scene, remove_id, settle_steps=config.settle_steps,
                            removal_steps=config.removal_steps, record_every=config.record_every,
                            max_wall_s=WALL_LIMIT_S, solver_iterations=config.solver_iterations)
    raw = _run_worker(payload, timeout_s=WALL_LIMIT_S + 10)
    _check_response(raw, payload)

    initial_positions = raw["initial_positions"]
    result = {
        "engine": f"rapier3d-compat {raw['engine']['version']}",
        "engine_version": raw["engine"]["version"],
        "timestep_s": raw["timestep_s"],
        "solver_iterations": raw["solver_iterations"],
        "gravity_z_m_s2": raw["gravity_z_m_s2"],
        "ground_friction": raw["ground_friction"],
        "settle_steps": raw["settle_steps"],
        "removal_steps": raw["removal_steps"],
        "initial_settle_max_m": raw["initial_settle_max_m"],
        "initial_settle_max_rad": raw["initial_settle_max_rad"],
        "initially_unstable": raw["initial_settle_max_m"] > INITIAL_SETTLE_TOL_M,
        "initial_positions": initial_positions,
        "initial_contacts": raw["initial_contacts"],
        "settled_poses": raw["settled_poses"],
        "baseline_frames": raw["baseline_frames"],
    }
    if remove_id is not None:
        final = {oid: pose for oid, pose in raw["final_poses"].items()}
        base_final = raw["baseline_final"]
        disp, rot = {}, {}
        for oid, pose in final.items():
            if oid not in base_final:
                continue
            disp[oid] = float(np.linalg.norm(np.subtract(pose["position"], base_final[oid]["position"])))
            dot = abs(float(np.dot(pose["quat"], base_final[oid]["quat"])))
            rot[oid] = 2.0 * math.acos(min(1.0, dot))
        result.update({
            "removed_id": remove_id,
            "frames": raw["frames"],
            "final_contacts": raw["final_contacts"],
            "final_poses": final,
            "end_state_motion_m": _end_motion(raw["frames"]),
            "displacement_m": disp,
            "rotation_rad": rot,
        })
    result["simulation_duration_ms"] = (time.perf_counter() - t0) * 1000.0
    result["worker_computation_ms"] = raw["computation_ms"]
    return result


def _end_motion(frames: list[dict]) -> float:
    """Largest centre movement between the last two recorded frames. Near zero means the structure came to rest."""
    if len(frames) < 2:
        return float("nan")
    a, b = frames[-2]["poses"], frames[-1]["poses"]
    return max((float(np.linalg.norm(np.subtract(b[k]["position"], a[k]["position"]))) for k in b), default=0.0)


def _check_response(raw: dict, payload: dict) -> None:
    """The worker output is data from another process. Verify its shape and finiteness before use."""
    expected = {o["id"] for o in payload["objects"]}
    if payload["remove_id"] is not None:
        expected.discard(payload["remove_id"])
    seen = set(raw.get("initial_positions", {}))
    if seen != expected:
        raise ScientificError("ENGINE_ERROR", "Rapier worker returned a different object set than was sent.")
    values = [raw["initial_settle_max_m"], raw["initial_settle_max_rad"]]
    for pose in raw.get("baseline_final", {}).values():
        values.extend(pose["position"] + pose["quat"])
    if payload["remove_id"] is not None:
        for pose in raw.get("final_poses", {}).values():
            values.extend(pose["position"] + pose["quat"])
        if payload["remove_id"] in raw.get("final_poses", {}):
            raise ScientificError("ENGINE_ERROR", "Removed object still present in the removal run.")
    if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
        raise ScientificError("ENGINE_ERROR", "Rapier worker returned non-finite values.")
    if raw.get("engine", {}).get("version") != "0.21.0":
        raise ScientificError("ENGINE_ERROR", f"Unexpected Rapier version {raw.get('engine')}.")

