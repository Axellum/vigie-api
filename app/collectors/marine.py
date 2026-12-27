"""Marine weather and oceanography collector: Open-Meteo Marine API.

Provides, at the exact GPS position of a vessel (``lat, lon``):

- Significant wave height, direction and period.
- Primary swell height, direction and period.
- Surface ocean current speed and direction.
- The sea surface temperature, in °C: a value of the ocean model for a cell of about 8 km, not a measurement at the beach.
- Sea state classification (Douglas scale) and a navigation warning.

A variable the API does not supply stays ``None``, and so does a value the sea cannot have or one given in another unit: a
gap written -9999 is not a calm sea. An answer whose "now" is hours old is refused. The Marine API returns nothing for
inland points: ``fetch_marine`` then answers ``None`` ("no marine data"). That is an answer of the
provider, not a failure of it: it is kept ``NO_SEA_TTL_S`` for the cell and does not count towards
the circuit breaker, which is shared by every point (a home inland asking with ``marine=true`` every
ten minutes used to open it, and the coast then got no sea for a minute; seen on 2026-11-30). The sea
temperature alone is enough for an answer (a lagoon or a bay can have it and no wave).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Any, Literal, Optional

import httpx

from app import clock
from app.attribution import MARINE, MARINE_SEA_TEMPERATURE, credit_text
from app.collectors.base import OPEN_METEO_CONNECTION, BaseCollector, Collected, optional_float, parse_iso_utc
from app.collectors.grid import DEFAULT_MARINE_GRID_DEG, coord_str, grid_step_from_env, snap_to_grid
from app.collectors.open_meteo_hosts import get_open_meteo
from app.collectors.weights import open_meteo_weight
from app.models.schemas import MarineConditions

DEFAULT_OPEN_METEO_MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"


def open_meteo_marine_url(env: Optional[Mapping[str, str]] = None) -> str:
    """The Open-Meteo Marine endpoint: ``VIGIE_OPEN_METEO_MARINE_URL`` when set (e.g. a self-hosted Open-Meteo),
    else the public ``https://marine-api.open-meteo.com/v1/marine``."""
    raw = ((env if env is not None else os.environ).get("VIGIE_OPEN_METEO_MARINE_URL") or "").strip()
    return raw or DEFAULT_OPEN_METEO_MARINE_URL

# An inland cell stays inland: its empty answer is kept this long (a sea cell's values are kept ``ttl_seconds``, an hour).
NO_SEA_TTL_S = 6 * 3600

# Sea water goes from -2 °C (ice at the pole) to the Red Sea; any other number is a gap of the provider, not a temperature.
SEA_MIN_C, SEA_MAX_C = -3.0, 45.0

# The most each value can be, ours and wide: the highest significant wave a buoy measured is 19 m (North Atlantic, 2013, World
# Meteorological Organization), and the strongest tidal streams run at about 40 km/h. Past them, or under zero, a number is a gap.
MAX_WAVE_M = 30.0
MAX_PERIOD_S = 40.0
MAX_CURRENT_KMH = 40.0
# A hair under zero is a flat sea that an interpolation took below it: 0.
UNDER_ZERO = -0.1

# The unit each variable is read in. Open-Meteo states it in ``current_units`` ("undefined" beside a value it does not have).
UNITS = {
    "wave_height": "m",
    "wave_direction": "°",
    "wave_period": "s",
    "swell_wave_height": "m",
    "swell_wave_direction": "°",
    "swell_wave_period": "s",
    "ocean_current_velocity": "km/h",
    "ocean_current_direction": "°",
    "sea_surface_temperature": "°C",
}

# ``current`` is the quarter of an hour of the request. Older than this, the answer is an old one: it says nothing of the sea now.
MAX_CURRENT_AGE_S = 6 * 3600

SeaStateLabel = Literal["CALM", "SMOOTH", "SLIGHT", "MODERATE", "ROUGH", "VERY_ROUGH", "HIGH", "VERY_HIGH", "PHENOMENAL"]


class NoMarineValueError(ValueError):
    """The Marine answer holds no marine value at all: the place is inland (or beyond the models)."""


# What the cache keeps for an inland cell; ``fetch_marine`` turns it into ``None``.
NO_SEA = MarineConditions()


