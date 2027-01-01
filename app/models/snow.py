"""Pydantic models of the snow on the ground of a ski area or a mountain place (``GET /v1/snow/depth``, ADR 0053)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

SnowDepthStatus = Literal["available", "outside_coverage", "unavailable"]


class SnowMassif(BaseModel):
    code: int = Field(description="Number of the massif in Météo-France's avalanche bulletins (BRA) and snow model")
    name: Optional[str] = None


class SnowLevel(BaseModel):
    """The depth of snow at an altitude, flat ground, as Météo-France's snow model gives it."""

    elevation_m: int
    depth_cm: int = Field(ge=0)
    interpolated: bool = Field(
        description="True for the base or the top asked when it is between two levels of the model (every 300 m): the depth is then worked out "
        "by Vigie, in a straight line between the two levels around it"
    )


class SnowSlopesLevel(BaseModel):
    """The depth of snow on the slopes of an altitude of the model, one value an aspect, in the order of ``SnowByAspect.aspects``."""

    elevation_m: int
    slope_20_cm: list[Optional[int]] = Field(description="Depth on a slope of 20 degrees; null where the model gave none")
    slope_40_cm: list[Optional[int]] = Field(description="Depth on a slope of 40 degrees; null where the model gave none")


class SnowByAspect(BaseModel):
    """The depth of snow on the slopes of the massif, as Météo-France's snow model gives it: nothing is interpolated here."""

    aspects: list[str] = Field(description="The aspect each value of a level is for: where the slope faces")
    levels: list[SnowSlopesLevel] = Field(
        description="From the top down, the levels of the model (every 300 m) from the one at or just above the top to the one at or just "
        "below the base; fewer when the model of the massif stops lower or starts higher (nothing is extended)"
    )


class SnowStation(BaseModel):
    """The newest measure of a snow station of Météo-France's network."""

    name: str = Field(description="The station's name as Météo-France writes it")
    lat: float
    lon: float
    elevation_m: int
    distance_km: float = Field(description="From the position asked, calculated by Vigie")
    observed_utc: int = Field(description="When the station measured (epoch seconds)")
    depth_cm: int = Field(ge=0, description="Depth of snow on the ground")
    fresh_cm: Optional[int] = Field(default=None, ge=0, description="Fresh snow the station reported; null when it gave none")


class SnowMeasure(BaseModel):
    """A depth of snow written down by a climatological post of Météo-France, given when the snow model has stopped (ADR 0132)."""

    name: str = Field(description="The post's name as Météo-France writes it")
    lat: float
    lon: float
    elevation_m: int
    distance_km: float = Field(description="From the position asked, calculated by Vigie")
    observed_utc: int = Field(description="The day of the reading at 06:00 UTC (epoch seconds)")
    depth_cm: int = Field(ge=0, description="Depth of snow on the ground at the post")


class SnowDepthResponse(BaseModel):
    """The snow on the ground from the base to the top of a place: the snow model of its massif, and the nearest snow station that measured."""

    status: SnowDepthStatus
    lat: float
    lon: float
    base_m: int
    top_m: int
    massif: Optional[SnowMassif] = None
    model_date: Optional[str] = Field(default=None, description="The day of the model's depths (YYYY-MM-DD): the day before its publication")
    levels: list[SnowLevel] = Field(
        default_factory=list, description="From the top down: the top, every level of the model between, the base. Empty when the model gave nothing"
    )
    by_aspect: Optional[SnowByAspect] = Field(
        default=None,
        description="Only when asked (`by_aspect=true`): the depths of the same day on the slopes, by aspect; null when the model gave none",
    )
    station: Optional[SnowStation] = Field(
        default=None,
        description="The nearest snow station within 15 km, that measured in the last 36 hours, at an altitude between the base and the top "
        "(300 m of margin); null when none did",
    )
    measures: list[SnowMeasure] = Field(
        default_factory=list,
        description="Only when the model is more than 14 days old or cannot be read (`levels` is then empty): up to 3 readings of "
        "climatological posts within 15 km, at most 3 days old, between the base and the top (300 m of margin), the highest first",
    )
    derived: list[str] = Field(default_factory=list, description="The fields worked out by Vigie")
    note: Optional[str] = None
    attribution: str
