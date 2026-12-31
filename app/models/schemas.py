"""Pydantic models of the Vigie API.

Convention used everywhere in this module: a value that the providers did not
supply is ``None`` (JSON ``null``) and is sent as an empty field in the
embedded frame. No model carries a default number that stands in for missing
data (see ``docs/decisions/0001-two-repos-no-fabricated-data-frame-format.md``).

The models cover:

1. The compact snapshot served to embedded displays (``/v1/snapshot``).
2. The GPS / marine point profile (``/v1/point``).
3. GeoJSON (IETF RFC 7946) hazards (``/v1/geojson/hazards``).
4. OASIS CAP 1.2 alerts (``/v1/cap/alerts``).
5. Collector health and circuit-breaker state (``/v1/providers``).

Credits: every block of data from one source carries an ``attribution`` field, the text its source asks
for (``app/attribution.py`` holds them all, ``SOURCES.md`` lists them). A response that mixes blocks
names the credit of its own fields (``weather_attribution``, ``space_weather_attribution``). The
credit is ``None`` when the block holds no data. The compact embedded frame has no such field.
"""

from __future__ import annotations

import os
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import (
    BaseModel,
    Field,
    PrivateAttr,
    SerializerFunctionWrapHandler,
    computed_field,
    field_validator,
    model_serializer,
)

from app.attribution import hazard_credit, merge_credits, place_credit
from app.kept_position import kept_degree
from app.models.avalanches import AvalancheStatus
from app.models.drought import DroughtStatus
from app.models.ensemble import Probabilities
from app.models.measured_fog import MeasuredFog
from app.models.places import NearPlace
from app.models.pollens import PollenStatus
from app.models.shortterm import ShortTerm
from app.models.storms import Storms
from app.public_errors import PublicErrorText


def cap_sender() -> str:
    """Return the CAP ``sender`` value: ``VIGIE_CAP_SENDER`` or the neutral ``vigie-api``."""
    return os.environ.get("VIGIE_CAP_SENDER", "").strip() or "vigie-api"


class SeverityLevel(str, Enum):
    """Unified severity levels."""

    GREEN = "GREEN"
    YELLOW = "YELLOW"
    ORANGE = "ORANGE"
    RED = "RED"


SEVERITY_RANK: dict[SeverityLevel, int] = {
    SeverityLevel.GREEN: 0,
    SeverityLevel.YELLOW: 1,
    SeverityLevel.ORANGE: 2,
    SeverityLevel.RED: 3,
}


class HazardCategory(str, Enum):
    """Normalized categories of natural hazards."""

    EARTHQUAKE = "EARTHQUAKE"
    TSUNAMI = "TSUNAMI"
    VOLCANO = "VOLCANO"
    HURRICANE = "HURRICANE"
    TORNADO = "TORNADO"
    FLOOD = "FLOOD"
    EXTREME_RAIN = "EXTREME_RAIN"
    WILDFIRE = "WILDFIRE"
    SOLAR_STORM = "SOLAR_STORM"


