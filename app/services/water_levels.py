"""The rivers and the groundwater near a place in France (``GET /v1/water/levels``, ADR 0057), from Hub'Eau.

- **Rivers**: the stations in service within 20 km and their newest reading (one request for all of them, the last 6 hours). The **main**
  station is the nearest one that measured a flow: its last 48 hours (one point an hour) and the mean flow of the month over its years (the
  median of its monthly means) are added, so that a reading can be compared. Up to ``MAX_RIVERS`` stations are given, the main one first.
- **Groundwater**: the nearest well that measured in the last ``WELL_RECENT_DAYS`` days, its newest level (hourly when it has one, else
  daily) and where that level stands among the levels of the same season of the other years (15 days either side of the date).

The trend, the month mean and the season class are Vigie's (named in ``derived``); the readings are raw, as Hub'Eau publishes them. A place
outside France is answered ``outside_coverage`` without a request (the offline index of countries). A part that cannot be read is left out
and said in the note; nothing is filled in.
"""

from __future__ import annotations

import asyncio
import statistics
from datetime import UTC, datetime
from typing import Optional

from app import clock
from app.attribution import credit_text
from app.collectors.base import CollectorUnavailableError
from app.collectors.hubeau import (
    HubEauHydrometryCollector,
    HubEauPiezometryCollector,
    Reading,
    RiverStation,
    StationReadings,
    Well,
    season_rank,
)
from app.models.water_levels import Groundwater, MainRiver, RiverPoint, RiverReading, WaterLevelsResponse
from app.services.geodesy import haversine_km
from app.services.place_risks import covered

CREDIT_RIVERS = ("hubeau_hydrometry",)
CREDIT_WELLS = ("hubeau_piezometry",)
MAX_RIVERS = 4
LATEST_MAX_AGE_S = 6 * 3600
TREND_THRESHOLD_M = 0.02
MONTH_MIN_YEARS = 5
WELL_MAX_KM = 20.0
NOTE = "Raw readings of the stations, as Hub'Eau publishes them; the official flood warnings are Vigicrues' (/v1/vigilances)."


def _trend(height: list[Reading]) -> tuple[Optional[str], Optional[float], Optional[float]]:
    """Rising or falling by ``TREND_THRESHOLD_M`` or more between the first and the last reading of the window, else steady."""
    if len(height) < 2 or height[-1].t - height[0].t < 3600:
        return None, None, None
    change = height[-1].value - height[0].value
    hours = round((height[-1].t - height[0].t) / 3600, 1)
    trend = "rising" if change >= TREND_THRESHOLD_M else "falling" if change <= -TREND_THRESHOLD_M else "steady"
    return trend, round(change, 3), hours


def _reading(station: RiverStation, readings: StationReadings, lat: float, lon: float, now: float) -> Optional[RiverReading]:
    h, q = readings.height, readings.flow
    newest = max([r.t for r in h[-1:] + q[-1:]], default=None)
    if newest is None or now - newest > LATEST_MAX_AGE_S:
        return None
    trend, change, hours = _trend(h)
    return RiverReading(
        code=station.code,
        name=station.name,
        river=station.river,
        lat=station.lat,
        lon=station.lon,
        distance_km=round(haversine_km(lat, lon, station.lat, station.lon), 1),
        observed_utc=newest,
        height_m=round(h[-1].value, 3) if h else None,
        flow_m3s=round(q[-1].value, 3) if q else None,
        trend=trend,  # type: ignore[arg-type]
        change_m=change,
        change_hours=hours,
    )


def hourly(readings: StationReadings) -> list[RiverPoint]:
    """One point an hour: the reading nearest each full hour (within 20 minutes), oldest first."""

    def by_hour(series: list[Reading]) -> dict[int, float]:
        best: dict[int, tuple[int, float]] = {}
        for r in series:
            hour = (r.t + 1800) // 3600 * 3600
            gap = abs(r.t - hour)
            if gap <= 1200 and (hour not in best or gap < best[hour][0]):
                best[hour] = (gap, r.value)
        return {hour: value for hour, (_, value) in best.items()}

    heights, flows = by_hour(readings.height), by_hour(readings.flow)
    return [
        RiverPoint(t=t, height_m=round(heights[t], 3) if t in heights else None, flow_m3s=round(flows[t], 3) if t in flows else None)
        for t in sorted(set(heights) | set(flows))
    ]


async def _rivers(hydro: HubEauHydrometryCollector, lat: float, lon: float, now: float) -> tuple[list[RiverReading], Optional[MainRiver], bool, list[str]]:
    """The stations and the main one, whether their readings are old ones, and what of the main one could not be read."""
    stations = await hydro.stations(lat, lon)
    if not stations:
        return [], None, False, []
    by_code = {s.code: s for s in stations}
    fetched = await hydro.fetch_ex("latest:" + ",".join(sorted(by_code)), kind="latest", codes=sorted(by_code))
    readings = [
        reading
        for code, station in by_code.items()
        if (reading := _reading(station, fetched.value.get(code) or StationReadings([], []), lat, lon, now)) is not None
    ]
    readings.sort(key=lambda r: r.distance_km)
    main_reading = next((r for r in readings if r.flow_m3s is not None), None)
    main: Optional[MainRiver] = None
    unread: list[str] = []
    if main_reading is not None:
        month = datetime.fromtimestamp(now, tz=UTC).month
        series, monthly = await asyncio.gather(hydro.series(main_reading.code), hydro.monthly_flows(main_reading.code), return_exceptions=True)
        if isinstance(series, BaseException):
            unread.append("The last 48 hours of the main station could not be read now.")
        if isinstance(monthly, BaseException):
            unread.append("The mean flow of the month could not be read now.")
        values = monthly.get(month, []) if isinstance(monthly, dict) else []
        main = MainRiver(
            code=main_reading.code,
            series=hourly(series) if isinstance(series, StationReadings) else [],
            month=month,
            month_mean_flow_m3s=round(statistics.median(values), 2) if len(values) >= MONTH_MIN_YEARS else None,
            month_years=len(values) if len(values) >= MONTH_MIN_YEARS else 0,
        )
        readings = [main_reading] + [r for r in readings if r is not main_reading]
    return readings[:MAX_RIVERS], main, fetched.stale, unread


