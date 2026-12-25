"""Where the weather is asked from one model by its name rather than from Open-Meteo's ``best_match`` (ADR 0071).

``best_match`` is the blend Open-Meteo picks for a place when a request names no model. In the Netherlands it gave ECMWF IFS
(9 km) on our self-hosted instance, and KNMI HARMONIE-AROME (2 km) in the archive of past runs of the public API. Against the METAR
of three Dutch airports over 21 days, DWD ICON-D2 (2 km) was closer than IFS on the temperature of the current day, and KNMI's 2 km
model further than both at Schiphol (the figures and the method are in the ADR). So there, ICON-D2 is asked by its name as well, and
its values are used where it has them.

The west of Germany gets the same blend: on 49.35 <= lat < 53.79 and 2.19 <= lon < 7.66 Open-Meteo 1.8.0's ``best_match`` takes its
branch for the Netherlands and Belgium whatever the country, which on our instance gives ECMWF IFS and reads no quarter-hour model
(its four amounts of 15 minutes were the rain of the hour cut in four), while east of the line the rest of Germany gets ICON-D2. There
too ICON-D2 is asked by its name (the amendment of the ADR). What it gives:

- the current conditions and the four 15-minute rain amounts, when ICON-D2 has a current temperature;
- the days it covers whole (it has both temperatures of the day: its runs reach 48 hours, so today and tomorrow);
- the hours it covers (the hourly cloud cover of the daily part, and the detailed hours of ``compact=false``).

Anything ICON-D2 leaves unknown (the UV index, which Open-Meteo does not give for it; the days and hours after its last run) is
``best_match``'s, field by field: no value is made up, each one is a model's. ICON-D2 is never asked inside the box of PIAF, where
the Météo-France models give the weather (``in_piaf_box``); and when its answer fails, is late or has no current temperature, the
weather is ``best_match``'s as before.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Optional, TypeVar

from pydantic import BaseModel

from app.collectors.meteo_gateway import in_piaf_box
from app.models.schemas import DailyForecast, HourlyWeatherPoint
from app.services.geoindex import default_countries


@dataclass(frozen=True)
class NamedModel:
    """A model asked by its name in some countries: its Open-Meteo key, the name given in ``provider_name``, the countries
    (ISO 3166-1 alpha-2) and a box around them (degrees) that keeps the border lookup to the points it can concern."""

    key: str
    label: str
    countries: frozenset[str]
    lat: tuple[float, float]
    lon: tuple[float, float]


# The European Netherlands. The box is ours, drawn a little wider than the country; the border decides (``countries_for_point``:
# a point within about 2 km of the border, or at sea within about 25 km of the coast, belongs to the country too).
ICON_D2_NETHERLANDS = NamedModel(
    key="icon_d2",
    label="DWD ICON-D2",
    countries=frozenset({"NL"}),
    lat=(50.7, 53.7),
    lon=(3.2, 7.3),
)
# The west of Germany. The box is the branch of ``best_match`` that gives IFS there (``ForecastapiController.swift`` of Open-Meteo
# 1.8.0), so that a German point outside it, which already gets ICON-D2, is not asked twice; ``in_piaf_box`` leaves out its south,
# where the Météo-France models answer.
ICON_D2_WESTERN_GERMANY = NamedModel(
    key="icon_d2",
    label="DWD ICON-D2",
    countries=frozenset({"DE"}),
    lat=(49.35, 53.79),
    lon=(2.19, 7.66),
)
NAMED_MODELS: tuple[NamedModel, ...] = (ICON_D2_NETHERLANDS, ICON_D2_WESTERN_GERMANY)


def named_model_at(lat: float, lon: float) -> Optional[NamedModel]:
    """The model asked by its name at this position (a cell of the forecast grid), or ``None`` for ``best_match`` alone."""
    if in_piaf_box(lat, lon):
        return None
    for model in NAMED_MODELS:
        if model.lat[0] <= lat <= model.lat[1] and model.lon[0] <= lon <= model.lon[1] and _in_countries(model, lat, lon):
            return model
    return None


@lru_cache(maxsize=4096)
def _in_countries(model: NamedModel, lat: float, lon: float) -> bool:
    return any(country in model.countries for country in default_countries().countries_for_point(lat, lon))


M = TypeVar("M", bound=BaseModel)


def filled(primary: M, fallback: Optional[M]) -> M:
    """``primary`` with each field it leaves unknown (``None``) taken from ``fallback``."""
    if fallback is None:
        return primary
    missing = {name: getattr(fallback, name) for name in type(primary).model_fields if getattr(primary, name) is None}
    return primary.model_copy(update=missing) if missing else primary


def with_named_now(bundle: dict[str, Any], model: NamedModel, now: Optional[dict[str, Any]]) -> dict[str, Any]:
    """``bundle`` (``best_match``'s) with the current conditions and the 15-minute rain of ``model`` (its "now" part)."""
    if now is None:
        return bundle
    current = now.get("current")
    if current is None or current.temp_c is None:
        return bundle
    out = {**bundle, "current": filled(current, bundle.get("current")), "provider_name": f"Open-Meteo ({model.label})"}
    if now.get("rain_next_60m") is not None:
        out["rain_next_60m"] = now["rain_next_60m"]
        out["rain_next_60m_start_utc"] = now.get("rain_next_60m_start_utc")
    return out


def with_named_daily(bundle: dict[str, Any], daily: Optional[dict[str, Any]]) -> dict[str, Any]:
    """``bundle`` with the days the model covers whole and the hours of cloud cover it has (its "daily" part)."""
    if daily is None:
        return bundle
    return {
        **bundle,
        "daily_10d": named_days(bundle.get("daily_10d") or [], daily.get("daily_10d") or []),
        "hourly_cloud_cover": named_cloud_hours(bundle.get("hourly_cloud_cover") or [], daily.get("hourly_cloud_cover") or []),
    }


def named_days(days: Sequence[DailyForecast], named: Sequence[DailyForecast]) -> list[DailyForecast]:
    """Each day of ``days`` replaced by the model's when the model has both temperatures of it (a day it covers whole: Open-Meteo
    leaves a daily value unknown when the model does not reach the end of the day), completed by ``best_match``'s day."""
    whole = {day.date: day for day in named if day.tmin is not None and day.tmax is not None}
    return [filled(whole[day.date], day) if day.date in whole else day for day in days]


def named_cloud_hours(
    hours: Sequence[tuple[int, Optional[float]]], named: Sequence[tuple[int, Optional[float]]]
) -> list[tuple[int, Optional[float]]]:
    """The hourly cloud cover: the model's where it has a value, ``best_match``'s for the other hours."""
    known = {epoch: cover for epoch, cover in named if cover is not None}
    return [(epoch, known.get(epoch, cover)) for epoch, cover in hours]


def named_hours(hours: Sequence[HourlyWeatherPoint], named: Sequence[HourlyWeatherPoint]) -> list[HourlyWeatherPoint]:
    """The detailed hours: the model's hour where it has a temperature, completed by ``best_match``'s hour; ``best_match``'s after."""
    known = {point.time_utc: point for point in named if point.temp_c is not None}
    return [filled(known[point.time_utc], point) if point.time_utc in known else point for point in hours]
