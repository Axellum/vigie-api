"""Whether the ground station nearest to a place measures fog now (``measured_fog`` of ``GET /v1/point``, ADR 0123).

The visibility comes from the 6-minute package of Météo-France that ``app/collectors/meteofrance_obs.py`` already reads, at most
once every 6 minutes for all. It is what a station measures, never a forecast: the weather code, the icons and the alerts do not read it.

The settings are ours, chosen on the hourly measures of 172 stations over 2025 and 2026 (ADR 0123 has the figures).
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal, Optional

from app import clock
from app.attribution import credit_text
from app.collectors.meteofrance_obs import MAX_AHEAD_S, MeteoFranceObsCollector, VisibilityReading
from app.models.measured_fog import MeasuredFog
from app.services.geodesy import haversine_km
from app.services.station_wind import names

FOG_BELOW_M = 1000
MAX_DISTANCE_KM = 20.0
MAX_ALTITUDE_GAP_M = 50
MAX_AGE_S = 30 * 60
# Fog is saturated air: a low visibility in drier air is a dirty or broken sensor, dust or smoke.
MIN_HUMIDITY_PCT = 90.0
# The same low value, to the metre given, for longer than this: a frozen sensor.
FROZEN_AFTER_S = 12 * 3600
# The answer of a point never waits longer than this for the stations.
WAIT_S = 3.0
DERIVED = [
    "status",
    "distance_km",
    "fog_below_m",
    "max_distance_km",
    "max_altitude_gap_m",
    "max_age_minutes",
]


def _coherent(reading: VisibilityReading) -> bool:
    """Whether a measure can be believed. Only a low visibility is questioned: it is the one that would announce fog."""
    if reading.visibility_m >= FOG_BELOW_M:
        return True
    if reading.humidity_pct is None or reading.humidity_pct < MIN_HUMIDITY_PCT or reading.precip_6m_mm is None:
        return False
    return reading.measured_utc - reading.same_since_utc <= FROZEN_AFTER_S


def _answer(status: Literal["fog", "no_fog", "precipitation", "no_measure", "unavailable"], **more: Any) -> MeasuredFog:
    return MeasuredFog(
        status=status,
        fog_below_m=FOG_BELOW_M,
        max_distance_km=MAX_DISTANCE_KM,
        max_altitude_gap_m=MAX_ALTITUDE_GAP_M,
        max_age_minutes=MAX_AGE_S // 60,
        derived=list(DERIVED),
        attribution=credit_text("meteofrance_obs", "meteofrance_station_names"),
        **more,
    )


def nearest_measure(
    readings: tuple[VisibilityReading, ...], lat: float, lon: float, altitude_m: Optional[float], now_unix: float, stale: bool = False
) -> MeasuredFog:
    """What the nearest usable station measures. The nearest one decides: fog at a farther one is not announced over its clear air.
    ``altitude_m`` unknown: no station can be said to stand at the height of the place, so none is used."""
    best: Optional[tuple[float, int, VisibilityReading]] = None
    if altitude_m is not None:
        for reading in readings:
            if not -MAX_AHEAD_S <= now_unix - reading.measured_utc <= MAX_AGE_S:
                continue
            distance = haversine_km(lat, lon, reading.lat, reading.lon)
            if distance > MAX_DISTANCE_KM or (best is not None and distance >= best[0]):
                continue
            altitude = names().get(reading.station_id, (None, None))[1]
            if altitude is None or abs(altitude - altitude_m) > MAX_ALTITUDE_GAP_M or not _coherent(reading):
                continue
            best = (distance, altitude, reading)
    if best is None:
        return _answer("no_measure", stale=stale)
    distance, altitude, reading = best
    if reading.visibility_m >= FOG_BELOW_M:
        status: Literal["fog", "no_fog", "precipitation"] = "no_fog"
    else:
        status = "precipitation" if reading.precip_6m_mm else "fog"
    return _answer(
        status,
        station_id=reading.station_id,
        station_name=names()[reading.station_id][0],
        station_alt_m=altitude,
        station_lat=reading.lat,
        station_lon=reading.lon,
        distance_km=round(distance, 1),
        visibility_m=reading.visibility_m,
        measured_utc=reading.measured_utc,
        stale=stale,
    )


async def read_visibility(collector: MeteoFranceObsCollector) -> Optional[tuple[tuple[VisibilityReading, ...], bool]]:
    """The visibility of the stations, and whether it is an old copy. When they cannot be read in ``WAIT_S``, the last measures held while
    one is still recent enough to be said; else ``None``."""
    try:
        return await asyncio.wait_for(collector.fetch_visibility(), WAIT_S)
    except Exception:  # noqa: BLE001 - a failing network never fails the point
        held = collector.held_visibility()
        return (held, True) if any(clock.wall() - r.measured_utc <= MAX_AGE_S for r in held) else None


def measured_fog(
    read: Optional[tuple[tuple[VisibilityReading, ...], bool]], lat: float, lon: float, altitude_m: Optional[float], now_unix: float
) -> MeasuredFog:
    if read is None:
        return _answer("unavailable")
    readings, stale = read
    return nearest_measure(readings, lat, lon, altitude_m, now_unix, stale)