async def _groundwater(piezo: HubEauPiezometryCollector, lat: float, lon: float, now: float) -> Optional[Groundwater]:
    """The nearest well that gives a level; ``None`` when none near has one. Raises ``CollectorUnavailableError`` when the levels of
    one could not be read and no other gives a level: not read is not the same as none."""
    wells = await piezo.wells(lat, lon)
    near: list[tuple[float, Well]] = sorted(
        ((haversine_km(lat, lon, w.lat, w.lon), w) for w in wells), key=lambda pair: pair[0]
    )
    near = [(d, w) for d, w in near if d <= WELL_MAX_KM]
    failed: Optional[CollectorUnavailableError] = None
    for distance, well in near[:3]:  # a well whose levels cannot be read gives way to the next one
        try:
            history = await piezo.history(well.code_bss)
        except CollectorUnavailableError as exc:
            failed = exc
            continue
        try:
            recent = await piezo.recent(well.code_bss)
        except CollectorUnavailableError as exc:
            failed = exc
            recent = []
        daily_t = int(datetime.fromisoformat(history[-1][0]).replace(tzinfo=UTC).timestamp()) if history else None
        if recent and (daily_t is None or recent[-1].t >= daily_t):
            observed, level, depth = recent[-1].t, recent[-1].level_m, recent[-1].depth_m
        elif history and daily_t is not None:
            observed, level, depth = daily_t, history[-1][1], None
        else:
            continue
        rank = season_rank(history, datetime.fromtimestamp(observed, tz=UTC).date(), level)
        out = Groundwater(
            code_bss=well.code_bss,
            name=well.name,
            commune=well.commune,
            aquifer=well.aquifer,
            lat=well.lat,
            lon=well.lon,
            distance_km=round(distance, 1),
            observed_utc=observed,
            level_m=round(level, 2),
            depth_m=round(depth, 2) if depth is not None else None,
        )
        if rank is not None:
            share, values, years, first, last = rank
            out.season_class = (
                "very_low" if share < 0.1 else "low" if share < 0.3 else "normal" if share <= 0.7 else "high" if share <= 0.9 else "very_high"
            )
            out.season_share_below = round(share, 2)
            out.season_low_m = round(values[int(0.1 * (len(values) - 1))], 2)
            out.season_median_m = round(statistics.median(values), 2)
            out.season_high_m = round(values[int(0.9 * (len(values) - 1))], 2)
            out.season_min_m, out.season_max_m = round(values[0], 2), round(values[-1], 2)
            out.season_years, out.first_year, out.last_year = years, first, last
        return out
    if failed is not None:
        raise failed
    return None


async def query_water_levels(hydro: HubEauHydrometryCollector, piezo: HubEauPiezometryCollector, *, lat: float, lon: float) -> WaterLevelsResponse:
    attribution = credit_text(*CREDIT_RIVERS, *CREDIT_WELLS)
    if not covered(lat, lon):
        return WaterLevelsResponse(
            status="outside_coverage",
            lat=lat,
            lon=lon,
            note="Hub'Eau covers metropolitan France and the overseas departments.",
            attribution=attribution,
        )
    now = clock.wall()
    rivers_part, wells_part = await asyncio.gather(_rivers(hydro, lat, lon, now), _groundwater(piezo, lat, lon, now), return_exceptions=True)
    notes = [NOTE]
    rivers: list[RiverReading] = []
    main: Optional[MainRiver] = None
    stale = False
    if isinstance(rivers_part, BaseException):
        notes.append("The rivers could not be read now.")
    else:
        rivers, main, stale, unread = rivers_part
        notes.extend(unread)
    groundwater = None if isinstance(wells_part, BaseException) else wells_part
    if isinstance(wells_part, BaseException):
        notes.append("The groundwater could not be read now.")
    if isinstance(rivers_part, BaseException) and isinstance(wells_part, BaseException):
        return WaterLevelsResponse(status="unavailable", lat=lat, lon=lon, note=" ".join(notes), attribution=attribution)
    derived = []
    if any(r.trend is not None for r in rivers):
        derived.append("rivers.trend")
    if main is not None and main.month_mean_flow_m3s is not None:
        derived.append("main.month_mean_flow_m3s")
    if groundwater is not None and groundwater.season_class is not None:
        derived.append("groundwater.season_class")
    return WaterLevelsResponse(
        status="available",
        lat=lat,
        lon=lon,
        rivers=rivers,
        main=main,
        groundwater=groundwater,
        derived=derived,
        stale=stale,
        note=" ".join(notes),
        attribution=attribution,
    )
