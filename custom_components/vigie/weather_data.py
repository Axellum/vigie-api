"""The weather of the place and what the dashboard card shows (option "Weather and card", ADR 0042 of the API).

One coordinator reads ``/v1/point`` (the full answer, with the sea) every 10 minutes, and the rain of now every 5 minutes
(``/v1/rain/soon``, just after each radar image: ``with_rain_of_now``). At the same reads, and far less often, it
reads the tide (``/v1/tides``; 404 inland, then nothing is asked again for hours), the normals of the month
(``/v1/climate/normals``; France and its overseas territories only) and, where the normals exist, the wind measured by the
nearest Météo-France station (``/v1/stations/wind``) and the forest fire danger of the department (``/v1/forest-fire``, every
hour; Météo-France publishes it from June to September). The spots and their verdicts are read when the card asks for them
(``/v1/surf/spots``, ``/v1/activities/{spot}``), and kept for a while. So are the beaches of the card's Sea page: the forecast
of the spot (``/v1/surf/spots/{spot}``), the water at its cell (``/v1/point`` with the sea) and its monitored bathing site
(``/v1/sea/places``); and the stations of the card's Mountain page: the weather at their top and at their base
(``/v1/point?elevation=``) and their avalanche bulletin (``/v1/avalanches``); and the card's Map page: every spot with its
verdicts and the figures of its hour (``/v1/activities/overview``, ``/v1/surf/overview``) and the places of the French coast
(``/v1/sea/places``, the whole catalogue); and the card's Place page: the known risks of the place (``/v1/risks/place``, every
day) and the rivers and groundwater near it (``/v1/water/levels``, every 15 minutes); and, everywhere, every 3 hours, the
next solar eclipse the place sees (``/v1/sky/eclipses``, then ``/v1/sky/eclipses/{date}``). Each is trimmed to what its page draws.

Nothing here makes up a weather value: what the API did not give stays unknown. The few numbers worked out here (a sum of the
rain steps of the next hour, the strongest gust among the next hours, the next high water) are read from the answer as it is,
and their attributes say which part of it they come from.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import time
import unicodedata
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from astral import Observer
from astral.sun import elevation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CutRetry, VigieClient, VigieError, VigieNotFoundError, later
from .const import (
    ACTIVITIES_KEEP,
    ACTIVITIES_REFRESH,
    BATHING_ASK_KM,
    BATHING_NEAR_KM,
    BATHING_REFRESH,
    BEACH_HOURS,
    BEACH_OUTLOOK_HOURS,
    BEACH_REFRESH,
    BEACH_WEATHER_DAYS,
    BEACH_WEATHER_HOURS,
    CLIMATE_RECENT_KEEP,
    CLIMATE_RECENT_REFRESH,
    DOMAIN,
    ECLIPSE_KEEP,
    ECLIPSE_REFRESH,
    ELSEWHERE_WARNINGS_REFRESH,
    FOREST_FIRE_KEEP,
    FOREST_FIRE_REFRESH,
    MAP_KEEP,
    MAP_REFRESH,
    MAX_BEACHES,
    MAX_ELEVATION_M,
    MAX_ELEVATION_STEP_M,
    MAX_ELSEWHERE,
    MAX_LISTED_SPOTS,
    MAX_PLACES,
    MAX_SPOT_DISTANCE_KM,
    MAX_STATIONS,
    MIN_ELEVATION_M,
    MOUNTAIN_REFRESH,
    NEARBY_AREAS,
    NORMALS_KEEP,
    NORMALS_REFRESH,
    PLACES_KEEP,
    PLACES_PAGE,
    PLACES_REFRESH,
    POLLEN_INDEX_KEEP,
    POLLEN_INDEX_REFRESH,
    RAIN_NOW_MINUTES,
    RAIN_NOW_SECOND,
    RAIN_NOW_SPREAD_S,
    RISKS_KEEP,
    RISKS_REFRESH,
    SARGASSUM_GASES_KEEP,
    SARGASSUM_GASES_REFRESH,
    SEABED_REFRESH,
    SELDOM_RETRY_S,
    SKI_AREA_NEAR_KM,
    SKI_AREAS_KM,
    SKI_AREAS_LIMIT,
    SKI_AREAS_REFRESH,
    SKI_RUNS_REFRESH,
    SKI_RUNS_SHOWN,
    SLOW_RETRY_MAX_S,
    SLOW_RETRY_MIN_S,
    SOIL_MOISTURE_KEEP,
    SOIL_MOISTURE_REFRESH,
    SPOTS_KEEP,
    SPOTS_REFRESH,
    STATION_BOX_DEG,
    TIDES_KEEP,
    TIDES_REFRESH,
    WATER_KEEP,
    WATER_REFRESH,
    WEATHER_INTERVAL,
    WEATHER_KEEP,
)
from .kept import CARD_PARTS, Kept, cache_key, part_key, places_key
from .rain_now import weather_code_of_now

_LOGGER = logging.getLogger(__name__)

# WMO weather interpretation codes (the `code` of the API's daily forecast and `weather_code` of its current weather) and the
# conditions of Home Assistant's weather entity. A code that is not in this table has no condition (unknown), never a guess.
_CONDITION_OF_CODE: dict[int, str] = {
    0: "sunny",
    1: "sunny",
    2: "partlycloudy",
    3: "cloudy",
    45: "fog",
    48: "fog",
    51: "rainy",
    53: "rainy",
    55: "rainy",
    56: "snowy-rainy",
    57: "snowy-rainy",
    61: "rainy",
    63: "rainy",
    65: "pouring",
    66: "snowy-rainy",
    67: "snowy-rainy",
    71: "snowy",
    73: "snowy",
    75: "snowy",
    77: "snowy",
    80: "rainy",
    81: "rainy",
    82: "pouring",
    85: "snowy",
    86: "snowy",
    95: "lightning-rainy",
    96: "lightning-rainy",
    99: "lightning-rainy",
}

GUST_WINDOW_S = 6 * 3600


def condition_of(code: Any, is_day: bool | None) -> str | None:
    """The Home Assistant condition of a WMO code; a clear sky at night is ``clear-night``. ``None`` for an unknown code."""
    if isinstance(code, bool) or not isinstance(code, int):
        return None
    condition = _CONDITION_OF_CODE.get(code)
    if condition == "sunny" and is_day is False:
        return "clear-night"
    return condition


def is_day_at(lat: float, lon: float, when: datetime) -> bool:
    """The sun is up at the place (its centre above the horizon, refraction included): day for the icon of a clear sky."""
    return elevation(Observer(lat, lon), when) > -0.833


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def nowcast_horizon_minutes(nowcast: Any) -> int:
    """How long the steps of a `rain_nowcast` cover (minutes): its `horizon_minutes`, 60 from an older API without it."""
    horizon = _number(nowcast.get("horizon_minutes")) if isinstance(nowcast, dict) else None
    return 60 if horizon is None else int(horizon)


def rain_next_hour(point: dict[str, Any] | None) -> float | None:
    """The rain of the four steps of `rain_nowcast.mm_per_step` (mm), unknown when one of them is.

    They start at `rain_nowcast.start_utc` and the hour they cover depends on the source (the API's `RainNowcast`): with
    Météo-France PIAF, the hour from the 5-minute boundary at which the API read the rain; with Open-Meteo, the quarter-hour that
    ended when the provider answered, then the next three. Unknown too when the steps cover less than the hour
    (`rain_nowcast.horizon_minutes` 30: Météo-France's radar extended by Vigie in Martinique and Guadeloupe, which says nothing of
    the rain beyond the half hour).
    """
    nowcast = point.get("rain_nowcast") if isinstance(point, dict) else None
    steps = nowcast.get("mm_per_step") if isinstance(nowcast, dict) else None
    if not isinstance(steps, list) or not steps or nowcast_horizon_minutes(nowcast) < 60:
        return None
    values = [_number(step) for step in steps]
    if any(value is None for value in values):
        return None
    return round(sum(values), 2)  # type: ignore[arg-type]


# The slots of the former Météo-France "rain in the hour" (start and length in minutes): 5 minutes for the first half hour, then
# 10 minutes. Each 10-minute slot keeps the stronger of its two 5-minute rates.
RAIN_SLOTS: tuple[tuple[int, int], ...] = ((0, 5), (5, 5), (10, 5), (15, 5), (20, 5), (25, 5), (30, 10), (40, 10), (50, 10))


# A rain the radar measured is at least "Pluie faible" in the words of Météo-France (``meteo_france_format.RAIN_WORDS``): its lightest
# class starts at 0.1 mm/h, under the 0.2 mm/h of "Temps sec".
MEASURED_RAIN_AT_LEAST_MM_H = 0.2


# Rain measured on the place by the API (ADR 0082 of the API): this class in its pixel, or this one within 1 km.
RADAR_WET_AT_MM_H = 0.1
RADAR_WET_NEAR_MM_H = 0.5


def measured_rate_now(nowcast: Any) -> float | None:
    """The rain of now the radar measured (`rain_nowcast.wet_now` from the `radar`, ADR 0082 of the API), as a rate (mm/h): the
    strongest class of the place and of 1 km around it, as the API reads it for the weather of now (ADR 0101 of the API), at
    least ``MEASURED_RAIN_AT_LEAST_MM_H``; 0 when it measured no rain;
    `None` when the radar was not read, or when it rains by the forecast's step of now with a shower measured close by but not on
    the place (ADR 0100 of the API): the forecast's step of now stands."""
    if not isinstance(nowcast, dict) or nowcast.get("wet_now_source") != "radar" or not isinstance(nowcast.get("wet_now"), bool):
        return None
    if not nowcast["wet_now"]:
        return 0.0
    at = _number(nowcast.get("radar_mm_h")) or 0.0
    near = _number(nowcast.get("radar_near_mm_h")) or 0.0
    if at < RADAR_WET_AT_MM_H and near < RADAR_WET_NEAR_MM_H:
        return None
    return max(at, near, MEASURED_RAIN_AT_LEAST_MM_H)


def rain_slots(point: dict[str, Any] | None) -> list[dict[str, Any]] | None:
    """The next hour in the nine slots of the former Météo-France API, from the twelve 5-minute rates (mm/h) of
    `rain_nowcast.rate_5m_mm_h` (Météo-France PIAF, metropolitan France only). Each slot: `start` (ISO, UTC), `minutes` (its
    length) and `mm_h`. The first slot starts at `rain_nowcast.start_utc`, the 5-minute boundary at which the API read the rain
    (from an older API without it, `server_utc` floored to 5 minutes). When the API read the radar for the rain of now
    (`measured_rate_now`) and the first slot holds the time of the answer, that slot is the radar's, as Météo-France's own "rain
    in the hour" starts with its radar: the forecast's step of now is a forecast made a quarter of an hour before.
    `None` without the twelve rates (outside France, a rate unknown): never a dry hour made up."""
    nowcast = point.get("rain_nowcast") if isinstance(point, dict) else None
    rates = nowcast.get("rate_5m_mm_h") if isinstance(nowcast, dict) else None
    start_utc = _number(nowcast.get("start_utc")) if isinstance(nowcast, dict) else None
    server_utc = _number(point.get("server_utc")) if isinstance(point, dict) else None
    if not isinstance(rates, list) or len(rates) != 12 or (start_utc is None and server_utc is None):
        return None
    values = [_number(rate) for rate in rates]
    if any(value is None for value in values):
        return None
    first = int(start_utc) if start_utc is not None else int(server_utc) // 300 * 300  # type: ignore[arg-type]
    slots = []
    for start, minutes in RAIN_SLOTS:
        steps = values[start // 5 : (start + minutes) // 5]
        slots.append(
            {
                "start": datetime.fromtimestamp(first + start * 60, tz=UTC).isoformat(),
                "minutes": minutes,
                "mm_h": max(steps),  # type: ignore[type-var]
            }
        )
    measured = measured_rate_now(nowcast)
    if measured is not None and (server_utc is None or first <= server_utc < first + RAIN_SLOTS[0][1] * 60):
        slots[0]["mm_h"] = measured
    return slots


def reads_rain_every_5_minutes(point: dict[str, Any] | None) -> bool:
    """Whether the instance gives the rain of the place by 5 minutes (`rain_nowcast.rate_5m_mm_h`: Météo-France PIAF in
    metropolitan France, the radar extended by Vigie in Martinique and Guadeloupe), so that reading it again between two reads of
    the weather can say something new; elsewhere the rain is given by the quarter hour, or not at all."""
    nowcast = point.get("rain_nowcast") if isinstance(point, dict) else None
    return isinstance(nowcast, dict) and isinstance(nowcast.get("rate_5m_mm_h"), list)


# The fields of a place of ``/v1/rain/soon`` that are those of `rain_nowcast` of ``/v1/point``, with the same meaning: the 5-minute
# steps and whether it rains now. The quarter hours (`mm_per_step`, `rain_expected_60m`, `max_mm_h`) stay the weather's read.
RAIN_SOON_FIELDS = (
    "start_utc",
    "interval_minutes",
    "horizon_minutes",
    "rate_5m_mm_h",
    "wet_now",
    "wet_now_source",
    "radar_utc",
    "radar_mm_h",
    "radar_near_mm_h",
    "radar_far_mm_h",
)
def with_rain_of_now(point: dict[str, Any], answer: Any) -> dict[str, Any] | None:
    """``point`` with the rain of now of a later answer of ``/v1/rain/soon`` at the place (``RAIN_SOON_FIELDS``: the 5-minute steps
    and what the radar measured, ADR 0082 of the API), the weather code of `current` set from it (``weather_code_of_now``) and
    `server_utc` moved to the time of that answer (``generated_utc``: the time the steps were read, which ``rain_slots`` compares
    with them). Nothing else is taken: the rest of the weather is the read of ``/v1/point``'s. ``None`` when the answer cannot be
    used: not an answer of ``/v1/rain/soon``, a place not read now (`status` other than `ok`), or not later than ``point``."""
    nowcast = point.get("rain_nowcast")
    places = answer.get("places") if isinstance(answer, dict) else None
    place = places[0] if isinstance(places, list) and places and isinstance(places[0], dict) else None
    if not isinstance(nowcast, dict) or place is None or place.get("status") != "ok":
        return None
    made, held = _number(answer.get("generated_utc")), _number(point.get("server_utc"))
    if made is None or (held is not None and made <= held) or not isinstance(place.get("rate_5m_mm_h"), list):
        return None
    newer = {**point, "rain_nowcast": {**nowcast, **{key: place.get(key) for key in RAIN_SOON_FIELDS}}, "server_utc": int(made)}
    current = point.get("current")
    if isinstance(current, dict):
        code, model = weather_code_of_now(current, place, made)
        newer["current"] = {**current, "weather_code": code, "model_weather_code": model}
    return newer


@dataclass(frozen=True, slots=True)
class Gust:
    """The strongest gust among the next hours, and where in the answer it was read."""

    kmh: float
    at_utc: int
    source: str  # "hourly" (the hourly forecast, 6 hours) or "short_term" (AROME-PI, its own horizon)
    horizon_minutes: int


def strongest_gust(point: dict[str, Any] | None, now_utc: int) -> Gust | None:
    """The strongest gust of the next 6 hours of the hourly forecast; without it, of the short-term forecast (AROME-PI, France).

    Unknown when neither gives a gust: no gust is taken from the mean wind.
    """
    if not isinstance(point, dict):
        return None
    hourly = point.get("hourly")
    if isinstance(hourly, list) and hourly:
        best: Gust | None = None
        for hour in hourly:
            if not isinstance(hour, dict):
                continue
            at = hour.get("time_utc")
            gust = _number(hour.get("wind_gust_kmh"))
            if not isinstance(at, int) or gust is None or not now_utc - 3600 < at < now_utc + GUST_WINDOW_S:
                continue
            if best is None or gust > best.kmh:
                best = Gust(gust, at, "hourly", GUST_WINDOW_S // 60)
        if best is not None:
            return best
    short = point.get("short_term")
    steps = short.get("steps") if isinstance(short, dict) else None
    if isinstance(short, dict) and isinstance(steps, list):
        best = None
        horizon_raw = short.get("horizon_minutes")
        horizon = horizon_raw if isinstance(horizon_raw, int) else 0
        for step in steps:
            if not isinstance(step, dict):
                continue
            at = step.get("time_utc")
            gust = _number(step.get("wind_gust_kmh"))
            if not isinstance(at, int) or gust is None or at < now_utc - 900:
                continue
            if best is None or gust > best.kmh:
                best = Gust(gust, at, "short_term", horizon)
        return best
    return None


def next_extreme(tides: dict[str, Any] | None, kind: str, now_utc: int) -> dict[str, Any] | None:
    """The next high (``kind="high"``) or low water of the answer of ``/v1/tides`` after ``now_utc``."""
    extremes = tides.get("extremes") if isinstance(tides, dict) else None
    if not isinstance(extremes, list):
        return None
    for extreme in extremes:
        if isinstance(extreme, dict) and extreme.get("kind") == kind and isinstance(extreme.get("time_utc"), int) and extreme["time_utc"] > now_utc:
            return extreme
    return None


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine, mean Earth radius)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = phi2 - phi1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * 6371.0088 * math.asin(min(1.0, math.sqrt(a)))


def nearest_station(answer: Any, lat: float, lon: float) -> dict[str, Any] | None:
    """The station of an answer of ``/v1/stations/wind`` nearest to the place, with its distance (calculated here) and the credit."""
    stations = answer.get("stations") if isinstance(answer, dict) else None
    if not isinstance(stations, list):
        return None
    best: tuple[float, dict[str, Any]] | None = None
    for station in stations:
        if not isinstance(station, dict):
            continue
        s_lat, s_lon = _number(station.get("lat")), _number(station.get("lon"))
        if s_lat is None or s_lon is None:
            continue
        distance = distance_km(lat, lon, s_lat, s_lon)
        if best is None or distance < best[0]:
            best = (distance, station)
    if best is None:
        return None
    return {**best[1], "distance_km": round(best[0], 1), "attribution": answer.get("attribution")}


def nearby_spots(answer: Any, lat: float, lon: float) -> list[dict[str, Any]]:
    """The spots of an answer of ``/v1/surf/spots`` within ``MAX_SPOT_DISTANCE_KM`` of the place, nearest first (at most a dozen)."""
    spots = answer.get("spots") if isinstance(answer, dict) else None
    if not isinstance(spots, list):
        return []
    found: list[dict[str, Any]] = []
    for spot in spots:
        if not isinstance(spot, dict) or not isinstance(spot.get("id"), str):
            continue
        s_lat, s_lon = _number(spot.get("lat")), _number(spot.get("lon"))
        if s_lat is None or s_lon is None:
            continue
        distance = distance_km(lat, lon, s_lat, s_lon)
        if distance <= MAX_SPOT_DISTANCE_KM:
            found.append({"id": spot["id"], "name": spot.get("name"), "place": spot.get("place"), "distance_km": round(distance, 1)})
    found.sort(key=lambda spot: spot["distance_km"])
    return found[:MAX_LISTED_SPOTS]


def spot_of(answer: Any, spot_id: str, lat: float, lon: float) -> dict[str, Any] | None:
    """A spot of an answer of ``/v1/surf/spots``, wherever it is, with its distance from the place; ``None`` for an id the
    instance does not have (a beach kept with a star on the Map page can be far from the place)."""
    spots = answer.get("spots") if isinstance(answer, dict) else None
    for spot in spots if isinstance(spots, list) else ():
        if isinstance(spot, dict) and spot.get("id") == spot_id:
            s_lat, s_lon = _number(spot.get("lat")), _number(spot.get("lon"))
            distance = round(distance_km(lat, lon, s_lat, s_lon), 1) if s_lat is not None and s_lon is not None else None
            return {"id": spot_id, "name": spot.get("name"), "place": spot.get("place"), "distance_km": distance}
    return None


# --------------------------------------------------------------------------------------------------------------- the map
# The four activities of the Map page, in the order of its buttons, and what it draws of the hour of a spot.
MAP_ACTIVITIES = ("surf", "kite", "boat", "shore_fishing")
_VERDICTS = ("good", "possible", "poor")
_MAP_ANSWER_KEEP = ("generated_utc", "stale", "wind_range", "limits", "disclaimer", "attribution")


def _rounded(value: Any, digits: int) -> float | int | None:
    """``value`` rounded to ``digits`` (a whole number for none); ``None`` when it is not a finite number."""
    number = _number(value)
    if number is None:
        return None
    return round(number) if digits == 0 else round(number, digits)


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _map_now(now: Any) -> dict[str, Any] | None:
    """The hour under way of a spot of ``/v1/surf/overview``: its swell, its wind and its tide, as the API gave them."""
    if not isinstance(now, dict):
        return None
    swell = now.get("swell") if isinstance(now.get("swell"), dict) else {}
    wind = now.get("wind") if isinstance(now.get("wind"), dict) else {}
    tide = now.get("tide") if isinstance(now.get("tide"), dict) else {}
    return {
        "time_utc": now.get("time_utc") if isinstance(now.get("time_utc"), int) else None,
        "swell_m": _rounded(swell.get("height_m"), 1),
        "period_s": _rounded(swell.get("period_s"), 0),
        "swell_from_deg": _rounded(swell.get("from_deg"), 0),
        "wind_kmh": _rounded(wind.get("speed_kmh"), 0),
        "gust_kmh": _rounded(wind.get("gust_kmh"), 0),
        "wind_from_deg": _rounded(wind.get("from_deg"), 0),
        "wind_relative": _text(wind.get("relative")),
        "tide_trend": _text(tide.get("trend")),
        "tide_turns_utc": tide.get("turns_utc") if isinstance(tide.get("turns_utc"), int) else None,
        "tide_stage": _text(tide.get("stage")),
    }


def _verdicts(spot: dict[str, Any]) -> dict[str, str | None]:
    found = {activity.get("id"): activity for activity in spot.get("activities") or [] if isinstance(activity, dict)}
    kept: dict[str, str | None] = {}
    for name in MAP_ACTIVITIES:
        activity = found.get(name) or {}
        verdict = activity.get("verdict")
        kept[name] = verdict if activity.get("available") is not False and verdict in _VERDICTS else None
    return kept


def _list_of(answer: Any, key: str) -> list[Any]:
    items = answer.get(key) if isinstance(answer, dict) else None
    return items if isinstance(items, list) else []


def map_spots(spots: Any, overview: Any, surf: Any) -> dict[str, Any]:
    """What the Map page draws of every spot: where it is and where it faces (``/v1/surf/spots``), the verdict of each
    activity, the best of the daylight hours of the next 24 (``/v1/activities/overview``, the verdict of the website's pins),
    and the figures of the hour under way (``/v1/surf/overview``). A verdict or a figure the API did not give is ``None``; a
    spot the list of spots does not have is left out (it has no place to be drawn)."""
    verdicts = {spot["id"]: _verdicts(spot) for spot in _list_of(overview, "spots") if isinstance(spot, dict) and isinstance(spot.get("id"), str)}
    hours = {spot["id"]: _map_now(spot.get("now")) for spot in _list_of(surf, "spots") if isinstance(spot, dict) and isinstance(spot.get("id"), str)}
    drawn = []
    for spot in _list_of(spots, "spots"):
        if not isinstance(spot, dict) or not isinstance(spot.get("id"), str):
            continue
        lat, lon = _rounded(spot.get("lat"), 5), _rounded(spot.get("lon"), 5)
        if lat is None or lon is None:
            continue
        drawn.append(
            {
                "id": spot["id"],
                "name": _text(spot.get("name")),
                "place": _text(spot.get("place")),
                "lat": lat,
                "lon": lon,
                "facing_deg": _rounded(spot.get("facing_deg"), 0),
                "verdicts": verdicts.get(spot["id"], dict.fromkeys(MAP_ACTIVITIES)),
                "now": hours.get(spot["id"]),
            }
        )
    answer = overview if isinstance(overview, dict) else {}
    return {
        **{key: answer.get(key) for key in _MAP_ANSWER_KEEP},
        "verdicts_read": isinstance(overview, dict),
        "hour_read": isinstance(surf, dict),
        "hour_attribution": surf.get("attribution") if isinstance(surf, dict) else None,
        "spots": drawn,
    }


# A place of the catalogue, as the Map page receives it: a short list rather than an object, there are thousands.
PLACE_FIELDS = ("id", "type", "lat", "lon", "name", "near", "quality")
_PLACES_KEEP = ("count", "by_type", "built_utc", "note", "licence", "attribution")


def map_place(place: Any) -> list[Any] | None:
    """A place of ``/v1/sea/places`` as ``PLACE_FIELDS``; ``None`` without a kind or a position."""
    if not isinstance(place, dict) or not isinstance(place.get("id"), str) or not isinstance(place.get("type"), str):
        return None
    lat, lon = _rounded(place.get("lat"), 5), _rounded(place.get("lon"), 5)
    if lat is None or lon is None:
        return None
    return [place["id"], place["type"], lat, lon, _text(place.get("name")), _text(place.get("near")), _text(place.get("quality"))]


# The next solar eclipse seen from the place (API ADR 0061): the card says it as a line of the season the month before, and in a
# view of its Place page. An eclipse is over at its last contact; without one (the Sun sets during it), at sunset; failing both,
# three hours after the greatest eclipse (none lasts longer).
_ECLIPSE_LONGEST_S = 3 * 3600
_ECLIPSE_HERE_KEEP = (
    "kind", "visible", "magnitude", "obscuration", "central_duration_s", "contacts", "sunrise_utc", "sunset_utc", "clouds", "clouds_note",
    "clouds_ensemble", "clouds_ensemble_note", "clouds_past_years", "clouds_past_years_note",
)
_ECLIPSE_KEEP = ("id", "kind", "greatest_utc", "magnitude", "path_width_km", "central_duration_s", "attribution")


def eclipse_end(eclipse: Any) -> float | None:
    """When an eclipse of ``/v1/sky/eclipses`` is over at the place (UTC epoch seconds); ``None`` without a greatest eclipse."""
    if not isinstance(eclipse, dict) or _number(eclipse.get("greatest_utc")) is None:
        return None
    here = eclipse.get("here") if isinstance(eclipse.get("here"), dict) else {}
    contacts = here.get("contacts") if isinstance(here.get("contacts"), list) else []
    times = [t for c in contacts if isinstance(c, dict) and (t := _number(c.get("time_utc"))) is not None]
    sunset = _number(here.get("sunset_utc"))
    if times or sunset is not None:
        return max([*times, *([sunset] if sunset is not None else [])])
    return float(eclipse["greatest_utc"]) + _ECLIPSE_LONGEST_S


def next_eclipse_id(answer: Any, now_utc: float) -> str | None:
    """The date of the first eclipse of an answer of ``/v1/sky/eclipses`` that the place sees (some of it with the Sun up) and
    that is not over yet; ``None`` when there is none in the years the answer covers."""
    eclipses = answer.get("eclipses") if isinstance(answer, dict) else None
    if not isinstance(eclipses, list):
        return None
    seen = [
        e for e in eclipses
        if isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("here"), dict) and e["here"].get("visible") is True
        and (end := eclipse_end(e)) is not None and end > now_utc
    ]  # fmt: skip
    return min(seen, key=lambda e: float(e["greatest_utc"]))["id"] if seen else None


def eclipse_for_card(answer: Any) -> dict[str, Any] | None:
    """What the card draws of an answer of ``/v1/sky/eclipses/{date}``: the eclipse, what the place sees of it and, of the disc
    from C1 to C4, only the frame of the maximum (the view draws the Sun then); ``None`` when it is not such an answer."""
    if not isinstance(answer, dict) or not isinstance(answer.get("id"), str) or not isinstance(answer.get("here"), dict):
        return None
    here = answer["here"]
    frames = [f for f in here.get("frames") or [] if isinstance(f, dict) and _number(f.get("obscuration")) is not None]
    peak = max(frames, key=lambda f: f["obscuration"]) if frames else None
    return {
        **_pick(answer, _ECLIPSE_KEEP),
        "end_utc": eclipse_end(answer),
        "here": {**_pick(here, _ECLIPSE_HERE_KEEP), "frame_max": peak},
    }


def with_local_offset(eclipse: dict[str, Any], zone: tzinfo | None, offset_now_s: Any, now_utc: float) -> dict[str, Any]:
    """The eclipse with ``utc_offset_s``, the offset of the place's clocks on the day of the eclipse, months away, when summer
    time may have started or ended (``/v1/point`` gives today's offset only, and no time zone): the offset of ``zone`` (Home
    Assistant's) then, when it is the place's now. Without that (a place in another time zone), none: the card says UTC times."""
    clean = {key: value for key, value in eclipse.items() if key != "utc_offset_s"}
    greatest = _number(eclipse.get("greatest_utc"))
    if zone is None or greatest is None or _number(offset_now_s) is None:
        return clean
    now = datetime.fromtimestamp(now_utc, zone).utcoffset()
    then = datetime.fromtimestamp(greatest, zone).utcoffset()
    if now is None or then is None or now.total_seconds() != offset_now_s:
        return clean
    return {**clean, "utc_offset_s": int(then.total_seconds())}


@dataclass(frozen=True, slots=True)
class WeatherData:
    """What one read of the weather of the place gave. ``None`` is "not there" (inland, outside France) or "not read yet"."""

    point: dict[str, Any]
    tides: dict[str, Any] | None
    normals: dict[str, Any] | None
    station_wind: dict[str, Any] | None
    read_utc: int
    forest_fire: dict[str, Any] | None = None
    pollen_index: dict[str, Any] | None = None
    soil_moisture: dict[str, Any] | None = None
    climate_recent: dict[str, Any] | None = None
    sargassum_gases: dict[str, Any] | None = None
    eclipse: dict[str, Any] | None = None


class _Seldom:
    """A part read once a day for one key (the ski areas of a place, the runs of an area): one read at a time (``lock``), and a
    failed read (the instance slow or away, past ``timeout``) not tried again for ``SELDOM_RETRY_S``: the page is drawn at once
    with what is kept (``None`` before a first answer), instead of waiting for the same time-out at every opening."""

    def __init__(self, period: timedelta) -> None:
        self.slow = _Slow(period)
        self.lock = asyncio.Lock()
        self.failed_at: float | None = None

    def _due(self) -> bool:
        return self.slow.read_at is None or time.monotonic() - self.slow.read_at >= self.slow.period_s

    async def get(self, fetch: Callable[[], Awaitable[Any]]) -> Any:
        async with self.lock:
            if self._due() and self.failed_at is not None and time.monotonic() - self.failed_at < SELDOM_RETRY_S:
                return self.slow.value
            value = await self.slow.get(fetch)
            self.failed_at = time.monotonic() if self._due() else None
            return value


class _Slow:
    """A part read far less often than the weather: kept for ``period``; a 404 is kept as "nothing there" for the same time; a
    failure keeps the last value and is asked again at the first read after a wait, longer each time (``SLOW_RETRY_MIN_S``, or what the
    instance asked).

    Past its period but within ``keep`` (ours, longer than the period for the parts a page can draw a while longer), the last
    value is served at once and read again in the background when the owner gives a way to run it (``spawn``); without one,
    or past ``keep``, the read is waited for, as before. The value is kept on disk with the time it was read (``kept.py``):
    ``on_read`` says a read came, ``kept()`` gives what to write and ``restore()`` takes it back after a restart."""

    def __init__(
        self, period: timedelta, keep: timedelta | None = None, spawn: Callable[[Coroutine[Any, Any, Any]], Any] | None = None
    ) -> None:
        self.period_s = period.total_seconds()
        self.keep_s = max(self.period_s, keep.total_seconds()) if keep is not None else self.period_s
        self.value: Any = None
        self.read_at: float | None = None  # monotonic
        self.read_utc: float | None = None  # the same moment on the wall clock, for the disk
        self.on_read: Callable[[], None] | None = None
        self._spawn = spawn
        self._again: Any = None  # the read in the background, while it runs
        self._wait_s = 0.0  # the wait after the last failure, 0 after a read
        self._not_before = 0.0  # monotonic

    async def get(self, fetch: Callable[[], Awaitable[Any]]) -> Any:
        if self.read_at is not None:
            age = time.monotonic() - self.read_at
            if age < self.period_s:
                return self.value
        if self._wait_s and time.monotonic() < self._not_before:
            return self.value
        if self.read_at is not None:
            if self._spawn is not None and age < self.keep_s:
                if self._again is None or self._again.done():
                    self._again = self._spawn(self._read(fetch))
                return self.value
        return await self._read(fetch)

    async def _read(self, fetch: Callable[[], Awaitable[Any]]) -> Any:
        try:
            value = await fetch()
        except VigieNotFoundError:
            value = None
        except VigieError as err:
            _LOGGER.debug("Kept the last value, the read failed: %s", err)
            self._wait_s = min(max(self._wait_s * 2, SLOW_RETRY_MIN_S), SLOW_RETRY_MAX_S)
            self._not_before = time.monotonic() + max(later(self._wait_s), err.retry_after_s or 0)
            return self.value
        self._wait_s = 0.0
        self.value = value
        self.read_at = time.monotonic()
        self.read_utc = time.time()
        if self.on_read is not None:
            self.on_read()
        return self.value

    def kept(self) -> dict[str, Any] | None:
        """What to write: the value and when it was read; ``None`` before a read."""
        return None if self.read_utc is None else {"read_utc": int(self.read_utc), "value": self.value}  # never ahead of the clock

    def restore(self, kept: Any) -> None:
        """A value read back from the disk, with the age it has now; nothing when it is older than ``keep`` or not one."""
        read_utc = kept.get("read_utc") if isinstance(kept, dict) else None
        if self.read_at is not None or not isinstance(read_utc, (int, float)) or isinstance(read_utc, bool):
            return
        age = time.time() - read_utc
        if 0 <= age < self.keep_s:
            self.value = kept.get("value")
            self.read_utc = float(read_utc)
            self.read_at = time.monotonic() - age


# What the Mountain page draws of an answer of `/v1/point` (the rest of it, the sea, the air, the nowcast, is not sent to the card).
_POINT_KEEP = ("coordinates", "utc_offset_s", "server_utc", "weather_provider", "weather_attribution")
_CURRENT_KEEP = ("temp_c", "feels_like_c", "weather_code", "wind_kmh", "wind_deg", "gust_kmh")
_HOUR_KEEP = (
    "time_utc", "temp_c", "precipitation_mm", "precipitation_probability_pct", "weather_code", "is_day", "wind_kmh", "wind_deg",
    "wind_gust_kmh", "freezing_level_m",
)
_DAY_KEEP = ("date", "code", "tmin", "tmax", "rain_mm", "rain_probability_pct", "snowfall_cm", "wind_max", "wind_deg", "gust_max", "sunshine_h",
             "night_low", "day_high")
# And of an answer of `/v1/avalanches`: the bulletins in force, without their long texts.
_AVALANCHE_KEEP = ("status", "covered_by", "region_id", "region_name", "max_danger_level", "max_danger_label", "stale", "attribution")
_BULLETIN_KEEP = (
    "source", "lang", "valid_from", "valid_until", "max_danger_level", "danger_ratings", "avalanche_activity_highlights", "bulletin_url",
    "attribution",
)
_PROBLEM_KEEP = ("problem_type", "danger_level", "valid_time_period", "elevation", "aspects")
_TENDENCY_KEEP = ("tendency_type", "valid_from", "highlights")


def _pick(item: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: item[key] for key in keys if key in item} if isinstance(item, dict) else {}


def mountain_point(answer: Any, elevation_m: int | None) -> dict[str, Any] | None:
    """What the Mountain page draws of an answer of ``/v1/point`` asked at ``elevation_m``: ``None`` when it is not one, or when
    the instance did not take the altitude (an instance older than the parameter answers at the altitude of its cell without
    ``coordinates.elevation_m``, which would draw the base and the top alike). The instance snaps the altitude to its grid
    (2 420 m is read at 2 400 m with its 50 m step), and its answer says the one it read at."""
    if not isinstance(answer, dict) or not isinstance(answer.get("daily"), list):
        return None
    if elevation_m is not None:
        coordinates = answer.get("coordinates")
        read_at = coordinates.get("elevation_m") if isinstance(coordinates, dict) else None
        if not isinstance(read_at, int) or isinstance(read_at, bool) or 2 * abs(read_at - elevation_m) > MAX_ELEVATION_STEP_M:
            return None
    hourly = answer.get("hourly")
    return {
        **_pick(answer, _POINT_KEEP),
        "current": _pick(answer.get("current"), _CURRENT_KEEP),
        "hourly": [_pick(hour, _HOUR_KEEP) for hour in hourly if isinstance(hour, dict)] if isinstance(hourly, list) else None,
        "daily": [_pick(day, _DAY_KEEP) for day in answer["daily"] if isinstance(day, dict)],
    }


def mountain_avalanches(answer: Any) -> dict[str, Any] | None:
    """What the Mountain page draws of an answer of ``/v1/avalanches``: its status and the bulletins in force, without their
    long texts (the page links to the official bulletin)."""
    if not isinstance(answer, dict) or not isinstance(answer.get("status"), str):
        return None
    bulletins = answer.get("bulletins") if isinstance(answer.get("bulletins"), list) else []
    return {
        **_pick(answer, _AVALANCHE_KEEP),
        "bulletins": [
            {
                **_pick(bulletin, _BULLETIN_KEEP),
                "avalanche_problems": [_pick(problem, _PROBLEM_KEEP) for problem in bulletin.get("avalanche_problems") or [] if isinstance(problem, dict)],
                "tendency": [_pick(tendency, _TENDENCY_KEEP) for tendency in bulletin.get("tendency") or [] if isinstance(tendency, dict)],
            }
            for bulletin in bulletins
            if isinstance(bulletin, dict) and not bulletin.get("is_expired")
        ],
    }


_SNOW_KEEP = ("status", "massif", "model_date", "levels", "station", "derived", "attribution")


def mountain_snow(answer: Any) -> dict[str, Any] | None:
    """What the Mountain page draws of an answer of ``/v1/snow/depth``: the depths from the top down and the nearest station that measured;
    ``None`` when it is not one (an instance older than the route answers 404)."""
    if not isinstance(answer, dict) or not isinstance(answer.get("status"), str):
        return None
    return _pick(answer, _SNOW_KEEP)


# --------------------------------------------------------------------------------------------------------------- ski areas
# The altitudes of a station typed by nobody: those of its ski area (`/v1/ski/areas`), the lowest and the highest end of its lifts.
# What the editor and the page keep of an area: its name, how far it is, its two altitudes, and its country (the credit of the
# altitudes: the IGN in France, Copernicus elsewhere), and where it stands (the page opens an area near as a station there).
_SKI_AREA_KEEP = ("id", "name", "distance_km", "foot_m", "top_m", "country", "lat", "lon")


def ski_areas_near(answer: Any) -> list[dict[str, Any]] | None:
    """The ski areas of an answer of ``/v1/ski/areas``, nearest first, trimmed to what the editor and the page show; ``None`` when
    it is not one (an instance older than the route answers 404)."""
    if not isinstance(answer, dict) or not isinstance(answer.get("areas"), list):
        return None
    return [
        _pick(area, _SKI_AREA_KEEP)
        for area in answer["areas"]
        if isinstance(area, dict) and isinstance(area.get("id"), str) and isinstance(area.get("name"), str)
    ]


def _folded(text: str) -> str:
    """A name without accents, capitals nor signs: "Saint-Lary Soulan" -> "saint lary soulan"."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join("".join(ch if ch.isalnum() else " " for ch in plain).split())


def _edits(a: str, b: str) -> int:
    """How many letters to change, add or remove to make ``b`` of ``a`` (Levenshtein)."""
    row = list(range(len(b) + 1))
    for i, letter in enumerate(a, 1):
        before, row[0] = row[0], i
        for j, other in enumerate(b, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (letter != other))
    return row[-1]


def _slips(length: int) -> int:
    """The slips of typing a name of this length is allowed: none under 5 letters, one under 8, two from 8."""
    return 0 if length < 5 else 1 if length < 8 else 2


def same_name(typed: str, area: str) -> bool:
    """Whether the name typed for a station is the one of a ski area: the same once folded, one inside the other by whole words
    (4 letters at least), or a slip or two away from the whole name or from one of its words ("coterets" is Cauterets)."""
    a, b = _folded(typed), _folded(area)
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    if a == b or (len(short) >= 4 and f" {short} " in f" {long_} "):
        return True
    return any(_edits(a, word) <= _slips(min(len(a), len(word))) for word in {b, *b.split()})


def pick_ski_area(areas: list[dict[str, Any]], *, area_id: str | None, name: str | None) -> dict[str, Any] | None:
    """The ski area of a station among those near it, nearest first: the one chosen in the editor (``area_id``; ``None`` when it
    is not among them, never another), else the nearest of the same name, else the nearest within ``SKI_AREA_NEAR_KM``."""
    if area_id:
        return next((area for area in areas if area.get("id") == area_id), None)
    if name:
        named = next((area for area in areas if same_name(name, area["name"])), None)
        if named is not None:
            return named
    nearest = areas[0] if areas else None
    distance = nearest.get("distance_km") if nearest else None
    return nearest if isinstance(distance, int | float) and distance <= SKI_AREA_NEAR_KM else None


# The runs of a ski area (`/v1/ski/pistes/{id}`, ADR 0109 of the API). The API gives one line per stretch of OpenStreetMap: a run is
# often in several (Charles Bozon in 5), so the page gets one line per name in the area, from the highest point of its stretches to
# the lowest, the way most of its drop faces (the slope of the ground under it, IGN's RGE ALTI, in the 8 sectors of the avalanche
# bulletins' rose), and its hardest grade. A stretch without a name is no line (a link, a surface). Whether a run is open, groomed or
# safe is not known, and nothing here says it: the runs are where they are and how they face, never a level of danger.
SKI_RUN_GRADES = ("novice", "easy", "intermediate", "advanced", "expert", "freeride", "extreme")
SKI_RUN_SECTORS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def _metre(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) and MIN_ELEVATION_M <= value <= MAX_ELEVATION_M:
        return float(value)
    return None


RUN_JOIN_M = 300  # an end of a stretch this close to another of its name: one run (a run of OpenStreetMap often breaks at a lift or a road)


def _line(stretch: dict[str, Any]) -> list[tuple[float, float]]:
    """The points of a stretch (``coords``, [lon, lat] downhill), none when it has no line."""
    coords = stretch.get("coords")
    if not isinstance(coords, list):
        return []
    return [
        (float(pair[0]), float(pair[1]))
        for pair in coords
        if isinstance(pair, list | tuple) and len(pair) >= 2 and all(isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in pair[:2])
    ]


def _near(ends: list[tuple[float, float]], line: list[tuple[float, float]]) -> bool:
    """Whether an end of one stretch is within ``RUN_JOIN_M`` of a point of another (flat earth: a few hundred metres). A stretch
    of OpenStreetMap often ends on the middle of the next, not at its end."""
    for lon1, lat1 in ends:
        for lon2, lat2 in line:
            dx = (lon2 - lon1) * 111_320 * math.cos(math.radians((lat1 + lat2) / 2))
            dy = (lat2 - lat1) * 110_540
            if dx * dx + dy * dy <= RUN_JOIN_M * RUN_JOIN_M:
                return True
    return False


def _touch(a: list[tuple[float, float]], b: list[tuple[float, float]]) -> bool:
    """Whether two stretches touch: an end of either near the line of the other."""
    return bool(a and b) and (_near([a[0], a[-1]], b) or _near([b[0], b[-1]], a))


def ski_runs(answer: Any) -> dict[str, Any] | None:
    """What the Mountain page draws of an answer of ``/v1/ski/pistes/{id}``: ``None`` when it is not one (an instance older than the
    route answers 404); ``status`` as the API says it (``outside_coverage``: an area it has no runs of, then no run); the named runs,
    the highest first, ``SKI_RUNS_SHOWN`` at most, and how many there are; ``aspects``, how many runs face each sector (all the named
    runs, ``flat`` apart); the dates of OpenStreetMap and of the IGN read, and the credit.

    A run is the stretches of one name (accents and capitals aside) that touch (an end of one on the line of the other), from one to the next: two runs of the
    same name in two valleys of one area ("Variante", "Rhodos" in Les 3 Vallées) stay two lines, never one from the top of the
    one to the foot of the other. A stretch without a line stands alone."""
    if not isinstance(answer, dict) or not isinstance(answer.get("status"), str):
        return None
    out: dict[str, Any] = _pick(answer, ("status", "area_id", "name", "osm_data_utc", "ign_read_utc", "attribution"))
    by_name: dict[str, list[dict[str, Any]]] = {}
    for stretch in answer.get("pistes") or [] if answer["status"] == "available" else []:
        if not isinstance(stretch, dict) or not isinstance(stretch.get("name"), str) or not stretch["name"].strip():
            continue
        top, bottom = _metre(stretch.get("top_m")), _metre(stretch.get("bot_m"))
        if top is None or bottom is None or top < bottom:
            continue
        name = " ".join(stretch["name"].split())[:60]
        by_name.setdefault(_folded(name) or name, []).append({"name": name, "top": top, "bottom": bottom, "s": stretch, "line": _line(stretch)})
    listed = []
    for parts in by_name.values():
        # The stretches that touch, gathered from one to the next (a run of 5 stretches is one chain).
        groups: list[list[dict[str, Any]]] = []
        for part in parts:
            joined = [g for g in groups if any(_touch(part["line"], other["line"]) for other in g)]
            for g in joined:
                groups.remove(g)
            groups.append([part] + [p for g in joined for p in g])
        for group in groups:
            listed.append(_one_run(group))
    listed.sort(key=lambda r: (-r["top_m"], r["bot_m"], r["name"]))
    out["count"] = len(listed)
    out["aspects"] = {k: sum(1 for r in listed if r["aspect"] == k) for k in SKI_RUN_SECTORS}
    out["runs"] = listed[:SKI_RUNS_SHOWN]
    return out


def _one_run(group: list[dict[str, Any]]) -> dict[str, Any]:
    """One run of its stretches: written as its accented one ("Pylônes", not "Pylones"), from the highest top to the lowest foot,
    its hardest grade, the summed length, and the sector most of its drop faces."""
    name = next((p["name"] for p in group if not p["name"].isascii()), group[0]["name"])
    run: dict[str, Any] = {"name": name, "top_m": max(p["top"] for p in group), "bot_m": min(p["bottom"] for p in group), "grade": None}
    length, faces = 0.0, {}
    for part in group:
        stretch = part["s"]
        grade = stretch.get("difficulty")
        if grade in SKI_RUN_GRADES and (run["grade"] is None or SKI_RUN_GRADES.index(grade) > SKI_RUN_GRADES.index(run["grade"])):
            run["grade"] = grade
        size = stretch.get("length_3d_m")
        if isinstance(size, int | float) and not isinstance(size, bool) and math.isfinite(size) and size > 0:
            length += size
        sector = stretch.get("exposure_cardinal")
        if sector in SKI_RUN_SECTORS or sector == "flat":
            # Weighed by the drop of the stretch: a long steep face counts more than a flat link to the lift.
            faces[sector] = faces.get(sector, 0.0) + max(part["top"] - part["bottom"], 1.0)
    sloped = {k: v for k, v in faces.items() if k != "flat"}
    run["aspect"] = max(sloped, key=lambda k: (sloped[k], -SKI_RUN_SECTORS.index(k))) if sloped else ("flat" if faces else None)
    run["top_m"], run["bot_m"] = round(run["top_m"]), round(run["bot_m"])
    run["length_m"] = round(length) if length > 0 else None
    return run


def nearby_areas(areas: list[dict[str, Any]] | None, own: str | None) -> list[dict[str, Any]]:
    """The other ski areas near a station, nearest first (``NEARBY_AREAS`` at most), its own left out: what the page lists under it."""
    return [area for area in areas or [] if area.get("id") != own and isinstance(area.get("distance_km"), int | float)][:NEARBY_AREAS]


def _height(area: dict[str, Any] | None, key: str) -> int | None:
    """An altitude of a ski area (``foot_m`` or ``top_m``) the page can ask the weather at; ``None`` without one."""
    value = (area or {}).get(key)
    if isinstance(value, int) and not isinstance(value, bool) and MIN_ELEVATION_M <= value <= MAX_ELEVATION_M:
        return value
    return None


# --------------------------------------------------------------------------------------------------------------- beaches
# What the Sea page draws of a beach. The spot: its place, its facing and bottom (the coast of the baïnes), its lifeguards.
_SPOT_KEEP = ("id", "name", "place", "lat", "lon", "facing_deg", "bottom", "beach_surface", "lifeguarded")
_SEA_HOUR_KEEP = ("time_utc", "daylight", "waves", "swell", "secondary_swell", "wind_wave_height_m", "wind", "tide", "swell_power_kw_m", "swell_angle_deg")
_FORECAST_KEEP = ("generated_utc", "swell_model", "stale", "attribution")
_ACTIVITY_KEEP = ("id", "available", "verdict", "reason", "best_slot")
_ACTIVITY_HOUR_KEEP = ("time_utc", "daylight", "verdict", "reason")
_ACTIVITIES_KEEP = ("generated_utc", "sun", "vigilance", "stale", "attribution")
_WATER_KEEP = ("sea_surface_temperature_c", "sea_state_label", "wave_height_m", "stale", "attribution")
_BATHING_KEEP = ("id", "name", "commune", "quality", "lat", "lon", "ref")
# Closer than this, a bathing site is the beach's whatever its side; farther, one behind the beach (within 45 degrees of straight
# inland) is a lake or a pond, not the sea of the beach (the rule of the site, vigie-web `src/lib/sea/bathing.ts`).
_SAME_PLACE_KM = 0.2
_INLAND_DEG = 135.0


def _in_window(time_utc: Any, now_utc: int) -> bool:
    return isinstance(time_utc, int | float) and now_utc - 3600 <= time_utc <= now_utc + BEACH_HOURS * 3600


def beach_forecast(answer: Any, now_utc: int) -> dict[str, Any] | None:
    """What the Sea page draws of an answer of ``/v1/surf/spots/{spot}``: the spot, and its hours from the one under way to
    ``BEACH_HOURS`` ahead (waves, primary and secondary swell, wind sea, wind and how it blows to the shore, tide), without the
    ratings of the surf page."""
    if not isinstance(answer, dict) or not isinstance(answer.get("hours"), list):
        return None
    return {
        **_pick(answer, _FORECAST_KEEP),
        "spot": _pick(answer.get("spot"), _SPOT_KEEP),
        "hours": [
            _pick(hour, _SEA_HOUR_KEEP)
            for hour in answer["hours"]
            if isinstance(hour, dict) and _in_window(hour.get("time_utc"), now_utc)
        ],
    }


def beach_outlook(answer: Any, now_utc: int) -> list[dict[str, Any]] | None:
    """What the Surf page draws of the next ``BEACH_OUTLOOK_HOURS`` hours of an answer of ``/v1/surf/spots/{spot}``, one short
    entry per hour: the sea, the primary swell, the wind and how it blows to the shore, the tide and the rating of ours (points
    out of what could be scored). ``None`` when it is not an answer of that route."""
    if not isinstance(answer, dict) or not isinstance(answer.get("hours"), list):
        return None
    out: list[dict[str, Any]] = []
    for hour in answer["hours"]:
        t = hour.get("time_utc") if isinstance(hour, dict) else None
        if not isinstance(t, int | float) or not now_utc - 3600 <= t <= now_utc + BEACH_OUTLOOK_HOURS * 3600:
            continue
        waves, swell, wind, tide, rating = (hour.get(k) if isinstance(hour.get(k), dict) else {} for k in ("waves", "swell", "wind", "tide", "rating"))
        out.append({
            "time_utc": t,
            "daylight": hour.get("daylight"),
            "waves_m": waves.get("height_m"),
            "swell_m": swell.get("height_m"),
            "swell_s": swell.get("period_s"),
            "swell_deg": swell.get("from_deg"),
            "swell_kw_m": hour.get("swell_power_kw_m"),
            "wind_kmh": wind.get("speed_kmh"),
            "gust_kmh": wind.get("gust_kmh"),
            "wind_deg": wind.get("from_deg"),
            "wind_rel": wind.get("relative"),
            "tide_m": tide.get("height_m"),
            "points": rating.get("points"),
            "out_of": rating.get("out_of"),
        })
    return out


def beach_activities(answer: Any, now_utc: int) -> dict[str, Any] | None:
    """What the Sea page draws of an answer of ``/v1/activities/{spot}``: each verdict and its hours of the window, the high and
    low waters as far as the Sea page's ribbon reaches (``BEACH_OUTLOOK_HOURS``, it stopped at a day and a half and left
    the third day without them) with the estimated coefficients, the sun, the coastal warnings."""
    if not isinstance(answer, dict) or not isinstance(answer.get("activities"), list):
        return None
    tide = answer.get("tide") if isinstance(answer.get("tide"), dict) else {}
    extremes = tide.get("extremes") if isinstance(tide.get("extremes"), list) else []
    coefficients = tide.get("coefficients_estimated")
    return {
        **_pick(answer, _ACTIVITIES_KEEP),
        "activities": [
            {
                **_pick(activity, _ACTIVITY_KEEP),
                "hours": [
                    _pick(hour, _ACTIVITY_HOUR_KEEP)
                    for hour in activity.get("hours") or []
                    if isinstance(hour, dict) and _in_window(hour.get("time_utc"), now_utc)
                ],
            }
            for activity in answer["activities"]
            if isinstance(activity, dict)
        ],
        "tide": {
            "extremes": [
                extreme
                for extreme in extremes
                if isinstance(extreme, dict)
                and isinstance(extreme.get("time_utc"), int | float)
                and now_utc - 12 * 3600 <= extreme["time_utc"] <= now_utc + BEACH_OUTLOOK_HOURS * 3600
            ],
            "coefficients_estimated": coefficients if isinstance(coefficients, list) else None,
        },
    }


def beach_water(answer: Any) -> dict[str, Any] | None:
    """The sea of an answer of ``/v1/point`` asked at the beach: the temperature of the water and the state of the sea of the
    ocean model at its cell (not a measure at the beach); ``None`` without the sea."""
    marine = answer.get("marine") if isinstance(answer, dict) else None
    return (_pick(marine, _WATER_KEEP) or None) if isinstance(marine, dict) else None


_WX_CURRENT_KEEP = ("temp_c", "feels_like_c", "humidity_pct", "weather_code", "wind_kmh", "wind_deg", "gust_kmh", "uv_index", "rain_1h_mm")
_WX_HOUR_KEEP = (
    "time_utc", "temp_c", "precipitation_mm", "precipitation_probability_pct", "weather_code", "is_day", "wind_kmh", "wind_deg",
    "wind_gust_kmh", "uv_index",
)
_WX_DAY_KEEP = ("date", "code", "tmin", "tmax", "rain_mm", "rain_probability_pct", "wind_max", "wind_deg", "gust_max", "uv_max", "sunshine_h",
                "night_low", "day_high")


def beach_weather(answer: Any, now_utc: int) -> dict[str, Any] | None:
    """The air of an answer of ``/v1/point`` asked at the beach (the same answer as its water): now, the next
    ``BEACH_WEATHER_HOURS`` hours and the next ``BEACH_WEATHER_DAYS`` days, for the Beach page; ``None`` when it is not one."""
    if not isinstance(answer, dict) or not (isinstance(answer.get("current"), dict) or answer.get("daily")):
        return None  # in a long outage the days to come may be there without "now", which is then empty
    hours = answer.get("hourly") if isinstance(answer.get("hourly"), list) else []
    days = answer.get("daily") if isinstance(answer.get("daily"), list) else []
    return {
        **_pick(answer, ("utc_offset_s", "server_utc", "weather_attribution")),
        "current": _pick(answer.get("current"), _WX_CURRENT_KEEP),
        "hourly": [
            _pick(hour, _WX_HOUR_KEEP)
            for hour in hours
            if isinstance(hour, dict) and isinstance(hour.get("time_utc"), int | float) and now_utc - 3600 <= hour["time_utc"] <= now_utc + BEACH_WEATHER_HOURS * 3600
        ],
        "daily": [_pick(day, _WX_DAY_KEEP) for day in days[:BEACH_WEATHER_DAYS] if isinstance(day, dict)],
    }


# The licence and "not for navigation" go with the credit of the survey, as the licence asks.
_SEABED_KEEP = ("survey", "vertical_reference", "profile", "profiles", "derived", "attribution", "licence", "not_for_navigation")


def beach_seabed(answer: Any) -> dict[str, Any] | None:
    """The sea floor of an answer of ``/v1/surf/spots/{spot}/seabed``; ``None`` for a spot outside the survey, an instance
    older than the route, or an answer that is not one (nothing is drawn from a floor nobody measured)."""
    if not isinstance(answer, dict) or answer.get("status") != "ok" or not isinstance(answer.get("profiles"), list):
        return None
    return _pick(answer, _SEABED_KEEP)


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial bearing from the first point to the second, in degrees from north."""
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def bathing_site(answer: Any, spot: dict[str, Any]) -> dict[str, Any] | None:
    """The monitored bathing site of a beach in an answer of ``/v1/sea/places``: the nearest within ``BATHING_NEAR_KM`` of the
    spot, leaving out one behind the beach when the spot's facing is known (the list does not say whether its water is the sea
    or a lake), with the class of its water and the credit; ``None`` when there is none."""
    places = answer.get("places") if isinstance(answer, dict) else None
    lat, lon, facing = _number(spot.get("lat")), _number(spot.get("lon")), _number(spot.get("facing_deg"))
    if not isinstance(places, list) or lat is None or lon is None:
        return None
    best: tuple[float, dict[str, Any]] | None = None
    for place in places:
        if not isinstance(place, dict) or place.get("type") != "bathing":
            continue
        p_lat, p_lon = _number(place.get("lat")), _number(place.get("lon"))
        if p_lat is None or p_lon is None:
            continue
        km = distance_km(lat, lon, p_lat, p_lon)
        if km > BATHING_NEAR_KM or (best is not None and km >= best[0]):
            continue
        if facing is not None and km > _SAME_PLACE_KM:
            off = abs(((bearing_deg(lat, lon, p_lat, p_lon) - facing + 540) % 360) - 180)
            if off > _INLAND_DEG:
                continue
        best = (km, place)
    if best is None:
        return None
    return {**_pick(best[1], _BATHING_KEEP), "distance_km": round(best[0], 1), "attribution": answer.get("attribution")}


