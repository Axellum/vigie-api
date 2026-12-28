"""The beaches (``GET /v1/beaches``) and the ski areas (``GET /v1/ski/areas``) of France and of other countries: where they are,
near a point."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class Beach(BaseModel):
    id: str = Field(
        description="stable id: `beach-`, the name and hexadecimal characters of the source reference (four in France, six elsewhere)"
    )
    name: str = Field(description="the name the source gives")
    lat: float
    lon: float
    water: Literal["sea", "inland"] = Field(
        description="`sea` when the beach is within 1 km of the coastline, `inland` (a lake, a river) otherwise (worked out by Vigie). "
        "In France the distance is from the beach's point to the IGN's land and sea limit at high water, which goes up the rivers with "
        "the tide: a beach on a lake more than 300 m from it is `inland`; elsewhere from the beach's outline to OpenStreetMap's coastline"
    )
    exposure: Optional[Literal["open", "sheltered"]] = Field(
        None,
        description="for a beach of France by the sea: `open` when it faces the open sea, `sheltered` in a marine lake, a lagoon, a ria or "
        "a closed bay, where the waves and the tide of the open sea are not those of the beach (worked out by Vigie from the shape of the "
        "coast); `null` when neither is sure, inland and in the other countries",
    )
    distance_km: Optional[float] = Field(
        None, description="from the point asked with `near_lat` and `near_lon`; only then"
    )
    source: Literal["ign", "osm"] = Field(description="`ign` (BD TOPO of the IGN), `osm` (OpenStreetMap)")
    ref: str = Field(
        description="the reference in the source: the BD TOPO `cleabs`, the OpenStreetMap element (`way/1`)"
    )
    country: str = Field(
        description="ISO 3166-1 code of the country: `FR` for every beach of the files of France (overseas departments included, and "
        "a place across the border that they hold); elsewhere the first country, in the order of the build, whose OpenStreetMap "
        "area holds it (worked out by Vigie)"
    )


class BeachList(BaseModel):
    count: int = Field(description="how many beaches match (before `limit` and `offset`)")
    returned: int
    limit: int
    offset: int
    beaches: list[Beach]
    osm_data_utc: str = Field(
        description="the date of the OpenStreetMap data the files were built from (UTC): the oldest, when France's and the other "
        "countries' were taken on different days"
    )
    ign_read_utc: str = Field(description="when the BD TOPO of the IGN was read to build the file of France (UTC)")
    note: str
    derived: list[str] = Field(description="what Vigie works out and the sources do not give")
    licence: str
    attribution: str


BeachFlag = Literal["green", "yellow", "red", "purple"]
BeachMapRow = tuple[str, str, float, float, Literal["sea", "inland"], str, Optional[BeachFlag]]


class BeachMapResponse(BaseModel):
    """Every beach of the catalogue in a compact positional-array answer (``GET /v1/beaches/map``)."""

    status: Literal["ok"] = Field(description="Always `ok`: the catalogue is bundled with the API")
    generated_utc: int = Field(description="When the map answer was built (Unix seconds)")
    osm_data_utc: str = Field(
        description="the date of the OpenStreetMap data the files were built from (UTC): the oldest, when France's and the other "
        "countries' were taken on different days"
    )
    ign_read_utc: str = Field(description="when the BD TOPO of the IGN was read to build the file of France (UTC)")
    count: int = Field(description="The number of beaches (rows)")
    fields: list[str] = Field(description="The columns of each row: id, name, lat, lon, water, country, flag")
    beaches: list[BeachMapRow] = Field(
        description="One row per beach in catalogue order (`id`, `name`, `lat`, `lon`, `water`, `country`, `flag`); `flag` is always `null` today"
    )
    attribution: str
    note: str


class LiftKinds(BaseModel):
    drag: int = Field(description="drag lifts")
    chair: int = Field(description="chairlifts")
    gondola: int = Field(description="gondolas and cable cars")
    other: int = Field(description="other lifts and moving carpets")


class SkiArea(BaseModel):
    id: str = Field(
        description="stable id: `ski-`, the name and hexadecimal characters of the OpenStreetMap reference (four in France, six elsewhere)"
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
        description="the lowest end of the lifts inside the area: the ground at the station (m), from the IGN's RGE ALTI in France and the "
        "Copernicus DEM GLO-90 elsewhere (a surface model at 90 m); `null` when no lift of the area has a height (worked out by Vigie)",
    )
    top_m: Optional[int] = Field(
        None,
        description="the highest end of the lifts inside the area: the ground at the station (m), as `foot_m`; `null` like `foot_m` "
        "(worked out by Vigie)",
    )
    lifts: int = Field(
        description="the lifts in service whose middle is inside the area (worked out by Vigie): in France the IGN's, French lifts only; "
        "elsewhere OpenStreetMap's (`aerialway`), of every country the build asks"
    )
    lift_kinds: LiftKinds
    source: Literal["osm"] = Field(description="`osm` (OpenStreetMap, `landuse=winter_sports`)")
    ref: str = Field(description="the OpenStreetMap element (`way/1`, `relation/1`)")
    country: str = Field(
        description="ISO 3166-1 code of the country: `FR` for every ski area of the files of France (overseas departments included, and "
        "a place across the border that they hold); elsewhere the first country, in the order of the build, whose OpenStreetMap "
        "area holds it (worked out by Vigie)"
    )


class SkiAreaList(BaseModel):
    count: int = Field(description="how many ski areas match (before `limit` and `offset`)")
    returned: int
    limit: int
    offset: int
    areas: list[SkiArea]
    osm_data_utc: str = Field(
        description="the date of the OpenStreetMap data the files were built from (UTC): the oldest, when France's and the other "
        "countries' were taken on different days"
    )
    ign_read_utc: str = Field(
        description="when the lifts of the IGN's BD TOPO were read to build the file of France (UTC)"
    )
    note: str
    derived: list[str] = Field(description="what Vigie works out and the sources do not give")
    licence: str
    attribution: str
