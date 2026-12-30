"""The rain of tomorrow and of the four days after in France, told by several models instead of one (ADR 0125). Off by default.

One model alone announces many small rains that do not come. So for each three hours (local, from midnight) of these days the mean of several
models says **whether it rains**, and the model served until then keeps saying **how much**:

- a mean under ``WET_MM``: no rain, unless ``LIKELY_PCT`` of ECMWF's members or more have some (ADR 0119): "0 mm" is not said beside "80 %";
- else, the served model has rain there: its hours are kept as they are;
- else (it has none, the others do): the mean, in the hours where the models put it. An hour keeps rain from ``HOUR_MM`` on, the water of the
  others goes to it; with no such hour, all of it goes to the one with the most.

Up to the third day after today the models are Météo-France's (the served one), ECMWF's IFS, NOAA's GFS and the DWD's ICON-EU; on the fourth
and the fifth, where Open-Meteo's ``best_match`` is served, IFS and GFS.

**The sixth to the eighth day**, from October to April, when ``VIGIE_RAIN_MEAN_WEEK`` is on too (ADR 0149): so far ahead the hour of a rain is not known, and
the rule is that of the daytime as a whole (8:00 to 20:00), told by the mean of ECMWF's IFS and AIFS: under ``WET_DAYTIME_MM`` no rain in it, else the rain
of ``best_match``, else, when that one has none, the mean. The night keeps ``best_match``'s. AIFS alone stands in for the two, or IFS with GFS (``week_models``).

What does not change: today, the next six hours (told by steps of 5 and 15 minutes, past midnight too), the days after the fifth (the eighth), everything but the rain and the weather codes it decides, places
out of France. Up to the third day the mean goes on when one of its three other models lacks an hour, but for ICON-EU tomorrow (``enough``, ADR 0147). The rain of a day keeps its hours when more of its models lack one, when snow is forecast in it, and always when our own instance does
not answer; three hours with thunder, freezing rain or snow in one of the models but AIFS are left alone too. The rain of a day is the sum of its hours,
from midnight to midnight (Open-Meteo's goes from 23:00 to 23:00). Its weather code is that of its daytime (ADR 0127).
"""

from __future__ import annotations

import os
from array import array
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any, Optional

from app import clock
from app.attribution import credit_text, merge_credits
from app.collectors.day_code import DAYTIME
from app.collectors.dry_code import RAIN_CODES, code_of, told_dry
from app.collectors.grid import coord_str
from app.collectors.meteofrance_overseas import weather_code
from app.collectors.rain_chance import CellReader, RainChance
from app.models.schemas import DailyForecast, HourlyWeatherPoint
from app.services.means_told import FULL, SERVED, SHORT, means_told

if TYPE_CHECKING:
    from app.collectors.weather import OpenMeteoCollector

ENV_FLAG = "VIGIE_RAIN_MEAN"
SERVED_LATER = "best_match"
WORLD = ("ecmwf_ifs", "ncep_gfs013", "dwd_icon_eu")
LATER = ("ecmwf_ifs", "ncep_gfs013")
FRENCH_DAYS = 3  # the days after today the Météo-France models have in full
LAST_DAY = 5
ENV_FLAG_WEEK = "VIGIE_RAIN_MEAN_WEEK"
LAST_WEEK_DAY = 8
IFS, GFS = LATER
AIFS = "ecmwf_aifs025_single"
WET_DAYTIME_MM = 1.7  # the mean over the daytime from which it rains, from the sixth day on
WEEK_MONTHS = frozenset({10, 11, 12, 1, 2, 3, 4})
WET_MM = 0.4  # the mean over three hours from which it rains
SEEN_MM = 0.2  # the served model has rain in the three hours: the least a gauge tells
HOUR_MM = 0.5
SOON_S = 6 * 3600  # the hours AROME-PI tells by quarters of an hour (``short_term``) are left alone, past midnight too
LIKELY_PCT = 70  # the share of ECMWF's members from which the rain of the served model is not taken away
# Today, the five days, the label of the last hour (the midnight after it), and one more for an answer read before midnight.
FORECAST_DAYS = LAST_DAY + 3
_EPS = 0.005  # half of the last digit of a hundredth: 0.1 + 0.3 is 0.4
_H = 3600
_FROZEN_OR_THUNDER = frozenset({56, 57, 66, 67, 71, 73, 75, 77, 85, 86, 95, 96, 99})
_SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