# What the Place page draws of `/v1/risks/place` and `/v1/water/levels` (ADR 0057 of the API): the risks Géorisques names for the
# place, without their words in French (the card has its own) nor the position asked; the rivers, the 48 hours of the main one and
# the groundwater, without the positions of the stations.
_RISKS_KEEP = ("status", "commune", "seismic_zone", "radon_class", "clay", "industrial_sites", "report_url", "stale", "attribution")
_STATEMENT_KEEP = ("status", "level")
_LEVELS_KEEP = ("status", "stale", "attribution")
_RIVER_KEEP = ("code", "name", "river", "distance_km", "observed_utc", "height_m", "flow_m3s", "trend")
_MAIN_KEEP = ("code", "month", "month_mean_flow_m3s", "month_years")
_RIVER_POINT_KEEP = ("t", "height_m", "flow_m3s")
_WELL_KEEP = (
    "name", "commune", "distance_km", "observed_utc", "depth_m", "level_m", "season_class", "season_share_below", "season_years",
    "first_year",
)


def place_risks(answer: Any) -> dict[str, Any] | None:
    """What the Place page draws of an answer of ``/v1/risks/place``: the risks Géorisques names for the place (``present``), each
    with its status at the position and in the commune; ``None`` when it is not one."""
    if not isinstance(answer, dict) or not isinstance(answer.get("status"), str):
        return None

    def risks(items: Any) -> list[dict[str, Any]]:
        if not isinstance(items, list):
            return []
        return [
            {"id": item["id"], "at_place": _pick(item.get("at_place"), _STATEMENT_KEEP), "in_commune": _pick(item.get("in_commune"), _STATEMENT_KEEP)}
            for item in items
            if isinstance(item, dict) and isinstance(item.get("id"), str) and item.get("present") is True
        ]

    return {**_pick(answer, _RISKS_KEEP), "natural": risks(answer.get("natural")), "technological": risks(answer.get("technological"))}


