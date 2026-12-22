"""Offline French mountain refuges and shelters catalogue (``GET /v1/hiking/shelters``).

Reads ``app/data/fr-mountain-shelters.json.gz`` once (built offline by ``tools/build_fr_shelters.py`` from IGN BD TOPO
``zone_d_activite_ou_d_interet`` and IGN RGE ALTI, Licence Ouverte 2.0). Zero network calls at run time.
"""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

from app.attribution import credit_text
from app.etag import etag_of
from app.models.hiking_shelters import MountainShelter, MountainShelterList, ShelterKind
from app.services.geodesy import haversine_km
from app.services.sea_places import fold

DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "fr-mountain-shelters.json.gz"
SHELTERS_LICENCE = "Licence Ouverte 2.0 (IGN, BD TOPO and RGE ALTI)"
SHELTERS_DERIVED = ["id", "representative_point", "distance_km", "country"]
SHELTER_MAP_FIELDS = ("id", "name", "kind", "detail", "lat", "lon", "elevation_m", "country")
SHELTERS_NOTE = (
    "Static catalogue of mountain refuges and shelters in France from IGN BD TOPO (zone_d_activite_ou_d_interet) with IGN "
    "RGE ALTI ground elevations. Distances are straight-line (not routed). Whether a refuge or shelter is open, guarded today, "
    "accessible, or has available capacity is not verified. Not for safety."
)


@dataclass(frozen=True)
class _ShelterEntry:
    shelter: MountainShelter
    folded_name: str
    folded_commune: str


@dataclass(frozen=True)
class _ShelterCatalog:
    entries: tuple[_ShelterEntry, ...]
    ign_bdtopo_read_utc: str
    ign_rge_alti_read_utc: str


def _credit() -> str:
    return credit_text("ign_bdtopo_shelters")


@lru_cache(maxsize=1)
def _load_catalog() -> _ShelterCatalog:
    with gzip.open(DATA_FILE, "rt", encoding="utf-8") as handle:
        raw = json.load(handle)
    entries: list[_ShelterEntry] = []
    for row in raw["shelters"]:
        shelter = MountainShelter(
            id=row["id"],
            name=row.get("name"),
            kind=row["kind"],
            detail=row.get("detail"),
            lat=row["lat"],
            lon=row["lon"],
            elevation_m=row.get("elevation_m"),
            commune=row.get("commune"),
            country=row.get("country", "FR"),
            distance_km=None,
        )
        entries.append(
            _ShelterEntry(
                shelter=shelter,
                folded_name=fold(shelter.name) if shelter.name else "",
                folded_commune=fold(shelter.commune) if shelter.commune else "",
            )
        )
    return _ShelterCatalog(
        entries=tuple(entries),
        ign_bdtopo_read_utc=raw["ign_bdtopo_read_utc"],
        ign_rge_alti_read_utc=raw["ign_rge_alti_read_utc"],
    )


def search_shelters(
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius_km: float = 25.0,
    kind: Optional[ShelterKind] = None,
    q: Optional[str] = None,
    limit: int = 50,
) -> MountainShelterList:
    """Search the bundled IGN mountain refuges and shelters catalogue (zero network calls)."""
    catalog = _load_catalog()
    needle = fold(q) if q else ""

    if lat is not None and lon is not None:
        matched: list[MountainShelter] = []
        for entry in catalog.entries:
            s = entry.shelter
            if kind is not None and s.kind != kind:
                continue
            if needle and needle not in entry.folded_name and needle not in entry.folded_commune:
                continue
            dist = round(haversine_km(lat, lon, s.lat, s.lon), 2)
            if dist <= radius_km:
                matched.append(s.model_copy(update={"distance_km": dist}))
        matched.sort(key=lambda item: (item.distance_km if item.distance_km is not None else 0.0, item.id))
        result = matched[:limit]
    else:
        filtered: list[_ShelterEntry] = []
        for entry in catalog.entries:
            s = entry.shelter
            if kind is not None and s.kind != kind:
                continue
            if needle and needle not in entry.folded_name and needle not in entry.folded_commune:
                continue
            filtered.append(entry)
        filtered.sort(key=lambda entry: (entry.shelter.name is None, entry.folded_name, entry.shelter.id))
        result = [entry.shelter for entry in filtered[:limit]]

    return MountainShelterList(
        count=len(result),
        ign_bdtopo_read_utc=catalog.ign_bdtopo_read_utc,
        ign_rge_alti_read_utc=catalog.ign_rge_alti_read_utc,
        shelters=result,
        derived=list(SHELTERS_DERIVED),
        licence=SHELTERS_LICENCE,
        attribution=_credit(),
        note=SHELTERS_NOTE,
    )


@lru_cache(maxsize=1)
def shelter_map_answer() -> tuple[bytes, str]:
    """Pre-serialized ``(body, etag)`` for ``GET /v1/hiking/shelters/map``."""
    catalog = _load_catalog()
    rows = [
        [getattr(entry.shelter, field) for field in SHELTER_MAP_FIELDS]
        for entry in catalog.entries
    ]
    payload = {
        "status": "ok",
        "fields": list(SHELTER_MAP_FIELDS),
        "count": len(rows),
        "ign_bdtopo_read_utc": catalog.ign_bdtopo_read_utc,
        "ign_rge_alti_read_utc": catalog.ign_rge_alti_read_utc,
        "shelters": rows,
        "derived": list(SHELTERS_DERIVED),
        "licence": SHELTERS_LICENCE,
        "attribution": _credit(),
        "note": SHELTERS_NOTE,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return body, etag_of(body)
