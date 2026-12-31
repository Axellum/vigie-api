"""Météo-France weather over France (AROME, ARPEGE), read through a vigie-meteo gateway (optional).

The gateway (``Axellum/vigie-meteo``) sits next to an Open-Meteo server that synchronises only Météo-France models, and passes
Open-Meteo's ``/v1/forecast`` through (``GET /v1/forecast?latitude=&longitude=&models=...``, answers in Open-Meteo's own format).
This collector asks it for ``models=meteofrance_seamless``: Open-Meteo's blend of the Météo-France models, AROME France HD
(1.5 km, to about +51 hours) then ARPEGE Europe (11 km, to about +4 days), variable by variable. Read on 2026-11-18, measured
in ADR 0028:

- AROME HD alone has no pressure, no weather code and no cloud cover; the blend fills them from ARPEGE (the weather code is the
  one Open-Meteo calculates from ARPEGE's fields, not a Météo-France product).
- There is **no UV index** and **no precipitation probability** in these models: the UV index comes from ``meteofrance_uv`` (PHEALTH),
  the probability stays with Open-Meteo's public API (see ``merge_france_bundle``).
- The gateway says in ``X-Cache-Status`` whether it answered from an expired cache (its Open-Meteo is down): such an answer is refused.
- A day is complete only when the models cover its 24 hours: Open-Meteo answers ``null`` for the others (4 days, today included). The
  later days (and the hourly cloud cover, which feeds the aurora estimate) come from Open-Meteo's public API.

A position costs two requests, refreshed at the pace of what they carry, like ``OpenMeteoCollector``: ``now`` (the current conditions
and four 15-minute rain amounts, every 15 minutes) and ``daily`` (every hour). The answers are read with the parsers of
``OpenMeteoCollector``: the format is the same, and so are the times of the rain amounts (the first is a quarter-hour already
over, see ``RainNowcast``); the gateway keeps an answer up to ``METEO_FORECAST_TTL_SECONDS`` (15 minutes by default) on top of
this collector's own 15 minutes.

The collector is used only for a point in the box around metropolitan France and Corsica (``in_france_box``); a neighbour inside the
box is served from the same models, which cover it. Without ``VIGIE_METEO_GATEWAY_URL``, or with ``VIGIE_METEO_GATEWAY_WEATHER`` at
``0``, or when the gateway fails, Open-Meteo's public API gives the weather, as before.
"""

from __future__ import annotations

import asyncio
import os
from collections import OrderedDict
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx

from app import clock, metrics
from app.attribution import OPEN_METEO_WEATHER, credit_text, merge_credits
from app.collectors.base import SELF_HOSTED_CONNECTION, BaseCollector
from app.collectors.budget import UsageWindow
from app.collectors.day_winds import dates_with_winds, winds_of_points
from app.collectors.day_winds import with_day_winds as set_day_winds
from app.collectors.grid import (
    DEFAULT_FORECAST_GRID_DEG,
    FINE_FORECAST_GRID_DEG,
    coord_str,
    elevation_key,
    is_grid_node,
    snap_to_grid,
)
from app.collectors.meteo_gateway import in_piaf_box
from app.collectors.meteofrance_uv import UvGrids, uv_now
from app.collectors.rain_chance import credit_of_corrected_hours
from app.collectors.weather import MAX_FORECAST_DAYS, SEAM_FADE_HOURS, OpenMeteoCollector, refuse_old_open_meteo
from app.collectors.yesterday import ASKED_PAST_HOURS, with_day_temps
from app.models.schemas import CurrentWeather, DailyForecast, HourlyWeatherPoint

