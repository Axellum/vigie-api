"""Models of the sky routes: the aurora (``GET /v1/sky/aurora``, ``GET /v1/sky/aurora.geojson``) and the solar eclipses
(``GET /v1/sky/eclipses``, ``GET /v1/sky/eclipses/{date}``, ``GET /v1/sky/eclipses/{date}.geojson``).

Two kinds of values, never mixed: what the source publishes, as it publishes it (SWPC's OVATION grid, Kp intervals, solar wind and
messages; NASA's eclipse catalogue and Besselian elements), and what Vigie computes from it (the aurora **estimate** of ADR 0013, a
method measured on past nights; the local circumstances and the map of an eclipse, worked out from NASA's elements by the textbook
method and checked against NASA's tables), listed in ``derived``.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

AuroraLevel = Literal["likely", "possible", "unlikely", "very_unlikely"]


class OvalSummary(BaseModel):
    """The OVATION forecast SWPC published last (the map is ``/v1/sky/aurora.geojson``)."""

    observation_utc: int = Field(..., description="When the solar wind that drives the forecast was observed (UTC epoch seconds)")
    forecast_utc: int = Field(..., description="The time the forecast is for (UTC epoch seconds), 30 to 90 minutes after the observation")
    max_value: int = Field(..., description="The highest value of the grid (SWPC: an intensity; a viewing probability in % can be derived linearly)")


class KpPeriod(BaseModel):
    """One 3-hour interval of SWPC's Kp file."""

    start_utc: int
    end_utc: int
    kp: float = Field(..., ge=0.0, le=9.0, description="Planetary Kp index")
    kind: Literal["observed", "estimated", "predicted"] = Field(..., description="As SWPC marks the interval")
    noaa_scale: Optional[str] = Field(default=None, description="The NOAA G level SWPC wrote for the interval (G1 to G5), null when none")


class SolarWindNow(BaseModel):
    """The latest solar wind row of SWPC's last hour, measured at L1 (about 1.5 million km sunward)."""

    measured_utc: int = Field(..., description="Time of the measurement at L1 (UTC epoch seconds)")
    propagated_utc: Optional[int] = Field(
        default=None,
        description="The propagated time SWPC's file gives for the row (`propagated_time_tag`), presumably its arrival near the Earth: "
        "SWPC does not document it on the pages read (not verified)",
    )
    speed_km_s: Optional[float] = None
    density_cm3: Optional[float] = None
    bt_nt: Optional[float] = Field(default=None, description="Total interplanetary magnetic field (nT)")
    bz_nt: Optional[float] = Field(default=None, description="North-south component (nT); southward (negative) favours aurora")


class SpaceWeatherMessageOut(BaseModel):
    """A geomagnetic message of SWPC (watch, warning, alert, summary), its text untouched."""

    product_id: str
    code: Optional[str] = Field(default=None, description="The 'Space Weather Message Code' of the message")
    serial: Optional[str] = None
    issued_utc: int
    headline: Optional[str] = Field(default=None, description="The line that names the message (WATCH:, WARNING:, ALERT:, SUMMARY:...)")
    message: str = Field(..., description="The message as SWPC wrote it (line ends normalized)")


class OvationNearby(BaseModel):
    """What SWPC's OVATION grid says around the place (SWPC's values; the search radius is SWPC's 1,000 km)."""

    forecast_utc: int
    value_here: int = Field(..., description="The value of the grid cell of the place")
    strongest_within_1000_km: Optional[int] = Field(default=None, description="The highest value within 1,000 km, null when the grid is 0 there")
    strongest_distance_km: Optional[float] = Field(default=None, description="How far that cell is (km, computed by Vigie)")
    strongest_lat: Optional[float] = None
    strongest_lon: Optional[float] = None


class AuroraHour(BaseModel):
    """One hour of the coming night at the place: the factors of the estimate and the estimate (ADR 0013)."""

    time_utc: int = Field(..., description="Start of the hour (UTC epoch seconds)")
    kp: Optional[float] = Field(default=None, description="SWPC's Kp of the 3-hour interval of that hour")
    kp_kind: Optional[Literal["observed", "estimated", "predicted"]] = None
    distance_to_edge_km: Optional[float] = Field(
        default=None, description="How far the place is on the equator side of the aurora's edge for that Kp (km; 0 or less: under it)"
    )
    activity: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    sun_altitude_deg: float
    darkness: float = Field(..., ge=0.0, le=1.0)
    moon_altitude_deg: float
    moon_illuminated: float = Field(..., ge=0.0, le=1.0, description="Illuminated fraction of the Moon")
    moon: float = Field(..., ge=0.0, le=1.0)
    cloud_cover_pct: Optional[float] = Field(default=None, description="Forecast cloud cover of that hour; null when unknown")
    clouds: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    chance_clear_sky: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="The estimate without the clouds")
    chance: Optional[float] = Field(default=None, ge=0.0, le=1.0, description="The estimate with the clouds; null when they are unknown")
    level: Optional[AuroraLevel] = Field(default=None, description="The word for `chance` (ours); null when the clouds are unknown")
    level_clear_sky: Optional[AuroraLevel] = None


