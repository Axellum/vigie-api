"""Collector for French drought restriction alerts from VigiEau (api.vigieau.gouv.fr).

VigiEau (https://vigieau.gouv.fr/) publishes prefectural drought restriction zones, decrees,
usages, and departmental summaries for metropolitan France and French overseas departments
(Guadeloupe ``971``, Martinique ``972``, French Guiana ``973``, Réunion ``974``, Mayotte ``976``)
under Licence Ouverte 2.0 (Etalab), provided for information only (prefectural decrees published in
the Recueil des Actes Administratifs remain legally authoritative).

Call sobriety:
- Vigie checks ``CountryIndex`` offline before querying VigiEau on ``/v1/point``, so coordinates
  outside ``FR, GP, MQ, GF, RE, YT`` trigger zero upstream requests.
- Point queries snap coordinates to a ``0.02°`` (~2.2 km) grid and omit ``profil``/``zoneType`` so
  every user profile and water-type filter at the same cell shares one cached upstream answer
  (filtering is applied locally in Python).
- All endpoints share the ``vigieau`` quota (300 requests per 15 minutes per IP per
  ``MTES-MCT/vigieau-api`` ``ThrottlerModule``; held to 90% in ``budget.py``) and a 1-hour cache TTL. An answer that says
  ``unavailable`` is kept five minutes only (``UNAVAILABLE_TTL_SECONDS``): the source can be unwell for a few minutes, and the
  hour would keep that for every visitor of the cell.
- The 315 MB bulk GeoJSON (``/api/zones/publication``) is never downloaded.

Why a point can read ``unavailable`` (read in the source code of VigiEau, ``apps/backend/src/zones`` of ``MTES-MCT/vigieau``, 2026-12-18;
its documentation says nothing of it): VigiEau works out the availability of a department. Asked for ``lat`` and ``lon`` only, it takes the
department from the zones it finds at the point; with no zone there is no department, so it answers ``unavailable`` with no date, which
means "not known", not "nothing in force". Asked also for a ``commune`` it takes the department from the first digits of the commune code
(it does not check that the point is in that commune), and then says ``confirmed_none`` when the department is certified with no zone.
So a point with no zone and no date is asked once more with a commune of the department that holds it, found offline
(``commune_of_point``). The request is sent for the grid node of the cell, so it is asked again only when the node is in the department
of the point itself (a cell can straddle a border: Ivry-sur-Seine, in the 94, has its node in Paris, 75); a point of another department
keeps the first answer, under a cache key of its own, so that a confirmation read for one department is never served to another.

Nothing is ever read as "no restriction" unless VigiEau says ``confirmed_none`` for each of the three water types (``AEP``, ``SUP``,
``SOU``): a type its answer leaves out is not known, and VigiEau says ``available`` for a type only when it has a zone of that type at the
point (``buildZoneTypeAvailability`` in ``zone-publication-reader.ts``, same source), so ``available`` with no zone is an answer read in
part. A type left out of an answer that lists the others is listed ``unavailable`` with no date (``_with_unlisted_types_unknown``), so
that a client that tells the types one by one says "not known" for it, never "none".
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field, replace
from functools import lru_cache
from typing import Any, Literal, Optional, cast

import httpx

from app import clock, metrics
from app.attribution import DROUGHT, credit_text
from app.callers import for_everyone
from app.collectors.base import BaseCollector, Collected, Fetched
from app.collectors.budget import BudgetExhaustedError
from app.collectors.grid import coord_str, snap_to_grid
from app.models.drought import (
    DroughtAvailability,
    DroughtAvailabilityStatus,
    DroughtDecree,
    DroughtDepartmentSummary,
    DroughtLevel,
    DroughtProfile,
    DroughtStatus,
    DroughtUsageRestriction,
    DroughtWaterType,
    DroughtZone,
    DroughtZoneSummary,
    restrictions_in_force_for,
    worst_drought_level,
)
from app.services.catnat import ISO_TO_OVERSEAS_DEPT, default_catnat_index
from app.services.forest_fire import department_of
from app.services.geoindex import default_countries

log = logging.getLogger("vigie.collectors.vigieau")

BASE_URL = "https://api.vigieau.gouv.fr"
TTL_SECONDS = 3600
# How long an answer that says ``unavailable`` is kept: the source can be unwell for a few minutes, and an hour would keep that for every visitor.
UNAVAILABLE_TTL_SECONDS = 300
DEFAULT_GRID_STEP_DEG = 0.02
# "No restriction" confirmed for a department is VigiEau's word for each of its points in no zone: one confirmation serves those asked
# within this time. Not longer: a point in no zone and a bad moment of VigiEau answer alike, and only a confirmation tells them apart.
DEPARTMENT_CONFIRMED_FOR_S = 60.0
# The requests that make an answer better, not possible (the ground around a node in the water), are sent only while less than this
# part of the budget is used: the rest is for the places nobody has asked yet.
SPARE_BUDGET_PART = 0.5

# ISO 3166-1 alpha-2 codes covered by VigiEau (metropolitan France + 5 overseas departments).
VIGIEAU_COUNTRIES = frozenset({"FR", "GP", "MQ", "GF", "RE", "YT"})

_VALID_LEVELS: frozenset[str] = frozenset({"vigilance", "alerte", "alerte_renforcee", "crise"})
# The three water types VigiEau answers for: drinking water, surface water, groundwater.
WATER_TYPES: tuple[DroughtWaterType, ...] = ("AEP", "SUP", "SOU")
_VALID_WATER_TYPES: frozenset[str] = frozenset(WATER_TYPES)
# "No restriction" read longer ago than this is not repeated when VigiEau fails (ours).
NONE_STALE_MAX_AGE_S = 24 * 3600
_VALID_AVAILABILITY: frozenset[str] = frozenset({"available", "confirmed_none", "unavailable"})

_PROFILE_FIELD: dict[DroughtProfile, str] = {
    "particulier": "concerns_individual",
    "entreprise": "concerns_business",
    "collectivite": "concerns_municipality",
    "exploitation": "concerns_farm",
}

LEGAL_NOTE = (
    "Provided by VigiEau for information only; only prefectural decrees published in the "
    "Recueil des Actes Administratifs (RAA) are legally authoritative."
)


def department_of_point(lat: float, lon: float) -> Optional[str]:
    """The code of the department that holds the point, found offline (``"75"``, ``"2A"``, ``"972"``); ``None`` when none does.

    From the bundled NUTS3 shapes for metropolitan France and Corsica (``department_of``, within about 2 km of the coast), else from the
    country of the point for the overseas departments.
    """
    department = department_of(lat, lon)
    if department is not None:
        return department
    overseas = [ISO_TO_OVERSEAS_DEPT[code] for code in default_countries().countries_for_point(lat, lon) if code in ISO_TO_OVERSEAS_DEPT]
    return overseas[0] if overseas else None


@lru_cache(maxsize=4096)
def _department_of_node(slat: float, slon: float) -> Optional[str]:
    """``department_of_point`` for a grid node: the nodes are few and asked again and again, so their department is kept."""
    return department_of_point(slat, slon)


def commune_of_point(lat: float, lon: float) -> Optional[str]:
    """The INSEE code of a commune of the department that holds the point, found offline; ``None`` when no department holds it.

    It is the commune whose centre is nearest **among the communes of that department** (the centres of the bundled GASPAR table), not
    the commune whose border holds the point: VigiEau reads only the department from the code, so what matters is that the code is of the
    right department. The department comes from the bundled NUTS3 shapes (metropolitan France and Corsica) or, for the overseas
    departments, from the country of the point (``department_of_point``). A point near a border could have a commune of the next
    department as its nearest centre: that is why the nearest is looked for in the department of the point only.
    """
    department = department_of_point(lat, lon)
    if department is None:
        return None
    territory = next((iso for iso, dept in ISO_TO_OVERSEAS_DEPT.items() if dept == department), "FR")
    entries = [entry for entry in default_catnat_index().by_territory.get(territory, ()) if entry.dept == department]
    if not entries:
        return None
    cos_lat = math.cos(math.radians(lat))
    return min(entries, key=lambda entry: (entry.lat - lat) ** 2 + ((entry.lon - lon) * cos_lat) ** 2).code


@dataclass(frozen=True)
class VigiEauZonesResult:
    """Parsed upstream ``/api/zones/v2`` response (or structured 409/400 outcome)."""

    status: Literal["available", "confirmed_none", "unavailable", "ambiguous_commune", "invalid_query"]
    zones: tuple[DroughtZone, ...] = ()
    availability: dict[str, DroughtAvailability] = field(default_factory=dict)
    ambiguous_water_types: tuple[str, ...] = ()
    note: Optional[str] = None
    snapped_lat: Optional[float] = None
    snapped_lon: Optional[float] = None


def _as_level(raw: Any) -> Optional[DroughtLevel]:
    if isinstance(raw, str) and raw in _VALID_LEVELS:
        return cast(DroughtLevel, raw)
    return None


def _as_optional_int(raw: Any) -> Optional[int]:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    return None


def _as_optional_str(raw: Any) -> Optional[str]:
    if isinstance(raw, str):
        stripped = raw.strip()
        return stripped if stripped else None
    return None


def _as_optional_bool(raw: Any) -> Optional[bool]:
    return raw if isinstance(raw, bool) else None


def parse_availability(raw: Any) -> dict[str, DroughtAvailability]:
    """Parse VigiEau ``availability`` map (``AEP``, ``SUP``, ``SOU``)."""
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, DroughtAvailability] = {}
    for water_type, item in raw.items():
        if not isinstance(item, dict):
            continue
        status = item.get("status")
        if not isinstance(status, str) or status not in _VALID_AVAILABILITY:
            continue
        parsed[str(water_type)] = DroughtAvailability(
            status=cast(DroughtAvailabilityStatus, status),
            as_of=_as_optional_str(item.get("asOf")),
            source_revision=_as_optional_str(item.get("sourceRevision")),
            official_url=_as_optional_str(item.get("officialUrl")),
            freshness=_as_optional_str(item.get("freshness")),
            pending_since=_as_optional_str(item.get("pendingSince")),
        )
    return parsed


def _parse_decree(raw: Any) -> Optional[DroughtDecree]:
    if not isinstance(raw, dict):
        return None
    return DroughtDecree(
        id=_as_optional_int(raw.get("id")),
        pdf_url=_as_optional_str(raw.get("cheminFichier")),
        framework_pdf_url=_as_optional_str(raw.get("cheminFichierArreteCadre")),
        valid_from=_as_optional_str(raw.get("dateDebutValidite")),
        valid_until=_as_optional_str(raw.get("dateFinValidite")),
    )


def _parse_usage(raw: Any) -> Optional[DroughtUsageRestriction]:
    if not isinstance(raw, dict):
        return None
    name = _as_optional_str(raw.get("nom"))
    theme = _as_optional_str(raw.get("thematique")) or ""
    if not name:
        return None
    return DroughtUsageRestriction(
        id=_as_optional_int(raw.get("id")),
        name=name,
        theme=theme,
        description=_as_optional_str(raw.get("description")),
        concerns_individual=_as_optional_bool(raw.get("concerneParticulier")),
        concerns_business=_as_optional_bool(raw.get("concerneEntreprise")),
        concerns_municipality=_as_optional_bool(raw.get("concerneCollectivite")),
        concerns_farm=_as_optional_bool(raw.get("concerneExploitation")),
    )


def _parse_zone(raw: Any) -> Optional[DroughtZone]:
    if not isinstance(raw, dict):
        return None
    zone_id = _as_optional_int(raw.get("id"))
    name = _as_optional_str(raw.get("nom"))
    water_type = raw.get("type")
    if zone_id is None or not name or not isinstance(water_type, str) or water_type not in _VALID_WATER_TYPES:
        return None
    raw_usages = raw.get("usages")
    if raw_usages is None:
        raw_usages = []
    if not isinstance(raw_usages, list):
        # A malformed answer, not a zone with no usage: a ValueError, which the request with the commune turns into "keep the first
        # answer" (a TypeError from iterating it was not caught, and dropped that answer).
        raise ValueError("VigiEau /api/zones/v2 'usages' of a zone is not a list")
    usages: list[DroughtUsageRestriction] = []
    for item in raw_usages:
        parsed = _parse_usage(item)
        if parsed is not None:
            usages.append(parsed)
    return DroughtZone(
        id=zone_id,
        name=name,
        code=_as_optional_str(raw.get("code")),
        water_type=cast(DroughtWaterType, water_type),
        department=_as_optional_str(raw.get("departement")),
        level=_as_level(raw.get("niveauGravite")),
        influenced_resource=_as_optional_bool(raw.get("ressourceInfluencee")),
        sandre_id=_as_optional_int(raw.get("idSandre")),
        decree=_parse_decree(raw.get("arrete")),
        municipal_decree_url=_as_optional_str(raw.get("arreteMunicipalCheminFichier")),
        usages=usages,
    )


def aggregate_availability_status(
    zones: list[DroughtZone] | tuple[DroughtZone, ...],
    availability: dict[str, DroughtAvailability],
) -> Literal["available", "confirmed_none", "unavailable"]:
    """Derive the overall status of an answer without ever reading "not known" as "no restriction".

    With a zone the answer is ``available``: the levels of its zones say what is in force. With no zone it is ``confirmed_none`` only when
    VigiEau says ``confirmed_none`` for each of the three water types and says nothing else; anything less is ``unavailable``. A type the
    answer leaves out is not known, and ``available`` with no zone is an answer read in part (VigiEau says ``available`` for a type only
    with a zone of that type at the point).
    """
    if zones:
        return "available"
    every_type_listed = all(water_type in availability for water_type in WATER_TYPES)
    if every_type_listed and all(entry.status == "confirmed_none" for entry in availability.values()):
        return "confirmed_none"
    return "unavailable"


def _with_unlisted_types_unknown(
    availability: dict[str, DroughtAvailability],
    zones: tuple[DroughtZone, ...],
) -> dict[str, DroughtAvailability]:
    """``availability`` with each water type it leaves out listed ``unavailable``, with no date (not known), when it lists any type.

    A client that tells the water types one by one then says "not known" for a type the answer left out, never "none". An answer that
    lists no type at all is left as it is: it says nothing of the availability, and with no zone its overall status is ``unavailable``.
    A type with a zone in the answer is not added either: its zone says what is in force for it.
    """
    if not any(water_type in availability for water_type in WATER_TYPES):
        return availability
    zoned = {zone.water_type for zone in zones}
    unlisted = [water_type for water_type in WATER_TYPES if water_type not in availability and water_type not in zoned]
    if not unlisted:
        return availability
    return {**availability, **{water_type: DroughtAvailability(status="unavailable") for water_type in unlisted}}


def latest_as_of(availability: dict[str, DroughtAvailability]) -> Optional[str]:
    """Return the latest non-null ``as_of`` ISO timestamp from ``availability``."""
    timestamps = [entry.as_of for entry in availability.values() if entry.as_of]
    return max(timestamps) if timestamps else None


def parse_zones_v2_payload(
    payload: Any,
    *,
    snapped_lat: Optional[float] = None,
    snapped_lon: Optional[float] = None,
) -> VigiEauZonesResult:
    """Parse a JSON object from ``GET /api/zones/v2``."""
    if not isinstance(payload, dict):
        raise ValueError("VigiEau /api/zones/v2 returned a non-object JSON payload")
    if "zones" not in payload and "availability" not in payload:
        raise ValueError("VigiEau /api/zones/v2 returned neither zones nor availability")
    availability = parse_availability(payload.get("availability"))
    raw_zones = payload.get("zones")
    if raw_zones is None:
        raw_zones = []
    if not isinstance(raw_zones, list):
        raise ValueError("VigiEau /api/zones/v2 'zones' field is not a list")
    zones = tuple(z for item in raw_zones if (z := _parse_zone(item)) is not None)
    status = aggregate_availability_status(zones, availability)
    availability = _with_unlisted_types_unknown(availability, zones)
    return VigiEauZonesResult(
        status=status,
        zones=zones,
        availability=availability,
        snapped_lat=snapped_lat,
        snapped_lon=snapped_lon,
    )


def parse_departments_payload(payload: Any) -> tuple[DroughtDepartmentSummary, ...]:
    """Parse the JSON list from ``GET /api/departements``."""
    if not isinstance(payload, list):
        raise ValueError("VigiEau /api/departements returned a non-list JSON payload")
    items: list[DroughtDepartmentSummary] = []
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        code = _as_optional_str(raw.get("code"))
        name = _as_optional_str(raw.get("nom"))
        if not code or not name:
            continue
        max_level = _as_level(raw.get("niveauGraviteMax"))
        items.append(
            DroughtDepartmentSummary(
                code=code,
                name=name,
                region=_as_optional_str(raw.get("region")),
                max_level=max_level,
                surface_level=_as_level(raw.get("niveauGraviteSupMax")),
                groundwater_level=_as_level(raw.get("niveauGraviteSouMax")),
                drinking_water_level=_as_level(raw.get("niveauGraviteAepMax")),
                restrictions_in_force=restrictions_in_force_for(max_level) if raw.get("availability") or max_level is not None else None,
                availability=parse_availability(raw.get("availability")),
            )
        )
    return tuple(items)


def filter_zones(
    zones: tuple[DroughtZone, ...] | list[DroughtZone],
    *,
    water_type: Optional[DroughtWaterType] = None,
    profile: Optional[DroughtProfile] = None,
) -> list[DroughtZone]:
    """Filter parsed zones by ``water_type`` and usage restrictions by ``profile`` locally."""
    out: list[DroughtZone] = []
    attr = _PROFILE_FIELD.get(profile) if profile is not None else None
    for zone in zones:
        if water_type is not None and zone.water_type != water_type:
            continue
        if attr is not None:
            filtered_usages = [u for u in zone.usages if getattr(u, attr) is True]
            out.append(zone.model_copy(update={"usages": filtered_usages}))
        else:
            out.append(zone)
    return out


def none_is_too_old(fetched: Fetched[Any]) -> bool:
    """Whether "no restriction" in this answer is not known any more: VigiEau failed since, more than ``NONE_STALE_MAX_AGE_S`` ago."""
    return fetched.stale and (fetched.age_s or 0) > NONE_STALE_MAX_AGE_S


def _nones_unknown(availability: dict[str, DroughtAvailability]) -> dict[str, DroughtAvailability]:
    return {
        water: held.model_copy(update={"status": "unavailable"}) if held.status == "confirmed_none" else held
        for water, held in availability.items()
    }


def result_now(fetched: Fetched[VigiEauZonesResult]) -> VigiEauZonesResult:
    """What an answer says today: its "no restriction" is not known any more when it is too old, for the point or for one type of
    water; a restriction read then stays (the caller gives its age)."""
    result = fetched.value
    if not none_is_too_old(fetched):
        return result
    return replace(
        result,
        status="unavailable" if result.status == "confirmed_none" else result.status,
        availability=_nones_unknown(result.availability),
    )


def departments_now(fetched: Fetched[list[DroughtDepartmentSummary]]) -> list[DroughtDepartmentSummary]:
    """``result_now`` of the summaries of the departments."""
    if not none_is_too_old(fetched):
        return list(fetched.value)
    return [
        d.model_copy(
            update={"restrictions_in_force": d.restrictions_in_force or None, "availability": _nones_unknown(d.availability)}
        )
        for d in fetched.value
    ]


def point_status_of(fetched: Fetched[VigiEauZonesResult]) -> DroughtStatus:
    """``to_point_status`` of what an answer says today (``result_now``), with its age when it is an old one."""
    status = to_point_status(result_now(fetched))
    return status.model_copy(update={"stale": True, "fetched_age_s": fetched.age_s}) if fetched.stale else status


def to_point_status(result: VigiEauZonesResult) -> DroughtStatus:
    """Compress a full ``VigiEauZonesResult`` into the lightweight block embedded in ``/v1/point``."""
    zones = list(result.zones)
    max_level = worst_drought_level([z.level for z in zones])
    departments = [z.department for z in zones if z.department]
    if result.status == "unavailable":
        status: Literal["available", "confirmed_none", "unavailable"] = "unavailable"
        in_force: Optional[bool] = None
    elif result.status == "confirmed_none":
        status = "confirmed_none"
        in_force = False
    else:
        status = "available"
        in_force = restrictions_in_force_for(max_level)
    summaries = [
        DroughtZoneSummary(
            id=z.id,
            name=z.name,
            water_type=z.water_type,
            level=z.level,
            influenced_resource=z.influenced_resource,
            decree_valid_until=z.decree.valid_until if z.decree else None,
        )
        for z in zones
    ]
    return DroughtStatus(
        status=status,
        max_level=max_level,
        restrictions_in_force=in_force,
        department=departments[0] if departments else None,
        zones=summaries,
        availability=dict(result.availability),
        as_of=latest_as_of(result.availability),
        attribution=credit_text(*DROUGHT),
    )


class VigiEauCollector(BaseCollector[Any]):
    """Sober, grid-cached collector for VigiEau (``api.vigieau.gouv.fr``)."""

    # Its answers say whether the data is there (``available``, ``confirmed_none``, ``unavailable``): ``app/metrics.py`` counts them.
    reports_availability = True

    reads_a_place = True

    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        grid_step_deg: float = DEFAULT_GRID_STEP_DEG,
        ttl_seconds: int = TTL_SECONDS,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(
            provider_id="vigieau",
            name="VigiEau (French drought restrictions)",
            domain="drought",
            ttl_seconds=ttl_seconds,
            timeout_seconds=10.0,
            http_client=http_client,
        )
        self.base_url = base_url.rstrip("/")
        self.grid_step_deg = grid_step_deg
        # Per department, its last "no restriction" and the monotonic time it was given (``_ask_again_with_commune``).
        self._confirmed_none: dict[str, tuple[float, VigiEauZonesResult]] = {}

    async def fetch_point(self, lat: float, lon: float, *, with_commune: bool = True, spare: bool = False) -> Fetched[VigiEauZonesResult]:
        """Fetch drought restriction zones for ``(lat, lon)`` snapped to the grid cache cell.

        The request is sent for the grid node. When the node is in the department of the point, an answer with no zone and no date is
        asked again with a commune of that department, and every point of that department in the cell shares the answer. When it is not
        (a cell across a border), the point is never asked again with a commune, since VigiEau would read the availability of the node's
        department, and its answer is kept under a key of its own: it neither takes nor gives a confirmation read for another department.
        ``with_commune=False`` asks the node alone in every case, under that same key: for a node near a border, which VigiEau may place
        in no zone, a commune of the department would turn "not known" into "no restriction" (ADR 0092).
        ``spare``: a request that must leave the budget to the others. Past ``SPARE_BUDGET_PART`` only the cache answers, stale when
        it is old, and ``CollectorUnavailableError`` is raised when it holds nothing.
        """
        slat, slon = snap_to_grid(lat, lon, self.grid_step_deg)
        key, ask_again = self._point_key(lat, lon, with_commune)
        cache_only = spare and self.budget.used_part(clock.monotonic()) >= SPARE_BUDGET_PART
        return await self.fetch_ex(cache_key=key, mode="point", lat=slat, lon=slon, ask_again_with_commune=ask_again, cache_only=cache_only)

    def _point_key(self, lat: float, lon: float, with_commune: bool) -> tuple[str, bool]:
        """The cache key of a position, and whether its answer may be asked again with a commune (``fetch_point``)."""
        slat, slon = snap_to_grid(lat, lon, self.grid_step_deg)
        key = f"pt:{coord_str(slat)},{coord_str(slon)}"
        ask_again = with_commune and department_of_point(lat, lon) == _department_of_node(slat, slon)
        return (key if ask_again else f"{key}:no-commune"), ask_again

    def point_stored_since(self, lat: float, lon: float, since: float) -> bool:
        """Whether the answer held for the position (``fetch_point``) was given by VigiEau at or after ``since`` (monotonic)."""
        entry = self._cache.get(self._point_key(lat, lon, True)[0])
        return entry is not None and entry.stored_at >= since

    async def fetch_commune(self, commune: str) -> Fetched[VigiEauZonesResult]:
        """Fetch drought restriction zones for one French INSEE commune code (e.g. ``75056``)."""
        code = commune.strip().upper()
        key = f"commune:{code}"
        return await self.fetch_ex(cache_key=key, mode="commune", commune=code)

    async def fetch_departments(
        self,
        *,
        date: Optional[str] = None,
        bassin_versant: Optional[str] = None,
    ) -> Fetched[tuple[DroughtDepartmentSummary, ...]]:
        """Fetch the departmental drought summary across France (all 101 departments in one request)."""
        if date is None and bassin_versant is None:
            with for_everyone():  # one answer for the whole country
                return await self.fetch_ex(cache_key="departments:current", mode="departments", date=None, bassin_versant=None)
        key = f"departments:{date or ''}:{bassin_versant or ''}"
        return await self.fetch_ex(
            cache_key=key,
            mode="departments",
            date=date,
            bassin_versant=bassin_versant,
        )

    async def fetch_point_status(self, lat: float, lon: float) -> DroughtStatus:
        """Return the compact ``DroughtStatus`` block for ``GET /v1/point``."""
        return point_status_of(await self.fetch_point(lat, lon))

    def _collected(self, parsed: VigiEauZonesResult) -> Collected[Any]:
        """A parsed ``/api/zones/v2`` answer with its lifetime in the cache, counted by what the source says about its availability."""
        if parsed.status in ("available", "confirmed_none", "unavailable"):
            metrics.record_provider_availability_outcome(self.provider_id, parsed.status)
        lifetime = min(self.ttl_seconds, UNAVAILABLE_TTL_SECONDS) if parsed.status == "unavailable" else self.ttl_seconds
        return Collected(value=parsed, fresh_for_s=float(lifetime))

    async def _ask_again_with_commune(
        self,
        client: httpx.AsyncClient,
        headers: dict[str, str],
        point_params: dict[str, str],
        first: VigiEauZonesResult,
        slat: float,
        slon: float,
    ) -> VigiEauZonesResult:
        """Ask once more, with the commune of the point, when the answer for the point alone has no zone and no date.

        The commune is one of the department of the grid node, which ``fetch_point`` has checked is the department of the point asked for.
        The first answer is a valid HTTP 200: whatever goes wrong here (no commune found offline, a late or refused request, an answer that
        is not the one expected, the budget) it is kept, as it is, and the failure is not counted against the provider. The second answer
        replaces it only when it says more: a zone, or a status other than ``unavailable``, or a date.

        VigiEau reads only the department from the commune: a "no restriction" it gave in the last minute for a point in no zone of the
        same department is the answer of this one too, and nothing is asked.
        """
        commune = commune_of_point(slat, slon)
        if commune is None:
            return first
        department = _department_of_node(slat, slon)
        held = self._confirmed_none.get(department) if department is not None else None
        if held is not None and clock.monotonic() - held[0] <= DEPARTMENT_CONFIRMED_FOR_S:
            return replace(held[1], snapped_lat=slat, snapped_lon=slon)
        try:
            resp = await self._get(client, f"{self.base_url}/api/zones/v2", params={**point_params, "commune": commune}, headers=headers)
            if resp.status_code != 200:
                log.info("VigiEau: the request with a commune answered HTTP %s, the answer for the point alone is kept", resp.status_code)
                return first
            again = parse_zones_v2_payload(resp.json(), snapped_lat=slat, snapped_lon=slon)
        except (httpx.HTTPError, BudgetExhaustedError, ValueError) as exc:
            log.info("VigiEau: the request with a commune failed (%s), the answer for the point alone is kept", type(exc).__name__)
            return first
        if department is not None and again.status == "confirmed_none":
            self._confirmed_none[department] = (clock.monotonic(), again)
        if again.zones or again.status != "unavailable" or latest_as_of(again.availability) is not None:
            return again
        return first

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Any]:
        mode = kwargs["mode"]
        headers = {"Accept": "application/json"}
        if mode == "point":
            slat = float(kwargs["lat"])
            slon = float(kwargs["lon"])
            point_params = {"lat": coord_str(slat), "lon": coord_str(slon)}
            resp = await self._get(
                client,
                f"{self.base_url}/api/zones/v2",
                params=point_params,
                headers=headers,
            )
            resp.raise_for_status()
            parsed = parse_zones_v2_payload(resp.json(), snapped_lat=slat, snapped_lon=slon)
            ask_again = bool(kwargs.get("ask_again_with_commune", False))
            if ask_again and parsed.status == "unavailable" and not parsed.zones and latest_as_of(parsed.availability) is None:
                parsed = await self._ask_again_with_commune(client, headers, point_params, parsed, slat, slon)
            return self._collected(parsed)

        if mode == "commune":
            commune = str(kwargs["commune"])
            resp = await self._get(
                client,
                f"{self.base_url}/api/zones/v2",
                params={"commune": commune},
                headers=headers,
            )
            if resp.status_code == 409:
                body = resp.json() if resp.content else {}
                zone_types = tuple(str(t) for t in (body.get("zoneTypes") or []))
                msg = _as_optional_str(body.get("message")) or (
                    "This commune spans multiple alert zones of the same water type; query by lat/lon instead."
                )
                return Collected(
                    value=VigiEauZonesResult(
                        status="ambiguous_commune",
                        ambiguous_water_types=zone_types,
                        note=msg,
                    ),
                    fresh_for_s=float(self.ttl_seconds),
                )
            if resp.status_code == 400:
                body = resp.json() if resp.content else {}
                msg = _as_optional_str(body.get("message")) or f"Commune '{commune}' was rejected by VigiEau."
                # Do not trip the circuit breaker on client-supplied unknown/invalid INSEE codes.
                return Collected(
                    value=VigiEauZonesResult(status="invalid_query", note=msg),
                    fresh_for_s=300.0,
                )
            resp.raise_for_status()
            return self._collected(parse_zones_v2_payload(resp.json()))

        if mode == "departments":
            params: dict[str, str] = {}
            if kwargs.get("date"):
                params["date"] = str(kwargs["date"])
            if kwargs.get("bassin_versant"):
                params["bassinVersant"] = str(kwargs["bassin_versant"])
            resp = await self._get(
                client,
                f"{self.base_url}/api/departements",
                params=params or None,
                headers=headers,
            )
            resp.raise_for_status()
            return Collected(value=parse_departments_payload(resp.json()), fresh_for_s=float(self.ttl_seconds))

        raise ValueError(f"Unknown VigiEau collector mode: {mode!r}")
