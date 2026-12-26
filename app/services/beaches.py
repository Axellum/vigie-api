"""The beaches and the ski areas of France and of other countries, near a point (``GET /v1/beaches``, ``GET /v1/ski/areas``).

The files of France are ``app/data/beaches.json.gz`` and ``app/data/ski-areas.json.gz`` (``tools/build_beaches_ski_areas.py``: the
IGN's BD TOPO and RGE ALTI, and OpenStreetMap); those of the other countries ``app/data/beaches-abroad.json.gz`` and
``app/data/ski-areas-abroad.json.gz`` (``tools/build_beaches_ski_areas_abroad.py``: OpenStreetMap, and the Copernicus DEM for the
heights; ADR 0067). Nothing is read from the sources at run time. A catalogue says where a beach or a ski area is, never whether it is
open, monitored or safe today, and holds no forecast: the weather of a place is ``GET /v1/point``.
"""

from __future__ import annotations

import gzip
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points
from shapely.prepared import PreparedGeometry, prep

from app import clock
from app.attribution import credit_text
from app.etag import etag_of
from app.models.beaches import Beach, BeachFlag, BeachList, SkiArea, SkiAreaList
from app.services.geodesy import haversine_km
from app.services.sea_places import fold

DATA = Path(__file__).resolve().parents[1] / "data"
BEACHES_FILE = DATA / "beaches.json.gz"
SKI_AREAS_FILE = DATA / "ski-areas.json.gz"
BEACHES_ABROAD_FILE = DATA / "beaches-abroad.json.gz"
SKI_AREAS_ABROAD_FILE = DATA / "ski-areas-abroad.json.gz"
FRANCE = "FR"  # the country of every place of the files of France, overseas departments included
MAX_RADIUS_KM = 200.0

BEACHES_LICENCE = "ODbL-1.0 (OpenStreetMap), Licence Ouverte 2.0 (IGN, BD TOPO)"
BEACHES_NOTE = (
    "A catalogue of beaches, not a forecast and not a statement that a beach is monitored, open or safe today. `water` says whether "
    "the beach is by the sea or on a lake or a river, as worked out by Vigie from a coastline: the IGN's land and sea limit in "
    "France, OpenStreetMap's coastline elsewhere; `distance_km` is worked out by Vigie too. `exposure` says, in France, whether a "
    "beach by the sea faces the open sea, and is null when that is not sure. Outside France the beaches are OpenStreetMap's alone."
)
BEACHES_DERIVED = ["id", "water", "exposure", "distance_km", "country", "merge of the IGN's beaches and those of OpenStreetMap"]
BEACH_MAP_FIELDS = ("id", "name", "lat", "lon", "water", "country", "flag")
BEACH_MAP_NOTE = (
    "A catalogue of beaches for a map, not a forecast and not a statement that a beach is monitored, open or safe today. `water` says "
    "whether the beach is by the sea or on a lake or a river, as worked out by Vigie from a coastline: the IGN's land and sea limit in "
    "France, OpenStreetMap's coastline elsewhere. `flag` is always null today (no official surveillance feed). Outside France the "
    "beaches are OpenStreetMap's alone."
)
SKI_LICENCE = "ODbL-1.0 (OpenStreetMap), Licence Ouverte 2.0 (IGN, BD TOPO and RGE ALTI), Copernicus DEM GLO-90 licence (heights outside France)"
SKI_NOTE = (
    "A catalogue of ski areas, not a statement that an area is open or has snow. The lifts are those in service whose middle is "
    "inside the area: in France the IGN's (French lifts only), elsewhere OpenStreetMap's. `foot_m` and `top_m` are the lowest and "
    "the highest ground at their ends (the stations): the IGN's RGE ALTI in France, the Copernicus DEM GLO-90 elsewhere (a surface "
    "model at 90 m, trees and buildings included); `null` when no lift gives a height. The weather at a height is "
    "`GET /v1/point?elevation=`."
)
SKI_DERIVED = ["id", "distance_km", "country", "lifts", "lift_kinds", "foot_m", "top_m"]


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


@dataclass(frozen=True)
class _BeachCatalog:
    entries: tuple[BeachEntry, ...]
    osm_data_utc: str
    ign_read_utc: str


@dataclass(frozen=True)
class _AreaCatalog:
    entries: tuple[AreaEntry, ...]
    osm_data_utc: str
    ign_read_utc: str


