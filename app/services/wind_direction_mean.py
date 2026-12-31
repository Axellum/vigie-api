"""The direction of the wind of the next three days in France, as the mean of three models (ADR 0133). Off by default.

- From tomorrow to the third day (local days), the direction of an hour is that of the mean of the winds of Météo-France's models, ECMWF's and
  ICON-EU: a mean of vectors, where a strong wind counts for more than a weak one. In every answer, compact or not. **The speed and the gusts stay Météo-France's**, in the hours
  and in the days;
- **where the three do not agree, the direction is Météo-France's**, after 72 hours too, where another forecast is served without this mean: a mean shorter than ``AGREE`` of the mean of the three speeds points nowhere
  in particular (light winds that turn, two models opposite to each other);
- the passage takes ``SEAM_FADE_HOURS`` hours on each side, turning by the shorter way: from Météo-France's direction tomorrow after midnight, back
  to the one served there after the third day;
- the direction of each of the three days is worked out again from its hours (``summarise_day``).

**The three days in full, or nothing changes**: an hour that Météo-France's models lack, an instance that does not answer, and what was served until
then is served. When one of the two others lacks an hour, the mean is that of the two that are left (ADR 0147). Today stays as it is, and so do places out of France and an altitude asked by the caller.
"""

from __future__ import annotations

import math
import os
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from app import clock
from app.attribution import credit_text, merge_credits
from app.collectors.day_winds import summarise_day
from app.collectors.grid import coord_str
from app.collectors.rain_chance import CellReader
from app.collectors.weather import SEAM_FADE_HOURS
from app.models.schemas import DailyForecast, HourlyWeatherPoint
from app.services.means_told import SERVED, means_told, step_of

ENV_FLAG = "VIGIE_WIND_DIRECTION_MEAN"
#: Those of the trial, without Météo-France's, which are read at the gateway with the rest of the weather.
WORLD = ("ecmwf_ifs", "dwd_icon_eu")
FIRST_DAY, LAST_DAY = 1, 3  # days after today, local
#: Today, the days up to the last one, and one more for an answer read before midnight.
FORECAST_DAYS = LAST_DAY + 2
#: The least length of the mean of the winds for it to be told, as a share of the mean of their speeds: 1 when they all blow the same way, 1/3
#: when two of three winds of the same speed cancel out.
AGREE = 0.5
#: No wind of an hour was ever measured beyond: a larger number is not a wind.
STRONGEST_KMH = 500.0
_H = 3600
Wind = tuple[float, float]  # km/h towards which it blows: to the east, to the north


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


def wind_of(speed_kmh: float, deg: float) -> Wind:
    """The vector of a wind that comes from ``deg``."""
    return -speed_kmh * math.sin(math.radians(deg)), -speed_kmh * math.cos(math.radians(deg))


def turn(start_deg: float, end_deg: float) -> float:
    """How far to turn from one direction to another by the shorter way (degrees, -180 to 180)."""
    return (end_deg - start_deg + 180.0) % 360.0 - 180.0


def mean_direction(winds: Sequence[Wind]) -> Optional[float]:
    """Where the mean of ``winds`` comes from (degrees), or ``None`` when they do not agree or there is no wind."""
    east = sum(wind[0] for wind in winds) / len(winds)
    north = sum(wind[1] for wind in winds) / len(winds)
    length = math.hypot(east, north)
    if length <= AGREE * sum(math.hypot(*wind) for wind in winds) / len(winds):
        return None
    return math.degrees(math.atan2(-east, -north)) % 360.0


def hours_of_days(now_s: float, utc_offset_s: float) -> range:
    """The start of every hour of the three days (UTC epoch)."""
    offset = int(utc_offset_s)
    today = (int(now_s) + offset) // 86400 * 86400 - offset
    return range(today + FIRST_DAY * 86400, today + (LAST_DAY + 1) * 86400, _H)


