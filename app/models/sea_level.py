"""The sea level measured now by the tide gauges of other countries' national services (``GET /v1/stations/sea-level``, ADR 0072)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.stations import StationNetworkStatus


class SeaLevelGauge(BaseModel):
    """One tide gauge and the latest water level it measured, as its national service publishes it."""

    id: str = Field(description="the country and the service's own code of the gauge (`DK-30336`)")
    source: str = Field(description="the network that measured it, as a credit key (`networks` names them)")
    name: Optional[str] = Field(None, description="the gauge's name in the service's own list; null when not named")
    lat: float = Field(description="as the service gives it")
    lon: float = Field(description="as the service gives it")
    measured_utc: int = Field(description="validity timestamp of the measure, UTC")
    age_minutes: int = Field(description="minutes since the measure, never below 0")
    level_m: float = Field(
        description="the water level measured, in metres (converted from the service's cm or mm), against `datum`: levels against "
        "different references cannot be compared with each other"
    )
    datum: str = Field(
        description="the reference the service measures the level from, as it names it: `DVR90` (the Danish Vertical Reference "
        "1990), `theoretical mean water (FMI)` (FMI's estimate of the long-term mean sea level of each place), `mean sea level "
        "(Kartverket)`, `mean sea level (NOAA CO-OPS)` (each service's own mean, over its own years)"
    )
    predicted_m: Optional[float] = Field(
        None,
        description="the service's own predicted tide for the same time, against the same `datum`, in metres; null when the service "
        "publishes none with its measures (Denmark, Finland, the United States)",
    )
    surge_m: Optional[float] = Field(
        None,
        description="`level_m` minus `predicted_m`, calculated by Vigie: the part of the level the tide does not explain (wind, air "
        "pressure, river flow), when the prediction is right; null without `predicted_m`",
    )


class SeaLevelMap(BaseModel):
    """The sea level measured now by every tide gauge of a box, of the networks of other countries."""

    status: Literal["ok", "not_configured", "unavailable"] = Field(
        description="`ok`: at least one network was read (the list may be empty: no gauge of the box measured within "
        "`max_age_hours`); `not_configured`: this instance reads no network; `unavailable`: no network gave anything and nothing is cached"
    )
    bbox: list[float] = Field(description="the box asked, `west,south,east,north`")
    count: int
    measured_utc: Optional[int] = Field(None, description="the newest measure of the list, UTC")
    stale: bool = Field(False, description="some measures come from a cache that could not be refreshed")
    max_age_hours: float
    gauges: list[SeaLevelGauge] = Field(description="by network, then by id")
    networks: list[StationNetworkStatus] = Field(default_factory=list, description="every network this instance knows, and how it answered")
    note: str
    derived: list[str]
    licence: str = Field(description="the licences of the networks credited in `attribution`")
    attribution: str
