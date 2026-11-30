"""Build the bundled NVE avalanche forecast regions for offline point-in-polygon matching.

Reads the forecast regions of the Norwegian Avalanche Warning Service from NVE's avalanche API
(``GET https://api01.nve.no/hydrology/forecast/avalanche/v6.3.2/api/Region/0``: 24 regions of type "A" and 22 of type "B";
data on api.nve.no is published under the Norwegian Licence for Open Government Data (NLOD),
https://api.nve.no/doc/snoeskredvarsel/). Each region comes with its outline as strings of ``lat,lon`` pairs (the order of the
CAP polygons NVE publishes for the same warnings). The tool keeps the id, the name and the type of each region, simplifies the
shapes while preserving topology, rounds the coordinates to 3 decimal places (~110 m) and writes
``app/data/nve-avalanche-regions.geojson.gz``.

No key is needed. The build is run by hand, when NVE changes its regions (``tools/check_live_feeds.py`` fails when the warnings
name a region this file does not hold); the API itself never calls NVE to place a point.

Usage:
    python tools/build_nve_regions.py [--from-file Region-0.json]
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import MultiPolygon, Polygon, mapping

REGIONS_URL = "https://api01.nve.no/hydrology/forecast/avalanche/v6.3.2/api/Region/0"
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "app" / "data" / "nve-avalanche-regions.geojson.gz"
SIMPLIFY_TOLERANCE_DEG = 0.003
COORD_DECIMALS = 3
USER_AGENT = "vigie-api (personal project; tools/build_nve_regions.py)"


def _round_coords(obj: Any, decimals: int = COORD_DECIMALS) -> Any:
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(float(obj[0]), decimals), round(float(obj[1]), decimals)]
        return [_round_coords(item, decimals) for item in obj]
    return obj


def _ring(text: str) -> Polygon:
    """One outline: ``"lat,lon lat,lon ..."`` (latitude first, as in NVE's CAP polygons) as a shapely polygon in lon, lat."""
    points: list[tuple[float, float]] = []
    for pair in text.split():
        lat_s, lon_s = pair.split(",")
        points.append((float(lon_s), float(lat_s)))
    if len(points) < 4:
        raise ValueError("an outline needs at least four points")
    return Polygon(points)


def convert(payload: Any) -> dict[str, Any]:
    """The bundled collection built from the answer of ``Region/0`` (no network). A region without an id, a name or a usable
    outline is left out."""
    if not isinstance(payload, list):
        raise ValueError("Region/0 did not return a list of regions")
    features: list[dict[str, Any]] = []
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        region_id, name, outlines = raw.get("Id"), raw.get("Name"), raw.get("Polygon")
        if not isinstance(region_id, int) or not isinstance(name, str) or not name.strip() or not isinstance(outlines, list):
            continue
        try:
            polygons = [_ring(text) for text in outlines if isinstance(text, str) and text.strip()]
        except ValueError:
            continue
        if not polygons:
            continue
        geom = polygons[0] if len(polygons) == 1 else MultiPolygon(polygons)
        if not geom.is_valid:
            geom = geom.buffer(0)
        geom = geom.simplify(SIMPLIFY_TOLERANCE_DEG, preserve_topology=True)
        if geom.is_empty:
            continue
        geom_dict = mapping(geom)
        geom_dict["coordinates"] = _round_coords(geom_dict["coordinates"])
        type_name = raw.get("TypeName")
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "id": region_id,
                    "name": name.strip(),
                    "type": type_name if isinstance(type_name, str) and type_name.strip() else None,
                },
                "geometry": geom_dict,
            }
        )
    features.sort(key=lambda f: f["properties"]["id"])
    return {
        "type": "FeatureCollection",
        "license": "Norwegian Licence for Open Government Data (NLOD), NVE",
        "source": "https://api.nve.no/doc/snoeskredvarsel/",
        "note": "Forecast regions of the Norwegian Avalanche Warning Service (A and B regions), built by tools/build_nve_regions.py",
        "features": features,
    }


def write_collection(path: Path, collection: dict[str, Any]) -> dict[str, Any]:
    encoded = json.dumps(collection, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0 keeps the gzip header deterministic.
    path.write_bytes(gzip.compress(encoded, compresslevel=9, mtime=0))
    return {"features": len(collection["features"]), "bytes": path.stat().st_size, "path": str(path)}


def download() -> Any:
    with httpx.Client(timeout=60.0, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}) as client:
        resp = client.get(REGIONS_URL)
        resp.raise_for_status()
        return resp.json()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from-file", type=Path, help="read a saved answer of Region/0 instead of calling the API")
    args = parser.parse_args(argv)
    payload = json.loads(args.from_file.read_text(encoding="utf-8")) if args.from_file is not None else download()
    summary = write_collection(OUTPUT_PATH, convert(payload))
    print(f"Wrote {summary['features']} NVE avalanche regions ({summary['bytes']} bytes) to {summary['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
