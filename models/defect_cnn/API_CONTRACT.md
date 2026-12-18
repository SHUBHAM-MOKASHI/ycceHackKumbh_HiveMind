# Defect CNN: API and structural integration contract (v1.0)

Shared by the frontend (Ish / Antigravity) and backend (Shub). Schemas are not yet committed
under `schemas/`; this document is the proposal to agree on.

## 1. Inference result (`models.defect_cnn.inference.infer_image`)

Returned for one local image. Keys are always present; values are `null` when not computable.

| Key | Type | Meaning |
|---|---|---|
| `image_identifier` | `{basename, sha256}` or null | Identity of the input file |
| `model_version` | string | e.g. `defect-cnn-0.1.0` |
| `prediction_status` | enum | `OK`, `UNCERTAIN`, `UNCALIBRATED`, `UNKNOWN`, `NOT_COMPUTABLE` |
| `status_reason` | string | Plain-language reason |
| `predicted_labels` | list or null | Classes with decision `DETECTED`; null when uncalibrated or invalid |
| `class_decisions` | map or null | Per class: `DETECTED`, `NOT_DETECTED` or `UNCERTAIN` |
| `model_scores_uncalibrated` | map or null | Sigmoid scores. **Not calibrated probabilities.** |
| `thresholds` | map or null | Validation-tuned threshold per class |
| `uncertain_bands` | map or null | `[low, high]` per class; scores inside the band are `UNCERTAIN` |
| `input_warnings` | list | Integrity and quality warnings, plus synthetic-data notices |
| `model_limitations` | list | Fixed limitation statements to display |
| `execution_mode` | object | Device, network statement (`none`), single image |
| `data_provenance` | object or null | Checkpoint and manifest hashes, dataset name, synthetic flag |
| `structural_use` | string | Always `VISIBLE_OBSERVATION_ONLY` |

### Status meanings

| Status | When | What the UI must show |
|---|---|---|
| `OK` | Thresholds available; every class clearly inside or outside its band | Labels with "engineer review required" |
| `UNCERTAIN` | At least one class inside its band, or quality warnings | "Uncertain. Engineer review required." Never "no defect" |
| `UNCALIBRATED` | Model present but no validation-tuned thresholds | Scores only, marked uncalibrated; no labels |
| `UNKNOWN` | Checkpoint missing | "Model unavailable. No prediction." |
| `NOT_COMPUTABLE` | Input missing or not a valid image | The reason in `status_reason` |

## 2. Structural evidence (`models.defect_cnn.contract`)

`build_structural_evidence(result)` converts a result for the structural engine.
`validate_structural_evidence(payload)` returns a list of violations (empty means valid).

```json
{
  "contract": "SUBSURFACE.visible_defect_evidence",
  "contract_version": "1.0",
  "source_module": "models.defect_cnn",
  "model_version": "defect-cnn-0.1.0",
  "image_sha256": "<hex>",
  "evidence_status": "OK | UNCERTAIN | UNCALIBRATED | UNKNOWN | NOT_COMPUTABLE",
  "status_reason": "<text>",
  "observation_scope": "VISIBLE_SURFACE_ONLY",
  "observations": [{"class": "crack", "decision": "DETECTED | NOT_DETECTED | UNCERTAIN | null"}],
  "slab_bearing_capacity": "NOT_COMPUTABLE",
  "capacity_reason": "Visible defect evidence alone cannot establish bearing capacity. ...",
  "strength_reduction_factor": null,
  "required_for_capacity": ["geometry", "material_properties", "reinforcement", "supports", "loads"],
  "limitations": ["..."],
  "provenance": {"checkpoint_sha256": "<hex>", "training_manifest_sha256": "<hex>",
                 "dataset_name": "<name>", "synthetic_smoke": false, "tag": "LIVE"}
}
```

### Rules the engine must follow

1. `slab_bearing_capacity` is always `NOT_COMPUTABLE` for visual evidence.
2. `strength_reduction_factor` is always `null` here. Any knock-down factor is a documented
   engineering assumption set elsewhere, with a citation, never by this model.
3. Keys named `probability`, `safety_factor`, `capacity`, `strength` and similar are rejected.
4. A non-detection is not evidence of an undamaged surface.
5. Capacity needs geometry, material properties, reinforcement, supports and loads. Any
   missing item makes the capacity result `NOT_COMPUTABLE`, not zero and not a default.

## 2b. POST /api/defects (integration specification, not yet implemented)

Owner of the server code: Shub (`server/`). This module supplies `infer_image`.

**Request** (`multipart/form-data`)

| Field | Required | Notes |
|---|---|---|
| `image` | yes | JPEG, PNG or BMP, at least 32 px per side. Decoded with Pillow. |
| `mode` | no | `resize` (default) or `tile`. Tile mode scores every native-resolution tile and takes the per-class maximum. |
| `tile_stride` | no | Integer, tile mode only. Default is half the model tile size. |

No dataset, checkpoint path or threshold is accepted from the client. The server loads its
configured checkpoint and thresholds at startup.

**Response** (`200`): the inference result in section 1, plus `scoring_mode`.

**Status codes**

| HTTP | `prediction_status` | When |
|---|---|---|
| 200 | `OK` / `UNCERTAIN` | Labels emitted under the production gate |
| 200 | `UNCALIBRATED` / `NOT_VALIDATED` | Scores only; no labels |
| 200 | `REFUSED_SYNTHETIC` | The configured checkpoint is synthetic. Production never emits labels from it. |
| 200 | `NOT_COMPUTABLE` | Invalid image, or tiling cannot cover the image |
| 503 | `UNKNOWN` | Checkpoint missing; service should not start in this state |
| 413 | n/a | Upload larger than the server limit (to be set by Shub) |

The server must never accept a checkpoint that reports `synthetic_smoke: true` as the
production model. The gate in `inference.py` enforces this, and the test
`test_synthetic_checkpoint_refused_by_default` covers it.

## 3. Open items for Shub and Ish

- Ish: the UI should read `prediction_status` and `class_decisions` only. Do not derive a
  probability from `model_scores_uncalibrated`.
- Shub: `defects.py` in `part_b/` can import `build_structural_evidence` and pass the result
  to the capacity engine without a reimplementation.
- Sneh: capacity inputs are listed in `required_for_capacity`; confirm them against the schemas.
