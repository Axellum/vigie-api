"""The rain of the night that follows a day, 20:00 to 8:00 local time (ADR 0128).

The weather code of a day is that of its daytime (ADR 0127): a strong rain of the night no longer shows in its icon. This says it apart.
It is worked out from the hours served in the same answer (``rain_hourly`` and ``code_hourly``), so that both always agree.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Optional

from app.models.schemas import CodeHourly, DailyForecast, NightRain, RainHourly

NIGHT_START_H = 20
NIGHT_HOURS = 12
HEAVY_HOUR_MM = 2.5
HEAVY_NIGHT_MM = 10.0
LAST_DAY = 5  # the days after today the rule was scored on
_H = 3600
_SNOW_CODES = frozenset({71, 73, 75, 77, 85, 86})


def _night_rain(date: str, offset_s: int, now_s: float, rain: RainHourly, codes: Optional[CodeHourly]) -> Optional[NightRain]:
    midnight = int(datetime.fromisoformat(date).replace(tzinfo=timezone.utc).timestamp()) - offset_s
    start = midnight + NIGHT_START_H * _H
    end = start + NIGHT_HOURS * _H
    # The series starts at its first known hour: a hole before it is not a dry hour.
    if now_s >= end or rain.start_utc > max(start, now_s) or rain.start_utc + len(rain.mm_per_step) * _H < end:
        return None
    of_code = dict(zip(range(codes.start_utc, codes.start_utc + len(codes.code) * _H, _H), codes.code, strict=True)) if codes else {}
    hours: list[float] = []
    for i, mm in enumerate(rain.mm_per_step):
        t = rain.start_utc + i * _H
        if not start <= t < end:
            continue
        if mm is None:
            return None
        hours.append(0.0 if of_code.get(t) in _SNOW_CODES else mm)
    # Judged on the figures told: "2.5 mm" and "not heavy" never stand side by side.
    total, peak = round(sum(hours), 1), round(max(hours), 1)
    return NightRain(rain_mm=total, peak_mm_h=peak, heavy=peak >= HEAVY_HOUR_MM or total >= HEAVY_NIGHT_MM)


def with_night_rain(
    days: Sequence[Any], offset_s: Optional[int], now_s: float, rain: Optional[RainHourly], codes: Optional[CodeHourly]
) -> list[Any]:
    """``days`` with the rain of the night after each, from today to the fifth day after it; unknown when an hour of it is.

    The series starts at the hour in progress: once the night has begun, what is left of it is told."""
    if offset_s is None or rain is None:
        return list(days)
    today = datetime.fromtimestamp(now_s + offset_s, tz=timezone.utc).date()
    out = []
    for day in days:
        if isinstance(day, DailyForecast) and 0 <= (datetime.fromisoformat(day.date).date() - today).days <= LAST_DAY:
            day = day.model_copy(update={"night_rain": _night_rain(day.date, offset_s, now_s, rain, codes)})
        out.append(day)
    return out
