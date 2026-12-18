"""Tests for Phase 2B: unknown labels, tiling, dataset adapters, production inference gate.

Standard library unittest only. Run from the repository root:

    python -m unittest models.defect_cnn.tests.test_phase2b -v
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
import unittest

import numpy as np
import torch
from PIL import Image, ImageDraw

from models.defect_cnn.adapters import (
    AdapterError,
    generic_table_manifest,
    sdnet2018_manifest,
    summarize_manifest,
)
from models.defect_cnn.data import (
    UNKNOWN,
    Sample,
    class_distribution,
    compute_channel_stats,
    derive_label_space,
    grouped_split,
    load_manifest,
    validate_manifest,
)
from models.defect_cnn.evaluate import compute_metrics, run_evaluation
from models.defect_cnn.inference import infer_image
from models.defect_cnn.synthetic import write_smoke_dataset
from models.defect_cnn.tiling import TilingError, extract_tiles, tile_boxes, tile_origins
from models.defect_cnn.train import TrainConfig, compute_pos_weight, masked_bce, run_training


def _png(path, size=(64, 64), color=(120, 120, 120)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


class TestUnknownLabels(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_blank_cell_is_unknown_not_negative(self):
        path = os.path.join(self.root, "m.csv")
        with open(path, "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h)
            w.writerow(["image_path", "structure_id", "crack", "spalling"])
            w.writerow(["a.png", "S1", "1", ""])
            w.writerow(["b.png", "S2", "0", "1"])
        manifest = load_manifest(path)
        self.assertEqual(manifest.samples[0].labels["spalling"], UNKNOWN)
        self.assertEqual(manifest.samples[1].labels["spalling"], 1)

    def test_other_values_still_rejected(self):
        path = os.path.join(self.root, "m2.csv")
        with open(path, "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h)
            w.writerow(["image_path", "structure_id", "crack"])
            w.writerow(["a.png", "S1", "yes"])
        from models.defect_cnn.data import ManifestError
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_masked_bce_ignores_unknown_entries(self):
        logits = torch.zeros(1, 2)
        targets = torch.tensor([[1.0, -1.0]])
        loss = masked_bce(logits, targets, torch.ones(2))
        self.assertAlmostEqual(float(loss), float(np.log(2.0)), places=5)

    def test_masked_bce_all_unknown_is_zero_not_nan(self):
        loss = masked_bce(torch.zeros(2, 2), -torch.ones(2, 2), torch.ones(2))
        self.assertEqual(float(loss), 0.0)

    def test_metrics_exclude_unknown_cells(self):
        targets = np.array([[1], [-1], [0]])
        probs = np.array([[0.9], [0.9], [0.1]])
        row = compute_metrics(probs, targets, {"crack": 0.5}, ["crack"])["per_class"][0]
        self.assertEqual(row["support_unknown"], 1)
        self.assertEqual(row["support_positive"], 1)
        self.assertEqual(row["support_negative"], 1)
        self.assertAlmostEqual(row["precision"], 1.0)
        self.assertAlmostEqual(row["recall"], 1.0)

    def test_class_distribution_reports_unknown(self):
        samples = [Sample("a", "1", {"crack": 1}), Sample("b", "1", {"crack": UNKNOWN}), Sample("c", "2", {"crack": 0})]
        dist = class_distribution(samples, ["crack"])
        self.assertEqual(dist["positives"]["crack"], 1)
        self.assertEqual(dist["negatives"]["crack"], 1)
        self.assertEqual(dist["unknown"]["crack"], 1)

    def test_pos_weight_and_label_space_ignore_unknown(self):
        # 2 known positives, 1 known negative, 50 unknown: unknowns must not count as negatives
        train = [Sample("a", "1", {"crack": 1}), Sample("b", "1", {"crack": 1}),
                 Sample("c", "1", {"crack": 0})] + [Sample("d", "1", {"crack": UNKNOWN}) for _ in range(50)]
        w = compute_pos_weight(train, ["crack"], max_weight=10.0)
        self.assertAlmostEqual(float(w[0]), 1.0)  # neg/pos = 1/2 clipped to 1; unknowns ignored
        val = [Sample("e", "2", {"crack": 1}) for _ in range(3)]
        kept, excluded = derive_label_space(train, val, ["crack"], min_positives=2)
        self.assertEqual(kept, ["crack"])
        self.assertFalse(excluded)


class TestTiling(unittest.TestCase):
    def test_origins_cover_the_whole_axis_including_the_last_pixel(self):
        origins = tile_origins(500, 128, 64)
        self.assertEqual(origins[0], 0)
        self.assertEqual(origins[-1], 500 - 128)
        covered = np.zeros(500, dtype=bool)
        for o in origins:
            covered[o:o + 128] = True
        self.assertTrue(covered.all())

    def test_boxes_cover_every_pixel(self):
        boxes = tile_boxes(300, 200, 128, 64)
        mask = np.zeros((200, 300), dtype=bool)
        for left, top, right, bottom in boxes:
            mask[top:bottom, left:right] = True
        self.assertTrue(mask.all())

    def test_tiles_are_native_resolution(self):
        img = Image.new("RGB", (300, 200), (10, 10, 10))
        tiles, boxes = extract_tiles(img, 128, 64)
        self.assertEqual(len(tiles), len(boxes))
        self.assertTrue(all(t.size == (128, 128) for t in tiles))

    def test_thin_crack_survives_tiling_but_not_whole_image_resize(self):
        size = 512
        img = Image.new("RGB", (size, size), (200, 200, 200))
        draw = ImageDraw.Draw(img)
        draw.line([(256, 0), (256, size)], fill=(20, 20, 20), width=2)  # 2-pixel crack
        tile_min = min(int(np.asarray(t).min()) for t in extract_tiles(img, 128, 64)[0])
        resized_min = int(np.asarray(img.resize((128, 128), Image.BILINEAR)).min())
        self.assertLessEqual(tile_min, 25)
        self.assertGreater(resized_min, 80)  # the crack is averaged into the background

    def test_too_many_tiles_is_refused_not_silently_truncated(self):
        img = Image.new("RGB", (2000, 2000), (0, 0, 0))
        with self.assertRaises(TilingError):
            extract_tiles(img, 128, 16)

    def test_image_smaller_than_tile_is_refused(self):
        with self.assertRaises(TilingError):
            extract_tiles(Image.new("RGB", (100, 100)), 128, 64)


class TestSdnetAdapter(unittest.TestCase):
    """Uses a small synthetic FOLDER TREE that mimics the shape of SDNET2018. Not the real data."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.tree = os.path.join(self.root, "tree")
        files = {
            "D/CD/1001-1.png": None, "D/UD/1002-1.png": None,
            "P/CP/2001-1.png": None, "P/UP/2002-1.png": None,
            "W/CW/3001-1.png": None, "W/UW/3002-1.png": None,
            "D/XX/9-1.png": None,  # unmapped folder: must be reported, not guessed
        }
        for rel in files:
            _png(os.path.join(self.tree, rel))
        self.manifest = os.path.join(self.root, "out", "manifest.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_crack_label_is_set_and_everything_else_is_unknown(self):
        info = sdnet2018_manifest(
            self.tree, self.manifest,
            crack_folders=["CD", "CP", "CW"], nocrack_folders=["UD", "UP", "UW"],
            group_pattern=r"^(\d+)-",
        )
        self.assertEqual(info["rows"], 6)
        self.assertIn("D/XX", info["unmapped_folders"])
        with open(self.manifest, newline="", encoding="utf-8") as h:
            rows = list(csv.DictReader(h))
        for row in rows:
            self.assertIn(row["crack"], ("0", "1"))
            self.assertEqual(row["spalling"], "")
            self.assertEqual(row["none"], "")  # uncracked is NOT 'no visible defect'
            self.assertEqual(row["corrosion"], "")

    def test_structure_ids_are_preserved_and_manifest_loads(self):
        sdnet2018_manifest(self.tree, self.manifest, ["CD", "CP", "CW"], ["UD", "UP", "UW"], r"^(\d+)-")
        manifest = load_manifest(self.manifest)
        ids = {s.structure_id for s in manifest.samples}
        self.assertIn("SDNET2018-1001", ids)
        self.assertEqual(len(ids), 6)

    def test_split_from_adapter_output_never_shares_a_structure(self):
        sdnet2018_manifest(self.tree, self.manifest, ["CD", "CP", "CW"], ["UD", "UP", "UW"], r"^(\d+)-")
        samples = validate_manifest(load_manifest(self.manifest))["valid_samples"]
        splits = grouped_split(samples, seed=0)
        groups = {k: {s.structure_id for s in v} for k, v in splits.items()}
        self.assertFalse(groups["train"] & groups["val"])
        self.assertFalse(groups["train"] & groups["test"])
        self.assertFalse(groups["val"] & groups["test"])

    def test_ambiguous_folder_listed_both_ways_is_refused(self):
        with self.assertRaises(AdapterError):
            sdnet2018_manifest(self.tree, self.manifest, ["CD", "UD"], ["UD"], r"^(\d+)-")

    def test_missing_group_pattern_match_is_refused(self):
        with self.assertRaises(AdapterError):
            sdnet2018_manifest(self.tree, self.manifest, ["CD", "CP", "CW"], ["UD", "UP", "UW"], r"^zz(\d+)")

    def test_folders_must_be_given_explicitly(self):
        with self.assertRaises(AdapterError):
            sdnet2018_manifest(self.tree, self.manifest, [], ["UD"], r"^(\d+)-")


class TestGenericTableAdapter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.img_dir = os.path.join(self.root, "imgs")
        self.names = []
        for i in range(3):
            name = f"img{i}.png"
            _png(os.path.join(self.img_dir, name))
            self.names.append(name)
        self.source = os.path.join(self.root, "source.csv")

    def tearDown(self):
        self.tmp.cleanup()

    def _write_source(self, cells):
        with open(self.source, "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h)
            w.writerow(["file", "structure", "c_crack", "c_spall"])
            for name, (grp, a, b) in zip(self.names, cells):
                w.writerow([name, grp, a, b])

    def test_blank_source_cells_stay_unknown(self):
        self._write_source([("S1", "1", ""), ("S1", "0", "1"), ("", "", "")])
        # third row has empty group -> must be refused; test that separately
        with self.assertRaises(AdapterError):
            generic_table_manifest(self.source, self.img_dir, os.path.join(self.root, "m.csv"),
                                   "file", "structure", {"c_crack": "crack", "c_spall": "spalling"})
        self._write_source([("S1", "1", ""), ("S1", "0", "1"), ("S2", "1", "0")])
        out = os.path.join(self.root, "m.csv")
        generic_table_manifest(self.source, self.img_dir, out, "file", "structure",
                               {"c_crack": "crack", "c_spall": "spalling"})
        loaded = load_manifest(out)
        self.assertEqual(loaded.samples[0].labels["spalling"], UNKNOWN)
        self.assertEqual(loaded.samples[0].labels["crack"], 1)
        self.assertEqual(loaded.samples[2].labels["spalling"], 0)
        self.assertEqual(loaded.samples[0].labels["corrosion"], UNKNOWN)  # not mapped -> unknown

    def test_invalid_source_value_is_refused(self):
        self._write_source([("S1", "yes", ""), ("S2", "0", ""), ("S3", "1", "")])
        with self.assertRaises(AdapterError):
            generic_table_manifest(self.source, self.img_dir, os.path.join(self.root, "m.csv"),
                                   "file", "structure", {"c_crack": "crack"})

    def test_missing_image_file_is_refused(self):
        self._write_source([("S1", "1", ""), ("S2", "0", ""), ("S3", "1", "")])
        os.remove(os.path.join(self.img_dir, "img1.png"))
        with self.assertRaises(AdapterError):
            generic_table_manifest(self.source, self.img_dir, os.path.join(self.root, "m.csv"),
                                   "file", "structure", {"c_crack": "crack"})

    def test_unknown_target_class_is_refused(self):
        self._write_source([("S1", "1", ""), ("S2", "0", ""), ("S3", "1", "")])
        with self.assertRaises(AdapterError):
            generic_table_manifest(self.source, self.img_dir, os.path.join(self.root, "m.csv"),
                                   "file", "structure", {"c_crack": "cracks_typo"})

    def test_summary_counts_unknowns(self):
        self._write_source([("S1", "1", ""), ("S2", "0", ""), ("S3", "1", "")])
        out = os.path.join(self.root, "m.csv")
        generic_table_manifest(self.source, self.img_dir, out, "file", "structure", {"c_crack": "crack"})
        summary = summarize_manifest(out)
        self.assertEqual(summary["rows"], 3)
        self.assertEqual(summary["classes"]["crack"]["positive"], 2)
        self.assertEqual(summary["classes"]["crack"]["negative"], 1)
        self.assertEqual(summary["classes"]["spalling"]["unknown"], 3)


class TestProductionGate(unittest.TestCase):
    """The production gate must refuse synthetic checkpoints and unvalidated real ones."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = cls.tmp.name
        data = os.path.join(cls.root, "data")
        manifest = write_smoke_dataset(data, n_structures=10, per_structure=6, resolution=32, seed=5)
        # Same dataset, but the run is NOT flagged synthetic, so it exercises the real gate path.
        # The data is still synthetic in content. The gate cannot know that from the file, so the
        # dataset_name below says so, and the test asserts the gate still requires a test record.
        cls.run_dir = os.path.join(cls.root, "run")
        run_training(TrainConfig(
            manifest=manifest, out_dir=cls.run_dir, resolution=32, batch_size=8, epochs=2,
            warmup_epochs=1, seed=21, device="cpu", min_positives=2,
            dataset_name="GATE_TEST_NOT_SCIENTIFIC", synthetic_smoke=False,
        ))
        cls.ckpt = os.path.join(cls.run_dir, "best.pt")
        cls.split = os.path.join(cls.run_dir, "split.json")
        cls.eval_dir = os.path.join(cls.root, "eval")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def _image(self, name):
        return _png(os.path.join(self.root, name), size=(96, 96), color=(130, 130, 130))

    def test_synthetic_checkpoint_refused_by_default(self):
        synth_dir = os.path.join(self.root, "synth_run")
        manifest = write_smoke_dataset(os.path.join(self.root, "sd"), n_structures=10, per_structure=6, resolution=32, seed=9)
        run_training(TrainConfig(manifest=manifest, out_dir=synth_dir, resolution=32, batch_size=8,
                                 epochs=1, seed=2, device="cpu", min_positives=2, synthetic_smoke=True))
        result = infer_image(self._image("gate_s.png"), os.path.join(synth_dir, "best.pt"))
        self.assertEqual(result["prediction_status"], "REFUSED_SYNTHETIC")
        self.assertIsNone(result["model_scores_uncalibrated"])
        self.assertIsNone(result["predicted_labels"])

    def test_real_checkpoint_without_test_record_is_not_validated(self):
        out = os.path.join(self.root, "eval_nov")
        run_evaluation(self.ckpt, self.split, "val", out, tune=True, latency_runs=2)
        result = infer_image(self._image("gate_r1.png"), self.ckpt, os.path.join(out, "thresholds.json"))
        self.assertEqual(result["prediction_status"], "NOT_VALIDATED")
        self.assertIsNone(result["predicted_labels"])
        self.assertIsNotNone(result["model_scores_uncalibrated"])

    def test_real_checkpoint_with_test_record_emits_labels(self):
        run_evaluation(self.ckpt, self.split, "val", self.eval_dir, tune=True, latency_runs=2)
        run_evaluation(self.ckpt, self.split, "test", self.eval_dir, latency_runs=2)
        self.assertTrue(os.path.exists(os.path.join(self.eval_dir, "validation_record.json")))
        result = infer_image(self._image("gate_r2.png"), self.ckpt, os.path.join(self.eval_dir, "thresholds.json"))
        self.assertIn(result["prediction_status"], {"OK", "UNCERTAIN"})
        self.assertIsNotNone(result["predicted_labels"])

    def test_record_for_other_thresholds_does_not_validate(self):
        other = os.path.join(self.root, "eval_other")
        run_evaluation(self.ckpt, self.split, "val", other, tune=True, latency_runs=2)
        # Same checkpoint, different thresholds file (edited) -> hash mismatch -> not validated
        path = os.path.join(other, "thresholds.json")
        with open(path, encoding="utf-8") as h:
            payload = json.load(h)
        payload["thresholds"] = {k: 0.31 for k in payload["thresholds"]}
        payload["uncertain_bands"] = {k: [0.21, 0.41] for k in payload["thresholds"]}
        with open(path, "w", encoding="utf-8") as h:
            json.dump(payload, h)
        run_evaluation(self.ckpt, self.split, "test", other, latency_runs=2)  # uses the edited file
        # Edit again after the record was written: the record no longer matches
        payload["thresholds"] = {k: 0.9 for k in payload["thresholds"]}
        with open(path, "w", encoding="utf-8") as h:
            json.dump(payload, h)
        result = infer_image(self._image("gate_r3.png"), self.ckpt, path)
        self.assertEqual(result["prediction_status"], "NOT_VALIDATED")

    def test_tile_mode_scores_every_tile_and_reports_count(self):
        result = infer_image(self._image("gate_t.png"), self.ckpt, mode="tile", allow_synthetic_for_testing=True)
        self.assertGreater(result["scoring_mode"]["tile_count"], 1)
        self.assertEqual(result["scoring_mode"]["mode"], "tile")

    def test_tile_mode_refuses_image_smaller_than_tile(self):
        # A 128 px model tiles at 128 px; a 96 px photograph cannot be covered without padding.
        manifest = write_smoke_dataset(os.path.join(self.root, "d128"), n_structures=10, per_structure=6,
                                       resolution=128, seed=8)
        run128 = os.path.join(self.root, "run128")
        run_training(TrainConfig(manifest=manifest, out_dir=run128, resolution=128, batch_size=8, epochs=1,
                                 seed=3, device="cpu", min_positives=2, synthetic_smoke=True))
        small = _png(os.path.join(self.root, "small96.png"), size=(96, 96))
        result = infer_image(small, os.path.join(run128, "best.pt"), mode="tile",
                             allow_synthetic_for_testing=True)
        self.assertEqual(result["prediction_status"], "NOT_COMPUTABLE")
        self.assertIn("tiling", result["status_reason"])


class TestTrainingMetadataAndLeakage(unittest.TestCase):
    def test_checkpoint_declares_label_policy_and_unvalidated_status(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        manifest = write_smoke_dataset(os.path.join(tmp.name, "d"), n_structures=10, per_structure=6, resolution=32, seed=4)
        out = os.path.join(tmp.name, "r")
        run_training(TrainConfig(manifest=manifest, out_dir=out, resolution=32, batch_size=8, epochs=1,
                                 seed=1, device="cpu", min_positives=2, synthetic_smoke=True))
        payload = torch.load(os.path.join(out, "best.pt"), weights_only=True)
        self.assertEqual(payload["meta"]["validation_status"], "NOT_VALIDATED")
        self.assertIn("UNKNOWN", payload["meta"]["label_policy"])


if __name__ == "__main__":
    unittest.main()
