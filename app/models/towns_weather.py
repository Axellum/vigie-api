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
    stale: bool = Field(
        description="True when the NEWEST reading is more than an hour old (a read of the towns was missed). A batch that keeps failing "
        "does not make this true while the other batches are read: its towns keep their reading through one missed read and their "
        "weather is null from the second (a reading more than an hour older than the read that made the answer, ADR 0093). Read "
        "the `time_utc` of each town for its own age, and `oldest_time_utc` for the oldest"
    )
    oldest_time_utc: Optional[int] = Field(
        description="The oldest `time_utc` of the rows (Unix seconds), the time of the town that has gone longest without a new reading; "
        "null when no town has a reading (a reading too old to be served counts as none, ADR 0093). A time, not an age: it only moves "
        "when a read changes a reading, so the answer and its entity tag do not change with the clock. The age is the time now minus this"
    )
    count: int = Field(description="The number of rows (the towns, the beaches and the ski areas)")
    read_count: int = Field(
        description="The number of towns (rows) that have a reading: two towns of one node of the grid share a reading and both count. "
        "Not the number of readings, which is smaller (`towns_weather.read` of `GET /v1/health`, one per node and source)"
    )
    grid_deg: float = Field(description="The step of the weather grid: a town is read at the node it falls in")
    fields: list[str] = Field(
        description="The columns of each row: id, name, name_fr, country, lat, lon, population, then source, time_utc, temp_c, "
        "weather_code, is_day, wind_kmh, wind_dir_deg, gust_kmh, rain_1h_mm, rain_3h_mm, then grid_lat and grid_lon, the node of the "
        "weather grid (`grid_deg`) the town is read at, exactly as it was asked of the instance, then kind (`town`, `beach` or `ski_area`) "
        "and place_id (the identifier of a beach or a ski area in `GET /v1/beaches` or `GET /v1/ski/areas`, null for a town; ADR 0095). "
        "A column is only ever added at the end"
    )
    units: dict[str, str] = Field(description="The unit of each column that has one")
    sources: dict[str, str] = Field(description="The credit of each source that gave a reading in this answer (`meteofrance`, `open-meteo`)")
    towns: list[list[Any]] = Field(
        description="One row per town, largest population first, then the beaches and the ski areas of France (`kind`); a value the "
        "source did not give is null"
    )
    note: str
    attribution: str
