"""Build the French mountain refuges and shelters catalogue (``app/data/fr-mountain-shelters.json.gz``).

Reads two open IGN datasets once through the Géoplateforme (Licence Ouverte 2.0, ``cartes.gouv.fr/cgu/`` v2024-10-15) and writes
a compact static file served offline by ``GET /v1/hiking/shelters`` and ``GET /v1/hiking/shelters/map`` (ADR 0110)::

    python tools/build_fr_shelters.py --cache-dir DIR            # download into DIR (kept for reuse), write output file
    python tools/build_fr_shelters.py --cache-dir DIR --offline  # rebuild from cached answers only, zero network calls

Sources:
- **locations and attributes**: IGN BD TOPO ``zone_d_activite_ou_d_interet`` with ``nature IN ('Refuge','Abri de montagne')``
  read through the WFS 2.0.0 endpoint of the Géoplateforme (``SORTBY=cleabs``, ``COUNT=1000``);
- **ground elevations**: IGN RGE ALTI (``ign_rge_alti_wld``) read through the altimetry REST endpoint in batches of 50 points
  with ``zonly="true"`` (a string; the service rejects JSON booleans) and ``0.25 s`` pacing (below the 5 req/s fair-use limit).

Zero Overpass / OpenStreetMap data is mixed into this file: it stays purely under Licence Ouverte 2.0 (Etalab).
The output never claims whether a refuge or shelter is open, guarded today, accessible, or has available capacity.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

import httpx
from shapely.geometry import shape

WFS_URL = "https://data.geopf.fr/wfs/ows"
WFS_LAYER = "BDTOPO_V3:zone_d_activite_ou_d_interet"
WFS_CQL = "nature IN ('Refuge','Abri de montagne')"
WFS_PAGE = 1000

ALTI_URL = "https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json"
ALTI_RESOURCE = "ign_rge_alti_wld"
ALTI_BATCH = 50
ALTI_PAUSE_S = 0.25
NO_HEIGHT = -9999.0

USER_AGENT = "Vigie-Build/1.0 (+https://github.com/Axellum/vigie-api)"
LICENCE = "Licence Ouverte 2.0 (Etalab)"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "app" / "data" / "fr-mountain-shelters.json.gz"
KIND_BY_NATURE = {"Refuge": "refuge", "Abri de montagne": "shelter"}
ACTIVE_STATE = "En service"
_SLUG_RE = re.compile(r"[^a-z0-9]+")


def clean_text(value: Any) -> Optional[str]:
    """Return a stripped non-empty string, or ``None`` when absent or blank."""
    if not isinstance(value, str):
        return None
    stripped = " ".join(value.split())
    return stripped or None


def make_shelter_id(cleabs: str, name: Optional[str]) -> str:
    """Build a deterministic identifier from the IGN ``cleabs`` key and optional name."""
    digest = hashlib.sha1(cleabs.encode("utf-8")).hexdigest()
    if not name:
        return f"fr-shelter-unnamed-{digest[:8]}"
    folded = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    slug = _SLUG_RE.sub("-", folded).strip("-")[:40].strip("-")
    if not slug:
        return f"fr-shelter-unnamed-{digest[:8]}"
    return f"fr-shelter-{slug}-{digest[:6]}"


def representative_lon_lat(geometry: Optional[dict[str, Any]]) -> Optional[tuple[float, float]]:
    """Return ``(lon, lat)`` rounded to 5 decimals from a GeoJSON geometry, or ``None`` if invalid."""
    if not geometry:
        return None
    try:
        geom = shape(geometry)
        if geom.is_empty:
            return None
        pt = geom.representative_point()
    except Exception:
        return None
    lon, lat = float(pt.x), float(pt.y)
    if not (math.isfinite(lon) and math.isfinite(lat)):
        return None
    if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
        return None
    return round(lon, 5), round(lat, 5)


def parse_wfs_features(features: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Convert raw IGN BD TOPO WFS features into sorted, deduplicated shelter records and skip stats."""
    seen: set[str] = set()
    records: list[dict[str, Any]] = []
    skipped: Counter[str] = Counter()

    for feature in features:
        props = feature.get("properties") or {}
        nature = clean_text(props.get("nature"))
        kind = KIND_BY_NATURE.get(nature or "")
        if kind is None:
            skipped["unknown_nature"] += 1
            continue

        state = clean_text(props.get("etat_de_l_objet"))
        if state is not None and state != ACTIVE_STATE:
            skipped[f"state:{state}"] += 1
            continue

        cleabs = clean_text(props.get("cleabs"))
        if cleabs is None:
            skipped["missing_cleabs"] += 1
            continue
        if cleabs in seen:
            skipped["duplicate_cleabs"] += 1
            continue

        coords = representative_lon_lat(feature.get("geometry"))
        if coords is None:
            skipped["invalid_geometry"] += 1
            continue

        seen.add(cleabs)
        lon, lat = coords
        name = clean_text(props.get("toponyme"))
        records.append(
            {
                "id": make_shelter_id(cleabs, name),
                "cleabs": cleabs,
                "name": name,
                "kind": kind,
                "detail": clean_text(props.get("nature_detaillee")),
                "lat": lat,
                "lon": lon,
                "elevation_m": None,
                "commune": clean_text(props.get("commune")),
                "insee": clean_text(props.get("insee_commune")),
                "country": "FR",
            }
        )

    records.sort(key=lambda row: (row["id"], row["cleabs"]))
    return records, dict(sorted(skipped.items()))