def water_levels(answer: Any) -> dict[str, Any] | None:
    """What the Place page draws of an answer of ``/v1/water/levels``: the river stations, the 48 hours of the main one and the
    groundwater well; ``None`` when it is not one."""
    if not isinstance(answer, dict) or not isinstance(answer.get("status"), str):
        return None
    rivers = answer.get("rivers") if isinstance(answer.get("rivers"), list) else []
    main, well = answer.get("main"), answer.get("groundwater")
    series = main.get("series") if isinstance(main, dict) and isinstance(main.get("series"), list) else []
    return {
        **_pick(answer, _LEVELS_KEEP),
        "rivers": [_pick(river, _RIVER_KEEP) for river in rivers if isinstance(river, dict)],
        "main": {**_pick(main, _MAIN_KEEP), "series": [_pick(point, _RIVER_POINT_KEEP) for point in series if isinstance(point, dict)]}
        if isinstance(main, dict)
        else None,
        "groundwater": _pick(well, _WELL_KEEP) if isinstance(well, dict) else None,
    }


class _Beach:
    """A beach of the Sea page: its forecast and its water, kept as long as its verdicts, and its bathing site, kept a day."""

    def __init__(self) -> None:
        self.forecast = _Slow(BEACH_REFRESH)
        self.water = _Slow(BEACH_REFRESH)
        self.bathing = _Slow(BATHING_REFRESH)
        self.seabed = _Slow(SEABED_REFRESH)
        self.lock = asyncio.Lock()  # two screens asking at once: one read


