"""The beaches of France (``GET /v1/beaches``) and its ski areas (``GET /v1/ski/areas``): where they are, near a point."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class Beach(BaseModel):
    id: str = Field(description="stable id: `beach-`, the name and four hexadecimal characters of the source reference")
    name: str = Field(description="the name the source gives")
    lat: float
    lon: float
    water: Literal["sea", "inland"] = Field(
        description="`sea` when the beach is within 1 km of the IGN's land and sea limit at high water, `inland` (a lake, a river) otherwise "
        "(worked out by Vigie)"
    )
    distance_km: Optional[float] = Field(
        None, description="from the point asked with `near_lat` and `near_lon`; only then"
    )
    source: Literal["ign", "osm"] = Field(description="`ign` (BD TOPO of the IGN), `osm` (OpenStreetMap)")
    ref: str = Field(
        description="the reference in the source: the BD TOPO `cleabs`, the OpenStreetMap element (`way/1`)"
    )


class BeachList(BaseModel):
    count: int = Field(description="how many beaches match (before `limit` and `offset`)")
    returned: int
    limit: int
    offset: int
    beaches: list[Beach]
    osm_data_utc: str = Field(description="the date of the OpenStreetMap data the file was built from (UTC)")
    ign_read_utc: str = Field(description="when the BD TOPO of the IGN was read to build the file (UTC)")
    note: str
    derived: list[str] = Field(description="what Vigie works out and the sources do not give")
    licence: str
    attribution: str


class LiftKinds(BaseModel):
    drag: int = Field(description="drag lifts")
    chair: int = Field(description="chairlifts")
    gondola: int = Field(description="gondolas and cable cars")
    other: int = Field(description="other lifts and moving carpets")


class SkiArea(BaseModel):
    id: str = Field(
        description="stable id: `ski-`, the name and four hexadecimal characters of the OpenStreetMap reference"
    )
    name: str = Field(description="the name OpenStreetMap gives the area")
    lat: float = Field(description="a point inside the area")
    lon: float
    bbox: list[float] = Field(description="the box of the area: west, south, east, north")
    distance_km: Optional[float] = Field(
        None,
        description="from the point asked with `near_lat` and `near_lon` to the edge of the area, `0` inside it; only then",
    )
    foot_m: Optional[int] = Field(
        None,
        description="the lowest end of the IGN's lifts inside the area: the ground at the station, IGN RGE ALTI (m); `null` when no lift of the area has a height (worked out by Vigie)",
    )
    top_m: Optional[int] = Field(
        None,
        description="the highest end of the IGN's lifts inside the area: the ground at the station, IGN RGE ALTI (m); `null` like `foot_m` (worked out by Vigie)",
    )
    lifts: int = Field(
        description="the IGN's lifts in service whose middle is inside the area (worked out by Vigie); French lifts only"
    )
    lift_kinds: LiftKinds
    source: Literal["osm"] = Field(description="`osm` (OpenStreetMap, `landuse=winter_sports`)")
    ref: str = Field(description="the OpenStreetMap element (`way/1`, `relation/1`)")


class SkiAreaList(BaseModel):
    count: int = Field(description="how many ski areas match (before `limit` and `offset`)")
    returned: int
    limit: int
    offset: int
    areas: list[SkiArea]
    osm_data_utc: str = Field(description="the date of the OpenStreetMap data the file was built from (UTC)")
    ign_read_utc: str = Field(description="when the lifts of the IGN's BD TOPO were read to build the file (UTC)")
    note: str
    derived: list[str] = Field(description="what Vigie works out and the sources do not give")
    licence: str
    attribution: str