class AuroraWindow(BaseModel):
    """The best hours of the night: the run of hours around the best one whose chance is at least 80 % of it."""

    start_utc: int
    end_utc: int
    chance: float = Field(..., ge=0.0, le=1.0)
    level: AuroraLevel
    with_clouds: bool = Field(..., description="False when the window was chosen on the clear-sky chance (the clouds are unknown)")


class AuroraEstimate(BaseModel):
    """The estimate of Vigie for the coming night at the place (ADR 0013): ours, not SWPC's, not an official forecast."""

    night_start_utc: Optional[int] = Field(default=None, description="First hour of the coming night with the Sun below -6 degrees")
    night_end_utc: Optional[int] = Field(default=None, description="End of the last such hour")
    hours: list[AuroraHour] = Field(default_factory=list)
    best: Optional[AuroraWindow] = None
    level: Optional[AuroraLevel] = Field(default=None, description="The level of the best hour (with the clouds when they are known)")
    clouds_known: bool = Field(..., description="Whether every hour of the night has a cloud forecast")
    method: str = Field(..., description="Where the method and its measure are written")


class AuroraPlace(BaseModel):
    """The place asked and what the API worked out for it."""

    lat: float
    lon: float
    magnetic_lat: float = Field(..., description="Modified apex latitude of IGRF-14 (computed by Vigie)")
    utc_offset_s: Optional[int] = Field(default=None, description="Local offset from UTC given by the weather forecast; null when unknown")
    ovation: Optional[OvationNearby] = None
    estimate: Optional[AuroraEstimate] = None
    no_estimate_reason: Optional[str] = Field(default=None, description="Why `estimate` is null")


class StaleProduct(BaseModel):
    """A product whose last answer is served after its source failed."""

    provider: str = Field(description="The product, as `/v1/health` names it")
    fetched_age_s: int = Field(ge=0, description="Age of the answer served (seconds)")


