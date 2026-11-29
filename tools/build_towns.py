"""Build the fixed list of the towns whose weather the API keeps ready (``app/data/towns.json.gz``, ``GET /v1/towns/weather``, ADR 0052).

The maps of the site, of the Android app and of the Home Assistant card draw the weather of the towns the base map names in view;
each town was read one cell at a time when it came into view. A fixed list lets the API read them all once an hour, in batches,
before anyone asks. Nothing is read from the Internet by the API: this script downloads the two sources once, when it is run::

    python tools/build_towns.py --cache-dir DIR            # download into DIR (kept for the next run), write app/data/towns.json.gz
    python tools/build_towns.py --cache-dir DIR --offline  # build from what DIR already holds

Sources (credits in ``app/attribution.py``, rows in ``SOURCES.md``):

- **France, its overseas departments included**: the communes of at least ``FRANCE_MIN_POPULATION`` inhabitants of "Liste des
  communes de France" (data.gouv.fr, published by Ville de rêve, Licence Ouverte 2.0 as the dataset states, Code officiel
  géographique 2026 and the populations it gives), placed at their town hall (``latitude_mairie``, ``longitude_mairie``): the point a
  map names a town at is near its centre, not at the centroid of the commune's land.
- **The rest of the world** (the overseas collectivities of France included): the populated places of Natural Earth
  (``ne_10m_populated_places``, public domain) of ``SCALERANK`` at most ``WORLD_MAX_SCALERANK``, the ones a world map names first,
  with Natural Earth's French name when it has one. The places of metropolitan France and of the overseas departments are left to
  the communes above.

What a town is in the file: an identifier (``fr-<INSEE code>`` or ``ne-<Wikidata id>``, else ``ne-<name>-<country>``), its name as
the source writes it, the French name when Natural Earth gives another one, its country (ISO 3166-1 alpha-2), its position (4
decimals) and the population the source gives (Natural Earth's ``POP_MAX`` is its own estimate, said so in the credit). Ordered by
population, largest first, so that a map can take the first ones. No weather is in the file: the API reads it (ADR 0052).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import sys
from pathlib import Path
from typing import Any, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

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

FRANCE_MIN_POPULATION = 10_000
WORLD_MAX_SCALERANK = 4
# Natural Earth's places in these countries are left to the communes (metropolitan France and the overseas departments).
COVERED_BY_COMMUNES = {"FR", "GP", "MQ", "GF", "RE", "YT"}
# The overseas departments by their code in the list of communes.
DEPARTMENT_COUNTRY = {"971": "GP", "972": "MQ", "973": "GF", "974": "RE", "976": "YT"}
DECIMALS = 4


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


def build(cache_dir: Path, offline: bool) -> dict[str, Any]:
    communes = cache_dir / "communes-france-2026.csv.gz"
    places = cache_dir / f"ne_10m_populated_places-{NE_COMMIT[:7]}.geojson"
    if not offline:
        download(COMMUNES_URL, communes)
        download(NE_URL, places)
    check_pin(communes, COMMUNES_SHA256, "the list of communes")
    check_pin(places, NE_SHA256, "Natural Earth's populated places")
    towns = french_towns(communes) + world_towns(places)
    towns.sort(key=lambda town: (-(town["population"] or 0), town["id"]))
    fields = ["id", "name", "name_fr", "country", "lat", "lon", "population"]
    return {
        "sources": [
            {"name": "Liste des communes de France (Ville de rêve, data.gouv.fr)", "url": COMMUNES_PAGE, "file": COMMUNES_URL,
             "sha256": COMMUNES_SHA256, "licence": "Licence Ouverte 2.0", "kept": f"communes of at least {FRANCE_MIN_POPULATION} inhabitants"},
            {"name": "Natural Earth ne_10m_populated_places", "url": "https://www.naturalearthdata.com/", "file": NE_URL,
             "sha256": NE_SHA256, "licence": "public domain", "kept": f"SCALERANK at most {WORLD_MAX_SCALERANK}, outside France and its overseas departments"},
        ],
        "fields": fields,
        "towns": [[town[name] for name in fields] for town in towns],
    }  # fmt: skip


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    data = build(args.cache_dir, args.offline)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    args.output.write_bytes(gzip.compress(payload, compresslevel=9, mtime=0))
    countries = {row[3] for row in data["towns"]}
    print(f"{len(data['towns'])} towns in {len(countries)} countries, {args.output.stat().st_size} bytes: {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
