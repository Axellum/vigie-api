"""The lightning that Météo-France's AROME model forecasts around a point in France, hour by hour (ADR 0055)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

StormLevel = Literal["none", "possible", "likely", "strong"]


class StormHour(BaseModel):
    """What AROME forecasts for the hour that ends at `to_utc`."""

    to_utc: int = Field(description="end of the hour, UTC seconds (the hour runs from `to_utc - 3600`)")
    lightning_per_100km2: float = Field(
        ge=0.0,
        description="lightning strikes the model forecasts in the hour, per 100 km2: the largest value of the area around the point "
        "(`Storms.area_km`), AROME's lightning strike density cumulated over the hour (per km2) times 100",
    )
    level: StormLevel = Field(description="`possible` from 0.1, `likely` from 1, `strong` from 5 strikes per 100 km2 in the hour (our thresholds, not Météo-France's; see ADR 0055)")


class StormSpan(BaseModel):
    """The hours of the next 24 that reach `possible`, worked out by this API from `hours`."""

    from_utc: int = Field(description="start of the first hour at `possible` or above, UTC seconds")
    to_utc: int = Field(description="end of the last hour at `possible` or above, UTC seconds (hours under it in between are inside the span)")
    peak_to_utc: int = Field(description="end of the first hour that reaches `peak_per_100km2`")
    peak_per_100km2: float = Field(ge=0.0)
    level: StormLevel = Field(description="the level of the peak")


class Storms(BaseModel):
    """The lightning of the next hours (up to 48) around the point, from the last run of AROME that covers the next 24. Informative only: never part of
    `local_alert_level`, never an official warning (those are `nearby_hazards`; the thunderstorm warnings of Météo-France are there)."""

    source_model: str = Field(default="meteofrance-arome")
    run_utc: int = Field(description="start of the model run, UTC seconds (a run every 3 hours, published 2 to 4 hours later); the oldest one when an hour the last run did not give is kept from the run before")
    area_km: int = Field(
        description="the size of the square around the point whose largest value is given, about (the model's grid read in blocks of 0.1 degree, "
        "the block of the point and its eight neighbours)"
    )
    hours: list[StormHour] = Field(description="the hours that are not entirely past, soonest first; empty in the compact profile, ask `compact=false`")
    next_24h: Optional[StormSpan] = Field(
        None, description="the hours of the next 24 at `possible` or above; null when none is (the model forecasts no lightning around the point)"
    )
    next_24h_until_utc: Optional[int] = Field(
        None,
        description="until when every hour is known, when one of the next 24 is missing (the run held ends before, or an hour could not be read): past it, "
        "`next_24h` null says nothing. Absent when the 24 hours are covered",
    )
    derived: list[str] = Field(
        default_factory=lambda: ["lightning_per_100km2", "level", "next_24h"],
        description="the fields worked out by this API: the unit (per 100 km2 instead of per km2), the largest value of the area, the levels",
    )
    attribution: str
    note: str = Field(description="what this is and is not")

    @model_serializer(mode="wrap")
    def _until_only_when_short(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        data = handler(self)
        if isinstance(data, dict) and self.next_24h_until_utc is None:
            data.pop("next_24h_until_utc", None)
        return data
