"""Build the beaches and the ski areas of countries other than France (``app/data/beaches-abroad.json.gz``,
``app/data/ski-areas-abroad.json.gz``) from OpenStreetMap and the Copernicus DEM.

France has its own files (``tools/build_beaches_ski_areas.py``: the IGN's beaches, lifts, coastline and heights, completed by
OpenStreetMap). Outside France none of the IGN's data exists, and only OpenStreetMap is left for the places themselves (ADR 0067)::

    python tools/build_beaches_ski_areas_abroad.py --cache-dir DIR --elevation-url URL   # download into DIR, write both files
    python tools/build_beaches_ski_areas_abroad.py --cache-dir DIR --offline             # build from what DIR already holds

Sources (the licences and the credits are in ``app/data/beaches-abroad.NOTICE.md``, ``app/data/ski-areas-abroad.NOTICE.md`` and
``app/attribution.py``):

- **OpenStreetMap** (ODbL 1.0), asked through Overpass with a pause between two questions and every answer kept in the cache.
  **One question a country** (``country_query``, ``OVERPASS_PAUSE_S`` after it): the named ``natural=beach``; the named
  ``landuse=winter_sports`` with their outline; the lifts (``aerialway`` of a kind in ``LIFT_KINDS``: a cable for goods and a zip
  line are not lifts); and the surf spots (``sport=surfing``), counted but **not written**: the surf verdicts
  are not extended outside France (their swell comes from Open-Meteo's free API, ``forbidden`` for a commercial use in
  ``app/commercial.py``). Then the bounds of the country's coastline ways (``coastline_query``: OpenStreetMap draws a country's
  area out to its territorial waters, so its coastline is inside), and **one question a box** of ``COAST_TILE_DEG`` that holds a
  beach and lies within ``COAST_NEAR_DEG`` of those bounds (``coast_query``, ``COAST_PAUSE_S`` between two): which named beaches lie
  within ``SEA_M`` of the coastline (``natural=coastline``, measured by Overpass from the beach's outline or point). The beaches of
  a box far from any coastline are inland without a question (the lakes of Canada and of the United States would have taken
  hundreds). Asked for the whole of Spain at once, this measure took Overpass more than the 1,070 s it gave it (2026-11-30); a box
  it cannot finish in time is asked again in four. The main instance asks a user to keep within 10 minutes of processing a day (its
  policy on the OpenStreetMap wiki, read on 2026-12-01), far less than a build of many countries: ask an instance whose policy allows
  it (``--overpass-url``);
- **heights**: the height of the ground at both ends of each lift, from the **Copernicus DEM GLO-90** (Copernicus WorldDEM-90, © DLR
  e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA), read through
  the elevation endpoint of an Open-Meteo server that holds it (``--elevation-url``: ``/v1/elevation`` of a server of your own; the
  public api.open-meteo.com is free for non-commercial use only), ``ELEVATION_BATCH`` points a question, each answer kept in the
  cache. It is a surface model: trees and buildings are in it (a lift station is a building), at 90 m.

What Vigie works out (``derived`` in the answers), as for France where it can be:

- ``water``: ``sea`` for a beach Overpass finds within ``SEA_M`` of the coastline, ``inland`` (a lake, a river) otherwise. In France
  the distance is from the beach's point to the IGN's line; here it is from the beach's outline to OpenStreetMap's line;
- the same beach drawn in pieces: two beaches of the same name closer than ``SAME_NAME_KM`` are one (``merge_beaches`` of the French
  tool); a beach tagged private or disused is left out;
- the lifts of a ski area: a lift whose middle is inside the area, whatever country it stands in (the lifts of every country asked are
  put together); ``foot_m`` and ``top_m`` are the lowest and the highest ground at their ends. An area with no lift with a height has
  ``null``, never a guess;
- the country: the first country of ``COUNTRIES`` whose OpenStreetMap area holds the beach or the ski area (a beach of a lake on a
  border, an area across a border, is written once). A place the files of France already hold is left out.

What is **not** in the files: whether a beach is monitored, open or clean, whether a ski area is open, its snow and its pistes, and
a surf verdict. The code stays MIT; the files are databases made with OpenStreetMap, **ODbL 1.0**, with their own notices.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

import httpx
from shapely.geometry import LineString, mapping
from shapely.geometry import box as shapely_box
from shapely.strtree import STRtree

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools.build_beaches_ski_areas import (  # noqa: E402
    BEACHES_OUTPUT,
    SHAPE_TOLERANCE_DEG,
    SKI_AREAS_OUTPUT,
    _rounded,
    area_shape,
    merge_beaches,
    osm_beaches,
    write,
)
from tools.build_places import clean  # noqa: E402
from tools.build_spots import OVERPASS_URLS, USER_AGENT, osm_ref, slug  # noqa: E402

BEACHES_ABROAD_OUTPUT = REPO_ROOT / "app" / "data" / "beaches-abroad.json.gz"
SKI_AREAS_ABROAD_OUTPUT = REPO_ROOT / "app" / "data" / "ski-areas-abroad.json.gz"

# ISO 3166-1 codes, in the order they are asked and in the order a place on a border is given its country: the French-speaking
# neighbours first (Belgium, Luxembourg, Switzerland), then Austria, Italy, Spain and Andorra (the neighbour French skiers go to),
# then Canada (Quebec), then the other countries of lot 9 of the report of 2026-11-30, the United States last.
COUNTRIES = ("BE", "LU", "CH", "AT", "IT", "ES", "AD", "CA", "DE", "PT", "GR", "HR", "NL", "GB", "NO", "US")

SEA_M = 1000  # a setting of ours, the 1 km of France
OVERPASS_TIMEOUT_S = 900  # what Overpass may take for one country; the client waits a little longer
OVERPASS_PAUSE_S = 30.0  # after a country actually downloaded (not after an answer read from the cache)
COAST_TILE_DEG = 2.0  # the side of a box of the coast question (degrees), on a grid from 0°
COAST_TILE_MIN_DEG = 0.25  # a box Overpass cannot finish in time is cut in four, down to this side
COAST_TIMEOUT_S = 300  # what Overpass may take for one box
# A box is asked only when it lies this close to the bounds of a coastline way: 1 km (``SEA_M``) and the half-length of a long beach
# around its centre, which is what puts a beach in its box (0.1° is 11 km of latitude, 5.5 km of longitude at 60° N).
COAST_NEAR_DEG = 0.1
COAST_PAUSE_S = 10.0  # between two boxes actually downloaded
OVERPASS_TRIES = 6  # requests for one question, one at a time, before it is given up (a box is then cut in four)
OVERPASS_BACKOFF_S = 60.0  # the first wait between two of them, doubled each time: 1, 2, 4, 8, 16 minutes
ELEVATION_BATCH = 100  # the most points Open-Meteo's elevation endpoint takes in one question
ID_HASH_CHARS = 6  # many beaches share a name abroad ("Spiaggia Libera"): six characters, where France has four

# OpenStreetMap's kinds of lifts (``aerialway``) and the kind written in the file, as the IGN's are sorted in France.
LIFT_KINDS = {
    "drag_lift": "drag",
    "t-bar": "drag",
    "j-bar": "drag",
    "platter": "drag",
    "rope_tow": "drag",
    "chair_lift": "chair",
    "gondola": "gondola",
    "cable_car": "gondola",
    "mixed_lift": "other",  # chairs and cabins on one line
    "magic_carpet": "other",
}
CLOSED_LIFT = {"disused", "abandoned"}


def country_query(code: str) -> str:
    """The question asked to Overpass for the places of a country: four outputs, told apart by their tags. Which beaches lie near
    the sea is asked by boxes (``coast_query``)."""
    lifts = "|".join(sorted(LIFT_KINDS))
    return (
        f'[out:json][timeout:{OVERPASS_TIMEOUT_S}];area["ISO3166-1"="{code}"][admin_level=2]->.c;'
        'nwr["natural"="beach"]["name"](area.c);out center tags;'
        '(way["landuse"="winter_sports"]["name"](area.c);relation["landuse"="winter_sports"]["name"](area.c););out geom tags;'
        f'way["aerialway"~"^({lifts})$"](area.c);out geom tags;'
        'nwr["sport"="surfing"](area.c);out center tags;'
    )


Box = tuple[float, float, float, float]  # south, west, north, east (degrees)


def coast_query(box: Box) -> str:
    """Which named beaches of a box lie within ``SEA_M`` of the coastline: one ``sea`` element a beach, by its type and its id."""
    bbox = ",".join(f"{value:g}" for value in box)
    return (
        f'[out:json][timeout:{COAST_TIMEOUT_S}];nwr["natural"="beach"]["name"]({bbox})->.b;'
        f'way(around.b:{SEA_M})["natural"="coastline"]->.coast;nwr.b(around.coast:{SEA_M})->.sea;'
        ".sea convert sea ::id=id(),kind=type();out;"
    )


def coastline_query(code: str) -> str:
    """The bounds of the coastline ways of a country, nothing else of them (``ids bb``: an identifier and four numbers a way)."""
    return (
        f'[out:json][timeout:{OVERPASS_TIMEOUT_S}];area["ISO3166-1"="{code}"][admin_level=2]->.c;'
        'way["natural"="coastline"](area.c);out ids bb;'
    )


def coastal(boxes: list[Box], bounds: list[dict[str, float]]) -> list[Box]:
    """The boxes that lie within ``COAST_NEAR_DEG`` of the bounds of a coastline way, in their order."""
    if not bounds:
        return []
    tree = STRtree([shapely_box(b["minlon"], b["minlat"], b["maxlon"], b["maxlat"]) for b in bounds])
    near = []
    for south, west, north, east in boxes:
        grown = shapely_box(
            west - COAST_NEAR_DEG, south - COAST_NEAR_DEG, east + COAST_NEAR_DEG, north + COAST_NEAR_DEG
        )
        if len(tree.query(grown)):
            near.append((south, west, north, east))
    return near


def coast_boxes(beaches: Iterable[dict[str, Any]], side: float = COAST_TILE_DEG) -> list[Box]:
    """The boxes of the grid of ``side`` that hold the point (or the centre) of a beach, from south to north and west to east."""
    cells = set()
    for element in beaches:
        point = element.get("center") or element
        if "lat" in point and "lon" in point:
            cells.add((math.floor(point["lat"] / side), math.floor(point["lon"] / side)))
    return [(i * side, j * side, (i + 1) * side, (j + 1) * side) for i, j in sorted(cells)]


def quarters(box: Box) -> list[Box]:
    south, west, north, east = box
    middle_lat, middle_lon = (south + north) / 2, (west + east) / 2
    return [
        (south, west, middle_lat, middle_lon), (south, middle_lon, middle_lat, east),
        (middle_lat, west, north, middle_lon), (middle_lat, middle_lon, north, east),
    ]  # fmt: skip


def overpass_gently(query: str, cache: Path, timeout_s: float, urls: tuple[str, ...] = OVERPASS_URLS) -> dict[str, Any]:
    """The answer of Overpass to ``query``, from the cache when it holds it (``cache_name``, the name ``overpass`` of
    ``tools/build_spots.py`` gives it too), else asked **one request at a time**: the endpoints of ``urls`` in turn, one
    request each, the wait between two doubling from ``OVERPASS_BACKOFF_S`` (what overpass-api.de asks when it is at capacity), at
    most ``OVERPASS_TRIES`` requests. On 2026-11-30 the quicker retries of ``overpass`` (three an endpoint, two endpoints on one
    server) ended with that server no longer taking our connections for a while."""
    path = cache / cache_name(query)
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    last = "no request"
    for attempt in range(OVERPASS_TRIES):
        url = urls[attempt % len(urls)]
        if attempt:
            wait_s = OVERPASS_BACKOFF_S * 2 ** (attempt - 1)
            print(f"overpass: {last}; asked again in {wait_s:.0f} s", file=sys.stderr, flush=True)
            time.sleep(wait_s)
        try:
            with httpx.Client(timeout=timeout_s, headers={"User-Agent": USER_AGENT}) as client:
                response = client.post(url, data={"data": query})
        except httpx.HTTPError as exc:  # no connection, no answer in time
            last = f"{url}: {exc}"
            continue
        if response.status_code in (406, 429, 502, 503, 504):
            last = f"{url}: {response.status_code}"
            continue
        response.raise_for_status()
        answer = response.json()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(answer), encoding="utf-8")
        return answer
    raise RuntimeError(f"no Overpass endpoint answered in {OVERPASS_TRIES} requests ({last})")


def sea_refs(
    beaches: Iterable[dict[str, Any]],
    cache: Path,
    offline: bool,
    ask: Callable[..., dict[str, Any]] = overpass_gently,
    coastline: Optional[list[dict[str, float]]] = None,
) -> tuple[set[str], list[str], int, int]:
    """The references of the beaches near the sea, the OpenStreetMap dates of the answers, the boxes read and those downloaded.

    A box Overpass could not finish (its answer says it timed out or ran out of memory) is asked again in four quarters: the
    answer that says so stays in the cache, so that a build from the cache cuts the same boxes. So is a box no endpoint answered
    (``overpass_gently`` gave up; a file ``.unanswered`` beside where its answer would be keeps the cut)."""
    todo = coast_boxes(beaches)
    if coastline is not None:  # the bounds of the coastline ways: the boxes far from them are not asked
        todo = coastal(todo, coastline)
    sea: set[str] = set()
    dates: list[str] = []
    read = downloaded = 0
    while todo:
        box = todo.pop(0)
        query = coast_query(box)
        cached = (cache / cache_name(query)).exists()
        unanswered = cache / cache_name(query).replace(".json", ".unanswered")
        can_cut = box[2] - box[0] > COAST_TILE_MIN_DEG
        if not cached and unanswered.exists() and can_cut:
            todo[:0] = quarters(box)
            continue
        if offline and not cached:
            raise FileNotFoundError(f"no Overpass answer in the cache for the box {box}")
        if not cached and downloaded:
            time.sleep(COAST_PAUSE_S)
        try:
            raw = ask(query, cache, timeout_s=COAST_TIMEOUT_S + 60)
        except (RuntimeError, httpx.HTTPError) as exc:
            if not can_cut:
                raise
            unanswered.write_text(f"{exc}\n", encoding="utf-8")
            downloaded += 1
            todo[:0] = quarters(box)
            continue
        read += 1
        downloaded += not cached
        remark = raw.get("remark") or ""
        if remark:
            if ("timed out" in remark or "out of memory" in remark) and box[2] - box[0] > COAST_TILE_MIN_DEG:
                todo[:0] = quarters(box)
                continue
            raise RuntimeError(f"box {box}: Overpass says {remark!r}: the answer is not whole")
        dates.append(raw["osm3s"]["timestamp_osm_base"])
        sea |= sorted_answer(raw["elements"])["sea"]
    return sea, dates, read, downloaded


def cache_name(query: str) -> str:
    return f"overpass-{hashlib.sha256(query.encode('utf-8')).hexdigest()[:16]}.json"


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:ID_HASH_CHARS]


def sorted_answer(elements: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """An answer sorted out: beaches, the refs of the beaches near the sea (a coast answer), ski areas, lifts, surf spots."""
    # A beach that is a surf spot too comes out twice: each kind is kept once by its reference.
    beaches: dict[str, dict[str, Any]] = {}
    areas: dict[str, dict[str, Any]] = {}
    lifts: dict[str, dict[str, Any]] = {}
    surf: dict[str, dict[str, Any]] = {}
    sea: set[str] = set()
    for element in elements:
        tags = element.get("tags", {})
        if element["type"] == "sea":
            sea.add(f"{tags['kind']}/{element['id']}")
            continue
        ref = osm_ref(element)
        if tags.get("natural") == "beach" and tags.get("name"):
            beaches.setdefault(ref, element)
        if tags.get("landuse") == "winter_sports" and element["type"] in ("way", "relation"):
            areas.setdefault(ref, element)
        if tags.get("aerialway") in LIFT_KINDS and element["type"] == "way":
            lifts.setdefault(ref, element)
        if tags.get("sport") == "surfing":
            surf.setdefault(ref, element)
    return {
        "beaches": list(beaches.values()), "sea": sea, "areas": list(areas.values()), "lifts": list(lifts.values()),
        "surf": list(surf.values()),
    }  # fmt: skip


# --- beaches ------------------------------------------------------------------------------------------------------------------


def country_beaches(answer: dict[str, Any], code: str) -> list[dict[str, Any]]:
    """The named beaches of one country, the pieces of one beach merged, each with its water and its country."""
    found = merge_beaches([], osm_beaches(answer["beaches"]))
    for beach in found:
        beach["water"] = "sea" if beach["ref"] in answer["sea"] else "inland"
        beach["country"] = code
    return found


def build_beaches(by_country: dict[str, list[dict[str, Any]]], known: set[str]) -> list[dict[str, Any]]:
    """Every country's beaches, each once (the first country that holds it), without those the files of France hold."""
    kept, seen, ids = [], set(known), {}
    for code in by_country:
        for beach in by_country[code]:
            if beach["ref"] in seen:
                continue
            seen.add(beach["ref"])
            beach["id"] = f"beach-{slug(beach['name']) or 'unnamed'}-{_hash('osm:' + beach['ref'])}"
            if beach["id"] in ids:
                raise ValueError(f"two beaches with the id {beach['id']}: {beach['ref']} and {ids[beach['id']]}")
            ids[beach["id"]] = beach["ref"]
            kept.append(beach)
    return sorted(kept, key=lambda b: (slug(b["name"]), b["id"]))


