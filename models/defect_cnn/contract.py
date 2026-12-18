"""Structural integration contract for visible-defect evidence.

The defect CNN produces VISUAL OBSERVATIONS. This contract passes those observations to
the structural engine. It deliberately carries no numbers that could be read as
capacity, strength or safety. The slab_bearing_capacity field is always
NOT_COMPUTABLE, because a photograph cannot establish capacity. Capacity needs
geometry, material properties, reinforcement, supports and loads, which this contract
requires the engine to obtain separately.
"""

from __future__ import annotations

from typing import Any, List

CONTRACT_NAME = "SUBSURFACE.visible_defect_evidence"
CONTRACT_VERSION = "1.0"

ALLOWED_DECISIONS = {"DETECTED", "NOT_DETECTED", "UNCERTAIN", None}
ALLOWED_EVIDENCE_STATUS = {"OK", "UNCERTAIN", "UNCALIBRATED", "UNKNOWN", "NOT_COMPUTABLE"}
REQUIRED_FOR_CAPACITY = ["geometry", "material_properties", "reinforcement", "supports", "loads"]

# Keys that would let a visual observation masquerade as a structural result.
FORBIDDEN_KEYS = {
    "probability",
    "failure_probability",
    "capacity",
    "bearing_capacity",
    "safety_factor",
    "fos",
    "strength",
    "residual_strength",
    "collapse_probability",
}

LIMITATIONS = [
    "Visual observation of visible surfaces only; hidden damage is not observed.",
    "Does not establish slab bearing capacity, safety factor, or structural stability.",
    "Classifier scores are uncalibrated unless the evidence status says otherwise.",
    "A non-detection does not mean the surface is free of damage.",
]


def build_structural_evidence(inference_result: dict) -> dict:
    """Convert an infer_image() result into the structural evidence contract."""
    status = inference_result.get("prediction_status", "UNKNOWN")
    if status not in ALLOWED_EVIDENCE_STATUS:
        status = "UNKNOWN"
    decisions = inference_result.get("class_decisions") or {}
    observations = [{"class": name, "decision": decision} for name, decision in decisions.items()]
    provenance = inference_result.get("data_provenance") or {}
    identifier = inference_result.get("image_identifier") or {}
    return {
        "contract": CONTRACT_NAME,
        "contract_version": CONTRACT_VERSION,
        "source_module": "models.defect_cnn",
        "model_version": inference_result.get("model_version"),
        "image_sha256": identifier.get("sha256"),
        "evidence_status": status,
        "status_reason": inference_result.get("status_reason", ""),
        "observation_scope": "VISIBLE_SURFACE_ONLY",
        "observations": observations,
        "slab_bearing_capacity": "NOT_COMPUTABLE",
        "capacity_reason": (
            "Visible defect evidence alone cannot establish bearing capacity. Required inputs: "
            + ", ".join(REQUIRED_FOR_CAPACITY)
            + "."
        ),
        "strength_reduction_factor": None,
        "required_for_capacity": list(REQUIRED_FOR_CAPACITY),
        "limitations": list(LIMITATIONS),
        "provenance": {
            "checkpoint_sha256": provenance.get("checkpoint_sha256"),
            "training_manifest_sha256": provenance.get("training_manifest_sha256"),
            "dataset_name": provenance.get("dataset_name"),
            "synthetic_smoke": provenance.get("synthetic_smoke", False),
            "tag": "LIVE",
        },
    }


def _walk(obj: Any, path: str, errors: List[str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in FORBIDDEN_KEYS:
                errors.append(f"forbidden key '{path}.{key}': visual evidence must not carry capacity or probability fields")
            _walk(value, f"{path}.{key}", errors)
    elif isinstance(obj, list):
        for index, value in enumerate(obj):
            _walk(value, f"{path}[{index}]", errors)


def validate_structural_evidence(payload: dict) -> List[str]:
    """Return a list of contract violations. An empty list means the payload is valid."""
    errors: List[str] = []
    if not isinstance(payload, dict):
        return ["payload must be a JSON object"]

    required = [
        "contract", "contract_version", "source_module", "model_version", "evidence_status",
        "observation_scope", "observations", "slab_bearing_capacity", "capacity_reason",
        "strength_reduction_factor", "required_for_capacity", "limitations", "provenance",
    ]
    for key in required:
        if key not in payload:
            errors.append(f"missing required field '{key}'")
    if errors:
        return errors

    if payload["contract"] != CONTRACT_NAME:
        errors.append(f"contract must be '{CONTRACT_NAME}'")
    if payload["contract_version"] != CONTRACT_VERSION:
        errors.append(f"unsupported contract_version '{payload['contract_version']}'")
    if payload["evidence_status"] not in ALLOWED_EVIDENCE_STATUS:
        errors.append(f"invalid evidence_status '{payload['evidence_status']}'")
    if payload["observation_scope"] != "VISIBLE_SURFACE_ONLY":
        errors.append("observation_scope must be VISIBLE_SURFACE_ONLY")
    if payload["slab_bearing_capacity"] != "NOT_COMPUTABLE":
        errors.append("slab_bearing_capacity must be NOT_COMPUTABLE for visual evidence")
    if payload["strength_reduction_factor"] is not None:
        errors.append("strength_reduction_factor must be null: it is set by documented assumptions, not by the CNN")
    if not isinstance(payload["observations"], list):
        errors.append("observations must be a list")
    else:
        for index, item in enumerate(payload["observations"]):
            if not isinstance(item, dict) or "class" not in item or "decision" not in item:
                errors.append(f"observations[{index}] needs 'class' and 'decision'")
            elif item["decision"] not in ALLOWED_DECISIONS:
                errors.append(f"observations[{index}] has invalid decision '{item['decision']}'")
    if not isinstance(payload["limitations"], list) or not payload["limitations"]:
        errors.append("limitations must be a non-empty list")

    _walk(payload, "payload", errors)
    return errors