def _read(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def _name_key(name: str) -> str:
    """The order by name of the files (``slug`` of the build tools): ASCII, lower case, any other character a hyphen."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


@lru_cache(maxsize=1)
def _beach_catalog() -> _BeachCatalog:
    fr_data = _read(BEACHES_FILE)
    abroad_data = _read(BEACHES_ABROAD_FILE)
    found = [
        BeachEntry(beach, fold(beach.name))
        for beach in (Beach(**raw, country=FRANCE) for raw in fr_data["beaches"])
    ]
    found += [
        BeachEntry(beach, fold(beach.name))
        for beach in (Beach(**raw) for raw in abroad_data["beaches"])
    ]
    entries = tuple(sorted(found, key=lambda e: (_name_key(e.beach.name), e.beach.id)))
    return _BeachCatalog(
        entries=entries,
        osm_data_utc=min(fr_data["osm_data_utc"], abroad_data["osm_data_utc"]),
        ign_read_utc=fr_data["ign_read_utc"],
    )


@lru_cache(maxsize=1)
def _area_catalog() -> _AreaCatalog:
    fr_data = _read(SKI_AREAS_FILE)
    abroad_data = _read(SKI_AREAS_ABROAD_FILE)
    found: list[AreaEntry] = []
    for data, country in ((fr_data, {"country": FRANCE}), (abroad_data, {})):
        for raw in data["areas"]:
            outline = shape(raw["shape"])
            area = SkiArea(**{k: v for k, v in raw.items() if k != "shape"}, **country)
            found.append(AreaEntry(area, fold(area.name), outline, prep(outline)))
    entries = tuple(sorted(found, key=lambda e: (_name_key(e.area.name), e.area.id)))
    return _AreaCatalog(
        entries=entries,
        osm_data_utc=min(fr_data["osm_data_utc"], abroad_data["osm_data_utc"]),
        ign_read_utc=fr_data["ign_read_utc"],
    )


def beach_entries() -> tuple[BeachEntry, ...]:
    """The beaches of France and of the other countries, in one order by name."""
    return _beach_catalog().entries


def area_entries() -> tuple[AreaEntry, ...]:
    """The ski areas of France and of the other countries, in one order by name."""
    return _area_catalog().entries


def _in_box(lat: float, lon: float, bbox: Optional[tuple[float, float, float, float]]) -> bool:
    return bbox is None or (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3])


def _credit() -> str:
    # Both sources, always: the list of beaches is one database made of the two (and the lifts and the coastline are the IGN's).
    return credit_text("ign_bdtopo", "osm_beaches_ski")


def _ski_credit() -> str:
    # The heights of the ski areas are the ground at their lift stations: the IGN's RGE ALTI in France (ADR 0059), the Copernicus
    # DEM elsewhere (ADR 0067), whose licence asks for its notice wherever heights made from it are shown.
    return credit_text("ign_bdtopo", "ign_rge_alti", "osm_beaches_ski", "copernicus_dem")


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
    catalog = _beach_catalog()
    wanted = fold(q.strip()) if q and q.strip() else None
    matched: list[Beach] = []
    for entry in catalog.entries:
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
    return BeachList(
        count=len(matched),
        returned=len(page),
        limit=limit,
        offset=offset,
        beaches=page,
        osm_data_utc=catalog.osm_data_utc,
        ign_read_utc=catalog.ign_read_utc,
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
    catalog = _area_catalog()
    wanted = fold(q.strip()) if q and q.strip() else None
    matched: list[SkiArea] = []
    for entry in catalog.entries:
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
    return SkiAreaList(
        count=len(matched),
        returned=len(page),
        limit=limit,
        offset=offset,
        areas=page,
        osm_data_utc=catalog.osm_data_utc,
        ign_read_utc=catalog.ign_read_utc,
        note=SKI_NOTE,
        derived=SKI_DERIVED,
        licence=SKI_LICENCE,
        attribution=_ski_credit(),
    )


@lru_cache(maxsize=1)
def beach_map_answer() -> tuple[bytes, str]:
    """Pre-serialized UTF-8 JSON payload and entity tag for ``GET /v1/beaches/map``."""
    catalog = _beach_catalog()
    flag: Optional[BeachFlag] = None  # no official beach surveillance feed yet: never fabricated
    rows = [
        [entry.beach.id, entry.beach.name, entry.beach.lat, entry.beach.lon, entry.beach.water, entry.beach.country, flag]
        for entry in catalog.entries
    ]
    payload = {
        "status": "ok",
        "generated_utc": int(clock.wall()),
        "osm_data_utc": catalog.osm_data_utc,
        "ign_read_utc": catalog.ign_read_utc,
        "count": len(rows),
        "fields": list(BEACH_MAP_FIELDS),
        "beaches": rows,
        "attribution": _credit(),
        "note": BEACH_MAP_NOTE,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return body, etag_of(body)
