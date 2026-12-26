"""Build the communes of the places of the French coast (``app/data/sea-communes.json``).

The bathing sites of ``app/data/sea-places.json.gz`` carry the code of their commune in their reference; the ports carry none. This
script asks the "API Découpage Administratif" (geo.api.gouv.fr, Licence Ouverte 2.0) once, when it is run, and writes the file the
API reads (``GET /v1/sea/communes``): the name and the department of each commune that has a bathing site, and the commune each port
stands in. Nothing is asked of it while the API runs::

    python tools/build_sea_communes.py --cache-dir DIR            # download into DIR (kept for the next run), write the file
    python tools/build_sea_communes.py --cache-dir DIR --offline  # build from what DIR already holds

A port whose point falls in the water is in no commune. The nearest one is then looked for on circles of ``RINGS_M`` around it: the
first circle that meets land decides, and only when every point of it on land is in the same commune. Otherwise the port has no
commune (``null``), never a guessed one.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
PLACES = REPO_ROOT / "app" / "data" / "sea-places.json.gz"
OUTPUT = REPO_ROOT / "app" / "data" / "sea-communes.json"
API = "https://geo.api.gouv.fr/communes"
USER_AGENT = "vigie-api build script (https://github.com/Axellum/vigie-api)"
RINGS_M = (100, 250, 500)
"""How far from a port in the water its commune is looked for (metres): a choice of Vigie."""
BEARINGS = 12
MONACO = frozenset({"port-port-de-fontvieille-7b9b", "port-port-hercule-e990"})
"""The ports of Monaco that the Sandre lists: the service knows the communes of France alone and would give them the next one."""

CommuneAt = Callable[[float, float], Optional[str]]


def bathing_commune(ref: str) -> str:
    """The INSEE code of the commune, first part of the reference of a bathing site (``40304/1848``)."""
    return ref.split("/", 1)[0]


def around(lat: float, lon: float, metres: float) -> list[tuple[float, float]]:
    """``BEARINGS`` points of the circle of that radius."""
    out = []
    for i in range(BEARINGS):
        turn = 2 * math.pi * i / BEARINGS
        out.append(
            (
                round(lat + metres * math.cos(turn) / 111_195, 5),
                round(lon + metres * math.sin(turn) / (111_195 * math.cos(math.radians(lat))), 5),
            )
        )
    return out


def port_commune(lat: float, lon: float, commune_at: CommuneAt) -> Optional[str]:
    """The commune a port stands in, or the only one beside it when its point is in the water; None when there is none, or two."""
    code = commune_at(lat, lon)
    if code:
        return code
    for metres in RINGS_M:
        codes = {found for point in around(lat, lon, metres) if (found := commune_at(*point))}
        if codes:
            return codes.pop() if len(codes) == 1 else None
    return None


def build(
    places: list[dict[str, Any]], names: dict[str, dict[str, Any]], commune_at: CommuneAt, read_utc: str
) -> dict[str, Any]:
    """The content of the file: the communes by code, and the commune of each port by the id of its place."""
    codes = sorted({bathing_commune(p["ref"]) for p in places if p["type"] == "bathing"})
    missing = [code for code in codes if code not in names]
    if missing:
        raise SystemExit(f"communes that geo.api.gouv.fr does not know (merged since?): {missing}")
    ports = [p for p in places if p["type"] == "port"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        found = list(
            pool.map(lambda p: None if p["id"] in MONACO else port_commune(p["lat"], p["lon"], commune_at), ports)
        )
    return {
        "read_utc": read_utc,
        "communes": {
            code: {
                "name": names[code]["nom"],
                "department_code": names[code]["departement"]["code"],
                "department": names[code]["departement"]["nom"],
            }
            for code in codes
        },
        "ports": {p["id"]: code for p, code in sorted(zip(ports, found, strict=True), key=lambda row: row[0]["id"])},
    }


class Cache:
    """The answers of the service, kept in a file so that a run that stops goes on from there."""

    def __init__(self, folder: Path, offline: bool) -> None:
        self.path = folder / "communes-at.json"
        self.names_path = folder / "communes.json"
        self.offline = offline
        self.at: dict[str, Optional[str]] = (
            json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
        )

    def _get(self, query: dict[str, str]) -> Any:
        if self.offline:
            raise SystemExit("not in the cache, and --offline was given")
        request = urllib.request.Request(f"{API}?{urllib.parse.urlencode(query)}", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310 (a fixed https address)
            return json.load(answer)

    def names(self) -> dict[str, dict[str, Any]]:
        if not self.names_path.exists():
            rows = self._get({"fields": "code,nom,departement", "format": "json"})
            self.names_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        return {row["code"]: row for row in json.loads(self.names_path.read_text(encoding="utf-8"))}

    def commune_at(self, lat: float, lon: float) -> Optional[str]:
        key = f"{lat},{lon}"
        if key not in self.at:
            rows = self._get({"lat": str(lat), "lon": str(lon), "fields": "code", "format": "json"})
            self.at[key] = rows[0]["code"] if rows else None
        return self.at[key]

    def save(self) -> None:
        self.path.write_text(json.dumps(self.at, sort_keys=True), encoding="utf-8")


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--offline", action="store_true", help="download nothing")
    args = parser.parse_args(argv)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    with gzip.open(PLACES, "rt", encoding="utf-8") as handle:
        places = json.load(handle)["places"]
    cache = Cache(args.cache_dir, args.offline)
    names = cache.names()
    read = dt.datetime.fromtimestamp(cache.names_path.stat().st_mtime, dt.timezone.utc)
    try:
        data = build(places, names, cache.commune_at, read.strftime("%Y-%m-%dT%H:%M:%SZ"))
    finally:
        cache.save()
    # One line a commune and a port, so that a rebuild shows what moved.
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    without = sum(1 for code in data["ports"].values() if code is None)
    print(f"wrote {OUTPUT}: {len(data['communes'])} communes, {len(data['ports'])} ports, {without} without a commune")


if __name__ == "__main__":
    sys.exit(main())
