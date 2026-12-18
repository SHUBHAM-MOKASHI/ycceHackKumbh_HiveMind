"""Tests for the structural defect CNN. Standard library unittest only (no pytest install).

Run from the repository root:

    python -m unittest models.defect_cnn.tests.test_defect_cnn -v
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import socket
import tempfile
import unittest

import numpy as np
import torch
from PIL import Image
from torch import nn

from models.defect_cnn import MODEL_VERSION
from models.defect_cnn.contract import (
    CONTRACT_NAME,
    build_structural_evidence,
    validate_structural_evidence,
)
from models.defect_cnn.data import (
    DefectDataset,
    ManifestError,
    Sample,
    check_image,
    compute_channel_stats,
    derive_label_space,
    grouped_split,
    load_manifest,
    validate_manifest,
)
from models.defect_cnn.evaluate import compute_metrics, load_checkpoint, run_evaluation, tune_thresholds
from models.defect_cnn.inference import infer_image
from models.defect_cnn.model import DefectCNN, count_parameters
from models.defect_cnn.synthetic import SMOKE_CLASSES, write_smoke_dataset
from models.defect_cnn.train import TrainConfig, compute_pos_weight, run_training


def _make_png(path: str, size=(64, 64), color=(120, 120, 120), mode="RGB") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new(mode, size, color).save(path)
    return path


class TestModel(unittest.TestCase):
    def test_default_architecture_has_four_conv_stages(self):
        model = DefectCNN(num_classes=6, resolution=128)
        self.assertEqual(model.channels, (16, 32, 64, 128))
        conv_layers = [m for m in model.modules() if isinstance(m, nn.Conv2d)]
        self.assertEqual(len(conv_layers), 4)

    def test_forward_output_shape_is_batch_by_classes(self):
        model = DefectCNN(num_classes=6, resolution=128)
        model.eval()
        with torch.no_grad():
            out = model(torch.rand(2, 3, 128, 128))
        self.assertEqual(tuple(out.shape), (2, 6))
        self.assertTrue(torch.isfinite(out).all())

    def test_exact_parameter_count_for_six_classes_at_128(self):
        # 432+32 | 4608+64 | 18432+128 | 73728+256 (conv + BN) ; linear 128*6+6
        model = DefectCNN(num_classes=6, resolution=128)
        self.assertEqual(count_parameters(model), 98454)

    def test_resolution_must_be_divisible_by_pooling(self):
        with self.assertRaises(ValueError):
            DefectCNN(num_classes=6, resolution=100)

    def test_wrong_channel_count_is_rejected(self):
        model = DefectCNN(num_classes=6, resolution=32)
        with self.assertRaises(ValueError):
            model(torch.rand(1, 1, 32, 32))

    def test_multilabel_bce_with_logits_is_finite_and_differentiable(self):
        model = DefectCNN(num_classes=6, resolution=32)
        x = torch.rand(4, 3, 32, 32)
        y = torch.randint(0, 2, (4, 6)).float()
        criterion = nn.BCEWithLogitsLoss(pos_weight=torch.ones(6) * 2.0)
        loss = criterion(model(x), y)
        self.assertTrue(torch.isfinite(loss))
        loss.backward()
        self.assertIsNotNone(model.classifier.weight.grad)


class TestManifestValidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _manifest(self, rows, header=("image_path", "structure_id", "crack", "none")):
        path = os.path.join(self.root, "manifest.csv")
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(header)
            writer.writerows(rows)
        return path

    def test_valid_manifest_loads_labels(self):
        path = self._manifest([["a.png", "S1", "1", "0"], ["b.png", "S2", "0", "1"]])
        manifest = load_manifest(path)
        self.assertEqual(manifest.label_names, ["crack", "none"])
        self.assertEqual(manifest.samples[0].labels, {"crack": 1, "none": 0})
        self.assertEqual(len(manifest.sha256), 64)

    def test_non_binary_label_is_a_hard_error(self):
        path = self._manifest([["a.png", "S1", "2", "0"]])
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_empty_structure_id_is_a_hard_error(self):
        path = self._manifest([["a.png", "", "1", "0"]])
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_missing_structure_column_is_a_hard_error(self):
        path = self._manifest([["a.png", "1", "0"]], header=("image_path", "crack"))
        with self.assertRaises(ManifestError):
            load_manifest(path)

    def test_duplicate_image_path_is_a_hard_error(self):
        path = self._manifest([["a.png", "S1", "1", "0"], ["a.png", "S2", "0", "1"]])
        with self.assertRaises(ManifestError):
            load_manifest(path)


class TestImageIntegrity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_rgb_image_passes(self):
        path = _make_png(os.path.join(self.root, "ok.png"))
        check = check_image(path)
        self.assertTrue(check.ok)
        self.assertEqual(check.size, (64, 64))

    def test_grayscale_image_passes_with_warning(self):
        path = _make_png(os.path.join(self.root, "gray.png"), mode="L", color=100)
        check = check_image(path)
        self.assertTrue(check.ok)
        self.assertTrue(any("converted to RGB" in w for w in check.warnings))

    def test_non_image_file_is_rejected_not_raised(self):
        path = os.path.join(self.root, "fake.png")
        with open(path, "wb") as handle:
            handle.write(b"this is not an image")
        check = check_image(path)
        self.assertFalse(check.ok)
        self.assertTrue(any("cannot decode" in e for e in check.errors))

    def test_tiny_image_is_rejected(self):
        path = _make_png(os.path.join(self.root, "tiny.png"), size=(10, 10))
        self.assertFalse(check_image(path).ok)

    def test_missing_file_is_rejected(self):
        self.assertFalse(check_image(os.path.join(self.root, "nope.png")).ok)

    def test_unsupported_extension_is_rejected(self):
        path = _make_png(os.path.join(self.root, "x.gif"))
        self.assertFalse(check_image(path).ok)


class TestSplitsAndLabels(unittest.TestCase):
    def _samples(self, n_groups=6, per_group=5):
        samples = []
        for g in range(n_groups):
            for i in range(per_group):
                labels = {"crack": int(i % 2 == 0), "none": int(i % 2 == 1)}
                samples.append(Sample(f"/x/g{g}_{i}.png", f"G{g}", labels))
        return samples

    def test_grouped_split_never_shares_a_structure(self):
        splits = grouped_split(self._samples(), seed=0)
        groups = {name: {s.structure_id for s in items} for name, items in splits.items()}
        self.assertFalse(groups["train"] & groups["val"])
        self.assertFalse(groups["train"] & groups["test"])
        self.assertFalse(groups["val"] & groups["test"])
        self.assertEqual(sum(len(v) for v in splits.values()), 30)

    def test_grouped_split_is_reproducible(self):
        a = grouped_split(self._samples(), seed=7)
        b = grouped_split(self._samples(), seed=7)
        self.assertEqual([s.image_path for s in a["test"]], [s.image_path for s in b["test"]])

    def test_grouped_split_requires_three_structures(self):
        with self.assertRaises(ValueError):
            grouped_split(self._samples(n_groups=2), seed=0)

    def test_label_space_excludes_labels_with_too_few_positives(self):
        train = [Sample("a", "1", {"crack": 1, "rare": 0}) for _ in range(10)]
        val = [Sample("b", "2", {"crack": 1, "rare": 0}) for _ in range(10)]
        kept, excluded = derive_label_space(train, val, ["crack", "rare"], min_positives=3)
        self.assertEqual(kept, ["crack"])
        self.assertIn("rare", excluded)

    def test_label_space_raises_when_nothing_is_trainable(self):
        train = [Sample("a", "1", {"crack": 0})]
        with self.assertRaises(ValueError):
            derive_label_space(train, train, ["crack"], min_positives=1)

    def test_pos_weight_is_clipped(self):
        train = [Sample("a", "1", {"crack": 1})] + [Sample("b", "1", {"crack": 0}) for _ in range(999)]
        weights = compute_pos_weight(train, ["crack"], max_weight=10.0)
        self.assertAlmostEqual(float(weights[0]), 10.0, places=5)


class TestMetrics(unittest.TestCase):
    def test_hand_computed_precision_recall_f1(self):
        targets = np.array([[1], [1], [0], [0]])
        probs = np.array([[0.9], [0.4], [0.6], [0.1]])
        metrics = compute_metrics(probs, targets, {"crack": 0.5}, ["crack"])
        row = metrics["per_class"][0]
        self.assertEqual(row["confusion_matrix"], [[1, 1], [1, 1]])
        self.assertAlmostEqual(row["precision"], 0.5)
        self.assertAlmostEqual(row["recall"], 0.5)
        self.assertAlmostEqual(row["f1"], 0.5)

    def test_undefined_precision_is_none_not_zero(self):
        targets = np.array([[1], [0]])
        probs = np.array([[0.1], [0.2]])
        row = compute_metrics(probs, targets, {"crack": 0.5}, ["crack"])["per_class"][0]
        self.assertIsNone(row["precision"])
        self.assertTrue(any("precision undefined" in n for n in row["notes"]))

    def test_threshold_tuning_on_separable_scores_reaches_f1_one(self):
        targets = np.array([[1], [1], [0], [0]])
        probs = np.array([[0.9], [0.8], [0.2], [0.1]])
        tuned = tune_thresholds(probs, targets, ["crack"])
        thr = tuned["thresholds"]["crack"]
        self.assertTrue(0.2 < thr <= 0.8)
        metrics = compute_metrics(probs, targets, tuned["thresholds"], ["crack"])
        self.assertAlmostEqual(metrics["per_class"][0]["f1"], 1.0)

    def test_class_without_validation_positives_is_not_tuned(self):
        targets = np.array([[0], [0]])
        probs = np.array([[0.7], [0.3]])
        tuned = tune_thresholds(probs, targets, ["crack"])
        self.assertEqual(tuned["thresholds"]["crack"], 0.5)
        self.assertIn("NO_VALIDATION_POSITIVES", tuned["status"]["crack"])


class TestDataset(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.samples = [
            Sample(_make_png(os.path.join(self.root, f"i{i}.png"), color=(50 * i, 90, 120)), "S", {"crack": i % 2})
            for i in range(4)
        ]

    def tearDown(self):
        self.tmp.cleanup()

    def test_item_shapes_and_normalisation(self):
        mean, std = compute_channel_stats(self.samples, 32)
        self.assertEqual(len(mean), 3)
        ds = DefectDataset(self.samples, ["crack"], 32, mean, std, augment=False)
        x, y = ds[1]
        self.assertEqual(tuple(x.shape), (3, 32, 32))
        self.assertEqual(tuple(y.shape), (1,))
        self.assertEqual(float(y[0]), 1.0)

    def test_augmentation_never_writes_to_disk(self):
        def digest(path):
            with open(path, "rb") as handle:
                return hashlib.sha256(handle.read()).hexdigest()

        before = {s.image_path: digest(s.image_path) for s in self.samples}
        mean, std = compute_channel_stats(self.samples, 32)
        ds = DefectDataset(self.samples, ["crack"], 32, mean, std, augment=True)
        for index in range(len(ds)):
            x, _ = ds[index]
            self.assertEqual(tuple(x.shape), (3, 32, 32))
        after = {s.image_path: digest(s.image_path) for s in self.samples}
        self.assertEqual(before, after)


class TestEndToEndSmoke(unittest.TestCase):
    """Software smoke test on SYNTHETIC data. Verifies execution, not science."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = cls.tmp.name
        cls.data_dir = os.path.join(cls.root, "data")
        cls.manifest = write_smoke_dataset(cls.data_dir, n_structures=10, per_structure=6, resolution=32, seed=3)
        cls.out_dir = os.path.join(cls.root, "run")
        cls.summary = run_training(
            TrainConfig(
                manifest=cls.manifest,
                out_dir=cls.out_dir,
                resolution=32,
                batch_size=8,
                epochs=2,
                warmup_epochs=1,
                patience=5,
                seed=11,
                device="cpu",
                min_positives=2,
                dataset_name="SYNTHETIC_SMOKE (not scientific data)",
                synthetic_smoke=True,
            )
        )
        cls.ckpt = os.path.join(cls.out_dir, "best.pt")
        cls.split = os.path.join(cls.out_dir, "split.json")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_training_writes_checkpoint_history_and_split(self):
        self.assertTrue(os.path.exists(self.ckpt))
        self.assertTrue(os.path.exists(os.path.join(self.out_dir, "history.json")))
        self.assertTrue(os.path.exists(os.path.join(self.out_dir, "history.csv")))
        with open(os.path.join(self.out_dir, "history.json")) as handle:
            self.assertEqual(len(json.load(handle)), self.summary["epochs_run"])

    def test_test_split_was_not_loaded_during_training(self):
        self.assertEqual(self.summary["test_images_loaded_during_training"], 0)
        with open(self.split) as handle:
            payload = json.load(handle)
        self.assertEqual(payload["structure_leakage_between_splits"], 0)
        self.assertIn("test", payload["splits"])

    def test_checkpoint_metadata_round_trip(self):
        model, meta = load_checkpoint(self.ckpt, torch.device("cpu"))
        self.assertEqual(meta["model_version"], MODEL_VERSION)
        self.assertEqual(meta["resolution"], 32)
        self.assertTrue(meta["synthetic_smoke"])
        self.assertEqual(model.num_classes, len(meta["classes"]))
        self.assertEqual(meta["threshold_status"], "NOT_TUNED")

    def test_test_split_refused_without_validation_thresholds(self):
        empty_out = os.path.join(self.root, "no_thresholds")
        with self.assertRaises(FileNotFoundError):
            run_evaluation(self.ckpt, self.split, "test", empty_out, latency_runs=2)

    def test_tuning_on_test_is_refused(self):
        with self.assertRaises(ValueError):
            run_evaluation(self.ckpt, self.split, "test", os.path.join(self.root, "t"), tune=True, latency_runs=2)

    def test_evaluation_reports_metrics_with_counts_and_latency(self):
        out = os.path.join(self.root, "eval")
        report = run_evaluation(self.ckpt, self.split, "val", out, tune=True, latency_runs=3)
        self.assertEqual(report["thresholds_tuned_on"], "val")
        self.assertIn("macro_f1", report["metrics"])
        self.assertGreater(report["inference_latency"]["mean_ms"], 0.0)
        self.assertTrue(report["class_distribution"]["n_images"] > 0)
        test_report = run_evaluation(self.ckpt, self.split, "test", out, latency_runs=2)
        self.assertEqual(test_report["split"], "test")
        self.assertIn("SYNTHETIC SMOKE", test_report["data_notice"])

    def test_inference_with_thresholds_returns_full_contract_fields(self):
        out = os.path.join(self.root, "eval_inf")
        run_evaluation(self.ckpt, self.split, "val", out, tune=True, latency_runs=2)
        image = _make_png(os.path.join(self.root, "query.png"), size=(96, 96), color=(130, 130, 130))
        result = infer_image(
            image, self.ckpt, os.path.join(out, "thresholds.json"), allow_synthetic_for_testing=True
        )
        self.assertIn(result["prediction_status"], {"OK", "UNCERTAIN"})
        self.assertEqual(set(result["class_decisions"]), set(load_checkpoint(self.ckpt, torch.device("cpu"))[1]["classes"]))
        for score in result["model_scores_uncalibrated"].values():
            self.assertTrue(0.0 <= score <= 1.0)
        self.assertEqual(result["structural_use"], "VISIBLE_OBSERVATION_ONLY")
        self.assertTrue(result["data_provenance"]["synthetic_smoke"])
        self.assertIn("none", result["execution_mode"]["network"])

    def test_inference_without_thresholds_is_uncalibrated_and_predicts_no_labels(self):
        image = _make_png(os.path.join(self.root, "query2.png"), size=(64, 64))
        result = infer_image(image, self.ckpt, thresholds_path=None, allow_synthetic_for_testing=True)
        self.assertEqual(result["prediction_status"], "UNCALIBRATED")
        self.assertIsNone(result["predicted_labels"])
        self.assertIsNotNone(result["model_scores_uncalibrated"])

    def test_missing_model_returns_unknown(self):
        image = _make_png(os.path.join(self.root, "query3.png"))
        result = infer_image(image, os.path.join(self.root, "missing.pt"))
        self.assertEqual(result["prediction_status"], "UNKNOWN")
        self.assertIsNone(result["model_scores_uncalibrated"])

    def test_invalid_input_returns_not_computable(self):
        bad = os.path.join(self.root, "bad.png")
        with open(bad, "wb") as handle:
            handle.write(b"not an image")
        self.assertEqual(infer_image(bad, self.ckpt)["prediction_status"], "NOT_COMPUTABLE")
        self.assertEqual(
            infer_image(os.path.join(self.root, "absent.png"), self.ckpt)["prediction_status"],
            "NOT_COMPUTABLE",
        )

    def test_inference_opens_no_network_sockets(self):
        image = _make_png(os.path.join(self.root, "query4.png"))
        real_socket = socket.socket

        class _Blocked(socket.socket):
            def __init__(self, *args, **kwargs):
                raise RuntimeError("network access attempted during offline inference")

        socket.socket = _Blocked
        try:
            result = infer_image(image, self.ckpt, allow_synthetic_for_testing=True)
        finally:
            socket.socket = real_socket
        self.assertIn(result["prediction_status"], {"UNCALIBRATED", "OK", "UNCERTAIN"})


