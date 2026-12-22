"""Vigie: the official weather warnings of a place, from a Vigie API instance, and (option "Weather and card") its weather.

A personal project, shared in case it helps. It reads an instance of the Vigie API (its `/v1/vigilances` route, and
`/v1/earthquakes` for the earthquakes near the place, a layer of its own, and `/v1/experimental/prealert` only when its
experimental option is ticked) and does not issue any warning: it is not an official warning service, follow the warnings of your national authorities.
With the option "Weather and card" (on by default), it also reads the weather of the place (`/v1/point`), its tide, the normals of
the month and the wind measured nearby, gives a weather entity and four sensors (one of them in the format of Météo-France's
integration, ADR 0046), and serves all of it to the dashboard card,
which ships with it (`frontend/vigie-card.js`, loaded by the frontend without a resource to add by hand; `card.py`), with the
beaches its Sea page keeps (`favorites.py`), the places its Map page keeps (`saved_places.py`, ADR 0081) and the stations of its
Mountain page (`kept_stations.py`).
"""

from __future__ import annotations

import asyncio

from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

# The platforms of the entry, imported with the integration: Home Assistant then finds them (and the `weather` component) loaded
# when the entry forwards to them, instead of asking its import executor, a single queue that the start of Home Assistant keeps
# busy (on a real Home Assistant the entities came 20 s after the entry's first reads, with those of six other integrations).
from . import binary_sensor as _binary_sensor  # noqa: F401
from . import event as _event  # noqa: F401
from . import sensor as _sensor  # noqa: F401
from . import weather as _weather  # noqa: F401
from .api import VigieClient
from .card import async_card_back, async_register_card, async_remove_card
from .const import CONF_EXPERIMENTAL_PREALERT, CONF_WEATHER_AND_CARD, DEFAULT_WEATHER_AND_CARD, DOMAIN
from .coordinator import (
    VigieConfigEntry,
    VigieCoordinator,
    VigiePrealertCoordinator,
    VigieQuakeCoordinator,
    VigieRuntimeData,
)
from .favorites import favorites_of
from .kept import async_remove_kept
from .kept_stations import stations_of
from .map_radar import RadarTileView
from .map_tides import TideFieldGridView
from .map_weather import WindFieldImageView
from .saved_places import saved_places_of
from .stream import VigieStream
from .weather_data import VigieWeatherCoordinator
from .websocket import async_register_commands

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.EVENT, Platform.WEATHER]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Once per Home Assistant: the dashboard card, and the commands it asks its data with."""
    async_register_commands(hass)
    await async_register_card(hass)
    if getattr(hass, "http", None) is not None:
        hass.http.register_view(WindFieldImageView())  # the images of the Map page's forecast wind
        hass.http.register_view(TideFieldGridView())  # the binary grid slices of its tide layers
        hass.http.register_view(RadarTileView())  # the tiles of its rain radar
    return True


def weather_and_card(entry: VigieConfigEntry) -> bool:
    """The option "Weather and card": on unless it was unticked."""
    value = entry.options.get(CONF_WEATHER_AND_CARD, DEFAULT_WEATHER_AND_CARD)
    return value is not False


async def async_setup_entry(hass: HomeAssistant, entry: VigieConfigEntry) -> bool:
    """Read the instance once (an instance that is down makes the entry retry), then add the entities and the push."""
    client = VigieClient(async_get_clientsession(hass), entry.data[CONF_URL])
    coordinator = VigieCoordinator(hass, entry, client)
    # The earthquakes never hold the entry back: an instance that cannot give them leaves their entities unavailable.
    quakes = VigieQuakeCoordinator(hass, entry, client)
    # The experimental pre-alert only when its option is ticked; it never holds the entry back either.
    prealert = VigiePrealertCoordinator(hass, entry, client) if entry.options.get(CONF_EXPERIMENTAL_PREALERT) is True else None
    # The weather of the place and the data of the card, unless the option is unticked; it never holds the warnings back.
    weather = VigieWeatherCoordinator(hass, entry, client) if weather_and_card(entry) else None
    # The four first reads are independent: they go out together instead of one after the other. Only the warnings' read can
    # fail the setup (the entry then retries, as before); the others' `async_refresh` never raises. Every read is waited for,
    # so none is left running behind a setup that failed, but the weather's when the disk kept a recent one (see below).
    first = await asyncio.gather(
        coordinator.async_config_entry_first_refresh(),
        quakes.async_refresh(),
        *(other.async_refresh() for other in (prealert,) if other is not None),
        *((_weather_first_read(hass, entry, weather),) if weather is not None else ()),
        return_exceptions=True,
    )
    if isinstance(first[0], BaseException):
        raise first[0]
    stream = VigieStream(client, coordinator.latitude, coordinator.longitude, coordinator.async_request_refresh)
    entry.runtime_data = VigieRuntimeData(client=client, coordinator=coordinator, stream=stream, quakes=quakes, prealert=prealert, weather=weather)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Cancelled with the entry when it is unloaded.
    entry.async_create_background_task(hass, stream.run(), f"vigie push stream {entry.entry_id}")
    if weather is not None:
        entry.async_on_unload(weather.async_track_rain_now())  # the rain of now, just after each radar image
    await async_card_back(hass)
    return True


async def _weather_first_read(hass: HomeAssistant, entry: VigieConfigEntry, weather: VigieWeatherCoordinator) -> None:
    """What the disk kept first (`kept.py`): a weather of the place read less than an hour ago is the card's at once, and its
    first read goes in the background (cancelled with the entry, also when its setup fails); otherwise it is waited for."""
    if await weather.async_restore():
        entry.async_create_background_task(hass, weather.async_refresh(), f"vigie first weather read {entry.entry_id}")
    else:
        await weather.async_refresh()


async def async_unload_entry(hass: HomeAssistant, entry: VigieConfigEntry) -> bool:
    """Unload the platforms (the push stream task is cancelled with the entry)."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: VigieConfigEntry) -> None:
    """An entry removed: the beaches, the places and the stations it kept go with it. The last one: the card's dashboard resource and its copy
    too (ADR 0044)."""
    await favorites_of(hass).async_remove(entry.entry_id)
    await saved_places_of(hass).async_remove(entry.entry_id)
    await stations_of(hass).async_remove(entry.entry_id)
    await async_remove_kept(hass, entry)
    if not any(other.entry_id != entry.entry_id for other in hass.config_entries.async_entries(DOMAIN)):
        await async_remove_card(hass)
