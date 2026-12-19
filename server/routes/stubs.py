"""Part A local acoustic/seismic detection endpoint."""

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import JSONResponse
import hashlib
import json
import numpy as np

from part_a.decoy import evaluate
from part_a.io import SensorInputError, read_positions, read_waveform
from part_a.locate import locate, subset_position_spreads
from part_a.tdoa import pairwise_tdoa

router = APIRouter(prefix="/api", tags=["part-a"])
MAX_DETECTION_UPLOAD_BYTES = 20 * 1024 * 1024


@router.post("/detect", response_model=None)
async def post_detect(
    waveforms: list[UploadFile] = File(...),
    positions: UploadFile = File(...),
    fs: float | None = Form(None, gt=0),
    bounds: str | None = Form(None),
) -> dict | JSONResponse:
    """Run the local, rule-gated acoustic/seismic localization pipeline."""
    try:
        if len(waveforms) < 4:
            raise SensorInputError("at least 4 waveform channels are required for subset stability checks")
        position_raw = await positions.read(MAX_DETECTION_UPLOAD_BYTES + 1)
        if len(position_raw) > MAX_DETECTION_UPLOAD_BYTES:
            raise SensorInputError("sensor position file exceeds 20 MB limit")
        sensor_positions, sensor_ids = read_positions(position_raw, positions.filename or "positions.json")
        if len(sensor_positions) < 4:
            raise SensorInputError("at least 4 sensor positions are required for subset stability checks")

        channels = []
        detected_fs = None
        assumptions = []
        total_bytes = len(position_raw)
        input_sha = hashlib.sha256(position_raw)
        for upload in waveforms:
            raw = await upload.read(MAX_DETECTION_UPLOAD_BYTES + 1)
            total_bytes += len(raw)
            if len(raw) > MAX_DETECTION_UPLOAD_BYTES or total_bytes > MAX_DETECTION_UPLOAD_BYTES:
                raise SensorInputError("detection uploads exceed the 20 MB total limit")
            input_sha.update(raw)
            channel, channel_fs = read_waveform(raw, upload.filename or "waveform", fs)
            if channel.size < 64 or not np.all(np.isfinite(channel)):
                raise SensorInputError(f"waveform {upload.filename} must have at least 64 finite samples")
            channels.append(channel)
            if detected_fs is not None and not np.isclose(detected_fs, channel_fs):
                raise SensorInputError("waveform sample rates do not match")
            detected_fs = detected_fs or channel_fs
        if len(channels) != len(sensor_positions):
            raise SensorInputError(
                f"channel count ({len(channels)}) does not match sensor position count ({len(sensor_positions)})"
            )
        n = min(len(channel) for channel in channels)
        channels = [channel[:n] for channel in channels]
        if fs is not None:
            assumptions.append("sample rate supplied by caller")
        else:
            assumptions.append("sample rate read from waveform/position input")
        if detected_fs is None or detected_fs <= 200:
            raise SensorInputError("sample rate must exceed 200 Hz for the configured detection band")
        input_sha.update(str(detected_fs).encode("ascii"))

        channel_array = np.vstack(channels)
        sensor_array = np.asarray(sensor_positions, dtype=float)
        if not np.all(np.isfinite(sensor_array)):
            raise SensorInputError("sensor positions contain NaN or infinity")

        search_bounds = None
        if bounds:
            try:
                search_bounds = json.loads(bounds)
            except json.JSONDecodeError as exc:
                raise SensorInputError(f"bounds must be a JSON object with min/max coordinates: {exc}") from exc
            if not isinstance(search_bounds, dict) or not {"min", "max"}.issubset(search_bounds):
                raise SensorInputError("bounds must contain min and max 3-D coordinates")
            bounds_min = np.asarray(search_bounds["min"], dtype=float)
            bounds_max = np.asarray(search_bounds["max"], dtype=float)
            if (bounds_min.shape != (3,) or bounds_max.shape != (3,)
                    or not np.all(np.isfinite(bounds_min)) or not np.all(np.isfinite(bounds_max))
                    or np.any(bounds_min >= bounds_max) or bounds_min[2] < 0):
                raise SensorInputError("bounds min/max must be finite z-up coordinates with min < max and min z >= 0")
            input_sha.update(bounds.encode("utf-8"))
            assumptions.append("search bounds supplied by caller")
        else:
            assumptions.append("search bounds inferred from sensor array with an 8 m z-up search extent")

        tdoas = pairwise_tdoa(channel_array, detected_fs or 48000.0, sensor_array)
        estimate = locate(channel_array, detected_fs or 48000.0, sensor_array, tdoas, bounds=search_bounds)
        subset_spreads = subset_position_spreads(sensor_array, tdoas, estimate, bounds=search_bounds)
        decision, reason, rules = evaluate(
            channel_array,
            detected_fs or 48000.0,
            estimate,
            tdoas=tdoas,
            subset_spreads=subset_spreads,
        )

        preview_fs = min(int(detected_fs or 48000), 2000)
        stride = max(1, int(round((detected_fs or 48000.0) / preview_fs)))
        preview_channels = [channel[::stride].tolist()[:2000] for channel in channels]
        return {
            "schema_version": "1.0",
            "case_id": "upload",
            "fs": float(detected_fs or 48000.0),
            "n_sensors": len(sensor_positions),
            "decision": decision,
            "reason": reason,
            "estimate": {
                "pos": estimate["pos"] if decision == "SURVIVOR_CANDIDATE" else None,
                "velocity_mps": estimate["velocity_mps"],
                "residual_rms_s": estimate["residual_rms_s"],
            } if decision != "NOT_COMPUTABLE" else None,
            "uncertainty": None,
            "cloud": {
                "points": estimate["cloud"] if decision == "SURVIVOR_CANDIDATE" else [],
                "weight": "relative likelihood, not probability of life",
            },
            "rules": rules,
            "classifier": None,
            "tdoa": [{"p": sensor_ids[r["p"]], "q": sensor_ids[r["q"]],
                      "tau_s": r["tau_s"], "peak": r["peak"]} for r in tdoas],
            "arrivals": [],
            "sensors": [{"id": sensor_ids[i], "pos": sensor_positions[i]} for i in range(len(sensor_positions))],
            "waveform_preview": {"fs": preview_fs, "channels": preview_channels},
            "assumptions": assumptions + [
                "GCC-PHAT thresholds are provisional and not calibrated on real blind files",
                "closure limit is 3 samples; subset stability and grid agreement limits are 1 m (ASSUMPTIONS)",
                "uncertainty ellipsoid and arrival times are not estimated by this MVP",
            ],
            "provenance": {
                "tag": "LIVE",
                "git": None,
                "seed": None,
                "input_sha256": input_sha.hexdigest(),
            },
        }
    except SensorInputError as exc:
        return JSONResponse(status_code=422, content={
            "status": "NOT_COMPUTABLE",
            "decision": "NOT COMPUTABLE",
            "implemented": True,
            "reason": str(exc),
        })


# /api/structural, /api/remove, /api/shoring and /api/route are implemented in routes/partb.py.
