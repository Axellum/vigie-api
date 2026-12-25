"""Pydantic models of the precomputed snow summary for every ski area (``GET /v1/ski/snow-summary``)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.beaches import LiftKinds

SnowModelStatus = Literal["available", "outside_coverage", "unavailable"]


class SkiAreaSnowSummary(BaseModel):
    """Snow model depth summary, snowline, vertical snow-fill ratio and cached fresh snow for one ski area."""

    id: str = Field(description="The ski area's identifier, as `GET /v1/ski/areas`")
    name: str
    lat: float
    lon: float
    country: str = Field(description="ISO 3166-1 alpha-2 country code")
    foot_m: Optional[int] = Field(None, description="Lowest lift station elevation (m), or null when unknown")
    top_m: Optional[int] = Field(None, description="Highest lift station elevation (m), or null when unknown")
    lifts: int = Field(description="Number of lifts in service inside the area")
    lift_kinds: LiftKinds
    massif_code: Optional[int] = Field(
        None,
        description="Number of the Météo-France avalanche-bulletin massif containing `(lat, lon)`, matched offline; null outside the 35 massifs",
    )
    massif_name: Optional[str] = Field(
        None,
        description="Name of the Météo-France massif containing `(lat, lon)`; null outside the 35 massifs",
    )
    snow_model_status: SnowModelStatus = Field(
        description="`available` when Météo-France's flat-ground snow model covers both `foot_m` and `top_m`, `outside_coverage` outside the "
        "35 French massifs, `unavailable` when the model day has not been loaded or the area's heights are missing or outside the model bounds"
    )
    foot_depth_cm: Optional[int] = Field(
        None, ge=0, description="Flat-ground snow depth at `foot_m` (cm) from Météo-France's massif model; null unless `snow_model_status` is `available`"
    )
    top_depth_cm: Optional[int] = Field(
        None, ge=0, description="Flat-ground snow depth at `top_m` (cm) from Météo-France's massif model; null unless `snow_model_status` is `available`"
    )
    snowline_m: Optional[int] = Field(
        None,
        description="Lowest modelled elevation (m) with snow depth > 0 between `foot_m` and `top_m` (at 300 m model resolution); null when bare rock or not `available`",
    )
    snow_fill_ratio: Optional[float] = Field(
        None,
        ge=0.0,
        le=1.0,
        description="Vertical snow-covered fraction between `foot_m` and `top_m` (`0.0` for bare rock, `0.05..1.0` when snow reaches at least `top_m`); null unless `available`",
    )
    snowfall_24h_cm: Optional[float] = Field(
        None, description="Cached 24-hour snowfall forecast at the top of the ski area (cm) from `GET /v1/ski/snowfall`; null when not ready"
    )
    snowfall_48h_cm: Optional[float] = Field(
        None, description="Cached 48-hour snowfall forecast at the top of the ski area (cm) from `GET /v1/ski/snowfall`; null when not ready"
    )
    snowfall_read_utc: Optional[int] = Field(
        None, description="When that forecast was read (Unix seconds): its 24 and 48 hours start then. Past 24 hours it is no longer given"
    )


class SkiSnowSummaryResponse(BaseModel):
    """Snow summary for every ski area of the catalogue, served pre-serialized."""

    status: Literal["ok"] = Field(description="Always `ok`; per-area model availability is reported in `areas[].snow_model_status`")
    generated_utc: int = Field(description="When this summary payload was built (Unix seconds)")
    generated_at: str = Field(description="The same time, ISO 8601 UTC")
    model_date: Optional[str] = Field(
        None, description="Date of Météo-France's snow model run (`YYYY-MM-DD`); null when the snow model has not been read yet"
    )
    osm_data_utc: str = Field(description="Date of the OpenStreetMap data the ski-area catalogue was built from (UTC)")
    ign_read_utc: str = Field(description="Date when IGN BD TOPO lifts were read to build the French catalogue (UTC)")
    count: int = Field(description="Number of ski areas in `areas`")
    areas: list[SkiAreaSnowSummary] = Field(description="Every ski area of `GET /v1/ski/areas`, in catalogue order")
    derived: list[str] = Field(description="Fields derived by Vigie from the massif geometries, snow model, and snowfall forecast")
    attribution: str
    note: str