def beach_record(beach: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": beach["id"], "name": beach["name"], "lat": round(beach["at"][0], 4), "lon": round(beach["at"][1], 4),
        "water": beach["water"], "source": "osm", "ref": beach["ref"], "country": beach["country"],
    }  # fmt: skip


# --- lifts and heights --------------------------------------------------------------------------------------------------------


def osm_lifts(elements: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lifts for skiers: kind, middle point and the two ends ``(lon, lat)``; ``ground_heights`` gives the heights."""
    found = []
    for element in elements:
        tags = element.get("tags", {})
        kind = LIFT_KINDS.get(tags.get("aerialway", ""))
        points = [(float(p["lon"]), float(p["lat"])) for p in element.get("geometry") or () if p]
        if kind is None or len(points) < 2 or any(tags.get(k) == "yes" for k in CLOSED_LIFT):
            continue
        line = LineString(points)
        found.append(
            {"kind": kind, "middle": line.interpolate(0.5, normalized=True), "ends": [points[0], points[-1]],
             "heights": [], "ref": osm_ref(element)}
        )  # fmt: skip
    return found


def elevation(
    points: list[tuple[float, float]], url: Optional[str], cache: Path, offline: bool
) -> list[Optional[float]]:
    """The height of the ground (m) at each ``(lon, lat)`` from an Open-Meteo elevation endpoint (the Copernicus DEM GLO-90),
    ``None`` where it has none (the sea). Each question of ``ELEVATION_BATCH`` points is kept in the cache under a name made from
    its points: a run with the same lifts asks nothing."""
    heights: list[Optional[float]] = []
    with httpx.Client(timeout=60.0, headers={"User-Agent": USER_AGENT}) as client:
        for start in range(0, len(points), ELEVATION_BATCH):
            batch = points[start : start + ELEVATION_BATCH]
            params = {
                "latitude": ",".join(f"{lat:.5f}" for _, lat in batch),
                "longitude": ",".join(f"{lon:.5f}" for lon, _ in batch),
            }
            key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
            path = cache / f"dem-{key}.json"
            if not path.exists():
                if offline or not url:
                    raise FileNotFoundError(
                        f"no answer of the elevation endpoint in the cache ({path.name}): give --elevation-url"
                    )
                response = client.get(url, params=params)
                response.raise_for_status()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(response.text, encoding="utf-8")
            # Open-Meteo writes ``nan`` where the model has no height, which JSON does not know.
            answer = json.loads(re.sub(r"\bnan\b", "null", path.read_text(encoding="utf-8")))["elevation"]
            if len(answer) != len(batch):
                raise ValueError(f"{path.name}: {len(answer)} heights for {len(batch)} points")
            heights += [float(z) if z is not None else None for z in answer]
    return heights


def ground_heights(lifts: list[dict[str, Any]], url: Optional[str], cache: Path, offline: bool) -> dict[str, int]:
    """Give each lift the height of the ground at its two ends, and say how many ends got one."""
    ground = iter(elevation([end for lift in lifts for end in lift["ends"]], url, cache, offline))
    counts = {"copernicus_dem": 0, "none": 0}
    for lift in lifts:
        lift["heights"] = []
        for _ in lift["ends"]:
            height = next(ground)
            counts["copernicus_dem" if height is not None else "none"] += 1
            if height is not None:
                lift["heights"].append(height)
    return counts


# --- ski areas ----------------------------------------------------------------------------------------------------------------


def build_ski_areas(
    by_country: dict[str, list[dict[str, Any]]], lifts: list[dict[str, Any]], known: set[str]
) -> tuple[list[dict[str, Any]], int]:
    """The named ski areas with their lifts and heights, each once (the first country that holds it), without those the file of
    France holds; and how many lifts lie in no area."""
    tree = STRtree([lift["middle"] for lift in lifts])
    used: set[int] = set()
    areas, seen, ids = [], set(known), set()
    for code, elements in by_country.items():
        for element in elements:
            ref = osm_ref(element)
            shape, name = area_shape(element), clean(element.get("tags", {}).get("name"))
            if ref in seen or shape is None or not name:
                continue
            seen.add(ref)
            inside = sorted(int(i) for i in tree.query(shape, predicate="contains"))
            used.update(inside)
            heights = [h for i in inside for h in lifts[i]["heights"]]
            point = shape.representative_point()
            west, south, east, north = shape.bounds
            area = {
                "id": f"ski-{slug(name) or 'unnamed'}-{_hash('osm:' + ref)}",
                "name": name,
                "lat": round(point.y, 4),
                "lon": round(point.x, 4),
                "bbox": [round(west, 4), round(south, 4), round(east, 4), round(north, 4)],
                "foot_m": round(min(heights)) if heights else None,
                "top_m": round(max(heights)) if heights else None,
                "lifts": len(inside),
                "lift_kinds": {
                    k: sum(1 for i in inside if lifts[i]["kind"] == k) for k in ("drag", "chair", "gondola", "other")
                },
                "source": "osm",
                "ref": ref,
                "country": code,
                "shape": _rounded(mapping(shape.simplify(SHAPE_TOLERANCE_DEG, preserve_topology=True))),
            }
            if area["id"] in ids:
                raise ValueError(f"two ski areas with the id {area['id']}")
            ids.add(area["id"])
            areas.append(area)
    return sorted(areas, key=lambda a: (slug(a["name"]), a["id"])), len(lifts) - len(used)


# --- files --------------------------------------------------------------------------------------------------------------------


def french_refs(path: Path, key: str) -> set[str]:
    """The OpenStreetMap elements the files of France already hold (``key``: ``beaches`` or ``areas``)."""
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return {item["ref"] for item in json.load(handle)[key] if item.get("source") == "osm"}


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--cache-dir", type=Path, required=True, help="where the Overpass answers and the heights are kept"
    )
    parser.add_argument(
        "--offline", action="store_true", help="ask nothing: the cache directory must hold every answer"
    )
    parser.add_argument(
        "--elevation-url", help="the /v1/elevation endpoint of an Open-Meteo server that holds copernicus_dem90"
    )
    parser.add_argument(
        "--countries", default=",".join(COUNTRIES), help="ISO 3166-1 codes, comma separated (default: all)"
    )
    parser.add_argument(
        "--overpass-url",
        action="append",
        help="an Overpass endpoint to ask, in place of those of tools/build_spots.py (repeat it for several, asked in turn)",
    )
    parser.add_argument("--beaches", type=Path, default=BEACHES_ABROAD_OUTPUT)
    parser.add_argument("--ski-areas", type=Path, default=SKI_AREAS_ABROAD_OUTPUT)
    args = parser.parse_args(argv)
    cache: Path = args.cache_dir
    codes = [c.strip().upper() for c in args.countries.split(",") if c.strip()]
    ask = partial(overpass_gently, urls=tuple(args.overpass_url or OVERPASS_URLS))

    answers: dict[str, dict[str, Any]] = {}
    osm_dates = []
    for code in codes:
        query = country_query(code)
        cached = (cache / cache_name(query)).exists()
        if args.offline and not cached:
            parser.error(f"--offline: no Overpass answer in the cache for {code}")
        started = time.monotonic()
        raw = ask(query, cache, timeout_s=OVERPASS_TIMEOUT_S + 60)
        if raw.get("remark"):
            raise RuntimeError(f"{code}: Overpass says {raw['remark']!r}: the answer is not whole")
        osm_dates.append(raw["osm3s"]["timestamp_osm_base"])
        answers[code] = a = sorted_answer(raw["elements"])
        if not cached:
            time.sleep(OVERPASS_PAUSE_S)
        coast_question = coastline_query(code)
        coast_cached = (cache / cache_name(coast_question)).exists()
        if args.offline and not coast_cached:
            parser.error(f"--offline: no answer in the cache for the coastline of {code}")
        coast = ask(coast_question, cache, timeout_s=OVERPASS_TIMEOUT_S + 60)
        if coast.get("remark"):
            raise RuntimeError(f"{code} coastline: Overpass says {coast['remark']!r}: the answer is not whole")
        osm_dates.append(coast["osm3s"]["timestamp_osm_base"])
        bounds = [e["bounds"] for e in coast["elements"] if "bounds" in e]
        if not coast_cached:
            time.sleep(COAST_PAUSE_S)
        try:
            a["sea"], dates, boxes, downloaded = sea_refs(a["beaches"], cache, args.offline, ask=ask, coastline=bounds)
        except FileNotFoundError as exc:
            parser.error(f"--offline, {code}: {exc}")
        osm_dates.extend(dates)
        print(
            f"{code}: {len(a['beaches'])} named beach elements, {sum(osm_ref(b) in a['sea'] for b in a['beaches'])} near the coastline ({boxes} boxes, "
            f"{downloaded} downloaded; {len(bounds)} coastline ways), {len(a['areas'])} ski areas, {len(a['lifts'])} lifts, {len(a['surf'])} surf spots"
            + ("" if cached and not downloaded else f" ({time.monotonic() - started:.0f} s)"),
            flush=True,
        )
        if downloaded:
            time.sleep(COAST_PAUSE_S)
    osm_data_utc = min(osm_dates)

    beaches = build_beaches({c: country_beaches(answers[c], c) for c in codes}, french_refs(BEACHES_OUTPUT, "beaches"))
    by_country = {
        c: {
            "beaches": sum(1 for b in beaches if b["country"] == c),
            "sea": sum(1 for b in beaches if b["country"] == c and b["water"] == "sea"),
            "surf_spots_not_written": len(answers[c]["surf"]),
        }
        for c in codes
    }
    counts = {
        "sea": sum(1 for b in beaches if b["water"] == "sea"),
        "inland": sum(1 for b in beaches if b["water"] == "inland"),
    }
    write(args.beaches, {
        "osm_data_utc": osm_data_utc, "countries": codes, "count": len(beaches), "counts": counts,
        "by_country": {c: {k: v for k, v in n.items() if k != "surf_spots_not_written"} for c, n in by_country.items()},
        "beaches": [beach_record(b) for b in beaches],
    })  # fmt: skip
    print(f"beaches: {len(beaches)} {counts}")

    lifts, seen_lifts = [], set()
    for code in codes:
        for lift in osm_lifts(answers[code]["lifts"]):
            if lift["ref"] not in seen_lifts:
                seen_lifts.add(lift["ref"])
                lifts.append(lift)
    ends = ground_heights(lifts, args.elevation_url, cache, args.offline)
    areas, outside = build_ski_areas(
        {c: answers[c]["areas"] for c in codes}, lifts, french_refs(SKI_AREAS_OUTPUT, "areas")
    )
    for c in codes:
        mine = [a for a in areas if a["country"] == c]
        by_country[c].update(
            {
                "ski_areas": len(mine),
                "with_lifts": sum(1 for a in mine if a["lifts"]),
                "lifts": sum(a["lifts"] for a in mine),
            }
        )
    write(args.ski_areas, {
        "osm_data_utc": osm_data_utc, "countries": codes, "count": len(areas), "lifts": len(lifts),
        "lifts_in_no_area": outside, "heights": "copernicus_dem_glo90", "lift_ends": ends,
        "by_country": {c: {k: by_country[c][k] for k in ("ski_areas", "with_lifts", "lifts")} for c in codes},
        "areas": areas,
    })  # fmt: skip
    print(f"lift ends: {ends}")
    print(
        f"ski areas: {len(areas)}, {sum(1 for a in areas if a['lifts'])} with lifts; lifts {len(lifts)}, in no area {outside}"
    )
    for c in codes:
        print(f"  {c}: {by_country[c]}")


if __name__ == "__main__":
    main()
