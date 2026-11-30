"""The official tide predictions of national services, for ``GET /v1/tides`` (ADR 0073).

Where a national service publishes its own tide prediction under an open licence, ``GET /v1/tides`` can serve it in place of the
model of ADR 0015: Kartverket for a position of the Norwegian coast, NOAA CO-OPS at its harmonic prediction stations. Each service is
a collector; each answers the same shape (``OfficialTide``): the predicted heights at the service's own step and its own high and
low waters, against the reference it names, for a fixed window around the day it was asked.

What every service keeps:

- **The service's own words**: a height, a time or a high or low water the service did not send is not there; nothing is
  converted but the unit (to metres). The window is the one asked of the service, never extended by the model.
- **One read a day for a place**: the window is fixed for a UTC day (from the day before to ``WINDOW_DAYS_AFTER`` days after), so
  that the number of days asked of ``GET /v1/tides`` is not in a cache key; a place the service does not cover is remembered for
  the day too.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

DAY_S = 86_400
# The window read for a place: from the start of the UTC day before to WINDOW_DAYS_AFTER days after the start of the day. ``GET
# /v1/tides`` asks at most 7 days from now (rounded down to the hour), and its high and low waters need the tide before the first.
WINDOW_DAYS_BEFORE = 1
WINDOW_DAYS_AFTER = 9


class OfficialTide(NamedTuple):
    """A service's tide prediction for a place, as it published it."""

    source: str  # the credit key of the service
    place_lat: float  # where the prediction is for: the position asked of Kartverket, the station of CO-OPS
    place_lon: float
    station_id: Optional[str]  # the service's own station the prediction comes from
    station_name: Optional[str]
    datum: str  # the reference of the heights, as the service names it
    step_s: int  # the step of ``heights``
    heights: tuple[tuple[int, float], ...]  # (UTC epoch seconds, metres), in time order
    extremes: tuple[tuple[int, str, float], ...]  # (UTC epoch seconds, "high" or "low", metres), in time order
    note: Optional[str] = None  # what the service says of the prediction (its method, its quality), in its words


class NotCovered(NamedTuple):
    """The service publishes no prediction for this place, in its words when it gave some."""

    source: str
    reason: str


def until_tomorrow(now_unix: float) -> float:
    """Seconds until the next UTC day, when the window moves (at least a minute)."""
    return max(60.0, (int(now_unix // DAY_S) + 1) * DAY_S - now_unix)


def window(now_unix: float) -> tuple[int, int]:
    """The fixed window read on the UTC day of ``now_unix``: (first second, last second)."""
    day = int(now_unix // DAY_S) * DAY_S
    return day - WINDOW_DAYS_BEFORE * DAY_S, day + WINDOW_DAYS_AFTER * DAY_S
