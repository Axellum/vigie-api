"""Build the beaches and the ski areas of France (``app/data/beaches.json.gz``, ``app/data/ski-areas.json.gz``) from open data.

A phone that travels asks "which beaches, which ski areas are near me?": the places of the coast (``build_places.py``) stop at
metropolitan France and hold no beach, and no list of ski areas existed. Nothing is read from the Internet by the API: this script
downloads the sources once, when it is run, and writes the two files the API reads (``GET /v1/beaches``, ``GET /v1/ski/areas``)::

    python tools/build_beaches_ski_areas.py --cache-dir DIR            # download into DIR (kept for the next run), write both files
    python tools/build_beaches_ski_areas.py --cache-dir DIR --offline  # build from what DIR already holds, download nothing

Sources (the licences and the credits to give are in ``app/data/beaches.NOTICE.md``, ``app/data/ski-areas.NOTICE.md`` and
``app/attribution.py``):

- **beaches**: the named beaches of the IGN's BD TOPO (``detail_orographique`` of nature ``Plage``; Licence Ouverte 2.0), read through
  the WFS of the Géoplateforme, then the named ``natural=beach`` of OpenStreetMap (ODbL 1.0) that the IGN does not already hold. Kept in
  the territories the BD TOPO covers (``TERRITORIES``: metropolitan France with Corsica, the French West Indies with Saint-Martin and
  Saint-Barthélemy, French Guiana, La Réunion, Mayotte, Saint-Pierre-et-Miquelon), where its coastline tells a sea beach from another;
- **ski areas**: the named ``landuse=winter_sports`` areas of OpenStreetMap; the IGN's lifts in service (BD TOPO
  ``transport_par_cable``: drag lifts, chairlifts, gondolas and cable cars, other lifts and moving carpets) give each area its lifts
  and the height of its lowest and highest lift station. A cable for goods and a zip line are not lifts.

What Vigie works out (``derived`` in the answers):

- ``water``: a beach within ``SEA_KM`` of the IGN's land and sea limit at high water (BD TOPO ``limite_terre_mer`` of level ``Plus
  hautes eaux``) is a ``sea`` beach; any other one is on a lake or a river (``inland``);
- what is not a beach: a beach tagged private or disused in OpenStreetMap, and a name of a whole stretch of coast (``NOT_A_BEACH``: "Côte
  d'Opale", "Plages du Débarquement"), which the BD TOPO files as a beach;
- the merge of the two sources of beaches: a beach of OpenStreetMap is dropped when an IGN beach of the same name is within
  ``SAME_NAME_KM`` or any IGN beach within ``MERGE_KM`` (the IGN's point is kept); two beaches of OpenStreetMap of the same name closer
  than ``SAME_NAME_KM`` are one (a long beach drawn in pieces). The name is compared without "Plage de", accents or capitals;
- the lifts of a ski area: a lift whose middle is inside the area. ``foot_m`` and ``top_m`` are the lowest and the highest point of
  those lifts, from the heights the IGN gives each lift (photogrammetry). A lift without a height is counted and gives none; an area
  with no lift has no height (``null``), never a guess. An area across the border counts its French lifts only (the IGN's).

What is **not** in the files, because no open source gives it here: whether a beach is monitored or open, the water of today, whether
a ski area is open, its snow and its pistes. A beach has no locality: its name and its distance are what a phone shows. The code stays
MIT; the files are databases made with OpenStreetMap, **ODbL 1.0**, which is why each carries its own notice.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any, Iterable, Optional

from shapely.geometry import LineString, Polygon, mapping
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools.build_geometries import download  # noqa: E402
from tools.build_places import Grid, clean  # noqa: E402
from tools.build_spots import FRANCE, distance_km, osm_ref, overpass, position, slug  # noqa: E402

BEACHES_OUTPUT = REPO_ROOT / "app" / "data" / "beaches.json.gz"
SKI_AREAS_OUTPUT = REPO_ROOT / "app" / "data" / "ski-areas.json.gz"

WFS_URL = "https://data.geopf.fr/wfs/ows"
WFS_BEACHES = {"TYPENAMES": "BDTOPO_V3:detail_orographique", "CQL_FILTER": "nature='Plage'"}
WFS_LIFTS = {"TYPENAMES": "BDTOPO_V3:transport_par_cable", "CQL_FILTER": "etat_de_l_objet='En service'"}
WFS_COAST = {
    "TYPENAMES": "BDTOPO_V3:limite_terre_mer", "CQL_FILTER": "niveau='Plus hautes eaux'", "PROPERTYNAME": "cleabs,geometrie",
}  # fmt: skip
WFS_PAGE = 5000

# South, west, north, east: the territories the BD TOPO covers. A beach elsewhere (OpenStreetMap places French Polynesia and New
# Caledonia in France) is not kept: the IGN's coastline does not reach it, so whether it is by the sea could not be told.
TERRITORIES = {
    "metropolitan France": (41.0, -5.6, 51.3, 9.8),
    "French West Indies": (14.3, -63.2, 18.2, -60.7),
    "French Guiana": (2.1, -54.7, 5.9, -51.5),
    "La Réunion": (-21.5, 55.1, -20.8, 55.9),
    "Mayotte": (-13.1, 44.9, -12.5, 45.4),
    "Saint-Pierre-et-Miquelon": (46.7, -56.5, 47.2, -56.1),
}

SEA_KM = 1.0
SAME_NAME_KM = 1.5
MERGE_KM = 0.2
CLOSED_ACCESS = {"private", "no"}
# The BD TOPO files the names of whole stretches of coast under ``Plage`` (Côte d'Opale, Côte Fleurie, the Plages du Débarquement): they
# are not beaches one goes to, and their point is often kilometres inland.
NOT_A_BEACH = re.compile(r"^(?:côtes? |plages du débarquement$)", re.IGNORECASE)
# The IGN's kinds of lifts (``nature``) and the kind written in the file; a kind left out is not a lift for skiers.
LIFT_KINDS = {
    "Téléski": "drag",
    "Télésiège": "chair",
    "Télécabine, téléphérique": "gondola",
    "Autre remontée mécanique": "other",
    "Tapis roulant de stations de montagne": "other",
}
NO_HEIGHT = -999.0  # the IGN writes -1000 for a lift whose height was not measured
SHAPE_TOLERANCE_DEG = 0.0005  # about 50 m: the outline kept to tell whether a point is inside an area
BEACH_PREFIX = re.compile(r"^plages?-(?:de-la-|de-l-|des-|du-|de-|d-)?")


def osm_queries() -> dict[str, str]:
    """The questions asked to Overpass, by name."""

    def q(body: str, output: str) -> str:
        return f"[out:json][timeout:300];{FRANCE}{body}out{output};"

    return {
        "beach": q('(nwr["natural"="beach"]["name"](area.fr););', " center tags"),
        "ski": q(
            '(way["landuse"="winter_sports"]["name"](area.fr);relation["landuse"="winter_sports"]["name"](area.fr););',
            " geom tags",
        ),
    }


def wfs(params: dict[str, str], cache: Path, name: str, offline: bool) -> dict[str, Any]:
    """Every feature of a WFS query of the Géoplateforme, as GeoJSON, read ``WFS_PAGE`` at a time (each page kept in the cache)."""
    features: list[dict[str, Any]] = []
    stamps: list[str] = []
    while True:
        path = cache / f"{name}-{len(features) // WFS_PAGE:03d}.json"
        if not offline:
            query = {
                "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "OUTPUTFORMAT": "application/json",
                "COUNT": str(WFS_PAGE), "STARTINDEX": str(len(features)), "SORTBY": "cleabs",
            }  # fmt: skip
            download(WFS_URL, path, {**query, **params})
        page = json.loads(path.read_text(encoding="utf-8"))
        features += page["features"]
        stamps.append(page["timeStamp"])
        if not page["features"] or len(features) >= page["numberMatched"]:
            break
    if len(features) != page["numberMatched"]:
        raise ValueError(f"{name}: {len(features)} features read of {page['numberMatched']}")
    return {"features": features, "timeStamp": min(stamps)}


def lines_of(features: Iterable[dict[str, Any]]) -> list[list[tuple[float, float]]]:
    """The ``(lat, lon)`` points of each line of (Multi)LineString features."""
    lines = []
    for feature in features:
        geometry = feature["geometry"]
        parts = [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
        lines += [[(float(c[1]), float(c[0])) for c in part] for part in parts]
    return lines


def in_territory(at: tuple[float, float]) -> bool:
    return any(south <= at[0] <= north and west <= at[1] <= east for south, west, north, east in TERRITORIES.values())


# --- beaches ------------------------------------------------------------------------------------------------------------------


def beach_key(name: str) -> str:
    """``Plage de l'Anse Figuier`` and ``Anse Figuier`` -> ``anse-figuier``."""
    return BEACH_PREFIX.sub("", slug(name)) or slug(name)