class _Station:
    """A station of the Mountain page: its top, its base and its avalanche bulletin, each kept for ``MOUNTAIN_REFRESH``."""

    def __init__(self) -> None:
        self.top = _Slow(MOUNTAIN_REFRESH)
        self.base = _Slow(MOUNTAIN_REFRESH)
        self.avalanches = _Slow(MOUNTAIN_REFRESH)
        self.snow = _Slow(MOUNTAIN_REFRESH)
        self.lock = asyncio.Lock()  # two screens asking at once: one read


class _Elsewhere:
    """Another point than the place (a place kept on the Map page, a point touched on it): its weather, its tide, its normals
    and its warnings, each kept as long as those of the place."""

    def __init__(self) -> None:
        self.point = _Slow(WEATHER_INTERVAL)
        self.tides = _Slow(TIDES_REFRESH)
        self.normals = _Slow(NORMALS_REFRESH)
        self.warnings = _Slow(ELSEWHERE_WARNINGS_REFRESH)
        self.lock = asyncio.Lock()  # two screens asking at once: one read


def weather_from_disk(kept: Any) -> WeatherData | None:
    """The weather of the place read back from the disk (``kept.py``): only an answer of ``/v1/point`` read less than
    ``WEATHER_KEEP`` ago, with the parts read with it; ``None`` otherwise."""
    if not isinstance(kept, dict):
        return None
    point, read_utc = kept.get("point"), kept.get("read_utc")
    if not isinstance(point, dict) or not isinstance(point.get("daily"), list) or not isinstance(read_utc, int) or isinstance(read_utc, bool):
        return None
    if not 0 <= time.time() - read_utc < WEATHER_KEEP.total_seconds():
        return None

    def part(name: str) -> dict[str, Any] | None:
        return kept[name] if isinstance(kept.get(name), dict) else None

    return WeatherData(
        point=point, tides=part("tides"), normals=part("normals"), station_wind=part("station_wind"), read_utc=read_utc,
        forest_fire=part("forest_fire"), pollen_index=part("pollen_index"), soil_moisture=part("soil_moisture"),
        climate_recent=part("climate_recent"),
        sargassum_gases=part("sargassum_gases"),
        eclipse=part("eclipse"),
    )  # fmt: skip


