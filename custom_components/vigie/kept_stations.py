"""The stations of the card's Mountain page, kept for each entry in Home Assistant's storage, like the beaches (``favorites.py``).

The card's editor writes them, at most ``MAX_STATIONS``. The list belongs to the entry, not to a dashboard: the tablet of the hall
and the phone show the same stations. Until the list is written once, an entry has none (``None``), and the card keeps the
``stations`` written in its own configuration.

A station is ``{"latitude", "longitude"}`` (four decimals, about 10 m), with what was typed of ``name``, ``ski_area``, ``base_m``
and ``top_m``, and ``show`` when it is shown in one place only (``SHOWN_ONLY``): what was not typed is left out, never filled in. The file is ``.storage/vigie.stations``:
``{"entries": {entry_id: [station, ...]}}``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (
    DOMAIN,
    MAX_ELEVATION_M,
    MAX_STATIONS,
    MIN_ELEVATION_M,
    SHOWN_ONLY,
    SIGNAL_STATIONS,
    STATION_TEXT_MAX,
    STATIONS_STORAGE_KEY,
    STATIONS_STORAGE_VERSION,
)

DATA_STATIONS = f"{DOMAIN}_stations_store"


def _number(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        return None
    return value


def clean_station(raw: Any) -> dict[str, Any] | None:
    """A station as it is kept, or ``None`` when it has no position (a file written by hand, an older shape)."""
    if not isinstance(raw, dict):
        return None
    latitude, longitude = _number(raw.get("latitude"), -90, 90), _number(raw.get("longitude"), -180, 180)
    if latitude is None or longitude is None:
        return None
    station: dict[str, Any] = {"latitude": round(float(latitude), 4), "longitude": round(float(longitude), 4)}
    for key in ("name", "ski_area"):
        if isinstance(text := raw.get(key), str) and text.strip():
            station[key] = text.strip()[:STATION_TEXT_MAX]
    for key in ("base_m", "top_m"):
        if (altitude := _number(raw.get(key), MIN_ELEVATION_M, MAX_ELEVATION_M)) is not None:
            station[key] = int(altitude)
    if raw.get("show") in SHOWN_ONLY:
        station["show"] = raw["show"]
    return station


def _clean(stations: list[Any]) -> list[dict[str, Any]]:
    return [station for raw in stations if (station := clean_station(raw)) is not None][:MAX_STATIONS]


class VigieStations:
    """The kept stations of every entry, read once from the storage and written at each change."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STATIONS_STORAGE_VERSION, STATIONS_STORAGE_KEY)
        self._entries: dict[str, list[dict[str, Any]]] | None = None
        self._lock = asyncio.Lock()

    async def _async_load(self) -> dict[str, list[dict[str, Any]]]:
        if self._entries is None:
            stored = await self._store.async_load()
            entries = stored.get("entries") if isinstance(stored, dict) else None
            self._entries = {
                str(entry_id): _clean(stations)
                for entry_id, stations in (entries.items() if isinstance(entries, dict) else ())
                if isinstance(stations, list)
            }
        return self._entries

    async def async_get(self, entry_id: str) -> list[dict[str, Any]] | None:
        """The kept stations of the entry; ``None`` when none were ever kept (the card's own configuration then)."""
        async with self._lock:
            stations = (await self._async_load()).get(entry_id)
        return [dict(station) for station in stations] if stations is not None else None

    async def async_set(self, entry_id: str, stations: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep these stations for the entry (already checked by the caller), write them, and tell the open cards. One given without
        ``show`` (the editor) keeps the one it had."""
        async with self._lock:
            entries = await self._async_load()
            shown = {(station["latitude"], station["longitude"]): station.get("show") for station in entries.get(entry_id) or []}
            kept = _clean([{"show": shown.get((round(raw["latitude"], 4), round(raw["longitude"], 4))), **raw} for raw in stations])
            entries[entry_id] = kept
            await self._store.async_save({"entries": entries})
        async_dispatcher_send(self._hass, SIGNAL_STATIONS, entry_id, [dict(station) for station in kept])
        return [dict(station) for station in kept]

    async def async_remove(self, entry_id: str) -> None:
        """The entry is removed: its stations go with it."""
        async with self._lock:
            entries = await self._async_load()
            if entries.pop(entry_id, None) is not None:
                await self._store.async_save({"entries": entries})


@callback
def stations_of(hass: HomeAssistant) -> VigieStations:
    """The one store of Home Assistant, made at its first use."""
    store = hass.data.get(DATA_STATIONS)
    if store is None:
        store = hass.data[DATA_STATIONS] = VigieStations(hass)
    return store
