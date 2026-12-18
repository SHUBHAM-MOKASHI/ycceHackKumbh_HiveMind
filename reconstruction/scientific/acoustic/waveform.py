"""Waveform and sensor-coordinate input: loading, validation (fail loudly), band-pass and event window.

Canonical in-memory form: float64 ``X[n_sensors, n_samples]``, ``fs`` in Hz, sensor coordinates in metres.
Nothing is assumed silently: sampling rate and coordinate units must be declared.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy import signal as sps
from scipy.io import wavfile

from ..contracts import ScientificError

MAX_SENSORS = 64
MAX_SAMPLES_PER_CHANNEL = 10_000_000
MIN_SENSORS_FOR_3D = 4
MIN_SENSORS_FOR_DECISION = 6  # needed for the leave-one-sensor-out rule (R3)
PLANAR_FLATNESS_RATIO = 0.02  # smallest singular value / largest, below which the array is treated as planar
EVENT_STA_S = 0.01
EVENT_LTA_S = 0.5
EVENT_TRIGGER_RATIO = 4.0
EVENT_HALF_WINDOW_S = 0.25


def load_waveform(path: str | Path) -> tuple[np.ndarray, float | None]:
    """Loads a local file. Returns (X[n_sensors, n_samples], fs_or_None). Supported: .npy, .npz (key 'x' or single
    array), .csv (header row, one column per sensor, no sampling rate), .wav (PCM, multi-channel; sampling rate from
    the file). Anything else is refused."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".npy":
        arr, fs = np.load(p, allow_pickle=False), None
    elif suffix == ".npz":
        with np.load(p, allow_pickle=False) as z:
            keys = list(z.keys())
            if "x" in keys:
                arr = z["x"]
            elif len(keys) == 1:
                arr = z[keys[0]]
            else:
                raise ScientificError("INVALID_INPUT", f"npz must hold one array or an array named 'x'; found {keys}.")
        fs = None
    elif suffix == ".csv":
        arr = np.loadtxt(p, delimiter=",", skiprows=1, ndmin=2).T
        fs = None
    elif suffix == ".wav":
        file_fs, data = wavfile.read(p)
        data = np.asarray(data)
        if data.dtype.kind in "iu":
            data = data.astype(np.float64) / float(np.iinfo(data.dtype).max)
        if data.ndim == 1:
            data = data[:, None]
        arr, fs = data.T, float(file_fs)
    else:
        raise ScientificError("INVALID_INPUT", f"Unsupported waveform file type '{suffix}'.")
    return validate_waveform(arr, fs)


