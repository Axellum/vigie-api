"""No snow told in warm air: the hours and the days whose source says snow at 4 °C or more are told as rain (ADR 0136).

Open-Meteo gives a code of snow to an hour as soon as a little of its water falls as snow in the model, whatever the air near the ground.
The site so drew "snow showers" at Saint-Malo between 6 and 9 °C, for 0.2 cm of snow in 10 mm of water.

Applied to the weather of a point once everything else is worked out: it changes a code and an amount of snow, never the rain nor the
temperature. The rain of the night, read from the hours served, then counts these hours (ADR 0128).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Optional

from app.collectors.day_code import DAY_END_H, DAY_START_H
from app.models.schemas import HourlyWeatherPoint

WARM_AIR_C = 4.0
#: The WMO codes of falling snow and those of rain of the same strength.
RAIN_FOR_SNOW = {71: 61, 73: 63, 75: 65, 77: 61, 85: 80, 86: 82}
_H = 3600


def rain_if_warm(code: Optional[int], *temps: Optional[float]) -> Optional[int]:
    """``code``, or that of rain when it says snow and every temperature known is ``WARM_AIR_C`` or more, one at least."""
    known = [t for t in temps if t is not None]
    return RAIN_FOR_SNOW[code] if code in RAIN_FOR_SNOW and known and min(known) >= WARM_AIR_C else code


def _hours(points: list[Any], temps: Mapping[int, float]) -> list[Any]:
    out = []
    for point in points:
        if isinstance(point, HourlyWeatherPoint) and point.weather_code in RAIN_FOR_SNOW:
            code = rain_if_warm(point.weather_code, point.temp_c, temps.get(point.time_utc + _H))
            point = point if code == point.weather_code else point.model_copy(update={"weather_code": code})
        out.append(point)
    return out


def _day(day: Any, before: Mapping[int, int], after: Mapping[int, int], offset_s: Optional[int]) -> Any:
    """``day`` without the snow of its warm air. ``before`` and ``after`` are the codes of its hours as given and as told.

    Its icon follows its hours when those of its daytime are all known and none is of snow any more: the snow, above the rain in the order
    of the codes, may have hidden a heavier rain. Else a day never under 4 °C takes the code of rain of the same strength. It has no
    amount of snow when it is never under 4 °C, or when its hours, all known, had snow and have none left."""
    never_cold = day.tmin is not None and day.tmin >= WARM_AIR_C
    code, snow = day.code, day.snowfall_cm
    hours = []
    if offset_s is not None:
        midnight = int(datetime.fromisoformat(day.date).replace(tzinfo=timezone.utc).timestamp()) - offset_s
        hours = [midnight + h * _H for h in range(24)]
    if code in RAIN_FOR_SNOW:
        daytime = hours[DAY_START_H:DAY_END_H]
        told = [after.get(t) for t in daytime]
        # Hours that never had snow come from another run than the day: in cold air they do not take its snow away.
        had_snow = any(before.get(t) in RAIN_FOR_SNOW for t in daytime)
        if told and (never_cold or had_snow) and all(c is not None and c not in RAIN_FOR_SNOW for c in told):
            code = max(c for c in told if c is not None)
        elif never_cold:
            code = RAIN_FOR_SNOW[code]
    whole = bool(hours) and all(t in after for t in hours)
    melted = whole and any(before.get(t) in RAIN_FOR_SNOW for t in hours) and not any(after[t] in RAIN_FOR_SNOW for t in hours)
    if snow and (never_cold or melted):
        snow = 0.0
    return day if (code, snow) == (day.code, day.snowfall_cm) else day.model_copy(update={"code": code, "snowfall_cm": snow})


def _codes(bundle: Mapping[str, Any]) -> dict[int, int]:
    """The code of each hour the bundle knows; an hour served whole comes first."""
    codes = {int(t): code for t, code in bundle.get("code_hours") or [] if code is not None}
    codes.update({p.time_utc: p.weather_code for p in bundle.get("hourly_all") or [] if getattr(p, "weather_code", None) is not None})
    return codes


def without_warm_snow(bundle: dict[str, Any]) -> dict[str, Any]:
    """The weather of a point without the snow of its warm hours and days; the same object when it has none."""
    hours = bundle.get("hourly_all") or []
    later_codes = bundle.get("code_hours") or []
    days = bundle.get("daily_10d") or []
    current = bundle.get("current")
    if not (
        getattr(current, "weather_code", None) in RAIN_FOR_SNOW
        or any(getattr(p, "weather_code", None) in RAIN_FOR_SNOW for p in hours)
        or any(code in RAIN_FOR_SNOW for _, code in later_codes)
        or any(day.code in RAIN_FOR_SNOW or day.snowfall_cm for day in days)
    ):
        return bundle
    temps = {int(t): c for t, c in bundle.get("temp_hours") or [] if c is not None}
    # The temperatures of the hours served whole come first, as in ``temp_hourly_of``.
    temps.update({p.time_utc: p.temp_c for p in hours if isinstance(p, HourlyWeatherPoint) and p.temp_c is not None})
    out = dict(bundle)
    if current is not None and current.weather_code in RAIN_FOR_SNOW:
        out["current"] = current.model_copy(update={"weather_code": rain_if_warm(current.weather_code, current.temp_c)})
    if hours:
        out["hourly_all"] = _hours(hours, temps)
    if later_codes:
        out["code_hours"] = [(t, rain_if_warm(code, temps.get(int(t)), temps.get(int(t) + _H))) for t, code in later_codes]
    if bundle.get("medium_hours"):
        out["medium_hours"] = _hours(bundle["medium_hours"], temps)
    before, after = _codes(bundle), _codes(out)
    if days:
        out["daily_10d"] = [_day(day, before, after, bundle.get("utc_offset_s")) for day in days]
    return out