class AuroraResponse(BaseModel):
    """SWPC's aurora data, and for a place the estimate of Vigie."""

    generated_utc: int
    oval: Optional[OvalSummary] = None
    kp: list[KpPeriod] = Field(default_factory=list, description="SWPC's Kp intervals from 24 hours ago to the end of its forecast")
    kp_now: Optional[KpPeriod] = Field(default=None, description="The interval of now")
    kp_max_next_24h: Optional[KpPeriod] = Field(default=None, description="The highest Kp of the next 24 hours")
    solar_wind: Optional[SolarWindNow] = None
    messages: list[SpaceWeatherMessageOut] = Field(
        default_factory=list, description="SWPC's geomagnetic messages of the last 72 hours, newest first"
    )
    place: Optional[AuroraPlace] = None
    unavailable: list[str] = Field(default_factory=list, description="The SWPC products that could not be read (no copy held, or one too old: 6 hours, 24 for the Kp forecast): what they give is unknown, `messages` empty included")
    stale_sources: list[StaleProduct] = Field(
        default_factory=list, description="The SWPC products that failed and whose last answer is served, with its age; absent when there is none"
    )
    derived: list[str] = Field(
        default_factory=lambda: [
            "place.magnetic_lat",
            "place.ovation.strongest_distance_km",
            "place.estimate",
            "kp_now",
            "kp_max_next_24h",
        ],
        description="The fields computed by Vigie: everything else is SWPC's",
    )
    attribution: Optional[str] = Field(default=None, description="Credit of SWPC (and of the weather source when clouds were used)")

    @model_serializer(mode="wrap")
    def _stale_only_when_some(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        data = handler(self)
        if isinstance(data, dict) and not self.stale_sources:
            data.pop("stale_sources", None)
        return data


class AuroraOvalFeature(BaseModel):
    """One band of the OVATION grid: the cells whose value is in ``[min, max)``."""

    type: Literal["Feature"] = "Feature"
    geometry: dict[str, Any]
    properties: dict[str, Any]


class AuroraOvalCollection(BaseModel):
    """The OVATION grid of SWPC drawn as bands of its values (RFC 7946). The levels of the bands are ours; the values are SWPC's."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[AuroraOvalFeature] = Field(default_factory=list)
    observation_utc: Optional[int] = None
    forecast_utc: Optional[int] = None
    levels: list[int] = Field(default_factory=list, description="The lower bound of each band (ours)")
    attribution: Optional[str] = None


# ============================================================================
# Solar eclipses
# ============================================================================

EclipseKind = Literal["total", "annular", "hybrid", "partial"]
LocalEclipseKind = Literal["total", "annular", "partial", "none"]
ContactName = Literal["partial_begin", "central_begin", "maximum", "central_end", "partial_end"]


class EclipseContact(BaseModel):
    """A contact, or the maximum, at the place (computed by Vigie)."""

    name: ContactName = Field(..., description="partial_begin (C1), central_begin (C2), maximum, central_end (C3), partial_end (C4)")
    time_utc: float = Field(..., description="UTC epoch seconds (to a tenth of a second; the Moon's limb moves them by 1 to 3 s)")
    sun_altitude_deg: float = Field(..., description="The Sun's altitude then, without refraction")
    sun_azimuth_deg: float = Field(..., description="From the north, towards the east")
    sun_up: bool = Field(..., description="Whether the Sun is above the horizon then")


class EclipseFrame(BaseModel):
    """The Moon on the Sun's disc at one instant, in units of the Sun's radius, north up and east to the left as seen in the sky."""

    time_utc: float
    moon_east: float = Field(..., description="The Moon's centre east of the Sun's centre")
    moon_north: float = Field(..., description="The Moon's centre north of the Sun's centre")
    moon_radius: float = Field(..., description="The Moon's apparent radius")
    obscuration: float = Field(..., ge=0.0, le=1.0, description="The share of the Sun's disc hidden")
    sun_altitude_deg: float
    zenith_angle_deg: float = Field(
        ..., description="The direction of the zenith on the disc, from the north towards the east (to turn the drawing as one sees it)"
    )


class EclipseClouds(BaseModel):
    """The forecast cloud cover of the hour of the maximum, when the forecast reaches it."""

    time_utc: int = Field(..., description="The hour of the forecast (UTC epoch seconds)")
    cloud_cover_pct: Optional[float] = Field(default=None, description="As the weather source forecasts it")
    attribution: str


class EclipseCloudOdds(BaseModel):
    """What many cloud covers of the hour of the maximum say: the members of an ensemble forecast, or the same hours of past years.

    Counted by Vigie from Open-Meteo's answer. A cover of 25 % or less (2 oktas) is counted as clear, 75 % or more as cloudy; whether
    the Sun shows through thin high clouds is not in the number."""

    basis: Literal["ensemble", "past_years"] = Field(
        ..., description="ensemble: the 51 members of the ECMWF ensemble forecast; past_years: the ERA5 reanalysis of the same date"
    )
    time_utc: int = Field(..., description="The hour (UTC epoch seconds): the nearest whole hour to the maximum")
    samples: int = Field(..., description="How many cloud covers were counted (members, or hours of the past years)")
    clear_share: float = Field(..., ge=0.0, le=1.0, description="The share of them at 25 % or less")
    cloudy_share: float = Field(..., ge=0.0, le=1.0, description="The share of them at 75 % or more")
    median_pct: float
    low_pct: float = Field(..., description="The 10th percentile: one in ten is clearer")
    high_pct: float = Field(..., description="The 90th percentile: one in ten is cloudier")
    model: str = Field(..., description="The model and how it was read")
    years: Optional[str] = Field(default=None, description="past_years: the years read, e.g. 2016-2025")
    attribution: str


class EclipseHere(BaseModel):
    """What a place sees of the eclipse, computed by Vigie from NASA's Besselian elements."""

    lat: float
    lon: float
    kind: LocalEclipseKind = Field(..., description="none: the Moon's shadow does not reach the place")
    visible: bool = Field(..., description="Whether some part of it happens with the Sun above the horizon")
    magnitude: Optional[float] = Field(default=None, description="The share of the Sun's diameter covered at the maximum")
    obscuration: Optional[float] = Field(default=None, description="The share of the Sun's disc hidden at the maximum")
    central_duration_s: Optional[float] = Field(default=None, description="Totality or annularity, when the place has it")
    contacts: list[EclipseContact] = Field(
        default_factory=list,
        description="In time order. A contact after the end (or before the start) of the validity of NASA's elements is left out: "
        "then the Sun has set (or not yet risen) there, which `sunset_utc` (`sunrise_utc`) says",
    )
    sunrise_utc: Optional[float] = Field(default=None, description="The Sun rises (geometric horizon) during the eclipse")
    sunset_utc: Optional[float] = Field(default=None, description="The Sun sets (geometric horizon) during the eclipse")
    frames: Optional[list[EclipseFrame]] = Field(default=None, description="The disc from C1 to C4 (only in /v1/sky/eclipses/{date})")
    clouds: Optional[EclipseClouds] = None
    clouds_note: Optional[str] = Field(default=None, description="Why `clouds` is null")
    clouds_ensemble: Optional[EclipseCloudOdds] = Field(
        default=None, description="The ensemble forecast of the hour of the maximum, within about 14 days (only in /v1/sky/eclipses/{date})"
    )
    clouds_ensemble_note: Optional[str] = Field(default=None, description="Why `clouds_ensemble` is null")
    clouds_past_years: Optional[EclipseCloudOdds] = Field(
        default=None, description="The cloud cover of the same hours around the same date in past years (only in /v1/sky/eclipses/{date})"
    )
    clouds_past_years_note: Optional[str] = Field(default=None, description="Why `clouds_past_years` is null")


class EclipseSummary(BaseModel):
    """One eclipse of NASA's catalogue, its values as NASA states them but the instant of greatest eclipse and delta-T (ADR 0061)."""

    id: str = Field(..., description="The date of greatest eclipse, YYYY-MM-DD")
    kind: EclipseKind
    type_code: str = Field(..., description="NASA's type code (https://eclipse.gsfc.nasa.gov/SEcat5/catkey.html)")
    saros: int
    greatest_utc: float = Field(
        ..., description="The instant of greatest eclipse (UTC epoch seconds): NASA's instant in TT, on a clock (TT - `tt_minus_utc_s`)"
    )
    greatest_lat: Optional[float] = None
    greatest_lon: Optional[float] = None
    sun_altitude_deg: Optional[float] = Field(default=None, description="At the place and instant of greatest eclipse")
    magnitude: float
    gamma: float
    path_width_km: Optional[float] = Field(default=None, description="At greatest eclipse; null for a partial eclipse")
    central_duration_s: Optional[float] = Field(default=None, description="On the central line at greatest eclipse")
    delta_t_s: float = Field(
        ..., description="The delta-T (TT - UT1) Vigie uses: where the Earth has turned, so where the shadow falls; see `delta_t_basis`"
    )
    delta_t_basis: Literal["measured", "predicted", "extrapolated", "nasa"] = Field(
        ...,
        description="measured or predicted (about a year ahead) by the IERS; extrapolated beyond along a long-term trend (a conjecture "
        "that grows with the years); nasa: NASA's own value",
    )
    delta_t_nasa_s: float = Field(..., description="The delta-T of NASA's page (extrapolated when the page was made)")
    tt_minus_utc_s: float = Field(
        ..., description="TT - UTC on the date: 32.184 s and the leap seconds known, none added after (the times on a clock)"
    )
    elements_source: str = Field(..., description="The NASA page the elements were read from")
    here: Optional[EclipseHere] = None


class EclipseList(BaseModel):
    """The solar eclipses of a span of years from NASA's catalogue, and for a place what it sees of each."""

    generated_utc: int
    year_from: int
    year_to: int
    eclipses: list[EclipseSummary] = Field(default_factory=list)
    derived: list[str] = Field(
        default_factory=lambda: ["eclipses.here", "eclipses.greatest_utc", "eclipses.delta_t_s"],
        description="The fields computed by Vigie: everything else is NASA's",
    )
    attribution: str


class EclipseDetail(EclipseSummary):
    """One eclipse, and for a place its contacts, the disc at each instant and, when the forecast reaches it, the clouds."""

    generated_utc: int
    derived: list[str] = Field(
        default_factory=lambda: ["here", "greatest_utc", "delta_t_s"],
        description="The fields computed by Vigie: everything else is NASA's (and the weather source's)",
    )
    attribution: str


class EclipseMapFeature(BaseModel):
    """A band of the share of the Sun hidden, the path of totality or annularity, or its central line (drawn by Vigie)."""

    type: Literal["Feature"] = "Feature"
    geometry: dict[str, Any]
    properties: dict[str, Any]


class EclipseMapCollection(BaseModel):
    """The map of one eclipse (RFC 7946), drawn by Vigie from NASA's Besselian elements."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    id: str
    features: list[EclipseMapFeature] = Field(default_factory=list)
    levels: list[float] = Field(default_factory=list, description="The lower bound of each band of the share hidden (ours)")
    derived: list[str] = Field(default_factory=lambda: ["features"], description="Every shape is computed by Vigie")
    attribution: str
