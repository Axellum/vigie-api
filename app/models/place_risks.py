"""Pydantic models of the known risks of a place in France (``GET /v1/risks/place``, Géorisques, ADR 0057)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

PlaceRisksStatus = Literal["available", "outside_coverage", "unavailable"]
RiskStatus = Literal["existing", "unknown", "not_known", "concerned", "not_concerned", "absent", "other"]
RiskLevel = Literal["very_low", "low", "moderate", "high", "very_high"]


class QueriedPoint(BaseModel):
    """The point Géorisques was asked for the answer (ADR 0102)."""

    lat: float
    lon: float


class RiskCommune(BaseModel):
    name: Optional[str] = None
    insee: Optional[str] = Field(default=None, description="INSEE code of the commune")


class RiskStatement(BaseModel):
    """A status of Géorisques' report, as written and as Vigie reads it."""

    status: RiskStatus = Field(
        description="existing (Risque Existant), unknown (Risque Inconnu), not_known (Risque non Connu: Géorisques' two words are kept apart, "
        "their difference is not documented by Géorisques' API), concerned (Risque Concerne: the commune or the place is in the "
        "area of a technological risk), not_concerned, absent (Géorisques names no such risk), other (words Vigie does not know, kept in `text`)"
    )
    level: Optional[RiskLevel] = Field(default=None, description="The level after the dash (« Risque Existant - faible »), when there is one")
    text: Optional[str] = Field(default=None, description="Géorisques' own words, in French")


class PlaceRisk(BaseModel):
    id: str = Field(description="Vigie's identifier of the risk (flood, clay_shrink_swell, radon, industrial_sites…)")
    label: str = Field(description="Géorisques' name of the risk, in French")
    present: bool = Field(description="Géorisques names the risk for the commune or the place")
    at_place: RiskStatement = Field(description="The status at the position (Géorisques: « à l'adresse »)")
    in_commune: RiskStatement


class SeismicZone(BaseModel):
    zone: int = Field(ge=1, le=5, description="1 very low to 5 strong (the seismic zoning of France)")
    text: Optional[str] = None


class ClayExposure(BaseModel):
    code: int = Field(ge=0, le=3, description="0 none or unknown, 1 low, 2 medium, 3 strong")
    text: Optional[str] = None


class NearbySite(BaseModel):
    name: str
    distance_km: float = Field(description="From the position asked, calculated by Vigie")
    seveso: Literal["high", "low"] = Field(description="Seveso upper tier (seuil haut) or lower tier (seuil bas)")


class IndustrialSites(BaseModel):
    """The classified installations (ICPE) Géorisques lists around the position."""

    radius_km: float
    total: int = Field(description="Every installation Géorisques lists in the radius, whatever its regime (some are not classified any more)")
    seveso_high: int
    seveso_low: int
    nearest_seveso: Optional[NearbySite] = None


# What Géorisques was given (ADR 0102): ``km`` the position rounded to 0.01° (about 1 km), the default; ``address`` to 0.0001°
# (about 10 m), only when the client asks for it, for the status of the report « à l'adresse ».
PlaceRisksPrecision = Literal["km", "address"]


class PlaceRisksResponse(BaseModel):
    """What the State knows of the risks of a place: not warnings, the references of the place (Géorisques, BRGM for the State)."""

    status: PlaceRisksStatus
    lat: float
    lon: float
    precision: PlaceRisksPrecision = Field(
        default="km",
        description="The position Géorisques was given: `km` rounded to 0.01° (about 1 km), `address` to 0.0001° (about 10 m), as asked",
    )
    queried: Optional[QueriedPoint] = Field(
        default=None,
        description="The point Géorisques was asked. In `km`, the node of 0.01° of the position or, when Géorisques has no report there "
        "(at sea), the first of its eight neighbours, in a fixed order (north, east, south, west, then north-east, south-east, south-west, "
        "north-west), that has one. In `address`, the position to 0.0001°. Absent when Géorisques was not asked",
    )
    commune: Optional[RiskCommune] = None
    natural: list[PlaceRisk] = Field(default_factory=list)
    technological: list[PlaceRisk] = Field(default_factory=list)
    seismic_zone: Optional[SeismicZone] = None
    radon_class: Optional[int] = Field(default=None, ge=1, le=3, description="Radon potential of the commune, 1 low to 3 significant")
    clay: Optional[ClayExposure] = Field(default=None, description="Exposure of the ground of the position to the shrinking and swelling of clays")
    industrial_sites: Optional[IndustrialSites] = None
    report_url: Optional[str] = Field(default=None, description="Géorisques' page of the report for the position (no street address in it)")
    derived: list[str] = Field(default_factory=list, description="The fields worked out by Vigie")
    stale: bool = Field(default=False, description="A copy kept from an earlier read, Géorisques could not be read now")
    note: Optional[str] = None
    attribution: str
