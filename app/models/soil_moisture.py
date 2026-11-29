"""Pydantic models of the moisture of the soil (Météo-France SIM2, ``GET /v1/soil-moisture``, ADR 0058)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

SoilMoistureStatus = Literal["available", "outside_coverage", "unavailable"]
SoilMoistureClass = Literal[
    "extremely_dry", "very_dry", "moderately_dry", "normal", "moderately_wet", "very_wet", "extremely_wet"
]


class SoilMoistureCell(BaseModel):
    lambx_hm: int = Field(description="Lambert II extended X of the cell's centre, in hectometres, as Météo-France gives it")
    lamby_hm: int = Field(description="Lambert II extended Y of the cell's centre, in hectometres")
    lat: float
    lon: float
    distance_km: float = Field(description="From the position asked to the centre of the cell (8 km wide), calculated by Vigie")


class SoilMoistureDay(BaseModel):
    date: str = Field(description="The day (YYYY-MM-DD)")
    swi: Optional[float] = Field(default=None, description="Soil wetness index of the root zone: 1 at field capacity, 0 at the wilting point")
    sswi_10d: Optional[float] = Field(default=None, description="Standardized soil wetness index over 10 days, against 1991-2020")


class SoilMoistureResponse(BaseModel):
    """The moisture of the soil at the cell of SIM2 nearest a position in metropolitan France: the newest day and the days before."""

    status: SoilMoistureStatus
    lat: float
    lon: float
    cell: Optional[SoilMoistureCell] = None
    date: Optional[str] = Field(default=None, description="The newest day of the file (YYYY-MM-DD): the day before its publication")
    swi: Optional[float] = Field(default=None, description="The soil wetness index of that day")
    sswi_10d: Optional[float] = Field(
        default=None,
        description="The standardized soil wetness index over 10 days of that day: its place among the same days of 1991-2020 on a normal law "
        "(-1.28: as dry as one year in ten)",
    )
    sswi_class: Optional[SoilMoistureClass] = Field(
        default=None, description="Météo-France's class of the index: -0.84 and +0.84, -1.28 and +1.28, -1.75 and +1.75 are its bounds"
    )
    series: list[SoilMoistureDay] = Field(default_factory=list, description="Every day of the file, oldest first (60 days)")
    derived: list[str] = Field(default_factory=list, description="The fields worked out by Vigie")
    note: Optional[str] = None
    attribution: str
