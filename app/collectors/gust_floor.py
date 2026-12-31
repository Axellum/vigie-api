"""A gust is never told below the wind of its time (ADR 0080, amended on 2026-12-31).

The two values of an hour do not cover the same time: the wind is that of the instant the hour starts, the gust is the strongest of the hour that
follows. When the wind drops at once behind a front, the model has a gust of the hour below the wind of its start: "wind 49 km/h, gusts 39" was told,
which cannot be. A model can also give the two so at one time. The wind blew that hard at the start of the hour: the gust is told at least as strong.
"""

from __future__ import annotations

from typing import Optional


def gust_over_wind(gust_kmh: Optional[float], wind_kmh: Optional[float]) -> Optional[float]:
    """``gust_kmh``, or ``wind_kmh`` when it is stronger. An unknown gust stays unknown: the wind does not stand for it."""
    return gust_kmh if gust_kmh is None or wind_kmh is None else max(gust_kmh, wind_kmh)
