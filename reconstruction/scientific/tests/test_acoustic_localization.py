"""Acoustic / seismic survivor-source localization: unit, physics, decoy and integration checks.

ALL signals here are SYNTHETIC. These tests check the implementation against its own forward model and against
closed-form expectations. They do NOT establish real-world detection performance.
"""

import inspect

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from scipy import signal as sps

from reconstruction.scientific.acoustic import benchmark as bm
from reconstruction.scientific.acoustic import gcc, localize as loc, synthetic as syn, waveform
from reconstruction.scientific.router import router

FS = 48000.0
BOUNDS_MIN = [-5.0, -5.0, -10.0]
BOUNDS_MAX = [5.0, 5.0, -0.5]


def _run(inp, **over):
    kw = dict(units=inp["units"], frame=inp["frame"], assumed_speed_m_s=2500.0, bounds_min=BOUNDS_MIN,
              bounds_max=BOUNDS_MAX, clock_sigma_s=50e-6)
    kw.update(over)
    return loc.localize(inp["samples"], inp["fs"], inp["sensor_positions"], **kw)


def _err(out, truth):
    e = out["estimate"]
    return float(np.linalg.norm(np.array([e["x_m"], e["y_m"], e["z_m"]]) - np.array(truth["source_pos_m"])))


# ---- GCC-PHAT -----------------------------------------------------------------------------

def _delayed(x, d_samples):
    N = x.size
    sp = np.fft.rfft(np.concatenate([x, np.zeros(N)]))
    fr = np.fft.rfftfreq(2 * N)
    return np.fft.irfft(sp * np.exp(-2j * np.pi * fr * d_samples), 2 * N)[:N]


@pytest.mark.parametrize("d", [3.0, 12.37, -7.6, 40.25])
def test_gcc_phat_recovers_fractional_delay_with_correct_sign(d):
    rng = np.random.default_rng(0)
    n = 8192
    sos = sps.butter(4, [300, 4000], btype="band", fs=FS, output="sos")
    x = sps.sosfiltfilt(sos, rng.standard_normal(2 * n))[:n]
    y = _delayed(x, d)
    tau, peak = gcc.gcc_phat(x, y, FS, 0.01, (300, 4000), 16)
    assert tau * FS == pytest.approx(d, abs=0.05)
    assert peak > 0.9


def test_uncorrelated_pairs_stay_below_the_peak_threshold():
    rng = np.random.default_rng(3)
    sos = sps.butter(4, [300, 4000], btype="band", fs=FS, output="sos")
    n = 24000
    peaks = []
    for _ in range(30):
        x = sps.sosfiltfilt(sos, rng.standard_normal(2 * n))[:n]
        y = sps.sosfiltfilt(sos, rng.standard_normal(2 * n))[:n]
        peaks.append(gcc.gcc_phat(x, y, FS, 0.02, (300, 4000), 16)[1])
    assert max(peaks) < loc.MIN_PEAK


# ---- input validation: fail loudly, never silently ------------------------------------------

def _clean_inputs():
    inp, truth = syn.make_case(1, "knock", depth_m=4.0, snr_db=30.0)
    return inp, truth


@pytest.mark.parametrize("override,code", [
    ({"fs": None}, "MISSING_SAMPLING_RATE"),
    ({"fs": 4000.0}, "INVALID_SAMPLING_RATE"),
    ({"units": None}, "MISSING_UNITS"),
    ({"frame": None}, "MISSING_FRAME"),
    ({"assumed_speed_m_s": None}, "MISSING_PROPAGATION_SPEED"),
    ({"assumed_speed_m_s": 100.0}, "INVALID_PROPAGATION_SPEED"),
    ({"clock_sigma_s": -1.0}, "INVALID_CLOCK_SIGMA"),
])
def test_missing_or_invalid_declarations_are_not_computable(override, code):
    inp, _ = _clean_inputs()
    kw = dict(fs=inp["fs"], units=inp["units"], frame=inp["frame"], assumed_speed_m_s=2500.0,
              bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX, clock_sigma_s=50e-6)
    kw.update(override)
    samples = inp["samples"]
    fs = kw.pop("fs")
    out = loc.localize(samples, fs, inp["sensor_positions"], **kw)
    assert out["status"] == "NOT_COMPUTABLE"
    assert out["decision"] == "NOT COMPUTABLE"
    assert out["reason_code"] == code
    assert out["estimate"] is None


def test_nan_samples_are_refused_not_estimated():
    inp, _ = _clean_inputs()
    bad = inp["samples"].copy()
    bad[0, 10] = np.nan
    out = loc.localize(bad, inp["fs"], inp["sensor_positions"], units="m", frame=inp["frame"],
                       assumed_speed_m_s=2500.0, bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX)
    assert out["status"] == "NOT_COMPUTABLE" and out["reason_code"] == "INVALID_INPUT"


