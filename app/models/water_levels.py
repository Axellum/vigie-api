"""Pydantic models of the rivers and the groundwater near a place in France (``GET /v1/water/levels``, Hub'Eau, ADR 0057)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

WaterLevelsStatus = Literal["available", "outside_coverage", "unavailable"]
Trend = Literal["rising", "falling", "steady"]
SeasonClass = Literal["very_low", "low", "normal", "high", "very_high"]


class RiverReading(BaseModel):
    """The newest reading of a river station."""

    code: str = Field(description="Code of the station (Sandre)")
    name: str = Field(description="The station's name as Hub'Eau writes it")
    river: Optional[str] = None
    lat: float
    lon: float
    distance_km: float = Field(description="From the position asked, calculated by Vigie")
    observed_utc: int = Field(description="When the newest reading was taken (epoch seconds)")
    height_m: Optional[float] = Field(default=None, description="Height of the water at the station's gauge (metres, raw)")
    flow_m3s: Optional[float] = Field(default=None, description="Flow (m³/s, raw); null at a station that measures only the height")
    trend: Optional[Trend] = Field(
        default=None, description="The height over the last hours, worked out by Vigie: rising or falling by 2 cm or more, else steady"
    )
    change_m: Optional[float] = Field(default=None, description="Change of the height over `change_hours`")
    change_hours: Optional[float] = None


class RiverPoint(BaseModel):
    t: int
    height_m: Optional[float] = None
    flow_m3s: Optional[float] = None


class MainRiver(BaseModel):
    """The nearest station that measures a flow, with its last 48 hours and the mean flow of the month over the years."""

    code: str
    series: list[RiverPoint] = Field(default_factory=list, description="One point an hour, oldest first (the reading nearest each hour)")
    month: int = Field(ge=1, le=12)
    month_mean_flow_m3s: Optional[float] = Field(
        default=None, description="The median of the monthly mean flows of this month over the years of the station, worked out by Vigie"
    )
    month_years: int = Field(default=0, description="Years the month mean is taken over")


class Groundwater(BaseModel):
    """The nearest groundwater well that measured in the last weeks, and where its level stands in the season."""

    code_bss: str
    name: Optional[str] = None
    commune: Optional[str] = None
    aquifer: Optional[str] = None
    lat: float
    lon: float
    distance_km: float
    observed_utc: int = Field(description="When the newest level was measured (it can be weeks old)")
    level_m: float = Field(description="Height of the water above the sea (NGF), metres")
    depth_m: Optional[float] = Field(default=None, description="Depth of the water below the ground, metres")
    season_class: Optional[SeasonClass] = Field(
        default=None,
        description="Where the level stands among the daily levels of the same season (15 days either side) of the other years: very_low under "
        "10 % of them, low under 30 %, normal to 70 %, high to 90 %, very_high above; null with fewer than 10 years. Worked out by Vigie",
    )
    season_share_below: Optional[float] = Field(default=None, description="Share of those levels that were lower (0-1)")
    season_low_m: Optional[float] = Field(default=None, description="The level 1 year in 10 is under, in this season")
    season_median_m: Optional[float] = None
    season_high_m: Optional[float] = Field(default=None, description="The level 1 year in 10 is above, in this season")
    season_min_m: Optional[float] = None
    season_max_m: Optional[float] = None
    season_years: int = 0
    first_year: Optional[str] = None
    last_year: Optional[str] = None


class WaterLevelsResponse(BaseModel):
    """The rivers and the groundwater near a place: measures, raw, as published (Hub'Eau)."""

    status: WaterLevelsStatus
    lat: float
    lon: float
    rivers: list[RiverReading] = Field(default_factory=list, description="Up to 4 stations within 20 km, the main one first, then by distance")
    main: Optional[MainRiver] = None
    groundwater: Optional[Groundwater] = None
    derived: list[str] = Field(default_factory=list)
    stale: bool = False
    note: Optional[str] = None
    attribution: str
