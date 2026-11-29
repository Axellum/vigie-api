"""The beaches and the ski areas of France, near a point (``GET /v1/beaches``, ``GET /v1/ski/areas``).

The files are ``app/data/beaches.json.gz`` and ``app/data/ski-areas.json.gz`` (``tools/build_beaches_ski_areas.py``: the IGN's BD TOPO
and OpenStreetMap; nothing is read from them at run time). A catalogue says where a beach or a ski area is, never whether it is open,
monitored or safe today, and holds no forecast: the weather of a place is ``GET /v1/point``.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points
from shapely.prepared import PreparedGeometry, prep

from app.attribution import credit_text
from app.models.beaches import Beach, BeachList, SkiArea, SkiAreaList
from app.services.geodesy import haversine_km
from app.services.sea_places import fold

DATA = Path(__file__).resolve().parents[1] / "data"
BEACHES_FILE = DATA / "beaches.json.gz"
SKI_AREAS_FILE = DATA / "ski-areas.json.gz"
MAX_RADIUS_KM = 200.0

BEACHES_LICENCE = "ODbL-1.0 (OpenStreetMap), Licence Ouverte 2.0 (IGN, BD TOPO)"
BEACHES_NOTE = (
    "A catalogue of beaches, not a forecast and not a statement that a beach is monitored, open or safe today. `water` says whether "
    "the beach is by the sea or on a lake or a river, as worked out by Vigie from the IGN's land and sea limit; `distance_km` is "
    "worked out by Vigie too."
)
BEACHES_DERIVED = ["id", "water", "distance_km", "merge of the IGN's beaches and those of OpenStreetMap"]
SKI_LICENCE = "ODbL-1.0 (OpenStreetMap), Licence Ouverte 2.0 (IGN, BD TOPO and RGE ALTI)"
SKI_NOTE = (
    "A catalogue of ski areas, not a statement that an area is open or has snow. The lifts are the IGN's lifts in service whose "
    "middle is inside the area (French lifts only); `foot_m` and `top_m` are the lowest and the highest ground at their ends (the "
    "stations, IGN RGE ALTI), `null` when no lift gives a height. The weather at a height is `GET /v1/point?elevation=`."
)
SKI_DERIVED = ["id", "distance_km", "lifts", "lift_kinds", "foot_m", "top_m"]


@dataclass(frozen=True)
class BeachEntry:
    beach: Beach
    text: str  # what ``q`` is looked for in: the name, without accents or capitals


@dataclass(frozen=True)
class AreaEntry:
    area: SkiArea
    text: str
    outline: BaseGeometry
    inside: PreparedGeometry


@lru_cache(maxsize=2)
def _read(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


@lru_cache(maxsize=1)
def beach_entries() -> tuple[BeachEntry, ...]:
    found = []
    for raw in _read(BEACHES_FILE)["beaches"]:
        beach = Beach(**raw)
        found.append(BeachEntry(beach, fold(beach.name)))
    return tuple(found)


@lru_cache(maxsize=1)
def area_entries() -> tuple[AreaEntry, ...]:
    found = []
    for raw in _read(SKI_AREAS_FILE)["areas"]:
        outline = shape(raw["shape"])
        area = SkiArea(**{k: v for k, v in raw.items() if k != "shape"})
        found.append(AreaEntry(area, fold(area.name), outline, prep(outline)))
    return tuple(found)


def _in_box(lat: float, lon: float, bbox: Optional[tuple[float, float, float, float]]) -> bool:
    return bbox is None or (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3])


def _credit() -> str:
    # Both sources, always: the list of beaches is one database made of the two (and the lifts and the coastline are the IGN's).
    return credit_text("ign_bdtopo", "osm_beaches_ski")


def _ski_credit() -> str:
    # The heights of the ski areas are the ground at their lift stations, from the IGN's RGE ALTI (ADR 0059).
    return credit_text("ign_bdtopo", "ign_rge_alti", "osm_beaches_ski")


def search_beaches(
    near: Optional[tuple[float, float]],
    radius_km: float,
    bbox: Optional[tuple[float, float, float, float]],
    q: Optional[str],
    water: Optional[Literal["sea", "inland"]],
    limit: int,
    offset: int,
) -> BeachList:
    """The beaches that match every filter given. With ``near`` they come nearest first (``distance_km`` set), else by name."""
    wanted = fold(q.strip()) if q and q.strip() else None
    matched: list[Beach] = []
    for entry in beach_entries():
        beach = entry.beach
        if (
            (water and beach.water != water)
            or (wanted and wanted not in entry.text)
            or not _in_box(beach.lat, beach.lon, bbox)
        ):
            continue
        if near:
            distance = haversine_km(near[0], near[1], beach.lat, beach.lon)
            if distance > radius_km:
                continue
            beach = beach.model_copy(update={"distance_km": round(distance, 1)})
        matched.append(beach)
    if near:
        matched.sort(key=lambda b: (b.distance_km or 0.0, b.id))
    page = matched[offset : offset + limit]
    data = _read(BEACHES_FILE)
    return BeachList(
        count=len(matched),
        returned=len(page),
        limit=limit,
        offset=offset,
        beaches=page,
        osm_data_utc=data["osm_data_utc"],
        ign_read_utc=data["ign_read_utc"],
        note=BEACHES_NOTE,
        derived=BEACHES_DERIVED,
        licence=BEACHES_LICENCE,
        attribution=_credit(),
    )


def edge_distance_km(entry: AreaEntry, lat: float, lon: float) -> float:
    """``0`` inside the area, else the distance to the nearest point of its outline."""
    point = Point(lon, lat)
    if entry.inside.contains(point):
        return 0.0
    edge = nearest_points(entry.outline, point)[0]
    return haversine_km(lat, lon, edge.y, edge.x)


def search_ski_areas(
    near: Optional[tuple[float, float]],
    radius_km: float,
    bbox: Optional[tuple[float, float, float, float]],
    q: Optional[str],
    limit: int,
    offset: int,
) -> SkiAreaList:
    """The ski areas that match every filter given. With ``near`` they come nearest first (``distance_km`` set), else by name."""
    wanted = fold(q.strip()) if q and q.strip() else None
    matched: list[SkiArea] = []
    for entry in area_entries():
        area = entry.area
        if wanted and wanted not in entry.text:
            continue
        if bbox and not (
            area.bbox[0] <= bbox[2] and bbox[0] <= area.bbox[2] and area.bbox[1] <= bbox[3] and bbox[1] <= area.bbox[3]
        ):
            continue
        if near:
            distance = edge_distance_km(entry, near[0], near[1])
            if distance > radius_km:
                continue
            area = area.model_copy(update={"distance_km": round(distance, 1)})
        matched.append(area)
    if near:
        matched.sort(key=lambda a: (a.distance_km or 0.0, a.id))
    page = matched[offset : offset + limit]
    data = _read(SKI_AREAS_FILE)
    return SkiAreaList(
        count=len(matched),
        returned=len(page),
        limit=limit,
        offset=offset,
        areas=page,
        osm_data_utc=data["osm_data_utc"],
        ign_read_utc=data["ign_read_utc"],
        note=SKI_NOTE,
        derived=SKI_DERIVED,
        licence=SKI_LICENCE,
        attribution=_ski_credit(),
    )