def test_too_few_sensors_is_not_computable():
    inp, _ = _clean_inputs()
    out = loc.localize(inp["samples"][:3], inp["fs"], inp["sensor_positions"][:3], units="m", frame=inp["frame"],
                       assumed_speed_m_s=2500.0, bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX)
    assert out["status"] == "NOT_COMPUTABLE"
    assert out["reason_code"] == "INSUFFICIENT_SENSORS"


def test_coplanar_array_with_volume_on_both_sides_is_mirror_ambiguous():
    inp, _ = _clean_inputs()
    out = loc.localize(inp["samples"], inp["fs"], inp["sensor_positions"], units="m", frame=inp["frame"],
                       assumed_speed_m_s=2500.0, bounds_min=[-5, -5, -10], bounds_max=[5, 5, 1.0])
    assert out["reason_code"] == "MIRROR_AMBIGUITY"


def test_millimetre_positions_are_converted_and_recorded():
    inp, _ = _clean_inputs()
    pos_mm = (np.array(inp["sensor_positions"]) * 1000.0).tolist()
    info = waveform.validate_positions(pos_mm, "mm", "scene:X")
    assert np.allclose(info["positions_m"], np.array(inp["sensor_positions"]), atol=1e-9)
    assert info["assumptions"] and "mm" in info["assumptions"][0]


# ---- physics and decision behaviour ------------------------------------------------------------

def test_homogeneous_control_recovers_the_source_at_the_declared_speed():
    inp, truth = syn.make_case(100, "knock", depth_m=5.0, snr_db=30.0, homogeneous_v=3000.0,
                               clock_sigma_s=0.0, sensor_jitter_m=0.0)
    out = _run(inp, assumed_speed_m_s=3000.0, clock_sigma_s=None)
    assert out["decision"] == "SURVIVOR CANDIDATE", out
    assert _err(out, truth) < 0.05


def test_noise_only_is_no_source_and_never_a_survivor_or_absence_claim():
    rng = np.random.default_rng(7)
    X = rng.standard_normal((8, 48000)) * 0.01
    out = loc.localize(X, FS, syn.sensors().tolist(), units="m", frame="scene:T", assumed_speed_m_s=2500.0,
                       bounds_min=BOUNDS_MIN, bounds_max=BOUNDS_MAX)
    assert out["decision"] == "NO SOURCE"
    assert out["estimate"] is None and out["claim"] is None
    assert "not evidence that no survivors" in out["reason"]


def test_diffuse_decoy_has_no_coherent_source():
    inp, _ = syn.make_case(0, "diffuse", snr_db=0.0)
    out = _run(inp)
    assert out["decision"] == "NO SOURCE"
    assert out["estimate"] is None


def test_surface_generator_is_rejected_for_not_being_buried():
    inp, truth = syn.make_case(0, "surface_generator", snr_db=0.0)
    out = _run(inp)
    assert out["decision"] == "DECOY REJECTED", out
    assert out["rules"]["R2_buried_inside_volume"]["passed"] is False
    assert out["claim"] is None


def test_survivor_candidate_claim_never_confirms_a_person():
    inp, _ = syn.make_case(100, "knock", depth_m=5.0, snr_db=30.0, homogeneous_v=3000.0,
                           clock_sigma_s=0.0, sensor_jitter_m=0.0)
    out = _run(inp, assumed_speed_m_s=3000.0, clock_sigma_s=None)
    assert out["decision"] == "SURVIVOR CANDIDATE"
    assert "does not confirm the presence of a person" in out["claim"]
    assert "survivor found" not in out["reason"].lower()


def test_declared_clock_accuracy_scales_the_residual_limit():
    inp, _ = _clean_inputs()
    none_out = _run(inp, clock_sigma_s=None)
    clk_out = _run(inp, clock_sigma_s=50e-6)
    assert none_out["thresholds"]["r1_limit_m"] == pytest.approx(loc.MAX_RESIDUAL_M)
    assert clk_out["thresholds"]["r1_limit_m"] == pytest.approx(3 * np.sqrt(2) * 50e-6 * 2500.0)


def test_cloud_is_a_likelihood_field_with_normalised_peak():
    inp, _ = syn.make_case(100, "knock", depth_m=5.0, snr_db=30.0, homogeneous_v=3000.0,
                           clock_sigma_s=0.0, sensor_jitter_m=0.0)
    out = _run(inp, assumed_speed_m_s=3000.0, clock_sigma_s=None)
    cloud = out["cloud"]
    assert 1 < len(cloud) <= loc.CLOUD_POINTS
    assert max(c["likelihood"] for c in cloud) == pytest.approx(1.0)
    assert all(0 <= c["likelihood"] <= 1 for c in cloud)


