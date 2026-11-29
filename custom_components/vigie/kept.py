"""What the card shows, kept on disk, so that it answers at once after a restart of Home Assistant (speed audit of 2026-11-29).

The last weather of the place and every part read far less often than it (the tide, the normals, the spots, their verdicts, the
map's overviews, the places of the coast) are written to Home Assistant's storage with the time each was read, a minute at most
after a read (``Store.async_delay_save``: one write for the reads of that minute, and the last one when Home Assistant stops).
At the start they are read back before the instance is asked anything:

- a part within its period is used as it is, as if it had just been read;
- a part past its period but within its ``keep`` is served at once and read again in the background (the next answer has the
  new one);
- a part older than its ``keep`` is not used: it is read as before, and the answer waits for it.

Nothing is made up nor changed: a part is the instance's answer as it was read, with the time it was read (``read_utc`` for the
weather). ``keep`` is a setting of ours, not a fact of a source.

A file is written only when what it holds was read again, so each part has its own (the weather of every 10 minutes used to
write every part again, about 140 MB a day on a real Home Assistant): ``.storage/vigie.cache.<entry_id>`` (the weather of the
place and the small parts read with it: the tide, the normals, the forest fire danger), ``.storage/vigie.<part>.<entry_id>`` for
each part of ``CARD_PARTS`` (the spots, the verdicts of the spots, the map's two overviews), ``.storage/vigie.places.<entry_id>``
(the places of the coast, read once a day), and ``.storage/vigie.towns.<digest of the instance's address>`` (the weather of the
Map page's towns, shared by the entries of an instance). What a file holds is written without indentation (``Kept.save``), half
the size. An entry removed takes its files with it.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers.json import json_bytes, json_fragment
from homeassistant.helpers.storage import Store

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

KEPT_STORAGE_VERSION = 1
SAVE_DELAY_S = 60  # one write for the reads of a minute (the weather is read every 10 minutes, its parts more rarely)
# The parts of the card with a file of their own: each is read at its own rhythm (``const.py``), most only when a screen asks.
CARD_PARTS = ("spots", "activities", "overview", "surf_overview")


def cache_key(entry_id: str) -> str:
    return f"{DOMAIN}.cache.{entry_id}"


def places_key(entry_id: str) -> str:
    return f"{DOMAIN}.places.{entry_id}"


def part_key(entry_id: str, part: str) -> str:
    return f"{DOMAIN}.{part}.{entry_id}"


def towns_key(base_url: str) -> str:
    return f"{DOMAIN}.towns.{hashlib.sha256(base_url.encode()).hexdigest()[:12]}"


class Kept:
    """One file of Home Assistant's storage: read once at the start, written a minute at most after it is told something changed."""

    def __init__(self, hass: HomeAssistant, key: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, KEPT_STORAGE_VERSION, key)
        self._data: Callable[[], dict[str, Any]] | None = None

    async def async_load(self) -> dict[str, Any]:
        """What was written, ``{}`` when nothing was or the file cannot be read (then everything is read as before)."""
        try:
            stored = await self._store.async_load()
        except Exception as err:  # noqa: BLE001 - a broken file never holds the entry back
            _LOGGER.debug("Nothing kept read back: %s", err)
            return {}
        return stored if isinstance(stored, dict) else {}

    def save(self, data: Callable[[], dict[str, Any]]) -> None:
        """Write what ``data`` gives, a minute from now at most (called when the write is due, so it has the latest). Each value is
        written as one line (Home Assistant indents the rest of the file, which would double its size)."""
        self._store.async_delay_save(lambda: {name: json_fragment(json_bytes(value)) for name, value in data().items()}, SAVE_DELAY_S)

    async def async_remove(self) -> None:
        await self._store.async_remove()


async def async_remove_kept(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """An entry removed: its files go with it, and the towns' file of its instance when no other entry reads that instance."""
    await Kept(hass, cache_key(entry.entry_id)).async_remove()
    await Kept(hass, places_key(entry.entry_id)).async_remove()
    for part in CARD_PARTS:
        await Kept(hass, part_key(entry.entry_id, part)).async_remove()
    url = entry.data.get(CONF_URL)
    others = [other for other in hass.config_entries.async_entries(DOMAIN) if other.entry_id != entry.entry_id and other.data.get(CONF_URL) == url]
    if isinstance(url, str) and not others:
        await Kept(hass, towns_key(url.rstrip("/"))).async_remove()