def _get_json_cached(
    client: httpx.Client,
    url: str,
    params: dict[str, str],
    cache_path: Path,
    offline: bool,
    *,
    pause_s: float = 0.0,
) -> dict[str, Any]:
    """Read JSON from ``cache_path``, fetching once with HTTP GET if missing and not offline."""
    fetched = False
    if not cache_path.exists():
        if offline:
            raise FileNotFoundError(f"--offline: missing cached file {cache_path.name}")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        resp = client.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=60.0)
        resp.raise_for_status()
        payload = resp.json()
        cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        fetched = True
    else:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    if fetched and pause_s > 0.0:
        time.sleep(pause_s)
    return payload


def wfs_fetch_all(cache: Path, offline: bool, client: Optional[httpx.Client] = None) -> dict[str, Any]:
    """Fetch every IGN BD TOPO refuge/shelter feature via paginated WFS 2.0.0 GeoJSON."""
    features: list[dict[str, Any]] = []
    stamps: list[str] = []
    page_index = 0
    matched: Optional[int] = None

    def _run(http: httpx.Client) -> dict[str, Any]:
        nonlocal page_index, matched
        while True:
            cache_path = cache / f"ign-shelters-wfs-{page_index:03d}.json"
            params = {
                "SERVICE": "WFS",
                "VERSION": "2.0.0",
                "REQUEST": "GetFeature",
                "TYPENAMES": WFS_LAYER,
                "OUTPUTFORMAT": "application/json",
                "CQL_FILTER": WFS_CQL,
                "COUNT": str(WFS_PAGE),
                "STARTINDEX": str(len(features)),
                "SORTBY": "cleabs",
            }
            page = _get_json_cached(http, WFS_URL, params, cache_path, offline, pause_s=0.1)
            page_features = page.get("features") or []
            if matched is None:
                matched = int(page["numberMatched"])
            if "timeStamp" in page and isinstance(page["timeStamp"], str):
                stamps.append(page["timeStamp"])
            features.extend(page_features)
            page_index += 1
            if not page_features or len(features) >= matched:
                break
        if matched is None or len(features) != matched:
            raise ValueError(f"IGN WFS shelters: read {len(features)} features of {matched}")
        if not stamps:
            raise ValueError("IGN WFS shelters: missing timeStamp in response")
        return {"features": features, "timeStamp": min(stamps)}

    if client is not None:
        return _run(client)
    with httpx.Client() as http:
        return _run(http)


