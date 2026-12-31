"""The wind of each local day, worked out from its hours: the direction it blows from the most and its strongest gust.

``wind_deg`` and ``gust_max`` of a day of ``daily`` (``/v1/point``) are Vigie's own summary of hours the weather source gave: no
variable and no request more. The direction is the vector mean of the hourly directions weighted by the hourly wind speed, which is
how Open-Meteo's "dominant wind direction" of a day is defined (https://open-meteo.com/en/docs, ``wind_direction_10m_dominant``).
The gust is the highest hourly gust of the day.

A day with fewer than ``MIN_HOURS`` hours known (of 24) has no summary: the hours missing could hold the strongest gust or turn the
direction (the last day of the hours, cut mid-day). Today is not special: the hourly part of the forecast starts 24 hours in the past,
so today has its early hours and is summarised like any other day; when a source has fewer of them (the Météo-France models of a
place whose past hours are missing) it is ``None`` as well.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.collectors.gust_floor import gust_over_wind
from app.models.schemas import DailyForecast, HourlyWeatherPoint

MIN_HOURS = 18

# A day: its dominant wind direction (degrees, 0-359) and its strongest gust (km/h); each ``None`` when not worked out.
DayWind = tuple[Optional[int], Optional[float]]
# An hour: the wind speed (km/h), the gust (km/h) and the direction the wind comes from (degrees); each ``None`` when unknown.
WindHour = tuple[Optional[float], Optional[float], Optional[float]]


def summarise_day(hours: Iterable[WindHour]) -> DayWind:
    """The dominant direction and the strongest gust of the hours of one day, each ``None`` with fewer than ``MIN_HOURS`` hours
    known for it (a speed and a direction for the direction, a gust for the gust) or, for the direction, when the winds cancel out
    (no wind at all, or opposite winds of the same force: there is no dominant direction)."""
    east = north = 0.0
    directions = 0
    gusts: list[float] = []
    for speed, gust, deg in hours:
        if speed is not None and deg is not None and math.isfinite(speed) and math.isfinite(deg) and speed >= 0:
            east += speed * math.sin(math.radians(deg))
            north += speed * math.cos(math.radians(deg))
            directions += 1
        if gust is not None and math.isfinite(gust) and gust >= 0:
            gusts.append(gust)
    wind_deg: Optional[int] = None
    if directions >= MIN_HOURS and math.hypot(east, north) > 1e-6:
        wind_deg = int(round(math.degrees(math.atan2(east, north)))) % 360
    gust_max = round(max(gusts), 1) if len(gusts) >= MIN_HOURS else None
    return wind_deg, gust_max


def summarise_days(rows: Iterable[tuple[str, Optional[float], Optional[float], Optional[float]]]) -> list[tuple[str, Optional[int], Optional[float]]]:
    """``rows`` are ``(local date, speed, gust, direction)``, one per hour: one ``(date, wind_deg, gust_max)`` per date that has a
    summary. A plain list of tuples, as the other hourly series kept in the cache (``rain_hours``...)."""
    by_date: dict[str, list[WindHour]] = {}
    for date, speed, gust, deg in rows:
        by_date.setdefault(date, []).append((speed, gust, deg))
    out: list[tuple[str, Optional[int], Optional[float]]] = []
    for date in sorted(by_date):
        wind_deg, gust_max = summarise_day(by_date[date])
        if wind_deg is not None or gust_max is not None:
            out.append((date, wind_deg, gust_max))
    return out


def winds_of_points(points: Iterable[object], utc_offset_s: Optional[int]) -> list[tuple[str, Optional[int], Optional[float]]]:
    """The days summarised from hours (``HourlyWeatherPoint``, each the hour that starts at its ``time_utc``), cut into days at the
    place's UTC offset. Without an offset the days are not the place's: nothing."""
    if utc_offset_s is None:
        return []
    shift = timedelta(seconds=utc_offset_s)
    return summarise_days(
        (
            (datetime.fromtimestamp(p.time_utc, tz=timezone.utc) + shift).date().isoformat(),
            p.wind_kmh,
            p.wind_gust_kmh,
            p.wind_deg,
        )
        for p in points
        if isinstance(p, HourlyWeatherPoint)
    )


def with_day_winds(days: Sequence[DailyForecast], *sources: Iterable[Sequence[object]]) -> list[DailyForecast]:
    """``days`` with ``wind_deg`` and ``gust_max`` set from ``sources``, each a list of ``(date, wind_deg, gust_max)``: for a day,
    the first source that has it (the two values of one source together, never one of each); a day no source has stays as it was
    (``None``), and a value a day already has is kept. The gust set is never below the ``wind_max`` of the day, which counts all its
    hours when the gust may lack some."""
    tables: list[Mapping[str, Sequence[object]]] = [{str(row[0]): row for row in source if len(row) >= 3} for source in sources]
    out: list[DailyForecast] = []
    for day in days:
        row = next((table[day.date] for table in tables if day.date in table), None)
        if row is None or (day.wind_deg is not None and day.gust_max is not None):
            out.append(day)
            continue
        deg, gust = row[1], row[2]
        update = {
            "wind_deg": day.wind_deg if day.wind_deg is not None else (int(deg) if isinstance(deg, (int, float)) else None),
            "gust_max": day.gust_max if day.gust_max is not None else gust_over_wind(float(gust) if isinstance(gust, (int, float)) else None, day.wind_max),
        }
        out.append(day.model_copy(update=update))
    return out


def dates_with_winds(*sources: Iterable[Sequence[object]]) -> set[str]:
    """The dates any of ``sources`` summarises."""
    return {str(row[0]) for source in sources for row in source if len(row) >= 3}
