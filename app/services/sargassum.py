"""The gases of the stranded sargassum near a position in Martinique (``GET /v1/sargassum/gases``, Madininair, ADR 0060).

Madininair publishes once a day, for each site of its sargassum network, the mean H2S and NH3 of the last 24 hours and their level. A position
is in Martinique when the centre of a Martinique commune (the bundled CatNat table, ``gaspar-catnat.json.gz``) lies within 20 km of it: the
island is about 30 km across, so every point of it and of its shore passes, and Saint Lucia and Dominica (more than 35 km off) do not. The API
gives the commune of each site, not its position: the sites are sorted by the distance to the centre of their commune, which is given.

Guadeloupe, Saint-Martin, Saint-Barthélemy and French Guiana have no open feed of the kind (Gwad'Air publishes its sargassum readings on its
website only): they are ``outside_coverage``.
"""

from __future__ import annotations

import math
from typing import Optional

from app.attribution import credit_text
from app.collectors.madininair_sargassum import GasReading, MadininairSargassumCollector, SargassumSite
from app.models.sargassum import (
    SARGASSUM_LEVEL_LABELS,
    SargassumCommune,
    SargassumGas,
    SargassumGasesResponse,
    SargassumSiteReading,
)
from app.services.catnat import default_catnat_index
from app.services.geodesy import haversine_km

CREDIT = ("madininair_sargassum",)
MARTINIQUE = "MQ"
COVERAGE_KM = 20.0
NOTE = (
    "Madininair's daily bulletin of the gases given off by the sargassum stranded on the shore of Martinique: the mean H2S and NH3 of the 24 "
    "hours before noon at each site of its network, with its level from very low to very high. A measure at the site, not a forecast of "
    "strandings, and not a health advice: the advice is the authorities'."
)


def nearest_commune_km(lat: float, lon: float) -> Optional[float]:
    """The distance from the position to the nearest centre of a Martinique commune, in km; ``None`` when the table has none."""
    entries = default_catnat_index().by_territory.get(MARTINIQUE, ())
    if not entries:
        return None
    cos_lat = math.cos(math.radians(lat))
    best = min(entries, key=lambda e: (e.lat - lat) ** 2 + ((e.lon - lon) * cos_lat) ** 2)
    return haversine_km(lat, lon, best.lat, best.lon)


def _gas(reading: Optional[GasReading]) -> Optional[SargassumGas]:
    if reading is None:
        return None
    return SargassumGas(
        ppm=reading.ppm,
        shown=reading.shown,
        level=reading.level,
        label=SARGASSUM_LEVEL_LABELS.get(reading.level) if reading.level is not None else None,
        intensity=reading.intensity,
        uptime_pct=reading.uptime_pct,
    )


def _site(site: SargassumSite, lat: float, lon: float) -> SargassumSiteReading:
    entry = default_catnat_index().by_code.get(site.commune_code) if site.commune_code else None
    distance = round(haversine_km(lat, lon, entry.lat, entry.lon), 1) if entry is not None else None
    return SargassumSiteReading(
        id=site.site_id,
        name=site.name,
        network=site.network,
        commune=SargassumCommune(code=site.commune_code, name=site.commune_name, distance_km=distance),
        h2s=_gas(site.gases.get("H2S")),
        nh3=_gas(site.gases.get("NH3")),
    )


async def query_sargassum_gases(collector: Optional[MadininairSargassumCollector], *, lat: float, lon: float) -> SargassumGasesResponse:
    """The newest bulletin of the sargassum gases of Martinique, the sites nearest the position first; or why there is none."""
    base = {"lat": lat, "lon": lon, "attribution": credit_text(*CREDIT)}
    distance = nearest_commune_km(lat, lon)
    if distance is None or distance > COVERAGE_KM:
        return SargassumGasesResponse(
            status="outside_coverage",
            note="Only Martinique has an open feed of the gases of the stranded sargassum (Madininair): nothing is estimated elsewhere.",
            **base,
        )
    try:
        if collector is None:
            raise RuntimeError("no sargassum collector")
        fetched = await collector.fetch_bulletin()
    except Exception:
        return SargassumGasesResponse(status="unavailable", note="Madininair's sargassum bulletin cannot be read right now; try again later.", **base)
    if fetched.stale:  # Madininair could not be read: its last answer, up to 48 hours old (ADR 0099), says so
        base.update(stale=True, fetched_age_s=collector.cached_age_s("martinique"))
    bulletin = fetched.value
    if bulletin is None:
        return SargassumGasesResponse(status="unavailable", note="Madininair published no sargassum bulletin today or yesterday.", **base)
    sites = sorted(
        (_site(site, lat, lon) for site in bulletin.sites),
        key=lambda s: (s.commune.distance_km is None, s.commune.distance_km or 0.0, s.id),
    )
    levels = [s.h2s.level for s in sites if s.h2s is not None and s.h2s.level is not None]
    highest = max(levels) if levels else None
    return SargassumGasesResponse(
        status="available",
        date=bulletin.date,
        highest_level=highest,
        highest_label=SARGASSUM_LEVEL_LABELS.get(highest) if highest is not None else None,
        sites=sites,
        derived=["sites.commune.distance_km", "sites.h2s.label", "sites.nh3.label", "highest_level", "highest_label"],
        note=NOTE,
        **base,
    )