@dataclass(frozen=True)
class WindsOfModels:
    """The wind of a cell at each hour, for each model of ``WORLD``, as two series (``Wind``); ``nan`` where a model has none."""

    read_at: float  # monotonic
    first_hour: int
    winds: Mapping[str, tuple[Sequence[float], Sequence[float]]]
    #: The strongest gust of the hour before each time (km/h), for the gusts told (``app/services/gust_mean.py``, ADR 0145).
    gusts: Mapping[str, Sequence[float]]

    def of(self, model: str, hours: range) -> Optional[list[Wind]]:
        """The wind at every hour of ``hours`` (UTC), or ``None`` when one is unknown."""
        start, rest = divmod(hours.start - self.first_hour, _H)
        east, north = self.winds[model]
        if rest or start < 0 or start + len(hours) > len(east):
            return None
        end = start + len(hours)
        winds = list(zip(east[start:end], north[start:end], strict=True))
        return None if any(e != e or n != n for e, n in winds) else winds

    def gusts_of(self, model: str, hours: range) -> Optional[list[float]]:
        """The strongest gust of every hour that starts in ``hours`` (UTC), or ``None`` when one is unknown. Open-Meteo gives that of the hour
        before a time: the gust of an hour is the one at its end (``PRECEDING_HOUR``, ``app/collectors/weather.py``)."""
        start, rest = divmod(hours.start + _H - self.first_hour, _H)
        if rest or start < 0 or start + len(hours) > len(self.gusts[model]):
            return None
        gusts = list(self.gusts[model][start : start + len(hours)])
        return None if any(gust != gust for gust in gusts) else gusts


def wind_direction_params(lat: float, lon: float) -> dict[str, str]:
    return {
        "latitude": coord_str(lat),
        "longitude": coord_str(lon),
        "timezone": "auto",
        "models": ",".join(WORLD),
        "hourly": "wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "wind_speed_unit": "kmh",
        "forecast_days": str(FORECAST_DAYS),
    }