TOGGLE_ENV = "VIGIE_METEO_GATEWAY_WEATHER"
FINE_CACHE_MAX_ENTRIES_ENV = "VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES"
# Bounded cache for explicit 0.01° fine-grid reads (ADR 0098): 1,024 entries hold up to 512 fine nodes at once (``now`` 15 min +
# ``daily`` 1 h, ~300 KiB per node = ~150 MiB at the cap in CPython 3.13), isolated from the 0.05° cell cache so watched-point
# reads never evict warmed town or map cells.
DEFAULT_FINE_CACHE_MAX_ENTRIES = 1024
# The 0.01° nodes the fine cache does not hold that are let in over any hour (ADR 0098, amended on 2026-12-19): by default as many
# as half the nodes the fine cache holds (256 of 512), so that a flow of new nodes never pushes out the half read most lately, and
# the gateway is asked at most 5 times an hour for each node held (four ``now``, one ``daily``) plus twice for each node let in.
# Past it, a new node is answered with the forecast of its 0.05° cell, without an error. ``0`` lets no new node in.
FINE_NEW_NODES_PER_HOUR_ENV = "VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR"
FINE_NEW_NODES_WINDOW_S = 3600
FINE_KEY_PREFIX = "mf-fine-"
MODELS = "meteofrance_seamless"
# The minimum and maximum temperature of day 3 are served from Open-Meteo's public answer (``best_match``) rather than from the
# Météo-France models: over 8 stations, 2025-12-15 to 2026-12-10, the models' mean absolute error was 2.18 °C against 1.58 on the
# minimum and 1.79 against 1.40 on the maximum, level at day 1 (ADR 0028, amendment of 2026-12-22).
DAY3_TEMPS_FROM_PUBLIC = True
# After this many hours from the hour in progress, the temperatures of the hours are Open-Meteo's (``best_match``) rather than the
# Météo-France models' (``with_later_temperatures``): AROME ends there (51 hours from its run) and only ARPEGE is left. Over 68
# stations under 500 m and one year, the models' mean absolute error was 1.74 °C against 1.28 at 48 hours and 1.90 against 1.43 at
# 72. Higher up the gain is small and frost is told a little less well: those places keep the models' hours, and so does the wind
# everywhere, whose strong hours our ``best_match`` misses more often (``docs/measurements/france-later-hours-2026-12.md``,
# ADR 0028 amended on 2026-12-25).
LATER_TEMPERATURES_FROM_PUBLIC = True
LATER_TEMPERATURES_AFTER_HOURS = 48
LATER_TEMPERATURES_BELOW_M = 500.0
# The gateway may be read at a 0.01° node and Open-Meteo at its 0.05° node (ADR 0098): farther apart in altitude than this (about
# 0.65 °C), their temperatures are not those of one place, and nothing is replaced.
LATER_TEMPERATURES_MAX_GAP_M = 100.0
TEMPERATURE_FIELDS = ("temp_c", "feels_like_c", "dew_point_c")
PROVIDER_NAME = "Météo-France (AROME, ARPEGE)"
NOW_TTL_SECONDS = 900  # the resolution of the ``current`` and ``minutely_15`` data
DAILY_TTL_SECONDS = 3600  # the models are updated every hour at best
# Without the UV index and the precipitation probability: the models have neither (the gateway answers ``null``).
CURRENT_VARIABLES = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,"
    "pressure_msl,wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
    "precipitation,weather_code"
)
# The sunshine duration (from the shortwave radiation) and the snowfall (from the snowfall water equivalent) are calculated by
# Open-Meteo from fields the gateway's server syncs: read there on 2026-11-27, for the four days the models cover.
DAILY_VARIABLES = "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max,sunshine_duration,snowfall_sum"
# Hourly variables synced in AROME HD / ARPEGE Europe behind the gateway (no uv_index or precipitation_probability).
HOURLY_VARIABLES = (
    "temperature_2m,apparent_temperature,dew_point_2m,"
    "precipitation,"
    "wind_speed_10m,wind_gusts_10m,wind_direction_10m,"
    "cloud_cover,cloud_cover_low,cloud_cover_mid,cloud_cover_high,"
    "pressure_msl,shortwave_radiation,weather_code,is_day"
)
HOURLY_FORECAST_HOURS = 72
HOURLY_PAST_HOURS = 24
# One hour more is asked than is kept: the precipitation, the gust, the radiation and the weather code of the last hour kept are
# given at the next time (``PRECEDING_HOUR_VARIABLES``, ADR 0080). The extra hour gives no point of its own.
HOURLY_ASKED_HOURS = HOURLY_FORECAST_HOURS + 1
# The hours after those kept, to the end of the third day after today: for the weather code of that day (ADR 0127) and, with the rain of
# several models (ADR 0125), kept apart (``later_hours``) for its rain. One more than a day: the days read before midnight are served up to an hour after.
LATER_HOURS = 25


