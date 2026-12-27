"""No rain drawn on a dry hour: the weather code of an hour follows its amount of rain (ADR 0127, amended on 2026-12-27).

The code and the amount of an hour come side by side from the source and do not always agree: "light drizzle" (51) beside 0.0 mm. Every
client draws the icon from the code and writes "dry" from the amount, so that one line said both. The amount decides, as in ADR 0125: under
0.1 mm, the least a gauge tells, a code of drizzle or rain becomes that of the clouds. Snow, freezing rain and thunder keep theirs: a trace
of them matters, and the amount says little of it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Optional

from app.collectors.base import optional_float
from app.collectors.day_code import is_daytime
from app.models.schemas import DailyForecast, HourlyWeatherPoint

RAIN_CODES = frozenset({51, 53, 55, 61, 63, 65, 80, 81, 82})
SEEN_MM = 0.1
#: The clients say a day dry under this amount, with less than one chance in two of rain (or a chance that is not known).
DRY_DAY_MM = 0.5
LIKELY_PCT = 50
#: From this cover on the sky is overcast.
OVERCAST_PCT = 80


def sky_code(cover_pct: float) -> int:
    """The WMO code of a sky by its cloud cover, at the limits of Open-Meteo, which the codes that are served already follow."""
    return 0 if cover_pct < 20 else 1 if cover_pct < 50 else 2 if cover_pct < OVERCAST_PCT else 3


def code_of(code: Optional[int], mm: Optional[float], cloud_pct: Optional[float]) -> Optional[int]:
    """``code``, or that of the clouds at the end of the hour (overcast when they are unknown) when it tells rain in an hour known dry."""
    if code not in RAIN_CODES or mm is None or mm >= SEEN_MM:
        return code
    return 3 if cloud_pct is None else sky_code(cloud_pct)


def codes_of_block(hourly: dict[str, Any], dry: Sequence[bool] = ()) -> list[Any]:
    """The ``weather_code`` of an Open-Meteo ``hourly`` block, each row through ``code_of``: its code and its amount are those of the
    hour that ENDS at its time, and the clouds of a dry code are the ones of that end too. ``dry``: the rows known dry without an amount."""
    codes = hourly.get("weather_code") or []
    rain, clouds = hourly.get("precipitation") or [], hourly.get("cloud_cover") or []
    out: list[Any] = []
    for i, value in enumerate(codes):
        code = optional_float(value)
        mm = optional_float(rain[i]) if i < len(rain) else None
        if mm is not None and mm < -0.5:  # ``ROUNDING`` of weather.py: it cannot be true, the amount is unknown
            mm = None
        if mm is None and i < len(dry) and dry[i]:
            mm = 0.0
        cloud = optional_float(clouds[i]) if i < len(clouds) else None
        out.append(value if code is None else code_of(int(code), mm, cloud))
    return out


def with_dry_days(bundle: dict[str, Any]) -> dict[str, Any]:
    """``bundle`` with no rain in the code of a day the clients say dry: its code is then the most severe of the skies without rain of its
    daytime, overcast when none is known. The bundle, which the caches share, is never changed: a copy is, or the very same object."""
    days = list(bundle.get("daily_10d") or [])
    dry = [
        i
        for i, day in enumerate(days)
        if isinstance(day, DailyForecast)
        and day.code in RAIN_CODES
        and day.rain_mm is not None
        and day.rain_mm < DRY_DAY_MM
        and (day.rain_probability_pct is None or day.rain_probability_pct < LIKELY_PCT)
    ]
    if not dry:
        return bundle
    skies: dict[str, int] = {}
    offset = bundle.get("utc_offset_s")
    if offset is not None:
        hours = [(p.time_utc, p.weather_code) for p in bundle.get("hourly_all") or [] if isinstance(p, HourlyWeatherPoint)]
        for time_utc, code in [*(bundle.get("code_hours") or []), *hours]:
            local = datetime.fromtimestamp(time_utc + offset, tz=timezone.utc)
            if code is not None and code < 51 and is_daytime(local):
                date = local.date().isoformat()
                skies[date] = max(skies.get(date, 0), code)
    for i in dry:
        days[i] = days[i].model_copy(update={"code": skies.get(days[i].date, 3)})
    return {**bundle, "daily_10d": days}
