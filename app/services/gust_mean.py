"""The gusts of tomorrow and of the day after it in France, told by three models (ADR 0145). Off by default.

The mean of Météo-France's models, ECMWF's and ICON-EU is nearer to what is measured, but it flattens the strong gusts. Two steps give them back:

- **the stretch**: the mean goes through a curve (``app/data/gust-stretch.json``) that gives it as many strong gusts as the forecast served until
  then. The curves compare forecasts only, never a measure, and they are frozen;
- **the guard**: a strong gust that Météo-France's models announce is **never lowered**. From ``STRONG`` on, what is told is the higher of the two.

What changes: the gusts of the two days (local), in the hours and in the ``gust_max`` of the days, which is the highest of their hours. A gust is never
told below the wind of its hour. At both ends the passage takes ``SEAM_FADE_HOURS`` hours, inside the two days: the hours around them do not move.

**Not the third day**: what is served there is not always Météo-France's (``best_match`` after 72 hours), so the guard would let a strong gust go down.
The wind itself does not change either: its strongest value of the day was no better in the trial.

**Both days in full, or nothing changes**, as for the direction (``app/services/wind_direction_mean.py``), whose read of the models serves both. With
one of the two other models missing, the mean of the two left goes through the same curves (ADR 0147).
Today, the places out of France and an altitude asked by the caller stay as they are. The warnings of the weather services do not come from here.
"""

from __future__ import annotations

import json
import os
from bisect import bisect_right
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.attribution import credit_text, merge_credits
from app.collectors.gust_floor import gust_over_wind
from app.collectors.weather import SEAM_FADE_HOURS
from app.models.schemas import DailyForecast, HourlyWeatherPoint
from app.services.means_told import SERVED, means_told, step_of
from app.services.wind_direction_mean import WORLD, WindsOfModels, hours_of_days

ENV_FLAG = "VIGIE_GUST_MEAN"
CURVES_PATH = Path(__file__).resolve().parent.parent / "data" / "gust-stretch.json"
#: Tomorrow and the day after it.
DAYS = 2
#: What Météo-France's models say (km/h) from which the guard starts, and from which nothing is lowered any more.
STRONG_KMH = (30.0, 40.0)
_H = 3600
_HOURS_A_DAY = 24
Curve = tuple[Sequence[float], Sequence[float]]  # quantiles of the mean, quantiles of the forecast served (km/h)


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


def _read_curves(path: Path = CURVES_PATH) -> tuple[Curve, ...]:
    """That of tomorrow, then that of the day after it."""
    curves = json.loads(path.read_text(encoding="utf-8"))["curves"]
    return tuple((mean, served) for mean, served in (curves[str(day)] for day in range(1, DAYS + 1)))


CURVES = _read_curves()


def stretch(curve: Curve, kmh: float) -> float:
    """``kmh`` of the mean at the same rank among the gusts of the forecast served; beyond the last point, as far from it as at that point."""
    mean, served = curve
    if kmh >= mean[-1]:
        return kmh + served[-1] - mean[-1]
    k = bisect_right(mean, kmh)
    if k == 0:
        return served[0]
    share = (kmh - mean[k - 1]) / (mean[k] - mean[k - 1])
    return served[k - 1] + share * (served[k] - served[k - 1])


def guarded(own: float, told: float) -> float:
    """``told``, but never below ``own`` (Météo-France's) from the second bound of ``STRONG_KMH`` on, and less and less so down to the first."""
    low, high = STRONG_KMH
    strong = min(1.0, max(0.0, (own - low) / (high - low)))
    return max(own, told) * strong + told * (1.0 - strong)


def with_mean_gusts(
    bundle: dict[str, Any], forecast: Optional[WindsOfModels], french_hours: Sequence[Any], now_s: float, *, counted: bool = True
) -> dict[str, Any]:
    """``bundle`` (a point of France, every part of its hours set) with the gusts of the two days told by the three models, on the hours, the steps
    of three hours and the days; the bundle itself when there is nothing to change.

    ``french_hours``: the hours of Météo-France's models as the gateway gave them. ``counted``: as for the direction (``with_mean_direction``)."""
    offset = bundle.get("utc_offset_s")
    if forecast is None or offset is None:
        return bundle
    hours = hours_of_days(now_s, offset)[: DAYS * _HOURS_A_DAY]
    french = {
        p.time_utc: (p.wind_gust_kmh, p.wind_kmh)
        for p in french_hours
        if isinstance(p, HourlyWeatherPoint) and p.wind_kmh is not None and p.wind_gust_kmh is not None
    }
    others = [gusts for gusts in (forecast.gusts_of(model, hours) for model in WORLD) if gusts is not None]
    if not others or any(t not in french for t in hours):
        if counted:
            means_told.note("gusts", SERVED)
        return bundle
    if counted:
        means_told.note("gusts", step_of(len(others), len(WORLD)), forecast.read_at)

    told: dict[int, float] = {}
    for k, t in enumerate(hours):
        own, wind = french[t]
        mean = (own + sum(gusts[k] for gusts in others)) / (1 + len(others))
        full = guarded(own, stretch(CURVES[k // _HOURS_A_DAY], mean))
        share = min(1.0, (k + 1) / SEAM_FADE_HOURS, (len(hours) - k) / SEAM_FADE_HOURS)
        told[t] = max(round(own + (full - own) * share, 1), wind)

    highest: dict[str, float] = {}
    for start in range(hours.start, hours.stop, _HOURS_A_DAY * _H):
        date = datetime.fromtimestamp(start + offset, tz=timezone.utc).date().isoformat()
        highest[date] = max(told[t] for t in range(start, start + _HOURS_A_DAY * _H, _H))

    out = {
        **bundle,
        "daily_10d": [
            day.model_copy(update={"gust_max": gust_over_wind(highest[day.date], day.wind_max)})
            if isinstance(day, DailyForecast) and day.date in highest
            else day
            for day in bundle.get("daily_10d") or []
        ],
        "attribution": merge_credits(bundle.get("attribution"), credit_text("gusts_of_several_models")),
    }
    # Not the steps of three hours: ``hourly_all`` has every hour of the two days, but for the last one after midnight, which is then ``best_match``'s.
    out["hourly_all"] = [
        point.model_copy(update={"wind_gust_kmh": told[point.time_utc]})
        if isinstance(point, HourlyWeatherPoint) and point.time_utc in told
        else point
        for point in bundle.get("hourly_all") or []
    ]
    return out