class CircuitState(str, Enum):
    """States of the circuit breaker wrapped around each external collector."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class QuotaLimitStatus(BaseModel):
    """One limit of a published quota."""

    window_s: int = Field(..., description="Length of the sliding window (seconds)")
    limit: float = Field(..., description="The limit the provider publishes for that window (calls)")
    budget: float = Field(..., description="What the API lets through (the limit times VIGIE_BUDGET_FRACTION)")
    used: float = Field(..., description="Weight sent in that window, by every provider that shares the quota")


class QuotaStatus(BaseModel):
    """The published quota of a provider and how much of it is used."""

    group: str = Field(..., description="Providers that share this quota have the same group")
    source_url: str = Field(..., description="Page that publishes the quota (for a ceiling this API sets itself, the page of this project that states it)")
    exhausted: bool = Field(..., description="True when the budget refuses a request: the cache is served, flagged stale")
    limits: list[QuotaLimitStatus]


SELF_HOSTED_FALLBACK_REASONS = ("late", "unreachable", "set_aside", "error", "no_data")


class SelfHostedUse(BaseModel):
    """How a collector used its self-hosted Open-Meteo instance since the API started (ADR 0039 and its amendment)."""

    calls: int = Field(..., ge=0, description="Requests sent to the self-hosted instance")
    late: int = Field(..., ge=0, description="Of those, the requests it did not answer in time")
    unreachable: int = Field(..., ge=0, description="Of those, the requests that found no connection to it")
    kept_answers: int = Field(
        ...,
        ge=0,
        description="Answers already held for the same request, served (stale) instead of asking the public API because the "
        "instance was late, unreachable or left aside",
    )
    public_fallbacks: int = Field(..., ge=0, description="Requests sent to the public Open-Meteo API instead")
    public_fallback_reasons: dict[str, int] = Field(
        ...,
        description="The public requests by reason: `late` (not answered in time), `unreachable` (no connection), `set_aside` "
        "(not asked: left aside after failures), `error` (an error answer or no JSON), `no_data` (an answer without a single "
        "value); the first three only when no answer recent enough was held",
    )
    missing_vars: dict[str, int] = Field(
        default_factory=dict,
        description="Requested variables returned entirely null in accepted self-hosted answers, counted per place "
        "(e.g. `current.wind_speed_10m`)",
    )


class SecondSourceUse(BaseModel):
    """How a forecast map used its second way to its model since the API started: the AROME packages of data.gouv.fr when Météo-France's
    API portal failed (ADR 0070)."""

    source: str = Field(..., description="Where the second way reads (the dataset and its licence)")
    frames: int = Field(..., ge=0, description="Frames of the map made from it")
    requests: int = Field(..., ge=0, description="Requests this map sent to it (ranges of bytes of its files)")
    bytes: int = Field(..., ge=0, description="Bytes this map read from it")
    portal_failures: int = Field(
        ..., ge=0, description="Requests to the portal that failed (or could not be sent: its call budget used up) and sent the map to it"
    )
    last_used_utc: Optional[int] = Field(default=None, description="UTC timestamp of the last frame made from it; null when none was")
    last_portal_error: PublicErrorText = Field(default=None, description="The last failure of the portal that sent the map to it")


class ProviderHealth(BaseModel):
    """Live health of one external data provider."""

    provider_id: str = Field(..., description="Unique collector identifier")
    name: str = Field(..., description="Human-readable name of the agency or API")
    domain: str = Field(..., description="Domain (seismic, disasters, weather, marine, space)")
    is_fallback: bool = Field(default=False, description="True for a backup provider")
    healthy: bool = Field(..., description="Operational (circuit closed or a cached value exists)")
    circuit_state: CircuitState = Field(default=CircuitState.CLOSED, description="Circuit breaker state")
    latency_ms: float = Field(default=0.0, description="Exponential moving average of the latency (ms)")
    consecutive_failures: int = Field(default=0, description="Consecutive failures")
    last_success_utc: Optional[int] = Field(default=None, description="UTC timestamp of the last success")
    cache_age_s: Optional[int] = Field(default=None, description="Age of the cached data (seconds)")
    data_updated_utc: Optional[int] = Field(
        default=None,
        description="The newest update time the provider's own cached answers carry (not when we read them); null when none carries one",
    )
    data_age_s: Optional[int] = Field(
        default=None,
        description="Seconds since `data_updated_utc`; null when the provider's answers carry no time (unknown, not fresh)",
    )
    last_error: PublicErrorText = Field(default=None, description="Last error message, if any (no request, position or private host)")
    calls_24h: int = Field(
        default=0,
        ge=0,
        description="Requests sent to the provider's own API in the last 24 hours, the ones held to its quota. A request to a self-hosted "
        "Open-Meteo instance is not in it (outside that quota): it is counted in `self_hosted.calls`, so 0 here does not mean unused",
    )
    weight_24h: float = Field(
        default=0.0,
        ge=0.0,
        description="Weight of those requests (Open-Meteo counts a large request as several calls; 1 per request elsewhere)",
    )
    quota: Optional[QuotaStatus] = Field(
        default=None, description="Published quota and its use; null when the provider publishes none (not verified)"
    )
    budget_refusals: int = Field(
        default=0, ge=0, description="Requests not sent since the start because the budget was exhausted"
    )
    self_hosted: Optional[SelfHostedUse] = Field(
        default=None,
        description="Its use of a self-hosted Open-Meteo instance since the start; null when it has asked none (no instance set, "
        "or not asked yet)",
    )
    second_source: Optional[SecondSourceUse] = Field(
        default=None,
        description="Its use of a second way to its model since the start (the forecast maps: the AROME packages of data.gouv.fr when the "
        "portal fails, ADR 0070); null when it has none",
    )


class GPSCoordinates(BaseModel):
    """GPS position and motion vector (boat / vehicle mode)."""

    lat: float = Field(..., ge=-90.0, le=90.0, description="WGS84 latitude in decimal degrees")
    lon: float = Field(..., ge=-180.0, le=180.0, description="WGS84 longitude in decimal degrees")
    sog_knots: Optional[float] = Field(default=None, ge=0.0, description="Speed over ground (knots)")
    cog_deg: Optional[float] = Field(default=None, ge=0.0, lt=360.0, description="Course over ground (degrees)")
    elevation_m: Optional[int] = Field(
        default=None,
        description="Altitude (m) the weather was asked for (`elevation`, rounded to the metre); null when none was asked: the weather "
        "is then the one of the forecast cell, at its own altitude",
    )


class CurrentWeather(BaseModel):
    """Current weather conditions. Every field is ``None`` when the provider did not supply it."""

    temp_c: Optional[float] = Field(default=None, description="Temperature at 2 m (deg C)")
    feels_like_c: Optional[float] = Field(default=None, description="Apparent temperature (deg C)")
    humidity_pct: Optional[int] = Field(default=None, ge=0, le=100, description="Relative humidity (%)")
    pressure_hpa: Optional[float] = Field(default=None, description="Mean sea-level pressure (hPa)")
    wind_kmh: Optional[float] = Field(default=None, ge=0.0, description="Wind speed at 10 m (km/h)")
    gust_kmh: Optional[float] = Field(default=None, ge=0.0, description="Wind gusts at 10 m (km/h), never below `wind_kmh`")
    wind_deg: Optional[int] = Field(default=None, ge=0, le=360, description="Wind direction (degrees)")
    rain_1h_mm: Optional[float] = Field(
        default=None, ge=0.0, description="Precipitation reported by the provider for the current period (mm)"
    )
    weather_code: Optional[int] = Field(
        default=None,
        description="WMO weather interpretation code. In `/v1/point`, where the radar of Météo-France is read for the rain of now "
        "(`rain_nowcast.wet_now_source` `radar`, ADR 0082, 0100 and 0101), the radar overrides the model: rain now "
        "(`rain_nowcast.wet_now`) turns a code without precipitation into rain (61, 63, 65, or snow 71, 73, 75 under 0.5 deg C, at "
        "the strongest rate measured within 1 km of the place, else at the rate of the forecast's step of now); rain measured on "
        "the place sets the "
        "intensity of the model's rain (61, 63, 65) or showers (80, 81, 82), and turns its drizzle (51 to 55) into rain at a "
        "moderate or heavy rate (slight below 2 mm/h, heavy from 8); no rain now with no rain measured within 1 km turns a "
        "code of rain (61 to 65, 80 to 82) into 3 (overcast); `model_weather_code` then keeps the model's code. In metropolitan France, on an instance that reads the clouds Meteosat sees "
        "(ADR 0134), a sky without rain nor fog (0 to 3) follows the image when it is dry around, and `model_weather_code` stays null",
    )
    model_weather_code: Optional[int] = Field(
        default=None,
        description="The weather code of the model when the radar changed `weather_code` (ADR 0082 and 0101); null when it did not",
    )
    uv_index: Optional[float] = Field(default=None, ge=0.0, description="UV index")
    aqi_eu: Optional[int] = Field(default=None, ge=0, description="European air quality index (EAQI)")


class ZoneDailyForecast(BaseModel):
    """Daily forecast of a watched zone of the compact snapshot. Every numeric field is ``None`` when the provider did not supply it."""

    date: str = Field(..., description="Local calendar day, ISO 8601 (YYYY-MM-DD)")
    code: Optional[int] = Field(
        default=None,
        description="WMO weather code of the day: the most severe of its daytime hours, 8:00 to 20:00 local time (ADR 0127). A rain of "
        "the night alone is in `rain_mm` and in the hours, not in this code. When a daytime hour is unknown: the code "
        "the source itself gives for the day, else null. From MET Norway, the only one to start at the present hour, that of the hours left. "
        "Snow of air at 4 °C or more is told as rain (ADR 0136), and no rain is told on a dry day (ADR 0127)",
    )
    tmin: Optional[float] = Field(default=None, description="Minimum temperature (deg C)")
    tmax: Optional[float] = Field(default=None, description="Maximum temperature (deg C)")
    rain_mm: Optional[float] = Field(default=None, ge=0.0, description="Daily precipitation total (mm)")
    rain_probability_pct: Optional[int] = Field(
        default=None, ge=0, le=100, description="Maximum precipitation probability of the day (%)"
    )
    wind_max: Optional[float] = Field(default=None, ge=0.0, description="Maximum wind speed of the day (km/h)")
    uv_max: Optional[float] = Field(default=None, ge=0.0, description="Maximum UV index of the day")
    sunshine_h: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=24.0,
        description="Hours of sunshine of the day (Open-Meteo's sunshine duration: direct normal irradiance above 120 W/m2, the WMO "
        "threshold, calculated from the model's radiation)",
    )
    snowfall_cm: Optional[float] = Field(
        default=None, ge=0.0, description="Fresh snow of the day (cm), as the model gives it (Open-Meteo's snowfall sum); 0 when its hours of snow are all at 4 °C or more"
    )


class NightRain(BaseModel):
    """The rain of one night, 20:00 to 8:00 local time: ``night_rain`` of a day of ``/v1/point``."""

    rain_mm: float = Field(ge=0.0, description="Rain of the night (mm), without the hours of snow; of what is left of it once it has begun")
    peak_mm_h: float = Field(ge=0.0, description="Rain of its wettest hour (mm)")
    heavy: bool = Field(description="A heavy rain is forecast in the night: 2.5 mm or more in one hour, or 10 mm or more in all (ADR 0128)")


class TimedTemperature(BaseModel):
    """A temperature and its hour: ``night_low`` and ``day_high`` of a day of ``/v1/point``."""

    temp_c: float = Field(description="Temperature (deg C)")
    time_utc: int = Field(description="Its hour (Unix time, UTC): the first one when several hours reach it")
    whole: bool = Field(
        description="Every hour of the night (of the day) is still to come. False once it has begun: this is then the lowest (the highest) "
        "of what is left of it, which `tmin` and `tmax` may exceed"
    )


class DailyForecast(ZoneDailyForecast):
    """Daily forecast of ``/v1/point``: the zone's, with the wind of the day worked out from its hours (kept out of the compact
    snapshot, whose budget it would exceed and whose display does not read it)."""

    wind_deg: Optional[int] = Field(
        default=None,
        ge=0,
        le=359,
        description="Direction the wind comes from for most of the day (degrees, 0 = north): the mean of the hourly directions "
        "weighted by the hourly wind speed, as Open-Meteo's dominant wind direction. Ours, worked out from the hours of the "
        "forecast; unknown when fewer than 18 of the 24 hours are known or the winds cancel out",
    )
    gust_max: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Strongest hourly gust of the day (km/h). Ours, worked out from the hours of the forecast; unknown when fewer "
        "than 18 of the 24 hours have a gust; never below `wind_max`",
    )
    night_rain: Optional[NightRain] = Field(
        default=None,
        description="Rain of the night that follows the day, from 20:00 to 8:00 local time, worked out by Vigie from `rain_hourly`: the "
        "code of the day is that of its daytime and does not show it (ADR 0128). With `compact=false` only, from today to the fifth day "
        "after it; the key is left out when the night is unknown, never for a dry one",
    )

    night_low: Optional[TimedTemperature] = Field(
        default=None,
        description="Lowest temperature of the night that ends in the morning of the day, from the sunset of the day before to one hour after "
        "the sunrise, worked out by Vigie from `temp_hourly` (ADR 0142): one low a night, where `tmin` is that of the 24 hours of the date. "
        "With `compact=false` only; the key is left out when the night is over or one of its hours is unknown",
    )
    day_high: Optional[TimedTemperature] = Field(
        default=None,
        description="Highest temperature of the day from its sunrise to its sunset, worked out as `night_low` (ADR 0142); the key is left out "
        "when the day is over or one of its hours is unknown",
    )
    icon_certainty: Optional[Literal["low", "medium", "high"]] = Field(
        default=None,
        description="On trial (ADR 0151). How far ECMWF's 51 scenarios agree with what `code` says of the rain from 8:00 to 20:00, from the "
        "fourth to the thirteenth day after today in metropolitan France: `low` under 40 % of them, `medium` under 75 %, else `high`. Over 47 "
        "days of one autumn, icons made from ECMWF's single forecast were right about 1 time of 3, 2 of 3 and 9 of 10 at these levels; `code`, which can come "
        "from several models, was not measured, nor any winter. With `compact=false` "
        "only; the key is left out when it is unknown or not switched on, which never means a sure day",
    )
    #: Its code if it is dry (``app/collectors/dry_code.py``), from the very hours ``code`` comes from: it goes with the day, out of the answers.
    _code_if_dry: Optional[int] = PrivateAttr(default=None)

    @model_serializer(mode="wrap")
    def _leave_out_what_is_unknown(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """The answers that never tell the night (compact, ``/v1/points``) read as they always did."""
        data = handler(self)
        for key in ("night_rain", "night_low", "day_high", "icon_certainty"):
            data = _without_keys_when(data, getattr(self, key) is None, key)
        return data


class HourlyWeatherPoint(BaseModel):
    """One hour of the point weather forecast (up to 72 hours), the hour that starts at ``time_utc`` (ADR 0080).

    An instant value (temperature, wind, direction, clouds, pressure, freezing level, day or night) is the forecast at
    ``time_utc``; an amount over the hour (precipitation, its probability, the gust, the UV index, the radiation) covers the hour
    from ``time_utc`` to one hour later, even where the source labels it by the end of that hour. Every field a provider did not
    supply is ``None``."""

    time_utc: int = Field(
        ...,
        description="Start of the hour, UTC epoch seconds: the instant values are the forecast at this time, the amounts over "
        "the hour cover the hour that starts at it",
    )
    temp_c: Optional[float] = Field(default=None, description="Temperature at 2 m (deg C)")
    feels_like_c: Optional[float] = Field(default=None, description="Apparent temperature (deg C)")
    dew_point_c: Optional[float] = Field(default=None, description="Dew point temperature at 2 m (deg C)")
    precipitation_mm: Optional[float] = Field(
        default=None, ge=0.0, description="Precipitation total of the hour that starts at `time_utc` (mm)"
    )
    precipitation_probability_pct: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
        description="Precipitation probability of the hour that starts at `time_utc` (%). In metropolitan France, on an instance with its "
        "own Open-Meteo, it is worked out by Vigie: the share of ECMWF's ensemble corrected from the measures of rain gauges for one hour "
        "alone (ADR 0120); the steps of `medium_hourly` keep the share, for their three hours",
    )
    precipitation_probability_3h_pct: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
        description="What `precipitation_probability_pct` is corrected from (%): the share of ECMWF's ensemble with rain over the three "
        "hours around `time_utc`, as the source gives it. Null where the probability is not corrected: elsewhere than in metropolitan "
        "France, in `medium_hourly`, and while the source cannot be read",
    )
    wind_kmh: Optional[float] = Field(default=None, ge=0.0, description="Wind speed at 10 m (km/h)")
    wind_gust_kmh: Optional[float] = Field(
        default=None, ge=0.0, description="Strongest wind gust at 10 m of the hour that starts at `time_utc` (km/h), never below `wind_kmh`"
    )
    wind_deg: Optional[int] = Field(default=None, ge=0, le=360, description="Wind direction at 10 m (degrees)")
    cloud_cover_pct: Optional[int] = Field(default=None, ge=0, le=100, description="Total cloud cover (%)")
    cloud_low_pct: Optional[int] = Field(default=None, ge=0, le=100, description="Low-level cloud cover (%)")
    cloud_mid_pct: Optional[int] = Field(default=None, ge=0, le=100, description="Mid-level cloud cover (%). Where the clouds of now follow the image of Meteosat (ADR 0134), what the image adds is put here: its height is not known")
    cloud_high_pct: Optional[int] = Field(default=None, ge=0, le=100, description="High-level cloud cover (%)")
    pressure_hpa: Optional[float] = Field(default=None, ge=0.0, description="Mean sea-level pressure (hPa)")
    uv_index: Optional[float] = Field(
        default=None, ge=0.0, description="Mean UV index of the hour that starts at `time_utc`"
    )
    shortwave_wm2: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Mean shortwave solar radiation on a horizontal surface over the hour that starts at `time_utc` (W/m2)",
    )
    weather_code: Optional[int] = Field(
        default=None,
        ge=0,
        le=99,
        description="WMO weather interpretation code of the hour that starts at `time_utc`: its precipitation is that hour's "
        "(with Open-Meteo, its clouds and fog are the forecast at the end of the hour). With Open-Meteo, a code of drizzle or rain beside less than "
        "0.1 mm is given as that of the clouds; the hour in progress takes the code of `current` when it rains now (ADR 0127). "
        "Snow of air at 4 °C or more is told as rain (ADR 0136)",
    )
    is_day: Optional[bool] = Field(default=None, description="True during local daylight, False at night, null when unknown")
    freezing_level_m: Optional[int] = Field(
        default=None,
        description="Freezing level (iso 0): the altitude of the 0 °C isotherm, in m above sea level, from GFS 0.25° alone through "
        "Open-Meteo (also on the hours of the Météo-France models, which have none), asked without the altitude: the same at every "
        "`elevation` asked at a place. A model of about 25 km: in a valley or below a summit the air at the ground can be on the "
        "other side of 0 °C (compare with `temp_c`). Null when it cannot be read; never another model's (ADR 0103)",
    )

    def model_post_init(self, context: Any, /) -> None:
        """One set of field names for every hour that was given all its fields, instead of one set each.

        pydantic keeps in each instance the set of the fields it was given: over 2 KiB for these 19 names, more than the values of
        the hour, in each of the hundreds of thousands of hours the weather caches hold. Sharing it is safe because it is complete:
        setting a field adds a name it has already, and ``model_copy`` works on a copy of it. An hour given only some of its fields
        keeps its own set, and so does a subclass, whose fields are not these."""
        if type(self) is HourlyWeatherPoint and len(self.__pydantic_fields_set__) == len(_ALL_HOUR_FIELDS):
            object.__setattr__(self, "__pydantic_fields_set__", _ALL_HOUR_FIELDS)


# A plain ``set``, not a ``frozenset``: pydantic calls ``add`` and ``update`` on it (``HourlyWeatherPoint.model_post_init``).
_ALL_HOUR_FIELDS: set[str] = set(HourlyWeatherPoint.model_fields)


class ComparedWithYesterday(BaseModel):
    """Today's warmest hour against yesterday's, 8:00 to 20:00 local time: ``compared_with_yesterday`` of ``/v1/point``."""

    date: str = Field(description="The day compared with the one before it, at the place (YYYY-MM-DD)")
    until_utc: int = Field(
        description="20:00 of that day (UTC epoch seconds). From then on the day is over: a client no longer announces the difference by itself, on a "
        "home page or in a notification; a page opened to look at the two days still shows it"
    )
    today_max_c: float = Field(description="Warmest hour of today, 8:00 to 20:00, as forecast now (deg C)")
    yesterday_max_c: float = Field(
        description="Warmest hour of yesterday, 8:00 to 20:00 (deg C): calculated by the same models at the same place, not measured by a station"
    )
    difference_c: float = Field(description="`today_max_c` minus `yesterday_max_c` (deg C); above 0, today is warmer")
    notable: bool = Field(description="The difference is worth a mention: 3 deg C or more once written as a whole figure, so 2.5 either way (round the difference without its sign, ADR 0141)")
    today_hours_c: list[Optional[float]] = Field(
        description="Temperature at each hour of today, 0:00 to 23:00 local time (24 values, deg C), calculated then forecast; null when unknown"
    )
    yesterday_hours_c: list[Optional[float]] = Field(
        description="Temperature at each hour of yesterday, 0:00 to 23:00 local time (24 values, deg C), calculated by the same models; null when unknown"
    )


class PressureHistoryPoint(BaseModel):
    """One past hourly mean sea-level pressure sample (up to 24 hours before now)."""

    time_utc: int = Field(..., description="Start of the hour, UTC epoch seconds")
    pressure_hpa: Optional[float] = Field(default=None, ge=0.0, description="Mean sea-level pressure (hPa)")


class AirHourlyPoint(BaseModel):
    """One hour of the air quality forecast (up to 72 hours, CAMS via Open-Meteo). Missing values are ``None``."""

    time_utc: int = Field(..., description="Start of the hour, UTC epoch seconds")
    pm2_5: Optional[float] = Field(default=None, ge=0.0, description="PM2.5 particles (ug/m3)")
    pm10: Optional[float] = Field(default=None, ge=0.0, description="PM10 particles (ug/m3)")
    ozone: Optional[float] = Field(default=None, ge=0.0, description="Ozone O3 (ug/m3)")
    nitrogen_dioxide: Optional[float] = Field(default=None, ge=0.0, description="Nitrogen dioxide NO2 (ug/m3)")
    dust: Optional[float] = Field(default=None, ge=0.0, description="Desert dust / volcanic ash (ug/m3)")
    european_aqi: Optional[int] = Field(default=None, ge=0, description="European air quality index (EAQI)")


class RainHourly(BaseModel):
    """The precipitation hour by hour over the days of the forecast (14 at most), from the hour in progress (``/v1/point``
    with ``compact=false``), for a chart of the rain of each day.

    The hours `hourly` gives come first, from its source (the Météo-France models in France); the later ones come from
    Open-Meteo's hourly forecast (its global models), asked up to the 14 days of `daily`. An hour no source gives is null,
    never 0."""

    start_utc: int = Field(description="Start of the first hour (UTC epoch seconds): the hour in progress")
    interval_minutes: int = Field(default=60, description="Length of a step of `mm_per_step` (minutes)")
    mm_per_step: list[Optional[float]] = Field(
        description="Precipitation (mm) of each hour from `start_utc` on, 336 at most; null for an hour no source gives",
    )


class SkyHourly(BaseModel):
    """The clouds by level and the solar radiation hour by hour over the days of the forecast (14 at most), from the hour in
    progress (``/v1/point`` with ``compact=false``), for the clouds and the light of each day: when the sun will shine on
    solar panels, for instance.

    Same hours and same sources as `rain_hourly`: those of `hourly` first, then Open-Meteo's. A step is the hour that starts
    at its time: its clouds are the forecast at that time, its radiation the mean over that hour. A value no source gives is
    null, never 0."""

    start_utc: int = Field(description="Start of the first hour (UTC epoch seconds): the hour in progress")
    interval_minutes: int = Field(default=60, description="Length of a step (minutes)")
    cloud_low_pct: list[Optional[int]] = Field(description="Low-level cloud cover (%) of each step, 336 at most")
    cloud_mid_pct: list[Optional[int]] = Field(description="Mid-level cloud cover (%) of each step; what the image of Meteosat adds is put here, its height not being known (ADR 0134)")
    cloud_high_pct: list[Optional[int]] = Field(description="High-level cloud cover (%) of each step")
    shortwave_wm2: list[Optional[int]] = Field(
        description="Mean shortwave solar radiation on a horizontal surface over each step (W/m2), 0 at night. Where the clouds of now follow the image of Meteosat (ADR 0134), it follows them too; that of `hourly` stays the forecast's",
    )


class TempHourly(BaseModel):
    """The air temperature hour by hour over the days of the forecast (14 at most), from the hour in progress
    (``/v1/point`` with ``compact=false``), for one temperature curve over the days: when a day will be at its warmest and at
    its coldest, which a daily minimum and maximum do not say.

    Same hours and same sources as `rain_hourly`: those of `hourly` first, then Open-Meteo's. A step is the temperature at
    the start of its hour, an instant, as `temp_c` of an hour of `hourly`. A value no source gives is null, never 0.

    Where one forecast gives way to another (Open-Meteo after the hours of `hourly`, or inside them from 48 hours ahead on in
    France under 500 m, or an older run of a model inside Open-Meteo), the step between the two is spread by Vigie over the
    six hours after the seam, which `seams_utc` lists."""

    start_utc: int = Field(description="Start of the first hour (UTC epoch seconds): the hour in progress")
    interval_minutes: int = Field(default=60, description="Length of a step of `temp_c` (minutes)")
    temp_c: list[Optional[float]] = Field(
        description="Air temperature at 2 m (degrees Celsius) at the start of each hour from `start_utc` on, 336 at most; "
        "null for an hour no source gives",
    )
    seams_utc: list[int] = Field(
        default_factory=list,
        description="Start of each hour (UTC epoch seconds) where one forecast gives way to another: the temperatures of the five "
        "hours after it are moved by Vigie, so that the step between the two forecasts is spread over six hours instead of drawn in "
        "one (calculated by Vigie, not by a source); empty when none was found",
    )


class CodeHourly(BaseModel):
    """The WMO weather code hour by hour over the days of the forecast (14 at most), from the hour in progress
    (``/v1/point`` with ``compact=false``), to draw the kind of weather (rain, drizzle, snow, fog, thunder) under the clouds
    of each hour: ``hourly`` gives it for 72 hours and ``daily`` one a day.

    Same hours and same sources as `temp_hourly`: those of `hourly` first, then Open-Meteo's. A step is the code of the hour
    that starts at its time, as `weather_code` of an hour of `hourly`. A value no source gives is null, never 0 (clear sky).
    Beyond about +72 h the sources are no finer than 3 hours (then 6 hours beyond +144 h): neighbouring steps then repeat."""

    start_utc: int = Field(description="Start of the first hour (UTC epoch seconds): the hour in progress")
    interval_minutes: int = Field(default=60, description="Length of a step of `code` (minutes)")
    code: list[Optional[int]] = Field(
        description="WMO weather code of each hour from `start_utc` on, 336 at most; null for an hour no source gives",
    )


class MoonPass(BaseModel):
    """One pass of the Moon over the place, from its rise to its set, at its highest at the transit (``moon`` of ``/v1/point``).

    Computed by Vigie with astronomy-engine, as seen from the place at sea level, refraction included: no provider."""

    rise_utc: Optional[int] = Field(
        default=None,
        description="When the top of the Moon rises (UTC epoch seconds); null when it was already up 0.7 day before the transit "
        "(far north or south)",
    )
    transit_utc: int = Field(description="When the Moon crosses the meridian, at its highest (UTC epoch seconds)")
    set_utc: Optional[int] = Field(
        default=None,
        description="When the top of the Moon sets (UTC epoch seconds); null when it is still up 0.7 day after the transit",
    )
    altitude_deg: float = Field(description="The height of the Moon at the transit (degrees)")
    illuminated: float = Field(ge=0.0, le=1.0, description="The lit fraction of the Moon's disc at the transit")
    waxing: bool = Field(description="True while the Moon grows (from the new to the full Moon)")
    bright_limb_deg: int = Field(
        ge=0,
        lt=360,
        description="Where the lit side of the disc faces at the transit, as seen from the place: degrees clockwise from the top of "
        "the disc (90: the right, as a waxing Moon seen from France; 270: the left, as a waxing Moon seen from New Caledonia)",
    )


class MoonSky(BaseModel):
    """The passes of the Moon over the place from the day before to 15 days ahead (``/v1/point`` with ``compact=false``), to draw
    its path as the Sun's: a pass that starts one day and ends the next is one pass; a day can have no rise or no set."""

    passes: list[MoonPass] = Field(default_factory=list, description="The passes in order, each keyed by its transit")