def meteo_weather_enabled_from_env(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the weather of France is read from the gateway: on unless ``VIGIE_METEO_GATEWAY_WEATHER`` is ``0`` / ``false`` / ``no`` / ``off``."""
    raw = (env if env is not None else os.environ).get(TOGGLE_ENV, "1")
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def fine_cache_max_entries_from_env(
    env: Optional[Mapping[str, str]] = None,
    default: int = DEFAULT_FINE_CACHE_MAX_ENTRIES,
) -> int:
    """Maximum number of cached entries for explicit 0.01° fine-grid reads (at least 2: one ``now`` and one ``daily`` entry)."""
    raw = (env if env is not None else os.environ).get(FINE_CACHE_MAX_ENTRIES_ENV, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 2 else default


def fine_new_nodes_per_hour_from_env(fine_cache_max_entries: int, env: Optional[Mapping[str, str]] = None) -> int:
    """How many 0.01° nodes the fine cache does not hold are let in over an hour: ``VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR`` (0 or
    more), else half the nodes the fine cache holds (two entries a node, at least one node)."""
    default = max(1, fine_cache_max_entries // 4)
    raw = (env if env is not None else os.environ).get(FINE_NEW_NODES_PER_HOUR_ENV, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def in_france_box(lat: float, lon: float) -> bool:
    """Whether the point is inside the box where the weather is asked from the gateway (metropolitan France and Corsica)."""
    return in_piaf_box(lat, lon)


class MeteoFranceWeatherCollector(BaseCollector[dict[str, Any]]):
    """The current conditions, four 15-minute rain amounts and the daily forecast of a point, from the Météo-France models."""

    def __init__(
        self,
        base_url: str,
        grid_deg: float = DEFAULT_FORECAST_GRID_DEG,
        http_client: Optional[httpx.AsyncClient] = None,
        fine_cache_max_entries: Optional[int] = None,
        fine_new_nodes_per_hour: Optional[int] = None,
    ) -> None:
        super().__init__(
            provider_id="meteofrance_weather",
            name="Météo-France AROME / ARPEGE weather (vigie-meteo gateway)",
            domain="weather",
            ttl_seconds=NOW_TTL_SECONDS,
            failure_threshold=3,
            recovery_timeout_seconds=120,
            timeout_seconds=8.0,
            http_client=http_client,
            connection=SELF_HOSTED_CONNECTION,
        )
        self.base_url = base_url.rstrip("/")
        self.grid_deg = grid_deg
        self.fine_cache_max_entries = (
            fine_cache_max_entries_from_env()
            if fine_cache_max_entries is None
            else max(2, int(fine_cache_max_entries))
        )
        self.fine_new_nodes_per_hour = (
            fine_new_nodes_per_hour_from_env(self.fine_cache_max_entries)
            if fine_new_nodes_per_hour is None
            else max(0, int(fine_new_nodes_per_hour))
        )
        self.with_later_hours = False  # set by the aggregator when the rain of several models is on (ADR 0125)
        self._fine_let_in = UsageWindow(FINE_NEW_NODES_WINDOW_S)
        self._coarse_keys: OrderedDict[str, None] = OrderedDict()
        self._fine_keys: OrderedDict[str, None] = OrderedDict()
        self._fine_evicted_fresh: OrderedDict[str, float] = OrderedDict()

    @property
    def fine_cache_entries(self) -> int:
        """Current number of cached 0.01° fine-grid entries (``now`` and ``daily``) outside the 0.05° nodes."""
        return sum(1 for key in self._fine_keys if key in self._cache)

    def _get_cached_if_fresh(self, cache_key: str) -> Optional[dict[str, Any]]:
        value = super()._get_cached_if_fresh(cache_key)
        if value is not None and cache_key.startswith(FINE_KEY_PREFIX) and cache_key in self._fine_keys:
            # Promote fine entries on cache hits (true LRU) so an active watched place's 1-hour ``daily`` entry stays paired
            # with its 15-minute ``now`` entry instead of ageing to the eviction head after +15 minutes.
            self._fine_keys.move_to_end(cache_key)
        return value

    def _miss_reason(self, cache_key: str, forced: bool) -> str:
        if not cache_key.startswith(FINE_KEY_PREFIX) or forced or cache_key in self._cache:
            return super()._miss_reason(cache_key, forced)
        until = self._fine_evicted_fresh.get(cache_key)
        if until is not None and clock.monotonic() <= until:
            return "evicted_before_ttl"
        return "cold"

    def _remember_fine_eviction(self, cache_key: str, fresh_until: float, now: float) -> None:
        ring = self._fine_evicted_fresh
        while ring and next(iter(ring.values())) <= now:
            ring.popitem(last=False)
        if fresh_until <= now:
            return
        ring.pop(cache_key, None)
        ring[cache_key] = fresh_until
        cap = max(1, self.fine_cache_max_entries)
        while len(ring) > cap:
            ring.popitem(last=False)

    def _record_success(
        self,
        elapsed_ms: float,
        cache_key: str,
        data: dict[str, Any],
        ttl_seconds: Optional[float] = None,
        validators: Optional[dict[str, str]] = None,
    ) -> None:
        """Delegate state updates to ``BaseCollector._record_success`` while enforcing isolated coarse and fine LRU caps."""
        if not self._cache:
            self._coarse_keys.clear()
            self._fine_keys.clear()
        coarse_limit = self.cache_max_entries
        try:
            self.cache_max_entries = len(self._cache) + 2
            super()._record_success(elapsed_ms, cache_key, data, ttl_seconds, validators)
        finally:
            self.cache_max_entries = coarse_limit
        now_mono = clock.monotonic()
        is_fine = cache_key.startswith(FINE_KEY_PREFIX)
        if is_fine:
            self._fine_evicted_fresh.pop(cache_key, None)
        bucket = self._fine_keys if is_fine else self._coarse_keys
        limit = max(0, self.fine_cache_max_entries if is_fine else coarse_limit)
        bucket.pop(cache_key, None)
        bucket[cache_key] = None
        while bucket and next(iter(bucket)) not in self._cache:
            bucket.popitem(last=False)
        evictions = 0
        while len(bucket) > limit:
            # Not an entry read ahead of any visitor (the cells of the main towns, ``BaseCollector._hold``) while another can go.
            dropped = self._oldest_droppable(bucket, now_mono)
            del bucket[dropped]
            entry = self._cache.pop(dropped, None)
            if entry is not None:
                if is_fine:
                    self._remember_fine_eviction(dropped, entry.fresh_until, now_mono)
                else:
                    self._remember_eviction(dropped, entry.fresh_until, now_mono)
                evictions += 1
        if evictions:
            metrics.record_provider_cache_eviction(self.provider_id, evictions)

    @staticmethod
    def request_params(part: str, lat: float, lon: float, elevation_m: Optional[int] = None) -> dict[str, str]:
        """Query parameters of the ``now`` or the ``daily`` request at ``lat, lon`` (Open-Meteo's), at ``elevation_m`` metres when given."""
        params = {"latitude": coord_str(lat), "longitude": coord_str(lon), "timezone": "auto", "models": MODELS}
        if elevation_m is not None:
            params["elevation"] = str(elevation_m)
        if part == "daily":
            params["daily"] = DAILY_VARIABLES
            params["forecast_days"] = str(MAX_FORECAST_DAYS)
            params["hourly"] = HOURLY_VARIABLES
            params["forecast_hours"] = str(HOURLY_ASKED_HOURS + LATER_HOURS)
            params["past_hours"] = str(ASKED_PAST_HOURS)
        else:
            params["current"] = CURRENT_VARIABLES
            params["minutely_15"] = "precipitation"
            params["forecast_minutely_15"] = "4"
        return params

    def cache_keys_for(
        self,
        lat: float,
        lon: float,
        elevation_m: Optional[int] = None,
        grid_deg: Optional[float] = None,
    ) -> tuple[str, str]:
        step = self.grid_deg if grid_deg is None else grid_deg
        s_lat, s_lon = snap_to_grid(lat, lon, step)
        cell = f"{coord_str(s_lat)},{coord_str(s_lon)}{elevation_key(elevation_m)}"
        if (
            grid_deg is not None
            and abs(step - FINE_FORECAST_GRID_DEG) <= 1e-9
            and self.grid_deg > FINE_FORECAST_GRID_DEG + 1e-9
            and not is_grid_node(s_lat, s_lon, self.grid_deg)
        ):
            return f"{FINE_KEY_PREFIX}now:{cell}", f"{FINE_KEY_PREFIX}daily:{cell}"
        return f"mf-now:{cell}", f"mf-daily:{cell}"

    def _lets_in_fine_node(self, now_key: str, daily_key: str) -> tuple[bool, Optional[float]]:
        """Whether the gateway may be asked for the 0.01° node of these two keys (a node at an altitude asked has its own keys), and
        when the node was counted in the hour (``None``: it was not).

        A node the fine cache holds (fresh or not), or that is being read, always, uncounted: it is counted in the cap of that cache.
        A new one only while fewer than ``fine_new_nodes_per_hour`` were let in over the last hour; it is then counted, and given
        back by ``fetch_point`` when neither of its parts entered the cache (``_give_back_fine_node``). While the circuit is open no
        request is sent, so nothing is counted: an outage of the gateway does not use the hour up. The check and the count are one
        step, with no ``await`` between them: concurrent reads never let in more than the hour has room for."""
        if any(key in self._cache or key in self._inflight for key in (now_key, daily_key)):
            metrics.record_fine_forecast_node("held")
            return True, None
        if self._quiet_until(now_key) is not None:
            return True, None
        now = clock.monotonic()
        if self._fine_let_in.calls(now) >= self.fine_new_nodes_per_hour:
            metrics.record_fine_forecast_node("refused")
            return False, None
        self._fine_let_in.add(now, 1.0)
        metrics.record_fine_forecast_node("let_in")
        return True, now

    def _give_back_fine_node(self, counted_at: float, now_key: str, daily_key: str) -> None:
        """Give back the place in the hour of a new node counted at ``counted_at`` when neither of its two parts entered the fine
        cache: the gateway failed (a 503, a timeout, an answer without a temperature) for both. A node one of whose parts was read
        keeps its place: it is in the fine cache, and its next read is a held one. A read cut short (cancelled) keeps it too: its
        request may still be answered and fill the cache."""
        if any(key in self._cache for key in (now_key, daily_key)):
            return
        self._fine_let_in.give_back(counted_at, 1.0)
        metrics.record_fine_forecast_node("given_back")

    async def fetch_point(
        self,
        lat: float,
        lon: float,
        elevation_m: Optional[int] = None,
        grid_deg: Optional[float] = None,
    ) -> dict[str, Any]:
        """The weather of a point: ``utc_offset_s``, ``current``, ``rain_next_60m`` and its start, ``daily`` (the complete
        days only), its hours and the altitude they are computed for (``elevation_m``). ``grid_deg`` overrides ``self.grid_deg`` when an explicit fine node (``0.01°``, ADR 0098) is requested.
        ``grid_deg`` in the answer is the step of the node that was read: the one asked for, or ``self.grid_deg`` when a new
        ``0.01°`` node was not let in (``_lets_in_fine_node``) and its ``0.05°`` cell is given instead, without an error.

        Raises when the gateway cannot give the current conditions or the days: the caller falls back to Open-Meteo's public API."""
        step = self.grid_deg if grid_deg is None else grid_deg
        s_lat, s_lon = snap_to_grid(lat, lon, step)
        now_key, daily_key = self.cache_keys_for(lat, lon, elevation_m, grid_deg=grid_deg)
        counted_at: Optional[float] = None
        if now_key.startswith(FINE_KEY_PREFIX):
            let_in, counted_at = self._lets_in_fine_node(now_key, daily_key)
            if not let_in:
                return await self.fetch_point(lat, lon, elevation_m)
        now, daily = await asyncio.gather(
            self.fetch(now_key, lat=s_lat, lon=s_lon, part="now", elevation_m=elevation_m, allow_stale_on_error=False),
            self._fetch_daily(daily_key, s_lat, s_lon, elevation_m),
            return_exceptions=True,
        )
        if counted_at is not None and (isinstance(now, BaseException) or isinstance(daily, BaseException)):
            self._give_back_fine_node(counted_at, now_key, daily_key)
        for part in (now, daily):
            if isinstance(part, BaseException):
                raise part
        assert isinstance(now, dict) and isinstance(daily, dict)
        offset = now.get("utc_offset_s")
        return {
            "utc_offset_s": offset if offset is not None else daily.get("utc_offset_s"),
            "current": now["current"],
            "rain_next_60m": now["rain_next_60m"],
            "rain_next_60m_start_utc": now.get("rain_next_60m_start_utc"),
            "daily": daily["daily_10d"],
            "hourly_all": daily.get("hourly_all", []),
            "later_hours": daily.get("later_hours", []),
            "day_temps": daily.get("day_temps", []),
            "elevation_m": daily.get("elevation_m"),
            "grid_deg": step,
        }

    async def _fetch_daily(self, daily_key: str, s_lat: float, s_lon: float, elevation_m: Optional[int]) -> dict[str, Any]:
        return await self.fetch(
            daily_key,
            lat=s_lat,
            lon=s_lon,
            part="daily",
            elevation_m=elevation_m,
            ttl_seconds=DAILY_TTL_SECONDS,
            allow_stale_on_error=False,
        )

    async def fetch_hours(self, lat: float, lon: float) -> dict[str, Any]:
        """The hours of ``fetch_point`` alone (``utc_offset_s``, ``hourly_all``, ``later_hours``), from the same cache entry: for the wind of
        a beach (ADR 0152). Raises when the gateway cannot give them."""
        return await self._fetch_daily(self.cache_keys_for(lat, lon)[1], *snap_to_grid(lat, lon, self.grid_deg), None)

    async def hours_of_places(self, params: Mapping[str, str]) -> bytes:
        """The answer of the gateway for a list of places, for what is worked out in shadow (ADR 0116, ADR 0121) and for the wind of every
        beach (ADR 0152). Raises when it fails or answers from an expired cache."""
        response = await self._get(self._http_client(), f"{self.base_url}/v1/forecast", params=params, follow_redirects=False)
        response.raise_for_status()
        if response.headers.get("X-Cache-Status") == "stale":
            raise ValueError("the gateway answered from an expired cache")
        return response.content

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> dict[str, Any]:
        kwargs.pop("previous", None)
        part = str(kwargs.get("part", "now"))
        params = self.request_params(part, float(kwargs["lat"]), float(kwargs["lon"]), kwargs.get("elevation_m"))
        response = await self._get(client, f"{self.base_url}/v1/forecast", params=params)
        response.raise_for_status()
        if response.headers.get("X-Cache-Status") == "stale":
            # The gateway serves its cached answer, up to a day old, when its Open-Meteo is down: weather that old is not shown as
            # current, Open-Meteo's public API gives it. A gateway that sends no such header is read as before.
            raise ValueError("the gateway answered from an expired cache")
        payload = response.json()
        if not isinstance(payload, dict):
            raise ValueError("gateway answer is not an object")
        refuse_old_open_meteo(payload)
        if part == "daily":
            parsed = OpenMeteoCollector.parse_daily(payload)
            days = [day for day in parsed["daily_10d"] if day.tmax is not None and day.tmin is not None]
            if not days:
                raise ValueError("gateway answer has no complete day")
            hourly_parsed = with_day_temps(OpenMeteoCollector.parse_hourly(payload, extra_hour=True), clock.wall(), HOURLY_PAST_HOURS)
            hours, later_hours = hourly_parsed["hourly_all"], []
            if hours:
                end = hours[0].time_utc + (HOURLY_PAST_HOURS + HOURLY_FORECAST_HOURS) * 3600
                later_hours = [p for p in hours if p.time_utc >= end] if self.with_later_hours else []
                hours = [p for p in hours if p.time_utc < end]
            return {
                "utc_offset_s": parsed["utc_offset_s"],
                "daily_10d": days,
                "hourly_all": hours,
                "later_hours": later_hours,
                "day_temps": hourly_parsed["day_temps"],
                "elevation_m": hourly_parsed.get("elevation_m"),
            }
        return OpenMeteoCollector.parse_now(payload)  # ValueError without a current temperature


def merge_france_bundle(
    france: Mapping[str, Any],
    public_daily: Optional[Mapping[str, Any]],
    uv: Optional[UvGrids],
    lat: float,
    lon: float,
    now_s: float,
) -> dict[str, Any]:
    """The weather bundle of a point in France: Météo-France's models, completed field by field.

    - ``current``: the models' (see the module doc), plus the UV index calculated from Météo-France's UV maximum of the day
      (``uv_now``) when that grid answers; ``None`` otherwise.
    - ``daily``: for a day the models cover, their weather code, minimum and maximum temperature, rain total and maximum wind; the
      UV maximum from Météo-France's UV grid when it covers the day (today and tomorrow), else from ``public_daily``; the rain
      probability and every later day from ``public_daily`` (Open-Meteo's public API). The minimum and maximum temperature of
      day 3 (today + 3, local) come from ``public_daily`` too when it has them (``DAY3_TEMPS_FROM_PUBLIC``): measured against the
      stations of Météo-France, the models' are further off at that range (``docs/measurements/meteofrance-seamless-day3-2026-12.md``,
      ADR 0028 amended on 2026-12-22). Without ``public_daily`` only the days the models cover are returned, without probability.
    - ``hourly_cloud_cover``: ``public_daily``'s.
    - credits: Météo-France's, plus Open-Meteo's only when ``public_daily`` contributed.
    """
    current: CurrentWeather = france["current"]
    offset = france.get("utc_offset_s")
    local_now = datetime.fromtimestamp(now_s, tz=timezone.utc) + timedelta(seconds=offset or 0)
    uv_used = False

    if uv is not None:
        sample = uv.sample(lat, lon, local_now.date().isoformat())
        if sample is not None:
            current = current.model_copy(update={"uv_index": uv_now(sample[0], lat, lon, datetime.fromtimestamp(now_s, tz=timezone.utc))})
            uv_used = True

    public_days: dict[str, DailyForecast] = {}
    if public_daily is not None:
        public_days = {day.date: day for day in public_daily.get("daily_10d", [])}

    def with_uv(day: DailyForecast) -> DailyForecast:
        nonlocal uv_used
        sample = uv.sample(lat, lon, day.date) if uv is not None else None
        if sample is not None:
            uv_used = True
            return day.model_copy(update={"uv_max": round(sample[0], 1)})
        pub = public_days.get(day.date)
        return day.model_copy(update={"uv_max": pub.uv_max}) if pub is not None else day

    day3 = (local_now.date() + timedelta(days=3)).isoformat()
    days: dict[str, DailyForecast] = {}
    for day in france["daily"]:
        pub = public_days.get(day.date)
        update: dict[str, Any] = {"rain_probability_pct": pub.rain_probability_pct if pub else None}
        if DAY3_TEMPS_FROM_PUBLIC and pub is not None and day.date == day3:
            # only the two temperatures, each where the public API has it; the code, rain, wind, sunshine and snow stay the models'
            update.update({k: v for k, v in (("tmin", pub.tmin), ("tmax", pub.tmax)) if v is not None})
        days[day.date] = with_uv(day.model_copy(update=update))
    first_date = min(days, default="")
    for date, pub in public_days.items():
        if date >= first_date:  # a public entry older than the first day of the models is yesterday's (an expired cache)
            days.setdefault(date, pub)

    credits = [credit_text("meteofrance_weather")]
    if uv_used:
        credits.append(credit_text("meteofrance_uv"))
    if public_daily is not None:
        credits.append(credit_text(*OPEN_METEO_WEATHER))
    return {
        "provider_name": PROVIDER_NAME,
        "attribution": merge_credits(*credits),
        "utc_offset_s": offset if offset is not None else (public_daily or {}).get("utc_offset_s"),
        "current": current,
        "rain_next_60m": france["rain_next_60m"],
        "rain_next_60m_start_utc": france.get("rain_next_60m_start_utc"),
        "daily_10d": [days[date] for date in sorted(days)],
        "hourly_cloud_cover": list((public_daily or {}).get("hourly_cloud_cover", [])),
        "hourly_all": list(france.get("hourly_all") or []),
        "day_temps": list(france.get("day_temps") or []),
    }


def with_rain_hours(bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """``bundle`` with the precipitation of Open-Meteo's hourly part (``rain_hours``, up to 14 days) for the hours after the last
    hour of the Météo-France models that has one, and Open-Meteo's credit: ``rain_hourly`` of ``/v1/point`` goes on with them
    where the models stop. ``bundle`` unchanged when the hourly part gives no later hour."""
    if bundle is None or not public_hourly:
        return bundle
    own = [
        point.time_utc
        for point in bundle.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint) and point.precipitation_mm is not None
    ]
    last = max(own, default=None)
    later = [(t, mm) for t, mm in public_hourly.get("rain_hours") or [] if mm is not None and (last is None or t > last)]
    if not later:
        return bundle
    return {**bundle, "rain_hours": later, "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER))}


def with_sky_hours(bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """``bundle`` with the clouds by level and the radiation of Open-Meteo's hourly part (``sky_hours``, up to 14 days) for the
    hours after the last hour of the Météo-France models that has one of them, and Open-Meteo's credit: ``sky_hourly`` of
    ``/v1/point`` goes on with them where the models stop, as ``rain_hourly`` does. ``bundle`` unchanged when the hourly part
    gives no later hour."""
    if bundle is None or not public_hourly:
        return bundle
    own = [
        point.time_utc
        for point in bundle.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint)
        and any(v is not None for v in (point.cloud_low_pct, point.cloud_mid_pct, point.cloud_high_pct, point.shortwave_wm2))
    ]
    last = max(own, default=None)
    later = [
        row
        for row in public_hourly.get("sky_hours") or []
        if len(row) >= 5 and any(v is not None for v in row[1:5]) and (last is None or row[0] > last)
    ]
    if not later:
        return bundle
    return {**bundle, "sky_hours": later, "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER))}


def with_later_temperatures(
    bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]], elevation_m: Optional[float], now_s: float
) -> Optional[dict[str, Any]]:
    """``bundle`` with the temperature, the felt temperature and the dew point of its hours taken from Open-Meteo's hourly part
    (``public_hourly``) from ``LATER_TEMPERATURES_AFTER_HOURS`` after the hour in progress on, and Open-Meteo's credit.

    Both forecasts have the hours after that seam, so the step between them is spread over ``SEAM_FADE_HOURS`` hours by moving from
    one to the other: ``k`` hours after the seam a value is ``k / 6`` of the way to Open-Meteo's, which is alone from the sixth hour
    on; an hour of the passage the models have no value for stays unknown. The seam is kept in ``temp_seams_utc``, for ``seams_utc`` of
    ``temp_hourly``. The minimum and maximum temperature of every day with an hour past the seam (the day after tomorrow, day 3) are
    read again on its 24 hours, so that a day and its hours agree: the hours after the models' last one are Open-Meteo's
    (``temp_hours``), as in ``temp_hourly``. A day that has not 24 of them keeps what it had.

    Everything else of the hours (wind, gust, rain, clouds, code) stays the models'. ``bundle`` unchanged when the place is at
    ``LATER_TEMPERATURES_BELOW_M`` or higher in either answer, when their altitudes are unknown or more than
    ``LATER_TEMPERATURES_MAX_GAP_M`` apart, or when Open-Meteo's part lacks one of the hours: never a series with holes of one
    model filled by the other. ``elevation_m``: the altitude of the models' answer."""
    if not LATER_TEMPERATURES_FROM_PUBLIC or bundle is None or not public_hourly:
        return bundle
    public_elevation = public_hourly.get("elevation_m")
    if elevation_m is None or public_elevation is None:
        return bundle
    if max(elevation_m, public_elevation) >= LATER_TEMPERATURES_BELOW_M or abs(elevation_m - public_elevation) > LATER_TEMPERATURES_MAX_GAP_M:
        return bundle
    seam = int(now_s) // 3600 * 3600 + LATER_TEMPERATURES_AFTER_HOURS * 3600
    given = {
        point.time_utc: point
        for point in public_hourly.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint) and all(getattr(point, name) is not None for name in TEMPERATURE_FIELDS)
    }
    points = [point for point in bundle.get("hourly_all") or [] if isinstance(point, HourlyWeatherPoint)]
    later = [point.time_utc for point in points if point.time_utc > seam]
    if not later or any(t not in given for t in later):
        return bundle

    def moved(point: HourlyWeatherPoint) -> HourlyWeatherPoint:
        if point.time_utc <= seam:
            return point
        share = min(1.0, (point.time_utc - seam) / (SEAM_FADE_HOURS * 3600))
        update: dict[str, Optional[float]] = {}
        for name in TEMPERATURE_FIELDS:
            own, other = getattr(point, name), getattr(given[point.time_utc], name)
            if share < 1.0:
                update[name] = None if own is None else round(own + (other - own) * share, 1)
            else:
                update[name] = other
        return point.model_copy(update=update)

    hours = [moved(point) for point in points]
    if hours == points:  # the same forecast on both sides (``best_match`` can be the models' blend, and of the same run)
        return bundle
    temps = {point.time_utc: point.temp_c for point in hours}
    last = max(temps)
    if last >= seam + SEAM_FADE_HOURS * 3600:
        temps.update({t: temp for t, temp in public_hourly.get("temp_hours") or [] if t > last})
    offset = bundle.get("utc_offset_s")
    by_date: dict[str, list[float]] = {}
    past_seam: set[str] = set()
    for t, temp in temps.items():
        if offset is None or temp is None:
            continue
        date = datetime.fromtimestamp(t + offset, tz=timezone.utc).date().isoformat()
        by_date.setdefault(date, []).append(temp)
        if seam < t <= last:
            past_seam.add(date)
    days = [
        day.model_copy(update={"tmin": min(by_date[day.date]), "tmax": max(by_date[day.date])})
        if day.date in past_seam and len(by_date[day.date]) == 24
        else day
        for day in bundle.get("daily_10d") or []
    ]
    return {
        **bundle,
        "hourly_all": hours,
        "daily_10d": days,
        "temp_seams_utc": [seam],
        "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER)),
    }


def with_temp_hours(bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """``bundle`` with the temperatures of Open-Meteo's hourly part (``temp_hours``, up to 14 days) for the hours after the
    last hour of the Météo-France models that has one, and Open-Meteo's credit: ``temp_hourly`` of ``/v1/point`` goes on with
    them where the models stop, as ``rain_hourly`` does. That last hour is kept too: ``temp_hourly_of`` fades the step between
    the two from the difference there. ``bundle`` unchanged when the hourly part gives no later hour."""
    if bundle is None or not public_hourly:
        return bundle
    own = [
        point.time_utc
        for point in bundle.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint) and point.temp_c is not None
    ]
    last = max(own, default=None)
    later = [(t, c) for t, c in public_hourly.get("temp_hours") or [] if c is not None and (last is None or t >= last)]
    if not any(last is None or t > last for t, _ in later):
        return bundle
    return {**bundle, "temp_hours": later, "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER))}


def with_code_hours(bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """``bundle`` with the weather codes of Open-Meteo's hourly part (``code_hours``, up to 14 days) for the hours after the
    last hour of the Météo-France models that has one, and Open-Meteo's credit: ``code_hourly`` of ``/v1/point`` goes on with
    them where the models stop, as ``temp_hourly`` does. ``bundle`` unchanged when the hourly part gives no later hour."""
    if bundle is None or not public_hourly:
        return bundle
    own = [
        point.time_utc
        for point in bundle.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint) and point.weather_code is not None
    ]
    last = max(own, default=None)
    later = [(t, c) for t, c in public_hourly.get("code_hours") or [] if c is not None and (last is None or t > last)]
    if not later:
        return bundle
    return {**bundle, "code_hours": later, "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER))}


def with_day_winds(bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """``bundle`` with ``wind_deg`` and ``gust_max`` set on its days (``app/collectors/day_winds.py``): worked out from the hours of
    the Météo-France models for a day they cover (at least 18 of its 24 hours), else from the summary of Open-Meteo's hourly part
    (``wind_days``, up to 14 days), whose credit is then added. A day neither covers keeps them unknown. ``bundle`` unchanged when
    nothing is added."""
    if bundle is None:
        return bundle
    days = list(bundle.get("daily_10d") or [])
    own = winds_of_points(bundle.get("hourly_all") or [], bundle.get("utc_offset_s"))
    public = list((public_hourly or {}).get("wind_days") or [])
    updated = set_day_winds(days, own, public)
    if all(new is old for new, old in zip(updated, days, strict=True)):
        return bundle
    out = {**bundle, "daily_10d": updated}
    from_public = {day.date for day in updated if day.wind_deg is not None or day.gust_max is not None} & dates_with_winds(public)
    if from_public - dates_with_winds(own):
        out["attribution"] = merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER))
    return out


def with_freezing_level(bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    """``bundle`` with the freezing level (iso 0) of Open-Meteo's hourly part (``public_hourly``) set on its hours of the same start.

    The Météo-France models give no freezing level: Open-Meteo's completes their hours, and its credit is added. It is GFS 0.25
    degree's, the same at every altitude asked at the place (``OpenMeteoCollector.fetch_freezing_levels``, ADR 0103).
    ``bundle`` unchanged when the hourly part is missing or has no freezing level."""
    if bundle is None or not public_hourly or not bundle.get("hourly_all"):
        return bundle
    levels = {
        point.time_utc: point.freezing_level_m
        for point in public_hourly.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint) and point.freezing_level_m is not None
    }
    hours = [
        point.model_copy(update={"freezing_level_m": levels[point.time_utc]})
        if point.freezing_level_m is None and point.time_utc in levels
        else point
        for point in bundle["hourly_all"]
    ]
    if all(new is old for new, old in zip(hours, bundle["hourly_all"], strict=True)):
        return bundle
    return {
        **bundle,
        "hourly_all": hours,
        "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER)),
    }


def with_uv_and_rain_probability(
    bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]
) -> Optional[dict[str, Any]]:
    """``bundle`` with the UV index and the rain probability of Open-Meteo's hourly part (``public_hourly``) set on its hours of the
    same start that have none, and Open-Meteo's credit when one is set.

    The Météo-France models (AROME, ARPEGE, AROME-OM) give neither, so every hour of ``hourly`` had them unknown. Open-Meteo's hours are
    read where they exist: an hour it does not have, or has no value for, stays unknown, and a value the models gave is kept. No hour is
    added. The probability comes with the share it was corrected from (``precipitation_probability_3h_pct``) and its credit where it was
    (ADR 0120). ``bundle`` unchanged when the hourly part is missing or completes nothing."""
    if bundle is None or not public_hourly or not bundle.get("hourly_all"):
        return bundle
    given = {
        point.time_utc: point
        for point in public_hourly.get("hourly_all") or []
        if isinstance(point, HourlyWeatherPoint)
        and (point.uv_index is not None or point.precipitation_probability_pct is not None)
    }
    hours: list[Any] = []
    for point in bundle["hourly_all"]:
        update: dict[str, Any] = {}
        other = given.get(point.time_utc) if isinstance(point, HourlyWeatherPoint) else None
        if other is not None:
            if point.uv_index is None and other.uv_index is not None:
                update["uv_index"] = other.uv_index
            if point.precipitation_probability_pct is None and other.precipitation_probability_pct is not None:
                update["precipitation_probability_pct"] = other.precipitation_probability_pct
                update["precipitation_probability_3h_pct"] = other.precipitation_probability_3h_pct
        hours.append(point.model_copy(update=update) if update else point)
    if all(new is old for new, old in zip(hours, bundle["hourly_all"], strict=True)):
        return bundle
    return {
        **bundle,
        "hourly_all": hours,
        "attribution": merge_credits(
            bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER), credit_of_corrected_hours(hours)
        ),
    }