class TestStructuralContract(unittest.TestCase):
    def _result(self, **overrides):
        base = {
            "model_version": MODEL_VERSION,
            "prediction_status": "OK",
            "status_reason": "test",
            "class_decisions": {"crack": "DETECTED", "none": "NOT_DETECTED"},
            "image_identifier": {"sha256": "ab" * 32},
            "data_provenance": {"checkpoint_sha256": "cd" * 32, "synthetic_smoke": True},
        }
        base.update(overrides)
        return base

    def test_built_evidence_is_valid_and_capacity_is_not_computable(self):
        evidence = build_structural_evidence(self._result())
        self.assertEqual(evidence["contract"], CONTRACT_NAME)
        self.assertEqual(evidence["slab_bearing_capacity"], "NOT_COMPUTABLE")
        self.assertIsNone(evidence["strength_reduction_factor"])
        self.assertEqual(validate_structural_evidence(evidence), [])

    def test_capacity_or_probability_fields_are_rejected(self):
        evidence = build_structural_evidence(self._result())
        evidence["provenance"]["safety_factor"] = 2.4
        errors = validate_structural_evidence(evidence)
        self.assertTrue(any("safety_factor" in e for e in errors))

    def test_non_null_strength_factor_is_rejected(self):
        evidence = build_structural_evidence(self._result())
        evidence["strength_reduction_factor"] = 0.8
        self.assertTrue(validate_structural_evidence(evidence))

    def test_invalid_decision_is_rejected(self):
        evidence = build_structural_evidence(self._result())
        evidence["observations"][0]["decision"] = "PROBABLY"
        self.assertTrue(validate_structural_evidence(evidence))

    def test_missing_required_field_is_rejected(self):
        evidence = build_structural_evidence(self._result())
        del evidence["limitations"]
        self.assertTrue(validate_structural_evidence(evidence))


if __name__ == "__main__":
    unittest.main()
