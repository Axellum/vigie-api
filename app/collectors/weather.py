"""Weather collectors: Open-Meteo (primary), MET Norway (fallback) and RainViewer (radar).

Multi-provider weather:

1. ``OpenMeteoCollector`` (primary): high-resolution blended models (Meteo-France
   AROME, NOAA HRRR, DWD ICON-D2, ECMWF IFS, JMA...) with four 15-minute precipitation
   amounts (``minutely_15``) at the exact coordinates. Open-Meteo documents that
   15-minute data is native only in Central Europe and North America; elsewhere it is
   interpolated from hourly data. Each amount is the sum of the 15 minutes before its time,
   and the first time is the start of the quarter-hour of the answer: the first amount is a
   quarter-hour already over, the other three the quarter-hour in progress and the next two
   (``RainNowcast`` in ``app/models/schemas.py``). This is the source of the short-term rain
   of the embedded frame (``ZONE`` fields 16 to 18 and ``RAIN5M``) unless Météo-France PIAF
   gives it in France (``app/collectors/meteo_gateway.py``). In the Netherlands and the west of Germany DWD ICON-D2 is also asked by
   its name, and its values are used where it has them (``app/collectors/named_models.py``, ADR 0071).
2. ``MetNorwayCollector`` (fallback): ``api.met.no`` Locationforecast 2.0 (compact),
   used when Open-Meteo is unavailable.
3. ``RainViewerCollector`` (radar): timestamp and tile URL template of the latest observed
   frame of the world precipitation radar. The free RainViewer API has had no nowcast (future
   frames) since 2026-01-01, so nothing about future rain comes from it; the embedded frame
   does not use it at all.

Rule: a variable the provider does not supply stays ``None``. Nothing is guessed,
padded or copied from another field (for example MET Norway has no gust, no UV and
no 15-minute nowcast in its compact product, so those stay unknown).
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections import OrderedDict
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.attribution import MET_NORWAY_WEATHER, OPEN_METEO_WEATHER, credit_text
from app.collectors.base import (
    CACHE_MAX_ENTRIES,
    OPEN_METEO_CONNECTION,
    BaseCollector,
    BudgetExhaustedError,
    CacheEntry,
    CallerShareError,
    Collected,
    CollectorUnavailableError,
    Fetched,
    UseKeptAnswer,
    optional_float,
    response_lifetime_s,
)
from app.collectors.coarse_hours import EXTREMES_OF_STEPS, extremes_of_days, with_hours_through_extremes
from app.collectors.day_code import daytime_codes, is_daytime
from app.collectors.day_winds import summarise_days
from app.collectors.dry_code import SEEN_MM, code_of, codes_of_block, daytime_of_block, told_dry
from app.collectors.grid import (
    DEFAULT_FORECAST_GRID_DEG,
    coord_str,
    elevation_key,
    grid_step_from_env,
    snap_to_grid,
)
from app.collectors.gust_floor import gust_over_wind
from app.collectors.named_models import (
    NamedModel,
    named_hours,
    named_model_at,
    with_named_daily,
    with_named_now,
)
from app.collectors.open_meteo_hosts import get_for_a_shadow, get_open_meteo, public_fallback_withheld
from app.collectors.rain_chance import RainChanceReader, with_rain_chance_of_days, with_rain_chance_of_hours
from app.collectors.weights import open_meteo_weight
from app.collectors.yesterday import ASKED_PAST_HOURS, with_day_temps
from app.models.schemas import (
    CodeHourly,
    CurrentWeather,
    DailyForecast,
    HourlyWeatherPoint,
    PressureHistoryPoint,
    RainHourly,
    SkyHourly,
    TempHourly,
)

# The longest forecast any route returns (non-compact ``/v1/snapshot`` and ``/v1/point``: 14 days, the longest request
# Open-Meteo still counts as one call, see ``app/collectors/weights.py``).
# Every forecast is asked for this length and cached once per position; the shorter profiles (the
# compact ones, 5 days) slice the answer, so the number of days is not part of the cache key.
MAX_FORECAST_DAYS = 14
CLOUDS_STALE_MAX_AGE_S = 6 * 3600  # the clouds of a night, given without their age: not from an older answer than this (ours)
NOWCAST_STEP_S = 900  # a step of ``minutely_15``
DEFAULT_OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# The hourly variables Open-Meteo gives for the hour that ENDS at their time, in the "Valid time" column of its documentation
# (https://open-meteo.com/en/docs, "Hourly Parameter Definition", read on 2026-12-09): ``precipitation`` "Preceding hour sum",
# ``precipitation_probability`` "Preceding hour probability", ``wind_gusts_10m`` "Preceding hour max", ``uv_index`` and
# ``shortwave_radiation`` "Preceding hour mean", ``weather_code`` "Instant for clouds and fog, preceding hour for precipitation"
# ("a rain code at 14:00 reflects precipitation accumulated from 13:00 to 14:00"). Every other hourly variable Vigie asks is
# "Instant". An hour of ``hourly_all`` is the hour that STARTS at its time (ADR 0080): ``parse_hourly`` reads these variables at
# the next time, the instant ones at the time itself.
PRECEDING_HOUR_VARIABLES = frozenset(
    {"precipitation", "precipitation_probability", "wind_gusts_10m", "uv_index", "shortwave_radiation", "weather_code"}
)

# Where one forecast gives way to another in ``temp_hourly`` (the models of ``hourly`` to Open-Meteo, or two runs of one model inside
# Open-Meteo), the two rarely agree on the hour where they meet, and the curve of the days drew a vertical step there. The step is
# spread over the ``SEAM_FADE_HOURS`` hours after the seam: the hours up to the seam keep their values, the hour ``k`` hours after it
# moves by the mismatch times ``(SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS``, and the later forecast is back, untouched, at the sixth hour.
# No hour is added: an hour no source gives stays null. The seams are listed in ``TempHourly.seams_utc``: the values there are Vigie's.
SEAM_FADE_HOURS = 6
# Open-Meteo keeps one series per model and variable, each run overwriting the hours it reaches. ECMWF IFS, the model our instance's
# ``best_match`` gives over France after the Météo-France models, runs four times a day, but the runs of 06 and 18 UTC stop at +144 h:
# until the next run of 00 or 12 UTC comes in (six hours later, plus the time to sync it), the hours after +144 h are still the older
# run's. Read on our instance on 2026-12-11: its run of 18 UTC on 2026-12-10 was the latest until 07:44 UTC, and Paris went from 6.5 to
# 9.9 degrees C between 18:00 and 19:00 UTC on 2026-12-16, its +144 h (8.3 to 9.9 in Lorient, the same hour). The answer does not say
# which run it holds, so a seam is looked for only where such a run ends: an hour at 06 or 18 UTC, 114 to 144 hours ahead (a run at most
# ``SHORT_RUN_MAX_AGE_HOURS`` old, with the 6 hours of the cache), whose step to the next hour is off the mean slope of the hour before
# and the hour after it by ``SEAM_MIN_EXCESS_C`` or more (3.75 in Paris, 2.35 in Lorient). Measured the same day on 40 places around the
# world, with no seam (the run of 00 UTC in): that excess stayed under 0.5 at every 06 and 18 UTC hour beyond +90 h (946 hours; 0.25
# for 99 % of them), where the models give 3- or 6-hourly steps that Open-Meteo joins smoothly. Before +90 h a real front can make
# such a step, and none is looked for there.
SHORT_RUN_UTC_HOURS = (6, 18)
SHORT_RUN_HORIZON_HOURS = 144
SHORT_RUN_MAX_AGE_HOURS = 30
SEAM_MIN_EXCESS_C = 1.0


def open_meteo_forecast_url(env: Optional[Mapping[str, str]] = None) -> str:
    """The Open-Meteo forecast endpoint: ``VIGIE_OPEN_METEO_FORECAST_URL`` when set (e.g. a self-hosted Open-Meteo),
    else the public ``https://api.open-meteo.com/v1/forecast``."""
    raw = ((env if env is not None else os.environ).get("VIGIE_OPEN_METEO_FORECAST_URL") or "").strip()
    return raw or DEFAULT_OPEN_METEO_FORECAST_URL


# MET Norway symbol_code (without the _day / _night / _polartwilight suffix) -> WMO code.
# A symbol that is not listed gives ``None`` (unknown), never a default code.
_METNO_SYMBOL_TO_WMO: dict[str, int] = {
    "clearsky": 0,
    "fair": 1,
    "partlycloudy": 2,
    "cloudy": 3,
    "fog": 45,
    "lightrain": 61,
    "rain": 63,
    "heavyrain": 65,
    "lightrainshowers": 80,
    "rainshowers": 81,
    "heavyrainshowers": 82,
    "lightsleet": 68,
    "sleet": 69,
    "heavysleet": 69,
    "lightsleetshowers": 83,
    "sleetshowers": 83,
    "heavysleetshowers": 84,
    "lightsnow": 71,
    "snow": 73,
    "heavysnow": 75,
    "lightsnowshowers": 85,
    "snowshowers": 85,
    "heavysnowshowers": 86,
    "lightrainandthunder": 95,
    "rainandthunder": 95,
    "heavyrainandthunder": 99,
    "lightrainshowersandthunder": 95,
    "rainshowersandthunder": 95,
    "heavyrainshowersandthunder": 99,
    "lightsleetandthunder": 95,
    "sleetandthunder": 95,
    "heavysleetandthunder": 99,
    "lightsnowandthunder": 95,
    "snowandthunder": 95,
    "heavysnowandthunder": 99,
}


def _wmo_from_metno_symbol(symbol: Any) -> Optional[int]:
    """Convert a MET Norway ``symbol_code`` to a WMO code, or ``None`` if unknown."""
    if not isinstance(symbol, str) or not symbol:
        return None
    return _METNO_SYMBOL_TO_WMO.get(symbol.split("_")[0].lower())


def _metno_is_day(symbol: Any) -> Optional[bool]:
    """Infer daylight only when MET Norway's ``symbol_code`` explicitly ends with ``_day`` or ``_night``."""
    if not isinstance(symbol, str) or not symbol:
        return None
    lower = symbol.lower()
    if lower.endswith("_day"):
        return True
    if lower.endswith("_night"):
        return False
    return None


