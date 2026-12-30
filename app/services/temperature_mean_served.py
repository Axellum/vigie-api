"""The temperature of the day after tomorrow and of the day after it in France, from October to April, as the mean of four models (ADR 0129). Off by default.

The calculation, the least number of models and their names are those of the mean in shadow (``app/services/temperature_mean.py``, ADR 0124). Here are
the read of the models for a place, and the way into what is served:

- the hours of the two days are the mean, in every answer, compact or not; the lowest and the highest of the day are those of its hours;
- the passage takes ``SEAM_FADE_HOURS`` hours on each side: the first hours of the first day come from Météo-France's models, the first hours after
  the second day go back to the forecast served there, and the lowest and the highest of that later day follow them. Both seams are listed in ``seams_utc`` of ``temp_hourly``;
- the felt temperature moves by as much as the temperature; the dew point stays, and is never above the temperature.

**Both days in full, or nothing changes**: a height that is unknown, an hour that Météo-France's models lack, an instance that does not answer, a day out
of the season, and what was served until then is served. **One or two of the three other models may be missing** (an hour is enough): the mean goes on with
the rest and with a stand-in, where the trial did better than what is served (``models_told``, ADR 0147).

**The fourth and the fifth day** follow when ``VIGIE_TEMPERATURE_MEAN_LATER`` is on too (ADR 0146): the mean of ECMWF's two models, IFS and AIFS, with a
guard, since a mean is warmer than a cold night that one model sees: **a frost of the forecast served is never told warmer**, nor an afternoon at 25 °C or more cooler (``extremes_kept``). They need the
two days before them, and are told in full or not at all; without them the two days are as above.

**The sixth to the eighth day** go on in the same way when ``VIGIE_TEMPERATURE_MEAN_WEEK`` is on too (ADR 0149): the same two models, the same guard, no
seam before them. They are told in full with the two days before, or not at all; the fourth and the fifth are then as without them. Two things differ:
- **their lowest and highest are the mean of those that each model says of the day** (``extremes_of_models``), not those of the curve: so
  far ahead IFS gives one hour of six, and its curve misses its own warmest hour, by up to 3 °C. They are never within those of the curve;
- **the ninth day is as without them**: the passage back to what is served takes the last hours of the eighth.

What does not change: today, tomorrow (the trial misses more mild afternoons there), the days after but for that passage, everything but the temperature, places out of
France, an altitude asked by the caller.
"""

from __future__ import annotations

import os
from array import array
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import numpy as np

from app import clock
from app.attribution import credit_text, merge_credits
from app.collectors.grid import coord_str
from app.collectors.rain_chance import CellReader
from app.collectors.weather import SEAM_FADE_HOURS, OpenMeteoCollector, temp_hourly_of
from app.models.schemas import DailyForecast, HourlyWeatherPoint
from app.services import temperature_mean as tm
from app.services.means_told import FULL, SHORT, means_told
from app.services.means_told import SERVED as NOT_TOLD

ENV_FLAG = "VIGIE_TEMPERATURE_MEAN"
#: Those of the trial, without Météo-France's, which are read at the gateway with the rest of the weather.
WORLD = ("ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu")
FIRST_DAY, LAST_DAY = 2, 3  # days after today, local
ENV_FLAG_LATER = "VIGIE_TEMPERATURE_MEAN_LATER"
IFS, GFS, ICON = WORLD
#: ECMWF's other model: one of the two of the later days, and what stands in for IFS or ICON-EU when one of them is missing.
AIFS = "ecmwf_aifs025_single"
LATER = (IFS, AIFS)
#: What the instance serves on these days when nothing is worked out, read with the others: a compact answer has none of its hours.
SERVED = "best_match"
LAST_LATER_DAY = 5
ENV_FLAG_WEEK = "VIGIE_TEMPERATURE_MEAN_WEEK"
LAST_WEEK_DAY = 8
#: Above it (degrees C) the guard of the frost no longer counts; at 0 and under it counts in full.
NO_FROST_C = 1.0
#: The same for the warmth out of season: from the first (degrees C) the guard counts, from the second in full.
WARM_C = (24.0, 25.0)
MONTHS = frozenset({10, 11, 12, 1, 2, 3, 4})
#: Today, the days up to the last one, and one more for an answer read before midnight.
FORECAST_DAYS = LAST_DAY + 2
#: What Open-Meteo itself takes to bring a model from its ground to the height of a place.
COOLING_C_PER_M = 0.0065
#: No air near the ground was ever measured beyond: a larger number is not a temperature.
WARMEST_C = 70.0
SUMMER_TIME_S = 7200  # that of France at both ends of the season
_H = 3600


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


