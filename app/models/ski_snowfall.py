"""The model of ``GET /v1/ski/snowfall`` (ADR 0074): the schema of the documentation, the answer itself is served already serialized."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class SkiAreaSnowfall(BaseModel):
    """The snowfall forecast of the next 24 and 48 hours at the top of one ski area."""

    id: str = Field(description="The ski area's identifier, as `GET /v1/ski/areas`")
    name: str
    lat: float
    lon: float
    elevation_m: Optional[int] = Field(
        description="The height the snow is asked at: the area's top (its highest lift station), else its foot; null: the ground of its point"
    )
    source: Optional[Literal["meteofrance", "open-meteo"]] = Field(
        description="`meteofrance` (AROME, ARPEGE, through the vigie-meteo gateway) over metropolitan France and Corsica, `open-meteo` "
        "(a self-hosted instance) elsewhere; null when the area has no reading"
    )
    read_utc: Optional[int] = Field(description="When the area was read (Unix seconds)")
    from_utc: Optional[int] = Field(description="The start of the first hour counted: the hour under way when it was read")
    snowfall_24h_cm: Optional[float] = Field(description="The snowfall of the 24 hours after `from_utc` (cm); null when an hour is missing")
    snowfall_48h_cm: Optional[float] = Field(description="The snowfall of the 48 hours after `from_utc` (cm); null when an hour is missing")
    snow_from_utc: Optional[int] = Field(description="The end of the first hour of the 48 that brings at least 0.1 cm; null when none does")
    snow_until_utc: Optional[int] = Field(description="The end of the last hour of the 48 that brings at least 0.1 cm; null when none does")


class SkiSnowfallResponse(BaseModel):
    """The snowfall forecast of every ski area, in one answer."""

    status: Literal["ok", "pending", "not_configured"] = Field(
        description="`ok` once read; `pending` before the first read (the areas are listed, their snow is null); `not_configured` when "
        "the instance has neither the gateway nor a self-hosted Open-Meteo"
    )
    generated_utc: Optional[int] = Field(description="When the last read ended (Unix seconds); null before the first")
    generated_at: Optional[str] = Field(description="The same time, ISO 8601 UTC")
    stale: bool = Field(description="True when the newest reading is more than 3 hours old")
    hours: int = Field(description="The hours summed by `snowfall_48h_cm` (48)")
    count: int = Field(description="The number of ski areas")
    read_count: int = Field(description="The number of ski areas that have a reading")
    areas: list[SkiAreaSnowfall] = Field(description="Every ski area of `GET /v1/ski/areas`, in its order")
    sources: dict[str, str] = Field(description="The credit of each source that gave a reading in this answer")
    derived: list[str] = Field(description="The fields worked out by Vigie from the source's hourly snow")
    note: str
    attribution: str