class VigieWeatherCoordinator(DataUpdateCoordinator[WeatherData]):
    """Reads the weather of the place of the entry, and what the card shows, every 10 minutes, its rain of now every 5 minutes;
    keeps it on disk (``kept.py``)."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: VigieClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {entry.title} weather", update_interval=WEATHER_INTERVAL)
        self.client = client
        self._cut = CutRetry()
        self.latitude: float = entry.data[CONF_LATITUDE]
        self.longitude: float = entry.data[CONF_LONGITUDE]
        self._kept = Kept(hass, cache_key(entry.entry_id))
        self._kept_places = Kept(hass, places_key(entry.entry_id))
        self._kept_parts = {part: Kept(hass, part_key(entry.entry_id, part)) for part in CARD_PARTS}
        self._tides = self._slow(TIDES_REFRESH, TIDES_KEEP)
        self._normals = self._slow(NORMALS_REFRESH, NORMALS_KEEP)
        self._spots = self._slow(SPOTS_REFRESH, SPOTS_KEEP, "spots")
        self._forest_fire = self._slow(FOREST_FIRE_REFRESH, FOREST_FIRE_KEEP)
        self._risks = self._slow(RISKS_REFRESH, RISKS_KEEP)
        self._water = self._slow(WATER_REFRESH, WATER_KEEP)
        self._pollen_index = self._slow(POLLEN_INDEX_REFRESH, POLLEN_INDEX_KEEP)
        self._soil_moisture = self._slow(SOIL_MOISTURE_REFRESH, SOIL_MOISTURE_KEEP)
        self._climate_recent = self._slow(CLIMATE_RECENT_REFRESH, CLIMATE_RECENT_KEEP)
        self._sargassum_gases = self._slow(SARGASSUM_GASES_REFRESH, SARGASSUM_GASES_KEEP)
        self._eclipse = self._slow(ECLIPSE_REFRESH, ECLIPSE_KEEP)
        self._activities: dict[str, _Slow] = {}
        self._activities_kept: dict[str, Any] = {}  # read back from the disk, taken when a spot is asked
        self._stations: OrderedDict[tuple[float, float, int | None, int], _Station] = OrderedDict()
        self._elsewhere: OrderedDict[tuple[float, float], _Elsewhere] = OrderedDict()
        self._ski_areas: OrderedDict[tuple[float, float], _Seldom] = OrderedDict()
        self._ski_runs: OrderedDict[str, _Seldom] = OrderedDict()  # by the id of the area
        self._beaches: OrderedDict[str, _Beach] = OrderedDict()
        self._overview = self._slow(MAP_REFRESH, MAP_KEEP, "overview")
        self._surf_overview = self._slow(MAP_REFRESH, MAP_KEEP, "surf_overview")
        # The places: nine pages in turn, a few seconds; the copy kept is served while they are read again.
        self._places = _Slow(PLACES_REFRESH, PLACES_KEEP, self._spawn)
        self._places.on_read = lambda: self._kept_places.save(lambda: {"places": self._places.kept()})
        self._map_lock = asyncio.Lock()  # two screens asking at once: one read
        self._places_lock = asyncio.Lock()

    def _spawn(self, job: Coroutine[Any, Any, Any]) -> Any:
        """A read in the background, cancelled with the entry."""
        assert self.config_entry is not None
        return self.config_entry.async_create_background_task(self.hass, job, f"{DOMAIN} read {self.config_entry.entry_id}")

    def _slow(self, period: timedelta, keep: timedelta, part: str | None = None) -> _Slow:
        """A part of the card; a read of it writes its own file (``part``, one of ``CARD_PARTS``), else the weather's."""
        slow = _Slow(period, keep, self._spawn)
        slow.on_read = self._save if part is None else lambda: self._save_part(part)
        return slow

    def _activity(self, spot_id: str) -> _Slow:
        slow = self._activities.get(spot_id)
        if slow is None:
            slow = self._activities[spot_id] = self._slow(ACTIVITIES_REFRESH, ACTIVITIES_KEEP, "activities")
            slow.restore(self._activities_kept.pop(spot_id, None))
        return slow

    def _parts(self) -> dict[str, _Slow]:
        """The small parts read with the weather, written in its file."""
        return {
            "tides": self._tides,
            "normals": self._normals,
            "forest_fire": self._forest_fire,
            "pollen_index": self._pollen_index,
            "soil_moisture": self._soil_moisture,
            "climate_recent": self._climate_recent,
            "sargassum_gases": self._sargassum_gases,
            "eclipse": self._eclipse,
            "risks": self._risks,
            "water": self._water,
        }

    def _card_parts(self) -> dict[str, _Slow]:
        """The parts with a file of their own, but the verdicts (one per spot, ``_activities_data``)."""
        return {"spots": self._spots, "overview": self._overview, "surf_overview": self._surf_overview}

    def _save(self) -> None:
        """Write the weather and its small parts, a minute from now at most (one write for the reads of that minute)."""
        self._kept.save(self._kept_data)

    def _save_part(self, part: str) -> None:
        """Write one part of ``CARD_PARTS`` in its file, a minute from now at most: the others are not written again."""
        if part == "activities":
            self._kept_parts[part].save(lambda: {"kept": self._activities_data()})
        else:
            self._kept_parts[part].save(lambda: {"kept": self._card_parts()[part].kept()})

    def _activities_data(self) -> dict[str, Any]:
        return {**self._activities_kept, **{spot: kept for spot, slow in self._activities.items() if (kept := slow.kept())}}

    def _kept_data(self) -> dict[str, Any]:
        return {
            "weather": asdict(self.data) if self.data is not None else None,
            "parts": {name: slow.kept() for name, slow in self._parts().items()},
        }

    async def async_restore(self) -> bool:
        """What the disk kept, read back before anything is asked of the instance. ``True`` when the weather of the place was
        read less than ``WEATHER_KEEP`` ago: it is the coordinator's data at once, and its first read can go in the background."""
        stored, places, *own = await asyncio.gather(
            self._kept.async_load(), self._kept_places.async_load(), *(self._kept_parts[part].async_load() for part in CARD_PARTS)
        )
        parts = dict(stored["parts"]) if isinstance(stored.get("parts"), dict) else {}
        # The file of an earlier version held every part: a part with no file of its own yet is taken from it, and written apart.
        moved = [part for part, kept in zip(CARD_PARTS, own, strict=True) if "kept" not in kept and parts.get(part) is not None]
        parts.update({part: kept["kept"] for part, kept in zip(CARD_PARTS, own, strict=True) if "kept" in kept})
        for name, slow in {**self._parts(), **self._card_parts()}.items():
            slow.restore(parts.get(name))
        if isinstance(parts.get("activities"), dict):
            # Only the verdicts young enough to be served again: the others would be written back for nothing.
            young = time.time() - ACTIVITIES_KEEP.total_seconds()
            self._activities_kept = {
                str(spot): kept for spot, kept in parts["activities"].items()
                if isinstance(kept, dict) and isinstance(kept.get("read_utc"), (int, float)) and kept["read_utc"] > young
            }  # fmt: skip
        self._places.restore(places.get("places"))
        for part in moved:
            restored = bool(self._activities_kept) if part == "activities" else self._card_parts()[part].kept() is not None
            if restored:
                self._save_part(part)
        weather = weather_from_disk(stored.get("weather"))
        if weather is None:
            return False
        self.async_set_updated_data(weather)
        return True

    async def _async_update_data(self) -> WeatherData:
        lat, lon = self.latitude, self.longitude
        # The point, the tide, the normals and the next eclipse do not depend on one another: they go out together. Only the point
        # can fail the update (the others keep their last value when they fail, see `_Slow`).
        point_read, tides, normals, eclipse = await asyncio.gather(
            self.client.point(lat, lon),
            self._tides.get(lambda: self.client.tides(lat, lon)),
            self._normals.get(lambda: self.client.climate_normals(lat, lon)),
            self._eclipse.get(lambda: self._eclipse_answer(lat, lon)),
            return_exceptions=True,
        )
        if isinstance(point_read, VigieError):
            raise UpdateFailed(str(point_read), retry_after=self._cut.wait_s(point_read, self.update_interval)) from point_read
        point = point_read
        if isinstance(point, BaseException):
            raise point
        self._cut.answered()
        if not isinstance(point, dict) or not isinstance(point.get("daily"), list):
            raise UpdateFailed("Unreadable answer: not an answer of /v1/point")
        for read in (tides, normals, eclipse):
            if isinstance(read, BaseException):
                raise read
        if isinstance(eclipse, dict):
            eclipse = with_local_offset(eclipse, self._zone(), point.get("utc_offset_s"), time.time())
        station = None
        forest_fire = pollen_index = soil_moisture = climate_recent = sargassum_gases = None
        if isinstance(normals, dict) and normals.get("status") == "available":
            # They depend on the normals saying where the place is, and not on each other: they go out together.
            # The forest fire danger, the pollen index and the soil: metropolitan France only (overseas the instance answers
            # `outside_coverage` without asking anyone). The gases of the sargassum: Martinique only (elsewhere the same).
            # Météo-France stations, the wind they measure now and what they measured yesterday: only where its climate sheets
            # are (France and its overseas territories).
            forest_fire, pollen_index, soil_moisture, climate_recent, sargassum_gases, answer = await asyncio.gather(
                self._forest_fire.get(lambda: self.client.forest_fire(lat, lon)),
                self._pollen_index.get(lambda: self.client.pollen_index(lat, lon)),
                self._soil_moisture.get(lambda: self.client.soil_moisture(lat, lon)),
                self._climate_recent.get(lambda: self.client.climate_recent(lat, lon)),
                self._sargassum_gases.get(lambda: self.client.sargassum_gases(lat, lon)),
                self._station_wind_answer(lat, lon),
            )
            if answer is not None:
                station = nearest_station(answer, lat, lon)
        self._save()  # written a minute from now, with the data this read gives
        return WeatherData(
            point=point,
            tides=tides if isinstance(tides, dict) else None,
            normals=normals if isinstance(normals, dict) else None,
            station_wind=station,
            read_utc=int(time.time()),
            forest_fire=forest_fire if isinstance(forest_fire, dict) else None,
            pollen_index=pollen_index if isinstance(pollen_index, dict) else None,
            soil_moisture=soil_moisture if isinstance(soil_moisture, dict) else None,
            climate_recent=climate_recent if isinstance(climate_recent, dict) else None,
            sargassum_gases=sargassum_gases if isinstance(sargassum_gases, dict) else None,
            eclipse=eclipse if isinstance(eclipse, dict) else None,
        )

    def async_track_rain_now(self) -> CALLBACK_TYPE:
        """Read the rain of now again at 3 min 30 s past each 5-minute boundary (UTC, ``RAIN_NOW_MINUTES``), or up to
        ``RAIN_NOW_SPREAD_S`` later, just after the radar image of those 5 minutes is out; the callback returned stops it (the entry calls it when it is unloaded)."""
        second = RAIN_NOW_SECOND + random.randrange(RAIN_NOW_SPREAD_S + 1)
        return async_track_utc_time_change(self.hass, self._rain_now_due, minute=RAIN_NOW_MINUTES, second=second)

    async def _rain_now_due(self, _now: datetime) -> None:
        await self.async_read_rain_now()

    async def async_read_rain_now(self) -> bool:
        """The rain of now read again between two reads of the weather (``with_rain_of_now``); ``True`` when it changed the data.
        Only where the rain is given by 5 minutes (``reads_rain_every_5_minutes``). A failure changes nothing: the next read says
        it again. The weather's own reads keep their schedule (``async_set_updated_data`` would put the next one 10 minutes off,
        and a read every 5 minutes of the rain would then hold it back for ever)."""
        if self.data is None or not reads_rain_every_5_minutes(self.data.point):
            return False
        try:
            answer = await self.client.rain_soon(self.latitude, self.longitude)
        except Exception as err:  # noqa: BLE001 - a read on a timer: nothing would catch it, and the next read says it again
            _LOGGER.debug("No rain of now this time: %s", err)
            return False
        data = self.data  # a read of the weather may have ended meanwhile: the rain is kept only when it is later
        point = with_rain_of_now(data.point, answer) if data is not None else None
        if data is None or point is None:
            return False
        self.data = replace(data, point=point)
        self.async_update_listeners()
        return True

    def _zone(self) -> tzinfo | None:
        """Home Assistant's time zone; ``None`` when it does not name one this computer knows."""
        try:
            return ZoneInfo(self.hass.config.time_zone)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            return None

    async def _eclipse_answer(self, lat: float, lon: float) -> dict[str, Any] | None:
        """The next solar eclipse the place sees, trimmed for the card (``eclipse_for_card``); ``None`` when none is due in the
        years of NASA's catalogue the instance gives (this year and the nine next)."""
        eclipse_id = next_eclipse_id(await self.client.eclipses(lat, lon), time.time())
        return None if eclipse_id is None else eclipse_for_card(await self.client.eclipse(eclipse_id, lat, lon))

    async def _station_wind_answer(self, lat: float, lon: float) -> Any:
        """The stations measuring the wind around the place; ``None`` when the instance could not give them this time."""
        try:
            return await self.client.station_wind(lon - STATION_BOX_DEG, lat - STATION_BOX_DEG, lon + STATION_BOX_DEG, lat + STATION_BOX_DEG)
        except VigieError as err:
            _LOGGER.debug("No measured wind this time: %s", err)
            return None

    async def async_spots(self) -> list[dict[str, Any]]:
        """The spots near the place, nearest first (read once a day)."""
        answer = await self._spots.get(self.client.surf_spots)
        return nearby_spots(answer, self.latitude, self.longitude)

    async def async_spot(self, spot_id: str) -> dict[str, Any] | None:
        """A spot of the instance, near the place or not, with its distance; ``None`` for an id the instance does not have."""
        return spot_of(await self._spots.get(self.client.surf_spots), spot_id, self.latitude, self.longitude)

    async def async_activities(self, spot_id: str) -> dict[str, Any] | None:
        """The verdicts of a spot of the instance (read every 30 minutes at most); ``None`` for an id it does not have."""
        if await self.async_spot(spot_id) is None:
            return None
        answer = await self._activity(spot_id).get(lambda: self.client.activities(spot_id))
        return answer if isinstance(answer, dict) else None

    async def async_beach(self, spot_id: str) -> dict[str, Any] | None:
        """A beach of the Sea page: a spot of the instance, near the place or kept with a star far from it (``None`` for an id
        it does not have), its forecast hour by hour, its verdicts, the water at its cell and its monitored bathing site, trimmed
        to what the page draws. A part that could not be read is ``None``."""
        near = await self.async_spot(spot_id)
        if near is None:
            return None
        beach = self._beaches.pop(spot_id, None) or _Beach()
        self._beaches[spot_id] = beach
        while len(self._beaches) > MAX_BEACHES:
            self._beaches.popitem(last=False)
        async with beach.lock:
            forecast = await beach.forecast.get(lambda: self.client.surf_forecast(spot_id))
            spot = forecast.get("spot") if isinstance(forecast, dict) and isinstance(forecast.get("spot"), dict) else {}
            lat, lon = _number(spot.get("lat")), _number(spot.get("lon"))
            if lat is not None and lon is not None:
                water, bathing, activities, seabed = await asyncio.gather(
                    beach.water.get(lambda: self.client.point(lat, lon)),
                    beach.bathing.get(lambda: self.client.bathing_sites(lat, lon, BATHING_ASK_KM)),
                    self.async_activities(spot_id),
                    beach.seabed.get(lambda: self.client.surf_seabed(spot_id)),
                )
            else:
                water, bathing = None, None
                activities, seabed = await asyncio.gather(self.async_activities(spot_id), beach.seabed.get(lambda: self.client.surf_seabed(spot_id)))
        now = int(time.time())
        trimmed = beach_forecast(forecast, now)
        return {
            "spot": {**near, **(trimmed["spot"] if trimmed else {})},
            "forecast": trimmed,
            "activities": beach_activities(activities, now),
            "water": beach_water(water),
            "bathing": bathing_site(bathing, spot),
            "outlook": beach_outlook(forecast, now),
            "weather": beach_weather(water, now),
            "seabed": beach_seabed(seabed),
        }

    async def async_map(self) -> dict[str, Any]:
        """Every spot of the Map page with its verdicts and the figures of its hour (read every ``MAP_REFRESH`` at most). An
        instance older than the overviews gives the spots without them; one that gives no spot, an empty map."""
        async with self._map_lock:
            spots, overview, surf = await asyncio.gather(
                self._spots.get(self.client.surf_spots),
                self._overview.get(self.client.activities_overview),
                self._surf_overview.get(self.client.surf_overview),
            )
        return map_spots(spots, overview, surf)

    async def _read_places(self) -> dict[str, Any]:
        first = await self.client.sea_places(0, PLACES_PAGE)
        if not isinstance(first, dict) or not isinstance(first.get("places"), list):
            raise VigieError("Unreadable answer: not an answer of /v1/sea/places")
        count = first["count"] if isinstance(first.get("count"), int) else len(first["places"])
        places = list(first["places"])
        # The pages in turn, never past MAX_PLACES nor past a page that brings nothing (an instance that ignores `offset`).
        while len(places) < min(count, MAX_PLACES):
            more = _list_of(await self.client.sea_places(len(places), PLACES_PAGE), "places")
            if not more:
                break
            places.extend(more)
        seen: set[str] = set()
        kept = []
        for place in places[:MAX_PLACES]:
            item = map_place(place)
            if item is not None and item[0] not in seen:
                seen.add(item[0])
                kept.append(item)
        return {**{key: first.get(key) for key in _PLACES_KEEP}, "fields": list(PLACE_FIELDS), "places": kept}

    async def async_places(self) -> dict[str, Any] | None:
        """The places of the French coast for the Map page, read once a day by pages; ``None`` when the instance has none
        (older than ``/v1/sea/places``) or could not give them yet."""
        async with self._places_lock:
            answer = await self._places.get(self._read_places)
        return answer if isinstance(answer, dict) else None

    async def async_place(self) -> dict[str, Any]:
        """The Place page: the known risks of the place (every ``RISKS_REFRESH``) and the rivers and groundwater near it (every
        ``WATER_REFRESH``), read together when the card asks; past their period but within their keep, the last answers are given
        at once and read again behind. A part that could not be read, or an instance older than these routes, is ``None``."""
        lat, lon = self.latitude, self.longitude
        risks, water = await asyncio.gather(
            self._risks.get(lambda: self.client.place_risks(lat, lon)),
            self._water.get(lambda: self.client.water_levels(lat, lon)),
        )
        return {"risks": place_risks(risks), "water": water_levels(water)}

    async def async_ski_areas(self, lat: float, lon: float) -> list[dict[str, Any]] | None:
        """The ski areas within ``SKI_AREAS_KM`` of a station, nearest first, read once a day for each place (``None`` from an
        instance without the route, or before a first answer)."""
        key = (round(lat, 3), round(lon, 3))
        areas = self._ski_areas.pop(key, None) or _Seldom(SKI_AREAS_REFRESH)
        self._ski_areas[key] = areas
        while len(self._ski_areas) > 2 * MAX_STATIONS:
            self._ski_areas.popitem(last=False)
        return ski_areas_near(await areas.get(lambda: self.client.ski_areas(lat, lon, SKI_AREAS_KM, SKI_AREAS_LIMIT)))

    async def async_ski_runs(self, area_id: str) -> dict[str, Any] | None:
        """The runs of a ski area (``ski_runs``), read once a day for each area, one read at a time; ``None`` from an instance
        without the route, or while a failed read waits to be tried again (``_Seldom``)."""
        runs = self._ski_runs.pop(area_id, None) or _Seldom(SKI_RUNS_REFRESH)
        self._ski_runs[area_id] = runs
        while len(self._ski_runs) > MAX_STATIONS:
            self._ski_runs.popitem(last=False)

        async def read() -> dict[str, Any] | None:
            return ski_runs(await self.client.ski_pistes(area_id))  # kept trimmed: the whole answer is up to 1.8 MB

        return await runs.get(read)

    async def async_station_areas(self, lat: float, lon: float, name: str | None) -> dict[str, Any]:
        """For the card's editor: the ski areas near a station, and the one it takes when none is chosen (``auto``, its id)."""
        areas = await self.async_ski_areas(lat, lon)
        auto = pick_ski_area(areas or [], area_id=None, name=name)
        return {"areas": areas, "auto": auto["id"] if auto else None}

    async def async_mountain(
        self, lat: float, lon: float, base_m: int | None, top_m: int | None, *, ski_area: str | None = None, name: str | None = None
    ) -> dict[str, Any]:
        """A station of the Mountain page: the weather at its top and at its base, and its avalanche bulletin, read every
        ``MOUNTAIN_REFRESH`` at most. A part that could not be read is ``None``.

        An altitude left out is the one of the station's ski area (``pick_ski_area``: the one chosen, ``ski_area``, else the
        nearest of its ``name``, else the one it stands in): its highest lift end for the top, its lowest for the base. Without
        an area the base is the altitude of the model's cell, and without a top nothing is read at a height (``top_m`` ``None``
        in the answer). The answer says the altitudes read and the area they come from (``area``, ``None`` when both were typed), and
        the area whose landscape the page draws (``landscape_area``: the station's own, its altitudes typed or not)."""
        area = None
        # The areas near (read once a day for each place): the station's own when an altitude is left out, the others listed under
        # the page, and the one whose runs are drawn (the area of the altitudes, else the one chosen or named, never only the nearest).
        areas = await self.async_ski_areas(lat, lon) or []
        if top_m is None or base_m is None:
            area = pick_ski_area(areas, area_id=ski_area, name=name)
            if top_m is None:
                top_m = _height(area, "top_m")
            foot = _height(area, "foot_m")
            if base_m is None and foot is not None and (top_m is None or foot < top_m):
                base_m = foot
        heights = {"area": area, "top_m": top_m, "base_m": base_m}
        if top_m is None:
            return {"top": None, "base": None, "avalanches": None, "snow": None, "runs": None, "landscape_area": None, "nearby": [], "elevation_ignored": False, **heights}
        runs_of = area or (pick_ski_area(areas, area_id=ski_area, name=name) if (ski_area or name) else None)
        key = (round(lat, 4), round(lon, 4), base_m, top_m)
        station = self._stations.pop(key, None) or _Station()
        self._stations[key] = station
        while len(self._stations) > MAX_STATIONS:
            self._stations.popitem(last=False)

        async def weather() -> tuple[Any, Any, Any]:
            async with station.lock:
                return await asyncio.gather(
                    station.top.get(lambda: self.client.point(lat, lon, elevation_m=top_m, marine=False)),
                    station.base.get(lambda: self.client.point(lat, lon, elevation_m=base_m, marine=False)),
                    station.avalanches.get(lambda: self.client.avalanches(lat, lon)),
                )

        async def no_runs() -> None:
            return None

        # The runs are read with the weather, not after it: a slow read of them never holds the page longer than the weather.
        (top, base, avalanches), runs = await asyncio.gather(weather(), self.async_ski_runs(runs_of["id"]) if runs_of else no_runs())
        top_point, base_point = mountain_point(top, top_m), mountain_point(base, base_m)
        # The snow from the base to the top: the base asked, else the altitude of the model's cell the base was read at.
        base_alt = base_m if base_m is not None else ((base_point or {}).get("coordinates") or {}).get("elevation_m")
        snow = None
        if isinstance(base_alt, int) and not isinstance(base_alt, bool) and 0 <= base_alt < top_m:
            async with station.lock:
                snow = await station.snow.get(lambda: self.client.snow_depth(lat, lon, base_alt, top_m))
        return {
            "top": top_point,
            "base": base_point,
            "avalanches": mountain_avalanches(avalanches),
            "snow": mountain_snow(snow),
            "runs": runs,
            "landscape_area": runs_of,
            "nearby": nearby_areas(areas, (runs_of or {}).get("id")),
            # The instance answered, but without the altitude asked: older than `GET /v1/point?elevation=`.
            "elevation_ignored": (top_point is None and isinstance(top, dict) and isinstance(top.get("daily"), list))
            or (base_point is None and base_m is not None and isinstance(base, dict) and isinstance(base.get("daily"), list)),
            **heights,
        }

    async def async_elsewhere(self, lat: float, lon: float, river_radius_km: float) -> dict[str, Any] | None:
        """Another point than the place, for the card shown there (ADR 0081): the answer of ``/v1/point`` with the sea, and the
        tide, the normals and the answer of ``/v1/vigilances`` of that point, each read when a card asks and kept as long as
        those of the place (``MAX_ELSEWHERE`` points at most, the oldest asked goes first). ``None`` while the weather of the
        point could not be read; a part that could not be read is ``None``. The other parts of the place (the station's wind,
        the forest fire danger, the pollen...) are not read for another point."""
        key = (round(lat, 3), round(lon, 3))
        point = self._elsewhere.pop(key, None) or _Elsewhere()
        self._elsewhere[key] = point
        while len(self._elsewhere) > MAX_ELSEWHERE:
            self._elsewhere.popitem(last=False)
        async with point.lock:
            weather, tides, normals, warnings = await asyncio.gather(
                point.point.get(lambda: self.client.point(lat, lon)),
                point.tides.get(lambda: self.client.tides(lat, lon)),
                point.normals.get(lambda: self.client.climate_normals(lat, lon)),
                point.warnings.get(lambda: self.client.vigilances(lat, lon, river_radius_km)),
            )
        if not isinstance(weather, dict) or not isinstance(weather.get("daily"), list) or point.point.read_utc is None:
            return None
        return {
            "point": weather,
            "read_utc": int(point.point.read_utc),
            "tides": tides if isinstance(tides, dict) else None,
            "normals": normals if isinstance(normals, dict) else None,
            "warnings": warnings,
            "warnings_read_utc": point.warnings.read_utc,
        }


def utc_datetime(timestamp: int) -> datetime:
    """A UTC epoch second as an aware datetime."""
    return datetime.fromtimestamp(timestamp, tz=UTC)