def with_past_pressure(
    bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]], before_utc: int
) -> Optional[dict[str, Any]]:
    """``bundle`` with the mean sea-level pressure of Open-Meteo's hourly part (``public_hourly``) for the hours before the first hour
    of the models and before ``before_utc`` (the start of the current hour), and Open-Meteo's credit: ``pressure_history`` of
    ``/v1/point`` is read from them.

    For AROME-OM, whose series starts with the current hour. Each hour added has its pressure alone: that is all ``pressure_history``
    reads of a past hour, and no other series is given hours from another provider by it. ``bundle`` unchanged when the models have no
    hour, or the hourly part has no earlier hour with a pressure."""
    if bundle is None or not public_hourly:
        return bundle
    own = [point.time_utc for point in bundle.get("hourly_all") or [] if isinstance(point, HourlyWeatherPoint)]
    if not own:
        return bundle
    stop = min(min(own), before_utc)
    earlier = [
        HourlyWeatherPoint(time_utc=point.time_utc, pressure_hpa=point.pressure_hpa)
        for point in sorted(
            (p for p in public_hourly.get("hourly_all") or [] if isinstance(p, HourlyWeatherPoint)), key=lambda p: p.time_utc
        )
        if point.pressure_hpa is not None and point.time_utc < stop
    ]
    if not earlier:
        return bundle
    return {
        **bundle,
        "hourly_all": [*earlier, *bundle["hourly_all"]],
        "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER)),
    }