def week_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Only with the five days before."""
    return enabled(env) and (os.environ if env is None else env).get(ENV_FLAG_WEEK, "0").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class RainOfModels:
    """The rain of a cell by the start of the hour, for each model; ``nan`` where a model has none."""

    read_at: float  # monotonic
    first_hour: int
    rain: Mapping[str, Sequence[float]]
    codes: Sequence[int]  # ``SERVED_LATER``'s; -1 where there is none
    snow: Sequence[int]  # 1 where there is some, in one model at least
    clouds: Sequence[int]  # ``SERVED_LATER``'s at the start of the hour (%); -1 where there is none

    def of(self, model: str, hours: range) -> Optional[list[float]]:
        """The rain (mm) of every hour of ``hours`` (starts, UTC), or ``None`` when one is unknown."""
        start = (hours.start - self.first_hour) // _H
        series = self.rain.get(model, ())
        if (hours.start - self.first_hour) % _H or start < 0 or start + len(hours) > len(series):
            return None
        values = list(series[start : start + len(hours)])
        return None if any(value != value for value in values) else values

    def codes_of(self, hours: range) -> Optional[list[int]]:
        start = (hours.start - self.first_hour) // _H
        values = list(self.codes[start : start + len(hours)]) if start >= 0 else []
        return values if len(values) == len(hours) and min(values) >= 0 else None

    def clouds_of(self, hours: range) -> list[Optional[int]]:
        start = (hours.start - self.first_hour) // _H
        return [self.clouds[i] if 0 <= i < len(self.clouds) and self.clouds[i] >= 0 else None for i in range(start, start + len(hours))]

    def snow_in(self, hours: range) -> bool:
        start = (hours.start - self.first_hour) // _H
        return any(self.snow[max(0, start) : max(0, start + len(hours))])


def rain_mean_params(lat: float, lon: float, week: bool = False) -> dict[str, str]:
    return {
        "latitude": coord_str(lat),
        "longitude": coord_str(lon),
        "timezone": "auto",
        "models": ",".join((SERVED_LATER, *WORLD, *((AIFS,) if week else ()))),
        "hourly": "precipitation,snowfall,weather_code,cloud_cover",
        "forecast_days": str(FORECAST_DAYS + (LAST_WEEK_DAY - LAST_DAY if week else 0)),
    }


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= value < 1000.0:
        return float("nan")
    return float(value)


def parse_rain_mean(payload: Any, read_at: float, week: bool = False) -> RainOfModels:
    """An answer of ``rain_mean_params``. Raises ``ValueError`` when it has no rain at all or hours that do not follow each other. The amount
    of a label is that of the hour before it (Open-Meteo), and so is the code of a rain (ADR 0080)."""
    hourly = payload.get("hourly") if isinstance(payload, dict) else None
    offset = payload.get("utc_offset_seconds") if isinstance(payload, dict) else None
    times = hourly.get("time") if isinstance(hourly, dict) else None
    if not isinstance(hourly, dict) or not isinstance(offset, (int, float)) or not isinstance(times, list) or not times:
        raise ValueError("no answer of Open-Meteo")
    labels = [int(datetime.fromisoformat(str(time)).replace(tzinfo=timezone.utc).timestamp()) - int(offset) for time in times]
    if any(later - sooner != _H for sooner, later in zip(labels, labels[1:], strict=False)):
        raise ValueError("hours that do not follow each other")

    def series(variable: str, model: str) -> list[float]:
        values = hourly.get(f"{variable}_{model}")
        return [_number(value) for value in values] if isinstance(values, list) and len(values) == len(times) else [float("nan")] * len(times)

    models = (SERVED_LATER, *WORLD, *((AIFS,) if week else ()))
    rain = {model: array("f", series("precipitation", model)) for model in models}
    if all(value != value for values in rain.values() for value in values):
        raise ValueError("no rain of any model")
    codes = array("b", (int(code) if code == code and code < 100 else -1 for code in series("weather_code", SERVED_LATER)))
    # Not that of AIFS: it would leave alone rains of the first five days that are told without it.
    snow = bytes(any(value > 0 for value in hour) for hour in zip(*(series("snowfall", model) for model in (SERVED_LATER, *WORLD)), strict=True))
    # An instant value is the one of its label: one hour after the amounts, which are those of the hour before theirs.
    sky = [int(round(pct)) if pct <= 100 else -1 for pct in series("cloud_cover", SERVED_LATER)]
    clouds = array("b", [-1, *sky[:-1]])
    return RainOfModels(read_at=read_at, first_hour=labels[0] - _H, rain=rain, codes=codes, snow=snow, clouds=clouds)


class RainMeanReader(CellReader[RainOfModels]):
    """The rain of the models of the mean by cell of the forecast grid, on our own instance only."""

    WHAT = "the rain of several models"
    AT_ONCE = 1  # with the two of the chance of rain, half of the places of the instance stay for the weather

    def __init__(self, collector: OpenMeteoCollector) -> None:
        super().__init__(collector)
        self.week = week_enabled()

    def params(self, lat: float, lon: float) -> dict[str, str]:
        return rain_mean_params(lat, lon, self.week)

    def parse(self, payload: Any) -> RainOfModels:
        return parse_rain_mean(payload, clock.monotonic(), self.week)


def three_hours(served: Sequence[float], models: Sequence[Sequence[float]], likely: bool = False) -> Optional[list[float]]:
    """The rain of three hours from that of the ``served`` model and of those of the mean; ``None`` when it stays the served one's.
    ``likely``: ECMWF's members say that it rains, or their share is unknown."""
    profile = [sum(hour) / len(models) for hour in zip(*models, strict=True)]
    mean = sum(profile)
    if mean < WET_MM - _EPS:
        return [0.0] * 3 if any(served) and not likely else None
    if sum(served) >= SEEN_MM - _EPS:
        return None
    return in_its_hours(profile)


