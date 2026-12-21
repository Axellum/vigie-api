"""Precomputed downhill ski piste catalogues for pilot French ski areas (``GET /v1/ski/pistes``).

Reads bundled static files under ``app/data/ski-pistes/`` (built offline by ``tools/build_ski_pistes.py``
from Geofabrik ``.osm.pbf`` and IGN ``RGE ALTI HIGHRES`` float32 BIL tiles). Zero network calls at run time.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from app.attribution import credit_text
from app.etag import etag_of
from app.services import beaches

DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "ski-pistes"
INDEX_FILE = DATA_DIR / "index.json"
CACHE_CONTROL = "public, max-age=86400, stale-while-revalidate=604800"
LICENCE = "ODbL-1.0 (OpenStreetMap), Licence Ouverte 2.0 (IGN, RGE ALTI)"
DERIVED = [
    "relation tag fallback (name, ref, difficulty)",
    "downhill orientation (was_flipped)",
    "top_m, mid_m, bot_m, drop_m, length_3d_m, avg_slope_deg, max_slope_deg",
    "terrain_aspect_deg, exposure_cardinal, exposure_class, svf",
    "sx_8sectors (Winstral Sx 100-1000 m), horizon_b64 (180 uint8 bytes/point)",
    "lift_match and estimated ascent duration when aerialway:duration is missing",
]
NOTE = (
    "Static downhill piste geometry and IGN RGE ALTI relief metadata for pilot French ski areas. "
    "Never states whether a piste or lift is open, closed, groomed or safe (`open_status` is always null), "
    "and never replaces Météo-France's avalanche bulletin (BRA)."
)


def _credit() -> str:
    return credit_text("osm_ski_pistes", "ign_rge_alti")


@lru_cache(maxsize=1)
def _index_raw() -> dict[str, Any]:
    return json.loads(INDEX_FILE.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _pilot_ids() -> frozenset[str]:
    return frozenset(row["id"] for row in _index_raw().get("areas", ()))


@lru_cache(maxsize=1)
def index_answer() -> tuple[bytes, str]:
    """Pre-serialized ``(body, etag)`` for ``GET /v1/ski/pistes``."""
    raw = _index_raw()
    payload = {
        "status": "ok",
        **raw,
        "derived": DERIVED,
        "licence": LICENCE,
        "attribution": _credit(),
        "note": NOTE,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return body, etag_of(body)


@lru_cache(maxsize=32)
def area_answer(area_id: str) -> Optional[tuple[bytes, str]]:
    """Pre-serialized ``(body, etag)`` for ``GET /v1/ski/pistes/{area_id}``, or ``None`` if unknown."""
    if area_id in _pilot_ids():
        path = DATA_DIR / f"{area_id}.json.gz"
        if not path.is_file():
            return None
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            data = json.load(handle)
        payload = {
            "status": "available",
            **data,
            "derived": DERIVED,
            "licence": LICENCE,
            "attribution": _credit(),
            "note": NOTE,
        }
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        return body, etag_of(body)

    # Check if the ID belongs to a known ski area outside the pilot subset (strictly no path traversal).
    entry = next((e for e in beaches.area_entries() if e.area.id == area_id), None)
    if entry is None:
        return None
    area = entry.area
    payload = {
        "status": "outside_coverage",
        "area_id": area.id,
        "name": area.name,
        "country": area.country,
        "lat": area.lat,
        "lon": area.lon,
        "bbox": area.bbox,
        "foot_m": area.foot_m,
        "top_m": area.top_m,
        "dem_source": None,
        "osm_data_utc": None,
        "ign_read_utc": None,
        "piste_count": 0,
        "lift_count": 0,
        "pistes_named": 0,
        "pistes_with_lift_match": 0,
        "flipped_to_downhill": 0,
        "exposure_counts": {},
        "pistes": [],
        "lifts": [],
        "derived": DERIVED,
        "licence": LICENCE,
        "attribution": _credit(),
        "note": "This ski area is outside the current pilot downhill piste catalogue; no piste data is fabricated.",
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return body, etag_of(body)
