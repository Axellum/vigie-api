"""The known risks of a place in France (``GET /v1/risks/place``, ADR 0057): Géorisques' report, read by ``GeorisquesCollector``.

A place outside the French territories Géorisques covers (metropolitan France and the five overseas departments) is answered
``outside_coverage`` without a request, with the same offline index of countries as the CatNat history. These are references of the
place, not warnings: the answer says so in its note.
"""

from __future__ import annotations

from typing import Optional

from app.attribution import credit_text
from app.collectors.base import CollectorUnavailableError
from app.collectors.georisques import (
    POSITION_DECIMALS,
    SITES_RADIUS_M,
    GeorisquesCollector,
    PlaceRisks,
    ReportRisk,
    Status,
    site_distance_km,
)
from app.kept_position import kept_degree
from app.models.place_risks import (
    ClayExposure,
    IndustrialSites,
    NearbySite,
    PlaceRisk,
    PlaceRisksPrecision,
    PlaceRisksResponse,
    RiskCommune,
    RiskStatement,
    SeismicZone,
)
from app.services.catnat import COVERED_TERRITORIES
from app.services.geoindex import default_countries

CREDIT = ("georisques",)
NOTE = (
    "What the State knows of the place (Géorisques): the risks of the commune and, where a map gives it, of the position. These are not "
    "warnings; the warnings in force are in /v1/vigilances."
)


def covered(lat: float, lon: float) -> bool:
    """Metropolitan France and the overseas departments (GP, MQ, GF, RE, YT), from the offline index of countries."""
    return any(code in COVERED_TERRITORIES for code in default_countries().countries_for_point(lat, lon))


def _statement(status: Status) -> RiskStatement:
    return RiskStatement(status=status.status, level=status.level, text=status.text)  # type: ignore[arg-type]


def _risk(risk: ReportRisk) -> PlaceRisk:
    return PlaceRisk(id=risk.key, label=risk.label, present=risk.present, at_place=_statement(risk.at_place), in_commune=_statement(risk.in_commune))


def _sites(place: PlaceRisks, lat: float, lon: float) -> Optional[IndustrialSites]:
    if place.sites_total is None:
        return None
    seveso = [site for site in place.sites if site.seveso]
    nearest = min(seveso, key=lambda site: site_distance_km(site, lat, lon), default=None)
    return IndustrialSites(
        radius_km=SITES_RADIUS_M / 1000,
        total=place.sites_total,
        seveso_high=sum(1 for site in seveso if site.seveso == "high"),
        seveso_low=sum(1 for site in seveso if site.seveso == "low"),
        nearest_seveso=NearbySite(name=nearest.name, distance_km=round(site_distance_km(nearest, lat, lon), 1), seveso=nearest.seveso)  # type: ignore[arg-type]
        if nearest is not None
        else None,
    )


def build_response(place: PlaceRisks, lat: float, lon: float, stale: bool = False, precision: PlaceRisksPrecision = "km") -> PlaceRisksResponse:
    if place.outside:
        return PlaceRisksResponse(
            status="outside_coverage",
            lat=lat,
            lon=lon,
            precision=precision,
            note="Géorisques has no report for this position (outside France, or at sea).",
            attribution=credit_text(*CREDIT),
        )
    sites = _sites(place, lat, lon)
    return PlaceRisksResponse(
        status="available",
        lat=lat,
        lon=lon,
        precision=precision,
        commune=RiskCommune(name=place.commune_name, insee=place.commune_insee),
        natural=[_risk(r) for r in place.natural],
        technological=[_risk(r) for r in place.technological],
        seismic_zone=SeismicZone(zone=place.seismic_zone, text=place.seismic_text) if place.seismic_zone is not None else None,
        radon_class=place.radon_class,
        clay=ClayExposure(code=place.clay_code, text=place.clay_text) if place.clay_code is not None else None,
        industrial_sites=sites,
        report_url=place.report_url,
        derived=["industrial_sites.seveso_high", "industrial_sites.seveso_low", "industrial_sites.nearest_seveso"] if sites else [],
        stale=stale,
        note=NOTE,
        attribution=credit_text(*CREDIT),
    )


def asked_position(lat: float, lon: float, precision: PlaceRisksPrecision) -> tuple[float, float]:
    """The position Géorisques is given (ADR 0102): to 0.01° (about 1 km) by default, to 0.0001° only when the client asks for the
    status « à l'adresse » (``precision=address``). The rest of the answer (the distance to a Seveso site) is worked out at the
    position asked, in memory."""
    if precision == "address":
        return round(lat, POSITION_DECIMALS), round(lon, POSITION_DECIMALS)
    return kept_degree(lat), kept_degree(lon)


async def query_place_risks(
    collector: GeorisquesCollector, *, lat: float, lon: float, precision: PlaceRisksPrecision = "km"
) -> PlaceRisksResponse:
    if not covered(lat, lon):
        return PlaceRisksResponse(
            status="outside_coverage",
            lat=lat,
            lon=lon,
            precision=precision,
            note="Géorisques covers metropolitan France and the overseas departments (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte).",
            attribution=credit_text(*CREDIT),
        )
    key_lat, key_lon = asked_position(lat, lon, precision)
    try:
        fetched = await collector.fetch_ex(f"{key_lat:.4f},{key_lon:.4f}", lat=key_lat, lon=key_lon)
    except CollectorUnavailableError:
        return PlaceRisksResponse(
            status="unavailable",
            lat=lat,
            lon=lon,
            precision=precision,
            note="Géorisques could not be read; try again later.",
            attribution=credit_text(*CREDIT),
        )
    return build_response(fetched.value, lat, lon, stale=fetched.stale, precision=precision)
