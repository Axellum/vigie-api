"""How far the temperature of the next three days in France may be from what is told: a range the measure falls in about eight times out of ten
(ADR 0135). Off by default.

It is worked out from how far apart three models are: Météo-France's, ECMWF's and ICON-EU. Around their mean, each bound is a straight line of
their standard deviation, learned on the autumn of 2026 (``LINES``); then the range is widened, where it has to be, to hold the temperature that is
served. The lowest and the highest of a day have lines of their own: they are not the range of an hour.

**Nothing that was served changes**: this only adds ``temperature_range`` to the full answer. **A day in full, or not at all**: an hour that one of
the three lacks, an unknown height, a day out of the season, and the days stop there. Nothing at an altitude asked by the caller, nor out of France.

The models are read with those of the mean of several models (``TemperatureMeanReader``, ADR 0129): one request for the two.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import numpy as np

from app.models.schemas import DailyForecast, HourlyWeatherPoint, TemperatureRange, TemperatureRangeDay, TempHourly
from app.services.temperature_mean_served import COOLING_C_PER_M, TemperaturesOfModels

ENV_FLAG = "VIGIE_TEMPERATURE_RANGE"
#: With Météo-France's, read at the gateway with the rest of the weather.
WORLD = ("ecmwf_ifs", "dwd_icon_eu")
DAYS = (1, 2, 3)  # after today, local
#: Those the lines were learned and tried in, and the winter that is to judge them. No spring and no summer was looked at.
MONTHS = frozenset({10, 11, 12, 1, 2, 3})
SHARE_PCT = 80
MOUNTAIN_M = 800.0
#: (what, days after today, in the mountains) -> the least spread, then the slope and the start of the lower bound, then those of the upper one (°C).
LINES: Mapping[tuple[str, int, bool], tuple[float, float, float, float, float]] = {
    ("hour", 1, False): (0.149, -1.139, -1.167, 0.495, 1.471),
    ("hour", 1, True): (0.180, -1.435, -1.124, 0.709, 1.558),
    ("hour", 2, False): (0.164, -0.909, -1.600, 0.468, 1.584),
    ("hour", 2, True): (0.189, -0.753, -1.930, 1.025, 1.410),
    ("hour", 3, False): (0.180, -0.706, -1.926, 0.495, 1.595),
    ("hour", 3, True): (0.207, -0.430, -2.385, 1.026, 1.394),
    ("lowest", 1, False): (0.174, -0.789, -2.237, 0.482, 1.055),
    ("lowest", 1, True): (0.215, -1.004, -2.039, 0.878, 0.997),
    ("lowest", 2, False): (0.161, -0.933, -2.625, 0.435, 1.076),
    ("lowest", 2, True): (0.213, -0.407, -2.854, 1.135, 0.985),
    ("lowest", 3, False): (0.184, -0.648, -3.112, 0.457, 1.012),
    ("lowest", 3, True): (0.235, 0.042, -3.597, 1.228, 0.823),
    ("highest", 1, False): (0.130, -0.796, -0.486, 0.276, 2.139),
    ("highest", 1, True): (0.155, -0.760, -0.725, -0.063, 2.626),
    ("highest", 2, False): (0.149, -0.494, -0.646, 0.641, 2.052),
    ("highest", 2, True): (0.162, -0.512, -1.123, -0.099, 2.742),
    ("highest", 3, False): (0.173, -0.664, -0.640, 0.587, 2.191),
    ("highest", 3, True): (0.188, -0.570, -1.137, 0.211, 2.649),
}
_H = 3600


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


def days_of(now_s: float, utc_offset_s: float) -> dict[str, range]:
    """The days from tomorrow on by their local date, each with the start of its 24 hours (UTC epoch), up to the first one out of the season."""
    today = datetime.fromtimestamp(now_s + utc_offset_s, tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    out: dict[str, range] = {}
    for n in DAYS:
        day = today + timedelta(days=n)
        if day.month not in MONTHS:
            break
        start = int(day.timestamp()) - int(utc_offset_s)
        out[day.date().isoformat()] = range(start, start + 24 * _H, _H)
    return out


def bounds(what: str, day: int, mountain: bool, told: np.ndarray, served: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The lower and the upper bound of what the three models of ``told`` (first axis) say, wide enough to hold ``served``; to the tenth."""
    least, low_slope, low_start, high_slope, high_start = LINES[what, day, mountain]
    centre, spread = told.mean(axis=0), np.maximum(told.std(axis=0), least)
    low = np.minimum(centre + low_slope * spread + low_start, served)
    high = np.maximum(centre + high_slope * spread + high_start, served)
    return np.round(low, 1) + 0.0, np.round(high, 1) + 0.0  # never -0.0


@dataclass(frozen=True)
class ModelsHere:
    """What the three models say of a place: Météo-France's by hour at ``elevation_m``, the others as they were read for the cell."""

    french: Sequence[Any]
    others: TemperaturesOfModels
    elevation_m: float

    def told(self, days: Sequence[range]) -> list[np.ndarray]:
        """The three models over the 24 hours of each day at the height of the place, up to the first day that one of them lacks an hour of."""
        french = {p.time_utc: p.temp_c for p in self.french if isinstance(p, HourlyWeatherPoint) and p.temp_c is not None}
        higher = COOLING_C_PER_M * (self.elevation_m - self.others.elevation_m)
        out = []
        for hours in days:
            others = [self.others.of(model, hours) for model in WORLD]
            known = [model for model in others if model is not None]
            if len(known) < len(others) or any(t not in french for t in hours):
                break
            out.append(np.array([[french[t] for t in hours], *([c - higher for c in model] for model in known)]))
        return out


def range_of(
    here: Optional[ModelsHere], curve: Optional[TempHourly], daily: Sequence[Any], utc_offset_s: Optional[float], now_s: float
) -> Optional[TemperatureRange]:
    """The range around ``curve`` and the lowest and highest of ``daily``, which are what is served; ``None`` when not even tomorrow is known."""
    if here is None or curve is None or utc_offset_s is None:
        return None
    served = {curve.start_utc + _H * i: c for i, c in enumerate(curve.temp_c) if c is not None}
    by_date = {day.date: day for day in daily if isinstance(day, DailyForecast)}
    mountain = here.elevation_m >= MOUNTAIN_M
    days = days_of(now_s, utc_offset_s)
    low_c: list[float] = []
    high_c: list[float] = []
    out: list[TemperatureRangeDay] = []
    for n, (date, hours), told in zip(DAYS, days.items(), here.told(list(days.values())), strict=False):
        day = by_date.get(date)
        if day is None or day.tmin is None or day.tmax is None or any(t not in served for t in hours):
            break
        low, high = bounds("hour", n, mountain, told, np.array([served[t] for t in hours]))
        lowest = bounds("lowest", n, mountain, told.min(axis=1), np.array(day.tmin))
        highest = bounds("highest", n, mountain, told.max(axis=1), np.array(day.tmax))
        low_c += low.tolist()
        high_c += high.tolist()
        out.append(
            TemperatureRangeDay(
                date=date, tmin_low=float(lowest[0]), tmin_high=float(lowest[1]), tmax_low=float(highest[0]), tmax_high=float(highest[1])
            )
        )
    if not out:
        return None
    return TemperatureRange(share_pct=SHARE_PCT, start_utc=next(iter(days.values())).start, low_c=low_c, high_c=high_c, days=out)
