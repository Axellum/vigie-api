"""The lowest temperature of each night and the highest of each day, with their hour (ADR 0142).

``tmin`` and ``tmax`` of a day are those of its 24 hours, midnight to midnight: a night that is coldest at 23:00 then again at 7:00
gives its cold to two days, and a curve that writes both writes the same night twice. Here a night has one low and a day one high.
They are worked out from the hours served in the same answer (``temp_hourly``), so that both always agree.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Optional

import numpy as np

from app.models.schemas import DailyForecast, TempHourly, TimedTemperature
from app.services.terrain_horizon import solar_position_utc

# The air is often coldest just after the sunrise: an hour of day still belongs to the night.
AFTER_SUNRISE_S = 3600
SUN_DOWN_DEG = -0.833  # its upper edge on the horizon, refraction included
# A day without a sunrise then a sunset (the polar day and night, a sunset after midnight), or with less than four hours of daylight (its
# high would be that of one hour, or of none): the hours of the icon of the day (ADR 0127).
DAY_START_H, DAY_END_H = 8, 20
_H = 3600
SHORTEST_DAY_S = 4 * _H
_STEP_MIN = 10  # the height of the Sun is close to a straight line over it: its crossing of the horizon is right to a few seconds
_DAY_MIN = 1440


def _sun_height_deg(lat: float, lon: float, minutes: np.ndarray) -> np.ndarray:
    """The height of the Sun at each of ``minutes`` (counted from the Unix epoch)."""
    heights = np.empty(len(minutes))
    for utc_day in np.unique(minutes // _DAY_MIN):
        here = minutes // _DAY_MIN == utc_day
        day_of_year = datetime.fromtimestamp(int(utc_day) * 86400, tz=timezone.utc).timetuple().tm_yday
        heights[here] = solar_position_utc(lat, lon, day_of_year, minutes[here] % _DAY_MIN)[0]
    return heights


@lru_cache(maxsize=4096)  # 14 days a place, the same at each refresh
def sunrise_and_sunset(lat: float, lon: float, midnight_utc: int) -> tuple[int, int]:
    """The sunrise and the sunset of the local day that starts at ``midnight_utc``, to the minute."""
    minutes = midnight_utc // 60 + np.arange(0, _DAY_MIN + 1, _STEP_MIN)
    above = _sun_height_deg(lat, lon, minutes) - SUN_DOWN_DEG
    rises = np.flatnonzero((above[:-1] <= 0) & (above[1:] > 0))
    sets = np.flatnonzero((above[:-1] > 0) & (above[1:] <= 0))
    if len(rises) == 1 and len(sets) == 1 and rises[0] < sets[0]:
        rise, down = (60 * round(float(minutes[i] + _STEP_MIN * above[i] / (above[i] - above[i + 1]))) for i in (rises[0], sets[0]))
        if down - rise >= SHORTEST_DAY_S:
            return rise, down
    return midnight_utc + DAY_START_H * _H, midnight_utc + DAY_END_H * _H


def _extreme(curve: TempHourly, start: int, end: int, highest: bool) -> Optional[TimedTemperature]:
    """The first hour of the lowest (highest) temperature from ``start`` to ``end``, both included, among the hours still to come.
    ``None`` when none is left, when one of them is unknown or when the series stops before ``end``."""
    first = max(start, curve.start_utc)
    first += (curve.start_utc - first) % _H  # the next hour of the series
    hours = range(first, end + 1, _H)
    if not hours:
        return None
    steps = curve.temp_c[(hours[0] - curve.start_utc) // _H : (hours[-1] - curve.start_utc) // _H + 1]
    known = [c for c in steps if c is not None]
    if len(known) < len(hours):
        return None
    extreme = max(known) if highest else min(known)
    return TimedTemperature(temp_c=extreme, time_utc=hours[known.index(extreme)], whole=start >= curve.start_utc)


def with_day_extremes(days: Sequence[Any], lat: float, lon: float, offset_s: Optional[int], curve: Optional[TempHourly]) -> list[Any]:
    """``days`` with ``night_low``, the lowest of the night that ends in the morning of the day (from the sunset of the day before to one
    hour after the sunrise), and ``day_high``, the highest from the sunrise to the sunset."""
    if offset_s is None or curve is None or curve.interval_minutes != 60:
        return list(days)
    out = []
    suns: dict[int, tuple[int, int]] = {}  # by local midnight: the sunset of a day serves the night of the next
    for day in days:
        if isinstance(day, DailyForecast):
            midnight = int(datetime.fromisoformat(day.date).replace(tzinfo=timezone.utc).timestamp()) - offset_s
            for start in (midnight - 86400, midnight):
                if start not in suns:
                    suns[start] = sunrise_and_sunset(lat, lon, start)
            sunset_before, (sunrise, sunset) = suns[midnight - 86400][1], suns[midnight]
            day = day.model_copy(
                update={
                    "night_low": _extreme(curve, sunset_before, sunrise + AFTER_SUNRISE_S, highest=False),
                    "day_high": _extreme(curve, sunrise, sunset, highest=True),
                }
            )
        out.append(day)
    return out