class RainNowcast(BaseModel):
    """The rain of four 15-minute steps around the next hour (two over the next half hour in Martinique and Guadeloupe), and
    the latest observed radar frame.

    ``start_utc`` is the start of the first step; the times of the steps depend on the source of the rain:

    - **Météo-France's radar extended by Vigie**, in Martinique and Guadeloupe when the instance has a vigie-meteo gateway
      (``horizon_minutes`` is then 30, ADR 0050): the latest image of the ANTILLES radar mosaic moved along the motion of the
      showers measured over the last 30 minutes. Six 5-minute rates in ``rate_5m_mm_h`` and two 15-minute amounts in
      ``mm_per_step``, from the end of that image (``start_utc``, up to 20 minutes before ``server_utc``); nothing beyond 30
      minutes.
    - **Météo-France PIAF**, in France when the instance has a vigie-meteo gateway (``rate_5m_mm_h`` is then set): the twelve
      5-minute rates from the 5-minute boundary at which the rain was read, summed by three. The four steps are the hour that
      starts there, and ``start_utc`` is also the start of the first 5-minute rate.
    - **Otherwise Open-Meteo's ``minutely_15`` precipitation** (its public API, or in France the Météo-France models AROME and
      ARPEGE read through the gateway, in the same format). Open-Meteo gives each value as the sum of the 15 minutes
      **before** its time, and its first time is the start of the quarter-hour in which it answered: the first step is the
      quarter-hour that ended then, the second the quarter-hour in progress, the last two the next ones. This API keeps an
      answer up to 15 minutes, and the gateway keeps its own (15 minutes by default, ``METEO_FORECAST_TTL_SECONDS`` of
      vigie-meteo): ``start_utc`` is then 15 to 45 minutes before ``server_utc``, up to 60 through the gateway, and older for
      an answer served from an expired cache (``weather_provider`` ends with "(stale cache)").
    """

    interval_minutes: int = Field(default=15, description="Length of a step of `mm_per_step` (minutes)")
    horizon_minutes: int = Field(
        default=60,
        description="How long the steps cover from `start_utc` (minutes): 60, or 30 with Météo-France's radar extended by Vigie "
        "(Martinique and Guadeloupe), where nothing is said of the rain beyond the half hour",
    )
    start_utc: Optional[int] = Field(
        default=None,
        description="Start of the first step of `mm_per_step` (UTC epoch seconds); step i covers `start_utc + i * "
        "interval_minutes * 60` to the start of the next one. With Météo-France PIAF it is the 5-minute boundary at which the "
        "rain was read, also the start of the first rate of `rate_5m_mm_h`; with Open-Meteo it is 15 to 45 minutes before "
        "`server_utc`, up to 60 through the Météo-France gateway (the first step is already over). null when `mm_per_step` is "
        "null or the provider gave no readable time",
    )
    mm_per_step: Optional[list[float]] = Field(
        default=None,
        description="Precipitation (mm) of four consecutive 15-minute steps from `start_utc`, oldest first (two with "
        "`horizon_minutes` 30: Météo-France's radar extended by Vigie, the half hour from the end of its latest image). With "
        "Météo-France PIAF (`rate_5m_mm_h` set) they are the hour from the 5-minute boundary at which the rain was read; "
        "otherwise they are Open-Meteo's `minutely_15` values, each the sum of the 15 minutes before its time, so the first "
        "step is a quarter-hour already over and the second the quarter-hour in progress when the provider answered (one or "
        "two quarter-hours before `server_utc` when the answer was kept in a cache). null when unknown",
    )
    rate_5m_mm_h: Optional[list[float]] = Field(
        default=None,
        description="Rain rate (mm/h) of each 5-minute step of the hour from `start_utc` on (twelve values), from "
        "Météo-France PIAF, or of the half hour (six values, 0 under 0.5 mm/h) from Météo-France's radar extended by Vigie; "
        "null when the rain comes from a provider without 5-minute steps",
    )
    rain_expected_60m: Optional[bool] = Field(
        default=None,
        description="Whether one of the four steps of `mm_per_step` has more than 0.05 mm (with Open-Meteo the first step "
        "is already over); with `horizon_minutes` 30 true when one of the two steps has, else null (the rest of the hour is "
        "not known); also true when the radar measures rain now (`wet_now` from the `radar`); null when unknown",
    )
    wet_now: Optional[bool] = Field(
        default=None,
        description="Whether it rains now (ADR 0082 and 0100). From the radar of Météo-France when its latest image (at most 15 "
        "minutes old) was read at the place (`wet_now_source` `radar`): at least 0.1 mm/h in the pixel of the place or at least "
        "0.5 mm/h within 1 km, or (in metropolitan France and Corsica) the 5-minute step of the forecast holding `server_utc` at "
        "least 0.1 mm/h with at least 0.5 mm/h measured within 5 km (`radar_far_mm_h`). Otherwise the 5-minute step of the forecast holding `server_utc` above 0.7 mm/h, "
        "as `wet_now` of `GET /v1/rain/soon` (`forecast`). null when neither is known (no radar read, no 5-minute steps)",
    )
    wet_now_source: Optional[Literal["radar", "forecast"]] = Field(
        default=None,
        description="Where `wet_now` comes from: `radar` (the latest image of Météo-France's radar, a measure) or `forecast` (the "
        "step of now of `rate_5m_mm_h`, a forecast made before now); null with `wet_now`",
    )
    radar_utc: Optional[int] = Field(
        default=None,
        description="End of the 5 minutes of rain of the radar image read for `wet_now` (UTC epoch seconds); null when none was read",
    )
    radar_mm_h: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="The rain the radar measured in the pixel of the place, as the lowest rate of its class of the radar map "
        "(0.1, 0.5, 1, 2, 4, 8, 16, 32, 64 mm/h; 0 when none): a class, not a rate; null when no image was read",
    )
    radar_near_mm_h: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="The strongest rain the radar measured within 1 km of the place, as `radar_mm_h`; null when no image was read",
    )
    radar_far_mm_h: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="The strongest rain the radar measured within 5 km of the place, as `radar_mm_h`, in metropolitan France and "
        "Corsica; null elsewhere, when no image was read or when a tile of that disc was not read in time",
    )
    max_mm_h: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Peak rate (mm/h): the highest of `rate_5m_mm_h` when it is set, otherwise the largest step of "
        "`mm_per_step` times 4; null when unknown",
    )
    radar_tile_url_template: Optional[str] = Field(
        default=None, description="RainViewer radar tile URL template (slippy map)"
    )
    radar_timestamp_utc: Optional[int] = Field(
        default=None, description="UTC timestamp of the latest observed RainViewer radar frame"
    )
    attribution: Optional[str] = Field(
        default=None,
        description="Credit for the rain steps (the weather provider, and Météo-France PIAF when it gave the rain; "
        "Météo-France's radar extended by Vigie alone when it gave the half hour) and, "
        "when the radar fields are filled, for the radar "
        "(RainViewer); null when the block holds no data",
    )


