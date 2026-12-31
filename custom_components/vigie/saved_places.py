"""The places kept from the card's Map page, for each entry in Home Assistant's storage (ADR 0081 of the API).

A double click, a long press or a right click on the Map page shows the weather of that point; "Keep this place" names it and
keeps it, at most ``MAX_SAVED_PLACES``. The list belongs to the entry, like the beaches kept with a star (``favorites.py``): the
tablet of the hall and the phone show the same places, and keeping one needs neither the rights of an administrator nor a
dashboard saved again. The place of Home Assistant itself is not in the list: it stays the place of the entry.

A place is ``{"id", "name", "lat", "lon", "icon"}``: an identifier the card makes, the name typed, the position at four decimals
(about 10 m) and one of ``SAVED_PLACE_ICONS``, with ``show`` when it is shown in one place only (``SHOWN_ONLY``). The file
is ``.storage/vigie.saved_places``: ``{"entries": {entry_id: [place, ...]}}``.
"""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (
    DOMAIN,
    SAVED_PLACE_ICONS,
    SAVED_PLACE_NAME_MAX,
    SAVED_PLACES_STORAGE_KEY,
    SAVED_PLACES_STORAGE_VERSION,
    SHOWN_ONLY,
    SIGNAL_SAVED_PLACES,
)

DATA_SAVED_PLACES = f"{DOMAIN}_saved_places_store"


def clean_place(raw: Any) -> dict[str, Any] | None:
    """A place as it is kept, or ``None`` when it is not one (a file written by hand, an older shape)."""
    if not isinstance(raw, dict):
        return None
    place_id, name, lat, lon = raw.get("id"), raw.get("name"), raw.get("lat"), raw.get("lon")
    if not isinstance(place_id, str) or not place_id or not isinstance(name, str) or not name.strip():
        return None
    if not isinstance(lat, (int, float)) or isinstance(lat, bool) or not isinstance(lon, (int, float)) or isinstance(lon, bool):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    icon = raw.get("icon")
    return {
        "id": place_id,
        "name": name.strip()[:SAVED_PLACE_NAME_MAX],
        "lat": round(float(lat), 4),
        "lon": round(float(lon), 4),
        "icon": icon if icon in SAVED_PLACE_ICONS else SAVED_PLACE_ICONS[0],
        **({"show": raw["show"]} if raw.get("show") in SHOWN_ONLY else {}),
    }


class VigieSavedPlaces:
    """The kept places of every entry, read once from the storage and written at each change."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, SAVED_PLACES_STORAGE_VERSION, SAVED_PLACES_STORAGE_KEY)
        self._entries: dict[str, list[dict[str, Any]]] | None = None
        self._lock = asyncio.Lock()

    async def _async_load(self) -> dict[str, list[dict[str, Any]]]:
        if self._entries is None:
            stored = await self._store.async_load()
            entries = stored.get("entries") if isinstance(stored, dict) else None
            self._entries = {
                str(entry_id): [place for raw in places if (place := clean_place(raw)) is not None]
                for entry_id, places in (entries.items() if isinstance(entries, dict) else ())
                if isinstance(places, list)
            }
        return self._entries

    async def async_get(self, entry_id: str) -> list[dict[str, Any]]:
        """The kept places of the entry, in their order; none until one is kept."""
        async with self._lock:
            places = (await self._async_load()).get(entry_id) or []
        return [dict(place) for place in places]

    async def async_set(self, entry_id: str, places: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Keep these places for the entry (already checked by the caller), write them, and tell the open cards. One given without
        ``show`` (a card of before) keeps the one it had."""
        async with self._lock:
            entries = await self._async_load()
            shown = {place["id"]: place.get("show") for place in entries.get(entry_id) or []}
            kept = [place for raw in places if (place := clean_place({"show": shown.get(raw.get("id")), **raw})) is not None]
            entries[entry_id] = kept
            await self._store.async_save({"entries": entries})
        async_dispatcher_send(self._hass, SIGNAL_SAVED_PLACES, entry_id, [dict(place) for place in kept])
        return [dict(place) for place in kept]

    async def async_remove(self, entry_id: str) -> None:
        """The entry is removed: its places go with it."""
        async with self._lock:
            entries = await self._async_load()
            if entries.pop(entry_id, None) is not None:
                await self._store.async_save({"entries": entries})


@callback
def saved_places_of(hass: HomeAssistant) -> VigieSavedPlaces:
    """The one store of Home Assistant, made at its first use."""
    store = hass.data.get(DATA_SAVED_PLACES)
    if store is None:
        store = hass.data[DATA_SAVED_PLACES] = VigieSavedPlaces(hass)
    return store
