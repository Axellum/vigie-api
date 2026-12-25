"""Géorisques: the known natural and technological risks of a place in France (BRGM for the State, Licence Ouverte 2.0, ADR 0057).

Géorisques (https://www.georisques.gouv.fr/) is the portal of the State on the major risks. Its API v1 answers without a key
(read on 2026-11-29; the v2 asks for a token and has no risk report). For one place, five requests are sent:

- ``/api/v1/resultats_rapport_risque?latlon=lon,lat``: the report of the place, 12 natural and 6 technological risks, each with a status
  for the commune (``libelleStatutCommune``) and for the address (``libelleStatutAdresse``), such as ``Risque Existant - faible``,
  ``Risque Inconnu``, ``Risque Concerne``; and the commune (``codeInsee``). It answers 404 ("Les paramètres saisis ne sont pas correct.")
  for a place outside France or at sea (Barcelona and the Bay of Biscay, 2026-11-29). About 2 s.
- ``/api/v1/rga?latlon=lon,lat``: the exposure of the ground to the shrinking and swelling of clays (``codeExposition``, ``exposition``).
- ``/api/v1/radon?code_insee=``: the radon potential class of the commune (1 to 3).
- ``/api/v1/zonage_sismique?code_insee=``: the seismic zone of the commune (1 very low to 5 strong).
- ``/api/v1/installations_classees?latlon=lon,lat&rayon=5000``: the classified installations (ICPE) within 5 km, with their Seveso status
  (``Seveso seuil haut``, ``Seveso seuil bas``, ``Non Seveso`` or empty: 207 sites near Feyzin, 14 of them Seveso).

The report also gives the nearest **street address** of the position (``adresse``) and a link to the page of that address (``url``):
neither is kept. The link Vigie gives (``report_url``) names the commune and the position only; Géorisques draws the same report with it
(checked on 2026-11-29).

These are slow-changing references, not warnings: a place is read once a week, and a copy is served when Géorisques fails. The answers
carry ``Cache-Control: no-store`` and no validator. Published limit: 1,000 requests a minute per address (the page of the API on
data.gouv.fr); the five requests of a place are sent one after the other.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

from app.collectors.base import BaseCollector
from app.services.geodesy import haversine_km

PROVIDER_ID = "georisques"
API = "https://www.georisques.gouv.fr/api/v1/"
REPORT_PAGE = "https://www.georisques.gouv.fr/mes-risques/connaitre-les-risques-pres-de-chez-moi/rapport2"
SITES_RADIUS_M = 5000
SITES_PAGE_SIZE = 1000
SITES_MAX_PAGES = 3
# A place's report is kept a week: the risks of a commune change with a decree or a new map, not by the hour.
TTL_S = 7 * 86_400
OUTSIDE = object()  # what ``_json`` gives for a position Géorisques has no report for (404), never for an answer it cannot read
POSITION_DECIMALS = 4  # about 10 m: the report has a status at the address

# The keys of the report, in the order Géorisques gives them, and the identifier Vigie uses.
NATURAL = {
    "inondation": "flood",
    "remonteeNappe": "groundwater_flooding",
    "risqueCotier": "coastal",
    "seisme": "earthquake",
    "mouvementTerrain": "ground_movement",
    "reculTraitCote": "coastline_retreat",
    "retraitGonflementArgile": "clay_shrink_swell",
    "avalanche": "avalanche",
    "feuForet": "forest_fire",
    "eruptionVolcanique": "volcano",
    "cyclone": "cyclone",
    "radon": "radon",
}
TECHNOLOGICAL = {
    "icpe": "industrial_sites",
    "nucleaire": "nuclear",
    "canalisationsMatieresDangereuses": "hazardous_pipelines",
    "pollutionSols": "soil_pollution",
    "ruptureBarrage": "dam_failure",
    "risqueMinier": "mining",
}
# ``Risque Existant - faible``: the part before the dash is the status, the part after the level.
STATUSES = {
    "risque existant": "existing",
    "risque inconnu": "unknown",
    "risque non connu": "not_known",
    "risque concerne": "concerned",
    "risque concerné": "concerned",
    "risque non concerne": "not_concerned",
    "risque non concerné": "not_concerned",
}
LEVELS = {
    "très faible": "very_low",
    "faible": "low",
    "modéré": "moderate",
    "modérée": "moderate",
    "moyen": "moderate",
    "moyenne": "moderate",
    "important": "high",
    "importante": "high",
    "fort": "high",
    "forte": "high",
    "très fort": "very_high",
    "très forte": "very_high",
}
SEVESO_HIGH = "seveso seuil haut"
SEVESO_LOW = "seveso seuil bas"


@dataclass(frozen=True)
class Status:
    """A status of the report: what Géorisques wrote, and how Vigie reads it."""

    status: str  # existing, unknown, not_known, concerned, not_concerned, absent, other
    level: Optional[str]  # very_low .. very_high, or None
    text: Optional[str]  # Géorisques' own words


@dataclass(frozen=True)
class ReportRisk:
    key: str  # Vigie's identifier
    label: str  # Géorisques' label, in French
    present: bool
    at_place: Status
    in_commune: Status


@dataclass(frozen=True)
class Site:
    name: str
    lat: float
    lon: float
    seveso: Optional[str]  # "high", "low" or None
    regime: Optional[str]
    active: Optional[str]


@dataclass(frozen=True)
class PlaceRisks:
    """What Géorisques says of a place, as read."""

    commune_name: Optional[str]
    commune_insee: Optional[str]
    natural: list[ReportRisk]
    technological: list[ReportRisk]
    clay_code: Optional[int] = None
    clay_text: Optional[str] = None
    radon_class: Optional[int] = None
    seismic_zone: Optional[int] = None
    seismic_text: Optional[str] = None
    sites_total: Optional[int] = None
    sites: list[Site] = field(default_factory=list)
    report_url: Optional[str] = None
    outside: bool = False  # Géorisques has no report for the position (404: outside France, or at sea); kept like an answer


def parse_status(text: Any) -> Status:
    """``Risque Existant - faible`` → existing, low. An empty status is ``absent``; words Vigie does not know are ``other``, kept as written."""
    if not isinstance(text, str) or not text.strip():
        return Status("absent", None, None)
    raw = text.strip()
    head, _, tail = raw.partition(" - ")
    status = STATUSES.get(head.strip().lower(), "other")
    level = LEVELS.get(tail.strip().lower()) if tail else None
    return Status(status, level, raw)


def _risks(block: Any, keys: dict[str, str]) -> list[ReportRisk]:
    if not isinstance(block, dict):
        raise ValueError("the report has no block of risks")
    out: list[ReportRisk] = []
    for source_key, key in keys.items():
        item = block.get(source_key)
        if not isinstance(item, dict):
            continue  # a risk Géorisques no longer gives is left out, not guessed
        present = item.get("present") is True
        out.append(
            ReportRisk(
                key=key,
                label=str(item.get("libelle") or source_key),
                present=present,
                at_place=parse_status(item.get("libelleStatutAdresse")) if present else Status("absent", None, None),
                in_commune=parse_status(item.get("libelleStatutCommune")) if present else Status("absent", None, None),
            )
        )
    if not out:
        raise ValueError("the report has none of the risks Vigie knows")
    return out


def parse_report(answer: Any) -> tuple[Optional[str], Optional[str], list[ReportRisk], list[ReportRisk]]:
    """The commune and the risks of the report. The address and its link are not read."""
    if not isinstance(answer, dict):
        raise ValueError("the report is not an object")
    commune = answer.get("commune")
    if not isinstance(commune, dict):
        commune = {}
    name =commune.get("libelle") if isinstance(commune.get("libelle"), str) else None
    insee = commune.get("codeInsee") if isinstance(commune.get("codeInsee"), str) else None
    return name, insee, _risks(answer.get("risquesNaturels"), NATURAL), _risks(answer.get("risquesTechnologiques"), TECHNOLOGICAL)


def _first(answer: Any) -> Optional[dict[str, Any]]:
    data = answer.get("data") if isinstance(answer, dict) else None
    return data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else None


def _int(value: Any) -> Optional[int]:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_radon(answer: Any) -> Optional[int]:
    row = _first(answer)
    value = _int(row.get("classe_potentiel")) if row else None
    return value if value in (1, 2, 3) else None


def parse_seismic(answer: Any) -> tuple[Optional[int], Optional[str]]:
    row = _first(answer)
    if not row:
        return None, None
    zone = _int(row.get("code_zone"))
    return (zone if zone in (1, 2, 3, 4, 5) else None), (row.get("zone_sismicite") if isinstance(row.get("zone_sismicite"), str) else None)


def parse_clay(answer: Any) -> tuple[Optional[int], Optional[str]]:
    """The exposure of the ground to the clays (0 none to 3 strong). Géorisques answers an empty body where there is no map."""
    if not isinstance(answer, dict):
        return None, None
    code = _int(answer.get("codeExposition"))
    return (code if code in (0, 1, 2, 3) else None), (answer.get("exposition") if isinstance(answer.get("exposition"), str) else None)


def parse_sites(answer: Any) -> tuple[int, list[Site]]:
    """The classified installations of the page: their total and each one with a position."""
    if not isinstance(answer, dict) or not isinstance(answer.get("data"), list):
        raise ValueError("the installations are not a list")
    total = _int(answer.get("results"))
    sites: list[Site] = []
    for row in answer["data"]:
        if not isinstance(row, dict):
            continue
        lat, lon = row.get("latitude"), row.get("longitude")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or not (math.isfinite(lat) and math.isfinite(lon)):
            continue
        status = str(row.get("statutSeveso") or "").strip().lower()
        seveso = "high" if status == SEVESO_HIGH else "low" if status == SEVESO_LOW else None
        sites.append(
            Site(
                name=str(row.get("raisonSociale") or "").strip(),
                lat=float(lat),
                lon=float(lon),
                seveso=seveso,
                regime=row.get("regime") if isinstance(row.get("regime"), str) else None,
                active=row.get("etatActivite") if isinstance(row.get("etatActivite"), str) else None,
            )
        )
    return (total if total is not None else len(sites)), sites


def report_url(commune_name: Optional[str], insee: Optional[str], lat: float, lon: float) -> Optional[str]:
    """The page of Géorisques' report for the position, without the street address the report of the API names."""
    if not insee:
        return None
    params = {"typeForm": "adresse", "city": commune_name or "", "codeInsee": insee, "lon": f"{lon:.4f}", "lat": f"{lat:.4f}"}
    return f"{REPORT_PAGE}?{urlencode(params)}"