def _without_keys_when(data: dict[str, Any], absent: bool, *keys: str) -> dict[str, Any]:
    """Drop ``keys`` from a serialized model when ``absent``: fields added for a stale answer, so that a fresh one reads as it always did."""
    if absent:
        for key in keys:
            data.pop(key, None)
    return data


class MarineConditions(BaseModel):
    """Ocean conditions at the exact GPS position. Every field is ``None`` when unknown."""

    wave_height_m: Optional[float] = Field(default=None, ge=0.0, description="Significant wave height (m)")
    wave_direction_deg: Optional[int] = Field(default=None, ge=0, le=360, description="Wave direction (degrees)")
    wave_period_s: Optional[float] = Field(default=None, ge=0.0, description="Wave period (s)")
    swell_wave_height_m: Optional[float] = Field(default=None, ge=0.0, description="Primary swell height (m)")
    swell_wave_direction_deg: Optional[int] = Field(
        default=None, ge=0, le=360, description="Swell direction (degrees)"
    )
    swell_wave_period_s: Optional[float] = Field(default=None, ge=0.0, description="Swell period (s)")
    ocean_current_velocity_kmh: Optional[float] = Field(
        default=None, ge=0.0, description="Surface ocean current speed (km/h)"
    )
    ocean_current_direction_deg: Optional[int] = Field(
        default=None, ge=0, le=360, description="Ocean current direction (degrees)"
    )
    sea_surface_temperature_c: Optional[float] = Field(
        default=None,
        ge=-3.0,
        le=45.0,
        description="Sea surface temperature (°C) of the ocean model, for a cell of about 8 km. Not a measurement: near a river "
        "mouth, in a lagoon or in the surf it can differ by degrees",
    )
    sea_state_label: Optional[
        Literal["CALM", "SMOOTH", "SLIGHT", "MODERATE", "ROUGH", "VERY_ROUGH", "HIGH", "VERY_HIGH", "PHENOMENAL"]
    ] = Field(
        default=None,
        description="State of the sea from the wave height, on the scale of the World Meteorological Organization (code table 3700): "
        "CALM to 0.1 m, SMOOTH to 0.5, SLIGHT to 1.25, MODERATE to 2.5, ROUGH to 4, VERY_ROUGH to 6, HIGH to 9, VERY_HIGH to 14, "
        "PHENOMENAL above",
    )
    navigation_warning: bool = Field(
        default=False, description="True when a known value is dangerous (waves or swell >= 3.5 m, current >= 6 km/h)"
    )
    stale: bool = Field(
        default=False,
        description="True when the values come from an expired cache entry (the provider could not or must not be asked)",
    )
    fetched_age_s: Optional[int] = Field(
        default=None,
        ge=0,
        description="Age of the answer served when `stale` (seconds): at most 24 hours, the block is null past it; absent when fresh",
    )
    attribution: Optional[str] = Field(
        default=None, description="Credit the source asks for, to show with this data; null when there is no data"
    )

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``fetched_age_s`` is there for a stale answer only: a fresh one reads as it always did."""
        return _without_keys_when(handler(self), self.fetched_age_s is None, "fetched_age_s")


class StaleSource(BaseModel):
    """A source whose last answer is served after it failed: not counted among the sources that answered."""

    provider: str = Field(..., description="The provider, as `/v1/health` names it (`usgs_volcano_gvp`)")
    fetched_age_s: int = Field(..., ge=0, description="Age of the answer the API holds (seconds)")


class SpaceWeatherStatus(BaseModel):
    """Space weather (NOAA SWPC). Every field is ``None`` when SWPC could not be read.

    When SWPC fails after a good read, its last answer is served for up to 3 hours (one Kp interval), with ``stale`` and
    ``fetched_age_s``; past that, every value is unknown. A fresh answer carries neither field.
    """

    solar_kp: Optional[float] = Field(default=None, ge=0.0, le=9.0, description="Planetary Kp index")
    solar_storm_level: Optional[Literal["G0", "G1", "G2", "G3", "G4", "G5"]] = Field(
        default=None, description="NOAA geomagnetic storm scale"
    )
    gps_degraded: Optional[bool] = Field(default=None, description="GNSS accuracy likely degraded (Kp >= 6)")
    hf_radio_blackout_risk: Optional[bool] = Field(
        default=None, description="HF radio disturbance likely (Kp >= 5)"
    )
    attribution: Optional[str] = Field(
        default=None, description="Credit the source asks for, to show with this data; null when there is no data"
    )
    stale: bool = Field(
        default=False,
        description="True when SWPC did not answer and its last answer is served (at most 3 hours old); absent when fresh",
    )
    fetched_age_s: Optional[int] = Field(
        default=None,
        ge=0,
        description="Age of the Kp served when `stale` (seconds), counted from the start of its 3-hour interval (`time_tag`), or "
        "from the read of the file when SWPC gave no time; absent when fresh",
    )

    # The start of the 3-hour interval of the Kp read (its ``time_tag``, UTC epoch seconds), when SWPC gives it: what the age of a
    # stale Kp is counted from. Private: not in any answer, so a fresh one reads as it always did.
    _measured_utc: Optional[int] = PrivateAttr(default=None)

    @property
    def measured_utc(self) -> Optional[int]:
        """The start of the interval of the Kp (``time_tag``), or ``None`` when SWPC gave no readable time."""
        return self._measured_utc

    def with_measured_utc(self, measured_utc: Optional[int]) -> "SpaceWeatherStatus":
        """Set the start of the interval of the Kp and return the status."""
        self._measured_utc = measured_utc
        return self

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``stale`` and ``fetched_age_s`` are there for a stale answer only: a fresh one reads as it always did."""
        return _without_keys_when(handler(self), not self.stale, "stale", "fetched_age_s")


