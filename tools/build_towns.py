"""Build the fixed list of the towns whose weather the API keeps ready (``app/data/towns.json.gz``, ``GET /v1/towns/weather``, ADR 0052).

The maps of the site, of the Android app and of the Home Assistant card draw the weather of the towns the base map names in view;
each town was read one cell at a time when it came into view. A fixed list lets the API read them all once an hour, in batches,
before anyone asks. Nothing is read from the Internet by the API: this script downloads its three sources once, when it is run::

    python tools/build_towns.py --cache-dir DIR            # download into DIR (kept for the next run), write app/data/towns.json.gz
    python tools/build_towns.py --cache-dir DIR --offline  # build from what DIR already holds
    python tools/build_towns.py --cache-dir DIR --no-base-map  # the list of ADR 0052 alone (the two sources below)

Sources (credits in ``app/attribution.py``, rows in ``SOURCES.md``):

- **France, its overseas departments included**: the communes of at least ``FRANCE_MIN_POPULATION`` inhabitants of "Liste des
  communes de France" (data.gouv.fr, published by Ville de rêve, Licence Ouverte 2.0 as the dataset states, Code officiel
  géographique 2026 and the populations it gives), placed at their town hall (``latitude_mairie``, ``longitude_mairie``): the point a
  map names a town at is near its centre, not at the centroid of the commune's land.
- **The rest of the world** (the overseas collectivities of France included): the populated places of Natural Earth
  (``ne_10m_populated_places``, public domain) of ``SCALERANK`` at most ``WORLD_MAX_SCALERANK``, the ones a world map names first,
  with Natural Earth's French name when it has one. The places of metropolitan France and of the overseas departments are left to
  the communes above.
- **The places the base map names** (ADR 0090): the cities, towns and villages of the tiles of the site's own base map (OpenFreeMap's
  tiles, data © OpenStreetMap contributors, ODbL), added where the two sources above leave a cell of the weather grid that a map
  asks for without a town: ``tools/base_map_places.py`` replays the views of the site and keeps the cells that hold a pill most
  often, as many as one read of the list can take within the ceiling of ``towns_weather`` (``max_batches_a_read``).
- **The beaches and the ski areas of France** (ADR 0095): every place of the repository's own catalogues of France,
  ``app/data/beaches.json.gz`` and ``app/data/ski-areas.json.gz`` (``tools/build_beaches_ski_areas.py``: the IGN's BD TOPO and
  OpenStreetMap), whose point is in France or in one of its overseas territories by Natural Earth's borders (``CountryIndex``): the
  catalogue of France holds a few areas across the border whose point is abroad (Courmayeur, Grandvalira), and those stay out, as do
  the catalogues of the other countries. Nothing is downloaded for them; their rows come after every row above, which do not move.

What a row is in the file: an identifier (``fr-<INSEE code>``, ``ne-<Wikidata id>`` or ``ne-<name>-<country>``, ``bm-<id of the
feature of the base map>``, and for a beach or a ski area the identifier its catalogue gives it, ``beach-…`` or ``ski-…``), its name as
the source writes it, the French name when the source gives another one, its country (ISO 3166-1 alpha-2), its position (4 decimals),
the population the source gives (Natural Earth's ``POP_MAX`` is its own estimate, said so in the credit; the base map, the beaches and
the ski areas give none), its ``kind`` (``town``, ``beach`` or ``ski_area``) and, for a beach or a ski area, ``place_id``, the identifier
of ``GET /v1/beaches`` or ``GET /v1/ski/areas``. The towns are ordered by population, largest first, so that a map can take the first
ones; the places of the base map come after all of them, the most often drawn first, then the ski areas and the beaches, in the order
of their catalogues. No weather is in the file: the API reads it (ADR 0052).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app.collectors.budget import DEFAULT_BUDGET_FRACTION, QUOTAS  # noqa: E402
from app.collectors.grid import DEFAULT_FORECAST_GRID_DEG, snap_to_grid  # noqa: E402
from app.collectors.meteofrance_weather import in_france_box  # noqa: E402
from app.services.beaches import BEACHES_FILE, SKI_AREAS_FILE  # noqa: E402
from app.services.geoindex import CountryIndex  # noqa: E402
from app.services.towns_weather import (  # noqa: E402
    BATCH_SIZE,
    KIND_BEACH,
    KIND_SKI_AREA,
    KIND_TOWN,
    LIST_FIELDS,
    REFRESH_S,
    SOURCE_METEOFRANCE,
    SOURCE_OPEN_METEO,
)
from tools import base_map_places as base_map  # noqa: E402
from tools.build_geometries import download  # noqa: E402

OUTPUT = REPO_ROOT / "app" / "data" / "towns.json.gz"

# The files read, pinned: a source that changes under the same address is reported (the build goes on and says so).
COMMUNES_URL = (
    "https://static.data.gouv.fr/resources/communes-et-villes-de-france-en-csv-excel-json-parquet-et-feather/"
    "20260617-160400/communes-france-2026.csv.gz"
)
COMMUNES_SHA256 = "9864593c78fde09728dcd5d3b8d87829075ab0a1cb22f8bfac117a67cc347a7a"
COMMUNES_PAGE = "https://www.data.gouv.fr/datasets/liste-des-communes-de-france-code-insee-codes-postaux-epci-population-superficie-62-indicateurs"
NE_COMMIT = "ca96624a56bd078437bca8184e78163e5039ad19"
NE_URL = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{NE_COMMIT}/geojson/ne_10m_populated_places.geojson"
NE_SHA256 = "9b8e3de09048ef00dfc70357dbb9fa324493f214b5e0ae4daf1aa79a8d10116b"

# The base map of the site, as one planet of OpenFreeMap built it (``scripts/build-basemap.mjs`` of vigie-web, monthly): its manifest and
# the digest of the 1,586 tiles of its ``light`` theme are pinned like the files above.
BASEMAP_FOLDER = "20261122"
BASEMAP_URL = f"https://vigie.auxfilsdesidees.fr/data/basemap/{BASEMAP_FOLDER}"
BASEMAP_MANIFEST_SHA256 = "9ce22e7b868de7c85f9ae50fb69f83480b30bd3eda2df0f4870a9d5d882312d2"
BASEMAP_TILES_SHA256 = "c932d78a66664388630487e482cf26ac8601929e75e04a3a11efcdb54c86667a"
BASEMAP_PAGE = "https://openfreemap.org"
BASEMAP_THEME = "light"

FRANCE_MIN_POPULATION = 10_000
WORLD_MAX_SCALERANK = 4
# Natural Earth's places in these countries are left to the communes (metropolitan France and the overseas departments).
COVERED_BY_COMMUNES = {"FR", "GP", "MQ", "GF", "RE", "YT"}
# The overseas departments by their code in the list of communes.
DEPARTMENT_COUNTRY = {"971": "GP", "972": "MQ", "973": "GF", "974": "RE", "976": "YT"}
DECIMALS = 4
# France and the overseas territories that have their own code in Natural Earth's borders (``CountryIndex``): a beach or a ski area of
# the catalogues of France is kept when its point is in one of them (ADR 0095).
FRENCH_TERRITORIES = ("FR", "GP", "MQ", "GF", "RE", "YT", "PM", "BL", "MF", "NC", "PF", "WF", "TF")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_pin(path: Path, expected: str, name: str) -> None:
    got = sha256(path)
    if got != expected:
        print(f"warning: {name} changed under its address (sha256 {got}, pinned {expected}): rewrite the credit date", file=sys.stderr)


def french_towns(path: Path) -> list[dict[str, Any]]:
    """The communes of at least ``FRANCE_MIN_POPULATION`` inhabitants, at their town hall."""
    rows = csv.DictReader(io.TextIOWrapper(gzip.open(path), encoding="utf-8"))
    towns = []
    for row in rows:
        try:
            population = int(float(row["population"]))
            lat, lon = float(row["latitude_mairie"]), float(row["longitude_mairie"])
        except (KeyError, ValueError):
            continue  # no population or no town hall: not placed, not guessed
        if population < FRANCE_MIN_POPULATION:
            continue
        department = row["dep_code"]
        towns.append(
            {
                "id": f"fr-{row['code_insee']}",
                "name": row["nom_standard"],
                "name_fr": None,
                "country": DEPARTMENT_COUNTRY.get(department, "FR"),
                "lat": round(lat, DECIMALS),
                "lon": round(lon, DECIMALS),
                "population": population,
            }
        )
    return towns


def world_towns(path: Path) -> list[dict[str, Any]]:
    """The populated places of Natural Earth a world map names first, outside metropolitan France and its overseas departments."""
    features = json.loads(path.read_text(encoding="utf-8"))["features"]
    towns = []
    seen: set[str] = set()
    for feature in features:
        p = feature["properties"]
        country = (p.get("ISO_A2") or "").upper()
        if p.get("SCALERANK") is None or p["SCALERANK"] > WORLD_MAX_SCALERANK or country in COVERED_BY_COMMUNES:
            continue
        if len(country) != 2 or not country.isalpha():
            continue  # a place Natural Earth gives no country code: not placed in a country by guess
        name = p.get("NAME") or ""
        if not name:
            continue
        wikidata = p.get("WIKIDATAID") or ""
        town_id = f"ne-{wikidata}" if wikidata else f"ne-{name.lower().replace(' ', '-')}-{country.lower()}"
        if town_id in seen:
            continue
        seen.add(town_id)
        name_fr: Optional[str] = p.get("NAME_FR") or None
        population = p.get("POP_MAX")
        towns.append(
            {
                "id": town_id,
                "name": name,
                "name_fr": name_fr if name_fr and name_fr != name else None,
                "country": country,
                "lat": round(float(p["LATITUDE"]), DECIMALS),
                "lon": round(float(p["LONGITUDE"]), DECIMALS),
                "population": int(population) if isinstance(population, (int, float)) and population > 0 else None,
            }
        )
    return towns


def french_places(
    beaches_path: Path = BEACHES_FILE, ski_areas_path: Path = SKI_AREAS_FILE, countries: Optional[CountryIndex] = None
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The ski areas and the beaches of the catalogues of France whose point is in France or one of its overseas territories, as rows
    of the list (ADR 0095), and what was left out (printed by ``main``). A place whose point Natural Earth's borders put abroad only (an
    area across the border, Courmayeur; a beach of Monaco) is left out: it is not given France by guess. Where the borders put the point
    in two countries, one of them French (they are coarse, Avoriaz), the French one is its country."""
    countries = countries or CountryIndex.from_file()
    with gzip.open(ski_areas_path, "rt", encoding="utf-8") as handle:
        areas = json.load(handle)["areas"]
    with gzip.open(beaches_path, "rt", encoding="utf-8") as handle:
        beaches = json.load(handle)["beaches"]
    rows: list[dict[str, Any]] = []
    left_out: dict[str, list[str]] = {KIND_SKI_AREA: [], KIND_BEACH: []}
    for kind, places in ((KIND_SKI_AREA, areas), (KIND_BEACH, beaches)):
        for place in places:
            lat, lon = round(float(place["lat"]), DECIMALS), round(float(place["lon"]), DECIMALS)
            found = countries.countries_for_point(lat, lon)
            country = next((code for code in found if code in FRENCH_TERRITORIES), None)
            if country is None:
                left_out[kind].append(f"{place['name']} ({'/'.join(found) or 'no country'})")
                continue
            rows.append(
                {"id": place["id"], "name": place["name"], "name_fr": None, "country": country, "lat": lat, "lon": lon,
                 "population": None, "kind": kind, "place_id": place["id"]}
            )  # fmt: skip
    report = {
        "ski_areas": len(areas),
        "ski_areas_kept": sum(1 for row in rows if row["kind"] == KIND_SKI_AREA),
        "beaches": len(beaches),
        "beaches_kept": sum(1 for row in rows if row["kind"] == KIND_BEACH),
        "left_out_abroad": left_out,
    }
    return rows, report


