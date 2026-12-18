"""Tests for same-surface grouping (needs opencv-python-headless; skipped without it)."""

from __future__ import annotations

import csv
import os
import tempfile
import unittest

import numpy as np
from PIL import Image

try:
    import cv2  # noqa: F401
    HAVE_CV2 = True
except ImportError:
    HAVE_CV2 = False

from models.defect_cnn.adapters import AdapterError
from models.defect_cnn.codebrim import codebrim_manifest
from models.defect_cnn.codebrim_groups import connected_groups, read_groups, write_groups
from models.defect_cnn.tests.test_codebrim import _xml


def texture(seed: int, size=(800, 600)) -> np.ndarray:
    """Blob-and-line texture with plenty of corners, unique per seed."""
    import cv2

    rng = np.random.default_rng(seed)
    img = np.full((size[1], size[0]), 128, np.uint8)
    for _ in range(250):
        c = (int(rng.integers(0, size[0])), int(rng.integers(0, size[1])))
        shade = int(rng.integers(0, 256))
        if rng.random() < 0.5:
            cv2.circle(img, c, int(rng.integers(3, 25)), shade, -1)
        else:
            d = (c[0] + int(rng.integers(-60, 60)), c[1] + int(rng.integers(-60, 60)))
            cv2.line(img, c, d, shade, int(rng.integers(1, 5)))
    return img


def warped(img: np.ndarray) -> np.ndarray:
    """Another viewpoint: perspective warp, brightness change and noise."""
    import cv2

    h, w = img.shape
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[40, 30], [w - 20, 10], [w - 50, h - 25], [15, h - 40]])
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=128)
    noise = np.random.default_rng(99).normal(0, 4, out.shape)
    return np.clip(out.astype(float) * 0.8 + 20 + noise, 0, 255).astype(np.uint8)


class TestUnionFind(unittest.TestCase):
    def test_transitive_and_stable_ids(self):
        names = ["a.jpg", "b.jpg", "c.jpg", "d.jpg", "e.jpg"]
        g = connected_groups(names, [(0, 2), (2, 4)])
        self.assertEqual(g["a.jpg"], g["c.jpg"])
        self.assertEqual(g["a.jpg"], g["e.jpg"])
        self.assertNotEqual(g["a.jpg"], g["b.jpg"])
        self.assertNotEqual(g["b.jpg"], g["d.jpg"])
        self.assertEqual(len(set(g.values())), 3)
        self.assertEqual(g, connected_groups(names, [(2, 4), (0, 2)]))  # order-independent

    def test_csv_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            g = connected_groups(["x.jpg", "y.jpg"], [(0, 1)])
            path = os.path.join(tmp, "g.csv")
            write_groups(path, g)
            self.assertEqual(read_groups(path), g)
            with open(path, newline="") as handle:
                self.assertEqual({r["group_size"] for r in csv.DictReader(handle)}, {"2"})


@unittest.skipUnless(HAVE_CV2, "opencv-python-headless not installed")
class TestVerification(unittest.TestCase):
    def test_same_surface_links_and_different_surface_does_not(self):
        from models.defect_cnn.codebrim_groups import is_link, run

        with tempfile.TemporaryDirectory() as tmp:
            base = texture(1)
            imgs = {"image_0000001.jpg": base, "image_0000002.jpg": warped(base),
                    "image_0000003.jpg": texture(2), "image_0000004.jpg": texture(3)}
            for name, arr in imgs.items():
                Image.fromarray(arr).convert("RGB").save(os.path.join(tmp, name), quality=92)
            names = sorted(imgs)
            out = os.path.join(tmp, "groups.csv")
            report = run(tmp, names, out, top_k=3, min_inliers=40, min_spread=0.02, workers=1)
            g = read_groups(out)
            self.assertEqual(g["image_0000001.jpg"], g["image_0000002.jpg"])
            self.assertEqual(len({g["image_0000001.jpg"], g["image_0000003.jpg"], g["image_0000004.jpg"]}), 3)
            self.assertEqual(report["links"], 1)
            self.assertFalse(is_link({"inliers": 500, "spread_a": 0.001, "spread_b": 0.5}, 40, 0.02))


class TestManifestUsesGroups(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "original_dataset")
        for sub in ("annotations", "images"):
            os.makedirs(os.path.join(self.root, sub))
        for n in (1, 2, 3):
            name = f"image_{n:07d}.jpg"
            with open(os.path.join(self.root, "annotations", name[:-4] + ".xml"), "w", encoding="utf-8") as h:
                h.write(_xml(name, 400, 300, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}}]))
            Image.new("RGB", (400, 300), (120, 120, 120)).save(os.path.join(self.root, "images", name))

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, groups):
        path = os.path.join(self.tmp.name, "groups.csv")
        write_groups(path, groups)
        out = os.path.join(self.tmp.name, "out")
        codebrim_manifest(self.root, os.path.join(out, "crops"), os.path.join(out, "m.csv"), groups_csv=path)
        with open(os.path.join(out, "m.csv"), newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    def test_structure_id_from_groups(self):
        rows = self.build({"image_0000001.jpg": "G1", "image_0000002.jpg": "G1", "image_0000003.jpg": "G2"})
        self.assertEqual(sorted(r["structure_id"] for r in rows), ["G1", "G1", "G2"])

    def test_image_missing_from_groups_fails(self):
        with self.assertRaises(AdapterError):
            self.build({"image_0000001.jpg": "G1", "image_0000002.jpg": "G1"})


if __name__ == "__main__":
    unittest.main()


class TestFromPairs(unittest.TestCase):
    def test_groups_from_saved_pairs_apply_threshold_and_spread(self):
        import numpy as np

        from models.defect_cnn.codebrim_groups import read_groups, run

        names = ["a.jpg", "b.jpg", "c.jpg", "d.jpg"]
        rows = np.array([
            [0, 1, 90, 35, 0.2, 0.3],    # linked
            [1, 2, 90, 35, 0.01, 0.3],   # enough inliers, inliers clustered -> not linked
            [2, 3, 60, 29, 0.5, 0.5],    # below threshold -> not linked
        ], dtype=np.float64)
        with tempfile.TemporaryDirectory() as tmp:
            pairs = os.path.join(tmp, "pairs.npy")
            np.save(pairs, rows)
            out = os.path.join(tmp, "groups.csv")
            report = run(tmp, names, out, from_pairs=pairs)
            g = read_groups(out)
            self.assertEqual(g["a.jpg"], g["b.jpg"])
            self.assertEqual(len({g["b.jpg"], g["c.jpg"], g["d.jpg"]}), 3)
            self.assertEqual(report["links"], 1)
            self.assertEqual(report["params"]["min_inliers"], 30)
            with self.assertRaises(ValueError):
                run(tmp, names[:2], out, from_pairs=pairs)    # names do not match the saved run
