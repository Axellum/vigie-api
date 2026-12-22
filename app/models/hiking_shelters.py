"""Pydantic response models for the offline French mountain refuges and shelters catalogue (ADR 0110)."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

ShelterKind = Literal["refuge", "shelter"]


class MountainShelter(BaseModel):
    """One mountain refuge or shelter in France from IGN BD TOPO and RGE ALTI."""

    id: str = Field(..., description="Deterministic Vigie identifier built from IGN cleabs")
    name: Optional[str] = Field(default=None, description="Official IGN toponym, or null when unnamed")
    kind: ShelterKind = Field(..., description="`refuge` (`Refuge`) or `shelter` (`Abri de montagne`)")
    detail: Optional[str] = Field(default=None, description="IGN `nature_detaillee` when supplied, otherwise null")
    lat: float = Field(..., description="Representative point latitude (WGS84, rounded to 5 decimals)")
    lon: float = Field(..., description="Representative point longitude (WGS84, rounded to 5 decimals)")
    elevation_m: Optional[int] = Field(
        default=None, description="IGN RGE ALTI ground elevation (metres), or null when unavailable"
    )
    commune: Optional[str] = Field(default=None, description="Commune name from IGN BD TOPO when supplied")
    country: str = Field(default="FR", description="ISO country code")
    distance_km: Optional[float] = Field(
        default=None,
        description="Straight-line haversine distance from the requested point (km, not routed); null when no point was asked",
    )


class MountainShelterList(BaseModel):
    """Response for ``GET /v1/hiking/shelters``."""

    status: Literal["ok"] = "ok"
    count: int = Field(..., ge=0, description="Number of shelters returned")
    ign_bdtopo_read_utc: str = Field(..., description="UTC timestamp when IGN BD TOPO WFS data was read")
    ign_rge_alti_read_utc: str = Field(..., description="UTC timestamp when IGN RGE ALTI elevations were read")
    shelters: list[MountainShelter]
    derived: list[str]
    licence: str
    attribution: str
    note: str


class MountainShelterMapResponse(BaseModel):
    """Compact positional-array response for ``GET /v1/hiking/shelters/map``."""

    status: Literal["ok"] = "ok"
    fields: list[str] = Field(..., description="Column order of each row in `shelters`")
    count: int = Field(..., ge=0, description="Total number of shelters in the bundled catalogue")
    ign_bdtopo_read_utc: str
    ign_rge_alti_read_utc: str
    shelters: list[list[Any]]
    derived: list[str]
    licence: str
    attribution: str
    note: str
