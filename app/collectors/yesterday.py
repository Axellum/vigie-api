"""The warmest hour of today against yesterday's, 8:00 to 20:00 local time (ADR 0141).

Both days are read in one answer of one source, at one place and one altitude: yesterday is the hours the models have already
calculated, not the measure of a station, whose own offset would be told as a change of weather.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from app.models.schemas import ComparedWithYesterday, HourlyWeatherPoint

FROM_H = 8
TO_H = 20
# Worth a mention from "3 degrees" written, a whole figure: 2.5 deg C.
NOTABLE_C = 2.5
_H = 3600
# At 23:00, 0:00 of the day before is 47 hours back; one more for the hour in progress.
ASKED_PAST_HOURS = 48
# At midnight, 23:00 is 23 hours ahead; the hourly part of Open-Meteo is kept 6 hours.
KEPT_AHEAD_HOURS = 30


def with_day_temps(series: Mapping[str, Any], now_s: float, past_hours: int) -> dict[str, Any]:
    """``series`` (``OpenMeteoCollector.parse_hourly``) with its temperatures around now apart, as ``day_temps``
    (``(UTC epoch, degrees C)``), and its ``hourly_all`` cut to the ``past_hours`` it always had. A series that does not hold ``now_s`` is not cut."""
    points = [p for p in series.get("hourly_all") or [] if isinstance(p, HourlyWeatherPoint)]
    if not points or not points[0].time_utc <= now_s <= points[-1].time_utc:
        return {**series, "day_temps": []}
    now_hour = int(now_s) // _H * _H
    return {
        **series,
        "hourly_all": [p for p in points if p.time_utc >= now_hour - past_hours * _H],
        "day_temps": [(p.time_utc, p.temp_c) for p in points if p.temp_c is not None and p.time_utc < now_hour + KEPT_AHEAD_HOURS * _H],
    }


def compared_with_yesterday(bundle: Optional[Mapping[str, Any]], now_s: float) -> Optional[ComparedWithYesterday]:
    """What ``/v1/point`` says of today against yesterday; ``None`` when an hour of either day is unknown between 8:00 and 20:00."""
    offset = (bundle or {}).get("utc_offset_s")
    if not bundle or offset is None:
        return None
    temps = {int(t): float(c) for t, c in bundle.get("day_temps") or []}
    today = datetime.fromtimestamp(now_s + offset, tz=timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    def hours(day: datetime) -> list[Optional[float]]:
        midnight = int(day.timestamp()) - offset
        return [temps.get(midnight + h * _H) for h in range(24)]

    def warmest(day: list[Optional[float]]) -> Optional[float]:
        compared = day[FROM_H : TO_H + 1]
        known = [c for c in compared if c is not None]
        return max(known) if len(known) == len(compared) else None

    hours_today, hours_yesterday = hours(today), hours(today - timedelta(days=1))
    of_today, of_yesterday = warmest(hours_today), warmest(hours_yesterday)
    if of_today is None or of_yesterday is None:
        return None
    difference = round(of_today - of_yesterday, 1)
    return ComparedWithYesterday(
        date=today.date().isoformat(),
        until_utc=int(today.timestamp()) - offset + TO_H * _H,
        today_max_c=of_today,
        yesterday_max_c=of_yesterday,
        difference_c=difference,
        notable=abs(difference) >= NOTABLE_C,
        today_hours_c=hours_today,
        yesterday_hours_c=hours_yesterday,
    )
