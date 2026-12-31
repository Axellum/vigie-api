"""The commands the dashboard card asks its data with (ADR 0042 of the API).

The card never calls the instance itself: one Home Assistant reads it once for every screen open on it, and the card asks Home
Assistant over its own WebSocket. The data are those the entry has already read; only the verdicts of a spot are read on the
card's demand, and kept for 30 minutes.

- ``vigie/card/entries``: the loaded entries, for the card's editor.
- ``vigie/card/data``: what the card shows for one entry (``entry_id``; the first entry with the option when it is left out),
  with the verdicts of ``spot`` (an identifier, or ``auto`` for the nearest spot within ``AUTO_SPOT_KM``).
- ``vigie/card/spots``: the spots near the place of an entry, for the card's editor.
- ``vigie/card/beach``: a beach of the Sea page (``spot``, any spot of the instance: one near the place, or one kept with a star
  on the Map page, far from it): its forecast hour by hour, its verdicts, the water at its cell and its monitored bathing
  site, read when the card asks and kept for 30 minutes (the bathing site, a class over four years, for a day).
- ``vigie/card/mountain``: a station of the Mountain page (``lat``, ``lon``, and ``top_m`` and ``base_m`` when typed; an altitude
  left out is the one of its ski area, ``ski_area`` chosen in the editor or else found by its ``name`` or its place, and without
  an area the base is the altitude of the model's cell): the weather at its top and at its base, and its avalanche bulletin,
  read when the card asks and kept for 10 minutes, with the altitudes read and their area.
- ``vigie/card/ski_areas``: the ski areas near a station (``lat``, ``lon``), for the card's editor, and the one it takes when none
  is chosen (``auto``, from its ``name`` or its place); read once a day for each place.
- ``vigie/card/place``: the Place page (ADR 0057 of the API): the known risks of the place of the entry (Géorisques, read once a
  day) and the rivers and groundwater near it (Hub'Eau, every 15 minutes), read when the card asks. France only: elsewhere both
  parts say `outside_coverage`.
- ``vigie/card/map``: every spot of the Map page, with the verdict of each activity and the figures of its hour, kept for 30
  minutes (ADR 0048).
- ``vigie/card/places``: the places of the French coast (ports, slipways, anchorages, dive and bathing sites) for the Map
  page, read once a day; ``null`` from an instance that has none.
- ``vigie/card/tide_field``: the constants of the map of the tides (``map_tides.py``, ADR 0104), with the address of its grid;
  ``vigie/card/tide_ports``: the high and low waters of ten ports of France about six days ahead, what their gauges measure on top
  and two weeks of coefficients (``status``: ``ok``, ``off`` for an instance without the website, or ``unavailable``).
- ``vigie/card/favorites``: the beaches kept for the Sea page of an entry (``favorites.py``), ``null`` until some are kept;
  ``vigie/card/favorites/set`` keeps a new list (``spots``, at most ``MAX_KEPT_BEACHES``, ``MAX_BEACHES`` of them shown on that page: a spot added must be one of the instance, one
  already kept passes even when the instance no longer lists it), and
  ``vigie/card/favorites/subscribe`` sends the list at once, then each time it changes, so every open card follows a star.
  ``show`` says which are shown on the home page only (``home``) or on the Sea page only (``page``), ``both`` to say it no more; a
  place and a station kept have the same ``show`` of their own. Not given, what was said before stays.
- ``vigie/card/towns``: the weather of the towns the Map page shows (``at``: 1 to 40 positions ``[lat, lon]``), for the cell of the
  weather grid of each, in their order (``towns.py``: kept 15 minutes, asked at the pace the public server allows; ``retry_s``
  says when to ask again for the cells still missing). With ``now`` (the moment "now" of the card), each town also has ``now``:
  the row of its cell in the API's summary of the towns (``GET /v1/towns/weather``), and a cell it holds is not read for "now".
- ``vigie/card/towns_now``: that summary whole (``rows``, each as ``fields`` names it), so that the towns a map comes to while it moves
  have their weather at once; ``rows`` is ``null`` for a card that already holds those of the ``tag`` it gives back, and ``retry_s``
  says when to ask again. Nothing more is asked of the API than for ``vigie/card/towns``.
- ``vigie/card/town_places``: the beaches and the ski areas of France in a box of the Map page (``bbox``: west, south, east,
  north; ``kinds``: ``beach``, ``ski_area`` or both; ``limit``, ``PLACES_PER_ASK`` at most and by default), as the API's summary of
  the towns lists them (ADR 0095 of the API), read with it (``towns.py``): their identifier in ``GET /v1/beaches`` or
  ``GET /v1/ski/areas``, their name, where they stand, their kind; for a ski area, its size (its lifts and its drop: the card
  ranks the ski areas by it, as the website does) and its snow (``GET /v1/ski/snow-summary``); for a beach, the place of its
  tide in ``tides.curves``, the high and low waters of ``GET /v1/beaches/tides``. Both are read every 3 hours, and ``refresh_s``
  says when to ask again. Their weather is the one of their cell, asked as a town's (``vigie/card/towns``). ``count`` says how many the box holds (past ``limit``, that many
  spread over it); ``retry_s``, when to ask again while the summary could not be read yet.
- ``vigie/card/saved_places``: the places kept from the Map page for an entry (``saved_places.py``, ADR 0081), ``[]`` until one
  is kept; ``vigie/card/saved_places/set`` keeps a new list (``places``, at most ``MAX_SAVED_PLACES``), and
  ``vigie/card/saved_places/subscribe`` sends the list at once, then each time it changes, so every open card follows.
- ``vigie/card/stations``: the stations kept for the Mountain page of an entry (``kept_stations.py``), ``null`` until the card's
  editor wrote some; ``vigie/card/stations/set`` keeps a new list (``stations``, at most ``MAX_STATIONS``), and
  ``vigie/card/stations/subscribe`` sends the list at once, then each time it changes, so every open card follows.
- ``vigie/card/data_at``: what ``vigie/card/data`` gives, for another point than the place (``lat``, ``lon``: a kept place, or a
  point touched on the Map page): its weather, its tide, its normals and its warnings, read when the card asks and kept like
  those of the place (``async_elsewhere``); the parts read only for the place are ``null``.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .basemap import THEMES, basemap_reader
from .const import (
    CONF_WEATHER_AND_CARD,
    DEFAULT_WEATHER_AND_CARD,
    DOMAIN,
    MAX_ELEVATION_M,
    MAX_KEPT_BEACHES,
    MAX_SAVED_PLACES,
    MAX_STATIONS,
    MIN_ELEVATION_M,
    SAVED_PLACE_ICONS,
    SAVED_PLACE_NAME_MAX,
    SHOWN_ONLY,
    SIGNAL_FAVORITES,
    SIGNAL_SAVED_PLACES,
    SIGNAL_STATIONS,
    STATION_TEXT_MAX,
)
from .coordinator import VigieConfigEntry
from .favorites import favorites_of
from .kept_stations import stations_of
from .map_radar import RADAR_AREAS, TILE_URL, map_radar
from .map_tides import GRID_URL, map_tides
from .map_weather import IMAGE_URL, map_weather
from .models import VigieData, parse_response
from .saved_places import saved_places_of
from .towns import PER_REQUEST, PLACE_KINDS, PLACES_PER_ASK, towns_reader

# "auto": the nearest spot, only when it is this close to the place (a spot farther away is not "the sea of the place").
AUTO_SPOT_KM = 20.0


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register the card's commands (once per Home Assistant)."""
    websocket_api.async_register_command(hass, ws_entries)
    websocket_api.async_register_command(hass, ws_card_data)
    websocket_api.async_register_command(hass, ws_spots)
    websocket_api.async_register_command(hass, ws_beach)
    websocket_api.async_register_command(hass, ws_mountain)
    websocket_api.async_register_command(hass, ws_ski_areas)
    websocket_api.async_register_command(hass, ws_place)
    websocket_api.async_register_command(hass, ws_map)
    websocket_api.async_register_command(hass, ws_places)
    websocket_api.async_register_command(hass, ws_basemap)
    websocket_api.async_register_command(hass, ws_towns)
    websocket_api.async_register_command(hass, ws_towns_now)
    websocket_api.async_register_command(hass, ws_town_places)
    websocket_api.async_register_command(hass, ws_wind_field)
    websocket_api.async_register_command(hass, ws_tide_field)
    websocket_api.async_register_command(hass, ws_tide_ports)
    websocket_api.async_register_command(hass, ws_wind)
    websocket_api.async_register_command(hass, ws_radar)
    websocket_api.async_register_command(hass, ws_favorites)
    websocket_api.async_register_command(hass, ws_set_favorites)
    websocket_api.async_register_command(hass, ws_subscribe_favorites)
    websocket_api.async_register_command(hass, ws_saved_places)
    websocket_api.async_register_command(hass, ws_set_saved_places)
    websocket_api.async_register_command(hass, ws_subscribe_saved_places)
    websocket_api.async_register_command(hass, ws_stations)
    websocket_api.async_register_command(hass, ws_set_stations)
    websocket_api.async_register_command(hass, ws_subscribe_stations)
    websocket_api.async_register_command(hass, ws_data_at)


