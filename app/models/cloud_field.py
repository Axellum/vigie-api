"""The forecast clouds for a map (``GET /v1/cloud/field``): AROME's low, medium and high cloud cover, one image an hour (ADR 0062)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class CloudFieldFrame(BaseModel):
    """One hour of the forecast: the cloud cover of the three layers at ``valid_utc``."""

    stamp: str = Field(description="image identifier (`valid`-`run`, `YYYYMMDDHH-YYYYMMDDHH`)")
    valid_utc: int = Field(description="the hour the cloud cover is forecast for, UTC epoch seconds")
    valid_at: str = Field(description="`valid_utc` as an ISO 8601 date-time (UTC)")
    lead_hours: int = Field(description="hours from `base_utc`")
    url: str = Field(description="path of the RGBA PNG on this API (immutable: a new hour or run has a new path)")
    size_bytes: int = Field(description="size of the PNG in bytes")


class CloudFieldLevel(BaseModel):
    """One geographical grid with its hourly frames."""

    id: Literal["france"] = Field(description="`france` (AROME 0.025 degree, served every 2nd node)")
    model: Literal["AROME"]
    bounds: list[float] = Field(description="`[west, south, east, north]` in degrees; image rows are linearly spaced in Web Mercator Y")
    width: int = Field(description="image width in pixels, west to east")
    height: int = Field(description="image height in pixels, north to south")
    min_zoom: float = Field(description="map zoom from which this grid is worth loading")
    run_utc: int = Field(description="time of the model's run, UTC epoch seconds (the date of the data)")
    run_at: str = Field(description="`run_utc` as an ISO 8601 date-time (UTC)")
    frames: list[CloudFieldFrame] = Field(
        description="every hour from the hour nearest to now to 48 hours later (less what the run lacks), earliest first"
    )


class CloudFieldLayers(BaseModel):
    """What the channels of the images hold."""

    red: Literal["low"] = "low"
    green: Literal["medium"] = "medium"
    blue: Literal["high"] = "high"
    alpha: Literal["model_domain"] = Field("model_domain", description="255 where the model has a value, 0 outside its domain")
    scale: str = Field("value_percent = byte / 255 * 100", description="how to read the cloud cover of a layer from the byte of its channel")


class CloudFieldMap(BaseModel):
    status: Literal["ok", "not_configured", "unavailable"] = Field(
        description="`not_configured`: no Météo-France key on this instance (or `VIGIE_CLOUD_FIELD=0`); "
        "`unavailable`: the portal could not be read and nothing is held"
    )
    base_utc: Optional[int] = Field(None, description="reference UTC hour (`lead_hours` is measured from this hour)")
    base_at: Optional[str] = Field(None, description="`base_utc` as an ISO 8601 date-time (UTC)")
    stale: bool = Field(False, description="the portal failed: an earlier answer is served")
    complete: bool = Field(
        True,
        description="the grid has every step of its run: false while the frames are still being made (a first read after a quiet "
        "while, or a new run), so that a client asks again in a minute or so instead of keeping this short list for long",
    )
    projection: Literal["mercator"] = Field("mercator", description="image rows are linearly spaced in Web Mercator Y over `bounds`")
    layers: CloudFieldLayers = Field(default_factory=CloudFieldLayers)
    levels: list[CloudFieldLevel] = Field(default_factory=list, description="only `france` (AROME) for now")
    licence: str
    attribution: Optional[str] = None
    note: str
