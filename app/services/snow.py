"""The snow on the ground from the base to the top of a place (``GET /v1/snow/depth``, ADR 0053).

The massif of the position is found offline, with the shapes of the avalanche bulletins (``meteofrance-bra-massifs.geojson.gz``, 35 massifs of the Alps,
Corsica and the Pyrenees); Météo-France's model covers more massifs (59 on 2026-11-29: the Vosges, the Jura, the Massif central and the Spanish and
Andorran Pyrenees too), but without a shape Vigie cannot place a position in them, and says ``outside_coverage``.

The depths are the model's, on flat ground, at the levels of its grid (every 300 m) between the base and the top asked; the base and the top
themselves are added, in a straight line between the two levels around them when they are not on the grid (``interpolated``, named in ``derived``).
The slopes, when they are asked, are the model's own levels around the place, by aspect, with nothing worked out in between.
The station is a measure: the nearest one of Météo-France's snow network, within ``STATION_RADIUS_KM``, that measured in the last ``STATION_MAX_AGE_S``
and stands between the base and the top (``STATION_ALTITUDE_MARGIN_M`` of margin). The model and the station can differ a lot (a station of a ski area
may measure a groomed or a snowmade piste): both are given, neither replaces the other.

A model that stopped (more than ``MODEL_MAX_AGE_DAYS`` old) is not shown any more: the readings of the climatological posts are given
instead, each at its own place (ADR 0132).
"""

from __future__ import annotations

import math
from dataclasses import asdict
from datetime import UTC, date, datetime
from typing import Optional

from app import clock
from app.attribution import credit_text
from app.collectors.meteofrance_bra import get_bra_index, massif_code
from app.collectors.meteofrance_snow import (
    MODEL_ASPECTS,
    MODEL_LEVEL_STEP_M,
    MeteoFranceNivoCollector,
    MeteoFranceSnowModelCollector,
    MeteoFranceSnowPostsCollector,
    NivoObservation,
    PostReading,
    SnowModelDay,
)
from app.models.snow import (
    SnowByAspect,
    SnowDepthResponse,
    SnowLevel,
    SnowMassif,
    SnowMeasure,
    SnowSlopesLevel,
    SnowStation,
)

CREDIT_MODEL = ("meteofrance_snow_model",)
CREDIT_STATION = ("meteofrance_nivo",)
STATION_RADIUS_KM = 15.0
STATION_MAX_AGE_S = 36 * 3600
STATION_ALTITUDE_MARGIN_M = 300
# The model is rewritten every day; past this age its depths are no longer given. Measured over the winter 2025-2026: an older map of
# the model is wrong by more than 20 cm in the middle case, or 40 cm in two cases out of ten, after about two weeks (ADR 0132).
MODEL_MAX_AGE_DAYS = 14
MEASURE_MAX_AGE_DAYS = 3
MEASURES_GIVEN = 3
CREDIT_POSTS = ("meteofrance_snow_posts",)
STOPPED_NOTE = (
    "Météo-France's snow model has not given a new day for more than 14 days: its depths are no longer shown. The measures, when there are "
    "any, are what its climatological posts read at their own places and altitudes, not the depth of the ski area or of a piste."
)
NOTE = (
    "Depths of Météo-France's snow model for the massif, on flat ground: a mean for the massif at each altitude, not a measure of the place, and "
    "not the depth of a piste. The station, when there is one, is a measure at its own altitude."
)

BY_ASPECT_NOTE = " The depths by aspect are the model's on slopes: they too are a mean for the massif."


def _distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))


def levels_between(depths: dict[int, int], base_m: int, top_m: int) -> tuple[list[SnowLevel], bool]:
    """The top, the levels of the model strictly between, and the base, from the top down; and whether one depth was interpolated.
    A base or a top that falls outside the model's levels, or between two levels one of which is missing, is left out (nothing is extended)."""

    def at(elevation: int) -> Optional[SnowLevel]:
        if elevation in depths:
            return SnowLevel(elevation_m=elevation, depth_cm=depths[elevation], interpolated=False)
        low = elevation // MODEL_LEVEL_STEP_M * MODEL_LEVEL_STEP_M
        high = low + MODEL_LEVEL_STEP_M
        if low not in depths or high not in depths:
            return None
        depth = depths[low] + (depths[high] - depths[low]) * (elevation - low) / MODEL_LEVEL_STEP_M
        return SnowLevel(elevation_m=elevation, depth_cm=round(depth), interpolated=True)

    inner = [SnowLevel(elevation_m=a, depth_cm=depths[a], interpolated=False) for a in sorted(depths, reverse=True) if base_m < a < top_m]
    top, base = at(top_m), at(base_m)
    levels = ([top] if top else []) + inner + ([base] if base else [])
    return levels, any(level.interpolated for level in levels)