def ign_beaches(geojson: dict[str, Any]) -> list[dict[str, Any]]:
    found = []
    for feature in geojson["features"]:
        props, (lon, lat) = feature["properties"], feature["geometry"]["coordinates"][:2]
        name = clean(props.get("toponyme"))
        if name and not NOT_A_BEACH.match(name):
            found.append({"name": name, "at": (float(lat), float(lon)), "source": "ign", "ref": props["cleabs"]})
    return sorted(found, key=lambda b: b["ref"])


def osm_beaches(elements: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    found = []
    for element in elements:
        tags = element.get("tags", {})
        at, name = position(element), clean(tags.get("name"))
        if at is None or not name or NOT_A_BEACH.match(name):
            continue
        if tags.get("access") in CLOSED_ACCESS or tags.get("disused") == "yes":
            continue
        found.append({"name": name, "at": at, "source": "osm", "ref": osm_ref(element)})
    return sorted(found, key=lambda b: b["ref"])


def merge_beaches(ign: list[dict[str, Any]], osm: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The IGN's beaches, then those of OpenStreetMap that are not one of them (see the module docstring)."""
    kept = list(ign)
    any_grid, named = Grid(), Grid()
    for beach in ign:
        any_grid.add(*beach["at"])
        named.add(*beach["at"], beach_key(beach["name"]))
    for beach in osm:
        key = beach_key(beach["name"])
        if any_grid.nearest(beach["at"], MERGE_KM) is not None or _same_name_near(named, beach["at"], key):
            continue
        kept.append(beach)
        named.add(*beach["at"], key)
    return kept


def _same_name_near(grid: Grid, at: tuple[float, float], key: str) -> bool:
    span = 1 + int(SAME_NAME_KM / (grid.cell * 111.195 * 0.2))
    ci, cj = grid.key(*at)
    for i in range(ci - span, ci + span + 1):
        for j in range(cj - span, cj + span + 1):
            for lat, lon, other in grid.cells.get((i, j), ()):
                if other == key and distance_km(at, (lat, lon)) <= SAME_NAME_KM:
                    return True
    return False


def coast_near(beaches: list[dict[str, Any]], coast: Iterable[list[tuple[float, float]]]) -> Grid:
    """The points of the coastline (each segment cut every 0.2 km) that lie in the cells around a beach: the rest is not needed."""
    wanted: set[tuple[int, int]] = set()
    grid = Grid()
    for beach in beaches:
        ci, cj = grid.key(*beach["at"])
        wanted.update((ci + i, cj + j) for i in (-1, 0, 1) for j in (-2, -1, 0, 1, 2))
    for points in coast:
        for a, b in pairwise(points):
            steps = max(
                1, int(distance_km(a, b) / 0.2) + 1
            )  # a long straight segment can pass a beach far from its ends
            for s in range(steps + 1):
                at = (a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps)
                if grid.key(*at) in wanted:
                    grid.add(*at)
    return grid


def build_beaches(
    ign: list[dict[str, Any]], osm: list[dict[str, Any]], coast_lines: Iterable[list[tuple[float, float]]]
) -> list[dict[str, Any]]:
    beaches = [b for b in merge_beaches(ign, osm) if in_territory(b["at"])]
    coast = coast_near(beaches, coast_lines)
    ids: dict[str, dict[str, Any]] = {}
    for beach in beaches:
        beach["water"] = "sea" if coast.nearest(beach["at"], SEA_KM) is not None else "inland"
        beach["id"] = f"beach-{slug(beach['name']) or 'unnamed'}-{_hash(beach['source'] + ':' + beach['ref'])}"
        if beach["id"] in ids:
            raise ValueError(f"two beaches with the id {beach['id']}: {beach['ref']} and {ids[beach['id']]['ref']}")
        ids[beach["id"]] = beach
    return sorted(beaches, key=lambda b: (slug(b["name"]), b["id"]))


def beach_record(beach: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": beach["id"], "name": beach["name"], "lat": round(beach["at"][0], 4),
        "lon": round(beach["at"][1], 4), "water": beach["water"], "source": beach["source"], "ref": beach["ref"],
    }  # fmt: skip


# --- ski areas ----------------------------------------------------------------------------------------------------------------


def area_shape(element: dict[str, Any]) -> Optional[BaseGeometry]:
    """The outline of a ``landuse=winter_sports`` way or multipolygon relation (``out geom``), or ``None`` when it is not closed."""
    if element["type"] == "way":
        ring = [(float(p["lon"]), float(p["lat"])) for p in element.get("geometry", ()) if p]
        if len(ring) < 4 or ring[0] != ring[-1]:
            return None
        shape = Polygon(ring).buffer(0)
    else:
        lines = [
            LineString([(float(p["lon"]), float(p["lat"])) for p in member["geometry"] if p])
            for member in element.get("members", ())
            if member.get("type") == "way"
            and member.get("role") in ("outer", "")
            and len(member.get("geometry") or ()) >= 2
        ]
        polygons = list(polygonize(unary_union(lines))) if lines else []
        shape = unary_union(polygons).buffer(0) if polygons else None
    return shape if shape is not None and not shape.is_empty and shape.area > 0 else None


def ign_lifts(geojson: dict[str, Any]) -> list[dict[str, Any]]:
    """The lifts for skiers: kind, middle point, and the heights of their points (an unmeasured height is left out)."""
    found = []
    for feature in geojson["features"]:
        kind = LIFT_KINDS.get(feature["properties"]["nature"])
        coords = feature["geometry"]["coordinates"]
        if kind is None or len(coords) < 2:
            continue
        line = LineString([c[:2] for c in coords])
        heights = [float(c[2]) for c in coords if len(c) > 2 and float(c[2]) > NO_HEIGHT]
        found.append(
            {
                "kind": kind,
                "middle": line.interpolate(0.5, normalized=True),
                "heights": heights,
                "ref": feature["properties"]["cleabs"],
            }
        )
    return found


def build_ski_areas(
    elements: Iterable[dict[str, Any]], lifts: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    """The named ski areas with their lifts and heights, and how many lifts lie in no area (said by the build, not in the file)."""
    tree = STRtree([lift["middle"] for lift in lifts])
    used: set[int] = set()
    areas, ids = [], set()
    for element in elements:
        shape, name = area_shape(element), clean(element.get("tags", {}).get("name"))
        if shape is None or not name:
            continue
        inside = sorted(int(i) for i in tree.query(shape, predicate="contains"))
        used.update(inside)
        heights = [h for i in inside for h in lifts[i]["heights"]]
        kinds = {k: sum(1 for i in inside if lifts[i]["kind"] == k) for k in ("drag", "chair", "gondola", "other")}
        point = shape.representative_point()
        west, south, east, north = shape.bounds
        area = {
            "id": f"ski-{slug(name) or 'unnamed'}-{_hash('osm:' + osm_ref(element))}",
            "name": name,
            "lat": round(point.y, 4),
            "lon": round(point.x, 4),
            "bbox": [round(west, 4), round(south, 4), round(east, 4), round(north, 4)],
            "foot_m": round(min(heights)) if heights else None,
            "top_m": round(max(heights)) if heights else None,
            "lifts": len(inside),
            "lift_kinds": kinds,
            "source": "osm",
            "ref": osm_ref(element),
            "shape": _rounded(mapping(shape.simplify(SHAPE_TOLERANCE_DEG, preserve_topology=True))),
        }
        if area["id"] in ids:
            raise ValueError(f"two ski areas with the id {area['id']}")
        ids.add(area["id"])
        areas.append(area)
    return sorted(areas, key=lambda a: (slug(a["name"]), a["id"])), len(lifts) - len(used)


def _rounded(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        if value and isinstance(value[0], float):
            return [round(v, 4) for v in value]
        return [_rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return value


# --- files --------------------------------------------------------------------------------------------------------------------


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:4]


def write(path: Path, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # No time and no file name in the gzip header: the same input gives the same bytes.
    with (
        open(path, "wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as handle,
    ):
        handle.write(payload)
    print(f"wrote {path}: {path.stat().st_size / 1024:.0f} KiB gzipped")


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--cache-dir", type=Path, required=True, help="where the downloads and the Overpass answers are kept"
    )
    parser.add_argument(
        "--offline", action="store_true", help="download nothing: the cache directory must hold every source"
    )
    parser.add_argument("--beaches", type=Path, default=BEACHES_OUTPUT)
    parser.add_argument("--ski-areas", type=Path, default=SKI_AREAS_OUTPUT)
    args = parser.parse_args(argv)
    cache: Path = args.cache_dir

    ign_beach_data = wfs(WFS_BEACHES, cache, "ign-beaches", args.offline)
    ign_lift_data = wfs(WFS_LIFTS, cache, "ign-lifts", args.offline)
    ign_coast_data = wfs(WFS_COAST, cache, "ign-coast", args.offline)
    queries = osm_queries()
    if args.offline:
        missing = [
            n
            for n, q in queries.items()
            if not (cache / f"overpass-{hashlib.sha256(q.encode()).hexdigest()[:16]}.json").exists()
        ]
        if missing:
            parser.error(f"--offline: no Overpass answer in the cache for {', '.join(missing)}")
    raw = {name: overpass(query, cache) for name, query in queries.items()}
    osm_data_utc = min(a["osm3s"]["timestamp_osm_base"] for a in raw.values())
    ign_read_utc = min(ign_beach_data["timeStamp"], ign_lift_data["timeStamp"], ign_coast_data["timeStamp"])

    beaches = build_beaches(
        ign_beaches(ign_beach_data), osm_beaches(raw["beach"]["elements"]), lines_of(ign_coast_data["features"])
    )
    counts = {
        "ign": sum(1 for b in beaches if b["source"] == "ign"), "osm": sum(1 for b in beaches if b["source"] == "osm"),
        "sea": sum(1 for b in beaches if b["water"] == "sea"), "inland": sum(1 for b in beaches if b["water"] == "inland"),
    }  # fmt: skip
    write(args.beaches, {
        "osm_data_utc": osm_data_utc, "ign_read_utc": ign_read_utc, "count": len(beaches), "counts": counts,
        "beaches": [beach_record(b) for b in beaches],
    })  # fmt: skip
    print(f"beaches: {len(beaches)} {counts}")

    lifts = ign_lifts(ign_lift_data)
    areas, outside = build_ski_areas(raw["ski"]["elements"], lifts)
    write(args.ski_areas, {
        "osm_data_utc": osm_data_utc, "ign_read_utc": ign_read_utc, "count": len(areas),
        "lifts": len(lifts), "lifts_in_no_area": outside, "areas": areas,
    })  # fmt: skip
    print(
        f"ski areas: {len(areas)}, {sum(1 for a in areas if a['lifts'])} with lifts; lifts {len(lifts)}, in no area {outside}"
    )


if __name__ == "__main__":
    main()
