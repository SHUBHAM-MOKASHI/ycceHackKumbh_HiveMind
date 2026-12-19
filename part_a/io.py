"""Permissive local input adapters for detection uploads."""

from __future__ import annotations

import csv
import io
import json
import wave
from pathlib import Path

import numpy as np


class SensorInputError(ValueError):
    pass


def read_positions(raw: bytes, filename: str) -> tuple[list[list[float]], list[str]]:
    name = (filename or "").lower()
    try:
        if name.endswith(".json"):
            obj = json.loads(raw.decode("utf-8"))
            rows = obj.get("sensors", obj) if isinstance(obj, dict) else obj
            positions = []
            ids = []
            for i, row in enumerate(rows):
                if isinstance(row, list):
                    pos = row
                    sid = f"s{i}"
                elif isinstance(row, dict):
                    sid = str(row.get("id", row.get("sensor", row.get("sensor_id", f"s{i}"))))
                    pos = row.get("pos", row.get("position", row.get("xyz")))
                else:
                    raise SensorInputError("position row is not a list or object")
                pos = np.asarray(pos, dtype=float)
                if pos.shape != (3,) or not np.all(np.isfinite(pos)):
                    raise SensorInputError(f"invalid 3-D position for sensor {sid}")
                positions.append(pos.tolist())
                ids.append(sid)
            return positions, ids
        text = raw.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        if rows:
            positions = []
            ids = []
            for i, row in enumerate(rows):
                sid = str(row.get("id", row.get("sensor", row.get("sensor_id", f"s{i}"))))
                pos = [float(row[k]) for k in ("x", "y", "z")]
                if not np.all(np.isfinite(pos)):
                    raise SensorInputError(f"invalid position for sensor {sid}")
                positions.append(pos)
                ids.append(sid)
            return positions, ids
        return [], []
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError, TypeError, ValueError) as exc:
        raise SensorInputError(f"could not read sensor positions from {filename}: {exc}") from exc


def read_waveform(raw: bytes, filename: str, fs_override: float | None = None) -> tuple[np.ndarray, float]:
    name = (filename or "").lower()
    try:
        if name.endswith(".wav"):
            with wave.open(io.BytesIO(raw), "rb") as handle:
                fs = fs_override or float(handle.getframerate())
                channels = handle.getnchannels()
                width = handle.getsampwidth()
                count = handle.getnframes()
                data = handle.readframes(count)
            if width == 2:
                samples = np.frombuffer(data, dtype="<i2").reshape(-1, channels).astype(np.float64) / 32768.0
            elif width == 4:
                samples = np.frombuffer(data, dtype="<i4").reshape(-1, channels).astype(np.float64) / 2147483648.0
            else:
                raise SensorInputError("WAV sample width must be 16 or 32 bit")
            return samples[:, 0], fs
        if name.endswith(".npy"):
            arr = np.load(io.BytesIO(raw), allow_pickle=False)
            return np.asarray(arr, dtype=float).reshape(-1), fs_override or 48000.0
        if name.endswith(".npz"):
            with np.load(io.BytesIO(raw), allow_pickle=False) as z:
                key = "samples" if "samples" in z.files else z.files[0]
                arr = np.asarray(z[key], dtype=float)
                fs = fs_override or (float(z["fs"]) if "fs" in z.files else 48000.0)
            return arr.reshape(-1), fs
        if name.endswith(".csv"):
            arr = np.asarray([[float(v) for v in line if v.strip()] for line in io.StringIO(raw.decode("utf-8")).read().splitlines() if line.strip()], dtype=float)
            return arr[:, 0] if arr.ndim == 2 else arr.reshape(-1), fs_override or 48000.0
    except (wave.Error, OSError, UnicodeDecodeError, ValueError, KeyError) as exc:
        raise SensorInputError(f"could not read waveform {filename}: {exc}") from exc
    raise SensorInputError(f"unsupported waveform format: {Path(filename).suffix or '(none)'}")
