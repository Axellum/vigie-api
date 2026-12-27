"""The coordinators: read the instance and tell what changed since the read before.

The warnings (`/v1/vigilances`) and the earthquakes (`/v1/earthquakes`) are two coordinators of one entry: a layer each, read
and failing on their own (an instance too old for the earthquakes leaves the warnings untouched). The experimental pre-alert
(`/v1/experimental/prealert`) is a third, only when its option is ticked.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_LATITUDE, CONF_LONGITUDE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CutRetry, VigieClient, VigieError, update_wait_s
from .const import (
    CONF_QUAKE_MIN_MAGNITUDE,
    CONF_QUAKE_RADIUS_KM,
    CONF_RIVER_RADIUS_KM,
    CONF_SCAN_INTERVAL_MIN,
    DEFAULT_QUAKE_MIN_MAGNITUDE,
    DEFAULT_QUAKE_RADIUS_KM,
    DEFAULT_RIVER_RADIUS_KM,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
    MAX_QUAKE_MIN_MAGNITUDE,
    MAX_QUAKE_RADIUS_KM,
    MAX_RIVER_RADIUS_KM,
    MAX_SCAN_INTERVAL_MIN,
    MIN_QUAKE_MIN_MAGNITUDE,
    MIN_QUAKE_RADIUS_KM,
    MIN_RIVER_RADIUS_KM,
    MIN_SCAN_INTERVAL_MIN,
    PREALERT_INTERVAL,
    QUAKE_WINDOW_HOURS,
)
from .models import ChangeTracker, VigieData, parse_response
from .prealert import PrealertData, parse_prealert
from .quakes import QuakeData, QuakeTracker, parse_earthquakes
from .stream import VigieStream
from .weather_data import VigieWeatherCoordinator

_LOGGER = logging.getLogger(__name__)

type VigieConfigEntry = ConfigEntry[VigieRuntimeData]


def _bounded(value: object, default: float, low: float, high: float) -> float:
    """A number from the options, held between ``low`` and ``high`` (``default`` when it is not one)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return min(max(float(value), low), high)


def _update_interval(entry: VigieConfigEntry) -> timedelta:
    minutes = _bounded(entry.options.get(CONF_SCAN_INTERVAL_MIN), DEFAULT_SCAN_INTERVAL_MIN, MIN_SCAN_INTERVAL_MIN, MAX_SCAN_INTERVAL_MIN)
    return timedelta(minutes=minutes)


class VigieCoordinator(DataUpdateCoordinator[VigieData]):
    """Polls ``/v1/vigilances`` for the place of the entry."""

    config_entry: VigieConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VigieConfigEntry, client: VigieClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=_update_interval(entry),
        )
        self.client = client
        self._cut = CutRetry()
        self.latitude: float = entry.data[CONF_LATITUDE]
        self.longitude: float = entry.data[CONF_LONGITUDE]
        self.river_radius_km = _bounded(
            entry.options.get(CONF_RIVER_RADIUS_KM), DEFAULT_RIVER_RADIUS_KM, MIN_RIVER_RADIUS_KM, MAX_RIVER_RADIUS_KM
        )
        self._tracker = ChangeTracker()
        self._sequence = 0
        self.read_utc: float | None = None  # when `data` was read, by Home Assistant's clock: a read that fails keeps the last one

    async def _async_update_data(self) -> VigieData:
        try:
            payload = await self.client.vigilances(self.latitude, self.longitude, self.river_radius_km)
        except VigieError as err:
            # At the setup of the entry, Home Assistant's own retry is quicker (5 s, then twice as long each time).
            wait = self._cut.wait_s(err, self.update_interval) if self.data is not None else update_wait_s(err)
            raise UpdateFailed(str(err), retry_after=wait) from err
        self._cut.answered()
        try:
            data = parse_response(payload)
        except ValueError as err:
            raise UpdateFailed(f"Unreadable answer: {err}") from err
        if data.skipped:
            _LOGGER.warning("%d warning(s) of the answer could not be read and were left out", data.skipped)
        self._sequence += 1
        self.read_utc = time.time()
        return replace(data, changes=self._tracker.update(data), sequence=self._sequence)


class VigieQuakeCoordinator(DataUpdateCoordinator[QuakeData]):
    """Polls ``/v1/earthquakes`` around the place of the entry, at the same interval as the warnings."""

    config_entry: VigieConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VigieConfigEntry, client: VigieClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title} earthquakes",
            update_interval=_update_interval(entry),
        )
        self.client = client
        self._cut = CutRetry()
        self.latitude: float = entry.data[CONF_LATITUDE]
        self.longitude: float = entry.data[CONF_LONGITUDE]
        self.radius_km = _bounded(entry.options.get(CONF_QUAKE_RADIUS_KM), DEFAULT_QUAKE_RADIUS_KM, MIN_QUAKE_RADIUS_KM, MAX_QUAKE_RADIUS_KM)
        self.min_magnitude = _bounded(
            entry.options.get(CONF_QUAKE_MIN_MAGNITUDE), DEFAULT_QUAKE_MIN_MAGNITUDE, MIN_QUAKE_MIN_MAGNITUDE, MAX_QUAKE_MIN_MAGNITUDE
        )
        self.hours = float(QUAKE_WINDOW_HOURS)
        self._tracker = QuakeTracker(window_s=QUAKE_WINDOW_HOURS * 3600)
        self._sequence = 0

    async def _async_update_data(self) -> QuakeData:
        try:
            payload = await self.client.earthquakes(self.latitude, self.longitude, self.radius_km, self.min_magnitude, self.hours)
        except VigieError as err:
            raise UpdateFailed(str(err), retry_after=self._cut.wait_s(err, self.update_interval)) from err
        self._cut.answered()
        try:
            data = parse_earthquakes(payload, self.min_magnitude)
        except ValueError as err:
            raise UpdateFailed(f"Unreadable answer: {err}") from err
        self._sequence += 1
        return replace(data, new=self._tracker.update(data), sequence=self._sequence)


class VigiePrealertCoordinator(DataUpdateCoordinator[PrealertData]):
    """Polls ``/v1/experimental/prealert`` for the place of the entry (experimental, unofficial; only when the option is ticked)."""

    config_entry: VigieConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VigieConfigEntry, client: VigieClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title} experimental pre-alert",
            update_interval=PREALERT_INTERVAL,
        )
        self.client = client
        self._cut = CutRetry()
        self.latitude: float = entry.data[CONF_LATITUDE]
        self.longitude: float = entry.data[CONF_LONGITUDE]

    async def _async_update_data(self) -> PrealertData:
        try:
            payload = await self.client.prealert(self.latitude, self.longitude)
        except VigieError as err:
            raise UpdateFailed(str(err), retry_after=self._cut.wait_s(err, self.update_interval)) from err
        self._cut.answered()
        try:
            return parse_prealert(payload)
        except ValueError as err:
            raise UpdateFailed(f"Unreadable answer: {err}") from err


@dataclass
class VigieRuntimeData:
    """What a loaded entry holds."""

    client: VigieClient
    coordinator: VigieCoordinator
    stream: VigieStream
    quakes: VigieQuakeCoordinator
    prealert: VigiePrealertCoordinator | None = None
    weather: VigieWeatherCoordinator | None = None  # only when the option "Weather and card" is ticked