def _known(value: Any, limit: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0.0 <= value <= limit


def parse_winds(payload: Any, read_at: float) -> WindsOfModels:
    """An answer of ``wind_direction_params``. Raises ``ValueError`` when it has no wind at all or hours that do not follow each other."""
    hourly = payload.get("hourly") if isinstance(payload, dict) else None
    offset = payload.get("utc_offset_seconds") if isinstance(payload, dict) else None
    times = hourly.get("time") if isinstance(hourly, dict) else None
    if not isinstance(hourly, dict) or not isinstance(offset, (int, float)) or not isinstance(times, list) or not times:
        raise ValueError("no answer of Open-Meteo")
    hours = [int(datetime.fromisoformat(str(time)).replace(tzinfo=timezone.utc).timestamp()) - int(offset) for time in times]
    if any(later - sooner != _H for sooner, later in zip(hours, hours[1:], strict=False)):
        raise ValueError("hours that do not follow each other")

    def series(variable: str, model: str) -> list[Any]:
        values = hourly.get(f"{variable}_{model}")
        return values if isinstance(values, list) and len(values) == len(times) else [None] * len(times)

    winds: dict[str, tuple[array[float], array[float]]] = {}
    gusts: dict[str, array[float]] = {}
    for model in WORLD:
        said = zip(series("wind_speed_10m", model), series("wind_direction_10m", model), strict=True)
        vectors = [
            wind_of(speed, deg) if _known(speed, STRONGEST_KMH) and _known(deg, 360.0) else (math.nan, math.nan) for speed, deg in said
        ]
        winds[model] = array("f", (east for east, _ in vectors)), array("f", (north for _, north in vectors))
        gusts[model] = array("f", (gust if _known(gust, STRONGEST_KMH) else math.nan for gust in series("wind_gusts_10m", model)))
    if all(value != value for east, _ in winds.values() for value in east):
        raise ValueError("no wind of any model")
    return WindsOfModels(read_at=read_at, first_hour=hours[0], winds=winds, gusts=gusts)


class WindDirectionReader(CellReader[WindsOfModels]):
    """The wind of the two other models of the mean by cell of the forecast grid, on our own instance only."""

    WHAT = "the wind of several models"
    AT_ONCE = 1

    def params(self, lat: float, lon: float) -> dict[str, str]:
        return wind_direction_params(lat, lon)

    def parse(self, payload: Any) -> WindsOfModels:
        return parse_winds(payload, clock.monotonic())


def _whole(deg: float) -> int:
    return int(round(deg)) % 360


def with_mean_direction(
    bundle: dict[str, Any], forecast: Optional[WindsOfModels], french_hours: Sequence[Any], now_s: float, *, counted: bool = True
) -> dict[str, Any]:
    """``bundle`` (a point of France, every part of its hours set) with the direction of the three days told by the mean, on the hours, the steps
    of three hours and the days; the bundle itself when there is nothing to change.

    ``french_hours``: the hours of Météo-France's models as the gateway gave them, those after ``hourly_all`` included.
    ``counted=False``: not one of the answers that ``means_told`` counts (the beaches, ADR 0152)."""
    offset = bundle.get("utc_offset_s")
    if forecast is None or offset is None:
        return bundle
    hours = hours_of_days(now_s, offset)
    french = {
        p.time_utc: (p.wind_kmh, p.wind_deg)
        for p in french_hours
        if isinstance(p, HourlyWeatherPoint) and p.wind_kmh is not None and p.wind_deg is not None
    }
    others = [winds for winds in (forecast.of(model, hours) for model in WORLD) if winds is not None]
    if not others or any(t not in french for t in hours):
        if counted:
            means_told.note("wind_direction", SERVED)
        return bundle
    if counted:
        means_told.note("wind_direction", step_of(len(others), len(WORLD)), forecast.read_at)

    told: dict[int, int] = {}
    for k, t in enumerate(hours):
        speed, own = french[t]
        mean = mean_direction([wind_of(speed, own), *(winds[k] for winds in others)])
        told[t] = own if mean is None else _whole(own + turn(own, mean) * min(1.0, (k + 1) / SEAM_FADE_HOURS))

    # What follows the last hour goes back to the direction served there, from the turn at the last hour served before it.
    points = [p for key in ("hourly_all", "medium_hours") for p in bundle.get(key) or [] if isinstance(p, HourlyWeatherPoint)]
    served = {p.time_utc: p.wind_deg for p in points if p.wind_deg is not None}
    before = max((t for t in served if t in told), default=None)
    if before is not None:
        turned = turn(served[before], told[before])
        for k in range(1, SEAM_FADE_HOURS):
            t = hours[-1] + k * _H
            if t in served:
                told[t] = _whole(served[t] + turned * (SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS)

    of_days: dict[str, int] = {}
    for start in range(hours.start, hours.stop, 86400):
        deg, _ = summarise_day((french[t][0], None, float(told[t])) for t in range(start, start + 86400, _H))
        if deg is not None:
            of_days[datetime.fromtimestamp(start + offset, tz=timezone.utc).date().isoformat()] = deg

    def of(point: Any) -> Any:
        if not isinstance(point, HourlyWeatherPoint) or point.wind_deg is None or point.time_utc not in told:
            return point
        return point.model_copy(update={"wind_deg": told[point.time_utc]})

    out = {
        **bundle,
        "daily_10d": [
            day.model_copy(update={"wind_deg": of_days[day.date]}) if isinstance(day, DailyForecast) and day.date in of_days else day
            for day in bundle.get("daily_10d") or []
        ],
        "attribution": merge_credits(bundle.get("attribution"), credit_text("wind_direction_of_several_models")),
    }
    for key in ("hourly_all", "medium_hours"):
        if bundle.get(key):
            out[key] = [of(point) for point in bundle[key]]
    return out
