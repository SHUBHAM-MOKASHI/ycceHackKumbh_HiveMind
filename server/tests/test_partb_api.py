"""End-to-end Part B API flow on a generated V scene (needs the conda physics env)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from part_b.physics import client as physics
from server.app import create_app
from server.services import scene_store

pytestmark = pytest.mark.skipif(not physics.available(), reason="physics env not installed")


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    store_dir = tmp_path_factory.mktemp("scenes")
    mp = pytest.MonkeyPatch()
    mp.setattr(scene_store, "SCENE_STORE_DIR", store_dir)
    yield TestClient(create_app())
    mp.undo()


@pytest.fixture(scope="module")
def scene_id(api):
    res = api.post("/api/scenes/generate", json={"type": "v_shape", "seed": 42})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["settle"]["status"] == "CONVERGED"
    assert {b["id"] for b in body["blocks"]} >= {"wall_left", "slab_left"}
    return body["scene_id"]


def test_scene_listing_and_fetch(api, scene_id):
    assert any(s["scene_id"] == scene_id for s in api.get("/api/scenes").json()["scenes"])
    assert api.get(f"/api/scenes/{scene_id}").json()["scene_id"] == scene_id
    assert api.get("/api/scenes/does-not-exist").status_code == 404
    for bad in ("..", "a/b", "a\\b", "x" * 200, ""):
        with pytest.raises(scene_store.SceneNotFound):
            scene_store._dir(bad)                              # no path traversal into the store


def test_full_flow(api, scene_id):
    v = api.post(f"/api/scenes/{scene_id}/extract-voids", json={"voxel": 0.1}).json()
    assert len([c for c in v["cavities"] if c["volume_m3"] > 1]) == 2
    assert v["openings"]

    ks = api.post(f"/api/scenes/{scene_id}/keystones").json()
    labels = {r["removed_block_id"]: r["label"] for r in ks["blocks"]}
    assert labels["wall_left"] == "KEYSTONE" and labels["slab_left"] == "SAFE_UNDER_TEST"
    risks = {b["id"]: b["risk"] for b in api.get(f"/api/scenes/{scene_id}/blocks").json()["blocks"]}
    assert risks["wall_left"] == "RED"

    rm = api.post("/api/remove", json={"scene_id": scene_id, "block_id": "wall_left"}).json()
    assert rm["label"] == "KEYSTONE" and rm["max_displacement_cm"] > 5 and 0 < len(rm["frames"]) <= 120
    assert rm["blocks"] == [{"id": "wall_left", "risk": "RED"}]
    assert api.post("/api/remove", json={"scene_id": scene_id, "block_id": "nope"}).status_code == 404

    st = api.post("/api/structural", json={"scene_id": scene_id, "rescuer_load_n": 1962}).json()
    assert st["rescuer"]["load_n"] == pytest.approx(1962.0)
    assert st["target_status"] == "NOT_ASSESSABLE"            # no sourced material strength
    assert any(m["status"] == "UNAVAILABLE" for m in st["fos_modes"])

    sh = api.post("/api/shoring", json={"scene_id": scene_id, "rescuer_load_n": 1962}).json()
    assert sh["props"] and all(p["simulated"] for p in sh["props"])
    assert sh["shoring"]["achieved"] is False                 # never forced without sourced inputs

    route = api.post("/api/route", json={"scene_id": scene_id, "entry": [-2.05, -2.2, 0.6],
                                         "target": [2.2, 1.0, 0.4], "target_source": "SYNTHETIC"}).json()
    assert route["status"] == "OK" and route["collisions"] == 0
    assert route["label"] == "CANDIDATE_RESCUE_ROUTE"
    assert route["target_meta"]["display_label"].startswith("SYNTHETIC")
    wall = next(b for b in api.get(f"/api/scenes/{scene_id}/blocks").json()["blocks"] if b["id"] == "wall_left")
    bad = api.post("/api/route", json={"scene_id": scene_id, "entry": [-2.05, -2.2, 0.6], "target": wall["pos"]})
    assert bad.json()["status"] == "NOT_COMPUTABLE"           # target inside wall_left

    status = api.get("/api/system/status").json()
    assert status["physics_env"]["available"] is True


def _table_obj() -> bytes:
    """Ground plane, two posts, a slab on the posts and a block on the slab (z-up OBJ)."""
    from part_b.tests.test_import import I, boxes_mesh, to_obj

    boxes = [([0, 0, -0.05], [10, 10, 0.1], I),          # ground (dropped)
             ([-1.2, 0, 0.75], [0.3, 1.5, 1.5], I),      # post A -> block_001
             ([1.2, 0, 0.75], [0.3, 1.5, 1.5], I),       # post B -> block_002
             ([0, 0, 1.6], [3.0, 1.5, 0.2], I),          # slab   -> block_003
             ([0.3, 0, 1.9], [0.4, 0.4, 0.4], I)]        # block on slab -> block_004
    v, f = boxes_mesh(boxes)
    return to_obj(v, f)


def test_import_obj_then_analyse(api):
    res = api.post("/api/scenes/import", files={"file": ("table.obj", _table_obj(), "text/plain")},
                   data={"fixed_ids": "block_001,block_002"})
    assert res.status_code == 200, res.text
    body = res.json()
    sid = body["scene_id"]
    assert sid.startswith("import-table-")
    assert body["source"] == "imported"
    assert body["settle"]["status"] == "CONVERGED"
    assert len(body["blocks"]) == 4 and len(body["import"]["dropped"]) == 1

    labels = {r["removed_block_id"]: r["label"] for r in api.post(f"/api/scenes/{sid}/keystones").json()["blocks"]}
    assert labels["block_001"] == "KEYSTONE" and labels["block_002"] == "KEYSTONE"
    assert labels["block_004"] == "SAFE_UNDER_TEST"

    v = api.post(f"/api/scenes/{sid}/extract-voids", json={"voxel": 0.1, "observation": "full_geometry"}).json()
    assert v["cavities"], "space under the slab should be a cavity"
    st = api.post("/api/structural", json={"scene_id": sid, "block_id": "block_003"}).json()
    assert st["target_status"] == "NOT_ASSESSABLE"


def test_import_rejects_bad_files(api):
    assert api.post("/api/scenes/import", files={"file": ("x.fbx", b"abc", "application/octet-stream")}).status_code == 422
    assert api.post("/api/scenes/import", files={"file": ("x.json", b"{not json", "application/json")}).status_code == 422
