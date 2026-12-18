"""Tests for the CODEBRIM adapter. Fixtures mirror the verified XML format; no real data.

    python -m unittest models.defect_cnn.tests.test_codebrim -v
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest

from PIL import Image

from models.defect_cnn.adapters import CANONICAL_CLASSES, AdapterError
from models.defect_cnn.codebrim import (
    DEFECT_CLASSES,
    codebrim_manifest,
    parse_annotation,
    structure_id_for,
)
from models.defect_cnn.data import UNKNOWN, grouped_split, load_manifest

FLAGS = ("Background", "Crack", "Spallation", "Efflorescence", "ExposedBars", "CorrosionStain")


def _xml(filename, width, height, objects):
    parts = [
        "<?xml version='1.0' encoding='utf-8'?>\n<annotation>",
        f"<folder>images</folder><filename>{filename}</filename>",
        f"<size><width>{width}</width><height>{height}</height><depth>3</depth></size>",
    ]
    for obj in objects:
        box = obj["box"]
        flags = "".join(f"<{f}>{obj['flags'].get(f, 0)}</{f}>" for f in FLAGS)
        parts.append(
            f"<object><name>{obj.get('name', 'defect')}</name><difficult>{obj.get('difficult', 0)}</difficult>"
            f"<bndbox><xmin>{box[0]}</xmin><ymin>{box[1]}</ymin><xmax>{box[2]}</xmax><ymax>{box[3]}</ymax></bndbox>"
            f"<Defect>{flags}</Defect></object>"
        )
    parts.append("</annotation>")
    return "".join(parts)


class CodebrimFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "original_dataset")
        os.makedirs(os.path.join(self.root, "annotations"))
        os.makedirs(os.path.join(self.root, "images"))
        self.out = os.path.join(self.tmp.name, "out")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, number, objects, size=(400, 300), write_image=True, image_size=None):
        name = f"image_{number:07d}.jpg"
        with open(os.path.join(self.root, "annotations", name[:-4] + ".xml"), "w", encoding="utf-8") as handle:
            handle.write(_xml(name, size[0], size[1], objects))
        if write_image:
            Image.new("RGB", image_size or size, (120, 120, 120)).save(os.path.join(self.root, "images", name))
        return name

    def build(self, **kwargs):
        return codebrim_manifest(self.root, os.path.join(self.out, "crops"), os.path.join(self.out, "m.csv"), **kwargs)

    def rows(self):
        with open(os.path.join(self.out, "m.csv"), newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))


class TestClasses(unittest.TestCase):
    def test_canonical_classes_include_all_five_codebrim_defects(self):
        self.assertIn("efflorescence", CANONICAL_CLASSES)
        self.assertEqual(
            set(DEFECT_CLASSES),
            {"crack", "spalling", "efflorescence", "exposed_reinforcement", "corrosion"},
        )


class TestParse(CodebrimFixture):
    def test_parses_multi_label_box(self):
        self.add(1, [{"box": (10, 20, 110, 220), "flags": {"Spallation": 1, "ExposedBars": 1, "CorrosionStain": 1}}])
        ann = parse_annotation(os.path.join(self.root, "annotations", "image_0000001.xml"))
        self.assertEqual((ann.width, ann.height, len(ann.boxes)), (400, 300, 1))
        self.assertEqual(ann.boxes[0].flags["ExposedBars"], 1)
        self.assertEqual(ann.boxes[0].flags["Crack"], 0)

    def test_box_outside_image_rejected(self):
        self.add(1, [{"box": (10, 20, 500, 220), "flags": {"Crack": 1}}])
        with self.assertRaises(AdapterError):
            parse_annotation(os.path.join(self.root, "annotations", "image_0000001.xml"))

    def test_non_binary_flag_rejected(self):
        self.add(1, [{"box": (10, 20, 110, 220), "flags": {"Crack": 2}}])
        with self.assertRaises(AdapterError):
            parse_annotation(os.path.join(self.root, "annotations", "image_0000001.xml"))


class TestManifest(CodebrimFixture):
    def test_labels_background_and_skips(self):
        self.add(1, [
            {"box": (10, 10, 110, 110), "flags": {"Crack": 1, "Efflorescence": 1}},
            {"box": (150, 10, 250, 110), "flags": {"Background": 1}},
            {"box": (10, 150, 110, 250), "flags": {}},                       # no flag -> skipped
            {"box": (300, 150, 310, 160), "flags": {"Crack": 1}},             # 10 px -> too small
        ])
        report = self.build(margin=0.0)
        self.assertEqual(report["counts"]["crops_written"], 2)
        self.assertEqual(report["counts"]["skipped_no_flag"], 1)
        self.assertEqual(report["counts"]["skipped_too_small"], 1)
        rows = self.rows()
        defect, background = rows
        self.assertEqual((defect["crack"], defect["efflorescence"], defect["spalling"], defect["none"]), ("1", "1", "0", "0"))
        self.assertEqual(defect["other_unknown"], "")  # not annotated by CODEBRIM -> unknown, never 0
        self.assertEqual(background["none"], "1")
        self.assertTrue(all(background[c] == "0" for c in DEFECT_CLASSES))
        loaded = load_manifest(os.path.join(self.out, "m.csv"))
        self.assertEqual(loaded.samples[0].labels["other_unknown"], UNKNOWN)
        with Image.open(loaded.samples[0].image_path) as crop:
            self.assertEqual(crop.size, (100, 100))

    def test_background_with_defect_is_contradictory(self):
        self.add(1, [{"box": (10, 10, 110, 110), "flags": {"Background": 1, "Crack": 1}}])
        with self.assertRaises(AdapterError):
            self.build()

    def test_margin_is_clamped_to_image(self):
        self.add(1, [{"box": (0, 0, 100, 100), "flags": {"Crack": 1}}])
        self.build(margin=0.5)
        with open(os.path.join(self.out, "m_crops_meta.csv"), newline="", encoding="utf-8") as handle:
            meta = list(csv.DictReader(handle))
        self.assertEqual(meta[0]["crop_xyxy"], "0 0 150 150")

    def test_missing_image_fails_unless_allowed(self):
        self.add(1, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}}])
        self.add(2, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}}], write_image=False)
        with self.assertRaises(AdapterError):
            self.build()
        report = self.build(allow_missing_images=True)
        self.assertTrue(report["partial_build"])
        self.assertEqual(report["missing_images"], 1)

    def test_image_size_mismatch_rejected(self):
        self.add(1, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}}], image_size=(300, 400))
        with self.assertRaises(AdapterError):
            self.build()

    def test_image_size_mismatch_excluded_and_listed_when_opted_in(self):
        self.add(1, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}}])
        self.add(2, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}},
                     {"box": (20, 20, 90, 90), "flags": {"Spallation": 1}}], image_size=(300, 400))
        report = self.build(skip_size_mismatch=True)
        self.assertEqual(report["size_mismatch_excluded_images"], 1)
        self.assertEqual(report["size_mismatch_excluded_boxes"], 2)
        self.assertEqual(report["size_mismatch_excluded"][0]["file_size"], [300, 400])
        self.assertEqual(report["counts"]["crops_written"], 1)  # only the consistent image's box

    def test_difficult_exclusion(self):
        self.add(1, [
            {"box": (10, 10, 110, 110), "flags": {"Crack": 1}, "difficult": 1},
            {"box": (150, 10, 250, 110), "flags": {"Crack": 1}},
        ])
        self.assertEqual(self.build(include_difficult=False)["counts"]["skipped_difficult"], 1)

    def test_max_side_downscales(self):
        self.add(1, [{"box": (0, 0, 400, 200), "flags": {"Crack": 1}}])
        self.build(margin=0.0, max_side_px=100)
        with Image.open(load_manifest(os.path.join(self.out, "m.csv")).samples[0].image_path) as crop:
            self.assertEqual(crop.size, (100, 50))

    def test_report_written_with_params(self):
        self.add(1, [{"box": (10, 10, 110, 110), "flags": {"Crack": 1}}])
        self.build(margin=0.2)
        with open(os.path.join(self.out, "m_report.json"), encoding="utf-8") as handle:
            report = json.load(handle)
        self.assertEqual(report["params"]["margin"], 0.2)
        self.assertEqual(report["positives_per_class"]["crack"], 1)


class TestStatistics(CodebrimFixture):
    def test_counts_and_cooccurrence(self):
        self.add(1, [
            {"box": (10, 10, 110, 110), "flags": {"Spallation": 1, "ExposedBars": 1}},
            {"box": (150, 10, 250, 110), "flags": {"Crack": 1}, "difficult": 1},
        ])
        self.add(2, [], write_image=False)
        from models.defect_cnn.codebrim import annotation_statistics

        stats = annotation_statistics(
            os.path.join(self.root, "annotations"),
            image_names=["image_0000001.jpg", "image_0000002.jpg", "image_0000003.jpg"],
        )
        self.assertEqual(stats["counts"], {"xml_files": 2, "boxes": 2, "difficult": 1, "xml_without_boxes": 1})
        self.assertEqual(stats["boxes_per_flag"]["Spallation"], 1)
        self.assertEqual(stats["pairwise_cooccurrence"], {"Spallation&ExposedBars": 1})
        self.assertEqual(stats["images_without_xml"], 1)


class TestGrouping(CodebrimFixture):
    def test_structure_id_per_image_and_block(self):
        self.assertEqual(structure_id_for("image_0000074.jpg", 1), "CODEBRIM-image_0000074")
        self.assertEqual(structure_id_for("image_0000074.jpg", 10), structure_id_for("image_0000079.jpg", 10))
        self.assertNotEqual(structure_id_for("image_0000079.jpg", 10), structure_id_for("image_0000080.jpg", 10))
        with self.assertRaises(AdapterError):
            structure_id_for("photo.jpg", 10)

    def test_crops_of_one_image_never_cross_splits(self):
        for number in range(1, 13):
            self.add(number, [
                {"box": (10, 10, 110, 110), "flags": {"Crack": 1}},
                {"box": (150, 10, 250, 110), "flags": {"Spallation": 1}},
            ])
        self.build()
        splits = grouped_split(load_manifest(os.path.join(self.out, "m.csv")).samples, seed=0)
        owner = {}
        for name, samples in splits.items():
            for sample in samples:
                self.assertEqual(owner.setdefault(sample.structure_id, name), name)


if __name__ == "__main__":
    unittest.main()