def _loaded(hass: HomeAssistant) -> list[VigieConfigEntry]:
    return [entry for entry in hass.config_entries.async_entries(DOMAIN) if entry.state is ConfigEntryState.LOADED]


def _with_weather(entry: VigieConfigEntry) -> bool:
    return entry.options.get(CONF_WEATHER_AND_CARD, DEFAULT_WEATHER_AND_CARD) is not False and entry.runtime_data.weather is not None


def _entry(hass: HomeAssistant, entry_id: str | None) -> VigieConfigEntry | None:
    entries = _loaded(hass)
    if entry_id:
        return next((entry for entry in entries if entry.entry_id == entry_id), None)
    return next((entry for entry in entries if _with_weather(entry)), None)


# An entry that Home Assistant will load by itself: starting, reloading, or trying again because the instance did not answer.
_WAITING = (ConfigEntryState.NOT_LOADED, ConfigEntryState.SETUP_IN_PROGRESS, ConfigEntryState.SETUP_RETRY, ConfigEntryState.UNLOAD_IN_PROGRESS)


def _send_no_entry(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Say why ``_entry`` found no entry for the card: what to do is not the same for the person who reads it. The reason goes beside
    ``not_found``, the code that a card older than the integration (a page left open during the update) knows how to wait on."""
    entry_id, installed = msg.get("entry_id"), hass.config_entries.async_entries(DOMAIN)
    entries = [entry for entry in installed if not entry_id or entry.entry_id == entry_id]
    if any(entry.state is ConfigEntryState.LOADED for entry in entries):
        connection.send_error(msg["id"], "weather_off", "The option Weather and card of this entry is unticked")
        return
    why = None
    if any(entry.state in _WAITING and entry.disabled_by is None for entry in entries):
        why = "entry_waiting"
    elif entries:
        why = "entry_off"  # disabled, or in an error that Home Assistant does not try again
    elif installed:
        why = "entry_gone"  # another place is there to choose
    connection.send_error(msg["id"], "not_found", "No loaded Vigie entry", translation_key=why, translation_domain=DOMAIN if why else None)


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/entries"})
@callback
def ws_entries(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The loaded entries: identifier, name, and whether their option "Weather and card" is ticked."""
    connection.send_result(
        msg["id"],
        [{"entry_id": entry.entry_id, "title": entry.title, "weather_and_card": _with_weather(entry)} for entry in _loaded(hass)],
    )


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/spots", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_spots(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The spots near the place of the entry, nearest first."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", "No Vigie entry with the option Weather and card")
        return
    connection.send_result(msg["id"], await entry.runtime_data.weather.async_spots())  # type: ignore[union-attr]


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/beach", vol.Optional("entry_id"): str, vol.Required("spot"): str})
@websocket_api.async_response
async def ws_beach(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A beach of the Sea page, read through the entry (its instance, its cache); ``not_found`` for a spot the instance does not have."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", "No Vigie entry with the option Weather and card")
        return
    beach = await entry.runtime_data.weather.async_beach(msg["spot"])  # type: ignore[union-attr]
    if beach is None:
        connection.send_error(msg["id"], "not_found", "No such spot on the instance of the entry")
        return
    connection.send_result(msg["id"], {"language": hass.config.language, **beach})


_ALTITUDE = vol.All(vol.Coerce(int), vol.Range(min=MIN_ELEVATION_M, max=MAX_ELEVATION_M))
_LATITUDE = vol.All(vol.Coerce(float), vol.Range(min=-90, max=90))
_LONGITUDE = vol.All(vol.Coerce(float), vol.Range(min=-180, max=180))
_WORDS = vol.Any(None, vol.All(str, vol.Length(max=STATION_TEXT_MAX)))  # a name typed in the editor, an id of a ski area


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/mountain",
        vol.Optional("entry_id"): str,
        vol.Required("lat"): _LATITUDE,
        vol.Required("lon"): _LONGITUDE,
        vol.Optional("top_m"): vol.Any(None, _ALTITUDE),
        vol.Optional("base_m"): vol.Any(None, _ALTITUDE),
        vol.Optional("ski_area"): _WORDS,
        vol.Optional("name"): _WORDS,
    }
)
@websocket_api.async_response
async def ws_mountain(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """A station of the Mountain page, read through the entry (its instance, its cache)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", "No Vigie entry with the option Weather and card")
        return
    weather = entry.runtime_data.weather
    station = await weather.async_mountain(  # type: ignore[union-attr]
        msg["lat"], msg["lon"], msg.get("base_m"), msg.get("top_m"), ski_area=msg.get("ski_area"), name=msg.get("name")
    )
    connection.send_result(msg["id"], {"language": hass.config.language, **station})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/ski_areas",
        vol.Optional("entry_id"): str,
        vol.Required("lat"): _LATITUDE,
        vol.Required("lon"): _LONGITUDE,
        vol.Optional("name"): _WORDS,
    }
)
@websocket_api.async_response
async def ws_ski_areas(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The ski areas near a station of the Mountain page, for the editor, read through the entry (its instance, its cache)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await entry.runtime_data.weather.async_station_areas(msg["lat"], msg["lon"], msg.get("name"))  # type: ignore[union-attr]
    connection.send_result(msg["id"], answer)


NO_WEATHER = "No Vigie entry with the option Weather and card"


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/place", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_place(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The Place page of an entry: the known risks of its place and the rivers and groundwater near it (its instance, its cache)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    place = await entry.runtime_data.weather.async_place()  # type: ignore[union-attr]
    connection.send_result(msg["id"], {"language": hass.config.language, **place})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/map", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_map(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Every spot of the Map page, read through the entry (its instance, its cache)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await entry.runtime_data.weather.async_map()  # type: ignore[union-attr]
    connection.send_result(msg["id"], {"language": hass.config.language, **answer})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/places", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_places(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The places of the French coast for the Map page, read through the entry; ``null`` when the instance has none."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    connection.send_result(msg["id"], await entry.runtime_data.weather.async_places())  # type: ignore[union-attr]


@websocket_api.websocket_command(
    {vol.Required("type"): "vigie/card/basemap", vol.Optional("entry_id"): str, vol.Required("theme"): vol.In(THEMES)}
)
@websocket_api.async_response
async def ws_basemap(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The style of the Map page's background with Vigie's own tiles at low zooms (``basemap.py``); ``null``: OpenFreeMap's."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    style = await basemap_reader(hass, entry.runtime_data.client).style(msg["theme"])
    connection.send_result(msg["id"], {"style": style})


def _degrees(low: float, high: float) -> Callable[[Any], float]:
    """A latitude or a longitude as the card sends it, a number: neither a boolean (an ``int`` to Python) nor a text, which
    ``vol.Coerce(float)`` took for 1.0 and 48.9."""

    def check(value: Any) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise vol.Invalid("expected a number")
        if not low <= value <= high:  # not a number either
            raise vol.Invalid(f"expected a number from {low} to {high}")
        return float(value)

    return check


_LAT = _degrees(-90, 90)
_LON = _degrees(-180, 180)
_POSITION = vol.All(vol.ExactSequence([_LAT, _LON]), vol.Coerce(tuple))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/towns",
        vol.Optional("entry_id"): str,
        vol.Required("at"): vol.All([_POSITION], vol.Length(min=1, max=PER_REQUEST)),
        vol.Optional("now", default=False): bool,
    }
)
@websocket_api.async_response
async def ws_towns(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The weather of the towns of the Map page, read through the entry's instance (one reader per instance, ``towns.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await towns_reader(hass, entry.runtime_data.client).read(msg["at"], summary=msg["now"])
    connection.send_result(msg["id"], {"language": hass.config.language, **answer})


@websocket_api.websocket_command(
    {vol.Required("type"): "vigie/card/towns_now", vol.Optional("entry_id"): str, vol.Optional("tag"): str}
)
@websocket_api.async_response
async def ws_towns_now(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The summary of the towns whole, for the moment "now" of the Map page (one reader per instance, ``towns.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    connection.send_result(msg["id"], await towns_reader(hass, entry.runtime_data.client).everywhere(msg.get("tag")))


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/wind_field", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_wind_field(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The forecast wind of the hour for the Map page: its grids, each image at an address of Home Assistant
    (``WindFieldImageView``, ``map_weather.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await map_weather(hass, entry.runtime_data.client).wind_field()
    levels = [
        {**{k: v for k, v in level.items() if k != "stamp"}, "image": IMAGE_URL.format(entry_id=entry.entry_id, level=level["id"], stamp=level["stamp"])}
        for level in answer["levels"]
    ]
    connection.send_result(msg["id"], {"language": hass.config.language, **answer, "levels": levels})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/tide_field", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_tide_field(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The open-ocean tide field metadata for the Map page, with ``grid_url`` pointing at Home Assistant
    (``TideFieldGridView``, ``map_tides.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await map_tides(hass, entry.runtime_data.client).field()
    grid_url = (
        f"{GRID_URL.format(entry_id=entry.entry_id)}?v={answer['version']}"
        if answer.get("status") == "ok" and answer.get("version")
        else None
    )
    connection.send_result(msg["id"], {"language": hass.config.language, **answer, "grid_url": grid_url})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/tide_ports", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_tide_ports(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The ports of France of the map of the tides (``map_tides.py``): asked by a card whose map has one of them in view."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    connection.send_result(msg["id"], await map_tides(hass, entry.runtime_data.client).ports())


def _whole(value: Any) -> int:
    """A whole number, not a boolean (``True`` is an ``int`` to Python)."""
    if not isinstance(value, int) or isinstance(value, bool):
        raise vol.Invalid("expected a whole number")
    return value


def _box(value: Any) -> tuple[float, float, float, float]:
    west, south, east, north = vol.ExactSequence([_LON, _LAT, _LON, _LAT])(value)
    if south >= north:
        raise vol.Invalid("the south of a box is below its north")
    return (west, south, east, north)


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/wind", vol.Optional("entry_id"): str, vol.Required("bbox"): _box})
@websocket_api.async_response
async def ws_wind(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The wind measured now in a box of the Map page (``west, south, east, north``): the stations and the buoys of the entry's
    instance, the strongest first (``map_weather.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await map_weather(hass, entry.runtime_data.client).wind(msg["bbox"])
    connection.send_result(msg["id"], {"language": hass.config.language, **answer})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/town_places",
        vol.Optional("entry_id"): str,
        vol.Required("bbox"): _box,
        vol.Optional("kinds", default=list(PLACE_KINDS)): vol.All([vol.In(PLACE_KINDS)], vol.Length(min=1)),
        vol.Optional("limit", default=PLACES_PER_ASK): vol.All(_whole, vol.Range(min=1, max=PLACES_PER_ASK)),
    }
)
@websocket_api.async_response
async def ws_town_places(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The beaches and the ski areas of France in a box of the Map page, from the summary of the towns the entry's instance gives
    (one reader per instance, ``towns.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await towns_reader(hass, entry.runtime_data.client).places(msg["bbox"], tuple(msg["kinds"]), msg["limit"])
    connection.send_result(msg["id"], {"language": hass.config.language, **answer})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/radar", vol.Optional("entry_id"): str, vol.Required("area"): vol.In(RADAR_AREAS)})
@websocket_api.async_response
async def ws_radar(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The last images of the rain radar over an area of the Map page, each tile at an address of Home Assistant (``RadarTileView``,
    ``map_radar.py``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    answer = await map_radar(hass, entry.runtime_data.client).radar(msg["area"])
    tiles = TILE_URL.replace("{entry_id}", entry.entry_id).replace("{area}", msg["area"])
    connection.send_result(msg["id"], {"language": hass.config.language, "area": msg["area"], **answer, "tiles": tiles})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/favorites", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_favorites(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The beaches kept for the Sea page of the entry; ``null`` until some are kept."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, **await favorites_of(hass).async_kept(entry.entry_id)})


_SHOW = vol.In(("both", *SHOWN_ONLY))  # where a place kept is shown


def _unique(spots: list[str]) -> list[str]:
    if len(set(spots)) != len(spots):
        raise vol.Invalid("a spot is given twice")
    return spots


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/favorites/set",
        vol.Optional("entry_id"): str,
        vol.Required("spots"): vol.All([vol.All(str, vol.Length(min=1, max=200))], vol.Length(max=MAX_KEPT_BEACHES), _unique),
        vol.Optional("show"): {str: _SHOW},
    }
)
@websocket_api.async_response
async def ws_set_favorites(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Keep these beaches for the Sea page of the entry, in this order. A spot added must be one of its instance; those
    already kept are not checked again: a spot the instance no longer lists, or a list of spots not read yet, must not keep the
    others from being kept or taken away."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    weather = entry.runtime_data.weather
    kept = await favorites_of(hass).async_get(entry.entry_id) or []
    for spot in msg["spots"]:
        if spot not in kept and await weather.async_spot(spot) is None:  # type: ignore[union-attr]
            connection.send_error(msg["id"], "not_found", f"No spot {spot} on the instance of the entry, or no list of spots yet")
            return
    store = favorites_of(hass)
    await store.async_set(entry.entry_id, msg["spots"], msg.get("show"))
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, **await store.async_kept(entry.entry_id)})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/favorites/subscribe", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_subscribe_favorites(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The beaches kept for the entry at once, then each time they change (``{"entry_id": ..., "spots": [...]}``, or ``null``
    spots)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    entry_id = entry.entry_id
    # Read before subscribing, and nothing awaited after: a star that lands meanwhile comes after this first list.
    current = await favorites_of(hass).async_kept(entry_id)

    @callback
    def forward(changed: str, spots: list[str], show: dict[str, str]) -> None:
        if changed == entry_id:
            connection.send_message(websocket_api.event_message(msg["id"], {"entry_id": entry_id, "spots": spots, "show": show}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_FAVORITES, forward)
    connection.send_result(msg["id"])
    connection.send_message(websocket_api.event_message(msg["id"], {"entry_id": entry_id, **current}))


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/saved_places", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_saved_places(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The places kept from the Map page for the entry; ``[]`` until one is kept."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, "places": await saved_places_of(hass).async_get(entry.entry_id)})


def _distinct_ids(places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len({place["id"] for place in places}) != len(places):
        raise vol.Invalid("a place is given twice")
    return places


_SAVED_PLACE = vol.Schema(
    {
        vol.Required("id"): vol.All(str, vol.Match(r"^[A-Za-z0-9_-]{1,32}$")),
        vol.Required("name"): vol.All(str, vol.Strip, vol.Length(min=1, max=SAVED_PLACE_NAME_MAX)),
        vol.Required("lat"): _LAT,
        vol.Required("lon"): _LON,
        vol.Optional("icon", default=SAVED_PLACE_ICONS[0]): vol.In(SAVED_PLACE_ICONS),
        vol.Optional("show"): _SHOW,
    }
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/saved_places/set",
        vol.Optional("entry_id"): str,
        vol.Required("places"): vol.All([_SAVED_PLACE], vol.Length(max=MAX_SAVED_PLACES), _distinct_ids),
    }
)
@websocket_api.async_response
async def ws_set_saved_places(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Keep these places for the entry, in this order (each with its name, its position and its icon)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    places = await saved_places_of(hass).async_set(entry.entry_id, msg["places"])
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, "places": places})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/saved_places/subscribe", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_subscribe_saved_places(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The places kept for the entry at once, then each time they change (``{"entry_id": ..., "places": [...]}``)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    entry_id = entry.entry_id
    # Read before subscribing, and nothing awaited after: a place kept meanwhile comes after this first list.
    current = await saved_places_of(hass).async_get(entry_id)

    @callback
    def forward(changed: str, places: list[dict[str, Any]]) -> None:
        if changed == entry_id:
            connection.send_message(websocket_api.event_message(msg["id"], {"entry_id": entry_id, "places": places}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_SAVED_PLACES, forward)
    connection.send_result(msg["id"])
    connection.send_message(websocket_api.event_message(msg["id"], {"entry_id": entry_id, "places": current}))


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/stations", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_stations(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The stations kept for the Mountain page of the entry; ``null`` until some are kept."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, "stations": await stations_of(hass).async_get(entry.entry_id)})


_STATION = vol.Schema(
    {
        vol.Required("latitude"): _LAT,
        vol.Required("longitude"): _LON,
        vol.Optional("name"): _WORDS,
        vol.Optional("ski_area"): _WORDS,
        vol.Optional("base_m"): vol.Any(None, _ALTITUDE),
        vol.Optional("top_m"): vol.Any(None, _ALTITUDE),
        vol.Optional("show"): _SHOW,
    }
)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "vigie/card/stations/set",
        vol.Optional("entry_id"): str,
        vol.Required("stations"): vol.All([_STATION], vol.Length(max=MAX_STATIONS)),
    }
)
@websocket_api.async_response
async def ws_set_stations(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Keep these stations for the Mountain page of the entry, in this order (what was not typed of one is left out)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    stations = await stations_of(hass).async_set(entry.entry_id, msg["stations"])
    connection.send_result(msg["id"], {"entry_id": entry.entry_id, "stations": stations})


@websocket_api.websocket_command({vol.Required("type"): "vigie/card/stations/subscribe", vol.Optional("entry_id"): str})
@websocket_api.async_response
async def ws_subscribe_stations(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The stations kept for the entry at once, then each time they change (``{"entry_id": ..., "stations": [...]}``, or ``null``
    stations)."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        connection.send_error(msg["id"], "not_found", NO_WEATHER)
        return
    entry_id = entry.entry_id
    # Read before subscribing, and nothing awaited after: a station kept meanwhile comes after this first list.
    current = await stations_of(hass).async_get(entry_id)

    @callback
    def forward(changed: str, stations: list[dict[str, Any]]) -> None:
        if changed == entry_id:
            connection.send_message(websocket_api.event_message(msg["id"], {"entry_id": entry_id, "stations": stations}))

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(hass, SIGNAL_STATIONS, forward)
    connection.send_result(msg["id"])
    connection.send_message(websocket_api.event_message(msg["id"], {"entry_id": entry_id, "stations": current}))


def _warnings(data: VigieData | None, read_utc: float | None, language: str) -> dict[str, Any] | None:
    """The warnings as the card draws them; ``None`` when none were read. A read that fails keeps the last answer, read at
    ``read_utc``: it is given with the age it has now, or its empty list would tell for days that nothing is in force."""
    if data is None:
        return None
    if read_utc is not None:
        data = data.aged(max(0, int(time.time() - read_utc)))
    return {
        "max_level": data.max_level,
        "server_utc": data.server_utc,
        "note": data.note,
        "warnings_read": data.warnings_read,  # false: an empty list says nothing
        "rivers_read": data.rivers_read,
        "attribution": data.attribution,
        "vigilances": [vigilance.summary(language) for vigilance in data.vigilances],
    }


@websocket_api.websocket_command(
    {vol.Required("type"): "vigie/card/data_at", vol.Optional("entry_id"): str, vol.Required("lat"): _LAT, vol.Required("lon"): _LON}
)
@websocket_api.async_response
async def ws_data_at(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the card shows for another point than the place (a kept place, a point touched on the Map page), read through the
    entry (its instance, its cache). The parts read only for the place of the entry are ``null``, never those of the place."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None or not _with_weather(entry):
        _send_no_entry(hass, connection, msg)
        return
    runtime = entry.runtime_data
    read = await runtime.weather.async_elsewhere(msg["lat"], msg["lon"], runtime.coordinator.river_radius_km)  # type: ignore[union-attr]
    if read is None:
        connection.send_error(msg["id"], "unavailable", "The weather of this point could not be read")
        return
    try:
        warnings = parse_response(read["warnings"]) if read["warnings"] is not None else None
    except ValueError:
        warnings = None
    language = hass.config.language
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "title": None,
            "at": {"lat": msg["lat"], "lon": msg["lon"]},
            "language": language,
            "read_utc": read["read_utc"],
            "point": read["point"],
            "tides": read["tides"],
            "normals": read["normals"],
            "station_wind": None,
            "forest_fire": None,
            "pollen_index": None,
            "soil_moisture": None,
            "climate_recent": None,
            "sargassum_gases": None,
            "eclipse": None,
            "warnings": _warnings(warnings, read["warnings_read_utc"], language),
            "earthquakes": None,
            "spot": None,
            "activities": None,
        },
    )


def _quakes(entry: VigieConfigEntry) -> dict[str, Any] | None:
    data = entry.runtime_data.quakes.data
    if data is None:
        return None
    return {
        "count": data.count,
        "attribution": data.attribution,
        "earthquakes": [
            {
                "title": quake.title,
                "magnitude": quake.magnitude,
                "time_utc": quake.time_utc,
                "distance_km": quake.distance_km,
                "bearing_cardinal": quake.bearing_cardinal,
                "depth_km": quake.depth_km,
                "tsunami_warning": quake.tsunami_warning,
            }
            for quake in data.quakes[:5]
        ],
    }


@websocket_api.websocket_command(
    {vol.Required("type"): "vigie/card/data", vol.Optional("entry_id"): str, vol.Optional("spot"): vol.Any(str, None)}
)
@websocket_api.async_response
async def ws_card_data(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the card shows for one entry. A part the instance did not give is ``null``, never filled in."""
    entry = _entry(hass, msg.get("entry_id"))
    if entry is None:
        _send_no_entry(hass, connection, msg)
        return
    runtime = entry.runtime_data
    weather = runtime.weather
    if weather is None:
        connection.send_error(msg["id"], "weather_off", "The option Weather and card of this entry is unticked")
        return
    language = hass.config.language
    data = weather.data

    spot_id = msg.get("spot")
    spot: dict[str, Any] | None = None
    activities = None
    if spot_id:
        spots = await weather.async_spots()
        if spot_id == "auto":
            spot = spots[0] if spots and spots[0]["distance_km"] <= AUTO_SPOT_KM else None
        else:
            spot = next((item for item in spots if item["id"] == spot_id), None)
        if spot is not None:
            activities = await weather.async_activities(spot["id"])

    # Taken with the time it was read, once nothing is waited for any more: an answer read meanwhile does not lend its age to the
    # one before.
    warnings = _warnings(runtime.coordinator.data, runtime.coordinator.read_utc, language)
    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "language": language,
            "read_utc": data.read_utc if data is not None else None,
            "point": data.point if data is not None else None,
            "tides": data.tides if data is not None else None,
            "normals": data.normals if data is not None else None,
            "station_wind": data.station_wind if data is not None else None,
            "forest_fire": data.forest_fire if data is not None else None,
            "pollen_index": data.pollen_index if data is not None else None,
            "soil_moisture": data.soil_moisture if data is not None else None,
            "climate_recent": data.climate_recent if data is not None else None,
            "sargassum_gases": data.sargassum_gases if data is not None else None,
            "eclipse": data.eclipse if data is not None else None,
            "warnings": warnings,
            "earthquakes": _quakes(entry),
            "spot": spot,
            "activities": activities,
        },
    )
