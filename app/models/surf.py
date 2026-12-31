"""Models of the surf forecast (``GET /v1/surf/spots``, ``GET /v1/surf/spots/{spot_id}``, ``GET /v1/surf/overview``).

The swell and the wind are the providers' (Météo-France's MFWAM through Open-Meteo; the wind of the weather of the place, then Open-Meteo's, ADR 0152); the tide is computed by
Vigie (FES2022b, as ``GET /v1/tides``). Everything else is worked out by Vigie and named in ``derived``: the facing of a spot and its
unobstructed open-water sectors (from the OpenStreetMap coastline and harbour breakwaters over 20 km), the seafloor category (from
SHOM Natures de fond at 1/50 000, where mapped), the wind relative to the coast, the swell's angle to the beach and whether the
primary swell arrives from outside the open-water sectors, its power, the tide stage, the rating and the best slot. The rating is a
rule of ours with its thresholds in ``rules``; it does not know the spot.

At eight spots the height of the whole sea can be multiplied by a factor found against a wave buoy, only when asked
(``correction``, ADR 0023); nothing else is changed.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

SURF_LIMITS = (
    "The swell is Météo-France's MFWAM wave model on its grid of about 8 km, computed every 3 hours (Open-Meteo gives it every "
    "hour): it does not see the sandbanks, the reefs, the jetties or nearshore wave refraction, and the waves on the beach can be "
    "much smaller or larger. `open_water_sectors` and `swell_sheltered` are straight-line geometric visibility over 20 km against "
    "OpenStreetMap coastlines and breakwaters, not a wave-refraction model. `bottom` comes from SHOM's 1/50 000 seafloor survey "
    "(where mapped, not for navigation). The wind is a forecast at 10 m. The tide is computed from a global model and can be an "
    "hour late or more inside a bay. The facing of a spot is worked out from the OpenStreetMap coastline. The rating is Vigie's "
    "own rule: a few thresholds, given in `rules`; it knows neither the spot nor the surfer."
)
SURF_DISCLAIMER = (
    "Not for safety and not for navigation: look at the sea on the spot, the flags and the lifeguards before going in."
)

Criterion = Literal["swell_height", "swell_period", "swell_direction", "wind", "tide"]
TidePreference = Literal["low", "mid", "high", "any"]


class SpotEvidence(BaseModel):
    """What makes the place a spot: an OpenStreetMap surf element or school, or an oceanic GIP Littoral beach."""

    osm: Optional[str] = Field(default=None, description="OpenStreetMap element, `node/1`, `way/2` or `relation/3`")
    source: Optional[str] = Field(
        default=None, description="External dataset identifier when the evidence does not come from OpenStreetMap (e.g. `gip_littoral`)"
    )
    id: Optional[str] = Field(default=None, description="Identifier of the record in that dataset")
    name: Optional[str] = None
    kind: Literal["spot", "school", "beach"]


class SurfSpot(BaseModel):
    id: str
    name: str = Field(
        description="The name OpenStreetMap gives the spot or its beach; when `osm_name` is set, Vigie's correction of a misspelling"
    )
    osm_name: Optional[str] = Field(
        default=None,
        description="The name as OpenStreetMap writes it, when Vigie corrected it (`tools/surf-spot-corrections.json`); null otherwise",
    )
    place: Optional[str] = Field(
        default=None, description="The nearest city, town or village OpenStreetMap names, else a suburb within 2 km (ours)"
    )
    lat: float
    lon: float
    facing_deg: int = Field(description="Direction from the beach to the open sea, degrees from north (ours, from the coastline)")
    open_water_sectors: Optional[list[list[int]]] = Field(
        default=None,
        description="Azimuth intervals `[start_deg, end_deg]` (wrapping through 0) with unobstructed water for at least 20 km against "
        "OpenStreetMap coastlines and breakwaters (ours)",
    )
    open_water_width_deg: Optional[int] = Field(
        default=None, description="Total angular width in degrees covered by `open_water_sectors` (ours, 0 to 360)"
    )
    beach_surface: Optional[str] = Field(default=None, description="The `surface` tag of the beach (what the beach is made of)")
    bottom: Optional[str] = Field(
        default=None,
        description="Nearshore seafloor category (`sand`, `rock`, `gravel`, `mixed`, `mud`) from SHOM Natures de fond 1/50 000, else null",
    )
    seafloor_shom: Optional[list[str]] = Field(
        default=None, description="Raw SHOM seafloor codes (e.g. `['NFS']`, `['NFRoche']`) near the spot, null when unmapped"
    )
    lifeguarded: Optional[bool] = Field(
        default=None, description="True when listed as seasonally supervised (`plage_surveillee=Oui`) by GIP Littoral Nouvelle-Aquitaine, else null"
    )
    best_tide: Optional[Literal["low", "mid", "high", "any"]] = Field(default=None, description="Unknown (no open source)")
    best_swell_from_deg: Optional[int] = Field(default=None, description="Unknown (no open source)")
    osm: str
    evidence: list[SpotEvidence]


class SurfSpots(BaseModel):
    count: int
    built_utc: str
    spots: list[SurfSpot]
    derived: list[str]
    licence: str
    attribution: str


class Swell(BaseModel):
    height_m: Optional[float] = None
    period_s: Optional[float] = None
    from_deg: Optional[int] = Field(default=None, description="Where the waves come from, degrees from north")


class SurfWind(BaseModel):
    speed_kmh: Optional[float] = None
    gust_kmh: Optional[float] = Field(
        default=None, description="Strongest gust of the hour that starts at the `time_utc` of the hour, as in the hours of `/v1/point`"
    )
    from_deg: Optional[int] = None
    relative: Optional[Literal["offshore", "cross-shore", "onshore"]] = Field(
        default=None, description="Ours: from the land side within 45 degrees, from the sea side within 45 degrees, or across"
    )


class SurfTide(BaseModel):
    height_m: float = Field(description="Relative to the model's mean sea level (FES2022b, computed by Vigie)")
    trend: Literal["rising", "falling"] = Field(description="At the start of the hour: `turns_utc` says until when")
    turns_utc: Optional[int] = Field(
        default=None,
        description="The first high or low water after the start of the hour, to the minute: from then on the sea goes the other way. An hour "
        "read at its end, or kept a few minutes, may be past it",
    )
    stage: Optional[Literal["low", "mid", "high"]] = Field(
        default=None, description="Ours: the third of the range between the low and the high water around this hour"
    )


class SurfCriterionScore(BaseModel):
    name: Criterion
    value: Optional[float] = None
    unit: str
    points: Optional[int] = Field(default=None, description="null: the value or what it is compared with is unknown")
    max_points: int


class SurfRating(BaseModel):
    points: int
    out_of: int = Field(description="The most the criteria that could be scored can give")
    limited_by: Optional[Literal["wind"]] = Field(
        default=None,
        description="Ours: `wind` when a strong wind keeps `points` under the sum of the points of `criteria` (`rules.wind`); null otherwise",
    )
    criteria: list[SurfCriterionScore]
    unknown: list[Criterion] = Field(description="The criteria left out because a value is unknown")


class SurfCorrectionBuoy(BaseModel):
    id: str = Field(description="The CANDHIS code of the buoy the factor was found against")
    name: str
    distance_km: float = Field(description="From the spot to the buoy (calculated by Vigie)")


class SurfCorrection(BaseModel):
    """What was done to the height of the sea of this forecast (ADR 0023): never silent, whether the correction was applied or not."""

    applied: bool
    reason: Optional[Literal["not_asked", "not_calibrated", "other_cell", "cell_unknown"]] = Field(
        default=None,
        description=(
            "Why it was not applied: `not_asked` (the request did not ask and the instance does not apply it by default), `not_calibrated` (this spot "
            "did not meet the criterion of the measure, or has no buoy near, or no usable measure), `other_cell` (the model cell that answers is not the one "
            "the factor was found on), `cell_unknown` (the provider did not say which cell answered)"
        ),
    )
    field: str = Field(default="hours.waves.height_m", description="The one field the factor multiplies")
    factor: Optional[float] = Field(default=None, description="Multiplies the model's height of the sea; the same for every hour")
    buoy: Optional[SurfCorrectionBuoy] = None
    window: Optional[list[str]] = Field(default=None, description="First and last day (UTC) of the measure the factor was found on")
    held_out_gain: Optional[dict[str, float]] = Field(
        default=None,
        description=(
            "By forecast lead in days (1, 3, 5): the fall of the root mean square error of the height against the buoy, as a share, on data the factor "
            "was not fitted on (mean of the two directions of the cross-fit)"
        ),
    )
    left_as_modelled: list[str] = Field(default_factory=list, description="Fields the factor does not touch, because they were not measured against the buoy")
    note: Optional[str] = None
    measure: Optional[str] = Field(default=None, description="Where the measure is written down")
    attribution: Optional[str] = None


class SurfHour(BaseModel):
    time_utc: int
    daylight: Optional[bool] = None
    waves: Swell = Field(description="The whole sea state: significant height, mean period and direction")
    waves_model_height_m: Optional[float] = Field(
        default=None,
        description="The significant height of the whole sea state as the model gave it, when `correction.applied` (`waves.height_m` is then this times the factor); null otherwise",
    )
    swell: Swell = Field(description="The primary swell")
    secondary_swell: Swell
    wind_wave_height_m: Optional[float] = None
    swell_power_kw_m: Optional[float] = Field(
        default=None, description="Ours: deep-water power of the primary swell per metre of crest, 0.49 x height² x period"
    )
    swell_angle_deg: Optional[int] = Field(default=None, description="Ours: between where the swell comes from and the facing")
    swell_sheltered: Optional[bool] = Field(
        default=None,
        description="Ours: true when primary swell arrives outside `spot.open_water_sectors` (geometrically blocked within 20 km), "
        "false when exposed, null when sectors or swell direction are unknown",
    )
    secondary_swell_power_kw_m: Optional[float] = Field(
        default=None, description="Ours: deep-water power of the secondary swell per metre of crest, 0.49 x height² x period"
    )
    secondary_swell_angle_deg: Optional[int] = Field(
        default=None, description="Ours: between where the secondary swell comes from and the facing"
    )
    wind: SurfWind
    tide: Optional[SurfTide] = None
    rating: Optional[SurfRating] = None


class SurfSlot(BaseModel):
    time_utc: int
    rating: SurfRating


class SurfWindow(BaseModel):
    """A run of consecutive daylight hours where the rating reaches at least half of what could be scored."""

    start_utc: int = Field(description="First hour of the run (UTC)")
    end_utc: int = Field(description="Last hour of the run (UTC, the start of that hour)")
    hours: int = Field(description="Number of consecutive hours in the run")
    best_time_utc: int = Field(description="The hour of the run with the highest share of points (the first on a tie)")
    points: int = Field(description="Points of `best_time_utc`")
    out_of: int = Field(description="What `points` is out of at `best_time_utc`")


class SurfScore(BaseModel):
    """A rating in short: its points, what they are out of, and the criteria left out."""

    points: int
    out_of: int
    unknown: list[Criterion]


class SurfNow(BaseModel):
    """The current hour of a spot, in short."""

    time_utc: int
    daylight: Optional[bool] = None
    swell: Swell = Field(description="The primary swell")
    wind: SurfWind
    tide: Optional[SurfTide] = None
    rating: Optional[SurfScore] = None


class SurfBest(BaseModel):
    time_utc: int
    points: int
    out_of: int


class SurfSpotOverview(BaseModel):
    id: str
    name: str
    place: Optional[str] = None
    lat: float
    lon: float
    facing_deg: int
    now: Optional[SurfNow] = Field(default=None, description="null when the wave model gave nothing for this spot")
    best_slot: Optional[SurfBest] = Field(
        default=None, description="Ours: the daylight hour of the next 72 with the best rating (the first one on a tie)"
    )


class SurfOverview(BaseModel):
    generated_utc: int
    count: int
    spots: list[SurfSpotOverview]
    swell_model: str
    rules: dict[str, str] = Field(description="The thresholds of the rating, criterion by criterion (ours)")
    derived: list[str]
    stale: bool = False
    limits: str = SURF_LIMITS
    disclaimer: str = SURF_DISCLAIMER
    attribution: str


class SurfForecast(BaseModel):
    generated_utc: int
    spot: SurfSpot
    days: int
    swell_model: str
    swell_cell: Optional[dict[str, float]] = Field(default=None, description="The grid point of the wave model that answered")
    correction: SurfCorrection = Field(
        default_factory=lambda: SurfCorrection(applied=False, reason="not_asked"),
        description="Whether the height of the sea was corrected with a factor found against a wave buoy (`correct=true`, eight spots, ADR 0023), and why not",
    )
    hours: list[SurfHour]
    best_slot: Optional[SurfSlot] = Field(
        default=None, description="Ours: the daylight hour of the next 72 with the best rating (the first one on a tie)"
    )
    windows: list[SurfWindow] = Field(
        default_factory=list,
        description="Ours: runs of consecutive daylight hours where the rating reaches at least half of what could be scored (at least three criteria)",
    )
    rules: dict[str, str] = Field(description="The thresholds of the rating, criterion by criterion (ours)")
    derived: list[str]
    stale: bool = False
    limits: str = SURF_LIMITS
    disclaimer: str = SURF_DISCLAIMER
    attribution: str
