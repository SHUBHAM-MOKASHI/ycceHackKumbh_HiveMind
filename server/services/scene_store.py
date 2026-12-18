"""Local, file-based persistence for Part B scenes and their analysis results.

Layout: <SCENE_STORE_DIR>/<scene_id>/{scene.json, settled.json, keystones.json, voids.json,
voids_grid.npz, structural.json, shoring.json, route.json}. Nothing leaves the machine.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Optional

import numpy as np

from server.config import REPO_ROOT

SCENE_STORE_DIR = Path(os.environ.get("SUBSURFACE_SCENE_STORE", REPO_ROOT / "data" / "scenes"))
_ID = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
_lock = threading.Lock()


class SceneNotFound(KeyError):
    pass


def _dir(scene_id: str) -> Path:
    if not _ID.match(scene_id) or scene_id in (".", ".."):
        raise SceneNotFound(f"invalid scene id {scene_id!r}")
    return SCENE_STORE_DIR / scene_id


def save(scene_id: str, name: str, payload: dict) -> Path:
    d = _dir(scene_id)
    with _lock:
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{name}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, path)
    return path


def load(scene_id: str, name: str) -> Optional[dict]:
    path = _dir(scene_id) / f"{name}.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def require(scene_id: str, name: str = "settled") -> dict:
    data = load(scene_id, name)
    if data is None:
        if not _dir(scene_id).is_dir():
            raise SceneNotFound(f"scene {scene_id!r} not found")
        raise SceneNotFound(f"scene {scene_id!r} has no {name} result yet")
    return data


def save_grid(scene_id: str, grid) -> None:
    d = _dir(scene_id)
    d.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(d / "voids_grid.npz", state=grid.state, occupied=grid.occupied, block_index=grid.block_index,
                        origin=grid.origin, voxel=grid.voxel, block_ids=np.array(grid.block_ids))


def load_grid(scene_id: str):
    from part_b.voids.grid import VoxelGrid

    path = _dir(scene_id) / "voids_grid.npz"
    if not path.is_file():
        return None
    z = np.load(path)
    return VoxelGrid(z["origin"], float(z["voxel"]), tuple(z["state"].shape), z["occupied"], z["state"],
                     z["block_index"], [str(b) for b in z["block_ids"]])


def list_scenes() -> list:
    if not SCENE_STORE_DIR.is_dir():
        return []
    out = []
    for d in sorted(SCENE_STORE_DIR.iterdir()):
        s = d / "settled.json"
        if s.is_file():
            data = json.loads(s.read_text(encoding="utf-8"))
            out.append({"scene_id": d.name, "collapse_type": data.get("collapse_type"),
                        "blocks": len(data.get("blocks", [])), "settle_status": (data.get("settle") or {}).get("status"),
                        "source": data.get("source", "generated"),
                        "results": sorted(p.stem for p in d.glob("*.json") if p.stem not in ("scene", "settled"))})
    return out
