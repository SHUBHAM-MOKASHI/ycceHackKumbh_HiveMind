"""Scene import: block JSON, OBJ / STL / PLY meshes and point clouds (no pybullet needed).

    python -m unittest part_b.tests.test_import -v
"""

from __future__ import annotations

import json
import struct
import unittest

import numpy as np

from part_b.scenes.common import SceneError
from part_b.scenes.geometry import box_corners, quat_about_axis
from part_b.scenes.importer import ImportParams, import_scene

I = [0.0, 0.0, 0.0, 1.0]
# 12 triangles of a box, by corner index of box_corners (sx, sy, sz in {-1, 1}, x slowest)
BOX_FACES = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]


def boxes_mesh(boxes):
    verts, faces = [], []
    for pos, dims, quat in boxes:
        base = len(verts)
        verts += box_corners(pos, dims, quat).tolist()
        faces += [[base + a, base + b, base + c] for a, b, c in BOX_FACES]
    return np.asarray(verts), np.asarray(faces)


def to_obj(verts, faces, y_up=False):
    v = verts[:, [0, 2, 1]] * [1, 1, -1] if y_up else verts   # z-up -> y-up: (x, z, -y)
    lines = [f"v {a:.6f} {b:.6f} {c:.6f}" for a, b, c in v] + [f"f {a + 1} {b + 1} {c + 1}" for a, b, c in faces]
    return "\n".join(lines).encode()


def to_binary_stl(verts, faces):
    out = bytearray(b"\0" * 80) + struct.pack("<I", len(faces))
    for f in faces:
        out += struct.pack("<3f", 0, 0, 0)
        for k in f:
            out += struct.pack("<3f", *verts[k])
        out += struct.pack("<H", 0)
    return bytes(out)


def to_ascii_ply(verts, faces):
    head = f"ply\nformat ascii 1.0\nelement vertex {len(verts)}\nproperty float x\nproperty float y\nproperty float z\n" \
           f"element face {len(faces)}\nproperty list uchar int vertex_indices\nend_header\n"
    return (head + "\n".join(f"{a} {b} {c}" for a, b, c in verts) + "\n"
            + "\n".join(f"3 {a} {b} {c}" for a, b, c in faces) + "\n").encode()


ROT = quat_about_axis([0, 0, 1], np.radians(30)).tolist()
SCENE = [([0, 0, 0.5], [2.0, 1.0, 1.0], I),            # base
         ([0, 0, 1.25], [1.0, 0.6, 0.5], ROT),         # rotated block on top
         ([0, 0, -0.05], [10.0, 10.0, 0.1], I)]        # ground slab (to be dropped)


def by_volume(scene):
    return sorted(scene["blocks"], key=lambda b: -np.prod(b["dims"]))


class TestMeshImport(unittest.TestCase):
    def check_two_boxes(self, s):
        self.assertEqual(len(s["blocks"]), 2)
        self.assertEqual(len(s["import"]["dropped"]), 1)              # ground slab
        base, top = by_volume(s)
        np.testing.assert_allclose(sorted(base["dims"]), [1.0, 1.0, 2.0], atol=1e-4)
        np.testing.assert_allclose(base["pos"], [0, 0, 0.5], atol=1e-4)
        np.testing.assert_allclose(sorted(top["dims"]), [0.5, 0.6, 1.0], atol=1e-4)
        np.testing.assert_allclose(top["pos"], [0, 0, 1.25], atol=1e-4)
        # recovered orientation reproduces the rotated corners
        got = np.sort(box_corners(top["pos"], top["dims"], top["quat"]).round(4), axis=0)
        want = np.sort(box_corners([0, 0, 1.25], [1.0, 0.6, 0.5], ROT).round(4), axis=0)
        np.testing.assert_allclose(got, want, atol=1e-3)
        for k in ("block_000", "block_001", "block_002"):
            info = s["import"]["approximation"].get(k)
            if info:
                self.assertAlmostEqual(info["fill_ratio"], 1.0, places=3)   # exact boxes
        self.assertEqual(s["provenance"]["tag"], "IMPORTED")
        self.assertEqual(s["import"]["overlaps"], [])

    def test_obj(self):
        v, f = boxes_mesh(SCENE)
        self.check_two_boxes(import_scene("rubble.obj", to_obj(v, f)))

    def test_obj_y_up(self):
        v, f = boxes_mesh(SCENE)
        self.check_two_boxes(import_scene("rubble.obj", to_obj(v, f, y_up=True), ImportParams(up_axis="y")))

    def test_binary_stl(self):
        v, f = boxes_mesh(SCENE)
        self.check_two_boxes(import_scene("rubble.stl", to_binary_stl(v, f)))

    def test_ascii_ply(self):
        v, f = boxes_mesh(SCENE)
        self.check_two_boxes(import_scene("rubble.ply", to_ascii_ply(v, f)))

    def test_overlap_reported_and_fixed_ids(self):
        v, f = boxes_mesh([([0, 0, 0.5], [1, 1, 1], I), ([0.8, 0, 0.5], [1, 1, 1], I)])
        s = import_scene("o.obj", to_obj(v, f), ImportParams(fixed_ids=["block_000"]))
        self.assertEqual(len(s["import"]["overlaps"]), 1)
        self.assertAlmostEqual(s["import"]["overlaps"][0]["depth_m"], 0.2, places=3)
        self.assertTrue(next(b for b in s["blocks"] if b["id"] == "block_000")["fixed"])

    def test_unsupported_and_empty(self):
        with self.assertRaises(SceneError):
            import_scene("x.fbx", b"...")
        with self.assertRaises(SceneError):
            import_scene("x.obj", b"# nothing here\n")


class TestOtherImports(unittest.TestCase):
    def test_block_json(self):
        data = json.dumps({"blocks": [{"id": "w", "dims": [0.2, 3, 2], "pos": [0, 0, 1], "fixed": True},
                                      {"id": "s", "dims": [2, 3, 0.2], "pos": [1, 0, 2.1]}]}).encode()
        s = import_scene("scene.json", data)
        self.assertEqual([b["id"] for b in s["blocks"]], ["w", "s"])
        self.assertTrue(s["blocks"][0]["fixed"])
        self.assertIsNone(s["blocks"][0]["mass"])
        self.assertGreater(s["blocks"][1]["mass"], 0)

    def test_point_cloud_two_clusters(self):
        rng = np.random.default_rng(0)

        def surface(pos, dims, n=8000):
            p = rng.uniform(-0.5, 0.5, (n, 3))
            ax = rng.integers(0, 3, n)
            p[np.arange(n), ax] = np.sign(p[np.arange(n), ax]) * 0.5     # push to a face
            return p * dims + pos

        pts = np.vstack([surface([0, 0, 0.5], [2.0, 1.0, 1.0]), surface([4, 0, 0.25], [1.0, 1.0, 0.5])])
        csv = ("x,y,z\n" + "\n".join(f"{a},{b},{c}" for a, b, c in pts)).encode()
        s = import_scene("scan.csv", csv)
        self.assertEqual(len(s["blocks"]), 2)
        big, small = by_volume(s)
        np.testing.assert_allclose(sorted(big["dims"]), [1.0, 1.0, 2.0], atol=0.05)
        np.testing.assert_allclose(small["pos"], [4, 0, 0.25], atol=0.05)
        self.assertIn("DBSCAN", s["import"]["method"])


if __name__ == "__main__":
    unittest.main()
