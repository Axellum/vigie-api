"""No snow told in warm air: the hours and the days whose source says snow at 4 °C or more are told as rain (ADR 0135).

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


def _rain_if_warm(code: Optional[int], *temps: Optional[float]) -> Optional[int]:
    """``code``, or that of rain when it says snow and every temperature known is ``WARM_AIR_C`` or more, one at least."""
    known = [t for t in temps if t is not None]
    return RAIN_FOR_SNOW[code] if code in RAIN_FOR_SNOW and known and min(known) >= WARM_AIR_C else code


def _hours(points: list[Any], temps: Mapping[int, float]) -> list[Any]:
    out = []
    for point in points:
        if isinstance(point, HourlyWeatherPoint) and point.weather_code in RAIN_FOR_SNOW:
            code = _rain_if_warm(point.weather_code, point.temp_c, temps.get(point.time_utc + _H))
            point = point if code == point.weather_code else point.model_copy(update={"weather_code": code})
        out.append(point)
    return out


def _day(day: Any, codes: Mapping[int, int], offset_s: Optional[int]) -> Any:
    """``day`` without its snow: a day never under 4 °C has none; else its icon follows its hours, when none of its daytime is of snow."""
    if day.tmin is not None and day.tmin >= WARM_AIR_C:
        code, snow = RAIN_FOR_SNOW.get(day.code, day.code), 0.0 if day.snowfall_cm else day.snowfall_cm
        return day if (code, snow) == (day.code, day.snowfall_cm) else day.model_copy(update={"code": code, "snowfall_cm": snow})
    if day.code not in RAIN_FOR_SNOW or offset_s is None:
        return day
    midnight = int(datetime.fromisoformat(day.date).replace(tzinfo=timezone.utc).timestamp()) - offset_s
    told = [codes.get(midnight + h * _H) for h in range(DAY_START_H, DAY_END_H)]
    known = [code for code in told if code is not None]
    if len(known) < len(told) or any(code in RAIN_FOR_SNOW for code in known):
        return day
    return day.model_copy(update={"code": max(known)})


def without_warm_snow(bundle: dict[str, Any]) -> dict[str, Any]:
    """The weather of a point without the snow of its warm hours and days; the same object when it has none."""
    hours = bundle.get("hourly_all") or []
    later_codes = bundle.get("code_hours") or []
    days = bundle.get("daily_10d") or []
    if not (
        any(getattr(p, "weather_code", None) in RAIN_FOR_SNOW for p in hours)
        or any(code in RAIN_FOR_SNOW for _, code in later_codes)
        or any(day.code in RAIN_FOR_SNOW or day.snowfall_cm for day in days)
    ):
        return bundle
    temps = {int(t): c for t, c in bundle.get("temp_hours") or [] if c is not None}
    # The temperatures of the hours served whole come first, as in ``temp_hourly_of``.
    temps.update({p.time_utc: p.temp_c for p in hours if isinstance(p, HourlyWeatherPoint) and p.temp_c is not None})
    out = dict(bundle)
    if hours:
        out["hourly_all"] = _hours(hours, temps)
    if later_codes:
        out["code_hours"] = [(t, _rain_if_warm(code, temps.get(int(t)), temps.get(int(t) + _H))) for t, code in later_codes]
    if bundle.get("medium_hours"):
        out["medium_hours"] = _hours(bundle["medium_hours"], temps)
    codes = {int(t): code for t, code in out.get("code_hours") or [] if code is not None}
    codes.update({p.time_utc: p.weather_code for p in out.get("hourly_all") or [] if getattr(p, "weather_code", None) is not None})
    out["daily_10d"] = [_day(day, codes, bundle.get("utc_offset_s")) for day in days]
    return out
