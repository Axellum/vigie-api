"""Pure-NumPy inference for the bundled storm-surge TCN (``SurgeTCN``, ADR 0108).

No PyTorch, ONNX Runtime, or SciPy dependency is needed at run time: the weights bundled in
``app/data/surge-tcn-lead24h.npz`` and ``app/data/surge-tcn-lead48h.npz`` (~219 KiB each,
59,137 float32 parameters) are evaluated directly with NumPy dilated 1D convolutions, LayerNorm,
and an Abramowitz & Stegun (7.1.26) rational ``erf`` GELU approximation matching PyTorch's
``nn.GELU()`` to ``<= 3.6e-7`` absolute error.

The model predicts a storm-surge **height adjustment in metres** relative to the ADR 0105
astronomical tide baseline (``FES2022b + REFMAR 49-constituent nodal harmonics``) at the two
measured horizons (``+24 h`` and ``+48 h``). It is **not** a coastal flooding alert:
Météo-France's official *vagues-submersion* vigilance remains the only coastal flooding warning
Vigie serves.

Strict anti-fabrication and fallback rules (ADR 0001, ADR 0017, ADR 0108):

- Never invent missing weather, tide, or gauge observations.
- Require a contiguous 48-hour causal window ``[target - 47 h .. target]`` with at least 90 %
  finite weather and gauge values (``OBSERVED_COLUMNS``) and every feature finite at the target hour ``target``.
- Lag observed REFMAR residuals strictly by ``lead_hours + 1`` hours (no future leakage).
- Reject predictions outside ``[-MAX_SURGE_M, +MAX_SURGE_M]`` (same plausibility guard as
  ADR 0017).
- Fall back strictly to ADR 0017 (``Correction.at``) when available, else plain astronomical
  tide (``0.0 m``), always reporting the source and the reason.

This module is not yet wired into ``GET /v1/tides`` by default because the live API currently
fetches only 14 hours of raw REFMAR measures (``RefmarCollector.WINDOW_HOURS``) and 24 hours of
past hourly weather (``OpenMeteoCollector.HOURLY_PAST_HOURS``), whereas full 48-hour causal
windows at ``+24 h`` need past weather back to ``now - 46 h`` and hourly REFMAR residuals back
to ``now - 59 h``.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

import numpy as np

from app.services import tide_correction, tides
from app.services.geodesy import haversine_km

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
STATIONS_FILE = DATA_DIR / "surge-tcn-stations.json"
WEIGHT_FILES: dict[int, Path] = {
    24: DATA_DIR / "surge-tcn-lead24h.npz",
    48: DATA_DIR / "surge-tcn-lead48h.npz",
}

SUPPORTED_LEADS: tuple[int, ...] = (24, 48)
WINDOW_HOURS = 48
PERSIST_ROLL_HOURS = 12
PERSIST_MIN_SAMPLES = 6
MIN_COVERAGE = 0.90
MAX_DISTANCE_KM = tide_correction.MAX_DISTANCE_KM
MAX_SURGE_M = tide_correction.MAX_ANOMALY_M
DILATIONS: tuple[int, ...] = (1, 2, 4, 8)
LAYER_NORM_EPS = np.float32(1e-5)

FEATURES: tuple[str, ...] = (
    "pressure_msl",
    "dp_3h",
    "wind_u",
    "wind_v",
    "wind_u_sq",
    "wind_v_sq",
    "wind_gusts",
    "tide_m",
    "tide_slope_m_h",
    "lat",
    "lon",
    "station_code",
    "persist_m2",
)
NUM_FEATURES = len(FEATURES)
# The columns that can be missing (weather and gauge persistence). The tide, the place and the station code are always
# there, so counting them would let ~84 % of the weather be missing behind a "90 %" coverage.
OBSERVED_COLUMNS: tuple[int, ...] = tuple(
    FEATURES.index(name)
    for name in ("pressure_msl", "dp_3h", "wind_u", "wind_v", "wind_u_sq", "wind_v_sq", "wind_gusts", "persist_m2")
)

_SQRT_2_INV = np.float32(0.7071067811865475)
_ERF_P = np.float32(0.3275911)
_ERF_A1 = np.float32(0.254829592)
_ERF_A2 = np.float32(-0.284496736)
_ERF_A3 = np.float32(1.421413741)
_ERF_A4 = np.float32(-1.453152027)
_ERF_A5 = np.float32(1.061405429)


@dataclass(frozen=True)
class SurgeStation:
    """A REFMAR gauge supported by the bundled ``SurgeTCN`` weights."""

    id: str
    name: str
    basin: str
    lat: float
    lon: float
    station_code: int
    datum_train_m: float
    tide_source: str


@dataclass(frozen=True)
class HourlyMeteoInput:
    """One hourly weather sample using Vigie's native API units (hPa, km/h, degrees).

    Wind components are converted internally to ``m/s`` (``/ 3.6``) and meteorological
    blowing-toward vectors matching the training pipeline.
    """

    time_utc: int
    pressure_hpa: Optional[float]
    wind_kmh: Optional[float]
    wind_deg: Optional[float]
    wind_gust_kmh: Optional[float]


@dataclass(frozen=True)
class SurgeEstimate:
    """Storm-surge height adjustment (metres) with explicit provenance and fallback reason.

    Carries a height adjustment only — never a coastal flooding warning.
    """

    surge_m: float
    source: Literal["surge_tcn", "adr0017", "tide_only"]
    lead_hours: Optional[int]
    reason: Optional[str]
    station_id: Optional[str] = None
    station_distance_km: Optional[float] = None


def _erf_approx(x: np.ndarray) -> np.ndarray:
    """Vectorized Abramowitz & Stegun 7.1.26 error function approximation (float32)."""
    sign = np.sign(x)
    ax = np.abs(x)
    t = np.float32(1.0) / (np.float32(1.0) + _ERF_P * ax)
    poly = ((((_ERF_A5 * t + _ERF_A4) * t + _ERF_A3) * t + _ERF_A2) * t + _ERF_A1) * t
    return sign * (np.float32(1.0) - poly * np.exp(-ax * ax))


def gelu(x: np.ndarray) -> np.ndarray:
    """Gaussian Error Linear Unit matching PyTorch's exact ``nn.GELU()``."""
    return np.float32(0.5) * x * (np.float32(1.0) + _erf_approx(x * _SQRT_2_INV))


