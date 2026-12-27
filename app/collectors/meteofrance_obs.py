"""Météo-France 6-minute ground observations: ``DPPaquetObs/v2`` on ``portail-api.meteofrance.fr``.

``https://public-api.meteofrance.fr/public/DPPaquetObs/v2/paquet/stations/infrahoraire-6m?date=...&format=json`` answers, in one
call, the latest 6-minute observation of every open real-time ground station of Météo-France's Radome network, published under
**Licence Ouverte 2.0 (Etalab)** (https://portail-api.meteofrance.fr/web/fr/api/PaquetObs).

Why we read the whole national package at once:

- One request every ``TTL_SECONDS`` (360 s = 6 minutes, the cadence of the network) serves every surf spot and coastal query,
  using at most 10 requests per hour out of the 50 requests per minute allowed on the free plan.
- Only records that carry a 10 m wind speed (``ff``) are kept, so a closer station that has no anemometer (or whose anemometer
  is down) never hides a nearby coastal wind station. The others (more than half of the rain gauges) are read by ``parse_ground``
  only, for the learned rain worked out in shadow (ADR 0113), from the same answer.

Units in the upstream JSON package and how Vigie converts them:

- ``ff`` (m/s, 10-minute mean wind speed at 10 m) -> ``wind_speed_kmh`` (``round(ff * 3.6, 1)``).
- ``raf10`` (m/s, 10-minute max wind gust at 10 m in ``DPPaquetObs/v2``; ``fxi10`` or ``fxy`` in ``v1``) -> ``wind_gust_kmh``
  (``round(v * 3.6, 1)``).
- ``dd`` (degrees, 10-minute wind direction at 10 m; ``0`` when ``ff == 0`` means calm wind) -> ``wind_from_deg`` (``0..359``,
  ``None`` when calm or absent).
- ``t`` (Kelvin, air temperature at 2 m) -> ``air_temp_c`` (``round(t - 273.15, 1)``).
- ``u`` (percent, relative humidity at 2 m) -> ``humidity_pct`` (``int(round(u))``).
- ``pmer`` (Pascal, sea-level pressure) -> ``pressure_hpa`` (``round(pmer / 100.0, 1)``).
- ``rr_per`` (mm, precipitation over the last 6 minutes) -> ``precip_6m_mm`` (``round(rr_per, 1)``).
- ``vv`` (m, horizontal visibility, never under 100 m in this package), given by about 157 stations of the 1,830 -> ``visibility_m``
  of ``parse_visibility`` (ADR 0123), read from the same answer whether the station has an anemometer or not.

Key configuration: reads ``VIGIE_METEOFRANCE_OBS_API_KEY`` first and falls back to ``VIGIE_METEOFRANCE_API_KEY`` when unset, so a
single Météo-France portal token subscribed to both ``DPVigilance`` and ``DPPaquetObs`` works out of the box.
"""

from __future__ import annotations

import logging
import math
import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, NamedTuple, Optional

import httpx

from app import clock
from app.collectors.base import METEO_FRANCE_PORTAL_CONNECTION, BaseCollector, optional_float

PAQUET_URL = "https://public-api.meteofrance.fr/public/DPPaquetObs/v2/paquet/stations/infrahoraire-6m"
KEY_ENV = "VIGIE_METEOFRANCE_OBS_API_KEY"
FALLBACK_KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
TTL_SECONDS = 360
# Two equal measures farther apart than this are not in a row. Hours, not minutes: an instance that nobody asks for long still sees a
# frozen sensor when it is read again and again.
SAME_ROW_GAP_S = 3 * 3600
# A measure dated further ahead than this comes from a wrong clock: kept, it would hide the station until that time.
MAX_AHEAD_S = 5 * 60

# What a ground station can measure, ours and wide: past it a number is a fault of the station or another way to write a gap. The
# strongest gust measured is 408 km/h, the temperatures go from -89 to 57 °C and the highest pressure is about 1085 hPa (World
# Meteorological Organization). ``station_networks.py`` holds the stations of the other countries to the same.
MAX_WIND_KMH = 450.0
MIN_AIR_C, MAX_AIR_C = -95.0, 65.0
MAX_PRESSURE_HPA = 1100.0
MAX_RAIN_6M_MM = 200.0  # the most rain measured in one minute is 38 mm

log = logging.getLogger(__name__)
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")