def validate_waveform(X, fs) -> tuple[np.ndarray, float | None]:
    """Canonical form and basic checks. ``fs`` may be None here; sampling rate is validated separately."""
    try:
        arr = np.asarray(X, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ScientificError("INVALID_INPUT", f"Waveform is not numeric: {exc}") from exc
    if arr.ndim != 2:
        raise ScientificError("INVALID_INPUT", f"Waveform must be 2-D [n_sensors, n_samples]; got shape {arr.shape}.")
    n_sensors, n_samples = arr.shape
    if not (1 <= n_sensors <= MAX_SENSORS):
        raise ScientificError("INVALID_INPUT", f"n_sensors {n_sensors} outside 1..{MAX_SENSORS}.")
    if not (16 <= n_samples <= MAX_SAMPLES_PER_CHANNEL):
        raise ScientificError("INVALID_INPUT", f"n_samples {n_samples} outside 16..{MAX_SAMPLES_PER_CHANNEL}.")
    if not np.all(np.isfinite(arr)):
        raise ScientificError("INVALID_INPUT", "Waveform contains NaN or infinite values.")
    if fs is not None:
        fs = validate_sampling_rate(fs)
    return arr, fs


def validate_sampling_rate(fs, band_hi_hz: float | None = None) -> float:
    """fs must be a finite positive number, at least 2x the band's upper edge (Nyquist)."""
    if isinstance(fs, bool) or not isinstance(fs, (int, float, np.floating, np.integer)):
        raise ScientificError("MISSING_SAMPLING_RATE", "Sampling rate fs must be a number in Hz. It is never assumed.")
    f = float(fs)
    if not (math.isfinite(f) and 0 < f <= 1_000_000):
        raise ScientificError("INVALID_SAMPLING_RATE", f"fs {fs} Hz is not a finite positive rate up to 1 MHz.")
    if band_hi_hz is not None and f < 2.0 * band_hi_hz:
        raise ScientificError("INVALID_SAMPLING_RATE",
                              f"fs {f} Hz is below 2x the band upper edge {band_hi_hz} Hz (Nyquist).")
    return f


def validate_positions(positions, units: str | None, frame: str | None) -> dict:
    """Sensor coordinates: [n, 3] finite; units must be declared ('m' or 'mm'); frame must be declared.
    Returns {"positions_m": ndarray, "units": "m", "frame": str, "assumptions": [...]}."""
    if units not in ("m", "mm"):
        raise ScientificError("MISSING_UNITS", "Sensor coordinate units must be declared as 'm' or 'mm'.")
    if not isinstance(frame, str) or not frame.strip():
        raise ScientificError("MISSING_FRAME", "Sensor coordinate frame must be declared (for example 'scene:<scene_id>').")
    try:
        pos = np.asarray(positions, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ScientificError("INVALID_SENSOR_POSITIONS", f"Sensor positions are not numeric: {exc}") from exc
    if pos.ndim != 2 or pos.shape[1] != 3:
        raise ScientificError("INVALID_SENSOR_POSITIONS", f"Sensor positions must be [n, 3]; got {pos.shape}.")
    if not np.all(np.isfinite(pos)):
        raise ScientificError("INVALID_SENSOR_POSITIONS", "Sensor positions contain NaN or infinite values.")
    if units == "mm":
        pos = pos / 1000.0
    dup = np.unique(np.round(pos, 6), axis=0)
    if dup.shape[0] != pos.shape[0]:
        raise ScientificError("INVALID_SENSOR_POSITIONS", "Two sensors share the same coordinates.")
    return {"positions_m": pos, "units": "m", "frame": frame.strip(),
            "assumptions": [f"Sensor coordinates declared in '{units}' and converted to metres."] if units == "mm" else []}


def geometry_check(pos: np.ndarray, bounds_min, bounds_max) -> dict:
    """Near-planar arrays (for example a surface array with 2 cm jitter) cannot separate a source above the sensor
    plane from one below it: the two mirror solutions have the same TDOAs. Such arrays are accepted only when the
    search volume lies entirely on one side of the best-fit plane, and only when that plane is horizontal."""
    n = pos.shape[0]
    if n < MIN_SENSORS_FOR_3D:
        raise ScientificError("INSUFFICIENT_SENSORS", f"Need at least {MIN_SENSORS_FOR_3D} sensors for 3-D localization; got {n}.")
    centred = pos - pos.mean(axis=0)
    _, sv, vt = np.linalg.svd(centred, full_matrices=False)
    aperture = float(sv[0]) if sv[0] > 0 else 1.0
    flatness = float(sv[-1]) / aperture
    if flatness > PLANAR_FLATNESS_RATIO:
        return {"coplanar": False, "plane_z_m": None, "flatness": flatness}
    normal = vt[-1]
    if abs(normal[2]) < 0.99:
        raise ScientificError("DEGENERATE_GEOMETRY",
                              "Sensors lie close to a tilted plane. Mirror-side resolution is not supported for tilted "
                              "arrays; use a non-planar array or a horizontal array.")
    plane_z = float(pos[:, 2].mean())
    bmin, bmax = np.asarray(bounds_min, float), np.asarray(bounds_max, float)
    one_side = bool(np.all(bmax[2] <= plane_z + 1e-9) or np.all(bmin[2] >= plane_z - 1e-9))
    if not one_side:
        raise ScientificError("MIRROR_AMBIGUITY",
                              "Near-planar sensors: the search volume must lie entirely on one side of the sensor plane.")
    return {"coplanar": True, "plane_z_m": plane_z, "flatness": flatness}


def preprocess(X: np.ndarray, fs: float, band: tuple[float, float], half_window_s: float | None = None) -> dict:
    """Band-pass (4th-order Butterworth, zero phase) then event window. Event: STA/LTA trigger on the summed power
    envelope; if no trigger, NO_EVENT is returned. The window is ±half_window_s around the strongest trigger, or an
    explicit window when given through ``half_window_s`` as the window size is documented in the result."""
    lo, hi = float(band[0]), float(band[1])
    if not (0 < lo < hi < fs / 2.0):
        raise ScientificError("INVALID_BAND", f"Band {band} Hz must satisfy 0 < lo < hi < fs/2 = {fs / 2} Hz.")
    sos = sps.butter(4, [lo, hi], btype="band", fs=fs, output="sos")
    F = sps.sosfiltfilt(sos, X, axis=1)
    power = np.sum(F ** 2, axis=0)
    n_sta = max(1, int(round(EVENT_STA_S * fs)))
    n_lta = max(n_sta + 1, int(round(EVENT_LTA_S * fs)))
    N = F.shape[1]
    if N < n_sta + 1:
        raise ScientificError("INVALID_INPUT", "Recording is shorter than the STA window.")
    csum = np.concatenate([[0.0], np.cumsum(power)])
    ends = np.arange(1, N + 1)  # every sample is a candidate end; at the start the windows are shortened
    sta_len = np.minimum(ends, n_sta)
    lta_len = np.minimum(ends, n_lta)
    sta = (csum[ends] - csum[ends - sta_len]) / sta_len
    lta = (csum[ends] - csum[ends - lta_len]) / lta_len
    ratio = np.zeros(ends.size)
    ok = (lta > 0) & (ends >= n_sta) & (lta_len >= n_sta)  # require a full STA and some LTA history
    ratio[ok] = sta[ok] / lta[ok]
    peak_ratio = float(ratio.max()) if ratio.size else 0.0
    if peak_ratio < EVENT_TRIGGER_RATIO:
        return {"event": False, "peak_sta_lta": peak_ratio, "filtered": F}
    centre = int(ends[int(np.argmax(ratio))]) - n_sta // 2
    hw = EVENT_HALF_WINDOW_S if half_window_s is None else float(half_window_s)
    half = int(round(hw * fs))
    start = max(0, centre - half)
    stop = min(X.shape[1], centre + half)
    if stop - start < 16:
        raise ScientificError("INVALID_INPUT", "Event window is too short after trimming to the recording.")
    return {"event": True, "peak_sta_lta": peak_ratio, "start": start, "stop": stop,
            "start_s": start / fs, "stop_s": stop / fs, "window_s": (stop - start) / fs,
            "filtered": F[:, start:stop]}
