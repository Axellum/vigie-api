"""The model of ``GET /v1/towns/weather`` (ADR 0052): the schema of the documentation, the answer itself is served already serialized."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class TownsWeatherResponse(BaseModel):
    """The conditions now of a fixed list of towns, one row per town (``fields`` names the columns)."""

    status: Literal["ok", "pending", "not_configured"] = Field(
        description="`ok` once read; `pending` before the first read (the towns are listed, their weather is null); `not_configured` "
        "when the instance has neither the gateway nor a self-hosted Open-Meteo"
    )
    generated_utc: Optional[int] = Field(description="When the last read ended (Unix seconds); null before the first")
    generated_at: Optional[str] = Field(description="The same time, ISO 8601 UTC")
    stale: bool = Field(description="True when the newest reading is more than 30 minutes old (a read of the towns was missed)")
    count: int = Field(description="The number of towns (rows)")
    read_count: int = Field(description="The number of towns that have a reading")
    grid_deg: float = Field(description="The step of the weather grid: a town is read at the node it falls in")
    fields: list[str] = Field(
        description="The columns of each row: id, name, name_fr, country, lat, lon, population, then source, time_utc, temp_c, "
        "weather_code, is_day, wind_kmh, wind_dir_deg, gust_kmh, rain_1h_mm, rain_3h_mm (a column is only ever added at the end)"
    )
    units: dict[str, str] = Field(description="The unit of each column that has one")
    sources: dict[str, str] = Field(description="The credit of each source that gave a reading in this answer (`meteofrance`, `open-meteo`)")
    towns: list[list[Any]] = Field(description="One row per town, largest population first; a value the source did not give is null")
    note: str
    attribution: str
