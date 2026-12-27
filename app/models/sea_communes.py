"""The communes of the French coast and their bathing sites (``GET /v1/sea/communes``)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.sea_places import Place


class Commune(BaseModel):
    id: str = Field(description="the name in lower case and the INSEE code: `soorts-hossegor-40304`")
    code: str = Field(description="the INSEE code of the commune, which stays when its name is spelt otherwise")
    name: str
    department_code: str
    department: str
    lat: float = Field(description="the middle of the box of its bathing sites")
    lon: float
    bathing: int = Field(description="how many monitored bathing sites of the coast it has")
    ports: int = Field(description="how many ports of the catalogue are in it")


class CommuneList(BaseModel):
    count: int
    communes: list[Commune]
    note: str
    derived: list[str] = Field(description="what Vigie works out and the sources do not give")
    licence: str
    attribution: str


class NearBeach(BaseModel):
    """The beach of `GET /v1/beaches` a bathing site is matched with."""

    id: str = Field(description="its id in `GET /v1/beaches`, which is its `place_id` in `GET /v1/towns/weather`")
    name: str
    lat: float
    lon: float
    water: Literal["sea", "inland"] = Field(description="its `water` in `GET /v1/beaches`")
    exposure: Optional[Literal["open", "sheltered"]] = Field(
        None,
        description="its `exposure` in `GET /v1/beaches`: the waves of the open sea are those of an `open` beach only; its tide also holds at those of `tide_without_waves` of `GET /v1/beaches/tides`",
    )
    distance_km: float


class CommuneBathing(BaseModel):
    place: Place
    beach: Optional[NearBeach] = Field(
        None,
        description="the nearest beach of `GET /v1/beaches`, within 300 m; `null` when there is none that near. The two catalogues have "
        "neither the same names nor the same points: matched by the distance alone",
    )


class CommuneAnswer(BaseModel):
    commune: Commune
    bathing: list[CommuneBathing] = Field(description="its bathing sites, by name")
    ports: list[Place] = Field(description="its ports, by name")
    built_utc: str = Field(description="the date of the OpenStreetMap data the catalogue was built from (UTC)")
    note: str
    derived: list[str]
    licence: str
    attribution: str
