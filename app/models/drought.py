"""Pydantic models for French drought restriction alerts from VigiEau (api.vigieau.gouv.fr)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.models.stale_answer import StaleAge, StaleAnswer

DroughtLevel = Literal["vigilance", "alerte", "alerte_renforcee", "crise"]
DroughtWaterType = Literal["AEP", "SUP", "SOU"]
DroughtAvailabilityStatus = Literal["available", "confirmed_none", "unavailable"]
DroughtProfile = Literal["particulier", "entreprise", "collectivite", "exploitation"]

# Official VigiEau gravity scale in ascending order of restriction severity.
# ``vigilance`` is awareness only (encouraging economical water use, no mandatory restrictions);
# mandatory restrictions start at ``alerte``.
DROUGHT_LEVEL_RANK: dict[str, int] = {
    "vigilance": 1,
    "alerte": 2,
    "alerte_renforcee": 3,
    "crise": 4,
}


def worst_drought_level(levels: list[Optional[DroughtLevel]]) -> Optional[DroughtLevel]:
    """Return the highest non-null VigiEau gravity level from ``levels``, or ``None``."""
    best: Optional[DroughtLevel] = None
    best_rank = 0
    for level in levels:
        if level is None:
            continue
        rank = DROUGHT_LEVEL_RANK.get(level, 0)
        if rank > best_rank:
            best_rank = rank
            best = level
    return best


def restrictions_in_force_for(level: Optional[DroughtLevel]) -> bool:
    """Return ``True`` when mandatory restrictions apply (``alerte`` or higher), ``False`` for ``vigilance`` or ``None``."""
    if level is None:
        return False
    return DROUGHT_LEVEL_RANK.get(level, 0) >= DROUGHT_LEVEL_RANK["alerte"]


class DroughtAvailability(BaseModel):
    """Per-water-type availability metadata returned verbatim by VigiEau ``/api/zones/v2`` and ``/api/departements``.

    A ``/api/zones/v2`` answer that lists some water types and leaves others out (with no zone of theirs) has each one left out listed
    ``unavailable`` with nothing else: not known, never "none".
    """

    status: DroughtAvailabilityStatus
    as_of: Optional[str] = Field(default=None, description="Upstream ``asOf`` ISO-8601 UTC timestamp when known")
    source_revision: Optional[str] = Field(default=None, description="Upstream ``sourceRevision`` identifier")
    official_url: Optional[str] = Field(default=None, description="Optional upstream departmental fallback URL")
    freshness: Optional[str] = Field(default=None, description="Optional upstream freshness marker (e.g. ``updating``)")
    pending_since: Optional[str] = Field(default=None, description="ISO-8601 timestamp when an update started, if any")


class DroughtDecree(BaseModel):
    """Prefectural restriction decree attached to a VigiEau drought zone."""

    id: Optional[int] = None
    pdf_url: Optional[str] = Field(default=None, description="Prefectural restriction decree PDF URL (``cheminFichier``)")
    framework_pdf_url: Optional[str] = Field(
        default=None,
        description="Framework decree PDF URL (``cheminFichierArreteCadre``)",
    )
    valid_from: Optional[str] = Field(default=None, description="Validity start timestamp (``dateDebutValidite``)")
    valid_until: Optional[str] = Field(default=None, description="Validity end timestamp (``dateFinValidite``)")


class DroughtUsageRestriction(BaseModel):
    """One water usage restriction rule attached to an active VigiEau zone."""

    id: Optional[int] = None
    name: str
    theme: str
    description: Optional[str] = None
    concerns_individual: Optional[bool] = None
    concerns_business: Optional[bool] = None
    concerns_municipality: Optional[bool] = None
    concerns_farm: Optional[bool] = None


class DroughtZone(BaseModel):
    """One active VigiEau drought alert zone with decree links and usage restrictions."""

    id: int
    name: str
    code: Optional[str] = None
    water_type: DroughtWaterType = Field(
        ...,
        description="``AEP`` (drinking water), ``SUP`` (surface water), or ``SOU`` (groundwater)",
    )
    department: Optional[str] = None
    level: Optional[DroughtLevel] = Field(default=None, description="Native VigiEau ``niveauGravite`` value")
    influenced_resource: Optional[bool] = Field(
        default=None,
        description="Upstream ``ressourceInfluencee`` flag (river/reservoir regulated by upstream releases)",
    )
    sandre_id: Optional[int] = None
    decree: Optional[DroughtDecree] = None
    municipal_decree_url: Optional[str] = None
    usages: list[DroughtUsageRestriction] = Field(default_factory=list)


class DroughtZoneSummary(BaseModel):
    """Compact zone summary embedded in ``GET /v1/point`` responses."""

    id: int
    name: str
    water_type: DroughtWaterType
    level: Optional[DroughtLevel] = None
    influenced_resource: Optional[bool] = None
    decree_valid_until: Optional[str] = None


class DroughtCellPart(BaseModel):
    """Where an answer was read when the asked position, the node of a grid cell (``cell``), is outside VigiEau's territories, or in no
    zone in a cell of the coast (ADR 0092).

    The cell reaches into a covered territory: the answer is VigiEau's at the nearest node of its own grid (0.02°) in that part of the
    cell that VigiEau places in a zone. It is the zone of that node, which may not be the zone of every point of the cell.
    """

    lat: float = Field(..., description="Latitude of the node of VigiEau's grid the answer was read at")
    lon: float = Field(..., description="Longitude of the node of VigiEau's grid the answer was read at")
    country: str = Field(..., description="The covered territory of that node (`FR`, `GP`, `MQ`, `GF`, `RE` or `YT`)")


CELL_PART_DESCRIPTION = (
    "Set only when `cell` was given and the position is outside VigiEau's territories while its cell reaches into one, or in "
    "no zone in a cell of the coast: the answer was read at this node of the covered part of the cell, and may not be the zone of every point of the cell. When the answer could not be read (`unavailable`), this is the first node of that part, which says whose drought is not known. With a `cell` of 0.01 the node may lie up to 0.03° from the position in latitude and in longitude, outside the cell. Null otherwise."
)


class DroughtStatus(StaleAnswer):
    """Compact French drought restriction summary embedded in ``GET /v1/point`` (null outside French coverage, or in no zone found in the covered part of a cell across a border; never for an outage)."""

    status: Literal["available", "confirmed_none", "unavailable"] = Field(
        ...,
        description="Aggregate status across water types (`confirmed_none` = checked for the three water types and no zone active; `unavailable` = VigiEau could not be read, or its answer is incomplete: not known, never none)",
    )
    max_level: Optional[DroughtLevel] = Field(
        default=None,
        description="Derived highest ``niveauGravite`` across active zones; null when none or unavailable",
    )
    restrictions_in_force: Optional[bool] = Field(
        default=None,
        description="Derived: true when any zone is at ``alerte``, ``alerte_renforcee`` or ``crise``; false for ``vigilance`` or ``confirmed_none``; null when unavailable",
    )
    department: Optional[str] = None
    zones: list[DroughtZoneSummary] = Field(default_factory=list)
    availability: dict[str, DroughtAvailability] = Field(default_factory=dict)
    as_of: Optional[str] = None
    cell_part: Optional[DroughtCellPart] = Field(default=None, description=CELL_PART_DESCRIPTION)
    attribution: str


class DroughtResponse(StaleAge):
    """Full response returned by ``GET /v1/drought`` for a position or French commune INSEE code."""

    version: str = "1.1"
    server_utc: int
    query: dict[str, Any] = Field(default_factory=dict)
    status: Literal["available", "confirmed_none", "unavailable", "outside_coverage", "ambiguous_commune", "invalid_query"]
    note: Optional[str] = None
    ambiguous_water_types: list[str] = Field(default_factory=list)
    max_level: Optional[DroughtLevel] = None
    restrictions_in_force: Optional[bool] = None
    department: Optional[str] = None
    zones: list[DroughtZone] = Field(default_factory=list)
    availability: dict[str, DroughtAvailability] = Field(default_factory=dict)
    as_of: Optional[str] = None
    cell_part: Optional[DroughtCellPart] = Field(default=None, description=CELL_PART_DESCRIPTION)
    stale: bool = False
    attribution: str


class DroughtDepartmentSummary(BaseModel):
    """One French department's maximum drought restriction levels across water types."""

    code: str
    name: str
    region: Optional[str] = None
    max_level: Optional[DroughtLevel] = None
    surface_level: Optional[DroughtLevel] = Field(default=None, description="Upstream ``niveauGraviteSupMax``")
    groundwater_level: Optional[DroughtLevel] = Field(default=None, description="Upstream ``niveauGraviteSouMax``")
    drinking_water_level: Optional[DroughtLevel] = Field(default=None, description="Upstream ``niveauGraviteAepMax``")
    restrictions_in_force: Optional[bool] = None
    availability: dict[str, DroughtAvailability] = Field(default_factory=dict)


class DroughtDepartmentsResponse(StaleAge):
    """Response returned by ``GET /v1/drought/departments``."""

    version: str = "1.1"
    server_utc: int
    count: int
    departments: list[DroughtDepartmentSummary] = Field(default_factory=list)
    stale: bool = False
    attribution: str
