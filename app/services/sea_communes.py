"""The communes of the French coast: their bathing sites and their ports in one answer (``GET /v1/sea/communes``, ADR 0130).

The places are those of ``app/services/sea_places.py``. The commune of a bathing site is in the reference its source gives; its name,
its department and the commune of each port are ``app/data/sea-communes.json`` (``tools/build_sea_communes.py``). Nothing is asked
of a source at run time.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from app.attribution import credit_text
from app.models.sea_communes import Commune, CommuneAnswer, CommuneBathing, CommuneList, NearBeach
from app.models.sea_places import Place
from app.services import beaches, sea_places
from app.services.geodesy import haversine_km

COMMUNES_FILE = Path(__file__).resolve().parents[1] / "data" / "sea-communes.json"
BEACH_KM = 0.3
"""A bathing site is matched with the nearest beach of ``GET /v1/beaches`` within this distance: a choice of Vigie."""
LICENCE = f"{sea_places.LICENCE}, Licence Ouverte 2.0 (communes)"
NOTE = (
    f"{sea_places.NOTE} Only the communes with a monitored bathing site of the coast are listed. A port in the water is given the "
    "commune of the land beside it, within 500 m, and none when there are two."
)
DERIVED = [*sea_places.DERIVED, "lat", "lon", "bathing", "ports", "beach", "commune of a port in the water"]
COMMUNE_ID = re.compile(r"^(?:[a-z0-9-]*-)?(\d{5}|2[ab]\d{3})$")


class UnknownCommune(KeyError):
    """No commune of the coast with a bathing site has this id."""


@dataclass(frozen=True)
class _Entry:
    commune: Commune
    bathing: tuple[CommuneBathing, ...]
    ports: tuple[Place, ...]


def slug(text: str) -> str:
    """``Schœlcher`` -> ``schoelcher``, ``L'Île-d'Yeu`` -> ``l-ile-d-yeu``."""
    plain = unicodedata.normalize("NFKD", text.lower().replace("œ", "oe").replace("æ", "ae"))
    return re.sub(r"[^a-z0-9]+", "-", plain.encode("ascii", "ignore").decode("ascii")).strip("-")


@lru_cache(maxsize=1)
def commune_file() -> dict[str, Any]:
    return json.loads(COMMUNES_FILE.read_text(encoding="utf-8"))


def _beach_beside(place: Place, around: dict[tuple[int, int], list[Any]]) -> Optional[NearBeach]:
    """The nearest beach within ``BEACH_KM`` of a bathing site, read in the squares of 0.01 degree around it."""
    best: Optional[NearBeach] = None
    row, column = round(place.lat * 100), round(place.lon * 100)
    for r in (row - 1, row, row + 1):
        for c in (column - 1, column, column + 1):
            for beach in around.get((r, c), ()):
                km = haversine_km(place.lat, place.lon, beach.lat, beach.lon)
                if km <= BEACH_KM and (best is None or km < best.distance_km):
                    best = NearBeach(
                        id=beach.id, name=beach.name, lat=beach.lat, lon=beach.lon, water=beach.water,
                        exposure=beach.exposure, distance_km=km,
                    )
    return best.model_copy(update={"distance_km": round(best.distance_km, 2)}) if best else None


@lru_cache(maxsize=1)
def _entries() -> dict[str, _Entry]:
    file = commune_file()
    bathing: dict[str, list[Place]] = defaultdict(list)
    ports: dict[str, list[Place]] = defaultdict(list)
    for entry in sea_places.entries():
        place = entry.place
        if place.type == "bathing":
            bathing[place.ref.split("/", 1)[0]].append(place)
        elif place.type == "port" and (code := file["ports"].get(place.id)):
            ports[code].append(place)
    squares: dict[tuple[int, int], list[Any]] = defaultdict(list)
    for beach in (e.beach for e in beaches.beach_entries() if e.beach.country == beaches.FRANCE):
        squares[(round(beach.lat * 100), round(beach.lon * 100))].append(beach)

    def by_name(places: list[Place]) -> list[Place]:
        return sorted(places, key=lambda p: (sea_places.fold(p.name or p.near or ""), p.id))

    out: dict[str, _Entry] = {}
    for code, about in file["communes"].items():
        sites = by_name(bathing.get(code, []))
        if not sites:
            continue
        lats, lons = [p.lat for p in sites], [p.lon for p in sites]
        mine = by_name(ports.get(code, []))
        out[code] = _Entry(
            Commune(
                id=f"{slug(about['name'])}-{code.lower()}",
                code=code,
                lat=round((min(lats) + max(lats)) / 2, 4),
                lon=round((min(lons) + max(lons)) / 2, 4),
                bathing=len(sites),
                ports=len(mine),
                **about,
            ),
            tuple(CommuneBathing(place=p, beach=_beach_beside(p, squares)) for p in sites),
            tuple(mine),
        )
    return out


def _credit(places: list[Place]) -> str:
    sources = {sea_places.SOURCE_CREDITS[p.source] for p in places if p.source in sea_places.SOURCE_CREDITS}
    return credit_text("osm_places", *sorted(sources), "geo_communes")


def search(min_bathing: int = 1) -> CommuneList:
    """The communes with at least that many bathing sites, by name."""
    found = [e.commune for e in _entries().values() if e.commune.bathing >= min_bathing]
    found.sort(key=lambda c: (sea_places.fold(c.name), c.code))
    return CommuneList(
        count=len(found),
        communes=found,
        note=NOTE,
        derived=DERIVED,
        licence=LICENCE,
        attribution=credit_text("osm_places", "qsb_bathing", "sandre_ports", "geo_communes"),
    )


def find(commune_id: str) -> CommuneAnswer:
    """A commune by its id. The INSEE code at its end decides: an id with an older spelling of the name still finds it."""
    match = COMMUNE_ID.match(commune_id.lower())
    entry = _entries().get(match.group(1).upper()) if match else None
    if entry is None:
        raise UnknownCommune(commune_id)
    places = [b.place for b in entry.bathing] + list(entry.ports)
    credits = [_credit(places)]
    if any(b.beach for b in entry.bathing):
        credits.append(credit_text("ign_bdtopo", "osm_beaches_ski"))
    elif any(b.place.exposure for b in entry.bathing):
        credits.append(credit_text("ign_bdtopo"))  # its coastline
    return CommuneAnswer(
        commune=entry.commune,
        bathing=list(entry.bathing),
        ports=list(entry.ports),
        built_utc=sea_places.place_file()["osm_data_utc"],
        note=NOTE,
        derived=DERIVED,
        licence=LICENCE,
        attribution=" | ".join(credits),
    )
