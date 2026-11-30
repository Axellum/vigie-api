"""Models of the rain soon (``GET /v1/rain/soon``, ADR 0063): when the rain of the next minutes starts and stops at many places.

Made for the engines that tell people "rain in 12 minutes" at their saved places (the alerts of the Vigie app): one request for
up to ``RAIN_SOON_MAX`` places, the rain of the next hour only, read from the same sources and caches as ``rain_nowcast`` of
``GET /v1/point``, with no weather around it.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

RAIN_SOON_MAX = 100

RainSoonStatus = Literal["ok", "outside", "unknown"]
RainSoonSource = Literal["meteofrance_piaf", "meteofrance_radar_nowcast"]


class RainSoonPlace(BaseModel):
    """The rain of the next minutes at one place."""

    lat: float = Field(description="The latitude asked, rounded to 4 decimals")
    lon: float = Field(description="The longitude asked, rounded to 4 decimals")
    status: RainSoonStatus = Field(
        description=(
            "`ok`: the steps were read. `outside`: no rain of the next minutes is read here (only metropolitan France and Corsica, "
            "Martinique and Guadeloupe have one). `unknown`: the place is covered but its rain could not be read now (source "
            "down, run too old, not configured, or the instance's ceiling of points reached): then every other field is null or "
            "empty, and no rain is not to be read as 'dry'"
        )
    )
    source: Optional[RainSoonSource] = Field(
        default=None,
        description=(
            "`meteofrance_piaf`: Météo-France's PIAF nowcast (metropolitan France and Corsica); `meteofrance_radar_nowcast`: "
            "Météo-France's radar extended by Vigie (Martinique and Guadeloupe, ADR 0050); null unless `ok`"
        ),
    )
    start_utc: Optional[int] = Field(
        default=None,
        description=(
            "Start of the first 5-minute step (UTC epoch seconds): the current 5-minute boundary with PIAF, the end of the latest "
            "radar image in the Antilles (then it may be a few minutes before `generated_utc`)"
        ),
    )
    interval_minutes: Optional[int] = Field(default=None, description="5 when `ok`")
    horizon_minutes: Optional[int] = Field(default=None, description="How long the steps cover from `start_utc`: 60 with PIAF, 30 in the Antilles")
    rate_5m_mm_h: list[float] = Field(default_factory=list, description="The rain rate of each 5-minute step (mm/h), as the source gave it, oldest first")
    max_mm_h: Optional[float] = Field(default=None, description="The highest rate of the steps not yet over")
    wet_now: Optional[bool] = Field(
        default=None, description="Whether the step holding `generated_utc` is wet (its rate is above `wet_rate_mm_h` of the answer)"
    )
    rain_starts_utc: Optional[int] = Field(
        default=None,
        description=(
            "Start of the first wet step among the steps not yet over (the start of the current step when `wet_now`); null when no "
            "step ahead is wet"
        ),
    )
    rain_ends_utc: Optional[int] = Field(
        default=None,
        description=(
            "End of the run of wet steps that starts at `rain_starts_utc` (the start of the first dry step after it); null when there "
            "is no rain ahead, or when it lasts to the end of the horizon"
        ),
    )


class RainSoonResponse(BaseModel):
    generated_utc: int = Field(description="When the answer was made (UTC epoch seconds): `wet_now` is read at this time")
    count: int
    wet_rate_mm_h: float = Field(
        description=(
            "A 5-minute step is wet when its rate is above this. A step this wet alone makes its quarter of an hour at least 0.06 mm "
            "(rounded to 0.01 mm), above 0.05 mm, the threshold of `rain_expected_60m` of `GET /v1/point`: a wet step is never in a "
            "quarter of an hour that `/v1/point` calls dry"
        )
    )
    places: list[RainSoonPlace] = Field(description="One per place asked, in the order asked")
    derived: list[str] = Field(description="The fields calculated by Vigie from the steps of the source")
    note: str
    attribution: Optional[str] = Field(default=None, description="The credits of the sources read; null when no place was read")