def conv1d_same_dilated(
    x: np.ndarray,
    weight_t: np.ndarray,
    bias: np.ndarray,
    padding: int,
    dilation: int,
) -> np.ndarray:
    """Dilated 1D convolution on ``(T, C_in)`` with transposed kernel ``(K, C_in, C_out)``."""
    steps = x.shape[0]
    kernel_size = weight_t.shape[0]
    if padding == 0 and kernel_size == 1:
        return x @ weight_t[0] + bias
    xp = np.pad(x, ((padding, padding), (0, 0)), mode="constant", constant_values=0.0) if padding > 0 else x
    y = xp[:steps] @ weight_t[0] + bias
    for k in range(1, kernel_size):
        offset = k * dilation
        y += xp[offset : offset + steps] @ weight_t[k]
    return y


def layer_norm(x: np.ndarray, gamma: np.ndarray, beta: np.ndarray) -> np.ndarray:
    """Layer normalization across the last (channel) axis."""
    mean = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    return ((x - mean) / np.sqrt(var + LAYER_NORM_EPS)) * gamma + beta


class SurgeTCNModel:
    """Loaded ``SurgeTCN`` weights for a single forecast horizon (pure NumPy)."""

    def __init__(self, weights_path: Path, lead_hours: int) -> None:
        self.lead_hours = lead_hours
        with np.load(weights_path, allow_pickle=False) as data:
            self.mu = np.asarray(data["mu"], dtype=np.float32)
            self.sd = np.asarray(data["sd"], dtype=np.float32)
            if self.mu.shape != (1, NUM_FEATURES) or self.sd.shape != (1, NUM_FEATURES):
                raise ValueError(f"unexpected normalization shapes in {weights_path.name}")
            if not (np.isfinite(self.mu).all() and np.isfinite(self.sd).all() and (self.sd > 0).all()):
                raise ValueError(f"invalid normalization values in {weights_path.name}")
            self.stem_w = np.transpose(np.asarray(data["stem.weight"], dtype=np.float32), (2, 1, 0))
            self.stem_b = np.asarray(data["stem.bias"], dtype=np.float32)
            if self.stem_w.shape[0] != 1 or self.stem_w.shape[1] != NUM_FEATURES:
                raise ValueError(f"unexpected stem shape in {weights_path.name}")
            hidden = self.stem_w.shape[2]
            self.blocks: tuple[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int], ...] = tuple(
                (
                    np.transpose(np.asarray(data[f"blocks.{idx}.conv.weight"], dtype=np.float32), (2, 1, 0)),
                    np.asarray(data[f"blocks.{idx}.conv.bias"], dtype=np.float32),
                    np.asarray(data[f"blocks.{idx}.norm.weight"], dtype=np.float32),
                    np.asarray(data[f"blocks.{idx}.norm.bias"], dtype=np.float32),
                    dilation,
                )
                for idx, dilation in enumerate(DILATIONS)
            )
            self.head0_w = np.asarray(data["head.0.weight"], dtype=np.float32).T
            self.head0_b = np.asarray(data["head.0.bias"], dtype=np.float32)
            self.head2_w = np.asarray(data["head.2.weight"], dtype=np.float32).T
            self.head2_b = np.asarray(data["head.2.bias"], dtype=np.float32)
            if self.head0_w.shape[0] != hidden * 2 or self.head2_w.shape[1] != 1:
                raise ValueError(f"unexpected head shapes in {weights_path.name}")

    def predict_window(self, window: np.ndarray) -> float:
        """Predict storm surge in metres from a finite ``(48, 13)`` feature matrix."""
        arr = np.asarray(window, dtype=np.float32)
        if arr.shape != (WINDOW_HOURS, NUM_FEATURES):
            raise ValueError(f"expected window shape ({WINDOW_HOURS}, {NUM_FEATURES}), got {arr.shape}")
        if not np.isfinite(arr).all():
            raise ValueError("feature window contains non-finite values")
        x = (arr - self.mu) / self.sd
        h = conv1d_same_dilated(x, self.stem_w, self.stem_b, padding=0, dilation=1)
        for conv_w, conv_b, norm_w, norm_b, dilation in self.blocks:
            residual = conv1d_same_dilated(h, conv_w, conv_b, padding=dilation, dilation=dilation)
            residual = layer_norm(residual, norm_w, norm_b)
            h = h + gelu(residual)
        pooled = np.concatenate([h[-1], h.mean(axis=0)])
        hidden = gelu(pooled @ self.head0_w + self.head0_b)
        out = float((hidden @ self.head2_w + self.head2_b)[0])
        return out