def in_its_hours(profile: Sequence[float]) -> list[float]:
    """The water of ``profile``, a mean by hour, in the hours where it stands out (``HOUR_MM``), or in the wettest."""
    mean = sum(profile)
    kept = [mm if mm >= HOUR_MM - 1e-6 else 0.0 for mm in profile]
    if not any(kept):
        most = max(profile)
        kept = [1.0 if mm > most - 1e-6 else 0.0 for mm in profile]
    # Rounded on the running total, so that the hours keep the water of the mean.
    out, total, told = [], 0.0, 0.0
    for part in kept:
        total += mean * part / sum(kept)
        out.append(round(round(total + 1e-9, 1) - told, 1))
        told = round(told + out[-1], 1)
    return out


def daytime(served: Sequence[float], models: Sequence[Sequence[float]], likely: bool = False) -> Optional[list[float]]:
    """The rain of the hours of the daytime from the sixth day on, told as ``three_hours`` does but as a whole; ``None`` when it stays the served one's."""
    profile = [sum(hour) / len(models) for hour in zip(*models, strict=True)]
    if sum(profile) < WET_DAYTIME_MM - _EPS:
        return [0.0] * len(profile) if any(served) and not likely else None
    return None if sum(served) >= SEEN_MM - _EPS else in_its_hours(profile)


def week_models(forecast: RainOfModels, hours: range) -> list[list[float]]:
    """The rain of the models that tell a day from the sixth on: IFS and AIFS; AIFS alone without IFS; IFS and GFS without AIFS; else none (ADR 0149)."""
    ifs, aifs, gfs = (forecast.of(model, hours) for model in (IFS, AIFS, GFS))
    if aifs is not None:
        return [aifs] if ifs is None else [ifs, aifs]
    return [] if ifs is None or gfs is None else [ifs, gfs]


def enough(n: int, known: Sequence[bool]) -> bool:
    """Whether the rain of the day ``n`` can be told by the models that have all of its hours, in the order of ``WORLD`` or of ``LATER``: all of them,
    or all but one up to the third day, where the trial still did better than what is served. Tomorrow without ICON-EU it was not proven."""
    if all(known):
        return True
    return n <= FRENCH_DAYS and known.count(False) == 1 and (n > 1 or known[WORLD.index("dwd_icon_eu")])


