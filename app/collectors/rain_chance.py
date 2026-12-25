"""The chance of rain of a point in France: the European ensemble's, asked by its name (ADR 0119).

``precipitation_probability`` of Open-Meteo is the share of the members of one ensemble with at least 0.1 mm in the hour. Asked without
a model (``best_match``), our own instance answered with the 51 members of ECMWF for most of France and with the 31 members of NOAA's
GEFS along the Atlantic coast and in the south (13 of 92 stations of Météo-France, Brest and Biarritz among the towns), where the two
were compared: with as much rain found one to five days ahead, 47 % of the American alarms were false and 40 % of the European ones (the
figures, their limits and the method are in the ADR). Its values also stopped after about ten days, where ECMWF's cover the fourteen.

So inside the box where the Météo-France models give the weather, the chance is asked of ``ecmwf_ifs025`` as well, in a small request of
its own, and set on the answer of ``best_match`` before it is read. Nothing else of that answer changes. Only our own instance is asked,
never the public API: an install without one keeps ``best_match``'s chance, and so does a read that fails or an hour ECMWF does not have.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.collectors.meteo_gateway import in_piaf_box

# The key under which Open-Meteo gives the chance computed from ECMWF's ensemble (the values of this model alone, not an ensemble API).
RAIN_CHANCE_MODEL = "ecmwf_ifs025"

# The part of the forecast that carries a chance of rain -> (block of the answer, its variable).
_CHANCE_OF_PART: dict[str, tuple[str, str]] = {
    "daily": ("daily", "precipitation_probability_max"),
    "hourly": ("hourly", "precipitation_probability"),
}
# What the request of a part says of the place and of the days it covers: asked the same, so that the times of both answers are the same.
# Not ``elevation``: a chance of rain is not corrected for the altitude, and every altitude asked at a place then gets the same one.
_KEPT_PARAMS = ("latitude", "longitude", "timezone", "forecast_days", "past_hours")


def asks_rain_chance(part: str, lat: float, lon: float) -> bool:
    """Whether the chance of rain of this part is ECMWF's at this position."""
    return part in _CHANCE_OF_PART and in_piaf_box(lat, lon)


def rain_chance_params(part: str, params: Mapping[str, str]) -> dict[str, str]:
    """The request of the chance alone, for the place and the days of ``params`` (the request of ``part``)."""
    block, variable = _CHANCE_OF_PART[part]
    asked = {name: params[name] for name in _KEPT_PARAMS if name in params}
    if part == "hourly" and "forecast_hours" in params:
        asked["forecast_hours"] = params["forecast_hours"]
    return {**asked, "models": RAIN_CHANCE_MODEL, block: variable}


def with_rain_chance(part: str, payload: dict[str, Any], chance: Any) -> dict[str, Any]:
    """``payload`` (``best_match``'s answer) with the chance of rain of ``chance`` (ECMWF's answer) at each time it has a value for.

    Joined by time, never by position. ``payload`` itself is returned when there is nothing to set."""
    block, variable = _CHANCE_OF_PART[part]
    ours = payload.get(block)
    theirs = chance.get(block) if isinstance(chance, dict) else None
    if not isinstance(ours, dict) or not isinstance(theirs, dict):
        return payload
    if payload.get("utc_offset_seconds") != chance.get("utc_offset_seconds"):  # local times that would not be the same hours
        return payload
    known = {
        time: value
        for time, value in zip(theirs.get("time") or [], theirs.get(variable) or [], strict=False)
        if isinstance(value, (int, float)) and not isinstance(value, bool)
    }
    times = ours.get("time")
    if not known or not isinstance(times, list):
        return payload
    before = ours.get(variable) or []
    values = [known.get(time, before[idx] if idx < len(before) else None) for idx, time in enumerate(times)]
    return {**payload, block: {**ours, variable: values}}