@lru_cache(maxsize=1)
def stations() -> tuple[SurgeStation, ...]:
    """The 11 Atlantic and Channel REFMAR gauges supported by the bundled model."""
    payload = json.loads(STATIONS_FILE.read_text(encoding="utf-8"))
    return tuple(
        SurgeStation(
            id=str(item["id"]),
            name=str(item["name"]),
            basin=str(item["basin"]),
            lat=float(item["lat"]),
            lon=float(item["lon"]),
            station_code=int(item["station_code"]),
            datum_train_m=float(item["datum_train_m"]),
            tide_source=str(item["tide_source"]),
        )
        for item in payload["stations"]
    )


def nearest_station(lat: float, lon: float, max_km: float = MAX_DISTANCE_KM) -> Optional[tuple[SurgeStation, float]]:
    """Nearest supported Atlantic/Channel gauge within ``max_km``, with its distance in km."""
    best: Optional[tuple[SurgeStation, float]] = None
    for station in stations():
        dist = haversine_km(lat, lon, station.lat, station.lon)
        if dist <= max_km and (best is None or dist < best[1]):
            best = (station, dist)
    return best


@lru_cache(maxsize=2)
def load_model(lead_hours: int) -> SurgeTCNModel:
    """Load and cache the bundled pure-NumPy model for ``lead_hours`` (24 or 48)."""
    if lead_hours not in WEIGHT_FILES:
        raise ValueError(f"unsupported lead_hours: {lead_hours}; expected one of {SUPPORTED_LEADS}")
    return SurgeTCNModel(WEIGHT_FILES[lead_hours], lead_hours)


def _finite_or_nan(value: Optional[float]) -> float:
    if value is None:
        return math.nan
    number = float(value)
    return number if math.isfinite(number) else math.nan


