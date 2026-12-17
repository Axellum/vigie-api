"""The forecast rain for a map (``GET /v1/rain/field``): AROME and ARPEGE 1-hour accumulation overlays (ADR 0041)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class RainFieldFrame(BaseModel):
    """One forecast step of a grid: 1-hour accumulated precipitation ending at ``valid_utc``."""

    stamp: str = Field(description="image identifier (`valid`-`run`, `YYYYMMDDHH-YYYYMMDDHH`)")
    valid_utc: int = Field(description="end of the 1-hour accumulation period, UTC epoch seconds")
    valid_at: str = Field(description="`valid_utc` as an ISO 8601 date-time (UTC)")
    lead_hours: int = Field(description="forecast lead time in hours from `base_utc` (every hour from 1 to 48 for `france`; every 3 hours for `europe` and `world`, the first one being the step in progress, so its lead may be 0 or negative)")
    url: str = Field(description="path of the RGBA PNG overlay on this API (immutable)")
    size_bytes: int = Field(description="size of the PNG in bytes")


class RainFieldLevel(BaseModel):
    """One geographical grid (world, Europe or France) with its forecast lead frames."""

    id: Literal["world", "europe", "france"] = Field(
        description="`world` (ARPEGE 0.25, every 3 hours), `europe` (ARPEGE 0.1, every 3 hours), `france` (AROME 0.025, every hour)"
    )
    model: Literal["ARPEGE", "AROME"]
    bounds: list[float] = Field(
        description="`[west, south, east, north]` in degrees; image rows are linearly spaced in Web Mercator Y"
    )
    width: int = Field(description="image width in pixels, west to east")
    height: int = Field(description="image height in pixels, north to south")
    min_zoom: float = Field(description="map zoom from which this grid should be preferred over coarser grids")
    run_utc: int = Field(description="time of the model's run, UTC epoch seconds (the date of the data)")
    run_at: str = Field(description="`run_utc` as an ISO 8601 date-time (UTC)")
    frames: list[RainFieldFrame] = Field(description="available forecast frames, earliest lead first")


class RainFieldLegendClass(BaseModel):
    """One precipitation intensity class of the RGBA overlays: from ``min_mm_h`` to the next class."""

    min_mm_h: float = Field(description="1-hour precipitation rate at which the class starts (mm/h)")
    color: str = Field(description="`#rrggbb` colour of the class in the PNG overlays")
    alpha: float = Field(description="opacity of the class in the PNG overlays, 0 to 1")


class RainFieldQuarterFrame(BaseModel):
    """One step of 15 minutes of the AROME-PI forecast: the rain of the quarter of an hour that ends at ``valid_utc``, as an hourly rate."""

    stamp: str = Field(description="image identifier (`valid`-`run`, `YYYYMMDDHHMM-YYYYMMDDHH`)")
    valid_utc: int = Field(description="end of the 15-minute period, UTC epoch seconds")
    valid_at: str = Field(description="`valid_utc` as an ISO 8601 date-time (UTC)")
    url: str = Field(description="path of the RGBA PNG overlay on this API (immutable)")
    size_bytes: int = Field(description="size of the PNG in bytes")


class RainFieldNowcast(BaseModel):
    """The rain of the next six hours every 15 minutes, from AROME-PI (metropolitan France and Corsica only)."""

    id: Literal["france_pi"] = "france_pi"
    model: Literal["AROME-PI"] = "AROME-PI"
    step_minutes: int = Field(15, description="minutes between two frames")
    bounds: list[float] = Field(description="`[west, south, east, north]` in degrees; image rows are linearly spaced in Web Mercator Y")
    width: int
    height: int
    min_zoom: float = Field(description="map zoom from which this grid should be preferred over the one-hour `france` grid")
    run_utc: int = Field(description="time of the model's run, UTC epoch seconds (the date of the data)")
    run_at: str = Field(description="`run_utc` as an ISO 8601 date-time (UTC)")
    frames: list[RainFieldQuarterFrame] = Field(description="from the quarter of an hour in progress to six hours later, earliest first")
    note: str


class RainFieldMap(BaseModel):
    status: Literal["ok", "not_configured", "unavailable"] = Field(
        description="`not_configured`: no Météo-France key on this instance (or `VIGIE_RAIN_FIELD=0`); "
        "`unavailable`: the portal could not be read and nothing is held"
    )
    base_utc: Optional[int] = Field(None, description="reference UTC hour (`lead_hours` is measured from this hour)")
    base_at: Optional[str] = Field(None, description="`base_utc` as an ISO 8601 date-time (UTC)")
    stale: bool = Field(False, description="the portal failed: an earlier answer is served")
    complete: bool = Field(
        True,
        description="every grid has every step of its run: false while the frames are still being made (a first read after a quiet "
        "while, or a new run), so that a client asks again in a minute or so instead of keeping this short list for long",
    )
    projection: Literal["mercator"] = Field(
        "mercator",
        description="image rows are linearly spaced in Web Mercator Y over `bounds` (ready for a MapLibre `image` source)",
    )
    levels: list[RainFieldLevel] = Field(
        default_factory=list, description="from widest (`world`) to finest (`france`); a grid that failed is left out"
    )
    legend: list[RainFieldLegendClass] = Field(
        default_factory=list, description="intensity classes, weakest first (transparent below 0.1 mm/h and outside grid)"
    )
    nowcast: Optional[RainFieldNowcast] = Field(
        None,
        description="the rain every 15 minutes up to six hours from AROME-PI over metropolitan France and Corsica, in the same colours and classes "
        "(mm/h); null when it is off or could not be read. Added by ADR 0062: a client that does not know it ignores it",
    )
    licence: str
    attribution: Optional[str] = None
    note: str