class HazardAlert(BaseModel):
    """Normalized, enriched and de-duplicated natural hazard alert."""

    id: str = Field(..., description="Unique alert identifier")
    category: HazardCategory = Field(..., description="Hazard category")
    severity: SeverityLevel = Field(..., description="Severity (GREEN, YELLOW, ORANGE, RED)")
    title: str = Field(..., description="Short title as given by the source")
    source: str = Field(..., description="Combined sources (e.g. USGS+EMSC+GDACS)")
    sources: list[str] = Field(default_factory=list, description="Agencies that report the event")
    timestamp_utc: int = Field(..., description="Event time, UTC epoch seconds")
    lat: float = Field(..., ge=-90.0, le=90.0, description="Latitude of the epicentre / phenomenon")
    lon: float = Field(..., ge=-180.0, le=180.0, description="Longitude of the epicentre / phenomenon")
    value_primary: Optional[float] = Field(
        default=None,
        description="Main physical value (magnitude, wind km/h, VEI...); null when the source gives none",
    )
    value_unit: Optional[str] = Field(default=None, description="Unit of the main value (Mw, km/h, m, VEI)")
    depth_km: Optional[float] = Field(default=None, description="Hypocentre depth for an earthquake (km)")
    tsunami_warning: bool = Field(default=False, description="Tsunami warning or potential")
    tsunami_eta_minutes: Optional[int] = Field(
        default=None, description="Estimated tsunami arrival time at the target (minutes)"
    )
    nearest_zone_id: Optional[str] = Field(default=None, description="Nearest watched zone identifier")
    nearest_zone_name: Optional[str] = Field(default=None, description="Nearest watched zone name")
    distance_to_zone_km: Optional[float] = Field(default=None, description="Great-circle distance to the target (km)")
    bearing_deg: Optional[float] = Field(
        default=None, description="Initial bearing from the target to the hazard (0-360 degrees)"
    )
    bearing_cardinal: Optional[str] = Field(
        default=None, description="Cardinal direction from the target to the hazard (N, NE, E...)"
    )
    near_places: Optional[list[NearPlace]] = Field(
        default=None,
        description="Reference places close to an earthquake, a volcanic event, or a wildfire, nearest first, computed by Vigie: the named active "
        "faults, the volcanoes that the hazard sources name, and active fire detections from NASA FIRMS (the radii are settings). Never the "
        "points a user watches: they are personal and listed by `/v1/watched-points` only. Empty: nothing is near. Null: not worked out (a "
        "hazard that is compared with nothing, such as a storm or a flood; the reference data it needs is off or unknown; the alert is simulated; "
        "or the compact profile of `/v1/snapshot` and `/v1/point`, which keeps to 16 KiB: ask `compact=false`). Named in `derived`; it never changes `severity`",
    )

    # What names the same event in two sources when they do not agree on its time and place (a storm: its name and its
    # season; a tsunami warning of the US centres: its VTEC code). Private: not in any response, only read by the de-duplication.
    _event_key: Optional[str] = PrivateAttr(default=None)

    @property
    def event_key(self) -> Optional[str]:
        """The key two reports of the same event share, or ``None`` when the source gives none."""
        return self._event_key

    def with_event_key(self, key: Optional[str]) -> "HazardAlert":
        """Set the event key and return the alert."""
        self._event_key = key
        return self

    # Whether the report comes from a source served stale (its last answer after it failed, or the copy kept before a restart):
    # a de-duplication never lets it win over a fresh report of the same event. Private: the source is listed stale instead.
    _stale_report: bool = PrivateAttr(default=False)

    @property
    def stale_report(self) -> bool:
        """True when the report comes from a source served stale."""
        return self._stale_report

    def marked_stale(self, stale: bool = True) -> "HazardAlert":
        """Mark the report as coming from a source served stale (or not) and return the alert."""
        self._stale_report = stale
        return self

    # The name of the place the event is at, when the source gives it (a volcano's name): what an earthquake near it is told.
    # Private for the same reason: it is not in any response, only read by ``app/services/places.py``.
    _place_name: Optional[str] = PrivateAttr(default=None)

    @property
    def place_name(self) -> Optional[str]:
        """The name of the place the event is at (a volcano), or ``None`` when the source gives none."""
        return self._place_name

    def with_place_name(self, name: Optional[str]) -> "HazardAlert":
        """Set the place name (``None`` for a blank one) and return the alert."""
        self._place_name = (name or "").strip() or None
        return self

    # When the notice of the alert ends, as its source gives it (UTC epoch seconds): the later of the CAP ``expires`` and ``ends``
    # of an NWS alert (the rule of ``GET /v1/vigilances``), the end of the latest message of a tsunami event. An alert is left out
    # past it, also when the last answer of its source is served stale. Private: it is in no answer, only read by the aggregator.
    # ``None``: the source gives no end (an earthquake, a volcano), the alert lasts as long as its source lists it.
    _ends_utc: Optional[int] = PrivateAttr(default=None)

    @property
    def ends_utc(self) -> Optional[int]:
        """When the notice of the alert ends, or ``None`` when its source gives no end."""
        return self._ends_utc

    def with_ends_utc(self, ends_utc: Optional[int]) -> "HazardAlert":
        """Set when the notice of the alert ends and return the alert."""
        self._ends_utc = ends_utc
        return self

    @computed_field(  # type: ignore[prop-decorator]
        description="Credit each reporting source asks for, to show with this alert, and the source of the places named in "
        "`near_places` (the GEM active faults database asks for its citation). GDACS alerts are automatic "
        "and do not replace official warnings. A simulated alert is credited to no provider."
    )
    @property
    def attribution(self) -> Optional[str]:
        place_sources = [source for place in (self.near_places or []) for source in place.sources]
        return merge_credits(hazard_credit(self.id, self.sources or [self.source]), place_credit(place_sources))

    @computed_field(  # type: ignore[prop-decorator]
        description="The fields of this alert that Vigie computed from its own reference data or settings, not reported by a source: "
        "`near_places` when it was worked out. (The fields relative to a watched zone or a position, `distance_to_zone_km`, "
        "`bearing_deg`, `tsunami_eta_minutes`..., are computed too and described one by one.)"
    )
    @property
    def derived(self) -> list[str]:
        return ["near_places"] if self.near_places is not None else []


class ZoneWeather(BaseModel):
    """Weather and alert level of one watched zone."""

    id: str = Field(..., description="Short zone identifier (e.g. z0)")
    name: str = Field(..., description="City or sea area name")
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    utc_offset_s: Optional[int] = Field(default=None, description="UTC offset of the zone (seconds)")
    alert_radius_km: float = Field(default=500.0, description="Watch radius (km)")
    local_alert_level: Optional[SeverityLevel] = Field(
        default=SeverityLevel.GREEN,
        description="Highest severity of the hazards inside the watch radius (`GREEN` when there is none); null when no hazard source "
        "answered and no hazard listed from the last answer of a stale source (`hazard_sources_stale`) is inside it",
    )
    weather_source: Optional[str] = Field(default=None, description="Provider of the zone weather; null when none")
    current: Optional[CurrentWeather] = Field(
        default=None, description="Current weather; null when no provider answered"
    )
    rain_next_60m: Optional[list[float]] = Field(
        default=None,
        description="Precipitation (mm) of four consecutive 15-minute steps from `rain_next_60m_start_utc`, oldest first, "
        "timed like `rain_nowcast.mm_per_step` of `GET /v1/point` (with Open-Meteo the first step is a quarter-hour already "
        "over); null when unknown",
    )
    rain_next_60m_start_utc: Optional[int] = Field(
        default=None,
        description="Start of the first step of `rain_next_60m` (UTC epoch seconds), like `rain_nowcast.start_utc` of "
        "`GET /v1/point`: also the start of the first rate of `rain_rate_5m_mm_h`. null when `rain_next_60m` is null or the "
        "provider gave no readable time",
    )
    rain_rate_5m_mm_h: Optional[list[float]] = Field(
        default=None,
        description="Rain rate (mm/h) of each 5-minute step of the hour from `rain_next_60m_start_utc` on, from "
        "Météo-France PIAF; null otherwise",
    )
    daily_10d: list[ZoneDailyForecast] = Field(default_factory=list, description="Daily forecasts")
    attribution: Optional[str] = Field(
        default=None,
        description="Credit for the weather of the zone (its provider, and the air quality provider when "
        "the air quality index was added); null when no provider answered",
    )


class GlobalStatus(BaseModel):
    """Global hazard summary and space weather."""

    max_severity: Optional[SeverityLevel] = Field(
        default=None,
        description="Highest severity among active hazards; null when no hazard source answered and no hazard is listed from the "
        "last answer of a stale source (`hazard_sources_stale`)",
    )
    active_red_count: Optional[int] = Field(default=None, ge=0)
    active_orange_count: Optional[int] = Field(default=None, ge=0)
    active_yellow_count: Optional[int] = Field(default=None, ge=0)
    hazard_sources_ok: int = Field(default=0, ge=0, description="Hazard sources that answered this cycle")
    hazard_sources_total: int = Field(default=0, ge=0, description="Hazard sources polled")
    solar_kp: Optional[float] = Field(default=None, ge=0.0, le=9.0)
    solar_storm_level: Optional[str] = Field(default=None)
    gps_degraded: Optional[bool] = Field(default=None)
    hf_radio_blackout_risk: Optional[bool] = Field(default=None)
    space_weather_attribution: Optional[str] = Field(
        default=None, description="Credit for solar_kp and solar_storm_level (NOAA SWPC); null when they are unknown"
    )
    weather_fallback_active: bool = Field(
        default=False, description="True when a zone weather came from MET Norway or from a stale cache"
    )
    zones_without_weather: int = Field(
        default=0, ge=0, description="Watched zones for which no weather provider answered"
    )
    hazard_sources_stale: Optional[list[StaleSource]] = Field(
        default=None,
        description="Hazard sources that did not answer whose last answer is served, not counted in `hazard_sources_ok`; "
        "absent when there is none",
    )
    space_weather_stale: Optional[bool] = Field(
        default=None, description="True when the Kp is the last answer of SWPC, served stale; absent when fresh"
    )
    space_weather_fetched_age_s: Optional[int] = Field(
        default=None, ge=0, description="Age of that stale Kp (seconds); absent when fresh"
    )

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """The fields of a stale answer are there only when there is one: a fresh status reads as it always did."""
        data = _without_keys_when(handler(self), self.hazard_sources_stale is None, "hazard_sources_stale")
        return _without_keys_when(data, not self.space_weather_stale, "space_weather_stale", "space_weather_fetched_age_s")


class DeviceType(str, Enum):
    """Hardware profiles of the Vigie clients."""

    WAVESHARE_7B = "waveshare-7b"  # 7-inch 1024x600 ESP32-P4 desktop display
    TAB5 = "tab5"                  # M5Stack Tab5 5-inch 1280x720 ESP32-P4, battery, Grove GPS
    MARINE = "marine"              # Boat navigation terminal with GPS/NMEA, swell and currents
    WEB = "web"                    # Web client / wall of screens
    GENERIC = "generic"            # Other embedded displays