def _rolling_m2_residuals(
    residuals_by_hour: Mapping[int, float],
    end_hour_utc: int,
) -> float:
    """Causal 12-hour mean ending at ``end_hour_utc`` (requires >= 6 finite hours)."""
    vals = [
        _finite_or_nan(residuals_by_hour.get(end_hour_utc - offset * 3600))
        for offset in range(PERSIST_ROLL_HOURS)
    ]
    finite = [v for v in vals if math.isfinite(v)]
    if len(finite) < PERSIST_MIN_SAMPLES:
        return math.nan
    return float(sum(finite) / len(finite))


def _hourly_tides_and_slopes(
    station: SurgeStation,
    hours_utc: list[int],
    tide_model: Optional[tides.TideModel],
) -> tuple[np.ndarray, np.ndarray]:
    """Evaluate ADR 0105 tide height (m) and central-difference slope (m/h) at ``hours_utc``."""
    tm = tide_model if tide_model is not None else tides.model()
    extended = np.array(
        [hours_utc[0] - 3600, *hours_utc, hours_utc[-1] + 3600],
        dtype=np.float64,
    )
    mjd = extended / 86400.0 + tides.UNIX_EPOCH_MJD
    heights, _, _ = tides.heights_at_point(tm, station.lat, station.lon, mjd)
    tide_m = heights[1:-1]
    slope = 0.5 * (heights[2:] - heights[:-2])
    return tide_m.astype(np.float32), slope.astype(np.float32)