def _code(before: int, mm: float, cloud_pct: Optional[int]) -> int:
    """The weather code of an hour whose rain was decided here: that of its rain, or of its clouds when the rain went."""
    if mm >= 0.1:
        return weather_code(mm, cloud_pct) or before
    if before not in RAIN_CODES:
        return before
    clouds = weather_code(0.0, cloud_pct)
    return 3 if clouds is None else clouds


def _of_day(
    served: list[float],
    codes: list[int],
    clouds: Sequence[Optional[int]],
    models: Sequence[Sequence[float]],
    left: Sequence[bool],
    shares: Sequence[Optional[int]],
) -> tuple[list[float], list[int]]:
    rain, out = list(served), list(codes)
    for i in range(0, 24, 3):
        part = slice(i, i + 3)
        if any(left[part]) or not _FROZEN_OR_THUNDER.isdisjoint(codes[part]):
            continue
        told = three_hours(served[part], [model[part] for model in models], any(share is None or share >= LIKELY_PCT for share in shares[part]))
        if told is not None:
            rain[part] = told
            out[part] = [_code(code, mm, cloud) for code, mm, cloud in zip(codes[part], told, clouds[part], strict=True)]
    return rain, out


def _of_week_day(
    served: list[float],
    codes: list[int],
    clouds: Sequence[Optional[int]],
    models: Sequence[Sequence[float]],
    left: Sequence[bool],
    shares: Sequence[Optional[int]],
) -> tuple[list[float], list[int]]:
    """``_of_day`` from the sixth day on: the daytime is told as a whole, or left as it is served."""
    rain, out, part = list(served), list(codes), DAYTIME
    if any(left[part]) or not _FROZEN_OR_THUNDER.isdisjoint(codes[part]):
        return rain, out
    told = daytime(served[part], [model[part] for model in models], any(share is None or share >= LIKELY_PCT for share in shares[part]))
    if told is not None:
        rain[part] = told
        out[part] = [_code(code, mm, cloud) for code, mm, cloud in zip(codes[part], told, clouds[part], strict=True)]
    return rain, out


