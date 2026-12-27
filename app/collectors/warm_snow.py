"""No snow told in warm air: the hours and the days whose source says snow at 4 °C or more are told as rain (ADR 0136).

Open-Meteo gives a code of snow to an hour as soon as a little of its water falls as snow in the model, whatever the air near the ground.
The site so drew "snow showers" at Saint-Malo between 6 and 9 °C, for 0.2 cm of snow in 10 mm of water.

Applied to the weather of a point once everything else is worked out: it changes a code and an amount of snow, never the rain nor the
temperature. The rain of the night, read from the hours served, then counts these hours (ADR 0128).
The rain it tells is held to the rule of the dry hours (``dry_code.py``): snow in warm air beside less than 0.1 mm is told as the clouds.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Optional

from app.collectors.day_code import DAY_END_H, DAY_START_H
from app.collectors.dry_code import code_of, told_dry
from app.models.schemas import HourlyWeatherPoint

WARM_AIR_C = 4.0
#: The WMO codes of falling snow and those of rain of the same strength.
RAIN_FOR_SNOW = {71: 61, 73: 63, 75: 65, 77: 61, 85: 80, 86: 82}
_H = 3600


def rain_if_warm(code: Optional[int], *temps: Optional[float]) -> Optional[int]:
    """``code``, or that of rain when it says snow and every temperature known is ``WARM_AIR_C`` or more, one at least."""
    known = [t for t in temps if t is not None]
    return RAIN_FOR_SNOW[code] if code in RAIN_FOR_SNOW and known and min(known) >= WARM_AIR_C else code


class _Hours:
    """What the bundle knows of its hours, by their start; an hour served whole comes first, as in ``temp_hourly_of``."""

    def __init__(self, bundle: Mapping[str, Any]) -> None:
        whole = [p for p in bundle.get("hourly_all") or [] if isinstance(p, HourlyWeatherPoint)]
        self.temps = {int(t): c for t, c in bundle.get("temp_hours") or [] if c is not None}
        self.temps.update({p.time_utc: p.temp_c for p in whole if p.temp_c is not None})
        self.rain = {int(t): mm for t, mm in bundle.get("rain_hours") or [] if mm is not None}
        self.rain.update({p.time_utc: p.precipitation_mm for p in whole if p.precipitation_mm is not None})
        self.clouds = {p.time_utc: p.cloud_cover_pct for p in whole if p.cloud_cover_pct is not None}

    def told(self, t: int, code: Optional[int], temp: Optional[float], mm: Optional[float] = None) -> Optional[int]:
        """``code`` of the hour that starts at ``t``, or in warm air that of its rain, or of its clouds when it is dry.
        ``mm``: its own amount, where the bundle gives none for ``t``."""
        rain = rain_if_warm(code, temp, self.temps.get(t + _H))
        return code if rain == code else code_of(rain, self.rain.get(t, mm), self.clouds.get(t + _H))

    def points(self, points: list[Any]) -> list[Any]:
        out = []
        for point in points:
            if isinstance(point, HourlyWeatherPoint) and point.weather_code in RAIN_FOR_SNOW:
                code = self.told(point.time_utc, point.weather_code, point.temp_c, point.precipitation_mm)
                point = point if code == point.weather_code else point.model_copy(update={"weather_code": code})
            out.append(point)
        return out


def _day(day: Any, before: Mapping[int, int], after: Mapping[int, int], offset_s: int) -> Any:
    """``day`` without the snow of its warm air. ``before`` and ``after`` are the codes of its hours as given and as told.

    Its icon follows its hours when those of its daytime are all known, had snow and have none left: the snow, above the rain in the order
    of the codes, may have hidden a heavier rain. Else a day never under 4 °C takes the code of rain of the same strength, unless an hour of
    it is still of snow. It has no amount of snow in that same case, or when its hours, all known, had snow and have none left. The code
    it takes if it is dry (``told_dry``) follows the same proofs."""
    code, snow = day.code, day.snowfall_cm
    dry_snow = day._code_if_dry in RAIN_FOR_SNOW
    midnight = int(datetime.fromisoformat(day.date).replace(tzinfo=timezone.utc).timestamp()) - offset_s
    hours = [midnight + h * _H for h in range(24)]
    # The day and its hours may come from two runs, or two sources: the minimum does not deny an hour that is served as snow.
    never_cold = day.tmin is not None and day.tmin >= WARM_AIR_C and not any(after.get(t) in RAIN_FOR_SNOW for t in hours)
    daytime = hours[DAY_START_H:DAY_END_H]
    told = [after.get(t) for t in daytime]
    # Hours that never had snow come from another run than the day: they judge neither its snow nor its rain.
    had_snow = any(before.get(t) in RAIN_FOR_SNOW for t in daytime)
    none_left = had_snow and all(c is not None and c not in RAIN_FOR_SNOW for c in told)
    if code in RAIN_FOR_SNOW:
        if none_left:
            code = max(c for c in told if c is not None)
        elif never_cold:
            code = RAIN_FOR_SNOW[code]
    whole = all(t in after for t in hours)
    melted = whole and any(before.get(t) in RAIN_FOR_SNOW for t in hours) and not any(after[t] in RAIN_FOR_SNOW for t in hours)
    if snow and (never_cold or melted):
        snow = 0.0
    dry_melts = dry_snow and (none_left or never_cold)
    if (code, snow) == (day.code, day.snowfall_cm) and not dry_melts:
        return day
    out = day.model_copy(update={"code": code, "snowfall_cm": snow})
    return told_dry(out, told if none_left else ()) if dry_melts else out


def _codes(bundle: Mapping[str, Any]) -> dict[int, int]:
    """The code of each hour the bundle knows; an hour served whole comes first."""
    codes = {int(t): code for t, code in bundle.get("code_hours") or [] if code is not None}
    codes.update({p.time_utc: p.weather_code for p in bundle.get("hourly_all") or [] if getattr(p, "weather_code", None) is not None})
    return codes


def without_warm_snow(bundle: dict[str, Any], utc_offset_s: Optional[int] = None) -> dict[str, Any]:
    """The weather of a point without the snow of its warm hours and days; the same object when it has none.

    ``utc_offset_s``: the offset the weather was asked with. MET Norway makes its days with it, or in UTC without one, and gives none back."""
    hours = bundle.get("hourly_all") or []
    later_codes = bundle.get("code_hours") or []
    days = bundle.get("daily_10d") or []
    medium = bundle.get("medium_hours") or []
    current = bundle.get("current")
    if not (
        getattr(current, "weather_code", None) in RAIN_FOR_SNOW
        or any(getattr(p, "weather_code", None) in RAIN_FOR_SNOW for p in (*hours, *medium))
        or any(code in RAIN_FOR_SNOW for _, code in later_codes)
        or any(day.code in RAIN_FOR_SNOW or day._code_if_dry in RAIN_FOR_SNOW or day.snowfall_cm for day in days)
    ):
        return bundle
    known = _Hours(bundle)
    out = dict(bundle)
    if current is not None and current.weather_code in RAIN_FOR_SNOW:
        out["current"] = current.model_copy(update={"weather_code": rain_if_warm(current.weather_code, current.temp_c)})
    if hours:
        out["hourly_all"] = known.points(hours)
    if later_codes:
        out["code_hours"] = [(t, known.told(int(t), code, known.temps.get(int(t)))) for t, code in later_codes]
    if medium:
        out["medium_hours"] = known.points(medium)
    before, after = _codes(bundle), _codes(out)
    if days:
        offset = bundle.get("utc_offset_s")
        if offset is None:
            offset = utc_offset_s or 0
        out["daily_10d"] = [_day(day, before, after, offset) for day in days]
    return out