def later_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get(ENV_FLAG_LATER, "0").strip().lower() in {"1", "true", "yes", "on"}


def week_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Only after the fourth and the fifth day, that come before."""
    return later_enabled(env) and (os.environ if env is None else env).get(ENV_FLAG_WEEK, "0").strip().lower() in {"1", "true", "yes", "on"}


def days_of(now_s: float, utc_offset_s: float, first: int = FIRST_DAY, last: int = LAST_DAY) -> dict[str, range]:
    """The days ``first`` to ``last`` (the two days) by their local date, each with the start of its 24 hours (UTC epoch); empty when one of them is
    out of the season."""
    today = datetime.fromtimestamp(now_s + utc_offset_s, tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [today + timedelta(days=n) for n in range(first, last + 1)]
    if any(day.month not in MONTHS for day in days):
        return {}
    starts = [int(day.timestamp()) - int(utc_offset_s) for day in days]
    return {day.date().isoformat(): range(start, start + 24 * _H, _H) for day, start in zip(days, starts, strict=True)}


@dataclass(frozen=True)
class TemperaturesOfModels:
    """The temperature of a cell at each hour, for each model that was asked, at the height ``elevation_m``; ``nan`` where a model has none."""

    read_at: float  # monotonic
    first_hour: int
    elevation_m: float
    temperature: Mapping[str, Sequence[float]]
    week: bool = False  # the sixth to the eighth day were asked too
    #: The lowest and the highest that a model says of a local day, asked with the week; ``nan`` where it says none.
    of_the_day: Mapping[tuple[str, str], tuple[float, float]] = field(default_factory=dict)

    def of(self, model: str, hours: range) -> Optional[list[float]]:
        """The temperature at every hour of ``hours`` (UTC), or ``None`` when one is unknown."""
        start, rest = divmod(hours.start - self.first_hour, _H)
        series = self.temperature.get(model, ())
        if rest or start < 0 or start + len(hours) > len(series):
            return None
        values = list(series[start : start + len(hours)])
        return None if any(value != value for value in values) else values


def models_asked(later: bool) -> tuple[str, ...]:
    return (*WORLD, AIFS, SERVED) if later else (*WORLD, AIFS)


def names_told(later: bool, week: bool, now_s: float, utc_offset_s: float) -> tuple[str, ...]:
    """What ``means_told`` calls the parts of the temperature that are switched on and whose days are in the season."""
    parts = (("temperature_later", later, LAST_LATER_DAY), ("temperature_week", week, LAST_WEEK_DAY))
    return ("temperature", *(name for name, on, last in parts if on and days_of(now_s, utc_offset_s, LAST_DAY + 1, last)))


def temperature_mean_params(lat: float, lon: float, later: bool = False, week: bool = False) -> dict[str, str]:
    """No altitude: the answer says the height of the cell, and ``with_mean_temperature`` brings it to that of the place."""
    days = {"daily": "temperature_2m_max,temperature_2m_min"} if week else {}
    return {
        **days,
        "latitude": coord_str(lat),
        "longitude": coord_str(lon),
        "timezone": "auto",
        "models": ",".join(models_asked(later)),
        "hourly": "temperature_2m",
        "forecast_days": str(LAST_WEEK_DAY + 2 if week else LAST_LATER_DAY + 2 if later else FORECAST_DAYS),
    }


def _number(value: Any, limit: float) -> float:
    known = isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= limit
    return float(value) if known else float("nan")


def parse_temperature_mean(payload: Any, read_at: float, later: bool = False, week: bool = False) -> TemperaturesOfModels:
    """An answer of ``temperature_mean_params``. Raises ``ValueError`` when it has no height, no temperature at all or hours that do not follow
    each other."""
    hourly = payload.get("hourly") if isinstance(payload, dict) else None
    offset = payload.get("utc_offset_seconds") if isinstance(payload, dict) else None
    times = hourly.get("time") if isinstance(hourly, dict) else None
    if not isinstance(hourly, dict) or not isinstance(offset, (int, float)) or not isinstance(times, list) or not times:
        raise ValueError("no answer of Open-Meteo")
    elevation = _number(payload.get("elevation"), 9000.0)
    if elevation != elevation:
        raise ValueError("no height")
    hours = [int(datetime.fromisoformat(str(time)).replace(tzinfo=timezone.utc).timestamp()) - int(offset) for time in times]
    if any(later - sooner != _H for sooner, later in zip(hours, hours[1:], strict=False)):
        raise ValueError("hours that do not follow each other")

    def series(model: str) -> array[float]:
        values = hourly.get(f"temperature_2m_{model}")
        if not isinstance(values, list) or len(values) != len(times):
            values = [None] * len(times)
        return array("f", (_number(value, WARMEST_C) for value in values))

    temperature = {model: series(model) for model in models_asked(later)}
    if all(value != value for values in temperature.values() for value in values):
        raise ValueError("no temperature of any model")
    of_the_day = days_said(payload.get("daily")) if week else {}
    return TemperaturesOfModels(
        read_at=read_at, first_hour=hours[0], elevation_m=elevation, temperature=temperature, week=week, of_the_day=of_the_day
    )


def days_said(daily: Any) -> dict[tuple[str, str], tuple[float, float]]:
    """The lowest and the highest of each day by model and local date. What is missing or makes no sense is left out: the hours tell the day then."""
    dates = daily.get("time") if isinstance(daily, dict) else None
    if not isinstance(daily, dict) or not isinstance(dates, list):
        return {}
    said = {}
    for model in (*LATER, GFS):
        lows, highs = (daily.get(f"temperature_2m_{which}_{model}") for which in ("min", "max"))
        if isinstance(lows, list) and isinstance(highs, list) and len(lows) == len(highs) == len(dates):
            for date, low, high in zip(dates, lows, highs, strict=True):
                extremes = _number(low, WARMEST_C), _number(high, WARMEST_C)
                if extremes[0] <= extremes[1]:  # False with a ``nan``
                    said[model, str(date)] = extremes
    return said


class TemperatureMeanReader(CellReader[TemperaturesOfModels]):
    """The temperature of the models of the mean by cell of the forecast grid, on our own instance only."""

    WHAT = "the temperature of several models"
    AT_ONCE = 1  # with the two of the chance of rain and the one of its mean, two of the six places of the instance stay for the weather (one with the wind of ADR 0133)

    def __init__(self, collector: OpenMeteoCollector) -> None:
        super().__init__(collector)
        self.later, self.week = later_enabled(), week_enabled()

    def params(self, lat: float, lon: float) -> dict[str, str]:
        return temperature_mean_params(lat, lon, self.later, self.week)

    def parse(self, payload: Any) -> TemperaturesOfModels:
        return parse_temperature_mean(payload, clock.monotonic(), self.later, self.week)


def models_told(known: Collection[str]) -> tuple[str, ...]:
    """The models of the mean of the two days beside Météo-France's, from those that have all of their hours; empty when what is left did not do
    better than what is served (ADR 0147). AIFS takes the place of IFS and of ICON-EU."""
    left = tuple(model for model in WORLD if model in known)
    if AIFS in known and not {IFS, ICON} <= set(left):
        left = (*left, AIFS)
    return () if len(left) < 2 or left == (IFS, GFS) else left


def mean_of_days(
    forecast: TemperaturesOfModels, french: Mapping[int, float], elevation_m: float, hours: range
) -> Optional[list[float]]:
    """The mean at every hour of ``hours`` at the height ``elevation_m``, that of ``french`` (Météo-France's, by hour); ``None`` when that
    one lacks one of them, or too many of the others do."""
    known = {model: series for model in (*WORLD, AIFS) if (series := forecast.of(model, hours)) is not None}
    models = models_told(known)
    if not models or any(t not in french for t in hours):
        return None
    higher = COOLING_C_PER_M * (elevation_m - forecast.elevation_m)
    own = [french[t] for t in hours]
    told = np.array([own, *([c - higher for c in known[model]] for model in models)])
    if models == WORLD:
        mean, _ = tm.mean_of(told[:, None, :], np.ones(len(told)))
        return None if np.isnan(mean).any() else [float(c) for c in mean[0]]
    short = [float(c) for c in told.mean(axis=0)]
    # Without IFS the mean is too warm in the cold nights: more frosts were missed.
    return short if IFS in models else [frost_kept(served, c) for served, c in zip(own, short, strict=True)]


def frost_kept(served: float, told: float) -> float:
    """``told``, but never above ``served`` when that one is at 0 °C or under, and less and less so up to ``NO_FROST_C``."""
    frost = min(1.0, max(0.0, 1.0 - served / NO_FROST_C))
    return min(served, told) * frost + told * (1.0 - frost)


def warmth_kept(served: float, told: float) -> float:
    """``told``, but never under ``served`` when that one is at 25 °C or more, and less and less so down to 24."""
    warm = min(1.0, max(0.0, (served - WARM_C[0]) / (WARM_C[1] - WARM_C[0])))
    return max(served, told) * warm + told * (1.0 - warm)


def beside_aifs(forecast: TemperaturesOfModels, hours: range) -> str:
    """The other of the two models: IFS, or GFS when IFS lacks one of ``hours`` (ADR 0147)."""
    return GFS if forecast.of(IFS, hours) is None else IFS


def extremes_of_models(
    forecast: TemperaturesOfModels, elevation_m: float, days: Mapping[str, range], told: Mapping[int, float]
) -> dict[str, tuple[float, float]]:
    """The lowest and the highest of each of ``days``: the mean of those of the two models of ``told``, the temperature of the hours that they
    gave, and never within these hours."""
    ranges = list(days.values())
    higher = COOLING_C_PER_M * (elevation_m - forecast.elevation_m)
    models = AIFS, beside_aifs(forecast, range(min(told) - _H, max(told) + _H, _H))
    out = {}
    for date, hours in zip(days, ranges, strict=True):
        lows, highs = [], []
        for model in models:
            of_hours = forecast.of(model, hours) or []
            said = forecast.of_the_day.get((model, date), ())
            lows.append(min((*of_hours, *said)))
            highs.append(max((*of_hours, *said)))
        shown = [told[t] for t in hours]
        out[date] = (min(round(sum(lows) / 2 - higher, 1) + 0.0, *shown), max(round(sum(highs) / 2 - higher, 1) + 0.0, *shown))
    return out


def later_days(
    forecast: TemperaturesOfModels,
    elevation_m: float,
    days: Mapping[str, range],
    at_the_seam: float,
    back_to: Optional[Mapping[int, float]] = None,
) -> dict[int, float]:
    """The temperature of every hour of ``days`` (that follow each other) at the height ``elevation_m``, from ``at_the_seam``, what is told at the
    hour before them; empty when AIFS or what is served lacks an hour. With ``back_to``, the hours of the answer itself, the last ones go to it: it
    is what follows them, and can be of another run than what is served here, read with the models."""
    if not days:
        return {}
    ranges = list(days.values())
    hours = range(ranges[0].start - _H, ranges[-1].stop, _H)
    served, aifs = forecast.of(SERVED, hours), forecast.of(AIFS, hours)
    other = forecast.of(beside_aifs(forecast, hours), hours)
    if served is None or aifs is None or other is None:
        return {}
    higher = COOLING_C_PER_M * (elevation_m - forecast.elevation_m)
    mean = [(a + b) / 2 - higher for a, b in zip(other, aifs, strict=True)]
    step = at_the_seam - mean[0]
    # What is served is not brought to the height of the place: a frost and a warm hour are kept as they were told, and as they are at that height.
    # The last hours lose that height too: what follows them is served without it.
    height = [higher] * len(mean)
    faded = [c + step * max(0, SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS for k, c in enumerate(mean)]
    if back_to is not None:
        end = hours[-(SEAM_FADE_HOURS - 1) :]
        if all(t in back_to for t in end):
            served[-len(end) :] = [back_to[t] for t in end]
        for left in range(1, SEAM_FADE_HOURS):  # hours to the first one served
            faded[-left] += (served[-left] - faded[-left]) * (SEAM_FADE_HOURS - left) / SEAM_FADE_HOURS
            height[-left] = higher * left / SEAM_FADE_HOURS
    return {
        t: round(warmth_kept(served[k] + max(0.0, -height[k]), frost_kept(served[k] - max(0.0, height[k]), faded[k])), 1) + 0.0
        for k, t in enumerate(hours)
        if k > 0
    }


def days_further(
    forecast: TemperaturesOfModels, elevation_m: float, now_s: float, utc_offset_s: float, at_the_seam: float, back_to: Mapping[int, float]
) -> tuple[dict[int, float], dict[str, range]]:
    """The temperature of every hour from the fourth day, to the eighth when it was asked and can be told, else to the fifth, with these days.

    The two days of ADR 0146 are the same with the three after as without: never GFS on them for an hour that IFS lacks after them."""

    def with_ifs(days: Mapping[str, range]) -> bool:
        ranges = list(days.values())
        return forecast.of(IFS, range(ranges[0].start - _H, ranges[-1].stop, _H)) is not None

    two = days_of(now_s, utc_offset_s, LAST_DAY + 1, LAST_LATER_DAY)
    week = days_of(now_s, utc_offset_s, LAST_DAY + 1, LAST_WEEK_DAY) if forecast.week else {}
    if week and with_ifs(week) == with_ifs(two) and (told := later_days(forecast, elevation_m, week, at_the_seam, back_to)):
        return told, week
    return later_days(forecast, elevation_m, two, at_the_seam), two


def with_mean_temperature(
    bundle: dict[str, Any],
    forecast: Optional[TemperaturesOfModels],
    french_hours: Sequence[Any],
    elevation_m: Optional[float],
    now_s: float,
) -> dict[str, Any]:
    """``bundle`` (a point of France, every part of its hours set) with the temperature of the two days told by the mean, on the days, the
    hours and the steps of three hours alike; the bundle itself when there is nothing to change.

    ``french_hours``: the hours of Météo-France's models as the gateway gave them, those after ``hourly_all`` included, for the height
    ``elevation_m``. In ``bundle`` another forecast may already have taken their place (``with_later_temperatures``)."""
    offset = bundle.get("utc_offset_s")
    if forecast is None or offset is None or elevation_m is None:
        if forecast is not None:
            for name in names_told(SERVED in forecast.temperature, forecast.week, now_s, SUMMER_TIME_S if offset is None else offset):
                means_told.note(name, NOT_TOLD)
        return bundle
    days = days_of(now_s, offset)
    if not days:
        return bundle
    ranges = list(days.values())
    hours = range(ranges[0].start, ranges[-1].stop, _H)
    french = {p.time_utc: p.temp_c for p in french_hours if isinstance(p, HourlyWeatherPoint) and p.temp_c is not None}
    mean = mean_of_days(forecast, french, elevation_m, hours)
    whole = all(forecast.of(model, hours) is not None for model in WORLD)
    means_told.note("temperature", NOT_TOLD if mean is None else FULL if whole else SHORT, forecast.read_at)
    if mean is None:
        for name in names_told(SERVED in forecast.temperature, forecast.week, now_s, offset)[1:]:
            means_told.note(name, NOT_TOLD)  # never without the two days before
        return bundle
    told: dict[int, float] = {}
    for k, (t, c) in enumerate(zip(hours, mean, strict=True), start=1):
        share = min(1.0, k / SEAM_FADE_HOURS)
        told[t] = round(french[t] + (c - french[t]) * share, 1) + 0.0  # never -0.0
    lowest_highest = {date: (min(told[t] for t in of_day), max(told[t] for t in of_day)) for date, of_day in days.items()}

    curve = temp_hourly_of(bundle, int(now_s))
    served = {} if curve is None else {curve.start_utc + _H * i: c for i, c in enumerate(curve.temp_c) if c is not None}
    seam_of_later: list[int] = []
    of_the_week: dict[str, range] = {}
    if SERVED in forecast.temperature:
        later, days_after = days_further(forecast, elevation_m, now_s, offset, told[hours[-1]], served)
        if days_after:
            whole = forecast.of(IFS, range(hours[-1], max(later, default=0) + _H, _H)) is not None
            step = NOT_TOLD if not later else FULL if whole else SHORT
            means_told.note("temperature_later", step, forecast.read_at)
            if forecast.week and days_of(now_s, offset, LAST_DAY + 1, LAST_WEEK_DAY):
                week_told = len(days_after) > LAST_LATER_DAY - LAST_DAY
                means_told.note("temperature_week", step if week_told else NOT_TOLD, forecast.read_at)
        if later:
            seam_of_later.append(hours[-1])
            told |= later
            lowest_highest |= {date: (min(told[t] for t in of_day), max(told[t] for t in of_day)) for date, of_day in days_after.items()}
            two = days_of(now_s, offset, LAST_DAY + 1, LAST_LATER_DAY)
            of_the_week = {date: of_day for date, of_day in days_after.items() if date not in two}
            if of_the_week:
                lowest_highest |= extremes_of_models(forecast, elevation_m, of_the_week, later)

    # What follows the last hour goes back to the forecast served there, from the difference of the two at that hour.
    last = max(told)
    seams = [] if curve is None else [t for t in curve.seams_utc if t < hours.start - _H]
    seams += [hours.start - _H, *seam_of_later]
    if of_the_week:  # already back at what is served when the eighth day ends: the ninth is left alone
        seams.append(last - (SEAM_FADE_HOURS - 1) * _H)
    elif last in served:
        for k in range(1, SEAM_FADE_HOURS):
            if last + k * _H in served:
                back = served[last + k * _H] + (told[last] - served[last]) * (SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS
                told[last + k * _H] = round(warmth_kept(served[last + k * _H], frost_kept(served[last + k * _H], back)) if seam_of_later else back, 1)
        seams.append(last)
        # The day after the last one told has its first hours moved: its lowest and highest follow them when its 24 hours are known.
        after = range(last + _H, last + 25 * _H, _H)
        if all(t in served for t in after):
            moved = [told.get(t, served[t]) for t in after]
            date = datetime.fromtimestamp(after.start + offset, tz=timezone.utc).date().isoformat()
            lowest_highest[date] = (min(moved), max(moved))

    if seam_of_later:
        # The lowest and the highest of a day come from the source, and can be beyond every one of its hours: a frost or a heat they say stays too.
        first_later = min(days_after)
        for day in bundle.get("daily_10d") or []:
            if isinstance(day, DailyForecast) and day.tmin is not None and day.date >= first_later and day.date in lowest_highest:
                low, high = lowest_highest[day.date]
                high = high if day.tmax is None else round(warmth_kept(day.tmax, high), 1)
                lowest_highest[day.date] = round(frost_kept(day.tmin, low), 1), high

    def of(point: Any) -> Any:
        if not isinstance(point, HourlyWeatherPoint) or point.time_utc not in told or point.temp_c is None:
            return point
        c = told[point.time_utc]
        felt, dew = point.feels_like_c, point.dew_point_c
        return point.model_copy(
            update={
                "temp_c": c,
                "feels_like_c": None if felt is None else round(felt + c - point.temp_c, 1),
                "dew_point_c": None if dew is None else min(dew, c),
            }
        )

    out = {
        **bundle,
        "daily_10d": [
            day.model_copy(update=dict(zip(("tmin", "tmax"), lowest_highest[day.date], strict=True)))
            if isinstance(day, DailyForecast) and day.date in lowest_highest
            else day
            for day in bundle.get("daily_10d") or []
        ],
        "temp_seams_utc": seams,
        "attribution": merge_credits(bundle.get("attribution"), credit_text("temperature_of_several_models")),
    }
    if seam_of_later:
        out["temp_told_until"] = last
        out["attribution"] = merge_credits(out["attribution"], credit_text("temperature_of_two_models" if len(days_after) == LAST_LATER_DAY - LAST_DAY else "temperature_of_the_week"))
    for key in ("hourly_all", "medium_hours"):
        if bundle.get(key):
            out[key] = [of(point) for point in bundle[key]]
    if bundle.get("temp_hours"):
        out["temp_hours"] = [(t, told.get(t, c)) for t, c in bundle["temp_hours"]]
    return out