def _utc_iso_from_mtime(path: Path) -> str:
    ts = path.stat().st_mtime
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rge_alti_fetch(
    points: list[tuple[float, float]],
    cache: Path,
    offline: bool,
    client: Optional[httpx.Client] = None,
) -> tuple[list[Optional[int]], str]:
    """Fetch RGE ALTI ground elevations (metres, rounded int or ``None``) for ``(lon, lat)`` points."""
    if not points:
        raise ValueError("rge_alti_fetch requires at least one point")
    elevations: list[Optional[int]] = []
    batch_timestamps: list[str] = []

    def _run(http: httpx.Client) -> tuple[list[Optional[int]], str]:
        for start in range(0, len(points), ALTI_BATCH):
            batch = points[start : start + ALTI_BATCH]
            params = {
                "lon": "|".join(f"{lon:.5f}" for lon, _ in batch),
                "lat": "|".join(f"{lat:.5f}" for _, lat in batch),
                "resource": ALTI_RESOURCE,
                "zonly": "true",
            }
            key = hashlib.sha256(json.dumps(params, sort_keys=True).encode("utf-8")).hexdigest()[:16]
            cache_path = cache / f"ign-alti-{key}.json"
            answer = _get_json_cached(http, ALTI_URL, params, cache_path, offline, pause_s=ALTI_PAUSE_S)
            raw_elevations = answer.get("elevations")
            if not isinstance(raw_elevations, list) or len(raw_elevations) != len(batch):
                raise ValueError(f"{cache_path.name}: expected {len(batch)} heights, got {type(raw_elevations).__name__}")
            batch_timestamps.append(_utc_iso_from_mtime(cache_path))
            for z in raw_elevations:
                if z is None:
                    elevations.append(None)
                else:
                    zf = float(z)
                    if not math.isfinite(zf) or zf <= NO_HEIGHT:
                        elevations.append(None)
                    else:
                        elevations.append(int(round(zf)))
        return elevations, min(batch_timestamps)

    if client is not None:
        return _run(client)
    with httpx.Client() as http:
        return _run(http)


def build_catalogue(
    cache: Path,
    offline: bool,
    client: Optional[httpx.Client] = None,
) -> tuple[dict[str, Any], dict[str, int]]:
    """Fetch (or load from cache) WFS locations and RGE ALTI elevations and return ``(payload, skipped)``."""
    wfs_data = wfs_fetch_all(cache, offline, client=client)
    records, skipped = parse_wfs_features(wfs_data["features"])
    if not records:
        raise ValueError("No active refuges or mountain shelters found in IGN WFS response")

    points = [(row["lon"], row["lat"]) for row in records]
    elevations, alti_read_utc = rge_alti_fetch(points, cache, offline, client=client)
    for row, elev in zip(records, elevations, strict=True):
        row["elevation_m"] = elev

    counts = {
        "refuge": sum(1 for row in records if row["kind"] == "refuge"),
        "shelter": sum(1 for row in records if row["kind"] == "shelter"),
        "named": sum(1 for row in records if row["name"] is not None),
        "with_elevation": sum(1 for row in records if row["elevation_m"] is not None),
    }
    payload = {
        "ign_bdtopo_read_utc": wfs_data["timeStamp"],
        "ign_rge_alti_read_utc": alti_read_utc,
        "licence": LICENCE,
        "count": len(records),
        "counts": counts,
        "shelters": records,
    }
    return payload, skipped


def write_gzip_json(path: Path, data: dict[str, Any]) -> None:
    """Write deterministic gzip-compressed compact JSON (no filename or mtime in header)."""
    encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        open(path, "wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as handle,
    ):
        handle.write(encoded)


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--cache-dir", type=Path, required=True, help="directory where raw IGN responses are cached")
    parser.add_argument("--offline", action="store_true", help="read cached responses only; never touch the network")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="destination .json.gz file")
    args = parser.parse_args(argv)

    try:
        payload, skipped = build_catalogue(args.cache_dir, args.offline)
    except FileNotFoundError as exc:
        parser.error(str(exc))

    write_gzip_json(args.output, payload)
    size_kib = args.output.stat().st_size / 1024.0
    print(f"wrote {args.output}: {size_kib:.1f} KiB gzipped")
    print(f"count: {payload['count']} {payload['counts']}")
    if skipped:
        print(f"skipped: {skipped}")
    print(f"ign_bdtopo_read_utc: {payload['ign_bdtopo_read_utc']}")
    print(f"ign_rge_alti_read_utc: {payload['ign_rge_alti_read_utc']}")


if __name__ == "__main__":
    main()
