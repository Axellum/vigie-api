"""Pydantic models for avalanche bulletins (CAAML v6 from SLF Switzerland/Liechtenstein and EAWS Euregio; Météo-France BRA; NVE Norway)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, PrivateAttr

from app.models.stale_answer import StaleAge

# European Avalanche Danger Scale (EAWS CAAML v6 `mainValue` -> numeric level 1..5).
EAWS_DANGER_LEVELS: dict[str, int] = {
    "low": 1,
    "moderate": 2,
    "considerable": 3,
    "high": 4,
    "very_high": 5,
}
EAWS_DANGER_LABELS: dict[int, str] = {level: label for label, level in EAWS_DANGER_LEVELS.items()}

# A field named ``date`` hides the type inside its own class.
date_type = date

AvalancheSourceId = Literal["slf_avalanche", "euregio_avalanche", "meteofrance_bra", "nve_avalanche"]
AvalancheFeedStatus = Literal["active", "confirmed_none", "outside_coverage", "unavailable"]


class AvalancheQuery(BaseModel):
    """Echoed WGS84 query coordinates for `GET /v1/avalanches`."""

    lat: float
    lon: float
    cell: Optional[float] = Field(
        default=None, description="Width in degrees of the grid cell the position is the node of, when the client said so (`cell`)."
    )


class AvalancheElevation(BaseModel):
    """Elevation band boundaries reported in CAAML v6 (meters or `'treeline'`)."""

    lower_bound: Optional[str | int] = Field(
        default=None,
        description="Lower elevation boundary in meters above sea level or `'treeline'`, when specified.",
    )
    upper_bound: Optional[str | int] = Field(
        default=None,
        description="Upper elevation boundary in meters above sea level or `'treeline'`, when specified.",
    )


class AvalancheDangerRating(BaseModel):
    """Single CAAML v6 danger rating entry."""

    main_value: str = Field(..., description="CAAML mainValue (`low`, `moderate`, `considerable`, `high`, `very_high`).")
    level: Optional[int] = Field(default=None, ge=1, le=5, description="Numeric European danger level 1..5, when standard.")
    valid_time_period: Optional[str] = Field(default=None, description="`all_day`, `earlier`, or `later` when specified.")
    elevation: Optional[AvalancheElevation] = Field(default=None, description="Applicable elevation band, when specified.")
    subdivision: Optional[str] = Field(
        default=None,
        description="Provider-supplied danger level subdivision (e.g. SLF `plus`, `neutral`, `minus`).",
    )


class AvalancheProblem(BaseModel):
    """Single CAAML v6 avalanche problem entry."""

    problem_type: str = Field(
        ...,
        description="EAWS avalanche problem type (`new_snow`, `wind_slab`, `persistent_weak_layers`, `wet_snow`, `gliding_snow`, `favourable_situation`). "
        "For `meteofrance_bra` it is derived from the code of the typical avalanche situation (`SitAvalTyp`): codes 1, 2 and 4 were checked against live "
        "bulletins, 3 and 5 follow the EAWS order and are not confirmed. For `nve_avalanche` it is derived from NVE's `AvalancheProblemTypeId` "
        "(new snow 3 and 7, wind-drifted snow 10, persistent weak layer 30, wet snow 5 and 45, glide avalanches 50).",
    )
    danger_rating_value: Optional[str] = Field(default=None, description="Problem-specific CAAML danger value when provided.")
    danger_level: Optional[int] = Field(default=None, ge=1, le=5, description="Numeric danger level 1..5 for this problem, if any.")
    valid_time_period: Optional[str] = Field(default=None, description="`all_day`, `earlier`, or `later` when specified.")
    elevation: Optional[AvalancheElevation] = Field(default=None, description="Applicable elevation band, when specified.")
    aspects: list[str] = Field(default_factory=list, description="Compass aspects affected (e.g. `N`, `NE`, `NW`).")
    snowpack_stability: Optional[str] = Field(default=None, description="EAWS snowpack stability (`very_poor`, `poor`, `fair`, `good`).")
    frequency: Optional[str] = Field(default=None, description="EAWS trigger frequency (`many`, `some`, `few`, `none`).")
    avalanche_size: Optional[int] = Field(default=None, ge=1, le=5, description="Expected maximum avalanche size (1..5), when provided.")
    avalanche_type: Optional[str] = Field(default=None, description="Provider custom avalanche type (e.g. `slab`, `loose`).")
    core_zone_text: Optional[str] = Field(default=None, description="Provider verbatim core-zone text when present.")
    comment: Optional[str] = Field(default=None, description="Provider verbatim problem description (plain text, tags stripped).")


class AvalancheRegion(BaseModel):
    """EAWS micro-region referenced by a CAAML v6 bulletin."""

    region_id: str = Field(
        ...,
        description="Official EAWS/national micro-region identifier (e.g. `CH-6111`, `AT-07-14`); `FR-BRA-<massif code>` for Météo-France and "
        "`NO-<region id>` for NVE (the prefix is Vigie's, the number the provider's).",
    )
    name: Optional[str] = Field(default=None, description="Official micro-region name from the bulletin or EAWS shapefile.")


class AvalancheTendency(BaseModel):
    """CAAML v6 outlook / tendency block."""

    tendency_type: Optional[str] = Field(default=None, description="`decreasing`, `steady`, or `increasing`, when provided.")
    valid_from: Optional[datetime] = Field(default=None, description="Tendency validity start (UTC).")
    valid_until: Optional[datetime] = Field(default=None, description="Tendency validity end (UTC).")
    highlights: Optional[str] = Field(default=None, description="Provider verbatim outlook highlights.")
    comment: Optional[str] = Field(default=None, description="Provider verbatim outlook text.")


class MassifWind(BaseModel):
    """The wind at one of the two altitudes a Météo-France bulletin gives it at."""

    elevation_m: int = Field(..., description="Altitude of this wind (m), chosen by Météo-France for the massif (2000 and 2500 for the Aravis).")
    speed_kmh: Optional[int] = Field(
        default=None,
        description="Wind speed (km/h) as the bulletin gives it. Météo-France's description of the file only says \"force du vent\": whether it is a mean "
        "wind or a gust is **not confirmed**. Do not show it as either.",
    )
    direction: Optional[str] = Field(default=None, description="Where the wind comes from (`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`; the bulletin writes `O` for `W`), "
        "`variable` when it says so, or null when not given.")


class MassifWeatherStep(BaseModel):
    """One time of the weather table of a Météo-France bulletin (every 6 hours)."""

    time: datetime = Field(..., description="The time of the table (UTC). Whether it is an instant or the 6 hours around it is not said by the source.")
    winds: list[MassifWind] = Field(default_factory=list, description="The wind at each altitude the bulletin gives, lowest first.")
    freezing_level_m: Optional[int] = Field(default=None, description="Altitude of the 0 °C isotherm (m), or null when not given.")
    rain_snow_limit_m: Optional[int] = Field(
        default=None, description="Altitude of the rain-snow limit (m), or null when not given: the bulletin gives none in dry weather."
    )


class MassifSnowDepth(BaseModel):
    """The depth of snow on the ground at one altitude of the massif, on the north and the south slopes."""

    elevation_m: int = Field(..., description="Altitude (m).")
    north_cm: Optional[int] = Field(default=None, description="Depth on the north slopes (cm); `0` is the bulletin's own zero, null is not given.")
    south_cm: Optional[int] = Field(default=None, description="Depth on the south slopes (cm); `0` is the bulletin's own zero, null is not given.")


class MassifSnowCover(BaseModel):
    """The snow on the ground of a massif, as a Météo-France bulletin gives it."""

    date: date_type = Field(..., description="The day the bulletin gives this snow cover for (its own date, Paris).")
    lower_limit_north_m: Optional[int] = Field(
        default=None,
        description="Altitude where the continuous snow cover starts on the north slopes (m), or null when the bulletin gives none (as when the massif "
        "has no snow). It is not the altitude one can ski from: the text of the bulletin often gives a higher one.",
    )
    lower_limit_south_m: Optional[int] = Field(default=None, description="The same on the south slopes (m), or null.")
    depths: list[MassifSnowDepth] = Field(default_factory=list, description="Depths by altitude, lowest first.")


class MassifFreshSnowDay(BaseModel):
    """The fresh snow of one day: a range."""

    date: date_type = Field(
        ..., description="The day as the bulletin dates it. The 24 hours go from 06:00 UTC to 06:00 UTC the next day; whether they start or end on this date "
        "is not said by the source."
    )
    min_cm: Optional[int] = Field(default=None, description="Low end of the range (cm), or null when not given.")
    max_cm: Optional[int] = Field(default=None, description="High end of the range (cm), or null when not given.")


class MassifFreshSnow(BaseModel):
    """The fresh snow in 24 hours over a massif, day by day."""

    elevation_m: Optional[int] = Field(default=None, description="Altitude the fresh snow is given at (m; 1800 in every bulletin read), or null.")
    days: list[MassifFreshSnowDay] = Field(
        default_factory=list,
        description="Oldest first: four days analysed, up to the day the bulletin was written, then two days forecast. A day that "
        "cannot be read is left out: tell them apart by their dates, not by their places in the list.",
    )


class AvalancheBulletin(BaseModel):
    """Normalized CAAML v6 avalanche bulletin covering a query point or region."""

    bulletin_id: str = Field(
        ...,
        description="Official provider bulletin UUID/identifier (`FR-BRA-<massif code>-<date>` for Météo-France, built by Vigie; NVE's `RegId` for NVE).",
    )
    source: AvalancheSourceId = Field(..., description="Collector key (`slf_avalanche`, `euregio_avalanche`, `meteofrance_bra` or `nve_avalanche`).")
    lang: Optional[str] = Field(default=None, description="Bulletin language (`en`).")
    publication_time: Optional[datetime] = Field(default=None, description="Publication timestamp (UTC).")
    valid_from: Optional[datetime] = Field(default=None, description="Bulletin validity start (UTC).")
    valid_until: Optional[datetime] = Field(default=None, description="Bulletin validity end (UTC).")
    next_update: Optional[datetime] = Field(default=None, description="Scheduled next update timestamp (UTC), when published.")
    unscheduled: bool = Field(default=False, description="True when SLF/provider marks this as an unscheduled update.")
    is_expired: bool = Field(default=False, description="True when `valid_until` is strictly before the current server UTC time; without a `valid_until`, 26 hours after `valid_from` (else `publication_time`).")
    max_danger_level: Optional[int] = Field(default=None, ge=1, le=5, description="Highest numeric danger rating in this bulletin (1..5).")
    max_danger_label: Optional[str] = Field(default=None, description="CAAML label for `max_danger_level`.")
    regions: list[AvalancheRegion] = Field(default_factory=list, description="Matched or listed EAWS micro-regions.")
    danger_ratings: list[AvalancheDangerRating] = Field(default_factory=list)
    avalanche_problems: list[AvalancheProblem] = Field(default_factory=list)
    avalanche_activity_highlights: Optional[str] = Field(default=None)
    avalanche_activity_comment: Optional[str] = Field(default=None)
    snowpack_highlights: Optional[str] = Field(default=None)
    snowpack_comment: Optional[str] = Field(default=None)
    tendency: list[AvalancheTendency] = Field(default_factory=list)
    advice: list[str] = Field(
        default_factory=list,
        description="Provider verbatim pieces of advice for travel in avalanche terrain, in the provider's order (NVE gives them; the other sources none).",
    )
    mountain_weather: list[str] = Field(
        default_factory=list,
        description="Provider verbatim sentences of the mountain weather that goes with the bulletin, in the provider's order (NVE gives them; "
        "the other sources none).",
    )
    massif_weather: list[MassifWeatherStep] = Field(
        default_factory=list,
        description="Weather table of the bulletin, every 6 hours over the day it is for: wind at two altitudes, 0 °C isotherm, rain-snow limit. "
        "`meteofrance_bra` only, empty when not given. One value for the whole massif, not for a slope, a piste or a resort.",
    )
    massif_snow_cover: Optional[MassifSnowCover] = Field(
        default=None,
        description="Snow on the ground by altitude, north and south slopes. `meteofrance_bra` only, null when not given. "
        "One value for the whole massif, not for a slope, a piste or a resort.",
    )
    massif_fresh_snow: Optional[MassifFreshSnow] = Field(
        default=None,
        description="Fresh snow in 24 hours, day by day. `meteofrance_bra` only, null when not given. "
        "One range for the whole massif, not for a slope, a piste or a resort.",
    )
    bulletin_url: Optional[str] = Field(default=None, description="Official public bulletin page URL.")
    attribution: str = Field(..., description="Required attribution line and licence for this bulletin.")

    # For a bulletin without any date: the latest end of its neighbours (UTC epoch seconds, a type that is kept for a restart). Not
    # served: the source did not give it.
    _held_until: Optional[int] = PrivateAttr(default=None)

    @property
    def held_until(self) -> Optional[datetime]:
        return None if self._held_until is None else datetime.fromtimestamp(self._held_until, timezone.utc)

    def hold_until(self, end: datetime) -> None:
        self._held_until = int(end.timestamp())


class AvalancheStatus(StaleAge):
    """Compact avalanche summary attached to `PointResponse.avalanche` inside covered Alpine regions.

    Informative only: avalanche danger levels do not modify `local_alert_level`.
    """

    status: Literal["active", "confirmed_none"] = Field(
        ...,
        description="`active` when an in-validity bulletin covers this point; "
        "`confirmed_none` when the point lies in a covered territory with no currently active bulletin "
        "(off-season, or uncovered summer day). The block is null when the source cannot be read and no bulletin held is in force.",
    )
    covered_by: AvalancheSourceId = Field(..., description="Authoritative bulletin provider matched for this coordinate.")
    region_id: Optional[str] = Field(
        default=None, description="Matched EAWS/SLF micro-region identifier, `FR-BRA-<massif code>` or `NO-<NVE region id>`, when resolved."
    )
    region_name: Optional[str] = Field(default=None, description="Matched micro-region name, when resolved.")
    max_danger_level: Optional[int] = Field(default=None, ge=1, le=5, description="Highest danger level (1..5) in force, or null.")
    max_danger_label: Optional[str] = Field(
        default=None,
        description="CAAML label (`low`, `moderate`, `considerable`, `high`, `very_high`), or null.",
    )
    subdivision: Optional[str] = Field(default=None, description="SLF danger subdivision (`plus`, `neutral`, `minus`), when available.")
    problem_types: list[str] = Field(default_factory=list, description="Distinct CAAML problem types currently active for this zone.")
    valid_from: Optional[datetime] = Field(default=None, description="Validity start (UTC) of the active bulletin.")
    valid_until: Optional[datetime] = Field(default=None, description="Validity end (UTC) of the active bulletin.")
    unscheduled: bool = Field(default=False, description="True if SLF marks the active bulletin as unscheduled.")
    bulletin_url: str = Field(..., description="Official public bulletin page URL.")
    stale: bool = Field(default=False, description="True when served from stale cache after an upstream error.")
    attribution: str = Field(..., description="Required provider attribution and licence.")


class AvalancheCellRegion(StaleAge):
    """The answer for one region a grid cell touches (`cell_regions` of `GET /v1/avalanches`, ADR 0092).

    A client that sends the node of a grid cell instead of its position (the site, which keeps the visitor's position in the browser)
    reads here the bulletin of the region its position is in, found by itself on the outlines of the regions: the API never learns it.
    """

    region_id: str = Field(..., description="The region: a Météo-France BRA massif (`FR-BRA-<code>`) or an Euregio micro-region.")
    region_name: Optional[str] = Field(default=None, description="Its name, when the outlines or the bulletin give one.")
    covered_by: AvalancheSourceId = Field(..., description="The provider of its bulletin (`meteofrance_bra` or `euregio_avalanche`).")
    status: Literal["active", "confirmed_none", "unavailable"] = Field(
        ...,
        description="`active` (a bulletin in force), `confirmed_none` (no bulletin in force: off season, or none published for it) or "
        "`unavailable` (its bulletin could not be read now, or this instance has no Météo-France key).",
    )
    max_danger_level: Optional[int] = Field(default=None, ge=1, le=5, description="Maximum active danger level (1..5) of its bulletin, or null.")
    max_danger_label: Optional[str] = Field(default=None, description="CAAML danger label for `max_danger_level`, or null.")
    bulletins: list[AvalancheBulletin] = Field(default_factory=list, description="Its bulletins (active by default; includes expired if requested).")
    stale: bool = Field(default=False, description="True when served from stale cache.")
    attribution: Optional[str] = Field(default=None, description="Required provider attribution and licence, when its source was consulted.")


class AvalancheResponse(StaleAge):
    """Full response returned by `GET /v1/avalanches`."""

    version: str
    server_utc: datetime
    query: AvalancheQuery
    status: AvalancheFeedStatus = Field(
        ...,
        description="`active` (current bulletin in force), `confirmed_none` (in coverage, no active bulletin right now), "
        "`outside_coverage` (outside SLF CH/LI, Euregio AT-07/IT-32-BZ/IT-32-TN, the Météo-France BRA massifs and the NVE forecast regions of "
        "Norway), or `unavailable` (upstream error without cache, or with a last answer in which no bulletin is in force any more, `meteofrance_bra` covers the point but this instance has no Météo-France key, "
        "or NVE's answer has no entry for the region of the point).",
    )
    covered_by: Optional[AvalancheSourceId] = Field(
        default=None,
        description="Provider that covers the point (`slf_avalanche`, `euregio_avalanche`, `meteofrance_bra` or `nve_avalanche`).",
    )
    note: str = Field(..., description="Explicit explanation of validity, off-season status, or coverage boundary.")
    region_id: Optional[str] = Field(default=None, description="Matched micro-region ID, when resolved.")
    region_name: Optional[str] = Field(default=None, description="Matched micro-region name, when resolved.")
    max_danger_level: Optional[int] = Field(default=None, ge=1, le=5, description="Maximum active danger level (1..5), or null.")
    max_danger_label: Optional[str] = Field(default=None, description="CAAML danger label for `max_danger_level`, or null.")
    bulletins: list[AvalancheBulletin] = Field(default_factory=list, description="Matching bulletins (active by default; includes expired if requested).")
    stale: bool = Field(default=False, description="True when served from stale cache.")
    attribution: Optional[str] = Field(default=None, description="Required provider attribution and licence, when a source was consulted.")
    cell_regions: list[AvalancheCellRegion] = Field(
        default_factory=list,
        description="With `cell`: the answer for every Météo-France BRA massif and every Euregio micro-region the grid cell of the position "
        "touches (the square of side `cell` around it, widened by the matching tolerance), the region of the position itself included. "
        "Empty without `cell`. The other fields stay the answer at the position.",
    )