# ---- route-target eligibility ----------------------------------------------------------------

def _candidate_result():
    return {"decision": "SURVIVOR CANDIDATE", "estimate": {"x_m": 0.5, "y_m": 0.5, "z_m": -4.0}}


def test_candidate_below_the_scene_is_refused_as_outside_bounds():
    from reconstruction.scientific import benchmarks
    scene = benchmarks._support_scene()
    el = loc.route_target_eligibility(_candidate_result(), scene, f"scene:{scene['scene_id']}")
    assert el["eligible"] is False and any("outside the scene bounds" in r for r in el["reasons"])


def test_route_target_refused_when_frame_does_not_name_the_scene():
    from reconstruction.scientific import benchmarks
    scene = benchmarks._support_scene()
    el = loc.route_target_eligibility(_candidate_result(), scene, "scene:OTHER")
    assert el["eligible"] is False
    assert any("does not name scene" in r for r in el["reasons"])


def test_route_target_eligible_only_when_every_condition_holds():
    from reconstruction.scientific import benchmarks
    scene = benchmarks._support_scene()
    frame = f"scene:{scene['scene_id']}"
    inside = {"decision": "SURVIVOR CANDIDATE", "estimate": {"x_m": 3.0, "y_m": 2.0, "z_m": 1.0}}
    el = loc.route_target_eligibility(inside, scene, frame)
    assert el["eligible"] is True, el
    el2 = loc.route_target_eligibility({"decision": "DECOY REJECTED", "estimate": None}, scene, frame)
    assert el2["eligible"] is False


def test_route_target_refused_outside_scene_bounds():
    from reconstruction.scientific import benchmarks
    scene = benchmarks._support_scene()
    far = {"decision": "SURVIVOR CANDIDATE", "estimate": {"x_m": 50.0, "y_m": 0.0, "z_m": -1.0}}
    el = loc.route_target_eligibility(far, scene, f"scene:{scene['scene_id']}")
    assert el["eligible"] is False
    assert any("outside the scene bounds" in r for r in el["reasons"])


# ---- truth isolation and endpoint --------------------------------------------------------------

def test_inference_signature_has_no_truth_parameter():
    params = set(inspect.signature(loc.localize).parameters)
    assert not {p for p in params if "truth" in p or "source" in p}


def test_benchmark_passes_only_observables_to_inference():
    inputs, truth = syn.make_case(100, "knock", depth_m=5.0, snr_db=10.0)
    assert set(inputs) == {"samples", "fs", "sensor_positions", "units", "frame"}
    assert "source_pos_m" in truth and "source_pos_m" not in inputs


def test_endpoint_returns_contract_and_refuses_malformed_band():
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    base = "/api/reconstruction/scientific/acoustic/localize"
    inp, _ = _clean_inputs()
    bad = client.post(base, json={"samples": inp["samples"].tolist(), "fs": inp["fs"],
                                  "sensor_positions": inp["sensor_positions"], "units": "m", "frame": "scene:X",
                                  "assumed_speed_m_s": 2500.0, "bounds_min": BOUNDS_MIN, "bounds_max": BOUNDS_MAX,
                                  "band_hz": [300.0]})
    assert bad.status_code == 422
    res = client.post(base, json={"samples": inp["samples"].tolist(), "fs": inp["fs"],
                                  "sensor_positions": inp["sensor_positions"], "units": "m", "frame": "scene:X",
                                  "assumed_speed_m_s": 2500.0, "bounds_min": BOUNDS_MIN, "bounds_max": BOUNDS_MAX,
                                  "clock_sigma_s": 50e-6})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["contract"] == "SUBSURFACE.acoustic_localization"
    assert "route_target_eligibility" in body and body["route_target_eligibility"]["eligible"] is False


# ---- benchmark harness smoke (full numbers are produced by the benchmark run, not by this test) ----------

def test_benchmark_harness_reports_both_decoy_and_knock_metrics():
    r = bm.run_arm(range(100, 101), assumed_v=2500.0, declared_clock_s=50e-6, depths=(5.0,), snrs=(10.0,))
    assert set(r) == {"knocks", "decoys"}
    assert r["knocks"]["n"] == 1
    assert set(r["decoys"]) >= {"diffuse", "surface_generator", "buried_generator", "ALL_DECOYS"}
    lo, hi = bm.clopper_pearson(0, 10)
    assert lo == 0.0 and 0.25 < hi < 0.35