def max_batches_a_read() -> int:
    """How many requests one read of the list may take: the ceiling of ``towns_weather`` (``app/collectors/budget.py``, held to
    ``DEFAULT_BUDGET_FRACTION`` of it) shared by the reads of an hour and one more, which a restart or a read made up after a stale
    answer adds. With a read every 15 minutes and the ceiling of 120 an hour that is 21: five reads of 21 requests are 105 of the 108
    the budget lets through."""
    calls = next(limit.calls for limit in QUOTAS["towns_weather"].limits if limit.window_s == 3600)
    reads_an_hour = 3600 / REFRESH_S
    return int(calls * DEFAULT_BUDGET_FRACTION // (reads_an_hour + 1))


def source_of(lat: float, lon: float) -> str:
    """The instance that reads a town at this position: the gateway in the box of France, the self-hosted Open-Meteo elsewhere
    (``towns_weather.py``). It is the town's own position that counts, not its node's: a town just outside the box can fall at a node
    inside it (London, Lucca)."""
    return SOURCE_METEOFRANCE if in_france_box(lat, lon) else SOURCE_OPEN_METEO


def nodes_by_source(towns: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """How many nodes each instance reads for ``towns``, counted as ``TownsWeatherService`` sends them: a town goes to the instance
    of its own position, and a node is read once by each instance that has a town at it."""
    read = {(source_of(town["lat"], town["lon"]), snap_to_grid(town["lat"], town["lon"], DEFAULT_FORECAST_GRID_DEG)) for town in towns}
    counts: dict[str, int] = {}
    for source, _node in read:
        counts[source] = counts.get(source, 0) + 1
    return counts


def base_map_towns(tiles_dir: Path, towns: list[dict[str, Any]], max_batches: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The places of the base map to add to ``towns``, as rows, and what was done (printed by ``main``): see ``tools/base_map_places.py``."""
    grid = DEFAULT_FORECAST_GRID_DEG

    def cell_of(lat: float, lon: float) -> tuple[float, float]:
        return snap_to_grid(lat, lon, grid)

    held = {cell_of(town["lat"], town["lon"]) for town in towns}
    held_by_source = nodes_by_source(towns)
    replay = base_map.Replay(base_map.read_all(tiles_dir))
    score, stands_for, per_view = base_map.score_cells(replay, cell_of)
    countries = CountryIndex.from_file()
    candidates: list[base_map.Candidate] = []
    rows: dict[tuple[float, float], dict[str, Any]] = {}
    left_out = 0
    for cell, place in stands_for.items():
        if cell in held:
            continue
        found = countries.countries_for_point(place.lat, place.lon)
        position = next(
            ((round(place.lat, d), round(place.lon, d)) for d in (4, 5, 6) if cell_of(round(place.lat, d), round(place.lon, d)) == cell), None
        )
        if not found or position is None:
            left_out += 1  # a place in no country is not given one by guess; a position that rounds into another cell is not moved
            continue
        name = place.name_en or place.name_latin or place.name
        rows[cell] = {
            "id": f"bm-{place.id}",  # made unique below: a place is read at the cell of each zoom's tile, which may differ
            "name": name,
            "name_fr": place.name_fr if place.name_fr and place.name_fr != name else None,
            "country": found[0],
            "lat": position[0],
            "lon": position[1],
            "population": None,
        }
        candidates.append(base_map.Candidate(cell, place, score[cell]))

    def source_of_row(lat: float, lon: float) -> str:
        row = rows[(lat, lon)]  # the instance of the row that is added for this cell, at its own position (``nodes_by_source``)
        return source_of(row["lat"], row["lon"])

    chosen = base_map.choose(candidates, held_by_source, source_of_row, BATCH_SIZE, max_batches)
    after = held | {c.cell for c in chosen}
    counts = dict(held_by_source)
    for c in chosen:
        counts[source_of_row(*c.cell)] = counts.get(source_of_row(*c.cell), 0) + 1
    coverage = {}
    for family in ("france", "europe", "world"):
        cells = [c for f, view in per_view if f == family for c in view]
        if cells:
            coverage[family] = {"before": round(sum(c in held for c in cells) / len(cells), 3), "after": round(sum(c in after for c in cells) / len(cells), 3)}
    report = {
        "places_read": replay.places,
        "views_replayed": len(per_view),
        "cells_with_a_pill": len(score),
        "cells_with_a_pill_not_in_the_list": sum(1 for cell in score if cell not in held),
        "cells_left_out_no_country_or_moved": left_out,
        "cells_added": len(chosen),
        "cells_before": len(held),
        "cells_after": len(after),
        "batches_a_read_before": base_map.batches_needed(held_by_source, BATCH_SIZE),
        "batches_a_read_after": base_map.batches_needed(counts, BATCH_SIZE),
        "batches_a_read_allowed": max_batches,
        "share_of_the_pills_whose_cell_is_in_the_list": coverage,
    }
    added: list[dict[str, Any]] = []
    uses: dict[str, int] = {}
    for c in chosen:
        row = dict(rows[c.cell])
        uses[row["id"]] = uses.get(row["id"], 0) + 1
        if uses[row["id"]] > 1:
            row["id"] = f"{row['id']}-{uses[row['id']]}"  # the same feature of the base map at a second cell: the tiles of each zoom round its point
        added.append(row)
    return added, report


def build(
    cache_dir: Path, offline: bool, base_map_cells: bool = True, max_batches: Optional[int] = None, beaches_and_ski_areas: bool = True
) -> tuple[dict[str, Any], Optional[dict[str, Any]]]:
    communes = cache_dir / "communes-france-2026.csv.gz"
    places = cache_dir / f"ne_10m_populated_places-{NE_COMMIT[:7]}.geojson"
    tiles = cache_dir / f"base-map-{BASEMAP_FOLDER}" / BASEMAP_THEME
    manifest = cache_dir / f"base-map-{BASEMAP_FOLDER}-manifest.json"
    if not offline:
        download(COMMUNES_URL, communes)
        download(NE_URL, places)
        if base_map_cells:
            download(f"{BASEMAP_URL}/manifest.json", manifest)
            base_map.download_tiles(f"{BASEMAP_URL}/{BASEMAP_THEME}", tiles)
    check_pin(communes, COMMUNES_SHA256, "the list of communes")
    check_pin(places, NE_SHA256, "Natural Earth's populated places")
    towns = french_towns(communes) + world_towns(places)
    towns.sort(key=lambda town: (-(town["population"] or 0), town["id"]))
    sources = [
        {"name": "Liste des communes de France (Ville de rêve, data.gouv.fr)", "url": COMMUNES_PAGE, "file": COMMUNES_URL,
         "sha256": COMMUNES_SHA256, "licence": "Licence Ouverte 2.0", "kept": f"communes of at least {FRANCE_MIN_POPULATION} inhabitants"},
        {"name": "Natural Earth ne_10m_populated_places", "url": "https://www.naturalearthdata.com/", "file": NE_URL,
         "sha256": NE_SHA256, "licence": "public domain", "kept": f"SCALERANK at most {WORLD_MAX_SCALERANK}, outside France and its overseas departments"},
    ]  # fmt: skip
    report = None
    if base_map_cells:
        check_pin(manifest, BASEMAP_MANIFEST_SHA256, "the manifest of the base map")
        digest = base_map.tiles_digest(tiles)
        if digest != BASEMAP_TILES_SHA256:
            print(f"warning: the tiles of the base map changed (digest {digest}, pinned {BASEMAP_TILES_SHA256}): rewrite the credit date", file=sys.stderr)
        added, report = base_map_towns(tiles, towns, max_batches_a_read() if max_batches is None else max_batches)
        towns = towns + added  # after every town of the other sources, the most often drawn first: the rows before are untouched
        sources.append(
            {"name": "Places of the base map of the site (tiles of OpenFreeMap, data © OpenStreetMap contributors)", "url": BASEMAP_PAGE,
             "file": f"{BASEMAP_URL}/manifest.json", "sha256": BASEMAP_TILES_SHA256, "licence": "ODbL 1.0",
             "kept": "the cities, towns and villages of the tiles, where the cell of the weather grid holds none of the towns above"}
        )  # fmt: skip
    for town in towns:
        town.setdefault("kind", KIND_TOWN)
        town.setdefault("place_id", None)
    if beaches_and_ski_areas:
        # After every town, which do not move (ADR 0095): the nodes they add are counted by the tests of the list and in the report.
        rows, places_report = french_places()
        held = nodes_by_source(towns)
        towns = towns + rows
        after = nodes_by_source(towns)
        places_report["nodes_before"] = held
        places_report["nodes_after"] = after
        places_report["batches_a_read_before"] = base_map.batches_needed(held, BATCH_SIZE)
        places_report["batches_a_read_after"] = base_map.batches_needed(after, BATCH_SIZE)
        report = {**(report or {}), "beaches_and_ski_areas": places_report}
        for path, kept in ((SKI_AREAS_FILE, "the ski areas whose point is in France or one of its overseas territories"),
                           (BEACHES_FILE, "the beaches whose point is in France or one of its overseas territories")):
            sources.append(
                {"name": f"Vigie's catalogue of France, {path.name} (IGN BD TOPO and OpenStreetMap)",
                 "url": "https://github.com/Axellum/vigie-api/blob/main/app/data/README.md", "file": f"app/data/{path.name}",
                 "sha256": sha256(path), "licence": "ODbL 1.0 (OpenStreetMap), Licence Ouverte 2.0 (IGN)", "kept": kept}
            )  # fmt: skip
    fields = list(LIST_FIELDS)
    return {"sources": sources, "fields": fields, "towns": [[town[name] for name in fields] for town in towns]}, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--no-base-map", action="store_true", help="the list of ADR 0052 alone, without the places of the base map")
    parser.add_argument("--max-batches", type=int, default=None, help=f"requests of one read (default: {max_batches_a_read()}, from the ceiling)")
    parser.add_argument("--no-places", action="store_true", help="without the beaches and the ski areas of France (ADR 0095)")
    args = parser.parse_args()
    data, report = build(
        args.cache_dir, args.offline, base_map_cells=not args.no_base_map, max_batches=args.max_batches, beaches_and_ski_areas=not args.no_places
    )
    if report:
        print(json.dumps(report, indent=2, ensure_ascii=False), file=sys.stderr)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    args.output.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    countries = {row[3] for row in data["towns"]}
    kinds: dict[str, int] = {}
    for row in data["towns"]:
        kinds[row[7]] = kinds.get(row[7], 0) + 1
    print(f"{len(data['towns'])} rows ({kinds}) in {len(countries)} countries, {args.output.stat().st_size} bytes: {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
