"""Models of the tide (``GET /v1/tides``, ``GET /v1/tides/coast``; ADR 0015, ADR 0073, ADR 0105).

The tide is computed by Vigie from validated French REFMAR 49-constituent nodal harmonics (Layer 1, ADR 0105) or from the
FES2022b 1/30-degree ocean tide model (Layer 2, IDW-interpolated), or, when ``GET /v1/tides`` serves it (ADR 0073), it is
the official prediction of a national service (Kartverket in Norway, NOAA CO-OPS at its harmonic stations), as the service
published it: ``prediction`` says which. It is **not for navigation**. The heights are relative to a mean sea level (the
model's, or the service's), not to the chart datum of a port. The "estimated coefficient" is ours, unofficial: the French
coefficient is SHOM's and is not used.
"""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

MODEL_DATUM = "mean sea level of the model"
NOT_FOR_NAVIGATION = (
    "Tide computed by Vigie from a global ocean tide model: not for navigation, and not an official tide table. Heights are relative "
    "to the mean sea level of the model, not to the chart datum of a port."
)
OFFICIAL_DISCLAIMER = (
    "Tide predicted by a national service and served by Vigie as the service published it: not for navigation as served here. "
    "Heights are relative to the service's mean sea level, not to the chart datum of a port."
)
OFFICIAL_LIMITS = {
    "kartverket_tides": (
        "The astronomical tide that Kartverket predicts for the tidal zone of the point: the prediction of one of its permanent tide "
        "gauges, with a factor for the height and a delay for the time (`prediction.note`). The weather (surge) is not included."
    ),
    "coops_tides": (
        "The astronomical tide that NOAA CO-OPS predicts at its harmonic station `prediction.station_name`, `cell.distance_km` from the "
        "point: another harbour, bay or inlet nearby can have its tide earlier or later, and higher or lower. The weather (surge) is "
        "not included."
    ),
}
LIMITS = (
    "The tide of the open coast near the point, from a model cell up to 30 km away. Inside a bay, a harbour, an estuary, a lagoon or a "
    "sound the real tide can come an hour or more later and be higher or lower, and the model can be wrong there; the weather (surge) is "
    "not included. Measured: on the coasts of France the high and low waters came within 3 to 23 minutes (median) of the observed ones; in "
    "harbours and bays of the United States up to 2 h 22 early (docs/measurements/tides-2026-10.md)."
)
COEFFICIENT_NOTE = (
    "Estimated by Vigie from the model's tide at Brest: 100 times the range of each semi-diurnal tide at Brest divided by 6.10 m. Not the "
    "official coefficient, which is SHOM's. In France the coefficient is used for the Atlantic, Channel and North Sea coasts, with the "
    "value of the high water at Brest; it says nothing of the Mediterranean or of other countries. SHOM's own definition (height of the high "
    "water above the mid-tide level, over a unit, times 100) was measured against this one on the tide observed at Brest and did not come "
    "closer (ADR 0018); the model's tide is not corrected, so the coefficient inherits the model's error."
)


class TideCoefficientMethod(BaseModel):
    """How the estimated coefficient is worked out, and from which tide (ours; ADR 0018)."""

    formula: str = Field(..., description="The formula, in words")
    unit_m: float = Field(..., description="The unit the range is divided by (m)")
    place: str = Field(..., description="The place the coefficient is worked out at, and used for the whole coast")
    tide: Literal["model"] = Field(..., description="The tide the coefficient comes from: `model` is the bundled model's tide, with no correction")


class TideCell(BaseModel):
    """The model cell the tide is computed at, or the place of the official prediction (``prediction``)."""

    lat: float = Field(..., description="Latitude of the centre of the cell, or of the place of the official prediction")
    lon: float = Field(..., description="Longitude of the centre of the cell, or of the place of the official prediction")
    distance_km: float = Field(..., description="Distance from the point asked to that place (km)")


class TideHeight(BaseModel):
    time_utc: int = Field(..., description="UTC epoch seconds")
    height_m: float = Field(..., description="Height relative to the mean sea level of `prediction.datum` (m)")


class TideExtreme(BaseModel):
    """A high or a low water."""

    time_utc: int = Field(..., description="UTC epoch seconds, to the minute")
    kind: Literal["high", "low"]
    height_m: float = Field(..., description="Height relative to the mean sea level of `prediction.datum` (m)")
    range_m: Optional[float] = Field(
        default=None, description="The range of the tide that ends here: the difference with the previous extreme (m); null for the first"
    )


class TideNow(BaseModel):
    """The tide at the time of the answer."""

    time_utc: int
    height_m: float
    trend: Literal["rising", "falling"] = Field(
        ..., description="Whether the sea goes to its next high or low water; for an official prediction, the way its heights go at that time"
    )
    next_high: Optional[TideExtreme] = None
    next_low: Optional[TideExtreme] = None