class SnapshotResponse(BaseModel):
    """Compact multi-display payload (budget: under 16 KiB, with the credit of every item)."""

    version: str = Field(default="1.1")
    server_utc: int = Field(..., description="Server UTC timestamp")
    device_type: DeviceType = Field(
        default=DeviceType.WAVESHARE_7B,
        description="Hardware profile served (waveshare-7b, tab5, marine, web, generic)",
    )
    compact: bool = Field(default=True, description="True when the compact profile (under 16 KiB) is applied")
    simulation_active: bool = Field(default=False, description="True while a simulated scenario is active")
    global_status: GlobalStatus
    zones: list[ZoneWeather]
    hazards: list[HazardAlert]
    disclaimer: Optional[str] = Field(
        default=None,
        description="Notice the sources ask to publish with their data (for instance NASA FIRMS when `near_places` includes active fires)",
    )


class FloodRiskStatus(BaseModel):
    """River discharge and flood indicator (Copernicus GloFAS through the Open-Meteo Flood API)."""

    river_discharge_m3s: float = Field(..., ge=0.0, description="Current river discharge (m3/s)")
    river_discharge_mean_m3s: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Mean of the forecast ensemble discharge over the period (m3/s); null when a day of the period has no mean",
    )
    river_discharge_max_m3s: float = Field(
        ..., ge=0.0, description="Highest forecast discharge of the ensemble members over the period (m3/s)"
    )
    anomaly_ratio: Optional[float] = Field(
        default=None,
        ge=0.0,
        description=(
            "Highest member discharge over the mean of the ensemble mean: how far the forecast scenarios spread, "
            "not a flood measure; null when the mean is"
        ),
    )
    flood_alert_level: Optional[SeverityLevel] = Field(
        default=None,
        description=(
            "Always null: the source gives no flood threshold, and a level drawn from the ensemble spread raised false "
            "alerts. Official flood warnings: /v1/vigilances"
        ),
    )
    stale: bool = Field(
        default=False,
        description="True when the values come from an expired cache entry (the provider could not or must not be asked)",
    )
    fetched_age_s: Optional[int] = Field(
        default=None,
        ge=0,
        description="Age of the answer served when `stale` (seconds): at most 24 hours, the block is null past it; absent when fresh",
    )
    attribution: Optional[str] = Field(
        default=None, description="Credit the source asks for, to show with this data; null when there is no data"
    )

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``fetched_age_s`` is there for a stale answer only: a fresh one reads as it always did."""
        return _without_keys_when(handler(self), self.fetched_age_s is None, "fetched_age_s")


class AirQualityStatus(BaseModel):
    """Air quality, UV and dust / ash (Open-Meteo Air Quality API). Every field is ``None`` when unknown."""

    european_aqi: Optional[int] = Field(default=None, ge=0, description="European air quality index (EAQI)")
    us_aqi: Optional[int] = Field(default=None, ge=0, description="US air quality index")
    pm2_5_ugm3: Optional[float] = Field(default=None, ge=0.0, description="PM2.5 particles (ug/m3)")
    pm10_ugm3: Optional[float] = Field(default=None, ge=0.0, description="PM10 particles (ug/m3)")
    uv_index: Optional[float] = Field(default=None, ge=0.0, description="UV index")
    dust_ugm3: Optional[float] = Field(
        default=None, ge=0.0, description="Desert dust / volcanic ash concentration (ug/m3)"
    )
    ash_or_dust_warning: bool = Field(
        default=False, description="True when a known value is high (dust >= 100, PM10 >= 120 or EAQI >= 100)"
    )
    pollens: Optional[PollenStatus] = Field(
        default=None,
        description="European pollen observations and 4-day daily peak forecast (CAMS Europe via Open-Meteo); null outside Europe or when unavailable",
    )
    stale: bool = Field(
        default=False,
        description="True when the values come from an expired cache entry (the provider could not or must not be asked)",
    )
    fetched_age_s: Optional[int] = Field(
        default=None,
        ge=0,
        description="Age of the answer served when `stale` (seconds): at most 24 hours, the block is null past it; absent when fresh",
    )
    attribution: Optional[str] = Field(
        default=None, description="Credit the source asks for, to show with this data; null when there is no data"
    )
    # Hourly air quality forecast carried alongside the status for ``/v1/point?compact=false`` only; kept private so
    # ``AirQualityStatus`` (and the compact 16 KiB profile) stays unchanged.
    _hourly: Optional[list[AirHourlyPoint]] = PrivateAttr(default=None)

    @property
    def hourly_series(self) -> Optional[list[AirHourlyPoint]]:
        """Up to 72 hours of air quality forecast, or ``None`` when the provider did not supply hourly data."""
        return self._hourly

    def with_hourly(self, points: Optional[list[AirHourlyPoint]]) -> "AirQualityStatus":
        """Attach the hourly air quality series and return this instance."""
        self._hourly = points or None
        return self

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``fetched_age_s`` is there for a stale answer only: a fresh one reads as it always did."""
        return _without_keys_when(handler(self), self.fetched_age_s is None, "fetched_age_s")


class FiresNearby(BaseModel):
    """The active fires that NASA FIRMS detected around a position in the last 24 hours (``/v1/point``).

    **Computed by Vigie from the detections, never an alert**: it does not raise ``local_alert_level``. No detection is not the absence of
    fire: the satellites pass a given place a few times a day, a cloud hides the ground, and a small fire is not seen. The detections are
    the satellites' pixels (375 m), the latest of them about 3 hours old when FIRMS publishes them. Every field named in ``derived`` is our
    own count or distance; the detections themselves are served by ``GET /v1/fires``.
    """

    radius_km: float = Field(..., gt=0.0, description="Radius around the position that was searched (kilometres)")
    count_24h: int = Field(..., ge=0, description="Detections within the radius whose acquisition time is in the last 24 hours (every confidence, low included)")
    nearest_km: Optional[float] = Field(default=None, ge=0.0, description="Distance to the nearest of them (kilometres); null when there is none")
    max_frp_mw: Optional[float] = Field(
        default=None, ge=0.0, description="Highest fire radiative power among them (megawatts); null when there is none or FIRMS gave none"
    )
    latest_utc: Optional[int] = Field(default=None, description="Acquisition time (UTC epoch seconds) of the most recent of them; null when there is none")
    data_read_utc: int = Field(..., description="When the API last read FIRMS (UTC epoch seconds): the detections are from before that")
    stale: bool = Field(
        default=False,
        description="True when the last attempt to read FIRMS failed, or when a source was not confirmed for longer than its lifetime and the "
        "longest a read may take (the reading is refreshed on request only): these are the detections of an earlier reading",
    )
    sources: list[str] = Field(default_factory=list, description="FIRMS products read (e.g. VIIRS_NOAA20_NRT)")
    derived: list[str] = Field(
        default_factory=lambda: ["count_24h", "nearest_km", "max_frp_mw", "latest_utc"],
        description="The fields above that Vigie computed from the detections",
    )
    attribution: str = Field(..., description="The credit NASA asks for, to show with this data")
    disclaimer: str = Field(..., description="The disclaimer NASA asks to pass on with FIRMS data")


class MonitoredZoneConfig(BaseModel):
    """Persistent configuration of a watched zone (SQLite watchlist)."""

    id: str = Field(..., description="Unique zone identifier (e.g. z0, z5)")
    name: str = Field(..., min_length=1, max_length=64, description="Readable name of the zone or port")
    lat: float = Field(..., ge=-90.0, le=90.0, description="WGS84 latitude")
    lon: float = Field(..., ge=-180.0, le=180.0, description="WGS84 longitude")
    utc_offset_s: int = Field(
        ..., description="Configured UTC offset (seconds), used when the weather provider gives none"
    )
    alert_radius_km: float = Field(default=500.0, gt=0.0, le=5000.0, description="Geodesic alert radius (km)")
    is_marine: bool = Field(default=False, description="Maritime or coastal zone")


class MonitoredZoneUpsertRequest(BaseModel):
    """Request to add or update a watched zone (``POST /v1/zones``)."""

    id: Optional[str] = Field(default=None, description="Optional identifier (generated when absent)")
    name: str = Field(..., min_length=1, max_length=64, description="Name of the city, island or sea area")
    lat: float = Field(..., ge=-90.0, le=90.0, description="WGS84 latitude, kept to 0.01° (about 1 km, ADR 0102)")
    lon: float = Field(..., ge=-180.0, le=180.0, description="WGS84 longitude, kept to 0.01° (about 1 km, ADR 0102)")
    utc_offset_s: int = Field(..., description="UTC offset (seconds) used when the weather provider gives none")
    alert_radius_km: float = Field(default=500.0, gt=0.0, le=5000.0, description="Watch radius (km)")
    is_marine: bool = Field(default=False, description="Maritime zone")

    @field_validator("lat", "lon")
    @classmethod
    def _kept_to_a_kilometre(cls, value: float) -> float:
        """The zone is written down: its centre is kept to 0.01°, never the position of a person (ADR 0102)."""
        return kept_degree(value)


class HistoryResponse(BaseModel):
    """Paged hazard history from SQLite (``GET /v1/history``)."""

    count: int
    items: list[HazardAlert]
    disclaimer: Optional[str] = Field(
        default=None,
        description="Notice the sources ask to publish with their data (for instance NASA FIRMS when `near_places` includes active fires)",
    )