def latest_6min_utc(now_unix: Optional[float] = None) -> datetime:
    """Latest publishable 6-minute observation timestamp (UTC, 6-minute safety margin)."""
    now_s = clock.wall() if now_unix is None else now_unix
    ref = datetime.fromtimestamp(now_s, tz=timezone.utc) - timedelta(minutes=6)
    return ref.replace(minute=(ref.minute // 6) * 6, second=0, microsecond=0)


@dataclass(frozen=True)
class StationReading:
    """The latest observation of one ground station: a 6-minute one of Météo-France, or a 10-minute one of another country's
    network (``app/collectors/station_networks.py``, which gives the station's name and altitude with it)."""

    station_id: str
    measured_utc: int
    wind_speed_kmh: float
    wind_gust_kmh: Optional[float]
    wind_from_deg: Optional[int]
    air_temp_c: Optional[float]
    humidity_pct: Optional[int]
    pressure_hpa: Optional[float]
    precip_6m_mm: Optional[float]
    lat: Optional[float] = None
    lon: Optional[float] = None
    name: Optional[str] = None
    alt_m: Optional[int] = None
    anemometer_m: Optional[float] = None  # height of the anemometer above the ground, when the service gives it


Readings = dict[str, StationReading]


class GroundReading(NamedTuple):
    """The rain and the air of one station over 6 minutes, with or without an anemometer. ``NaN``: the station did not give it."""

    station: int
    measured_utc: int
    lat: float
    lon: float
    rain_mm: float
    temp_c: float
    humidity_pct: float
    wind_ms: float


class VisibilityReading(NamedTuple):
    """The visibility one station measured, with what tells fog from rain and a working sensor from a frozen one. ``None``: not given."""

    station_id: str
    measured_utc: int
    lat: float
    lon: float
    visibility_m: int
    humidity_pct: Optional[float]
    precip_6m_mm: Optional[float]
    same_since_utc: int  # the first measure in a row, as far as this instance saw, that gave this very visibility


@dataclass(frozen=True)
class Package:
    """What one 6-minute package gives: the stations that measure the wind, and those that measure the visibility."""

    readings: Readings
    visibilities: tuple[VisibilityReading, ...] = ()


@dataclass(frozen=True)
class LatestStations:
    """All current station observations from the latest 6-minute package."""

    readings: Readings
    stale: bool


def meteofrance_obs_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)`` read from ``VIGIE_METEOFRANCE_OBS_API_KEY`` (or ``VIGIE_METEOFRANCE_API_KEY`` when unset)."""
    source = env if env is not None else os.environ
    for var_name in (KEY_ENV, FALLBACK_KEY_ENV):
        raw = (source.get(var_name) or "").strip()
        if not raw:
            continue
        if not _KEY_SHAPE.match(raw):
            return None, f"{var_name} is set but is not shaped as a Météo-France API token: it is not used"
        return raw, None
    return None, None


def _parse_iso_utc(raw: Any) -> Optional[int]:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def _extract_rows(payload: Any) -> list[dict[str, Any]]:
    """Accept a JSON list (``v1`` or ``v2`` ``format=json``) or a GeoJSON ``FeatureCollection``."""
    raw_items: Any = payload.get("features") if isinstance(payload, dict) and isinstance(payload.get("features"), list) else payload
    if not isinstance(raw_items, list):
        raise ValueError("Météo-France DPPaquetObs answer is not a JSON list or GeoJSON FeatureCollection")
    rows: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        props = item.get("properties")
        if not isinstance(props, dict):
            rows.append(item)
            continue
        row = dict(props)
        coords = (item.get("geometry") or {}).get("coordinates") if isinstance(item.get("geometry"), dict) else None
        if isinstance(coords, list) and len(coords) >= 2 and row.get("lat") is None and row.get("lon") is None:
            row["lon"], row["lat"] = coords[0], coords[1]
        rows.append(row)
    return rows


def _position(row: dict[str, Any]) -> tuple[Optional[float], Optional[float]]:
    """The station's position as the package gives it (``lat``/``lon`` in degrees), or ``(None, None)`` when it is not a place."""
    lat, lon = optional_float(row.get("lat")), optional_float(row.get("lon"))
    if lat is None or lon is None or not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    return round(lat, 5), round(lon, 5)


def parse_latest(payload: Any) -> Readings:
    """Parse the JSON list or GeoJSON features returned by ``DPPaquetObs`` keyed by 8-digit ``station_id``."""
    readings: Readings = {}
    for row in _extract_rows(payload):
        raw_id = str(row.get("geo_id_insee") or "").strip()
        if not raw_id:
            continue
        station_id = raw_id.zfill(8)
        measured_utc = _parse_iso_utc(row.get("validity_time"))
        ff_ms = optional_float(row.get("ff"))
        if measured_utc is None or ff_ms is None or not 0 <= ff_ms * 3.6 <= MAX_WIND_KMH:
            continue
        wind_speed_kmh = round(ff_ms * 3.6, 1)
        gust_ms = optional_float(row.get("raf10"))
        if gust_ms is None:
            gust_ms = optional_float(row.get("fxi10"))
        if gust_ms is None:
            gust_ms = optional_float(row.get("fxy"))
        wind_gust_kmh = round(gust_ms * 3.6, 1) if gust_ms is not None and 0 <= gust_ms * 3.6 <= MAX_WIND_KMH else None

        dd_raw = optional_float(row.get("dd"))
        if dd_raw is None or not 0 <= dd_raw <= 360 or (ff_ms == 0 and dd_raw == 0):
            wind_from_deg: Optional[int] = None
        else:
            wind_from_deg = int(round(dd_raw)) % 360

        temp_k = optional_float(row.get("t"))
        air_temp_c = round(temp_k - 273.15, 1) if temp_k is not None and MIN_AIR_C <= temp_k - 273.15 <= MAX_AIR_C else None

        hum_raw = optional_float(row.get("u"))
        humidity_pct = int(round(hum_raw)) if hum_raw is not None and 0.0 <= hum_raw <= 100.0 else None

        pmer_pa = optional_float(row.get("pmer"))
        pressure_hpa = round(pmer_pa / 100.0, 1) if pmer_pa is not None and 80000.0 < pmer_pa <= MAX_PRESSURE_HPA * 100 else None

        rr_mm = optional_float(row.get("rr_per"))
        precip_6m_mm = round(rr_mm, 1) if rr_mm is not None and 0.0 <= rr_mm <= MAX_RAIN_6M_MM else None

        prev = readings.get(station_id)
        if prev is not None and prev.measured_utc >= measured_utc:
            continue
        lat, lon = _position(row)
        readings[station_id] = StationReading(
            station_id=station_id,
            measured_utc=measured_utc,
            wind_speed_kmh=wind_speed_kmh,
            wind_gust_kmh=wind_gust_kmh,
            wind_from_deg=wind_from_deg,
            air_temp_c=air_temp_c,
            humidity_pct=humidity_pct,
            pressure_hpa=pressure_hpa,
            precip_6m_mm=precip_6m_mm,
            lat=lat,
            lon=lon,
        )
    return readings


def _between(raw: Any, low: float, high: float) -> float:
    value = optional_float(raw)
    return value if value is not None and low <= value <= high else math.nan


def parse_ground(payload: Any) -> list[GroundReading]:
    """Every station of the package that has a number, a position and a time, whatever it measures."""
    readings: list[GroundReading] = []
    for row in _extract_rows(payload):
        raw_id = str(row.get("geo_id_insee") or "").strip()
        measured_utc = _parse_iso_utc(row.get("validity_time"))
        lat, lon = _position(row)
        if not raw_id.isdigit() or measured_utc is None or lat is None or lon is None:
            continue
        readings.append(
            GroundReading(
                station=int(raw_id),
                measured_utc=measured_utc,
                lat=lat,
                lon=lon,
                rain_mm=_between(row.get("rr_per"), 0.0, 100.0),
                temp_c=_between(row.get("t"), 150.0, 350.0) - 273.15,
                humidity_pct=_between(row.get("u"), 0.0, 100.0),
                wind_ms=_between(row.get("ff"), 0.0, 120.0),
            )
        )
    return readings


def parse_visibility(payload: Any) -> list[VisibilityReading]:
    """Every station of the package that has a visibility, a position and a time, with or without an anemometer."""
    readings: dict[str, VisibilityReading] = {}
    for row in _extract_rows(payload):
        raw_id = str(row.get("geo_id_insee") or "").strip()
        measured_utc = _parse_iso_utc(row.get("validity_time"))
        lat, lon = _position(row)
        visibility = _between(row.get("vv"), 0.0, 100_000.0)
        if not raw_id or measured_utc is None or lat is None or lon is None or math.isnan(visibility):
            continue
        station_id = raw_id.zfill(8)
        prev = readings.get(station_id)
        if prev is not None and prev.measured_utc >= measured_utc:
            continue
        humidity, rain = _between(row.get("u"), 0.0, 100.0), _between(row.get("rr_per"), 0.0, 100.0)
        readings[station_id] = VisibilityReading(
            station_id=station_id,
            measured_utc=measured_utc,
            lat=lat,
            lon=lon,
            visibility_m=int(round(visibility)),
            humidity_pct=None if math.isnan(humidity) else humidity,
            precip_6m_mm=None if math.isnan(rain) else rain,
            same_since_utc=measured_utc,
        )
    return list(readings.values())


def with_same_since(new: list[VisibilityReading], before: Mapping[str, VisibilityReading]) -> dict[str, VisibilityReading]:
    """``new`` by station, each one dated from the first measure in a row that gave the same visibility, after ``before`` (the last
    measures seen). Two measures more than ``SAME_ROW_GAP_S`` apart are not in a row: what happened between them is unknown."""
    merged = dict(before)
    for reading in new:
        prev = before.get(reading.station_id)
        if prev is not None and prev.measured_utc >= reading.measured_utc:
            continue
        if (
            prev is not None
            and prev.visibility_m == reading.visibility_m
            and reading.measured_utc - prev.measured_utc <= SAME_ROW_GAP_S
        ):
            reading = reading._replace(same_since_utc=prev.same_since_utc)
        merged[reading.station_id] = reading
    return merged


class MeteoFranceObsCollector(BaseCollector[Package]):
    """Latest 6-minute observations of Météo-France ground stations (``DPPaquetObs/v2``)."""

    # Told of every package read, whoever asked for it (the learned rain in shadow, ADR 0113); ``None``: nobody listens.
    on_ground: Optional[Callable[[list[GroundReading]], None]] = None

    # One publication more; each reading carries its time (ADR 0112).
    refresh_behind_s = float(TTL_SECONDS)

    def __init__(self, api_key: str, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="meteofrance_obs",
            name="Météo-France 6-minute observations (DPPaquetObs)",
            domain="weather",
            ttl_seconds=TTL_SECONDS,
            timeout_seconds=20.0,
            http_client=http_client,
            connection=METEO_FRANCE_PORTAL_CONNECTION,
        )
        self._key = api_key
        self.secrets = (api_key,)
        self._visibility: dict[str, VisibilityReading] = {}  # the last measure of each station, to see a frozen sensor

    async def fetch_latest(self, force_refresh: bool = False) -> LatestStations:
        res = await self.fetch_ex(cache_key="infrahoraire_6m", force_refresh=force_refresh)
        return LatestStations(readings=res.value.readings, stale=res.stale)

    async def fetch_visibility(self) -> tuple[tuple[VisibilityReading, ...], bool]:
        """The visibility of the stations and whether the package is stale: the package of ``fetch_latest``, no request more."""
        res = await self.fetch_ex(cache_key="infrahoraire_6m")
        return res.value.visibilities, res.stale

    def held_visibility(self) -> tuple[VisibilityReading, ...]:
        """The last measure seen of each station, however old: for who checks their time."""
        return tuple(self._visibility.values())

    async def ground_at(self, measured_utc: int) -> list[GroundReading]:
        """What every station measured at ``measured_utc`` (a multiple of 6 minutes, less than a day ago): the package of that time, for what is worked
        out in shadow (ADR 0126). It is kept nowhere here and changes nothing of ``fetch_latest``. Raises when it cannot be read."""
        asked = {"date": datetime.fromtimestamp(measured_utc, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "format": "json"}
        response = await self._get(self._http_client(), PAQUET_URL, params=asked, headers={"apikey": self._key, "Accept": "application/json"})
        response.raise_for_status()
        readings = await clock.run_blocking(lambda: parse_ground(response.json()))
        return [reading for reading in readings if reading.measured_utc == measured_utc]

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Package:
        headers = {"apikey": self._key, "Accept": "application/json"}
        slot = latest_6min_utc()
        for attempt in range(2):
            target = slot - timedelta(minutes=6 * attempt)
            params = {"date": target.strftime("%Y-%m-%dT%H:%M:%SZ"), "format": "json"}
            resp = await self._get(client, PAQUET_URL, params=params, headers=headers)
            if resp.status_code == 404 and attempt == 0:
                continue
            resp.raise_for_status()
            payload = resp.json()
            readings = parse_latest(payload)
            if not readings:  # some 2,000 stations are in a package: an empty one is not the state of the network
                raise ValueError("Météo-France station package: no reading could be read")
            if self.on_ground is not None:
                try:
                    self.on_ground(parse_ground(payload))
                except Exception:  # an experiment that fails takes nothing from the answer
                    log.warning("the listener of the station package failed", exc_info=True)
            latest = clock.wall() + MAX_AHEAD_S
            seen = [r for r in parse_visibility(payload) if r.measured_utc <= latest]
            self._visibility = with_same_since(seen, self._visibility)
            return Package(readings=readings, visibilities=tuple(self._visibility[r.station_id] for r in seen))
        raise RuntimeError("unreachable")
