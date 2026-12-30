"""The hours of a forecast that has only one value every three or six hours, drawn through the lowest and the highest of each step (ADR 0150).

Far ahead a model gives the temperature every three hours, then every six (ECMWF IFS: after 90 and after 144 hours). Open-Meteo draws a curve
between these values, and it misses the warmest of an afternoon and the coldest of a dawn that fall between two of them. The model says them
beside, as the highest and the lowest of each step, and Open-Meteo gives them for each hour of the step (``temperature_2m_max``,
``temperature_2m_min``): the hour written ``t`` has those of the step that ends at ``t`` or after it.

Here the hours inside a step are moved so that the curve goes through both, at the hour where it was already the highest (the lowest); the hours
that the model gives, at the ends of the steps, are never moved. Nothing is moved where the forecast has every hour.

The days of Open-Meteo (``temperature_2m_max`` of ``daily``) are not used for this: they take the highest of the hours written in the day, and the
first of these is of a step that began the evening before. A day could have the highest of the day before it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

#: The hours, asked of our own instance only: the public API may not know them, and a part is asked of it when ours is silent.
EXTREMES_OF_STEPS = "temperature_2m_max,temperature_2m_min"
#: The days before are told by the hours of finer models, or are being judged as they are (ADR 0129, ADR 0146).
FIRST_DAY = 6
#: A value of the model may be this far out of the lowest and the highest of the step that it ends: up to 0.8 °C on some coasts. Further in two
#: steps: the extremes are of another run, one being published. They are found so in 999 places of 1,000 in France.
OF_ANOTHER_RUN_C = 1.0
#: A day is told by its hours when at least this many are of steps: the model can begin them in the middle of a day.
WHOLE_DAY_H = 18
_H = 3600
_STEPS_H = (6, 3)
_ENOUGH_C = 0.05


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _steps(start: int, lows: Sequence[Any], highs: Sequence[Any], first: int) -> list[tuple[int, int]]:
    """The steps ``(index of the hour where it begins, hours)`` from the time ``first`` on. ``start``: the time of the first hour. A step is one
    when its hours all have the same lowest and the same highest: hour by hour, only a flat temperature does, and nothing moves it. A half of
    a step of six hours is not one of three, whether its other half is the same, unknown or beyond the end of the series: ``first`` is a midnight of
    the place, which can be in the middle of six hours of UTC."""

    def one(begin: int, hours: int) -> bool:
        whole = begin - (start // _H + begin) % 6  # the six hours that hold it
        if (start // _H + begin) % hours or whole + 6 >= len(highs) or not all(_finite(v) for of in (lows, highs) for v in of[max(0, whole + 1) : whole + 7]):
            return False
        if hours == 3 and same(max(0, whole + 1), whole + 7):
            return False
        return same(begin + 1, begin + hours + 1)

    def same(since: int, until: int) -> bool:
        return all(len(set(values[since:until])) == 1 for values in (lows, highs))

    out = []
    begin = max(0, -(-(first - start) // _H))
    while begin < len(highs):
        hours = next((h for h in _STEPS_H if one(begin, h)), 0)
        if hours:
            out.append((begin, hours))
        begin += hours or 1
    return out


def _through(curve: list[float], highest: float, kept: int = 0) -> tuple[list[float], int]:
    """The hours of a step, both ends included, with their highest at ``highest`` inside it, unless an end is above; and the hour of this highest.
    The hour ``kept`` does not move."""
    last = len(curve) - 1
    inside = range(1, last)
    top = max((k for k in inside if k != kept), key=lambda k: curve[k])
    if highest - max(curve) > _ENOUGH_C:
        left, right = (kept if 0 < kept < top else 0), (kept if kept > top else last)
        up = highest - curve[top]
        # From nothing at the ends to the whole at the hour of the highest, without a corner there.
        near = {k: (k - left) / (top - left) if k <= top else (right - k) / (right - top) for k in range(left, right + 1)}
        curve = [c + up * math.sin(math.pi / 2 * near.get(k, 0.0)) ** 2 for k, c in enumerate(curve)]
    limit = max(highest, curve[0], curve[-1])
    return [curve[0], *(min(curve[k], limit) for k in inside), curve[-1]], top


def _told(start: int, hours: Sequence[Any], lows: Sequence[Any], highs: Sequence[Any], first: int) -> list[tuple[int, int]]:
    """The steps of ``_steps`` whose hours are all known and whose extremes are theirs. One that is not is left as it is: where the model ends and
    another goes on. Two: the extremes and the hours are of two runs, and none is told."""
    steps = [(b, n) for b, n in _steps(start, lows, highs, first) if all(_finite(c) for c in hours[b : b + n + 1])]
    of_them = [(b, n) for b, n in steps if lows[b + n] - OF_ANOTHER_RUN_C <= hours[b + n] <= highs[b + n] + OF_ANOTHER_RUN_C]
    return of_them if len(steps) - len(of_them) < 2 else []


def through_extremes(start: int, hours: Sequence[Any], lows: Any, highs: Any, first: int) -> dict[int, float]:
    """The hours to change, by index in ``hours`` (one an hour from the time ``start``), none before the time ``first``. Empty when there is
    nothing to change, or when the extremes are not those of these hours."""
    if start % _H or not isinstance(lows, (list, tuple)) or not isinstance(highs, (list, tuple)) or not len(lows) == len(highs) == len(hours):
        return {}
    out: dict[int, float] = {}
    for begin, count in _told(start, hours, lows, highs, first):
        end = begin + count
        curve = list(hours[begin : end + 1])
        low, high = lows[end], highs[end]
        curve_up, top = _through(curve, high)
        moved = [-c for c in _through([-c for c in curve_up], -low, top)[0]]
        out |= {begin + k: moved[k] for k in range(1, count) if abs(moved[k] - curve[k]) >= _ENOUGH_C}
    return out


def first_hour_moved(now_s: float, offset_s: float) -> int:
    """The midnight of ``FIRST_DAY``, in the time of the place."""
    return int((now_s + offset_s) // 86400 + FIRST_DAY) * 86400 - int(offset_s)


def with_hours_through_extremes(payload: Any, now_s: float, models: Sequence[str] = ("",)) -> Any:
    """An answer of Open-Meteo with the hours of ``temperature_2m`` of each of ``models`` (``""``: the one asked, without a name) through the
    extremes of their steps; ``payload`` itself when nothing changes. The answer given is not modified. Of the one without a name, the felt
    temperature moves by as much, and the dew point is never above the temperature (as in ``temperature_mean_served.py``)."""
    hourly = payload.get("hourly") if isinstance(payload, Mapping) else None
    offset = payload.get("utc_offset_seconds") if isinstance(payload, Mapping) else None
    times = hourly.get("time") if isinstance(hourly, Mapping) else None
    if not isinstance(hourly, Mapping) or not _finite(offset) or not isinstance(times, list) or not times:
        return payload
    try:
        first, last = (int(datetime.fromisoformat(str(t)).replace(tzinfo=timezone.utc).timestamp()) - int(offset) for t in (times[0], times[-1]))
    except ValueError:
        return payload
    if last - first != (len(times) - 1) * _H:
        return payload
    changed: dict[str, list[Any]] = {}
    for model in models:
        name = f"temperature_2m_{model}" if model else "temperature_2m"
        hours, lows, highs = (hourly.get(key) for key in (name, *(f"temperature_2m_{which}{'_' * bool(model)}{model}" for which in ("min", "max"))))
        if isinstance(hours, list) and len(hours) == len(times):
            moved = through_extremes(first, hours, lows, highs, first_hour_moved(now_s, offset))
            if moved:
                changed[name] = [moved.get(k, c) for k, c in enumerate(hours)]
                felt, dew = (hourly.get(key) if not model else None for key in ("apparent_temperature", "dew_point_2m"))
                if isinstance(felt, list) and len(felt) == len(times):
                    changed["apparent_temperature"] = [f + moved[k] - hours[k] if k in moved and _finite(f) else f for k, f in enumerate(felt)]
                if isinstance(dew, list) and len(dew) == len(times):
                    changed["dew_point_2m"] = [min(d, moved[k]) if k in moved and _finite(d) else d for k, d in enumerate(dew)]
    return {**payload, "hourly": {**hourly, **changed}} if changed else payload


def extremes_of_days(payload: Any, now_s: float) -> dict[str, tuple[float, float]]:
    """The lowest and the highest of the 24 hours of each day of ``payload`` from ``FIRST_DAY`` on, by local date, where the forecast gives
    steps and not hours; ``payload`` is an answer whose hours were moved already (``with_hours_through_extremes``)."""
    hourly = payload.get("hourly") if isinstance(payload, Mapping) else None
    offset = payload.get("utc_offset_seconds") if isinstance(payload, Mapping) else None
    if not isinstance(hourly, Mapping) or not _finite(offset):
        return {}
    times, hours, lows, highs = (hourly.get(k) for k in ("time", "temperature_2m", "temperature_2m_min", "temperature_2m_max"))
    if not all(isinstance(v, list) and len(v) == len(times) for v in (times, hours, lows, highs)) or not times:
        return {}
    try:
        first = int(datetime.fromisoformat(str(times[0])).replace(tzinfo=timezone.utc).timestamp()) - int(offset)
    except ValueError:
        return {}
    in_steps = {
        k for b, n in ([] if first % _H else _told(first, hours, lows, highs, first_hour_moved(now_s, offset))) for k in range(b + 1, b + n + 1)
    }
    by_date: dict[str, list[int]] = {}
    for k, time in enumerate(times):
        by_date.setdefault(str(time)[:10], []).append(k)
    return {
        day: (min(hours[k] for k in of_day), max(hours[k] for k in of_day))
        for day, of_day in by_date.items()
        if len(of_day) >= 23 and len(in_steps.intersection(of_day)) >= WHOLE_DAY_H and all(_finite(hours[k]) for k in of_day)
    }