def build_feature_window(
    station: SurgeStation,
    meteo: Sequence[HourlyMeteoInput],
    refmar_hourly_residuals_m: Mapping[int, float],
    target_hour_utc: int,
    lead_hours: int,
    tide_model: Optional[tides.TideModel] = None,
) -> tuple[Optional[np.ndarray], Optional[str]]:
    """Build the strictly causal ``(48, 13)`` feature matrix ending at ``target_hour_utc``.

    ``refmar_hourly_residuals_m`` maps UTC full-hour epoch seconds to observed hourly residual
    ``obs_level_m - tide_m - station.datum_train_m``. Values are read only up to
    ``target_hour_utc - (lead_hours + 1) * 3600`` (strictly 1 hour before issue time).

    Returns ``(window, None)`` when valid, or ``(None, reason)`` without fabricating missing data.
    """
    if lead_hours not in SUPPORTED_LEADS:
        return None, "unsupported_lead"
    if not meteo:
        return None, "missing_weather"
    if not refmar_hourly_residuals_m:
        return None, "missing_refmar_history"

    target = (int(target_hour_utc) // 3600) * 3600
    hours = [target - (WINDOW_HOURS - 1 - i) * 3600 for i in range(WINDOW_HOURS)]
    meteo_by_hour = {(int(item.time_utc) // 3600) * 3600: item for item in meteo}

    try:
        tide_m, tide_slope = _hourly_tides_and_slopes(station, hours, tide_model)
    except (tides.NoTideHere, ValueError):
        return None, "missing_tide"

    lag_s = (lead_hours + 1) * 3600
    window = np.full((WINDOW_HOURS, NUM_FEATURES), np.nan, dtype=np.float32)

    for i, hour in enumerate(hours):
        item = meteo_by_hour.get(hour)
        if item is not None:
            p = _finite_or_nan(item.pressure_hpa)
            prev_item = meteo_by_hour.get(hour - 3 * 3600)
            p_prev = _finite_or_nan(prev_item.pressure_hpa) if prev_item is not None else math.nan
            dp3 = p - p_prev if (math.isfinite(p) and math.isfinite(p_prev)) else math.nan

            ws_kmh = _finite_or_nan(item.wind_kmh)
            wd_deg = _finite_or_nan(item.wind_deg)
            wg_kmh = _finite_or_nan(item.wind_gust_kmh)
            if math.isfinite(ws_kmh) and math.isfinite(wd_deg):
                ws_ms = ws_kmh / 3.6
                rad = math.radians(wd_deg)
                wu = -ws_ms * math.sin(rad)
                wv = -ws_ms * math.cos(rad)
                wu_sq = wu * abs(wu)
                wv_sq = wv * abs(wv)
            else:
                wu = wv = wu_sq = wv_sq = math.nan
            wg_ms = wg_kmh / 3.6 if math.isfinite(wg_kmh) else math.nan
        else:
            p = dp3 = wu = wv = wu_sq = wv_sq = wg_ms = math.nan

        persist = _rolling_m2_residuals(refmar_hourly_residuals_m, hour - lag_s)

        window[i, 0] = p
        window[i, 1] = dp3
        window[i, 2] = wu
        window[i, 3] = wv
        window[i, 4] = wu_sq
        window[i, 5] = wv_sq
        window[i, 6] = wg_ms
        window[i, 7] = tide_m[i]
        window[i, 8] = tide_slope[i]
        window[i, 9] = station.lat
        window[i, 10] = station.lon
        window[i, 11] = float(station.station_code)
        window[i, 12] = persist

    if not np.isfinite(window[-1]).all():
        return None, "missing_target_step"
    if float(np.mean(np.isfinite(window[:, OBSERVED_COLUMNS]))) < MIN_COVERAGE:
        return None, "insufficient_coverage"

    if not np.isfinite(window).all():
        # Match training: impute rare internal gaps using only the valid column mean inside this past window.
        for col in range(NUM_FEATURES):
            col_vals = window[:, col]
            valid = np.isfinite(col_vals)
            if not valid.any():
                return None, "insufficient_coverage"
            if not valid.all():
                window[~valid, col] = float(col_vals[valid].mean())

    return window, None


def _fallback(
    target_hour_utc: int,
    reason: str,
    correction: Optional[tide_correction.Correction],
    station: Optional[SurgeStation],
    distance_km: Optional[float],
) -> SurgeEstimate:
    station_id = None if station is None else station.id
    dist = None if distance_km is None else round(distance_km, 1)
    if correction is not None and correction.anomaly is not None:
        mjd = np.array([tides.mjd_from_unix(float(target_hour_utc))], dtype=np.float64)
        return SurgeEstimate(
            surge_m=float(correction.at(mjd)[0]),
            source="adr0017",
            lead_hours=None,
            reason=reason,
            station_id=correction.anomaly.station.id,
            station_distance_km=round(correction.anomaly.distance_km, 1),
        )
    return SurgeEstimate(
        surge_m=0.0,
        source="tide_only",
        lead_hours=None,
        reason=reason,
        station_id=station_id,
        station_distance_km=dist,
    )


def predict_with_fallback(
    lat: float,
    lon: float,
    meteo: Sequence[HourlyMeteoInput],
    refmar_hourly_residuals_m: Mapping[int, float],
    target_hour_utc: int,
    lead_hours: int = 24,
    adr0017_correction: Optional[tide_correction.Correction] = None,
    tide_model: Optional[tides.TideModel] = None,
) -> SurgeEstimate:
    """Predict storm surge (m) at ``target_hour_utc`` or fall back strictly to ADR 0017 / plain tide."""
    found = nearest_station(lat, lon)
    if found is None:
        return _fallback(target_hour_utc, "no_station_near", adr0017_correction, None, None)
    station, distance_km = found
    if lead_hours not in SUPPORTED_LEADS:
        return _fallback(target_hour_utc, "unsupported_lead", adr0017_correction, station, distance_km)

    window, reason = build_feature_window(
        station=station,
        meteo=meteo,
        refmar_hourly_residuals_m=refmar_hourly_residuals_m,
        target_hour_utc=target_hour_utc,
        lead_hours=lead_hours,
        tide_model=tide_model,
    )
    if window is None:
        return _fallback(target_hour_utc, reason or "insufficient_coverage", adr0017_correction, station, distance_km)

    try:
        pred_m = load_model(lead_hours).predict_window(window)
    except (OSError, ValueError, KeyError):
        return _fallback(target_hour_utc, "model_unavailable", adr0017_correction, station, distance_km)

    if not math.isfinite(pred_m) or abs(pred_m) > MAX_SURGE_M:
        return _fallback(target_hour_utc, "implausible_prediction", adr0017_correction, station, distance_km)

    return SurgeEstimate(
        surge_m=round(pred_m, 4),
        source="surge_tcn",
        lead_hours=lead_hours,
        reason=None,
        station_id=station.id,
        station_distance_km=round(distance_km, 1),
    )
