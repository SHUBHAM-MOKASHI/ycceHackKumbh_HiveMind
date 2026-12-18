"""Destination contract between Part A (survivor localization) and the Part B route planner.

Part A is not implemented. This module defines the record Part A will supply and accepts
manual or synthetic destinations until then; those are always labelled as such and are never
presented as detections.

Record (JSON):
    target_id              str, unique
    scene_id               str, the Part B scene the coordinates refer to (z-up, metres)
    x, y, z                float, metres
    source                 PART_A | MANUAL | SYNTHETIC
    confidence             float in [0, 1] or null (null for MANUAL / SYNTHETIC)
    uncertainty            {"type": "sphere", "radius_m": float} | {"type": "cloud", "points": [[x,y,z],...]} | null
    observation_timestamp  ISO-8601 string or null
    status                 CANDIDATE | CONFIRMED | REJECTED
"""

from __future__ import annotations

from typing import Optional

SOURCES = ("PART_A", "MANUAL", "SYNTHETIC")
STATUSES = ("CANDIDATE", "CONFIRMED", "REJECTED")


class DestinationError(ValueError):
    pass


def validate_destination(rec: dict, scene_id: Optional[str] = None) -> dict:
    missing = [k for k in ("target_id", "scene_id", "x", "y", "z", "source", "status") if k not in rec]
    if missing:
        raise DestinationError(f"destination record missing: {', '.join(missing)}")
    if rec["source"] not in SOURCES:
        raise DestinationError(f"source must be one of {SOURCES}, got {rec['source']!r}")
    if rec["status"] not in STATUSES:
        raise DestinationError(f"status must be one of {STATUSES}, got {rec['status']!r}")
    if scene_id is not None and rec["scene_id"] != scene_id:
        raise DestinationError(f"destination is for scene {rec['scene_id']!r}, not {scene_id!r}")
    try:
        xyz = [float(rec[k]) for k in ("x", "y", "z")]
    except (TypeError, ValueError) as exc:
        raise DestinationError("x, y, z must be numbers (metres)") from exc
    conf = rec.get("confidence")
    if rec["source"] != "PART_A" and conf is not None:
        raise DestinationError("confidence is only meaningful for PART_A detections; use null for MANUAL / SYNTHETIC")
    if conf is not None and not 0.0 <= float(conf) <= 1.0:
        raise DestinationError("confidence must be in [0, 1]")
    if rec["status"] == "REJECTED":
        raise DestinationError("destination was REJECTED; no route is planned to it")
    label = {"PART_A": "PART A DETECTION (candidate)", "MANUAL": "MANUAL OPERATOR TARGET",
             "SYNTHETIC": "SYNTHETIC TARGET (not a detection)"}[rec["source"]]
    return {**rec, "x": xyz[0], "y": xyz[1], "z": xyz[2], "point": xyz, "display_label": label}


def synthetic_destination(scene_id: str, point, target_id: str = "SYN-TARGET-1") -> dict:
    return validate_destination({"target_id": target_id, "scene_id": scene_id, "x": point[0], "y": point[1],
                                 "z": point[2], "source": "SYNTHETIC", "confidence": None,
                                 "uncertainty": None, "observation_timestamp": None, "status": "CANDIDATE"})