class PointResponse(BaseModel):
    """Full payload for one exact position: boat, vehicle or Tab5 with Grove GPS (``/v1/point``)."""

    version: str = Field(default="1.1")
    server_utc: int
    device_type: DeviceType = Field(
        default=DeviceType.TAB5,
        description="Hardware profile served (tab5 with Grove GPS, marine, waveshare-7b, web)",
    )
    compact: bool = Field(default=True, description="True when compact filtering is applied")
    coordinates: GPSCoordinates
    utc_offset_s: Optional[int] = Field(default=None, description="UTC offset at the position (seconds), if known")
    weather_provider: Optional[str] = Field(default=None, description="Weather provider used; null when none answered")
    forecast_grid_deg: Optional[float] = Field(
        default=None,
        description="Step, in degrees, of the grid node the weather (`current`, `daily`, the hours) was read at: `0.01` (about "
        "1 km) when `forecast_grid=0.01` was asked and the forecast is the node's own; the forecast cell of the instance (`0.05`, "
        "about 5 km, by default) in every other case, also when `forecast_grid=0.01` was asked and the cell was given instead "
        "(the hourly ceiling of new `0.01°` nodes was reached, or the gateway gave no answer). The grid of the reading, not the "
        "resolution of the model. Null when no weather provider answered.",
    )
    forecast_elevation_m: Optional[int] = Field(
        default=None,
        description="Altitude (m) of the ground the temperatures are given for: the one asked (`elevation`), else that of the grid node "
        "as Open-Meteo's terrain has it (overseas, where AROME-OM has a terrain of its own, about that altitude). Null when no "
        "provider said it (MET Norway says none). To give as `elevation` to "
        "`/v1/climate/normals`.",
    )
    fallback_used: bool = Field(default=False, description="True when the weather came from a fallback source")
    weather_attribution: Optional[str] = Field(
        default=None,
        description="Credit for `current` and `daily` (the weather provider); null when no provider answered. "
        "The other blocks carry their own `attribution`.",
    )
    local_alert_level: Optional[SeverityLevel] = Field(
        default=None,
        description=(
            "Highest severity among hazards within radius_km (and marine or air-quality warnings); "
            "null when no hazard source answered and neither marine nor air quality warned"
        ),
    )
    hazards_coverage: Optional[Literal["complete", "partial", "unavailable"]] = Field(
        default=None,
        description=(
            "Hazard source coverage for `local_alert_level` and `nearby_hazards`: "
            "`complete` (all polled hazard sources answered), `partial` (some answered), "
            "`unavailable` (none answered; null on legacy payloads)"
        ),
    )
    hazards_sources_ok: Optional[int] = Field(
        default=None,
        ge=0,
        description="Hazard sources that answered this cycle",
    )
    hazards_sources_total: Optional[int] = Field(
        default=None,
        ge=0,
        description="Hazard sources polled",
    )
    hazards_sources_stale: Optional[list[StaleSource]] = Field(
        default=None,
        description="Hazard sources that did not answer whose last answer is served (their hazards are in `nearby_hazards`), "
        "not counted in `hazards_sources_ok`: `hazards_coverage` is then `partial` (or `unavailable` when none answered). "
        "Absent when there is none",
    )
    current: Optional[CurrentWeather] = Field(default=None, description="Current weather; null when unknown")
    current_age_s: Optional[int] = Field(
        default=None,
        ge=0,
        description="Age of the answer `current` comes from (seconds), when the providers did not answer and the last one held is served "
        "(`weather_provider` ends with \"(stale cache)\"): at most 6 hours, `current` is null past it. Absent when fresh",
    )
    daily: list[DailyForecast] = Field(default_factory=list, description="Daily forecasts at the position, from today at the place on")
    daily_age_s: Optional[int] = Field(
        default=None,
        ge=0,
        description="Age of the forecast `daily` comes from (seconds), when it could not be read again and the last one held is served; in "
        "France and in the overseas territories, of the one that gives the rain probability and the days Météo-France's models do not "
        "cover. Absent when fresh",
    )
    hourly: Optional[list[HourlyWeatherPoint]] = Field(
        default=None,
        description="Hourly weather forecast at the position (up to 72 hours, starting at the current hour). "
        "Populated only when `compact=false` (omitted as null in the 16 KiB compact profile) and when the weather "
        "provider supplied hourly data; every field a provider did not supply stays null",
    )
    medium_hourly: Optional[list[HourlyWeatherPoint]] = Field(
        default=None,
        description="3-hour weather forecast steps beyond +72 h up to day 7 (+168 h). Populated only when `compact=false` "
        "and `device_type=web` when available; null otherwise",
    )
    pressure_history: Optional[list[PressureHistoryPoint]] = Field(
        default=None,
        description="Hourly mean sea-level pressure over the past 24 hours before the current hour (hPa), for barometer "
        "trend charts. Populated only when `compact=false` and the weather provider supplied past hourly pressure; null otherwise",
    )
    compared_with_yesterday: Optional[ComparedWithYesterday] = Field(
        default=None,
        description="Today's warmest hour against yesterday's, 8:00 to 20:00 local time, worked out by Vigie from one answer of the source "
        "of `hourly`, and the hours of both days (ADR 0141). With `compact=false` only; the key is left out when one of those hours is unknown "
        "(overseas, where the model gives no past hour, and with MET Norway)",
    )
    air_hourly: Optional[list[AirHourlyPoint]] = Field(
        default=None,
        description="Hourly air quality forecast at the position (up to 72 hours, starting at the current hour) from "
        "Open-Meteo Air Quality (CAMS). Populated only when `compact=false` and the provider supplied hourly data; null otherwise",
    )
    rain_nowcast: RainNowcast
    rain_hourly: Optional[RainHourly] = Field(
        default=None,
        description="The precipitation of each hour of the forecast (14 days at most) from the hour in progress: the hours of "
        "`hourly` first, then Open-Meteo's for the later ones. Populated only when `compact=false` and a provider gave hourly "
        "precipitation; null otherwise",
    )
    sky_hourly: Optional[SkyHourly] = Field(
        default=None,
        description="The clouds by level and the solar radiation of each hour of the forecast (14 days at most) from the hour "
        "in progress, from the same hours as `rain_hourly`. Populated only when `compact=false` and a provider gave them; null "
        "otherwise",
    )
    temp_hourly: Optional[TempHourly] = Field(
        default=None,
        description="The air temperature at the start of each hour of the forecast (14 days at most) from the hour in "
        "progress, from the same hours as `rain_hourly`. Populated only when `compact=false` and a provider gave hourly "
        "temperatures; null otherwise",
    )
    code_hourly: Optional[CodeHourly] = Field(
        default=None,
        description="The WMO weather code of each hour of the forecast (14 days at most) from the hour in progress, from the "
        "same hours as `temp_hourly`. Populated only when `compact=false` and a provider gave hourly codes; null otherwise",
    )
    moon: Optional[MoonSky] = Field(
        default=None,
        description="The passes of the Moon over the place from the day before to 15 days ahead: rise, transit and set, the height "
        "at the transit, the lit fraction and the side it is lit from. Computed by Vigie with astronomy-engine (no provider). "
        "Populated only when `compact=false`; null otherwise",
    )
    marine: Optional[MarineConditions] = Field(
        default=None, description="Marine conditions (present when requested and available)"
    )
    flood_risk: Optional[FloodRiskStatus] = Field(
        default=None,
        description="River discharge (GloFAS). Null when unknown, and also when the read took longer than the moment this answer "
        "waits for it (0.6 s): the read goes on and the next answer for the same cell has it",
    )
    air_quality: Optional[AirQualityStatus] = Field(default=None, description="Air quality, UV and dust; null when unknown")
    space_weather: SpaceWeatherStatus
    nearby_hazards: list[HazardAlert] = Field(
        default_factory=list,
        description="Global hazards filtered and enriched relative to this position",
    )
    fires_nearby: Optional[FiresNearby] = Field(
        default=None,
        description="Active fires detected around the position in the last 24 hours (NASA FIRMS). Null when the source is off on this "
        "instance (`GET /v1/health`, `disabled_sources`), has not been read yet, or the oldest reading is older than the 24 hours it sums up "
        "(the refresh is started by this request). Informative only: never part of `local_alert_level`",
    )
    disclaimer: Optional[str] = Field(
        default=None,
        description="Notice the sources ask to publish with their data (for instance NASA FIRMS when `near_places` on `nearby_hazards` includes active fires)",
    )
    drought: Optional[DroughtStatus] = Field(
        default=None,
        description="French drought restriction summary (VigiEau, Licence Ouverte 2.0) when the position lies within covered French "
        "territories (`FR, GP, MQ, GF, RE, YT`); `status` is `unavailable` when VigiEau could not be read, and the block is null outside "
        "French coverage. Informative only: never part of `local_alert_level`",
    )
    avalanche: Optional[AvalancheStatus] = Field(
        default=None,
        description="Avalanche bulletin summary (SLF CC BY 4.0 for `CH`/`LI`, Avalanche.report CC BY 4.0 DEED for Euregio "
        "`AT-07`/`IT-32-BZ`/`IT-32-TN`, Météo-France BRA Licence Ouverte 2.0 for the French massifs, NVE NLOD for Norway and "
        "Svalbard); null outside verified coverage or when upstream is unavailable. Informative only: never "
        "part of `local_alert_level`",
    )
    short_term: Optional[ShortTerm] = Field(
        default=None,
        description="The next hours (up to 6, steps of 15 minutes) at the position from Météo-France's AROME-PI model: hail, gusts, reduced "
        "visibility and type of precipitation, with levels worked out by this API. Only in metropolitan France and Corsica and only on an "
        "instance with a vigie-meteo gateway; null elsewhere, when the gateway has no recent run, or when the source is off "
        "(`GET /v1/health`, `disabled_sources`). A model forecast: informative only, never part of `local_alert_level`, never an official warning",
    )
    probabilities: Optional[Probabilities] = Field(
        default=None,
        description="Probabilities from Météo-France's ensemble forecasts at the position: rain (1 and 5 mm in three hours, up to 51 hours; 1, 5, 10 "
        "and 20 mm in 24 hours, up to 96 hours), snow, gusts, hail and storm. Only in metropolitan France and Corsica and only on an instance with a "
        "vigie-meteo gateway; null elsewhere, when the gateway has no recent run, or when the source is off (`GET /v1/health`, `disabled_sources`). "
        "It does not replace `daily[].rain_probability_pct` (Open-Meteo's, the highest hourly probability of the day, any amount): the two stay "
        "separate. A model forecast: informative only, never part of `local_alert_level`, never an official warning",
    )
    storms: Optional[Storms] = Field(
        default=None,
        description="The lightning Météo-France's AROME model forecasts around the position, hour by hour up to 48 hours (strikes per 100 km2, the "
        "largest value of an area of about 30 km), with levels and the span of the next 24 hours worked out by this API (ADR 0055). Only in the "
        "domain of AROME (France and its neighbours) and only on an instance with a Météo-France key; null elsewhere, before the first run was "
        "read, or when the source is off (`GET /v1/health`, `disabled_sources`). The compact profile keeps `next_24h` without the hours. A model "
        "forecast: informative only, never part of `local_alert_level`, never an official warning",
    )
    measured_fog: Optional[MeasuredFog] = Field(
        default=None,
        description="Whether the nearest ground station of Météo-France that can speak for the place measures fog now, with its distance, the "
        "visibility and the time of the measure (ADR 0123). A measure at the station, not a forecast and not the visibility at the place; "
        "`weather_code` does not follow it. Only when `compact=false`, in metropolitan France and Corsica, on an instance with a "
        "Météo-France observation key; null otherwise. `no_measure` and `unavailable` say nothing about fog: only `no_fog` does",
    )

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``hazards_sources_stale``, ``current_age_s`` and ``daily_age_s`` are there only for an answer served stale: otherwise the
        answer reads as it always did."""
        data = _without_keys_when(handler(self), self.hazards_sources_stale is None, "hazards_sources_stale")
        data = _without_keys_when(data, self.current_age_s is None, "current_age_s")
        data = _without_keys_when(data, self.compared_with_yesterday is None, "compared_with_yesterday")
        return _without_keys_when(data, self.daily_age_s is None, "daily_age_s")


# ============================================================================
# The weather of several places at once (/v1/points, ADR 0047)
# ============================================================================

POINTS_MAX = 40
POINTS_HOURS_DEFAULT = 36
POINTS_DAYS_DEFAULT = 5


class PointsHour(BaseModel):
    """One hour of a place of ``/v1/points``: the fields of ``HourlyWeatherPoint`` a map draws, with the same values (the hour
    that starts at ``time_utc``, ADR 0080)."""

    time_utc: int = Field(
        ...,
        description="Start of the hour, UTC epoch seconds: the instant values are the forecast at this time, the amounts over "
        "the hour cover the hour that starts at it",
    )
    temp_c: Optional[float] = Field(default=None, description="Temperature at 2 m (deg C)")
    feels_like_c: Optional[float] = Field(default=None, description="Apparent temperature (deg C)")
    dew_point_c: Optional[float] = Field(default=None, description="Dew point temperature at 2 m (deg C)")
    precipitation_mm: Optional[float] = Field(
        default=None, ge=0.0, description="Precipitation total of the hour that starts at `time_utc` (mm)"
    )
    precipitation_probability_pct: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
        description="Precipitation probability of the hour that starts at `time_utc` (%). In metropolitan France, on an instance with its "
        "own Open-Meteo, it is worked out by Vigie: the share of ECMWF's ensemble corrected from the measures of rain gauges for one hour "
        "alone (ADR 0120); the steps of `medium_hourly` keep the share, for their three hours",
    )
    wind_kmh: Optional[float] = Field(default=None, ge=0.0, description="Wind speed at 10 m (km/h)")
    wind_gust_kmh: Optional[float] = Field(
        default=None, ge=0.0, description="Strongest wind gust at 10 m of the hour that starts at `time_utc` (km/h), never below `wind_kmh`"
    )
    wind_deg: Optional[int] = Field(default=None, ge=0, le=360, description="Wind direction at 10 m (degrees)")
    cloud_cover_pct: Optional[int] = Field(default=None, ge=0, le=100, description="Total cloud cover (%)")
    shortwave_wm2: Optional[float] = Field(
        default=None,
        ge=0.0,
        description="Mean shortwave solar radiation on a horizontal surface over the hour that starts at `time_utc` (W/m2)",
    )
    weather_code: Optional[int] = Field(
        default=None,
        ge=0,
        le=99,
        description="WMO weather interpretation code of the hour that starts at `time_utc`: its precipitation is that hour's",
    )
    is_day: Optional[bool] = Field(default=None, description="True during local daylight, False at night, null when unknown")
    freezing_level_m: Optional[int] = Field(
        default=None,
        description="Freezing level (iso 0): the altitude of the 0 °C isotherm, in m above sea level, from GFS 0.25° alone through "
        "Open-Meteo (also on the hours of the Météo-France models, which have none), asked without the altitude: the same at every "
        "`elevation` asked at a place. A model of about 25 km: in a valley or below a summit the air at the ground can be on the "
        "other side of 0 °C (compare with `temp_c`). Null when it cannot be read; never another model's (ADR 0103)",
    )
    cloud_low_pct: Optional[int] = Field(
        default=None,
        ge=0,
        le=100,
        description="Low cloud cover (%), as `cloud_low_pct` of the hours of `/v1/point`. Only in the hours of a place asked at an "
        "altitude (`at=lat,lon,elevation`, the top or the foot of a ski area drawn in section): the hours of a place asked without "
        "one read as they always did",
    )


class PointsPlace(BaseModel):
    """The weather of one place of ``/v1/points``: what ``/v1/point`` (``compact=false``) gives for its weather, cut short.

    Read through the same sources and the same caches as ``/v1/point``: the values are the ones ``/v1/point`` gives at the same
    time. A place no weather provider could answer has ``current`` null and no hour nor day; after
    hours of an outage, a place has ``current`` null and still the days to come of the last answer."""

    lat: float = Field(..., description="Latitude asked, rounded to 4 decimals")
    lon: float = Field(..., description="Longitude asked, rounded to 4 decimals")
    utc_offset_s: Optional[int] = Field(default=None, description="UTC offset at the place (seconds), if known")
    weather_provider: Optional[str] = Field(default=None, description="Weather provider used; null when none answered")
    fallback_used: bool = Field(default=False, description="True when the weather came from a fallback source")
    current: Optional[CurrentWeather] = Field(default=None, description="Current conditions, as `current` of `/v1/point` (without the air index)")
    rain_nowcast: Optional[RainNowcast] = Field(
        default=None,
        description="The rain of the next hour, as `rain_nowcast` of `/v1/point` without its radar fields (a place asked at an "
        "altitude has those of the rain of now, `wet_now`, `wet_now_source`, `radar_utc` and `radar_*_mm_h`, as "
        "`/v1/point?elevation=`, not the link of the radar tiles); null when unknown",
    )
    hourly: list[PointsHour] = Field(default_factory=list, description="The hours from the current one on (`hours` of them at most)")
    medium_hourly: Optional[list[PointsHour]] = Field(
        default=None,
        description="3-hour forecast steps from +72 h to day 7 (+168 h) when `medium_range=true` and available; null otherwise",
    )
    daily: list[DailyForecast] = Field(default_factory=list, description="The days from today on (`days` of them at most)")
    temp_hourly: Optional[TempHourly] = Field(
        default=None,
        description="The air temperature at the start of each hour of the forecast (14 days at most) from the hour in progress, "
        "as `temp_hourly` of `/v1/point?compact=false&elevation=` (the same hours, sources and seams). Only in the entry of a "
        "place asked with an altitude; null there when no provider gave hourly temperatures",
    )
    elevation_m: Optional[int] = Field(
        default=None,
        description="Altitude (m) the weather of the place is computed for: the third number of its `at=lat,lon,elevation`, snapped "
        "to 50 m as `coordinates.elevation_m` of `/v1/point?elevation=` (current, hours and days at that height, the same values "
        "and the same caches, the weather code of now read on the radar as there). Only in the entry of a place asked with an "
        "altitude, which also gets `cloud_low_pct` in its hours and `temp_hourly`; "
        "a client that asked one and finds no `elevation_m` is talking to an instance that does not take it",
    )

    @model_serializer(mode="wrap")
    def _without_height_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """A place asked without an altitude reads as it always did: no ``elevation_m``, no ``temp_hourly``, no ``cloud_low_pct``
        in its hours."""
        data = handler(self)
        if self.elevation_m is None:
            data.pop("elevation_m", None)
            data.pop("temp_hourly", None)
            for key in ("hourly", "medium_hourly"):
                for hour in data.get(key) or ():
                    hour.pop("cloud_low_pct", None)
        return data


class PointsResponse(BaseModel):
    """The weather of up to 40 places at once (``/v1/points``): the weather icons of a map."""

    version: str = Field(default="1.0")
    server_utc: int
    hours: int = Field(..., description="Most hours given per place")
    days: int = Field(..., description="Most days given per place")
    places: list[PointsPlace] = Field(..., description="One entry per place asked, in the order asked")
    attribution: Optional[str] = Field(default=None, description="Credit of every weather provider used; null when none answered")


# ============================================================================
# IETF RFC 7946 GeoJSON (/v1/geojson/hazards)
# ============================================================================


class GeoJSONPointGeometry(BaseModel):
    """Point geometry per RFC 7946 section 3.1.2 ([lon, lat] or [lon, lat, elevation])."""

    type: Literal["Point"] = "Point"
    coordinates: list[float] = Field(
        ..., min_length=2, max_length=3, description="[longitude, latitude, elevation_or_depth]"
    )


class GeoJSONFeature(BaseModel):
    """Feature object per RFC 7946 section 3.2."""

    type: Literal["Feature"] = "Feature"
    id: str
    geometry: GeoJSONPointGeometry
    properties: dict[str, Any]


class GeoJSONFeatureCollection(BaseModel):
    """FeatureCollection per RFC 7946 section 3.3."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    bbox: Optional[list[float]] = Field(
        default=None, description="Bounding box [min_lon, min_lat, max_lon, max_lat]"
    )
    metadata: dict[str, Any] = Field(default_factory=dict)
    features: list[GeoJSONFeature] = Field(default_factory=list)