def slopes_around(slopes: dict[int, dict[tuple[int, str], int]], base_m: int, top_m: int) -> Optional[SnowByAspect]:
    """The slopes of every level of the model from the one at or above the top to the one at or below the base, from the top down."""
    low = base_m // MODEL_LEVEL_STEP_M * MODEL_LEVEL_STEP_M
    high = -(-top_m // MODEL_LEVEL_STEP_M) * MODEL_LEVEL_STEP_M
    levels = [
        SnowSlopesLevel(
            elevation_m=altitude,
            slope_20_cm=[slopes[altitude].get((20, aspect)) for aspect in MODEL_ASPECTS],
            slope_40_cm=[slopes[altitude].get((40, aspect)) for aspect in MODEL_ASPECTS],
        )
        for altitude in sorted(slopes, reverse=True)
        if low <= altitude <= high
    ]
    return SnowByAspect(aspects=list(MODEL_ASPECTS), levels=levels) if levels else None


def model_too_old(day: str, now_utc: float) -> bool:
    """Whether a day of the model (YYYY-MM-DD) is too old to be shown."""
    return (datetime.fromtimestamp(now_utc, tz=UTC).date() - date.fromisoformat(day)).days > MODEL_MAX_AGE_DAYS


def measures_near(
    readings: list[PostReading], *, lat: float, lon: float, base_m: int, top_m: int, now_utc: float
) -> list[SnowMeasure]:
    """The nearest recent readings of the posts between the base and the top (with the margin), the highest first."""
    today = datetime.fromtimestamp(now_utc, tz=UTC).date()
    found = []
    for reading in readings:
        if (today - datetime.fromtimestamp(reading.observed_utc, tz=UTC).date()).days > MEASURE_MAX_AGE_DAYS:
            continue
        if not base_m - STATION_ALTITUDE_MARGIN_M <= reading.elevation_m <= top_m + STATION_ALTITUDE_MARGIN_M:
            continue
        distance = _distance_km(lat, lon, reading.lat, reading.lon)
        if distance <= STATION_RADIUS_KM:
            found.append(SnowMeasure(**asdict(reading), distance_km=round(distance, 1)))
    nearest = sorted(found, key=lambda m: m.distance_km)[:MEASURES_GIVEN]
    return sorted(nearest, key=lambda m: -m.elevation_m)


def nearest_station(
    stations: list[NivoObservation], *, lat: float, lon: float, base_m: int, top_m: int, now_utc: float
) -> Optional[SnowStation]:
    """The nearest station within the radius that measured recently, between the base and the top (with the margin)."""
    best: Optional[SnowStation] = None
    for obs in stations:
        if now_utc - obs.observed_utc > STATION_MAX_AGE_S:
            continue
        if not base_m - STATION_ALTITUDE_MARGIN_M <= obs.elevation_m <= top_m + STATION_ALTITUDE_MARGIN_M:
            continue
        distance = _distance_km(lat, lon, obs.lat, obs.lon)
        if distance > STATION_RADIUS_KM or (best is not None and distance >= best.distance_km):
            continue
        best = SnowStation(
            name=obs.name,
            lat=obs.lat,
            lon=obs.lon,
            elevation_m=obs.elevation_m,
            distance_km=round(distance, 1),
            observed_utc=obs.observed_utc,
            depth_cm=obs.depth_cm,
            fresh_cm=obs.fresh_cm,
        )
    return best


async def query_snow_depth(
    model: Optional[MeteoFranceSnowModelCollector],
    nivo: Optional[MeteoFranceNivoCollector],
    *,
    lat: float,
    lon: float,
    base_m: int,
    top_m: int,
    posts: Optional[MeteoFranceSnowPostsCollector] = None,
    by_aspect: bool = False,
) -> SnowDepthResponse:
    """The snow on the ground of a place, or why there is none."""
    base = {"lat": lat, "lon": lon, "base_m": base_m, "top_m": top_m}
    regions = get_bra_index().matches(lat, lon)
    code = massif_code(regions[0]) if regions else None
    if code is None:
        return SnowDepthResponse(
            status="outside_coverage",
            note="The snow on the ground is given for the 35 massifs of Météo-France's avalanche bulletins (Alps, Corsica, Pyrenees): nothing is "
            "estimated elsewhere.",
            attribution=credit_text(*CREDIT_MODEL),
            **base,
        )
    massif = SnowMassif(code=code, name=regions[0].name)
    station: Optional[SnowStation] = None
    if nivo is not None:
        try:
            stations = await nivo.fetch_stations()
            station = nearest_station(stations, lat=lat, lon=lon, base_m=base_m, top_m=top_m, now_utc=clock.wall())
        except Exception:
            station = None  # the measure is a complement: without it the model is still given
    day: Optional[SnowModelDay] = None
    try:
        day = await model.fetch_day() if model is not None else None
    except Exception:
        day = None
    stopped = day is not None and model_too_old(day.date, clock.wall())
    measures: list[SnowMeasure] = []
    if (day is None or stopped) and posts is not None:
        try:
            readings = await posts.fetch_readings()
            measures = measures_near(readings, lat=lat, lon=lon, base_m=base_m, top_m=top_m, now_utc=clock.wall())
        except Exception:
            measures = []  # no measure is given: nothing stands in for it
    credits = CREDIT_MODEL + (CREDIT_STATION if station is not None else ()) + (CREDIT_POSTS if measures else ())
    derived = ["massif"] + (["station.distance_km"] if station is not None else [])
    derived += ["measures.distance_km"] if measures else []
    given = {"massif": massif, "station": station, "measures": measures, "derived": derived, "attribution": credit_text(*credits)}
    if day is None:
        return SnowDepthResponse(
            status="unavailable", note="Météo-France's snow model cannot be read right now; try again later.", **given, **base
        )
    if stopped:
        return SnowDepthResponse(status="unavailable", model_date=day.date, note=STOPPED_NOTE, **given, **base)
    levels, interpolated = levels_between(day.depths.get(code, {}), base_m, top_m)
    if interpolated:
        derived.append("levels.interpolated")
    slopes = slopes_around(day.slopes.get(code, {}), base_m, top_m) if by_aspect and levels else None
    return SnowDepthResponse(
        status="available" if levels else "unavailable",
        model_date=day.date,
        levels=levels,
        by_aspect=slopes,
        note=NOTE + (BY_ASPECT_NOTE if slopes else "") if levels else "Météo-France's snow model gave no depth for this massif on its newest day.",
        **given,
        **base,
    )
