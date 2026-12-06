"""Models of the gusts and hail soon (``GET /v1/gusts-hail/soon``, ADR 0075): the strong gusts and the hail of the next hours at many places.

Made for the engines that tell people "gusts of 85 km/h around 15:30" or "hail possible around 16:00" at their saved places (the alerts of
the Vigie app): one request for up to ``GUST_HAIL_SOON_MAX`` places, the 15-minute steps of Météo-France's AROME-PI model only, read from
the same gateway and cache as ``short_term`` of ``GET /v1/point``, with no weather around them.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.shortterm import HailLevel

GUST_HAIL_SOON_MAX = 100

GustHailSoonStatus = Literal["ok", "outside", "unknown"]
GustHailSoonSource = Literal["meteofrance_shortterm"]


class GustHailSoonPlace(BaseModel):
    """The gusts and the hail of the next hours at one place, by 15 minutes."""

    lat: float = Field(description="The latitude asked, rounded to 4 decimals")
    lon: float = Field(description="The longitude asked, rounded to 4 decimals")
    status: GustHailSoonStatus = Field(
        description=(
            "`ok`: the steps were read. `outside`: AROME-PI does not cover the place (only metropolitan France and Corsica). "
            "`unknown`: the place is covered but its steps could not be read now (gateway down, every step of its run already past, "
            "not configured, or the instance's ceiling of points reached): then every other field is null or empty, and no gust is "
            "not to be read as 'calm'"
        )
    )
    source: Optional[GustHailSoonSource] = Field(
        default=None,
        description="`meteofrance_shortterm`: Météo-France's AROME-PI model, read by the vigie-meteo gateway; null unless `ok`",
    )
    run_utc: Optional[int] = Field(
        default=None,
        description=(
            "Start of the model run read (UTC epoch seconds). A run is made every hour and published about 20 minutes later: a client "
            "decides how old a run it still uses (the steps already past are left out here)"
        ),
    )
    interval_minutes: Optional[int] = Field(default=None, description="15 when `ok`: each step is the 15 minutes that end at its time")
    horizon_minutes: Optional[int] = Field(default=None, description="From the time of the answer to the end of the last step")
    step_end_utc: list[int] = Field(
        default_factory=list, description="The end of each step not yet past (UTC epoch seconds), soonest first; the step covers the 15 minutes before"
    )
    gust_kmh: list[int] = Field(
        default_factory=list,
        description="The strongest gust of each step at 10 m (km/h), the strongest of a block of about 4 x 3 km around the place",
    )
    hail_kg_m2: list[float] = Field(
        default_factory=list,
        description=(
            "AROME's hail diagnostic of each step (kg/m2, the maximum of the 15 minutes and of the block): from `hail_small_kg_m2` of "
            "the answer the model forecasts small hail, from `hail_kg_m2` hail"
        ),
    )
    rain_mm: list[Optional[float]] = Field(
        default_factory=list,
        description=(
            "AROME-PI precipitation of each step (mm, rain and melted snow), the mean of the block of about 4 x 3 km "
            "around the place; null entries when the gateway's run does not carry it yet, empty unless `ok`"
        ),
    )
    gust_max_kmh: Optional[int] = Field(default=None, description="The strongest gust of the steps")
    gust_max_at_utc: Optional[int] = Field(default=None, description="End of the first step that reaches `gust_max_kmh`")
    hail_level: Optional[HailLevel] = Field(
        default=None, description="`small_hail` from `hail_small_kg_m2`, `hail` from `hail_kg_m2` (Météo-France's thresholds), else `none`"
    )
    hail_max_kg_m2: Optional[float] = Field(default=None, description="The highest hail diagnostic of the steps")
    hail_first_at_utc: Optional[int] = Field(default=None, description="End of the first step at or above `hail_small_kg_m2`; null when none")


class GustHailSoonResponse(BaseModel):
    generated_utc: int = Field(description="When the answer was made (UTC epoch seconds): the steps that ended before are left out")
    count: int
    hail_small_kg_m2: float = Field(description="The hail diagnostic from which Météo-France's model forecasts small hail")
    hail_kg_m2: float = Field(description="The hail diagnostic from which Météo-France's model forecasts hail")
    places: list[GustHailSoonPlace] = Field(description="One per place asked, in the order asked")
    derived: list[str] = Field(description="The fields calculated by Vigie from the steps of the source")
    note: str
    attribution: Optional[str] = Field(default=None, description="The credits of the source read; null when no place was read")