class TideCoefficient(BaseModel):
    brest_high_water_utc: int = Field(..., description="Time of the high water at Brest the value belongs to (UTC epoch seconds)")
    value: int = Field(..., description="Estimated coefficient (ours, unofficial): 20 is a small tide, 120 the largest")


class TideCorrectionStation(BaseModel):
    id: str = Field(..., description="The REFMAR identifier of the tide gauge")
    name: str
    lat: float
    lon: float
    distance_km: float = Field(..., description="Distance from the point asked to the gauge (km)")


class TideCorrection(BaseModel):
    """Whether the modelled tide was corrected with the nearest REFMAR tide gauge (ADR 0017), and how. Always present."""

    applied: bool = Field(..., description="True when `heights`, `extremes` and `now` include the correction below")
    reason: Optional[Literal["no_station_near", "measure_unavailable", "no_recent_measure", "implausible_gap", "not_asked"]] = Field(
        default=None,
        description="Why it was not applied: no gauge within 50 km, REFMAR could not be read, no measure from the last hour (or too few "
        "in the last 12.4 hours), a gap over 1.5 m, or the correction was not asked for (`correct=true`)",
    )
    station: Optional[TideCorrectionStation] = Field(default=None, description="The gauge, when there is one near the point")
    measured_utc: Optional[int] = Field(default=None, description="Time of the last measure used (UTC epoch seconds); the gap fades from then")
    anomaly_m: Optional[float] = Field(
        default=None, description="The gap between the sea and the model at that time (m), a mean over 12.4 hours (positive: the sea is higher)"
    )
    decay_hours: float = Field(..., description="The gap is multiplied by exp(-t / decay_hours) t hours after the measure")
    window_minutes: int = Field(..., description="The measures are averaged over this many minutes before the last one")
    attribution: Optional[str] = Field(default=None, description="The credit of the gauge's measures, present when it was applied")
    note: str = Field(..., description="What the correction is and is not")


class TidePrediction(BaseModel):
    """Where the tide of the answer comes from: the model computed by Vigie, or the official prediction of a service (ADR 0073)."""

    source: Literal["model", "official"] = Field(
        ..., description="`model`: computed by Vigie from the model (`model`); `official`: the prediction of the service `provider`"
    )
    provider: Optional[str] = Field(
        default=None,
        description="The credit key of the service whose prediction it is (`kartverket_tides`, `coops_tides`); with `model`, the "
        "service that was asked and could not answer, if one was",
    )
    station_id: Optional[str] = Field(default=None, description="The service's own station the prediction comes from")
    station_name: Optional[str] = Field(default=None, description="Its name, as the service gives it")
    datum: str = Field(..., description="The reference of the heights, as the source names it")
    step_minutes: Optional[int] = Field(default=None, description="The step of the service's own heights (minutes)")
    interpolated: bool = Field(
        default=False,
        description="True when some `heights` fall between two of the service's heights and were interpolated by Vigie (linearly): "
        "the step asked is not a multiple of the service's. `now` is always Vigie's (`derived`)",
    )
    note: Optional[str] = Field(default=None, description="What the service says of its prediction (method, quality), in its words")
    reason: Optional[Literal["not_asked", "outside_coverage", "outside_window", "unavailable"]] = Field(
        default=None,
        description="With `model`: why no official prediction answers. `not_asked`: the model was asked (`prediction=model`); "
        "`outside_coverage`: no service covers the point (not in Norway, no CO-OPS harmonic station within 10 km, or the service "
        "says so: `detail`); `outside_window`: the window asked is outside the days read from the service; `unavailable`: the "
        "service could not be read",
    )
    detail: Optional[str] = Field(default=None, description="The service's own words when it said why it has no prediction")


class TidesQuery(BaseModel):
    lat: float
    lon: float
    start_utc: int
    days: float
    interval_minutes: int


class TideCalibration(BaseModel):
    """Whether the tide was calibrated against a tide gauge (ADR 0019) and, if so, which calibration. ``applied`` false: the plain model."""

    applied: bool = Field(..., description="True when the heights and times were corrected with the calibration of a nearby tide gauge")
    station_id: Optional[str] = Field(None, description="REFMAR station the correction was measured at")
    station_name: Optional[str] = None
    station_distance_km: Optional[float] = Field(None, description="Distance from the point asked to that station (km)")
    amplitude: Optional[float] = Field(None, description="The heights are multiplied by this (relative to the model's mean sea level)")
    delay_minutes: Optional[float] = Field(None, description="The tide of the model is moved this many minutes later (negative: earlier)")
    fit_period: Optional[list[str]] = Field(None, description="First and last day of the observations the two numbers were fitted on")
    test_period: Optional[list[str]] = Field(None, description="First and last day held out, on which the correction was checked to reduce the error")
    source: Optional[str] = Field(None, description="Where the observations come from")
    method: Optional[str] = None


