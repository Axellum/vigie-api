"""The snow on the ground from the base to the top of a place (``GET /v1/snow/depth``, ADR 0053).

The massif of the position is found offline, with the shapes of the avalanche bulletins (``meteofrance-bra-massifs.geojson.gz``, 35 massifs of the Alps,
Corsica and the Pyrenees); Météo-France's model covers more massifs (59 on 2026-11-29: the Vosges, the Jura, the Massif central and the Spanish and
Andorran Pyrenees too), but without a shape Vigie cannot place a position in them, and says ``outside_coverage``.

The depths are the model's, on flat ground, at the levels of its grid (every 300 m) between the base and the top asked; the base and the top
themselves are added, in a straight line between the two levels around them when they are not on the grid (``interpolated``, named in ``derived``).
The station is a measure: the nearest one of Météo-France's snow network, within ``STATION_RADIUS_KM``, that measured in the last ``STATION_MAX_AGE_S``
and stands between the base and the top (``STATION_ALTITUDE_MARGIN_M`` of margin). The model and the station can differ a lot (a station of a ski area
may measure a groomed or a snowmade piste): both are given, neither replaces the other.
"""

from __future__ import annotations

import math
from typing import Optional

from app import clock
from app.attribution import credit_text
from app.collectors.meteofrance_bra import get_bra_index, massif_code
from app.collectors.meteofrance_snow import (
    MODEL_LEVEL_STEP_M,
    MeteoFranceNivoCollector,
    MeteoFranceSnowModelCollector,
    NivoObservation,
)
from app.models.snow import SnowDepthResponse, SnowLevel, SnowMassif, SnowStation

CREDIT_MODEL = ("meteofrance_snow_model",)
CREDIT_STATION = ("meteofrance_nivo",)
STATION_RADIUS_KM = 15.0
STATION_MAX_AGE_S = 36 * 3600
STATION_ALTITUDE_MARGIN_M = 300
NOTE = (
    "Depths of Météo-France's snow model for the massif, on flat ground: a mean for the massif at each altitude, not a measure of the place, and "
    "not the depth of a piste. The station, when there is one, is a measure at its own altitude."
)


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
    credits = CREDIT_MODEL + (CREDIT_STATION if station is not None else ())
    derived = ["massif", "station.distance_km"] if station is not None else ["massif"]
    try:
        if model is None:
            raise RuntimeError("no snow model")
        day = await model.fetch_day()
    except Exception:
        return SnowDepthResponse(
            status="unavailable",
            massif=massif,
            station=station,
            derived=derived,
            note="Météo-France's snow model cannot be read right now; try again later.",
            attribution=credit_text(*credits),
            **base,
        )
    levels, interpolated = levels_between(day.depths.get(code, {}), base_m, top_m)
    if interpolated:
        derived.append("levels.interpolated")
    return SnowDepthResponse(
        status="available" if levels else "unavailable",
        massif=massif,
        model_date=day.date,
        levels=levels,
        station=station,
        derived=derived,
        note=NOTE if levels else "Météo-France's snow model gave no depth for this massif on its newest day.",
        attribution=credit_text(*credits),
        **base,
    )