def with_medium_hours(
    bundle: Optional[dict[str, Any]], public_hourly: Optional[Mapping[str, Any]]
) -> Optional[dict[str, Any]]:
    """``bundle`` with 3-hour medium-range points beyond +72 h up to +168 h (J+7): any ARPEGE hours of the
    Météo-France models beyond +72 h at 3-hour intervals first, then Open-Meteo's ``medium_hours`` after the last
    model hour (merging Open-Meteo's credit only when Open-Meteo adds hours)."""
    if bundle is None:
        return None
    own_points = sorted(
        (point for point in bundle.get("hourly_all") or [] if isinstance(point, HourlyWeatherPoint)),
        key=lambda point: point.time_utc,
    )
    existing_medium = [
        point
        for point in bundle.get("medium_hours") or []
        if isinstance(point, HourlyWeatherPoint) and (point.time_utc // 3600) % 3 == 0
    ]
    arpege_medium = list(existing_medium)
    if own_points and (own_points[-1].time_utc - own_points[0].time_utc) >= (
        HOURLY_PAST_HOURS + HOURLY_FORECAST_HOURS
    ) * 3600:
        arpege_start = own_points[0].time_utc + (HOURLY_PAST_HOURS + HOURLY_FORECAST_HOURS) * 3600
        seen = {point.time_utc for point in arpege_medium}
        for point in own_points:
            if (
                point.time_utc >= arpege_start
                and (point.time_utc // 3600) % 3 == 0
                and point.time_utc not in seen
            ):
                arpege_medium.append(point)
                seen.add(point.time_utc)
    horizon_end: Optional[int] = None
    if own_points:
        # Derive the +168 h (+ 6 h cache TTL) ceiling without assuming len(own_points) >= 96:
        # leading past hours may be missing or the model horizon may be shorter than 72 h (e.g. AROME 51 h).
        horizon_base = max(
            own_points[0].time_utc + HOURLY_PAST_HOURS * 3600,
            own_points[-1].time_utc - HOURLY_FORECAST_HOURS * 3600,
        )
        horizon_end = horizon_base + 168 * 3600 + OpenMeteoCollector.HOURLY_TTL_SECONDS
    last = max(
        [point.time_utc for point in own_points] + [point.time_utc for point in arpege_medium],
        default=None,
    )
    later: list[HourlyWeatherPoint] = []
    if public_hourly:
        later = [
            point
            for point in public_hourly.get("medium_hours") or []
            if isinstance(point, HourlyWeatherPoint)
            and (point.time_utc // 3600) % 3 == 0
            and (last is None or point.time_utc > last)
            and (horizon_end is None or point.time_utc <= horizon_end)
        ]
    if not later:
        if not arpege_medium or arpege_medium == existing_medium:
            return bundle
        return {**bundle, "medium_hours": sorted(arpege_medium, key=lambda point: point.time_utc)}
    combined = sorted(arpege_medium + later, key=lambda point: point.time_utc)
    return {
        **bundle,
        "medium_hours": combined,
        "attribution": merge_credits(bundle.get("attribution"), credit_text(*OPEN_METEO_WEATHER)),
    }