def with_mean_rain(
    bundle: dict[str, Any],
    forecast: Optional[RainOfModels],
    chance: Optional[RainChance],
    later_hours: Sequence[HourlyWeatherPoint],
    now_s: float,
    week: bool = False,
) -> dict[str, Any]:
    """``bundle`` (a point of France, every part of its hours set) with the rain of tomorrow to the fifth day (``week``: to the eighth) decided by several models, on
    the days, the hours and the steps of three hours alike; the bundle itself when there is nothing to change.

    ``chance``: the share of ECMWF's members of the same cell, the one the chance of the days and of the hours comes from.
    ``later_hours``: Météo-France's after those of ``hourly_all``. The bundle goes on with ``best_match``'s there while the day is
    Météo-France's: the hours of the third day are all Météo-France's here, so that they add up to its rain."""
    offset = bundle.get("utc_offset_s")
    today = datetime.fromtimestamp(now_s + (offset or 0), tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if forecast is None:
        means_told.note("rain", SERVED)
        if week and any((today + timedelta(days=n)).month in WEEK_MONTHS for n in range(LAST_DAY + 1, LAST_WEEK_DAY + 1)):
            means_told.note("rain_week", SERVED)
    if forecast is None or offset is None:
        return bundle
    own = {point.time_utc: point for point in bundle.get("hourly_all") or [] if isinstance(point, HourlyWeatherPoint)}
    points = {point.time_utc: point for point in later_hours} | own
    rank = {(today + timedelta(days=n)).date().isoformat(): n for n in range(1, (LAST_WEEK_DAY if week else LAST_DAY) + 1)}
    told: dict[int, tuple[float, int]] = {}
    changed = False
    steps: dict[str, list[str]] = {"rain": [], "rain_week": []}
    days = list(bundle.get("daily_10d") or [])
    for place, day in enumerate(days):
        if not isinstance(day, DailyForecast) or day.date not in rank:
            continue
        n = rank[day.date]
        far = n > LAST_DAY
        if far and int(day.date[5:7]) not in WEEK_MONTHS:
            continue
        noted = steps["rain_week" if far else "rain"]
        snowy = (day.snowfall_cm or 0) > 0
        start = int((today + timedelta(days=n)).timestamp()) - int(offset)
        hours = range(start, start + 24 * _H, _H)
        served: Sequence[Optional[float]]
        codes: Sequence[Optional[int]]
        clouds: Sequence[Optional[int]]
        if n <= FRENCH_DAYS:
            served = [points[t].precipitation_mm if t in points else None for t in hours]
            codes = [points[t].weather_code if t in points else None for t in hours]
            clouds = [points[t].cloud_cover_pct if t in points else None for t in hours]
        elif snowy:  # the hours of the cell are not those of the altitude asked
            continue
        else:
            served, codes, clouds = forecast.of(SERVED_LATER, hours) or [None], forecast.codes_of(hours) or [None], forecast.clouds_of(hours)
            at_end = forecast.clouds_of(range(start + _H, start + 25 * _H, _H))
            codes = [code_of(code, mm, cloud) for code, mm, cloud in zip(codes, served, at_end, strict=False)]  # those before are already
        known_served, known_codes = [mm for mm in served if mm is not None], [code for code in codes if code is not None]
        if len(known_served) < 24 or len(known_codes) < 24:
            noted.append(SERVED)
            continue
        if n > FRENCH_DAYS and not _SNOW_CODES.isdisjoint(known_codes):  # it snows on the cell, not at the lower altitude asked
            continue
        others = [] if far else [forecast.of(model, hours) for model in (WORLD if n <= FRENCH_DAYS else LATER)]
        known = week_models(forecast, hours) if far else [model for model in others if model is not None]
        judged = bool(known) if far else enough(n, [model is not None for model in others])
        rain, new_codes = known_served, known_codes
        whole = forecast.of(IFS, hours) is not None and forecast.of(AIFS, hours) is not None if far else len(known) == len(others)
        noted.append(SERVED if not judged else FULL if whole else SHORT)
        if not snowy and judged:
            left = [t < now_s + SOON_S or forecast.snow_in(range(t, t + _H, _H)) for t in hours]
            shares = [None if chance is None else chance.of_hour(t) for t in hours]
            models = [known_served, *known] if n <= FRENCH_DAYS else known
            rain, new_codes = (_of_week_day if far else _of_day)(known_served, known_codes, clouds, models, left, shares)
        # The day is told again from its hours even when they stay: the total of the source goes from 23:00 to 23:00, and a rain of the last
        # hour would be counted twice, or lost, between a day that changed and its neighbour.
        rain = [round(mm, 2) for mm in rain]
        told.update(zip(hours, zip(rain, new_codes, strict=True), strict=True))
        again = day.model_copy(update={"rain_mm": round(sum(rain), 1), "code": max(new_codes[DAYTIME])})
        days[place] = told_dry(again, new_codes[DAYTIME])
        changed = changed or days[place] != day or rain != known_served or any(t not in own for t in hours)
    for name, noted in steps.items():
        if noted:
            means_told.note(name, noted[0] if len(set(noted)) == 1 else SHORT, forecast.read_at)
    if not changed:
        return bundle

    def of(point: Any) -> Any:
        if not isinstance(point, HourlyWeatherPoint) or point.time_utc not in told:
            return point
        mm, code = told[point.time_utc]
        return point.model_copy(update={"precipitation_mm": mm, "weather_code": code})

    out = {**bundle, "daily_10d": days, "attribution": merge_credits(bundle.get("attribution"), credit_text("rain_of_several_models"))}
    for key in ("hourly_all", "medium_hours"):
        if bundle.get(key):
            out[key] = [of(point) for point in bundle[key]]
    for key, which in (("rain_hours", 0), ("code_hours", 1)):
        if bundle.get(key):
            out[key] = [(t, told[t][which] if t in told else value) for t, value in bundle[key]]
    return out