# The upper bound of each state, metres: the state of the sea of the World Meteorological Organization (code table 3700), which
# gives a height on a bound to the lower state (4 m is ``ROUGH``). Its first two degrees (0, and 0 to 0.1 m) are one here, ``CALM``.
SEA_STATE_UP_TO_M: tuple[tuple[float, SeaStateLabel], ...] = (
    (0.1, "CALM"),
    (0.5, "SMOOTH"),
    (1.25, "SLIGHT"),
    (2.5, "MODERATE"),
    (4.0, "ROUGH"),
    (6.0, "VERY_ROUGH"),
    (9.0, "HIGH"),
    (14.0, "VERY_HIGH"),
)


def classify_sea_state_douglas(wave_height_m: float) -> SeaStateLabel:
    """Name the state of the sea from its significant wave height (WMO code table 3700, the Douglas scale)."""
    return next((label for up_to, label in SEA_STATE_UP_TO_M if wave_height_m <= up_to), "PHENOMENAL")


def _direction(value: Any) -> Optional[int]:
    """Round a direction in degrees to ``[0, 359]``, or ``None`` when missing or not a direction."""
    number = optional_float(value)
    return None if number is None or not 0.0 <= number <= 360.0 else int(round(number)) % 360


def _sea_temperature(value: Any) -> Optional[float]:
    """The sea surface temperature to the tenth of a degree, or ``None`` when missing or not a sea temperature."""
    number = optional_float(value)
    return None if number is None or not SEA_MIN_C <= number <= SEA_MAX_C else round(number, 1)


def _rounded(value: Any, digits: int, most: float) -> Optional[float]:
    """Round a provider number, or ``None`` when missing or out of ``0..most`` (``UNDER_ZERO`` and up reads as 0)."""
    number = optional_float(value)
    return None if number is None or not UNDER_ZERO <= number <= most else round(max(0.0, number), digits)


def _in_expected_units(current: Mapping[str, Any], units: Any) -> dict[str, Any]:
    """The variables of ``current`` without those the answer gives in another unit than ``UNITS``."""
    stated = units if isinstance(units, dict) else {}
    return {name: current.get(name) for name, unit in UNITS.items() if stated.get(name, unit) == unit}