class TidesResponse(BaseModel):
    """The tide at a point: heights, high and low waters, ranges, the tide now, and the estimated French coefficient."""

    generated_utc: int
    query: TidesQuery
    model: str = Field(
        ..., description="What the tide comes from: `FES2022b`, `FES2022b + REFMAR`, or the service's prediction (`prediction`)"
    )
    cell: TideCell
    prediction: TidePrediction = Field(
        default_factory=lambda: TidePrediction(source="model", datum=MODEL_DATUM),
        description="Whether the tide is the model's or a service's official prediction, and why (ADR 0073)",
    )
    end_utc: int
    heights: list[TideHeight] = Field(default_factory=list, description="Every `interval_minutes` from `start_utc` to `end_utc`")
    extremes: list[TideExtreme] = Field(default_factory=list, description="The high and low waters of the window, in time order")
    now: TideNow
    coefficients_estimated: list[TideCoefficient] = Field(
        default_factory=list, description="The estimated French coefficient of each high water at Brest in the window (ours, unofficial)"
    )
    calibration: TideCalibration = Field(
        default_factory=lambda: TideCalibration(applied=False), description="The calibration against a tide gauge, if one was applied"
    )
    correction: TideCorrection
    coefficient_note: str = COEFFICIENT_NOTE
    coefficient_method: TideCoefficientMethod = Field(
        default_factory=lambda: TideCoefficientMethod(
            formula="100 x (high water - mean of the two neighbouring low waters) / unit", unit_m=6.10, place="Brest", tide="model"
        ),
        description="How `coefficients_estimated` is calculated, and from which tide (ours, unofficial)",
    )
    derived: list[str] = Field(
        default_factory=lambda: ["heights", "extremes", "now", "coefficients_estimated", "correction"],
        description="The fields computed by Vigie: here, all of them",
    )
    limits: str = LIMITS
    disclaimer: str = NOT_FOR_NAVIGATION
    attribution: str


class CoastalTideProperties(BaseModel):
    """The tide now at one point of a coast."""

    lat: float
    lon: float
    height_m: float = Field(..., description="Height now, relative to the model's mean sea level (m)")
    trend: Literal["rising", "falling"]
    next_high: Optional[TideExtreme] = None
    next_low: Optional[TideExtreme] = None


class CoastalTideFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    geometry: dict
    properties: CoastalTideProperties


class CoastalTidesMetadata(BaseModel):
    generated_utc: int
    model: str = Field(..., description="`FES2022b`, or `FES2022b + REFMAR` when a gauge's constants serve some of the points")
    bbox: list[float] = Field(..., description="west, south, east, north (degrees)")
    spacing_deg: float = Field(..., description="At most one point per square of this side: the coast is thinned to stay under `limit`")
    count: int = Field(..., description="The points returned")
    derived: list[str] = Field(default_factory=lambda: ["height_m", "trend", "next_high", "next_low"])
    limits: str = LIMITS
    disclaimer: str = NOT_FOR_NAVIGATION
    attribution: str


class CoastalTides(BaseModel):
    """The tide now along the coasts of a box, as an RFC 7946 FeatureCollection of the model cells next to the coast."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[CoastalTideFeature] = Field(default_factory=list)
    metadata: CoastalTidesMetadata


class TideFieldResponse(BaseModel):
    """Metadata and astronomical arguments for client-side evaluation of the open-ocean tide grid (ADR 0104)."""

    generated_utc: int
    model: str = Field(..., description="Ocean tide model name (`FES2022b`, or `FES2022b + REFMAR` where a gauge's constants serve the point)")
    version: str = Field(..., description="Content hash of the bundled ocean grid, for immutable caching (`?v=`)")
    format: str = Field(..., description="Binary payload format identifier (`vtid-1`)")
    grid_url: str = Field(..., description="Relative URL of the versioned binary grid endpoint (`GET /v1/tides/field/grid`)")
    native_step_deg: float = Field(..., description="Native spacing of the bundled grid (degrees)")
    lat_bounds: list[float] = Field(..., description="South and north latitude limits covered by the grid (degrees)")
    constituents: list[str] = Field(..., description="Names of the constituents in grid order")
    reference_utc: int = Field(..., description="UTC epoch seconds at which `phase_rad` and `factor` are evaluated")
    omega_rad_s: list[float] = Field(..., description="Angular speed of each constituent (radians per second)")
    phase_rad: list[float] = Field(..., description="Equilibrium argument plus nodal angle at `reference_utc` (radians)")
    factor: list[float] = Field(..., description="Nodal amplitude factor of each constituent at `reference_utc`")
    valid_window_days: int = Field(..., description="Days around `reference_utc` over which `phase_rad` and `factor` stay accurate for map display")
    scale_m: float = Field(..., description="Reference height scale for diverging colour ramps (m)")
    limits: str
    disclaimer: str = NOT_FOR_NAVIGATION
    attribution: str
