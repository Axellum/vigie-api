"""The fog a ground station near a place measures now (``measured_fog`` of ``GET /v1/point``, ADR 0123)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class MeasuredFog(BaseModel):
    """The visibility the nearest usable station measures. A measure at the station, not a forecast, and not what the place itself sees."""

    status: Literal["fog", "no_fog", "precipitation", "no_measure", "unavailable"] = Field(
        description="`fog`: the station measures a visibility under `fog_below_m` in humid air, without rain or snow; `no_fog`: it measures "
        "`fog_below_m` or more; `precipitation`: under `fog_below_m` while rain or snow falls, which hides the cause; `no_measure`: no "
        "station usable for this place (none near enough, at a near enough altitude, recent enough and coherent), which says nothing "
        "about fog; `unavailable`: the stations could not be read, which says nothing about fog either"
    )
    station_id: Optional[str] = Field(None, description="Météo-France 8-digit station code; null without a usable station")
    station_name: Optional[str] = Field(None, description="the station's usual name (`POSTES_MF.csv`); null when the file does not hold it")
    station_alt_m: Optional[int] = Field(None, description="altitude of the station (m)")
    station_lat: Optional[float] = Field(None, description="latitude of the station")
    station_lon: Optional[float] = Field(None, description="longitude of the station")
    distance_km: Optional[float] = Field(
        None,
        description="Ours: distance from the position asked to the station. A client that asked for a node of a grid works out its own from "
        "`station_lat` and `station_lon`",
    )
    visibility_m: Optional[int] = Field(None, description="the visibility the station measured (`vv`, m); 100 is the lowest value it can give")
    measured_utc: Optional[int] = Field(None, description="when it was measured, UTC epoch seconds")
    stale: bool = Field(False, description="the measure comes from a copy that could not be refreshed")
    fog_below_m: int = Field(description="Ours: the visibility under which it is called fog (the usual definition, 1 km)")
    max_distance_km: float = Field(description="Ours: a station farther than this is not used")
    max_altitude_gap_m: int = Field(description="Ours: a station higher or lower than the place by more than this is not used")
    max_age_minutes: int = Field(description="Ours: a measure older than this is not used; do not show one that has become older")
    derived: list[str]
    attribution: str
