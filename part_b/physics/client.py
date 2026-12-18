"""Call the physics worker from any Python env (the server runs in the venv, PyBullet in conda).

The conda env must run "activated": its Library/bin folders go on PATH, otherwise NumPy's MKL
fails to load on Windows. Set SUBSURFACE_PHYS_PYTHON to the env's python.exe if it is not at
the default location.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

DEFAULT_PHYS_PYTHON = r"D:\venvs\subsurface-phys\python.exe"
REPO_ROOT = Path(__file__).resolve().parents[2]


class PhysicsUnavailable(RuntimeError):
    """The physics env is missing, timed out, or the job failed."""


def phys_python() -> Path:
    return Path(os.environ.get("SUBSURFACE_PHYS_PYTHON", DEFAULT_PHYS_PYTHON))


def _env(py: Path) -> dict:
    root = py.parent
    extra = [root, root / "Library" / "mingw-w64" / "bin", root / "Library" / "usr" / "bin",
             root / "Library" / "bin", root / "Scripts", root / "bin"]
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(p) for p in extra] + [env.get("PATH", "")])
    env["PYTHONPATH"] = str(REPO_ROOT)
    return env


def available() -> bool:
    return phys_python().is_file()


def run_job(job: dict, timeout_s: float = 120.0) -> dict:
    py = phys_python()
    if not py.is_file():
        raise PhysicsUnavailable(f"physics env not found at {py} (set SUBSURFACE_PHYS_PYTHON)")
    with tempfile.TemporaryDirectory(prefix="subsurface-phys-") as tmp:
        job_path, out_path = Path(tmp) / "job.json", Path(tmp) / "result.json"
        job_path.write_text(json.dumps(job), encoding="utf-8")
        try:
            proc = subprocess.run([str(py), "-m", "part_b.physics.worker", str(job_path), str(out_path)],
                                  cwd=str(REPO_ROOT), env=_env(py), capture_output=True, text=True,
                                  timeout=timeout_s)
        except subprocess.TimeoutExpired as exc:
            raise PhysicsUnavailable(f"physics job {job.get('op')!r} timed out after {timeout_s} s") from exc
        if not out_path.is_file():
            raise PhysicsUnavailable(f"physics worker exited {proc.returncode} without a result: {proc.stderr[-800:]}")
        result = json.loads(out_path.read_text(encoding="utf-8"))
    if result.get("status") == "ERROR":
        raise PhysicsUnavailable(result.get("reason", "physics job failed"))
    return result