def _optional_bool(value: Any) -> Optional[bool]:
    """Convert an Open-Meteo 0/1 flag or boolean into ``bool``, or ``None`` when missing."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    number = optional_float(value)
    if number is None:
        return None
    return bool(int(round(number)))


def _parse_local_or_utc_epoch(stamp: Any, utc_offset_s: Optional[float]) -> Optional[int]:
    """Convert an ISO 8601 timestamp (local with ``utc_offset_s``, or timezone-aware) to UTC epoch seconds."""
    if not isinstance(stamp, str) or not stamp.strip():
        return None
    text = stamp.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        return int(dt.timestamp())
    if utc_offset_s is None:
        return None
    return int(dt.replace(tzinfo=timezone.utc).timestamp() - utc_offset_s)


def split_hourly_series(
    points: list[HourlyWeatherPoint],
    reference_utc: Optional[int] = None,
    max_forecast_hours: int = 72,
    max_past_hours: int = 24,
) -> tuple[Optional[list[HourlyWeatherPoint]], Optional[list[PressureHistoryPoint]]]:
    """Split a chronological hourly list into upcoming forecast hours and past 24h sea-level pressure history.

    When ``reference_utc`` falls inside the series span, the split is anchored at the start of the current UTC hour
    so cached series stay aligned with "now" and never duplicate the boundary hour between history and forecast.
    When ``reference_utc`` is omitted or outside the series span (e.g. a recorded historical fixture), any leading
    hours beyond ``max_forecast_hours`` (up to ``max_past_hours``) form the past pressure history.
    """
    if not points:
        return None, None
    by_time: dict[int, HourlyWeatherPoint] = {p.time_utc: p for p in points}
    ordered = [by_time[t] for t in sorted(by_time)]
    if reference_utc is not None and ordered[0].time_utc <= reference_utc <= ordered[-1].time_utc:
        now_hour = (reference_utc // 3600) * 3600
        past_start = now_hour - max_past_hours * 3600
        past = [
            PressureHistoryPoint(time_utc=p.time_utc, pressure_hpa=p.pressure_hpa)
            for p in ordered
            if past_start <= p.time_utc < now_hour and p.pressure_hpa is not None
        ]
        forecast = [p for p in ordered if p.time_utc >= now_hour][:max_forecast_hours]
    elif len(ordered) > max_forecast_hours:
        split_idx = min(max_past_hours, len(ordered) - max_forecast_hours)
        past = [
            PressureHistoryPoint(time_utc=p.time_utc, pressure_hpa=p.pressure_hpa)
            for p in ordered[:split_idx]
            if p.pressure_hpa is not None
        ]
        forecast = ordered[split_idx : split_idx + max_forecast_hours]
    else:
        past = []
        forecast = ordered[:max_forecast_hours]
    return (forecast or None), (past or None)


def rain_hourly_of(bundle: Optional[Mapping[str, Any]], reference_utc: int) -> Optional[RainHourly]:
    """The precipitation of each hour of the forecast from the hour in progress at ``reference_utc`` (``rain_hourly`` of
    ``/v1/point``): the hours of the bundle's ``hourly_all`` (the source of ``hourly``) first, then, after the last of them, the
    hours of its ``rain_hours`` (Open-Meteo's hourly part, up to ``MAX_FORECAST_DAYS``). An hour neither gives is ``None``.

    The hours are the source's (local hours: in a time zone of half hours they start at half past in UTC), counted from the
    first one that has not ended; a step is the precipitation of the hour that starts at its time, as an hour of ``hourly_all``
    is (the parsers read the sources that label an amount by the end of its hour one hour later, ADR 0080). ``None`` when no
    hour from then on has a precipitation."""
    if not bundle:
        return None
    own: dict[int, float] = {
        p.time_utc: p.precipitation_mm
        for p in bundle.get("hourly_all") or []
        if isinstance(p, HourlyWeatherPoint) and p.precipitation_mm is not None and p.time_utc + 3600 > reference_utc
    }
    last_own = max(own, default=None)
    later: dict[int, float] = {
        int(t): float(mm)
        for t, mm in bundle.get("rain_hours") or []
        if mm is not None and int(t) + 3600 > reference_utc and (last_own is None or int(t) > last_own)
    }
    values = {**later, **own}
    if not values:
        return None
    start = min(values)
    end = start + MAX_FORECAST_DAYS * 24 * 3600
    known = [t for t in values if t < end]
    steps = [values.get(t) for t in range(start, max(known) + 3600, 3600)]
    return RainHourly(start_utc=start, mm_per_step=steps)


def _sky_values(point: HourlyWeatherPoint) -> tuple[Optional[int], Optional[int], Optional[int], Optional[float]]:
    """The clouds by level and the radiation of an hour: the four values of a row of ``sky_hours``."""
    return (point.cloud_low_pct, point.cloud_mid_pct, point.cloud_high_pct, point.shortwave_wm2)


def sky_hourly_of(bundle: Optional[Mapping[str, Any]], reference_utc: int) -> Optional[SkyHourly]:
    """The clouds by level and the solar radiation of each hour of the forecast from the hour in progress at ``reference_utc``
    (``sky_hourly`` of ``/v1/point``), from the same hours as ``rain_hourly_of``: the bundle's ``hourly_all`` first, then, after
    the last of them, the rows of its ``sky_hours`` (``(UTC epoch of the hour, low, mid, high, W/m2)``, Open-Meteo's hourly part).

    A step is the hour that starts at its time, as an hour of ``hourly_all`` is: its clouds are the source's at that time (an
    instant), its radiation the mean over that hour. The parser already reads Open-Meteo's radiation one hour later, where it
    gives the mean of the hour before (``PRECEDING_HOUR_VARIABLES``; seen on 2026-12-01 in Biarritz: 6 W/m2 at 18:00 with the
    sun set at 17:30, 12 at 09:00 with the sun up at 08:20), so nothing is shifted here. ``None`` when no step from the hour in
    progress has a value.

    ``sky_light`` of the bundle (W/m2 by the start of the hour) takes the place of the radiation of an hour: the sky Meteosat sees (ADR 0134)."""
    if not bundle:
        return None
    light: Mapping[int, float] = bundle.get("sky_light") or {}
    own: dict[int, tuple[Any, ...]] = {
        p.time_utc: (*_sky_values(p)[:3], light.get(p.time_utc, p.shortwave_wm2))
        for p in bundle.get("hourly_all") or []
        if isinstance(p, HourlyWeatherPoint) and any(v is not None for v in _sky_values(p))
    }
    last_own = max(own, default=None)
    later: dict[int, tuple[Any, ...]] = {}
    for row in bundle.get("sky_hours") or []:
        if len(row) >= 5 and (last_own is None or int(row[0]) > last_own) and any(v is not None for v in row[1:5]):
            later[int(row[0])] = tuple(row[1:5])
    values = {**later, **own}
    starts = [t for t in values if t + 3600 > reference_utc]
    if not starts:
        return None
    start = min(starts)
    end = start + MAX_FORECAST_DAYS * 24 * 3600
    empty: tuple[Any, ...] = (None, None, None, None)

    def step(t: int) -> tuple[Optional[int], Optional[int], Optional[int], Optional[int]]:
        low, mid, high, sw = values.get(t, empty)[:4]
        return (
            _percent(low),
            _percent(mid),
            _percent(high),
            None if sw is None else max(0, int(round(float(sw)))),
        )

    steps = [step(t) for t in range(start, end, 3600)]
    while steps and all(v is None for v in steps[-1]):
        steps.pop()
    if not steps:
        return None
    return SkyHourly(
        start_utc=start,
        cloud_low_pct=[s[0] for s in steps],
        cloud_mid_pct=[s[1] for s in steps],
        cloud_high_pct=[s[2] for s in steps],
        shortwave_wm2=[s[3] for s in steps],
    )


def _fade_seam(values: dict[int, float], seam: int, mismatch: float) -> None:
    """Spread ``mismatch`` (degrees C: how far the forecast after ``seam`` is above the one up to it) over the ``SEAM_FADE_HOURS``
    hours after ``seam``: the hour ``k`` hours after it moves by ``-mismatch * (SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS``. An hour
    without a value stays without one."""
    for k in range(1, SEAM_FADE_HOURS):
        t = seam + k * 3600
        if t in values:
            values[t] = round(values[t] - mismatch * (SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS, 1)


def _run_seams(values: Mapping[int, float], reference_utc: int) -> list[tuple[int, float]]:
    """The seams between two runs of ECMWF IFS in Open-Meteo's hours (``SHORT_RUN_HORIZON_HOURS``): ``(start of the last hour of the
    newer run, mismatch)``, the mismatch being how far the step to the next hour is off the mean slope of the hour before and the hour
    after it. In a time zone of half hours no hour starts at the end of the run, and none is looked for."""
    seams: list[tuple[int, float]] = []
    lowest = (SHORT_RUN_HORIZON_HOURS - SHORT_RUN_MAX_AGE_HOURS) * 3600
    for seam in sorted(values):
        if seam % 3600 or (seam // 3600) % 24 not in SHORT_RUN_UTC_HOURS:
            continue
        if not lowest <= seam - reference_utc <= SHORT_RUN_HORIZON_HOURS * 3600:
            continue
        before, after, beyond = values.get(seam - 3600), values.get(seam + 3600), values.get(seam + 7200)
        if before is None or after is None or beyond is None:
            continue
        mismatch = (after - values[seam]) - ((values[seam] - before) + (beyond - after)) / 2
        if abs(mismatch) >= SEAM_MIN_EXCESS_C:
            seams.append((seam, mismatch))
    return seams


def temp_hourly_of(bundle: Optional[Mapping[str, Any]], reference_utc: int) -> Optional[TempHourly]:
    """The air temperature at the start of each hour of the forecast from the hour in progress at ``reference_utc``
    (``temp_hourly`` of ``/v1/point``), from the same hours as ``rain_hourly_of``: the bundle's ``hourly_all`` first, then,
    after the last of them, the hours of its ``temp_hours`` (``(UTC epoch of the hour, degrees C)``, Open-Meteo's hourly part,
    up to ``MAX_FORECAST_DAYS``). An hour neither gives is ``None``.

    A step is the temperature at its time, an instant, as ``temp_c`` of an hour of ``hourly_all``: nothing is shifted. Two seams
    are faded (``SEAM_FADE_HOURS``): where Open-Meteo takes over, by the difference of the two at the last hour of ``hourly_all``
    (``temp_hours`` gives that hour too); and where Open-Meteo goes from one run of ECMWF IFS to an older one (``_run_seams``).
    A seam already faded inside ``hourly_all`` (``temp_seams_utc``: ``with_later_temperatures``, France) is listed with them.
    ``None`` when no hour from the hour in progress on has a temperature."""
    if not bundle:
        return None
    own: dict[int, float] = {
        p.time_utc: p.temp_c
        for p in bundle.get("hourly_all") or []
        if isinstance(p, HourlyWeatherPoint) and p.temp_c is not None and p.time_utc + 3600 > reference_utc
    }
    last_own = max(own, default=None)
    public: dict[int, float] = {int(t): round(float(c), 1) for t, c in bundle.get("temp_hours") or [] if c is not None}
    later = {t: c for t, c in public.items() if t + 3600 > reference_utc and (last_own is None or t > last_own)}
    values = {**later, **own}
    if not values:
        return None
    seams: list[int] = [int(seam) for seam in bundle.get("temp_seams_utc") or []]
    if last_own is not None and last_own in public and later:
        mismatch = public[last_own] - own[last_own]
        if round(mismatch, 1):
            _fade_seam(values, last_own, mismatch)
            seams.append(last_own)
    # The hours told by several models (``with_mean_temperature``) are not one run after another: no seam is looked for among them.
    told_until = int(bundle.get("temp_told_until") or 0)
    for seam, mismatch in _run_seams(values, reference_utc):
        if seam <= told_until:
            continue
        _fade_seam(values, seam, mismatch)
        seams.append(seam)
    start = min(values)
    end = start + MAX_FORECAST_DAYS * 24 * 3600
    known = [t for t in values if t < end]
    steps = [values.get(t) for t in range(start, max(known) + 3600, 3600)]
    return TempHourly(start_utc=start, temp_c=steps, seams_utc=sorted(s for s in seams if start <= s < end))


def code_hourly_of(bundle: Optional[Mapping[str, Any]], reference_utc: int) -> Optional[CodeHourly]:
    """The WMO weather code of each hour of the forecast from the hour in progress at ``reference_utc`` (``code_hourly`` of
    ``/v1/point``), from the same hours as ``temp_hourly_of``: the bundle's ``hourly_all`` first, then, after the last of them,
    the hours of its ``code_hours`` (``(UTC epoch of the hour, code)``, Open-Meteo's hourly part, up to ``MAX_FORECAST_DAYS``).
    An hour neither gives is ``None``, never 0.

    A step is the code of the hour that starts at its time, as ``weather_code`` of an hour of ``hourly_all``: nothing is
    shifted. ``None`` when no hour from the hour in progress on has a code."""
    if not bundle:
        return None
    own: dict[int, int] = {
        p.time_utc: p.weather_code
        for p in bundle.get("hourly_all") or []
        if isinstance(p, HourlyWeatherPoint) and p.weather_code is not None and p.time_utc + 3600 > reference_utc
    }
    last_own = max(own, default=None)
    later: dict[int, int] = {
        int(t): int(c)
        for t, c in bundle.get("code_hours") or []
        if c is not None and int(t) + 3600 > reference_utc and (last_own is None or int(t) > last_own)
    }
    values = {**later, **own}
    if not values:
        return None
    start = min(values)
    end = start + MAX_FORECAST_DAYS * 24 * 3600
    known = [t for t in values if t < end]
    steps = [values.get(t) for t in range(start, max(known) + 3600, 3600)]
    return CodeHourly(start_utc=start, code=steps)


# What no weather can be: a filler value (-9999) or a change of unit is not clamped to 0, which reads as "calm, dry, clear sky", nor
# served as it came. Bounds of ours, wider than the records measured on Earth (-89.2 and 56.7 °C, 870 and 1085 hPa, a gust of 408 km/h).
TEMPERATURE_BOUNDS_C = (-95.0, 65.0)
FELT_TEMPERATURE_BOUNDS_C = (-150.0, 100.0)
PRESSURE_BOUNDS_HPA = (850.0, 1100.0)
MAX_WIND_KMH = 500.0
MAX_HOURLY_RAIN_MM = 500.0
MAX_DAILY_RAIN_MM = 2500.0
MAX_DAILY_SNOW_CM = 400.0
MAX_UV_INDEX = 50.0
MAX_RADIATION_WM2 = 2000.0
FREEZING_LEVEL_BOUNDS_M = (-500.0, 8000.0)
ROUNDING = 0.5  # a model's rounding goes this little below 0, or over 100 %: such a value is clamped

# The units the parsers read the values in. An answer that names another one is refused.
OPEN_METEO_UNITS = {
    "temperature_2m": "°C",
    "temperature_2m_min": "°C",
    "temperature_2m_max": "°C",
    "apparent_temperature": "°C",
    "dew_point_2m": "°C",
    "wind_speed_10m": "km/h",
    "wind_gusts_10m": "km/h",
    "wind_speed_10m_max": "km/h",
    "precipitation": "mm",
    "precipitation_sum": "mm",
    "snowfall_sum": "cm",
    "pressure_msl": "hPa",
    "sunshine_duration": "s",
    "freezing_level_height": "m",
}
MET_NORWAY_UNITS = {
    "air_temperature": "celsius",
    "wind_speed": "m/s",
    "precipitation_amount": "mm",
    "air_pressure_at_sea_level": "hPa",
}


# An answer whose current weather is older than this is not the weather of now (ours: the sources give a time of the last hour).
CURRENT_MAX_AGE_S = 6 * 3600


def _check_units(units: Any, expected: dict[str, str]) -> None:
    """Raise ``ValueError`` when ``units`` names another unit than the one a value is read in. A unit not given is not judged, nor is
    ``undefined``, Open-Meteo's word for a variable the model asked does not have."""
    for name, unit in (units if isinstance(units, dict) else {}).items():
        if name in expected and unit not in (expected[name], "undefined"):
            raise ValueError(f"{name} is in {unit!r}, not in {expected[name]!r}")


def _within(value: Any, low: float, high: float) -> Optional[float]:
    """A provider number inside ``[low, high]``; ``None`` when it is missing or cannot be true."""
    number = optional_float(value)
    return number if number is not None and low <= number <= high else None


def _percent(value: Any) -> Optional[int]:
    """A provider percentage as a whole number of 0 to 100, or ``None`` when it is missing or cannot be true."""
    number = _within(value, -ROUNDING, 110.0)  # an air above saturation is a little over 100 %
    return None if number is None else min(100, max(0, int(round(number))))


def _wmo_code(value: Any) -> Optional[int]:
    """A WMO weather code of 0 to 99, or ``None``: another number is no code, above all not 0, a clear sky."""
    number = _within(value, 0, 99)
    return None if number is None else int(round(number))


def _direction(value: Any) -> Optional[int]:
    """A wind direction in whole degrees of 0 to 359, or ``None`` when it is missing or cannot be true."""
    number = _within(value, -ROUNDING, 360.0 + ROUNDING)
    return None if number is None else int(round(number)) % 360


def _amount(value: Any, high: float, digits: int = 1, low: float = -ROUNDING) -> Optional[float]:
    """An amount (rain, wind, UV index...) of 0 to ``high``, or ``None`` when it is missing or cannot be true."""
    number = _within(value, low, high)
    return None if number is None else round(max(0.0, number), digits)


def _temperature(value: Any, bounds: tuple[float, float] = TEMPERATURE_BOUNDS_C) -> Optional[float]:
    """A temperature in degrees C, one decimal, or ``None`` when it is missing or cannot be true."""
    number = _within(value, *bounds)
    return None if number is None else round(number, 1)


def _pressure(value: Any) -> Optional[float]:
    """A pressure at sea level in hPa, one decimal, or ``None`` when it is missing or cannot be true."""
    number = _within(value, *PRESSURE_BOUNDS_HPA)
    return None if number is None else round(number, 1)


def _metno_wind_kmh(value: Any) -> Optional[float]:
    """A wind of MET Norway (m/s) in km/h, one decimal, or ``None`` when it is missing or cannot be true."""
    number = _within(value, -ROUNDING, MAX_WIND_KMH / 3.6)
    return None if number is None else round(max(0.0, number) * 3.6, 1)


def _refuse_old_current(epoch: Optional[int]) -> None:
    """Raise ``ValueError`` when the time a source gives to its current weather is hours ago; a time not given is not judged."""
    if epoch is not None and clock.wall() - epoch > CURRENT_MAX_AGE_S:
        raise ValueError("the current weather of the answer is too old")


def refuse_old_open_meteo(payload: dict[str, Any]) -> None:
    """``_refuse_old_current`` for an Open-Meteo answer that just came: a server or a proxy may replay an old one. The current weather
    is served without its time; the days and the hours carry theirs, and are not judged here."""
    current = payload.get("current")
    if isinstance(current, dict):
        _refuse_old_current(_parse_local_or_utc_epoch(current.get("time"), optional_float(payload.get("utc_offset_seconds"))))


def _sunshine_hours(seconds: Any) -> Optional[float]:
    """Open-Meteo's sunshine duration of a day (seconds) in hours, one decimal, at most 24; ``None`` when not given."""
    number = _within(seconds, -ROUNDING, 25 * 3600)
    if number is None:
        return None
    return round(min(24.0, max(0.0, number) / 3600), 1)


def rainviewer_enabled_from_env() -> bool:
    """Whether the RainViewer radar is asked: on unless ``VIGIE_ENABLE_RAINVIEWER`` is ``0`` / ``false`` / ``no`` / ``off``.

    The free RainViewer API is for personal and educational use only. An instance that relays the data to
    others (a public instance) should turn it off; ``/v1/point`` then leaves the radar fields unknown.
    """
    return os.environ.get("VIGIE_ENABLE_RAINVIEWER", "1").strip().lower() not in {"0", "false", "no", "off"}


log = logging.getLogger(__name__)


def with_freezing_levels(series: dict[str, Any], levels: Mapping[int, int]) -> dict[str, Any]:
    """The hourly ``series`` with each hour's freezing level taken from ``levels`` (``OpenMeteoCollector.fetch_freezing_levels``), by
    the start of the hour; an hour ``levels`` has not, or all of them when it is empty, has none (ADR 0103: one model, never two).

    The series is a cached value: it is not changed, a new one is returned; the same one when no hour changes."""
    hours = series.get("hourly_all") or []
    out = [
        point.model_copy(update={"freezing_level_m": levels.get(point.time_utc)})
        if isinstance(point, HourlyWeatherPoint) and point.freezing_level_m != levels.get(point.time_utc)
        else point
        for point in hours
    ]
    if all(new is old for new, old in zip(out, hours, strict=True)):
        return series
    return {**series, "hourly_all": out}


def _fresh(result: Any) -> Optional[dict[str, Any]]:
    """The value of a part asked of a model by its name when it came fresh; ``None`` when it failed or is an expired entry."""
    if isinstance(result, Fetched) and not result.stale and isinstance(result.value, dict):
        return result.value
    return None


def _has_hours(payload: Any) -> bool:
    """Whether an Open-Meteo answer lists the times of its ``hourly`` block, whatever the values are."""
    hourly = payload.get("hourly") if isinstance(payload, dict) else None
    return isinstance(hourly, dict) and isinstance(hourly.get("time"), list) and bool(hourly["time"])


def as_stale_bundle(bundle: dict[str, Any]) -> dict[str, Any]:
    """The weather bundle labelled as coming from an expired cache entry (``stale``, and the provider name says so)."""
    return {**bundle, "provider_name": f"{bundle['provider_name']} (stale cache)", "stale": True}


class OpenMeteoCollector(BaseCollector[dict[str, Any]]):
    """Primary collector: Open-Meteo forecast with four 15-minute rain amounts and the daily forecast.

    A position costs two requests, refreshed at the pace of what they carry:

    - ``now``: the current conditions and four 15-minute rain amounts (11 variables, weight 1.1),
      every 15 minutes, the resolution of that data;
    - ``daily``: the daily forecast (7 variables, 14 days) and the hourly cloud cover of the next 48 hours (one
      variable, read by the aurora estimate), weight 1.0, every hour, because the weather models are updated
      every hour at best.

    Asked as one request they would weigh 1.8 calls (18 variables) at every refresh of the shortest
    lifetime; two requests with their own lifetimes weigh 1.1 + 1.0 / 4 per quarter of an hour.
    Splitting never costs a field: the two sets of variables are the ones the single request had.

    Where a model is asked by its name (``named_model_at``: DWD ICON-D2 in the Netherlands and the west of Germany, ADR 0071), each
    part is asked twice, once of ``best_match`` and once of that model alone (``models=<key>``, the same variables, the same
    weight, its own cache entry), and the model's values are used where it has them. A cell there costs twice what it costs
    elsewhere.
    """

    BASE_URL = "https://api.open-meteo.com/v1/forecast"

    # Variables of the "now" request, then of the "daily" request.
    CURRENT_VARIABLES = (
        "temperature_2m,apparent_temperature,relative_humidity_2m,"
        "pressure_msl,wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
        "precipitation,weather_code,uv_index"
    )
    NOWCAST_VARIABLES = "precipitation"
    # The weather code of a day is worked out from its hours (``HOURLY_VARIABLES``, ADR 0127), not asked.
    DAILY_VARIABLES = (
        "temperature_2m_max,temperature_2m_min,"
        "precipitation_sum,precipitation_probability_max,"
        "wind_speed_10m_max,uv_index_max,sunshine_duration,snowfall_sum"
    )
    # Asked with the daily forecast, for its whole local days: the cloud cover, kept for the next ``HOURLY_FORECAST_HOURS`` only, and
    # the weather code, for that of the days. 10 variables in all, the weight stays 1.0.
    HOURLY_VARIABLES = "cloud_cover,weather_code"
    HOURLY_FORECAST_HOURS = 48
    # Full hourly series for non-compact ``/v1/point`` charts (17 variables, weight 1.7; 72 forecast + 24 past hours). Kept as its own
    # 6-hour cache (global NWP runs are 6-hourly) so compact displays and snapshots never pay for it. The freezing level of its hours
    # is not asked here but of one model alone (``FREEZING_MODEL``, ADR 0103).
    HOURLY_DETAIL_VARIABLES = (
        "temperature_2m,apparent_temperature,dew_point_2m,"
        "precipitation,precipitation_probability,"
        "wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
        "cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,"
        "pressure_msl,uv_index,shortwave_radiation,weather_code,is_day"
    )
    HOURLY_DETAIL_HOURS = 72
    HOURLY_PAST_HOURS = 24
    HOURLY_TTL_SECONDS = 21600
    # The freezing level (iso 0) of the hours of the hourly series, everywhere: GFS 0.25 degree alone (``gfs_global``, whose only model
    # with this variable is GFS 0.25 degree), asked without the altitude, so that every altitude asked at a place gives the same level
    # (ADR 0103). ``best_match`` gave ICON's, which, on a mountain cell whose ground is above the real level, gives a height near its
    # own ground: 1,870 m above Chamonix when Vigie's temperatures put 0 degree C near 1,190 m, and a level that moved with the
    # altitude asked (1,870 m at the top, 1,230 m at the foot, the same hour). A request of its own (``_freezing_levels``), kept in an
    # entry of its own keyed by the cell alone (``fetch_freezing_levels``): one variable (weight 1), the 72 hours ahead and the 6 a
    # cached series can age, and the 24 past ones.
    FREEZING_MODEL = "gfs_global"
    FREEZING_VARIABLES = "freezing_level_height"
    FREEZING_FORECAST_HOURS = HOURLY_DETAIL_HOURS + 6
    # How long an answer of GFS without a single level is kept, and a failed read held, before the levels are asked again: the hours
    # have none meanwhile (ADR 0103). An answer with levels is kept as long as the hourly part (``HOURLY_TTL_SECONDS``).
    FREEZING_RETRY_S = 600.0
    # The same request reaches the 14 days of the daily forecast (``forecast_days`` 14, ``forecast_hours`` 336) for the precipitation of
    # each hour (``rain_hourly`` of ``/v1/point``): the weight stays 1.8, since it counts days only beyond 14. Past the hours kept whole
    # (the 72 ahead, plus the 6 a cached answer can age), only the precipitation is kept: the cache does not grow by 264 full hours.
    HOURLY_RAIN_DAYS = MAX_FORECAST_DAYS
    # The daily forecast is refreshed every hour: the models are updated hourly at best
    # (https://open-meteo.com/en/docs, table "Update frequency"). The "now" part uses ``ttl_seconds``.
    DAILY_TTL_SECONDS = 3600

    reads_a_place = True

    def __init__(
        self, http_client: Optional[httpx.AsyncClient] = None, grid_deg: Optional[float] = None
    ) -> None:
        super().__init__(
            provider_id="open_meteo_hd",
            name="Open-Meteo High-Def (AROME / HRRR / IFS / ICON)",
            domain="weather",
            # 15 minutes: the temporal resolution of the ``current`` and ``minutely_15`` data (the models
            # themselves are updated every hour at best). https://open-meteo.com/en/docs
            ttl_seconds=900,
            is_fallback=False,
            http_client=http_client,
            connection=OPEN_METEO_CONNECTION,
        )
        self.BASE_URL = open_meteo_forecast_url()
        # A third more entries than the other collectors: a place read with its hours has four, the freezing levels of its cell
        # (``fetch_freezing_levels``, one variable) besides its "now", "daily" and "hourly" parts. The read ahead of the 600 main
        # towns (``points_warm``) holds about 2,400 of them, which must fit in the half of the cache that may be held, and the
        # places with their hours that visitors ask keep the room they had (ADR 0103).
        self.cache_max_entries = CACHE_MAX_ENTRIES + CACHE_MAX_ENTRIES // 3
        self.grid_deg = (
            grid_deg
            if grid_deg is not None
            else grid_step_from_env("VIGIE_GRID_FORECAST_DEG", DEFAULT_FORECAST_GRID_DEG)
        )
        # The hourly parts whose last read failed, by cache key, with the monotonic time until which they are not asked again
        # (``_hold_hourly_failure``, ADR 0094). In the order the failures were kept, so the ones that ended go first.
        self._hourly_failed_until: OrderedDict[str, float] = OrderedDict()
        # The same for the freezing levels of a cell (``_hold_freezing_failure``), held ``FREEZING_RETRY_S``.
        self._freezing_failed_until: OrderedDict[str, float] = OrderedDict()
        # The chance of rain of France, ECMWF's, set on the days and the hours each time they are read (ADR 0119).
        self.rain_chance = RainChanceReader(self, MAX_FORECAST_DAYS, self.HOURLY_PAST_HOURS)

    def cache_keys_for(
        self, lat: float, lon: float, elevation_m: Optional[int] = None, model: Optional[str] = None
    ) -> tuple[str, str]:
        """Cache keys of the "now" and the "daily" parts of a point: its cell on the forecast grid (no number of days), and the
        altitude asked when there is one. ``model``: the parts asked of that model by its name (``om-now-icon_d2:...``)."""
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        cell = f"{coord_str(s_lat)},{coord_str(s_lon)}{elevation_key(elevation_m)}"
        tag = f"-{model}" if model else ""
        return f"om-now{tag}:{cell}", f"om-daily{tag}:{cell}"

    def hourly_cache_key_for(
        self, lat: float, lon: float, elevation_m: Optional[int] = None, model: Optional[str] = None
    ) -> str:
        """Cache key of the detailed hourly series (72h forecast + 24h past pressure) for non-compact ``/v1/point``."""
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        tag = f"-{model}" if model else ""
        return f"om-hourly{tag}:{coord_str(s_lat)},{coord_str(s_lon)}{elevation_key(elevation_m)}"

    def freezing_cache_key_for(self, lat: float, lon: float) -> str:
        """Cache key of GFS's freezing levels of a point (``fetch_freezing_levels``): its cell on the forecast grid, never an altitude
        nor a model, so that every altitude asked at a place reads the same entry (ADR 0103)."""
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        return f"om-freezing:{coord_str(s_lat)},{coord_str(s_lon)}"

    def get_stale_point(self, lat: float, lon: float, elevation_m: Optional[int] = None) -> Optional[dict[str, Any]]:
        """Return the last cached forecast of a point, even if its TTL has expired, with the age of each part that has
        (``current_age_s``, ``daily_age_s``).

        ``None`` when the current conditions were never cached; a missing daily forecast is unknown (empty).
        """
        now_key, daily_key = self.cache_keys_for(lat, lon, elevation_m)
        now = self._get_stale_cache(now_key)
        if now is None:
            return None
        daily = self._get_stale_cache(daily_key) or {"utc_offset_s": None, "daily_10d": []}
        ages = {
            "current_age_s": self._age_past(now_key, self.ttl_seconds),
            "daily_age_s": self._age_past(daily_key, self.DAILY_TTL_SECONDS),
        }
        bundle = {**self._merge_parts(now, daily), **ages}
        model = named_model_at(*snap_to_grid(lat, lon, self.grid_deg))
        if model is None:
            return bundle
        named_now_key, named_daily_key = self.cache_keys_for(lat, lon, elevation_m, model.key)
        return self._with_named_model(
            bundle,
            model,
            self._as_recent_as(named_now_key, now_key, self.ttl_seconds),
            self._as_recent_as(named_daily_key, daily_key, self.DAILY_TTL_SECONDS),
        )

    def _age_past(self, cache_key: str, ttl_seconds: float) -> Optional[int]:
        """The age of the answer held for ``cache_key`` when it is past ``ttl_seconds``; ``None`` for a fresh one or none."""
        age = self.cached_age_s(cache_key)
        return age if age is not None and age > ttl_seconds else None

    def _as_recent_as(self, named_key: str, key: str, ttl_seconds: float) -> Optional[dict[str, Any]]:
        """The expired part of the model asked by its name, unless it is older than ``best_match``'s by more than one lifetime: the
        age the bundle gives is ``best_match``'s, and an older answer must not be written over a newer one."""
        named_age, age = self.cached_age_s(named_key), self.cached_age_s(key)
        if named_age is None or (age is not None and named_age > age + ttl_seconds):
            return None
        return self._get_stale_cache(named_key)

    async def fetch_point(
        self, lat: float, lon: float, allow_stale_on_error: bool = False, elevation_m: Optional[int] = None
    ) -> dict[str, Any]:
        """Fetch the full forecast (``MAX_FORECAST_DAYS`` days) near the coordinates, snapped to the forecast grid.

        Both parts are needed: when one of them cannot be had, the error is raised so that the caller
        falls back to another provider. A part served from an expired entry because the call budget is
        used up makes the whole bundle stale (``bundle["stale"]``, and the provider name says so). When every stale part is
        an answer held while the self-hosted instance was late (``Fetched.kept``), the bundle also carries ``kept``.
        ``elevation_m``: the altitude the weather is asked for (Open-Meteo's ``elevation``); ``None``, the cell's own.
        """
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        now_key, daily_key = self.cache_keys_for(lat, lon, elevation_m)
        model = named_model_at(s_lat, s_lon)
        asks = [
            self.fetch_ex(
                now_key,
                lat=s_lat,
                lon=s_lon,
                part="now",
                elevation_m=elevation_m,
                allow_stale_on_error=allow_stale_on_error,
            ),
            self.fetch_ex(
                daily_key,
                lat=s_lat,
                lon=s_lon,
                part="daily",
                elevation_m=elevation_m,
                ttl_seconds=self.DAILY_TTL_SECONDS,
                allow_stale_on_error=allow_stale_on_error,
            ),
        ]
        if model is not None:
            # The same two parts asked of the model alone; used only fresh: when they fail, ``best_match`` gives the weather.
            named_now_key, named_daily_key = self.cache_keys_for(lat, lon, elevation_m, model.key)
            asks += [
                self.fetch_ex(
                    named_now_key,
                    lat=s_lat,
                    lon=s_lon,
                    part="now",
                    elevation_m=elevation_m,
                    model=model.key,
                    allow_stale_on_error=False,
                ),
                self.fetch_ex(
                    named_daily_key,
                    lat=s_lat,
                    lon=s_lon,
                    part="daily",
                    elevation_m=elevation_m,
                    model=model.key,
                    ttl_seconds=self.DAILY_TTL_SECONDS,
                    allow_stale_on_error=False,
                ),
            ]
        parts, chance = await asyncio.gather(asyncio.gather(*asks, return_exceptions=True), self.rain_chance.at(s_lat, s_lon))
        now, daily = parts[0], parts[1]
        for part in (now, daily):
            if isinstance(part, BaseException):
                raise part
        assert isinstance(now, Fetched) and isinstance(daily, Fetched)
        bundle = with_rain_chance_of_days(self._merge_parts(now.value, daily.value), chance)
        if model is not None:
            bundle = self._with_named_model(bundle, model, _fresh(parts[2]), _fresh(parts[3]))
        if not (now.stale or daily.stale):
            return bundle
        stale_bundle = {
            **as_stale_bundle(bundle),
            "current_age_s": now.age_s if now.stale else None,
            "daily_age_s": daily.age_s if daily.stale else None,
        }
        if all(part.kept for part in (now, daily) if part.stale):
            # Only answers held while our own Open-Meteo instance was late (``Fetched.kept``): the caller keeps them.
            stale_bundle["kept"] = True
        return stale_bundle

    async def fetch_hourly_clouds(self, lat: float, lon: float) -> tuple[list[tuple[int, Optional[float]]], Optional[int]]:
        """The hourly cloud cover of the next 48 hours near the coordinates, and the local UTC offset: the "daily" part alone.

        A place that ``/v1/point`` already asked for costs nothing more; the "now" part is not asked. An expired entry is served
        when the provider fails, for ``CLOUDS_STALE_MAX_AGE_S`` at most (nothing in the answer says its age); past it, or with nothing
        cached, the error is raised.
        """
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        fetched = await self.fetch_ex(
            self.cache_keys_for(lat, lon)[1], lat=s_lat, lon=s_lon, part="daily", ttl_seconds=self.DAILY_TTL_SECONDS
        )
        if fetched.stale and (fetched.age_s or 0) > CLOUDS_STALE_MAX_AGE_S:
            raise CollectorUnavailableError(f"{self.name}: the clouds held are too old")
        daily = fetched.value
        return list(daily.get("hourly_cloud_cover", [])), daily.get("utc_offset_s")

    async def fetch_daily(self, lat: float, lon: float, elevation_m: Optional[int] = None) -> dict[str, Any]:
        """The "daily" part alone: ``utc_offset_s``, ``daily_10d`` (14 days, a name kept from when it was 10) and ``hourly_cloud_cover`` (48 hours).

        For the points whose current conditions come from another provider (Météo-France in France): the rain probability, the
        days that provider does not cover and the cloud cover stay Open-Meteo's. An expired entry is served when the provider
        fails, with its age (``daily_age_s``); with nothing cached the error is raised."""
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        daily, chance = await asyncio.gather(
            self.fetch_ex(
                self.cache_keys_for(lat, lon, elevation_m)[1],
                lat=s_lat,
                lon=s_lon,
                part="daily",
                elevation_m=elevation_m,
                ttl_seconds=self.DAILY_TTL_SECONDS,
            ),
            self.rain_chance.at(s_lat, s_lon),
        )
        days = with_rain_chance_of_days(daily.value, chance)
        return {**days, "daily_age_s": daily.age_s} if daily.stale else days

    async def fetch_hourly(
        self,
        lat: float,
        lon: float,
        allow_stale_on_error: bool = True,
        elevation_m: Optional[int] = None,
        expired_fallback: bool = True,
    ) -> dict[str, Any]:
        """Detailed hourly weather series (24h past + 72h forecast) for non-compact ``/v1/point``, cached 6 hours.

        Where a model is asked by its name (``named_model_at``), its hours are used where it has a temperature. Every hour gets GFS's
        freezing level of the cell, read from its own entry once the series is had (``fetch_freezing_levels``, ADR 0103), or none.

        ``expired_fallback=False``: never the expired entry, of whatever age, in place of a read that could not be made (a failure, an
        open circuit, a used-up budget): ``CollectorUnavailableError`` instead. The value returned carries no stale flag, so every
        caller that serves it asks for this (``_france_bundle``, ``_overseas_bundle``, and ``_fetch_weather_sources`` for a point
        Open-Meteo serves whole), or a series hours or days old would be served as fresh (ADR 0091, ADR 0094). The answer held while
        our own instance is late (``kept``, at most ``KEPT_ANSWER_GRACE_S`` past its 6 hours, ADR 0039) still stands in, as it does
        for every part.

        A read that could not be made is kept per cell for the delay of the collector's circuit (``recovery_timeout_seconds``):
        the calls of that cell within it ask nothing and get what a failed read gives (``_hold_hourly_failure``, ADR 0094)."""
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        model = named_model_at(s_lat, s_lon)
        key = self.hourly_cache_key_for(lat, lon, elevation_m)

        async def read(cache_key: str, model_key: Optional[str], allow_stale: bool) -> Fetched[dict[str, Any]]:
            """One hourly part, not asked while a failure of its own is kept (``cache_only``: a fresh entry or, when ``allow_stale``,
            the expired one; else ``CollectorUnavailableError``, as after a failure). The failure is kept by the read that failed
            (``_upstream``), not by its callers."""
            return await self.fetch_ex(
                cache_key,
                lat=s_lat,
                lon=s_lon,
                part="hourly",
                elevation_m=elevation_m,
                model=model_key,
                ttl_seconds=self.HOURLY_TTL_SECONDS,
                allow_stale_on_error=allow_stale,
                cache_only=self._hourly_failure_held(cache_key),
            )

        async def best_series() -> dict[str, Any]:
            fetched = await read(key, None, allow_stale_on_error and expired_fallback)
            if not expired_fallback and fetched.stale and not fetched.kept:
                raise CollectorUnavailableError(f"{self.name}: the hourly series of {key} is expired and could not be read again")
            return fetched.value

        best = best_series()
        if model is None:
            hourly, chance = await asyncio.gather(best, self.rain_chance.at(s_lat, s_lon))
            hourly = with_rain_chance_of_hours(hourly, chance)
        else:
            hourly, named = await asyncio.gather(
                best,
                read(self.hourly_cache_key_for(lat, lon, elevation_m, model.key), model.key, False),
                return_exceptions=True,
            )
            if isinstance(hourly, BaseException):
                raise hourly
            named_value = _fresh(named)
            if named_value is not None:
                # The hours of the model asked by its name replace those of ``best_match``; GFS's freezing levels are set on them below.
                # The two days compared are that model's alone, never one day of each (ADR 0141).
                hourly = {
                    **hourly,
                    "hourly_all": named_hours(hourly.get("hourly_all") or [], named_value.get("hourly_all") or []),
                    "day_temps": named_value.get("day_temps") or [],
                }
        # After the series, never with it: a series that cannot be had costs no request of GFS.
        return with_freezing_levels(hourly, await self.fetch_freezing_levels(lat, lon))

    async def fetch_freezing_levels(self, lat: float, lon: float) -> dict[int, int]:
        """GFS's freezing level of each hour of the cell of ``lat, lon`` (``_freezing_levels``), by the start of the hour; empty when
        there is none to give (ADR 0103).

        Kept in an entry of its own, keyed by the cell alone (``freezing_cache_key_for``): the top and the foot of a ski area, asked at
        their altitudes, read the same levels, with one request. An answer with levels is kept ``HOURLY_TTL_SECONDS`` (6 hours); an
        answer without one, ``FREEZING_RETRY_S`` (10 minutes); a failed read is held as long and asks nothing meanwhile
        (``_hold_freezing_failure``). A read made ahead of any visitor (``public_fallback_withheld``) keeps neither: a visitor's read
        may still ask the public API. While our own instance is late, the levels it gave stand in within ``KEPT_ANSWER_GRACE_S``, as
        the hourly part read with them does (ADR 0039). Never another expired entry (a used-up budget, an open circuit): the hours then
        have no level, never an older run's nor another model's."""
        s_lat, s_lon = snap_to_grid(lat, lon, self.grid_deg)
        key = self.freezing_cache_key_for(lat, lon)
        try:
            fetched = await self.fetch_ex(
                key,
                lat=s_lat,
                lon=s_lon,
                part="freezing",
                ttl_seconds=self.HOURLY_TTL_SECONDS,
                allow_stale_on_error=False,
                cache_only=self._freezing_failure_held(key),
            )
        except CollectorUnavailableError:
            return {}
        return dict(fetched.value["levels"]) if fetched.kept or not fetched.stale else {}

    async def _upstream(self, cache_key: str, ttl_seconds: float, kwargs: dict[str, Any]) -> dict[str, Any]:
        """``BaseCollector._upstream``; for an hourly part, its failure kept (``_hold_hourly_failure``) or forgotten by the read itself.

        The read runs in a task of its own, shared by every caller of its key and started in the context of the first one
        (``_coalesced_upstream``). What it could ask (``public_fallback_withheld``) is its own, not that of a caller who joined it, and
        its outcome is kept even when every caller is gone (a client that hung up). The freezing levels have a read of their own
        (``_freezing_upstream``)."""
        if kwargs.get("part") == "freezing":
            return await self._freezing_upstream(cache_key, ttl_seconds, kwargs)
        if kwargs.get("part") != "hourly":
            return await super()._upstream(cache_key, ttl_seconds, kwargs)
        try:
            value = await super()._upstream(cache_key, ttl_seconds, kwargs)
        except (UseKeptAnswer, CallerShareError):  # our own instance is late (ADR 0039), or one caller has no share left: not a failure
            raise
        except Exception:
            self._hold_hourly_failure(cache_key)
            raise
        self._hourly_failed_until.pop(cache_key, None)
        return value

    async def _freezing_upstream(self, cache_key: str, ttl_seconds: float, kwargs: dict[str, Any]) -> dict[str, Any]:
        """``_upstream`` of the freezing levels of a cell (``fetch_freezing_levels``): ``{"levels": [[start of the hour, metres],
        ...]}``.

        Its failure is never counted against the circuit of the collector: a model that an instance does not sync must not stop the
        weather (600 reads ahead of the main towns, which cannot ask the public API, would open it for every part). It is held
        ``FREEZING_RETRY_S`` instead (``_hold_freezing_failure``) and raised; so is a read the budget refused, which every visitor
        of the cell would otherwise try again. An answer with levels is kept ``ttl_seconds``; one
        without, ``FREEZING_RETRY_S``, or not at all when read ahead of any visitor. Our own instance late: ``UseKeptAnswer``, the
        entry held stands in (``get_open_meteo``), not a failure either."""
        start = clock.monotonic()
        try:
            levels = await self._freezing_levels(
                self._http_client(), float(kwargs["lat"]), float(kwargs["lon"]), kept=self._cache.get(cache_key)
            )
        except (UseKeptAnswer, CallerShareError):
            raise
        except BudgetExhaustedError:  # not a failure of the provider (counted where it was refused, ``_get``), but held as one
            self.budget_refusals += 1
            self._hold_freezing_failure(cache_key)
            raise
        except Exception as exc:
            log.warning("%s: the freezing levels of GFS could not be read (%s)", self.provider_id, type(exc).__name__)
            self._hold_freezing_failure(cache_key)
            raise
        self._freezing_failed_until.pop(cache_key, None)
        value: dict[str, Any] = {"levels": levels}
        elapsed_ms = (clock.monotonic() - start) * 1000.0
        if levels:
            self._record_success(elapsed_ms, cache_key, value, ttl_seconds)
        elif not public_fallback_withheld():
            self._record_success(elapsed_ms, cache_key, value, self.FREEZING_RETRY_S)
        return value

    def _freezing_failure_held(self, cache_key: str) -> bool:
        """Whether a failed read of the freezing levels ``cache_key`` is still held (``_hold_freezing_failure``)."""
        until = self._freezing_failed_until.get(cache_key)
        return until is not None and clock.monotonic() < until

    def _hold_freezing_failure(self, cache_key: str) -> None:
        """Hold a failed read of the freezing levels ``cache_key`` for ``FREEZING_RETRY_S``: not asked again until then, the hours
        have no level meanwhile (ADR 0103). Not when that read was made ahead of any visitor (``public_fallback_withheld``): it could
        not ask the public API, which a visitor's read may still do."""
        if public_fallback_withheld():
            return
        now = clock.monotonic()
        held = self._freezing_failed_until
        held.pop(cache_key, None)
        held[cache_key] = now + self.FREEZING_RETRY_S
        while held and next(iter(held.values())) <= now:  # the same delay for all: the oldest held end first
            held.popitem(last=False)

    def _hourly_failure_held(self, cache_key: str) -> bool:
        """Whether a failed read of the hourly part ``cache_key`` is still kept (``_hold_hourly_failure``)."""
        until = self._hourly_failed_until.get(cache_key)
        return until is not None and clock.monotonic() < until

    def _hold_hourly_failure(self, cache_key: str) -> None:
        """Keep a failed read of the hourly part ``cache_key`` for ``recovery_timeout_seconds``: not asked again until then (ADR 0094).

        The part is asked by every full point of its cell, and the circuit of the collector does not stop that while the other parts
        answer (each answer closes it again): without this, a failing cell was asked at each full point. The delay is the circuit's
        own, so a part that answers again is read at most that long after: a short failure costs a minute of hours, no more.

        Called by the read that failed (``_upstream``), in its own context. Not kept while the circuit is open (it already keeps every
        part from being asked, until it ends), nor when that read was made ahead of any visitor (``without_public_fallback``): it could
        not ask the public API, which a visitor's read may still do, so a visitor who joined it keeps nothing either."""
        if self._quiet_until(cache_key) is not None or public_fallback_withheld():
            return
        now = clock.monotonic()
        held = self._hourly_failed_until
        held.pop(cache_key, None)
        held[cache_key] = now + self.recovery_timeout_seconds
        while held and next(iter(held.values())) <= now:  # the same delay for all: the oldest kept end first
            held.popitem(last=False)

    @staticmethod
    def request_params(
        part: str, lat: float, lon: float, elevation_m: Optional[int] = None, model: Optional[str] = None
    ) -> dict[str, str]:
        """Query parameters of the "now", "daily", or "hourly" request at ``lat, lon``, at ``elevation_m`` metres when given.

        ``model``: that model alone (``models=<key>``) instead of ``best_match``. One model: the variables of the answer keep their
        names, and the weight of the request is the same."""
        params = {"latitude": coord_str(lat), "longitude": coord_str(lon), "timezone": "auto"}
        if model:
            params["models"] = model
        if elevation_m is not None:
            # Open-Meteo corrects the temperature for this altitude and picks the grid cell of the nearest height
            # (https://open-meteo.com/en/docs, ``elevation`` and ``cell_selection``); without it, the altitude of the point asked.
            params["elevation"] = str(elevation_m)
        if part == "daily":
            params["daily"] = OpenMeteoCollector.DAILY_VARIABLES
            params["forecast_days"] = str(MAX_FORECAST_DAYS)
            params["hourly"] = OpenMeteoCollector.HOURLY_VARIABLES
        elif part == "hourly":
            params["hourly"] = OpenMeteoCollector.HOURLY_DETAIL_VARIABLES
            params["forecast_days"] = str(OpenMeteoCollector.HOURLY_RAIN_DAYS)
            params["forecast_hours"] = str(OpenMeteoCollector.HOURLY_RAIN_DAYS * 24)
            params["past_hours"] = str(ASKED_PAST_HOURS)
        elif part == "freezing":
            # One model, whatever ``model`` is, and asked by its callers without an altitude (ADR 0103).
            params["models"] = OpenMeteoCollector.FREEZING_MODEL
            params["hourly"] = OpenMeteoCollector.FREEZING_VARIABLES
            params["forecast_hours"] = str(OpenMeteoCollector.FREEZING_FORECAST_HOURS)
            params["past_hours"] = str(OpenMeteoCollector.HOURLY_PAST_HOURS)
        else:
            params["current"] = OpenMeteoCollector.CURRENT_VARIABLES
            params["minutely_15"] = OpenMeteoCollector.NOWCAST_VARIABLES
            params["forecast_minutely_15"] = "4"
        return params

    @staticmethod
    def own_params(part: str, params: Mapping[str, str]) -> Optional[dict[str, str]]:
        """What is asked of our own instance in the place of ``params``: the highest and the lowest of each step of the model too, where it has
        no longer every hour (ADR 0150). The public API is not asked for them: it may refuse a name that it does not know. A day more than those
        told (``parse_daily``): the last evening is of a step that ends at the first hours of the next."""
        if part == "hourly":
            return {**params, "hourly": f"{params['hourly']},{EXTREMES_OF_STEPS}"}
        if part == "daily":
            return {**params, "hourly": f"{params['hourly']},temperature_2m,{EXTREMES_OF_STEPS}", "forecast_days": str(MAX_FORECAST_DAYS + 1)}
        return None

    @property
    def self_hosted(self) -> bool:
        """Whether the forecasts are read on an instance of our own rather than on the public API."""
        return self.BASE_URL.rstrip("/") != DEFAULT_OPEN_METEO_FORECAST_URL

    @property
    def asks_own_instance(self) -> bool:
        return self.self_hosted

    async def hours_of_places(self, params: Mapping[str, str]) -> bytes:
        """The answer of our own instance for a list of places, for what is worked out in shadow (ADR 0116, ADR 0121) and for the means of the
        wind of every beach (ADR 0152). Raises when it fails: the public API is never asked for it."""
        if not self.self_hosted:
            raise ValueError("no Open-Meteo of our own")
        return (await get_for_a_shadow(self, self._http_client(), self.BASE_URL, params)).content

    def call_weight(self, params: Mapping[str, str]) -> float:
        """Weight of one request under the Open-Meteo rule (see ``app/collectors/weights.py``)."""
        return open_meteo_weight(params, default_forecast_days=7)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
        part = str(kwargs.get("part", "now"))
        model = kwargs.get("model")
        params = self.request_params(
            part, float(kwargs["lat"]), float(kwargs["lon"]), kwargs.get("elevation_m"), model=model
        )
        resp = await get_open_meteo(
            self,
            client,
            self.BASE_URL,
            DEFAULT_OPEN_METEO_FORECAST_URL,
            params,
            kept=kwargs.get("previous"),
            own_params=self.own_params(part, params),
        )
        resp.raise_for_status()
        payload = resp.json()
        refuse_old_open_meteo(payload)
        if part in ("daily", "hourly"):
            payload = with_hours_through_extremes(payload, clock.wall())
        if part == "daily":
            return self.parse_daily(payload)
        if part == "hourly":
            # Without the freezing levels: ``fetch_hourly`` sets them from their own entry (ADR 0103).
            series = with_day_temps(self.parse_hourly(payload), clock.wall(), self.HOURLY_PAST_HOURS)
            # A model asked by its name may have no value here (its hours are there, all null); ``best_match`` has some everywhere.
            if not series["hourly_all"] and (model is None or not _has_hours(payload)):
                raise ValueError("Open-Meteo response has no hour of forecast")
            return self.keep_rain_beyond(series)
        if model is None or not isinstance(payload.get("current"), dict):
            return self.parse_now(payload)
        try:
            return self.parse_now(payload)
        except ValueError:
            # A model asked by its name that has no current temperature here is not a failure of Open-Meteo: the circuit breaker,
            # shared with ``best_match``, must not open for it. The answer is kept as "nothing", and ``best_match`` gives the weather.
            return {"utc_offset_s": None, "current": None, "rain_next_60m": None, "rain_next_60m_start_utc": None}

    @staticmethod
    def _with_named_model(
        bundle: dict[str, Any], model: NamedModel, now: Optional[dict[str, Any]], daily: Optional[dict[str, Any]]
    ) -> dict[str, Any]:
        """``bundle`` (``best_match``'s) with the values of ``model`` where it has them (``app/collectors/named_models.py``)."""
        return with_named_daily(with_named_now(bundle, model, now), daily)

    @staticmethod
    def _merge_parts(now: dict[str, Any], daily: dict[str, Any]) -> dict[str, Any]:
        """Join the "now" and the "daily" parts into the weather bundle the aggregator uses."""
        utc_offset = now.get("utc_offset_s")
        return {
            "provider_name": "Open-Meteo",
            "attribution": credit_text(*OPEN_METEO_WEATHER),
            "utc_offset_s": utc_offset if utc_offset is not None else daily.get("utc_offset_s"),
            "current": now["current"],
            "rain_next_60m": now["rain_next_60m"],
            "rain_next_60m_start_utc": now.get("rain_next_60m_start_utc"),
            "daily_10d": daily["daily_10d"],
            "hourly_cloud_cover": daily.get("hourly_cloud_cover", []),
            "node_elevation_m": daily.get("node_elevation_m"),
        }

    @staticmethod
    def parse_response(payload: dict[str, Any]) -> dict[str, Any]:
        """Normalize a response that carries both parts. Missing variables become ``None``.

        Raises ``ValueError`` when there is no current temperature at all: such a
        response is unusable and the caller must fall back to another provider.
        """
        return OpenMeteoCollector._merge_parts(
            OpenMeteoCollector.parse_now(payload), OpenMeteoCollector.parse_daily(payload)
        )

    @staticmethod
    def parse_now(payload: dict[str, Any]) -> dict[str, Any]:
        """Normalize the current conditions and the 15-minute rain of a response.

        Raises ``ValueError`` when there is no current temperature at all.
        """
        curr = payload.get("current")
        if not isinstance(curr, dict) or _temperature(curr.get("temperature_2m")) is None:
            raise ValueError("Open-Meteo response has no current temperature")
        _check_units(payload.get("current_units"), OPEN_METEO_UNITS)
        _check_units(payload.get("minutely_15_units"), OPEN_METEO_UNITS)
        min15 = payload.get("minutely_15") or {}

        wind_kmh = _amount(curr.get("wind_speed_10m"), MAX_WIND_KMH)
        current_weather = CurrentWeather(
            temp_c=_temperature(curr.get("temperature_2m")),
            feels_like_c=_temperature(curr.get("apparent_temperature"), FELT_TEMPERATURE_BOUNDS_C),
            humidity_pct=_percent(curr.get("relative_humidity_2m")),
            pressure_hpa=_pressure(curr.get("pressure_msl")),
            wind_kmh=wind_kmh,
            gust_kmh=gust_over_wind(_amount(curr.get("wind_gusts_10m"), MAX_WIND_KMH), wind_kmh),
            wind_deg=_direction(curr.get("wind_direction_10m")),
            rain_1h_mm=_amount(curr.get("precipitation"), MAX_HOURLY_RAIN_MM, 2),
            weather_code=_wmo_code(curr.get("weather_code")),
            uv_index=_amount(curr.get("uv_index"), MAX_UV_INDEX),
            aqi_eu=None,
        )

        # The nowcast is all-or-nothing: four numeric 15-minute steps, else unknown.
        steps = [_amount(x, MAX_HOURLY_RAIN_MM, 2) for x in (min15.get("precipitation") or [])[:4]]
        rain_next_60m: Optional[list[float]] = None
        if len(steps) == 4 and None not in steps:
            rain_next_60m = [step for step in steps if step is not None]

        utc_offset = optional_float(payload.get("utc_offset_seconds"))
        # Each value is the sum of the 15 minutes before its time ("Preceding 15 minutes sum" in Open-Meteo's docs): the
        # first step starts 15 minutes before the first time. The times are local (``timezone=auto``).
        rain_start: Optional[int] = None
        if rain_next_60m is not None:
            times = min15.get("time")
            first_time = _parse_local_or_utc_epoch(times[0], utc_offset) if isinstance(times, list) and times else None
            rain_start = None if first_time is None else first_time - NOWCAST_STEP_S
        return {
            "utc_offset_s": None if utc_offset is None else int(utc_offset),
            "current": current_weather,
            "rain_next_60m": rain_next_60m,
            "rain_next_60m_start_utc": rain_start,
        }

    @staticmethod
    def parse_daily(payload: dict[str, Any]) -> dict[str, Any]:
        """Normalize the daily forecast of a response. Missing variables become ``None``.

        Raises ``ValueError`` when there is no day at all: such an answer must not replace the days held.
        """
        _check_units(payload.get("daily_units"), OPEN_METEO_UNITS)
        daily = payload.get("daily") or {}
        times = (daily.get("time") or [])[:MAX_FORECAST_DAYS]
        codes = daily.get("weather_code") or []
        hourly = payload.get("hourly") or {}
        tmins = daily.get("temperature_2m_min") or []
        tmaxs = daily.get("temperature_2m_max") or []
        rains = daily.get("precipitation_sum") or []
        # Where the hours come without their rain, a day whose total is dry has none in any of them (``dry_code.py``).
        dry_days = {str(day) for day, mm in zip(times, rains, strict=False) if (total := _within(mm, -ROUNDING, SEEN_MM)) is not None and total < SEEN_MM}
        daytime: dict[str, int] = {}
        in_daytime: dict[str, list[int]] = {}
        if isinstance(hourly, dict):
            stamps = hourly.get("time") or []
            hour_codes = codes_of_block(hourly, [str(stamp)[:10] in dry_days for stamp in stamps])
            daytime, in_daytime = daytime_codes(stamps, hour_codes), daytime_of_block(stamps, hour_codes)
        of_hours = extremes_of_days(payload, clock.wall())
        probs = daily.get("precipitation_probability_max") or []
        winds = daily.get("wind_speed_10m_max") or []
        uvs = daily.get("uv_index_max") or []
        suns = daily.get("sunshine_duration") or []  # seconds
        snows = daily.get("snowfall_sum") or []  # cm

        def at(values: list[Any], idx: int) -> Any:
            return values[idx] if idx < len(values) else None

        daily_forecasts: list[DailyForecast] = []
        for idx, day_str in enumerate(times):
            try:
                day_iso = date.fromisoformat(str(day_str)).isoformat()
            except ValueError:
                continue
            daily_forecasts.append(
                told_dry(
                    DailyForecast(
                        date=day_iso,
                        # The most severe of the 24 hours, when the source gives it, stands in for a day whose daytime is not all known.
                        code=daytime.get(day_iso, code_of(_wmo_code(at(codes, idx)), 0.0 if day_str in dry_days else None, None)),
                        tmin=_temperature(of_hours[day_iso][0] if day_iso in of_hours else at(tmins, idx)),
                        tmax=_temperature(of_hours[day_iso][1] if day_iso in of_hours else at(tmaxs, idx)),
                        rain_mm=_amount(at(rains, idx), MAX_DAILY_RAIN_MM),
                        rain_probability_pct=_percent(at(probs, idx)),
                        wind_max=_amount(at(winds, idx), MAX_WIND_KMH),
                        uv_max=_amount(at(uvs, idx), MAX_UV_INDEX),
                        sunshine_h=_sunshine_hours(at(suns, idx)),
                        snowfall_cm=_amount(at(snows, idx), MAX_DAILY_SNOW_CM),
                    ),
                    in_daytime.get(day_iso, []),
                )
            )
        if not daily_forecasts:
            raise ValueError("Open-Meteo response has no day of forecast")

        utc_offset = optional_float(payload.get("utc_offset_seconds"))
        return {
            "utc_offset_s": None if utc_offset is None else int(utc_offset),
            "daily_10d": daily_forecasts,
            # The altitude of the temperatures of the days (``forecast_elevation_m`` of ``/v1/point``): kept here too, the hours may fail.
            "node_elevation_m": optional_float(payload.get("elevation")),
            "hourly_cloud_cover": OpenMeteoCollector.parse_hourly_clouds(payload),
        }

    @staticmethod
    def parse_hourly_clouds(payload: dict[str, Any]) -> list[tuple[int, Optional[float]]]:
        """The cloud cover of the hour in progress and of the next ones, ``HOURLY_FORECAST_HOURS`` in all, as ``(UTC epoch of the hour,
        percent)``; a missing value is ``None``, an unreadable hour is left out.

        The times are local (``timezone=auto``): ``utc_offset_seconds`` turns them into UTC. Without it there is no hour at all.
        """
        hourly = payload.get("hourly") or {}
        offset = optional_float(payload.get("utc_offset_seconds"))
        if offset is None or not isinstance(hourly, dict):
            return []
        now = clock.wall()
        hours: list[tuple[int, Optional[float]]] = []
        for stamp, value in zip(hourly.get("time") or [], hourly.get("cloud_cover") or [], strict=False):
            try:
                local = datetime.fromisoformat(str(stamp))
            except ValueError:
                continue
            epoch = int(local.replace(tzinfo=timezone.utc).timestamp() - offset)
            if epoch + 3600 <= now or epoch >= now + OpenMeteoCollector.HOURLY_FORECAST_HOURS * 3600:
                continue
            cover = _within(value, -ROUNDING, 100.0 + ROUNDING)
            hours.append((epoch, None if cover is None else max(0.0, min(100.0, cover))))
        return hours[: OpenMeteoCollector.HOURLY_FORECAST_HOURS]

    @staticmethod
    def keep_rain_beyond(hourly: dict[str, Any]) -> dict[str, Any]:
        """The hourly part with its whole hours cut to the past ones, the 72 ahead and the 6 its cache can age
        (``HOURLY_PAST_HOURS + HOURLY_DETAIL_HOURS`` + 6 from its first hour), the precipitation of every hour kept apart as
        ``rain_hours`` (``(UTC epoch of the hour, mm)``), its clouds by level and radiation as ``sky_hours``
        (``(UTC epoch of the hour, low %, mid %, high %, W/m2)``), its temperature as ``temp_hours`` (``(UTC epoch of the
        hour, degrees C)``), its weather code as ``code_hours`` (``(UTC epoch of the hour, WMO code)``), and 3-hour medium-range samples beyond +72 h up to day 7 (+168 h, plus the 6-hour cache
        lifetime) as ``medium_hours``."""
        points = [p for p in hourly.get("hourly_all") or [] if isinstance(p, HourlyWeatherPoint)]
        if not points:
            return {**hourly, "rain_hours": [], "sky_hours": [], "temp_hours": [], "code_hours": [], "medium_hours": []}
        cache_age_hours = OpenMeteoCollector.HOURLY_TTL_SECONDS // 3600
        whole = OpenMeteoCollector.HOURLY_PAST_HOURS + OpenMeteoCollector.HOURLY_DETAIL_HOURS + cache_age_hours
        end = points[0].time_utc + whole * 3600
        ordered = sorted(points, key=lambda p: p.time_utc)
        if ordered[-1].time_utc - ordered[0].time_utc >= (MAX_FORECAST_DAYS * 24 - 1) * 3600:
            origin = ordered[-1].time_utc - (MAX_FORECAST_DAYS * 24 - 1) * 3600
        else:
            origin = ordered[0].time_utc + OpenMeteoCollector.HOURLY_PAST_HOURS * 3600
        medium_start = origin + OpenMeteoCollector.HOURLY_DETAIL_HOURS * 3600
        medium_end = origin + (168 + cache_age_hours) * 3600
        return {
            **hourly,
            "hourly_all": [p for p in points if p.time_utc < end],
            "rain_hours": [(p.time_utc, p.precipitation_mm) for p in points],
            "sky_hours": [(p.time_utc, *_sky_values(p)) for p in points],
            "temp_hours": [(p.time_utc, p.temp_c) for p in points],
            "code_hours": [(p.time_utc, p.weather_code) for p in points],
            "medium_hours": [
                p
                for p in points
                if medium_start <= p.time_utc <= medium_end and (p.time_utc // 3600) % 3 == 0
            ],
        }

    async def _freezing_levels(
        self, client: httpx.AsyncClient, lat: float, lon: float, kept: Optional[CacheEntry[Any]] = None
    ) -> list[list[int]]:
        """GFS's freezing levels at the node ``lat, lon`` (``parse_freezing_levels``), asked without an altitude (ADR 0103); read by
        ``_freezing_upstream``. Our own instance first, the public API as for every part; an error raised. ``kept``: the entry held,
        which stands in while our own instance is late (``get_open_meteo``)."""
        params = self.request_params("freezing", lat, lon)
        resp = await get_open_meteo(self, client, self.BASE_URL, DEFAULT_OPEN_METEO_FORECAST_URL, params, kept=kept)
        resp.raise_for_status()
        return self.parse_freezing_levels(resp.json())["levels"]

    @staticmethod
    def parse_freezing_levels(payload: dict[str, Any]) -> dict[str, Any]:
        """The freezing levels of an Open-Meteo answer of one model (``hourly`` ``freezing_level_height``), as ``{"levels": [[start of
        the hour (UTC), level in whole metres], ...]}``: an instant variable, read at the time of its row. Rows without a time or a
        level are left out."""
        hourly = payload.get("hourly")
        offset = optional_float(payload.get("utc_offset_seconds"))
        if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
            return {"levels": []}
        _check_units(payload.get("hourly_units"), OPEN_METEO_UNITS)
        values = hourly.get(OpenMeteoCollector.FREEZING_VARIABLES)
        if not isinstance(values, list):
            return {"levels": []}
        levels: list[list[int]] = []
        for stamp, value in zip(hourly["time"], values, strict=False):  # a shorter list of levels leaves its last hours out
            epoch = _parse_local_or_utc_epoch(stamp, offset)
            level = _within(value, *FREEZING_LEVEL_BOUNDS_M)
            if epoch is not None and level is not None:
                levels.append([epoch, int(round(level))])
        return {"levels": levels}

    @staticmethod
    def parse_hourly(payload: dict[str, Any], extra_hour: bool = False) -> dict[str, Any]:
        """Normalize an Open-Meteo ``hourly`` block into ``HourlyWeatherPoint`` objects, each the hour that starts at its time.

        An instant variable is read at the time of the point. A variable of ``PRECEDING_HOUR_VARIABLES`` (the precipitation, its
        probability, the gust, the UV index, the radiation, the weather code) is read at the time one hour later: Open-Meteo gives
        there the value of the hour that starts at the point's time. The last hour of the answer has no later time, so those values
        are ``None`` on it. With ``extra_hour`` the answer was asked one hour longer than it is kept: its last time is read only
        for the hour before it and gives no point. The gust of an hour is never below its wind (``gust_over_wind``).

        Missing variables stay ``None``; rows with an unparseable timestamp or where every weather variable is ``None``
        (e.g. past a regional model's horizon) are skipped.
        """
        hourly = payload.get("hourly")
        offset = optional_float(payload.get("utc_offset_seconds"))
        if not isinstance(hourly, dict):
            return {"utc_offset_s": None if offset is None else int(offset), "hourly_all": []}

        times = hourly.get("time")
        if not isinstance(times, list):
            return {"utc_offset_s": None if offset is None else int(offset), "hourly_all": []}

        _check_units(payload.get("hourly_units"), OPEN_METEO_UNITS)
        epochs = [_parse_local_or_utc_epoch(stamp, offset) for stamp in times]
        row_at = {epoch: idx for idx, epoch in enumerate(epochs) if epoch is not None}
        last_epoch = max(row_at, default=None)

        def read(name: str, idx: int, next_idx: Optional[int]) -> Any:
            """``name`` for the hour that starts at the time of row ``idx``: that row's value for an instant variable, the
            value of the row one hour later (``next_idx``, ``None`` when the answer has none) for a variable of the hour before
            its time."""
            row = next_idx if name in PRECEDING_HOUR_VARIABLES else idx
            values = hourly.get(name)
            if row is None or not isinstance(values, list) or row >= len(values):
                return None
            return values[row]

        points: list[HourlyWeatherPoint] = []
        for idx, epoch in enumerate(epochs):
            if epoch is None or (extra_hour and epoch == last_epoch):
                continue
            nxt = row_at.get(epoch + 3600)
            freezing = _within(read("freezing_level_height", idx, nxt), *FREEZING_LEVEL_BOUNDS_M)
            mm = _amount(read("precipitation", idx, nxt), MAX_HOURLY_RAIN_MM, 2)
            wind_kmh = _amount(read("wind_speed_10m", idx, nxt), MAX_WIND_KMH)
            clouds = hourly.get("cloud_cover")
            # A dry code tells the clouds of the end of the hour, ``cloud_cover_pct`` those of its start.
            end_cloud = _percent(clouds[nxt]) if nxt is not None and isinstance(clouds, list) and nxt < len(clouds) else None
            point = HourlyWeatherPoint(
                time_utc=epoch,
                temp_c=_temperature(read("temperature_2m", idx, nxt)),
                feels_like_c=_temperature(read("apparent_temperature", idx, nxt), FELT_TEMPERATURE_BOUNDS_C),
                dew_point_c=_temperature(read("dew_point_2m", idx, nxt)),
                precipitation_mm=mm,
                precipitation_probability_pct=_percent(read("precipitation_probability", idx, nxt)),
                precipitation_probability_3h_pct=None,
                wind_kmh=wind_kmh,
                wind_gust_kmh=gust_over_wind(_amount(read("wind_gusts_10m", idx, nxt), MAX_WIND_KMH), wind_kmh),
                wind_deg=_direction(read("wind_direction_10m", idx, nxt)),
                cloud_cover_pct=_percent(read("cloud_cover", idx, nxt)),
                cloud_low_pct=_percent(read("cloud_cover_low", idx, nxt)),
                cloud_mid_pct=_percent(read("cloud_cover_mid", idx, nxt)),
                cloud_high_pct=_percent(read("cloud_cover_high", idx, nxt)),
                pressure_hpa=_pressure(read("pressure_msl", idx, nxt)),
                uv_index=_amount(read("uv_index", idx, nxt), MAX_UV_INDEX),
                shortwave_wm2=_amount(read("shortwave_radiation", idx, nxt), MAX_RADIATION_WM2, low=-10.0),
                weather_code=code_of(_wmo_code(read("weather_code", idx, nxt)), mm, end_cloud),
                is_day=_optional_bool(read("is_day", idx, nxt)),
                freezing_level_m=None if freezing is None else int(round(freezing)),
            )
            if all(
                v is None
                for v in (
                    point.temp_c,
                    point.feels_like_c,
                    point.dew_point_c,
                    point.precipitation_mm,
                    point.precipitation_probability_pct,
                    point.wind_kmh,
                    point.wind_gust_kmh,
                    point.wind_deg,
                    point.cloud_cover_pct,
                    point.cloud_low_pct,
                    point.cloud_mid_pct,
                    point.cloud_high_pct,
                    point.pressure_hpa,
                    point.uv_index,
                    point.shortwave_wm2,
                    point.weather_code,
                    point.is_day,
                )
            ):
                continue
            points.append(point)

        # The wind of each local day, from these hours (``wind_days``): worked out before the cache cuts the hours to 72, so that the
        # days up to the 14th have a direction and a gust without a variable or a request more. The day of an hour is the date of its
        # local time as the source wrote it (exact over a change of time), read where it is a date.
        local_date = {epoch: str(stamp)[:10] for stamp, epoch in zip(times, epochs, strict=True) if epoch is not None}
        wind_days = summarise_days(
            (local_date[p.time_utc], p.wind_kmh, p.wind_gust_kmh, p.wind_deg) for p in points if offset is not None
        )
        return {
            "utc_offset_s": None if offset is None else int(offset),
            # The altitude the temperatures are computed for (Open-Meteo's ``elevation``), to compare two answers of one place.
            "elevation_m": optional_float(payload.get("elevation")),
            "hourly_all": points,
            "wind_days": wind_days,
        }


class MetNorwayCollector(BaseCollector[dict[str, Any]]):
    """Fallback collector: MET Norway Locationforecast 2.0 (compact)."""

    BASE_URL = "https://api.met.no/weatherapi/locationforecast/2.0/compact"

    def __init__(
        self, http_client: Optional[httpx.AsyncClient] = None, grid_deg: Optional[float] = None
    ) -> None:
        super().__init__(
            provider_id="met_norway_fallback",
            name="MET Norway Locationforecast 2.0 (Global Fallback)",
            domain="weather",
            # Only used when the answer carries no ``Expires`` header: the cache keeps the value until the
            # ``Expires`` of each answer (terms: https://api.met.no/doc/TermsOfService). Not verified.
            ttl_seconds=300,
            is_fallback=True,
            http_client=http_client,
        )
        self.grid_deg = (
            grid_deg
            if grid_deg is not None
            else grid_step_from_env("VIGIE_GRID_FORECAST_DEG", DEFAULT_FORECAST_GRID_DEG)
        )

    async def fetch_point(
        self,
        lat: float,
        lon: float,
        allow_stale_on_error: bool = True,
        utc_offset_s: Optional[int] = None,
        elevation_m: Optional[int] = None,
    ) -> dict[str, Any]:
        """Fetch the fallback forecast near the coordinates (snapped to the forecast grid).

        ``utc_offset_s`` (the zone configuration) is only used to group the hourly series
        into local calendar days; MET Norway does not report the local offset. ``elevation_m``: MET Norway's
        ``altitude`` (whole metres, used to correct the temperature); ``None``, its own terrain model.
        """
        lat_r, lon_r = snap_to_grid(lat, lon, self.grid_deg)
        fetched = await self.fetch_ex(
            cache_key=f"metno:{coord_str(lat_r)},{coord_str(lon_r)}{elevation_key(elevation_m)}:{utc_offset_s}",
            lat=lat_r,
            lon=lon_r,
            utc_offset_s=utc_offset_s,
            elevation_m=elevation_m,
            allow_stale_on_error=allow_stale_on_error,
        )
        if not fetched.stale:
            return fetched.value
        # A ``304`` renews the entry, not the weather: the age is that of the hour the file tells first, when it is older than the last read.
        hours = fetched.value.get("hourly_all")
        told = int(clock.wall()) - hours[0].time_utc if hours else 0
        age_s = max(told, fetched.age_s or 0) if told > 0 else fetched.age_s
        return {**as_stale_bundle(fetched.value), "current_age_s": age_s, "daily_age_s": age_s}

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[dict[str, Any]]:
        """Ask MET Norway as its terms require: a conditional request, and the answer valid until ``Expires``.

        When a previous answer is cached, the request carries ``If-Modified-Since`` with exactly its
        ``Last-Modified``. ``304 Not Modified`` keeps the cached value (it is not parsed again); in both
        cases the value stays valid until the ``Expires`` of the new answer.
        """
        lat = float(kwargs["lat"])
        lon = float(kwargs["lon"])
        previous: Optional[CacheEntry[dict[str, Any]]] = kwargs.get("previous")

        headers: dict[str, str] = {}
        if previous is not None and previous.validators and previous.validators.get("Last-Modified"):
            headers["If-Modified-Since"] = previous.validators["Last-Modified"]

        params = {"lat": coord_str(lat), "lon": coord_str(lon)}
        if kwargs.get("elevation_m") is not None:
            params["altitude"] = str(int(kwargs["elevation_m"]))
        resp = await self._get(client, self.BASE_URL, params=params, headers=headers)
        lifetime = response_lifetime_s(resp)
        if resp.status_code == 304:
            if previous is None:
                raise ValueError("MET Norway answered 304 Not Modified to a request that was not conditional")
            hours = previous.value.get("hourly_all")
            _refuse_old_current(hours[0].time_utc if hours else None)  # a file that has stopped is "not modified" too
            return Collected(previous.value, fresh_for_s=lifetime, validators=previous.validators)
        resp.raise_for_status()

        last_modified = resp.headers.get("Last-Modified")
        payload = resp.json()
        series = (payload.get("properties") or {}).get("timeseries") or [{}]
        _refuse_old_current(_parse_local_or_utc_epoch(series[0].get("time"), None))  # the first time is the hour in progress
        return Collected(
            self.parse_response(payload, utc_offset_s=kwargs.get("utc_offset_s")),
            fresh_for_s=lifetime,
            validators={"Last-Modified": last_modified} if last_modified else None,
        )

    @staticmethod
    def parse_response(
        payload: dict[str, Any], days: int = MAX_FORECAST_DAYS, utc_offset_s: Optional[int] = None
    ) -> dict[str, Any]:
        """Convert the MET Norway timeseries to the unified schema. Missing variables are ``None``.

        The compact product has no apparent temperature, no gusts, no UV index and no
        15-minute precipitation, so ``feels_like_c``, ``gust_kmh``, ``uv_index`` and
        ``rain_next_60m`` are always unknown here. Daily values are computed from the
        hourly series over local calendar days (``utc_offset_s``, UTC when unknown); the
        first and the last day may be partial.
        """
        props = payload.get("properties") or {}
        timeseries = props.get("timeseries") or []
        if not timeseries:
            raise ValueError("MET Norway timeseries is empty")

        first = timeseries[0].get("data") or {}
        instant = (first.get("instant") or {}).get("details") or {}
        temp_c = _temperature(instant.get("air_temperature"))
        if temp_c is None:
            raise ValueError("MET Norway response has no current temperature")
        _check_units((props.get("meta") or {}).get("units"), MET_NORWAY_UNITS)

        next_1h = first.get("next_1_hours") or {}
        next_6h = first.get("next_6_hours") or {}
        symbol = (next_1h.get("summary") or {}).get("symbol_code") or (next_6h.get("summary") or {}).get(
            "symbol_code"
        )

        current_weather = CurrentWeather(
            temp_c=temp_c,
            feels_like_c=None,
            humidity_pct=_percent(instant.get("relative_humidity")),
            pressure_hpa=_pressure(instant.get("air_pressure_at_sea_level")),
            wind_kmh=_metno_wind_kmh(instant.get("wind_speed")),
            gust_kmh=None,
            wind_deg=_direction(instant.get("wind_from_direction")),
            rain_1h_mm=_amount((next_1h.get("details") or {}).get("precipitation_amount"), MAX_HOURLY_RAIN_MM, 2),
            weather_code=_wmo_from_metno_symbol(symbol),
            uv_index=None,
            aqi_eu=None,
        )

        offset = timedelta(seconds=utc_offset_s or 0)
        by_day: dict[str, dict[str, Any]] = {}
        clouds: list[tuple[int, Optional[float]]] = []
        hourly_points: list[HourlyWeatherPoint] = []
        first_epoch: Optional[int] = None
        for item in timeseries:
            try:
                stamp = datetime.fromisoformat(str(item.get("time") or "").replace("Z", "+00:00"))
            except ValueError:
                continue
            day_key = (stamp + offset).date().isoformat()
            data = item.get("data") or {}
            inst = (data.get("instant") or {}).get("details") or {}
            n1 = data.get("next_1_hours") or {}
            n6 = data.get("next_6_hours") or {}
            if stamp.tzinfo is not None:
                epoch = int(stamp.timestamp())
                if first_epoch is None:
                    first_epoch = epoch
                if len(clouds) < OpenMeteoCollector.HOURLY_FORECAST_HOURS:
                    cover = _within(inst.get("cloud_area_fraction"), -ROUNDING, 100.0 + ROUNDING)
                    clouds.append((epoch, None if cover is None else max(0.0, min(100.0, cover))))
                if (
                    len(hourly_points) < OpenMeteoCollector.HOURLY_DETAIL_HOURS
                    and epoch - first_epoch < OpenMeteoCollector.HOURLY_DETAIL_HOURS * 3600
                ):
                    h_sym = (n1.get("summary") or {}).get("symbol_code")
                    # MET Norway compact provides only these instant + next_1_hours fields; every other field stays None.
                    hourly_points.append(
                        HourlyWeatherPoint(
                            time_utc=epoch,
                            temp_c=_temperature(inst.get("air_temperature")),
                            precipitation_mm=_amount((n1.get("details") or {}).get("precipitation_amount"), MAX_HOURLY_RAIN_MM, 2),
                            wind_kmh=_metno_wind_kmh(inst.get("wind_speed")),
                            wind_deg=_direction(inst.get("wind_from_direction")),
                            cloud_cover_pct=_percent(inst.get("cloud_area_fraction")),
                            pressure_hpa=_pressure(inst.get("air_pressure_at_sea_level")),
                            weather_code=_wmo_from_metno_symbol(h_sym),
                            is_day=_metno_is_day(h_sym),
                        )
                    )

            entry = by_day.setdefault(
                day_key, {"temps": [], "winds": [], "rain": None, "impossible": set(), "codes": [], "day_codes": []}
            )
            t_val = _temperature(inst.get("air_temperature"))
            if t_val is None and optional_float(inst.get("air_temperature")) is not None:
                entry["impossible"].add("temps")  # the extremes of the other hours would pass for those of the day
            if t_val is not None:
                entry["temps"].append(t_val)
            w_val = _metno_wind_kmh(inst.get("wind_speed"))
            if w_val is None and optional_float(inst.get("wind_speed")) is not None:
                entry["impossible"].add("winds")
            if w_val is not None:
                entry["winds"].append(w_val)
            rain_raw, most = optional_float((n1.get("details") or {}).get("precipitation_amount")), MAX_HOURLY_RAIN_MM
            if rain_raw is None:
                rain_raw, most = optional_float((n6.get("details") or {}).get("precipitation_amount")), MAX_DAILY_RAIN_MM
            if rain_raw is not None:
                rain_val = _within(rain_raw, -ROUNDING, most)
                if rain_val is None:  # the sum of the other steps would pass for the rain of the day
                    entry["impossible"].add("rain")
                else:
                    entry["rain"] = (entry["rain"] or 0.0) + max(0.0, rain_val)
            code = _wmo_from_metno_symbol(
                (n6.get("summary") or {}).get("symbol_code") or (n1.get("summary") or {}).get("symbol_code")
            )
            if code is not None:
                entry["codes"].append(code)
            # The next hour when it is told, else the next six: a step belongs to the daytime when its middle does.
            hour_code = _wmo_from_metno_symbol((n1.get("summary") or {}).get("symbol_code"))
            middle = stamp + offset + (timedelta(hours=3) if hour_code is None else timedelta(minutes=30))
            day_code = code if hour_code is None else hour_code
            if day_code is not None and is_daytime(middle):
                entry["day_codes"].append(day_code)

        daily_forecasts: list[DailyForecast] = []
        for day_key, vals in list(by_day.items())[: max(0, days)]:
            daily_forecasts.append(
                told_dry(
                    DailyForecast(
                        date=day_key,
                        # The most severe symbol of the daytime (ADR 0127; WMO codes grow with severity), else of what is left of the day.
                        code=max(vals["day_codes"] or vals["codes"], default=None),
                        tmin=round(min(vals["temps"]), 1) if vals["temps"] and "temps" not in vals["impossible"] else None,
                        tmax=round(max(vals["temps"]), 1) if vals["temps"] and "temps" not in vals["impossible"] else None,
                        rain_mm=None if vals["rain"] is None or "rain" in vals["impossible"] else round(vals["rain"], 1),
                        rain_probability_pct=None,
                        wind_max=round(max(vals["winds"]), 1) if vals["winds"] and "winds" not in vals["impossible"] else None,
                        uv_max=None,
                    ),
                    vals["day_codes"] or vals["codes"],
                )
            )

        return {
            "provider_name": "MET Norway (fallback)",
            "attribution": credit_text(*MET_NORWAY_WEATHER),
            "utc_offset_s": None,
            "current": current_weather,
            "rain_next_60m": None,
            "rain_next_60m_start_utc": None,
            "daily_10d": daily_forecasts,
            "hourly_cloud_cover": clouds,
            "hourly_all": hourly_points,
        }


class RainViewerCollector(BaseCollector[dict[str, Any]]):
    """Collector of the RainViewer world radar metadata."""

    MAPS_URL = "https://api.rainviewer.com/public/weather-maps.json"

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="rainviewer_radar",
            name="RainViewer Global Weather Radar API",
            domain="weather",
            # 10 minutes: the radar frames are 10 minutes apart. https://www.rainviewer.com/api/weather-maps-api.html
            ttl_seconds=600,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
        resp = await self._get(client, self.MAPS_URL)
        resp.raise_for_status()
        return self.parse_maps(resp.json())

    @staticmethod
    def parse_maps(payload: dict[str, Any]) -> dict[str, Any]:
        """Extract the latest observed radar frame and the tile URL template.

        Only past frames are used: a nowcast (future) frame is a forecast, not a radar image,
        and the free API no longer provides any. Raises ``ValueError`` when the response lists
        no past frame: no timestamp or URL is invented.
        """
        host = str(payload.get("host") or "")
        radar = payload.get("radar") or {}
        past = radar.get("past") or []

        latest = past[-1] if past else None
        if not host or not isinstance(latest, dict) or not latest.get("path") or not latest.get("time"):
            raise ValueError("RainViewer response lists no past radar frame")

        return {
            "host": host,
            "radar_timestamp_utc": int(latest["time"]),
            "radar_tile_url_template": f"{host}{latest['path']}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
            "past_frames_count": len(past),
        }