def site_distance_km(site: Site, lat: float, lon: float) -> float:
    return haversine_km(lat, lon, site.lat, site.lon)


class GeorisquesCollector(BaseCollector[PlaceRisks]):
    """The report of a place, its clays, radon, seismic zone and classified installations, kept a week per place."""

    reads_a_place = True
    read_weight = 5.0  # the report, the clays, the radon, the seismic zone and a page of sites

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="Géorisques, risks of a place (BRGM for the State)",
            domain="risks",
            ttl_seconds=TTL_S,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    async def _json(self, client: httpx.AsyncClient, path: str, params: dict[str, str]) -> Any:
        response = await self._get(client, API + path, params=params)
        if response.status_code == 404 and path == "resultats_rapport_risque":
            return OUTSIDE  # no report for the position: an answer, not a failure of the provider
        response.raise_for_status()
        if path != "resultats_rapport_risque" and not response.content.strip():
            return None  # ``rga`` answers 200 with an empty body where there is no map
        return response.json()

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> PlaceRisks:
        lat, lon = float(kwargs["lat"]), float(kwargs["lon"])
        latlon = f"{lon:.{POSITION_DECIMALS}f},{lat:.{POSITION_DECIMALS}f}"
        report = await self._json(client, "resultats_rapport_risque", {"latlon": latlon})
        if report is OUTSIDE:
            return PlaceRisks(None, None, [], [], outside=True)
        name, insee, natural, technological = parse_report(report)
        clay_code, clay_text = parse_clay(await self._json(client, "rga", {"latlon": latlon}))
        radon = seismic = seismic_text = None
        if insee:
            radon = parse_radon(await self._json(client, "radon", {"code_insee": insee}))
            seismic, seismic_text = parse_seismic(await self._json(client, "zonage_sismique", {"code_insee": insee}))
        total, sites = 0, []
        for page in range(1, SITES_MAX_PAGES + 1):
            answer = await self._json(
                client,
                "installations_classees",
                {"latlon": latlon, "rayon": str(SITES_RADIUS_M), "page": str(page), "page_size": str(SITES_PAGE_SIZE)},
            )
            total, more = parse_sites(answer)
            sites.extend(more)
            pages = _int(answer.get("total_pages")) or 1
            if page >= pages:
                break
        return PlaceRisks(
            commune_name=name,
            commune_insee=insee,
            natural=natural,
            technological=technological,
            clay_code=clay_code,
            clay_text=clay_text,
            radon_class=radon,
            seismic_zone=seismic,
            seismic_text=seismic_text,
            sites_total=total,
            sites=sites,
            report_url=report_url(name, insee, lat, lon),
        )
