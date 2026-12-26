"""The weather code of a day: the most severe of its daytime hours, 8:00 to 20:00 local time (ADR 0127).

The most severe code of the 24 hours, which Open-Meteo gives, shows rain for a day whose only rain falls at 3:00. The hours of the
night keep their own codes in the hourly series, and the rain total of the day still counts them.

An hour is named by its start here (ADR 0080): the daytime is the twelve hours that start from 8:00 to 19:00.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from app.collectors.base import optional_float

DAY_START_H = 8
DAY_END_H = 20
DAYTIME = slice(DAY_START_H, DAY_END_H)
_HOURS = DAY_END_H - DAY_START_H


def is_daytime(local: datetime) -> bool:
    """Whether the local time ``local`` is from 8:00 to 20:00."""
    return DAY_START_H <= local.hour < DAY_END_H


def daytime_codes(times: Iterable[Any], codes: Iterable[Any]) -> dict[str, int]:
    """The code of each local day (``YYYY-MM-DD``) of an Open-Meteo ``hourly`` block: ``times`` are local, and a code is that of the hour
    that ENDS at its time. A day that lacks one of its twelve hours is left out: the missing one could be the worst."""
    found: dict[str, dict[int, int]] = {}
    for stamp, value in zip(times, codes, strict=False):
        code = optional_float(value)
        if code is None or not 0 <= code <= 99:
            continue
        try:
            start = datetime.fromisoformat(str(stamp)) - timedelta(hours=1)
        except ValueError:
            continue
        if is_daytime(start):
            found.setdefault(start.date().isoformat(), {})[start.hour] = int(code)
    return {day: max(hours.values()) for day, hours in found.items() if len(hours) == _HOURS}