class OpenMeteoMarineCollector(BaseCollector[MarineConditions]):
    """Asynchronous Open-Meteo Marine API collector for the boat / GPS mode."""

    BASE_URL = "https://marine-api.open-meteo.com/v1/marine"

    reads_a_place = True

    def __init__(
        self, http_client: Optional[httpx.AsyncClient] = None, grid_deg: Optional[float] = None
    ) -> None:
        super().__init__(
            provider_id="open_meteo_marine",
            name="Open-Meteo Marine & Oceanography API",
            domain="marine",
            # 1 hour: the wave and current models have hourly values (some 3-hourly) and are updated every
            # 6 to 24 hours. https://open-meteo.com/en/docs/marine-weather-api
            ttl_seconds=3600,
            http_client=http_client,
            connection=OPEN_METEO_CONNECTION,
        )
        self.BASE_URL = open_meteo_marine_url()
        self.grid_deg = (
            grid_deg if grid_deg is not None else grid_step_from_env("VIGIE_GRID_MARINE_DEG", DEFAULT_MARINE_GRID_DEG)
        )

    @property
    def asks_own_instance(self) -> bool:
        return self.BASE_URL.rstrip("/") != DEFAULT_OPEN_METEO_MARINE_URL.rstrip("/")

    def call_weight(self, params: Mapping[str, str]) -> float:
        """Weight of one request under the Open-Meteo rule (9 current variables: 1.0)."""
        return open_meteo_weight(params, default_forecast_days=7)

    async def fetch_marine(self, lat: float, lon: float) -> Optional[MarineConditions]:
        """Fetch the marine conditions near ``lat, lon`` (snapped to the marine grid); ``None`` when the place has no sea."""
        lat_r, lon_r = snap_to_grid(lat, lon, self.grid_deg)
        cache_key = f"marine:{coord_str(lat_r)},{coord_str(lon_r)}"
        fetched = await self.fetch_ex(cache_key=cache_key, lat=lat_r, lon=lon_r)
        if fetched.value is NO_SEA:
            return None
        return fetched.value.model_copy(update={"stale": True, "fetched_age_s": fetched.age_s}) if fetched.stale else fetched.value

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> MarineConditions | Collected[MarineConditions]:
        lat = float(kwargs["lat"])
        lon = float(kwargs["lon"])
        params = {
            "latitude": coord_str(lat),
            "longitude": coord_str(lon),
            "current": (
                "wave_height,wave_direction,wave_period,"
                "swell_wave_height,swell_wave_direction,swell_wave_period,"
                "ocean_current_velocity,ocean_current_direction,sea_surface_temperature"
            ),
        }
        resp = await get_open_meteo(
            self, client, self.BASE_URL, DEFAULT_OPEN_METEO_MARINE_URL, params, kept=kwargs.get("previous")
        )
        resp.raise_for_status()
        try:
            return self.parse_response(resp.json())
        except NoMarineValueError:
            return Collected(NO_SEA, fresh_for_s=NO_SEA_TTL_S)  # inland: an answer, not a failure

    @staticmethod
    def parse_response(payload: dict[str, Any]) -> MarineConditions:
        """Normalize an Open-Meteo Marine response. Missing variables become ``None``.

        Raises ``NoMarineValueError`` (a ``ValueError``) when the response carries no marine value at all,
        a plain ``ValueError`` when it has none of the variables asked for, when its "now" is over ``MAX_CURRENT_AGE_S`` old or
        when none of its values can be one of the sea: such an answer says nothing of the place.
        """
        curr = payload.get("current") if isinstance(payload, dict) else None
        if not isinstance(curr, dict) or not {"wave_height", "swell_wave_height", "ocean_current_velocity", "sea_surface_temperature"} & set(curr):
            # not the answer of a place without sea, whose variables are there and null
            raise ValueError("Open-Meteo Marine response has none of the variables asked for")

        no_sea_state = all(curr.get(name) is None for name in ("wave_height", "swell_wave_height", "ocean_current_velocity"))
        if no_sea_state and _sea_temperature(curr.get("sea_surface_temperature")) is None:
            raise NoMarineValueError("Open-Meteo Marine response has no marine value")
        now_utc = parse_iso_utc(curr.get("time"))  # in UTC: the request names no time zone
        if now_utc is not None and clock.wall() - now_utc > MAX_CURRENT_AGE_S:
            raise ValueError("Open-Meteo Marine answer is old")
        curr = _in_expected_units(curr, payload.get("current_units"))
        wave_h = _rounded(curr.get("wave_height"), 2, MAX_WAVE_M)
        swell_h = _rounded(curr.get("swell_wave_height"), 2, MAX_WAVE_M)
        curr_vel = _rounded(curr.get("ocean_current_velocity"), 2, MAX_CURRENT_KMH)
        sea_temp = _sea_temperature(curr.get("sea_surface_temperature"))
        if wave_h is None and swell_h is None and curr_vel is None and sea_temp is None:
            raise ValueError("Open-Meteo Marine response has no value that can be one of the sea")

        nav_warning = bool(
            (wave_h is not None and wave_h >= 3.5)
            or (swell_h is not None and swell_h >= 3.5)
            or (curr_vel is not None and curr_vel >= 6.0)
        )
        return MarineConditions(
            wave_height_m=wave_h,
            wave_direction_deg=_direction(curr.get("wave_direction")),
            wave_period_s=_rounded(curr.get("wave_period"), 1, MAX_PERIOD_S),
            swell_wave_height_m=swell_h,
            swell_wave_direction_deg=_direction(curr.get("swell_wave_direction")),
            swell_wave_period_s=_rounded(curr.get("swell_wave_period"), 1, MAX_PERIOD_S),
            ocean_current_velocity_kmh=curr_vel,
            ocean_current_direction_deg=_direction(curr.get("ocean_current_direction")),
            sea_surface_temperature_c=sea_temp,
            sea_state_label=None if wave_h is None else classify_sea_state_douglas(wave_h),
            navigation_warning=nav_warning,
            attribution=credit_text(*MARINE, *(MARINE_SEA_TEMPERATURE if sea_temp is not None else ())),
        )
