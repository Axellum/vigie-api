"""The pollen index of the commune of a position (``GET /v1/pollen-index``, Atmo France / AASQA, ADR 0058).

Atmo France publishes the index per commune of metropolitan France and Corsica. The commune of a position is found offline: the department that holds
the point (the bundled NUTS3 shapes, as for the forest fire danger), then the nearest commune centre of that department (the centres of the bundled
CatNat table, ``gaspar-catnat.json.gz``) that Atmo gives an index for. It is the nearest centre, not the commune whose border holds the point: near a
border it can be the neighbour, whose index is the same or close (the index is modelled at the scale of a few kilometres). The distance is given.

The days are those of the file from today, the day of Paris; the index of a past day is not kept by Atmo.
"""

from __future__ import annotations

import calendar
import math
from datetime import UTC, datetime, timedelta
from typing import Optional

from app import clock
from app.attribution import credit_text
from app.collectors.atmo_pollen import AtmoPollenCollector, PollenCommune, PollenDay
from app.models.pollen_index import (
    POLLEN_LEVEL_LABELS,
    PollenCommuneRef,
    PollenIndexDay,
    PollenIndexResponse,
    PollenTaxonLevel,
)
from app.services.catnat import default_catnat_index
from app.services.forest_fire import department_of
from app.services.geodesy import haversine_km
from app.services.geoindex import GeometryIndex

CREDIT = ("atmo_pollen",)
NOTE = (
    "The pollen index of the regional air quality associations (AASQA), gathered by Atmo France, for the commune whose centre is nearest the "
    "position: six levels (1 very low to 6 extremely high) per taxon and their maximum, for today, tomorrow and, when the association gives it, "
    "the day after. A modelled index for the day, not a count, and not a medical advice."
)


def _last_sunday(year: int, month: int) -> int:
    last = calendar.monthrange(year, month)[1]
    return last - (calendar.weekday(year, month, last) + 1) % 7


def paris_day(epoch_s: float) -> str:
    """The day of Paris (YYYY-MM-DD) at an instant: UTC+2 from the last Sunday of March to the last Sunday of October at 01:00 UTC, else UTC+1."""
    utc = datetime.fromtimestamp(epoch_s, tz=UTC)
    summer_from = datetime(utc.year, 3, _last_sunday(utc.year, 3), 1, tzinfo=UTC)
    summer_to = datetime(utc.year, 10, _last_sunday(utc.year, 10), 1, tzinfo=UTC)
    offset = 2 if summer_from <= utc < summer_to else 1
    return (utc + timedelta(hours=offset)).strftime("%Y-%m-%d")


def nearest_commune(
    lat: float, lon: float, department: str, communes: dict[str, PollenCommune]
) -> Optional[tuple[PollenCommune, float]]:
    """The commune of ``department`` whose centre is nearest the position, among those the pollen file has; with its distance in km."""
    cos_lat = math.cos(math.radians(lat))
    entries = [e for e in default_catnat_index().by_territory.get("FR", ()) if e.dept == department and e.code in communes]
    if not entries:
        return None
    best = min(entries, key=lambda e: (e.lat - lat) ** 2 + ((e.lon - lon) * cos_lat) ** 2)
    return communes[best.code], haversine_km(lat, lon, best.lat, best.lon)


def _day(day: PollenDay) -> PollenIndexDay:
    return PollenIndexDay(
        date=day.date,
        level=day.level,
        label=POLLEN_LEVEL_LABELS[day.level],
        alert=day.alert,
        updated=day.updated,
        taxa={key: PollenTaxonLevel(level=taxon.level, grains_m3=taxon.grains_m3) for key, taxon in day.taxa.items()},
    )


async def query_pollen_index(
    collector: Optional[AtmoPollenCollector], *, lat: float, lon: float, geometries: Optional[GeometryIndex] = None
) -> PollenIndexResponse:
    """The pollen index of the commune of a position, or why there is none."""
    base = {"lat": lat, "lon": lon, "attribution": credit_text(*CREDIT)}
    department = department_of(lat, lon, geometries)
    if department is None:
        return PollenIndexResponse(
            status="outside_coverage",
            note="Atmo France gives the pollen index of the communes of metropolitan France and Corsica: nothing is estimated elsewhere.",
            **base,
        )
    try:
        if collector is None:
            raise RuntimeError("no pollen collector")
        fetched = await collector.fetch_communes()
    except Exception:
        return PollenIndexResponse(status="unavailable", note="The pollen index of Atmo France cannot be read right now; try again later.", **base)
    if fetched.stale:  # Atmo could not be read: its last answer, up to 48 hours old (ADR 0099), says so
        base.update(stale=True, fetched_age_s=collector.cached_age_s("france"))
    found = nearest_commune(lat, lon, department, fetched.value)
    if found is None:
        return PollenIndexResponse(status="unavailable", note="Atmo France gave no pollen index for the communes of this department.", **base)
    commune, distance = found
    today = paris_day(clock.wall())
    days = [_day(day) for day in commune.days if day.date >= today][:3]
    return PollenIndexResponse(
        status="available" if days else "unavailable",
        commune=PollenCommuneRef(code=commune.code, name=commune.name, distance_km=round(distance, 1)),
        issuer=commune.issuer,
        days=days,
        derived=["commune", "days.label"],
        note=NOTE if days else "Atmo France gave no pollen index for this commune from today.",
        **base,
    )
