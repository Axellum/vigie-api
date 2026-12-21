"""Offline tests for pure-NumPy ``SurgeTCN`` storm-surge inference (``app/services/surge_prediction.py``, ADR 0108).

No network access and no PyTorch/ONNX/SciPy dependency.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from app.services import surge_prediction as sp
from app.services import tide_correction as tc
from app.services import tides

# 2026-11-15 12:00 UTC (inside the tide arguments table, 2024-2045)
TARGET_UTC = 1794744000
BREST = (48.3829, -4.49504)


def _synthetic_meteo(target_utc: int, hours_back: int = 52) -> list[sp.HourlyMeteoInput]:
    target = (target_utc // 3600) * 3600
    rows: list[sp.HourlyMeteoInput] = []
    for h in range(target - hours_back * 3600, target + 3600, 3600):
        # Moderate low-pressure westerly wind (km/h, Vigie native units)
        rows.append(
            sp.HourlyMeteoInput(
                time_utc=h,
                pressure_hpa=1002.0 + 0.05 * ((target - h) / 3600.0),
                wind_kmh=36.0,  # exactly 10.0 m/s
                wind_deg=270.0,  # from west -> blowing east (u=+10, v=0)
                wind_gust_kmh=54.0,  # exactly 15.0 m/s
            )
        )
    return rows


def _synthetic_residuals(target_utc: int, lead_hours: int, value_m: float = 0.25, hours_back: int = 62) -> dict[int, float]:
    target = (target_utc // 3600) * 3600
    latest = target - (lead_hours + 1) * 3600
    return {latest - i * 3600: value_m for i in range(hours_back)}


def _adr0017_correction(measured_utc: int, anomaly_m: float = 0.22) -> tc.Correction:
    station = next(s for s in tc.stations() if s.id == "3")
    return tc.Correction(
        anomaly=tc.Anomaly(
            station=station,
            distance_km=0.4,
            measured_mjd=tides.mjd_from_unix(float(measured_utc)),
            anomaly_m=anomaly_m,
            minutes=745,
        ),
        reason=None,
        station=station,
        distance_km=0.4,
    )


def test_bundled_weights_and_stations_are_valid() -> None:
    st = sp.stations()
    assert len(st) == 11
    assert {s.basin for s in st} == {"ATL"}
    assert "524" not in {s.id for s in st}  # Marseille evaluated only, not served
    assert len({s.station_code for s in st}) == 11
    for lead in sp.SUPPORTED_LEADS:
        path = sp.WEIGHT_FILES[lead]
        assert path.exists() and 150_000 < path.stat().st_size < 300_000
        model = sp.load_model(lead)
        assert model.mu.shape == (1, sp.NUM_FEATURES)
        assert model.sd.shape == (1, sp.NUM_FEATURES)
        assert np.isfinite(model.mu).all() and np.isfinite(model.sd).all() and (model.sd > 0).all()
        assert np.isfinite(model.stem_w).all() and np.isfinite(model.stem_b).all()
        assert np.isfinite(model.head0_w).all() and np.isfinite(model.head2_w).all()
        for conv_w, conv_b, norm_w, norm_b, _dil in model.blocks:
            assert np.isfinite(conv_w).all() and np.isfinite(conv_b).all()
            assert np.isfinite(norm_w).all() and np.isfinite(norm_b).all()


def test_gelu_matches_exact_math_erf() -> None:
    x = np.linspace(-5.0, 5.0, 1001, dtype=np.float32)
    ref = np.array([0.5 * float(v) * (1.0 + math.erf(float(v) / math.sqrt(2.0))) for v in x], dtype=np.float32)
    got = sp.gelu(x)
    assert np.max(np.abs(got - ref)) < 1e-6


def test_wind_units_and_vector_convention_and_causal_lag() -> None:
    brest, _ = sp.nearest_station(*BREST) or (None, 0.0)
    assert brest is not None and brest.id == "3"
    meteo = _synthetic_meteo(TARGET_UTC)
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=24, value_m=0.25)
    # Inject a huge future residual strictly AFTER target - (lead + 1 h): must be completely ignored!
    residuals[TARGET_UTC - 24 * 3600] = 99.0
    residuals[TARGET_UTC] = 99.0

    win, reason = sp.build_feature_window(brest, meteo, residuals, TARGET_UTC, lead_hours=24)
    assert reason is None and win is not None
    assert win.shape == (48, 13)
    assert np.isfinite(win).all()
    # Westerly 36 km/h = 10 m/s blowing east: u = +10, v = 0, u_sq = +100, v_sq = 0, gust = 15 m/s
    assert win[-1, 2] == pytest.approx(10.0, abs=1e-4)
    assert win[-1, 3] == pytest.approx(0.0, abs=1e-4)
    assert win[-1, 4] == pytest.approx(100.0, abs=1e-3)
    assert win[-1, 5] == pytest.approx(0.0, abs=1e-3)
    assert win[-1, 6] == pytest.approx(15.0, abs=1e-4)
    # dp_3h: pressure decreases by 0.05 hPa/h -> -0.15 hPa over 3 h
    assert win[-1, 1] == pytest.approx(-0.15, abs=1e-4)
    # persist_m2 at target step must remain 0.25 (future 99.0 untouched)
    assert win[-1, 12] == pytest.approx(0.25, abs=1e-5)
    assert np.allclose(win[:, 12], 0.25, atol=1e-5)


def test_internal_gaps_above_90pct_fill_from_past_window_only() -> None:
    brest, _ = sp.nearest_station(*BREST) or (None, 0.0)
    assert brest is not None
    meteo = _synthetic_meteo(TARGET_UTC, hours_back=47)  # omits 3 extra hours for dp_3h at window start
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=24, value_m=0.30, hours_back=60)
    win, reason = sp.build_feature_window(brest, meteo, residuals, TARGET_UTC, lead_hours=24)
    assert reason is None and win is not None
    assert np.isfinite(win).all()
    # Filled dp_3h equals the mean of the valid entries inside the same window (-0.15 hPa)
    assert win[0, 1] == pytest.approx(-0.15, abs=1e-4)


@pytest.mark.parametrize("lead", sp.SUPPORTED_LEADS)
def test_predict_with_fallback_runs_end_to_end(lead: int) -> None:
    meteo = _synthetic_meteo(TARGET_UTC)
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=lead, value_m=0.20)
    res = sp.predict_with_fallback(
        BREST[0],
        BREST[1],
        meteo=meteo,
        refmar_hourly_residuals_m=residuals,
        target_hour_utc=TARGET_UTC,
        lead_hours=lead,
    )
    assert res.source == "surge_tcn"
    assert res.reason is None
    assert res.lead_hours == lead
    assert res.station_id == "3"
    assert -sp.MAX_SURGE_M <= res.surge_m <= sp.MAX_SURGE_M


def test_strict_fallback_to_adr0017_and_plain_tide() -> None:
    corr = _adr0017_correction(TARGET_UTC - 24 * 3600, anomaly_m=0.20)
    meteo = _synthetic_meteo(TARGET_UTC)
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=24, value_m=0.20)

    # 1) Missing weather -> ADR 0017 fallback, else tide_only 0.0
    fb_weather = sp.predict_with_fallback(
        BREST[0], BREST[1], [], residuals, TARGET_UTC, lead_hours=24, adr0017_correction=corr
    )
    assert fb_weather.source == "adr0017" and fb_weather.reason == "missing_weather"
    assert fb_weather.surge_m == pytest.approx(0.20 / math.exp(24.0 / tc.TAU_HOURS), abs=1e-4)

    fb_plain = sp.predict_with_fallback(BREST[0], BREST[1], [], residuals, TARGET_UTC, lead_hours=24)
    assert fb_plain.source == "tide_only" and fb_plain.reason == "missing_weather" and fb_plain.surge_m == 0.0

    # 2) Missing REFMAR history
    fb_ref = sp.predict_with_fallback(BREST[0], BREST[1], meteo, {}, TARGET_UTC, lead_hours=24, adr0017_correction=corr)
    assert fb_ref.source == "adr0017" and fb_ref.reason == "missing_refmar_history"

    # 3) Unsupported horizon
    fb_lead = sp.predict_with_fallback(
        BREST[0], BREST[1], meteo, residuals, TARGET_UTC, lead_hours=12, adr0017_correction=corr
    )
    assert fb_lead.source == "adr0017" and fb_lead.reason == "unsupported_lead"

    # 4) No supported station within 50 km (Marseille is outside served ATL/Channel gauges)
    fb_far = sp.predict_with_fallback(43.2788, 5.3538, meteo, residuals, TARGET_UTC, lead_hours=24)
    assert fb_far.source == "tide_only" and fb_far.reason == "no_station_near" and fb_far.surge_m == 0.0

    # 5) Missing target hour value (non-finite last step)
    partial_meteo = meteo[:-1]
    fb_target = sp.predict_with_fallback(BREST[0], BREST[1], partial_meteo, residuals, TARGET_UTC, lead_hours=24)
    assert fb_target.source == "tide_only" and fb_target.reason == "missing_target_step"

    # 6) Insufficient window coverage (< 90 %)
    sparse_meteo = meteo[-10:]
    fb_cov = sp.predict_with_fallback(BREST[0], BREST[1], sparse_meteo, residuals, TARGET_UTC, lead_hours=24)
    assert fb_cov.source == "tide_only" and fb_cov.reason == "insufficient_coverage"


def test_implausible_prediction_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    corr = _adr0017_correction(TARGET_UTC - 24 * 3600, anomaly_m=0.10)
    meteo = _synthetic_meteo(TARGET_UTC)
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=24, value_m=0.10)

    class AbsurdModel:
        def predict_window(self, _window: np.ndarray) -> float:
            return 2.5

    monkeypatch.setattr(sp, "load_model", lambda _lead: AbsurdModel())
    res = sp.predict_with_fallback(
        BREST[0], BREST[1], meteo, residuals, TARGET_UTC, lead_hours=24, adr0017_correction=corr
    )
    assert res.source == "adr0017" and res.reason == "implausible_prediction"


def test_missing_weight_file_raises_clearly_and_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    corr = _adr0017_correction(TARGET_UTC - 24 * 3600, anomaly_m=0.10)
    meteo = _synthetic_meteo(TARGET_UTC)
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=24, value_m=0.10)
    sp.load_model.cache_clear()
    monkeypatch.setitem(sp.WEIGHT_FILES, 24, tmp_path / "absent.npz")
    try:
        res = sp.predict_with_fallback(
            BREST[0], BREST[1], meteo, residuals, TARGET_UTC, lead_hours=24, adr0017_correction=corr
        )
        assert res.source == "adr0017" and res.reason == "model_unavailable"
    finally:
        sp.load_model.cache_clear()


def test_no_warning_or_alert_field_exposed() -> None:
    res = sp.SurgeEstimate(surge_m=0.35, source="surge_tcn", lead_hours=24, reason=None, station_id="3", station_distance_km=0.4)
    assert not hasattr(res, "warning") and not hasattr(res, "alert") and not hasattr(res, "flooding")


def test_coverage_counts_only_the_weather_and_the_gauge() -> None:
    # 7 weather hours dropped: 56 of the 384 weather and gauge cells (85 % left, under 90 %), but only 9 % of all 624
    # cells, since the tide, place and code columns are always there. Counting those hid the gap before.
    brest, _ = sp.nearest_station(*BREST) or (None, 0.0)
    assert brest is not None
    target = (TARGET_UTC // 3600) * 3600
    dropped = {10, 14, 18, 22, 26, 30, 34}  # 4 h apart: each removes its row and the dp_3h of 3 h later, no overlap
    meteo = [row for row in _synthetic_meteo(TARGET_UTC) if (target - row.time_utc) // 3600 not in dropped]
    residuals = _synthetic_residuals(TARGET_UTC, lead_hours=24, value_m=0.30, hours_back=62)
    win, reason = sp.build_feature_window(brest, meteo, residuals, TARGET_UTC, lead_hours=24)
    assert win is None
    assert reason == "insufficient_coverage"


def _reference_forward(path: Path, window: np.ndarray) -> float:
    """The network written again from PyTorch's definitions, loop by loop, without the module's helpers.

    Conv1d: out[t, o] = b[o] + sum over c, k of w[o, c, k] * x_padded[t + k * dilation, c] (a cross-correlation);
    LayerNorm over channels with the biased variance; GELU with the exact erf; head on [last step, time mean].
    """
    with np.load(path, allow_pickle=False) as data:
        w = {key: np.asarray(data[key], dtype=np.float64) for key in data.files}
    x = (np.asarray(window, dtype=np.float64) - w["mu"]) / w["sd"]
    steps = x.shape[0]

    def conv(inp: np.ndarray, weight: np.ndarray, bias: np.ndarray, dilation: int) -> np.ndarray:
        c_out, c_in, kernel = weight.shape
        pad = dilation * (kernel - 1) // 2
        padded = np.zeros((steps + 2 * pad, c_in))
        padded[pad : pad + steps] = inp
        out = np.zeros((steps, c_out))
        for t in range(steps):
            for k in range(kernel):
                out[t] += weight[:, :, k] @ padded[t + k * dilation]
            out[t] += bias
        return out

    def gelu(v: np.ndarray) -> np.ndarray:
        return np.vectorize(lambda a: 0.5 * a * (1.0 + math.erf(a / math.sqrt(2.0))))(v)

    h = conv(x, w["stem.weight"], w["stem.bias"], 1)
    for idx, dilation in enumerate(sp.DILATIONS):
        r = conv(h, w[f"blocks.{idx}.conv.weight"], w[f"blocks.{idx}.conv.bias"], dilation)
        mean = r.mean(axis=1, keepdims=True)
        var = ((r - mean) ** 2).mean(axis=1, keepdims=True)
        r = (r - mean) / np.sqrt(var + 1e-5) * w[f"blocks.{idx}.norm.weight"] + w[f"blocks.{idx}.norm.bias"]
        h = h + gelu(r)
    pooled = np.concatenate([h[-1], h.mean(axis=0)])
    hidden = gelu(w["head.0.weight"] @ pooled + w["head.0.bias"])
    return float((w["head.2.weight"] @ hidden + w["head.2.bias"])[0])


@pytest.mark.parametrize("lead", sp.SUPPORTED_LEADS)
def test_network_output_matches_a_loop_written_from_pytorch_definitions(lead: int) -> None:
    model = sp.load_model(lead)
    steps = np.arange(sp.WINDOW_HOURS, dtype=np.float64)[:, None]
    cols = np.arange(sp.NUM_FEATURES, dtype=np.float64)[None, :]
    # A window that moves on every feature, around the training means (no flat input that hides an offset).
    window = model.mu.astype(np.float64) + model.sd.astype(np.float64) * np.sin(0.37 * steps + 0.91 * cols)
    expected = _reference_forward(sp.WEIGHT_FILES[lead], window)
    assert model.predict_window(window.astype(np.float32)) == pytest.approx(expected, abs=2e-4)
    # The last hour weighs on its own (h[-1]): changing only it changes the answer.
    moved = window.copy()
    moved[-1, 0] += 3.0 * float(model.sd[0, 0])
    assert abs(model.predict_window(moved.astype(np.float32)) - model.predict_window(window.astype(np.float32))) > 1e-4