# ============================================================================
# OASIS CAP 1.2 - Common Alerting Protocol (/v1/cap/alerts)
# ============================================================================


class CAPArea(BaseModel):
    """``<area>`` element of OASIS CAP 1.2."""

    areaDesc: str = Field(..., description="Text description of the affected area")
    circle: str = Field(..., description="Circle as 'lat,lon radius_km' (CAP 1.2); radius 0 is a point")


class CAPInfo(BaseModel):
    """``<info>`` element of OASIS CAP 1.2."""

    language: str = Field(default="en-US")
    category: Literal["Geo", "Met", "Safety", "Security", "Rescue", "Fire", "Health", "Env", "Transport", "Infra", "CBRNE", "Other"]
    event: str = Field(..., description="Event type (e.g. EARTHQUAKE, TSUNAMI, HURRICANE)")
    urgency: Literal["Immediate", "Expected", "Future", "Past", "Unknown"]
    severity: Literal["Extreme", "Severe", "Moderate", "Minor", "Unknown"]
    certainty: Literal["Observed", "Likely", "Possible", "Unlikely", "Unknown"]
    effective: str = Field(..., description="Time of the event, a CAP 1.2 dateTime: whole seconds, UTC written -00:00")
    headline: str = Field(..., description="Short alert title")
    description: str = Field(..., description="Detailed description with physical values and sources")
    instruction: str = Field(..., description="Recommended safety instructions")
    web: Optional[str] = Field(default=None, description="Optional URL with more information")
    parameters: dict[str, Any] = Field(default_factory=dict)
    area: list[CAPArea] = Field(default_factory=list)


class CAPAlert(BaseModel):
    """Alert message following the OASIS CAP 1.2 profile."""

    xmlns: str = Field(default="urn:oasis:names:tc:emergency:cap:1.2")
    identifier: str
    sender: str = Field(default_factory=cap_sender, description="Sender id: VIGIE_CAP_SENDER or 'vigie-api'")
    sent: str = Field(..., description="Time of the message, a CAP 1.2 dateTime: whole seconds, UTC written -00:00 (2026-12-20T06:10:00-00:00)")
    status: Literal["Actual", "Exercise", "System", "Test", "Draft"] = "Actual"
    msgType: Literal["Alert", "Update", "Cancel", "Ack", "Error"] = "Alert"
    scope: Literal["Public", "Restricted", "Private"] = "Public"
    note: Optional[str] = Field(
        default=None,
        description="CAP `note`: set when the source of the alert did not answer and the message repeats its last answer (then `sent` "
        "is the time of that answer, and the `stale` and `fetched_age_s` parameters say so); absent otherwise",
    )
    info: list[CAPInfo]

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``note`` is there for a message that repeats a stale answer only: any other reads as it always did."""
        return _without_keys_when(handler(self), self.note is None, "note")


class CAPFeedResponse(BaseModel):
    """JSON envelope of an OASIS CAP 1.2 alert feed."""

    protocol: str = Field(default="OASIS CAP 1.2")
    generated_at: str
    alert_count: int
    alerts: list[CAPAlert]


# ============================================================================
# Simulator (/v1/simulate, off unless VIGIE_ENABLE_SIMULATION=1)
# ============================================================================


class SimulationScenario(str, Enum):
    """Preconfigured test scenarios. Their data is simulated and always labelled as such."""

    MEGA_TSUNAMI_JAPAN = "mega_tsunami_japan"
    CAT5_HURRICANE_CARIBBEAN = "cat5_hurricane_caribbean"
    VOLCANO_ERUPTION_ICELAND = "volcano_eruption_iceland"
    SEVERE_SQUALL_MARINE = "severe_squall_marine"
    CLEAR = "clear"


class SimulationRequest(BaseModel):
    """Request to start a simulated scenario."""

    scenario: SimulationScenario = Field(
        default=SimulationScenario.MEGA_TSUNAMI_JAPAN,
        description="Scenario to inject, or 'clear' to return to real data",
    )
    target_lat: Optional[float] = Field(
        default=None, ge=-90.0, le=90.0, description="Optional latitude to centre the scenario near a boat or zone"
    )
    target_lon: Optional[float] = Field(
        default=None, ge=-180.0, le=180.0, description="Optional longitude to centre the scenario"
    )


class SimulationResponse(BaseModel):
    """Response after starting or clearing a simulated scenario."""

    status: str
    scenario: SimulationScenario
    simulation_active: bool
    injected_hazards_count: int
    injected_hazards: list[HazardAlert]
