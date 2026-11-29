"""Vigie's own base map for the card's Map page (vigie-web ``docs/basemap.md``): the style of the website's maps, read through
the integration because the website serves it without the header that would let the card read it from another address.

The website serves OpenFreeMap's two styles with one change when it has its own copy of the low zooms (the whole world up to
zoom 5, France and its overseas departments up to 8): the tiles of the source ``openmaptiles`` go through the protocol
``vigie-base://``, which names the folder of Vigie's tiles and OpenFreeMap's address of the same tile. The card registers that
protocol and reads Vigie's tile when the copy holds it, OpenFreeMap's otherwise; the tiles themselves are open to any address.

The folder is a path of the website (``/data/basemap/<date>/<theme>``): it becomes a full address here. A style without the
protocol (a website without the copy, or an API without the website: 404) gives ``None``, and the card draws OpenFreeMap's style
as before. One reader per instance, for every entry and every card: a style is kept an hour, a failure ten minutes (the last
good style is kept meanwhile).
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from homeassistant.core import HomeAssistant

from .api import VigieClient, VigieError
from .const import DOMAIN

DATA_BASEMAP = f"{DOMAIN}_basemap_readers"
THEMES = ("dark", "light")
PROTOCOL = "vigie-base://"
FRESH_S = 3600  # a new planet is a new folder, named by the style: an hour is soon enough
RETRY_S = 600


def card_style(style: Any, base_url: str) -> dict[str, Any] | None:
    """The website's style as the card draws it: kept only when its source ``openmaptiles`` reads Vigie's tiles, with the folder,
    the sprite and the glyphs at full addresses of the instance."""
    if not isinstance(style, dict):
        return None
    sources = style.get("sources")
    if not isinstance(sources, dict):
        return None
    source = sources.get("openmaptiles")
    if not isinstance(source, dict):
        return None
    tiles = source.get("tiles")
    if not isinstance(tiles, list) or len(tiles) != 1 or not isinstance(tiles[0], str) or not tiles[0].startswith(PROTOCOL):
        return None
    # A plain replacement: the template of OpenFreeMap after it keeps its "{z}/{x}/{y}" for MapLibre to fill.
    tile = tiles[0].replace("?local=/", f"?local={base_url}/", 1)

    def full(value: Any) -> Any:
        return f"{base_url}{value}" if isinstance(value, str) and value.startswith("/") else value

    return {
        **style,
        "sprite": full(style.get("sprite")),
        "glyphs": full(style.get("glyphs")),
        "sources": {**sources, "openmaptiles": {**source, "tiles": [tile]}},
    }


class BasemapStyles:
    """The two styles of an instance's website, read when a card asks and kept ``FRESH_S``."""

    def __init__(self, client: VigieClient) -> None:
        self._client = client
        self._kept: dict[str, tuple[float, dict[str, Any] | None]] = {}
        self._lock = asyncio.Lock()

    def _fresh(self, theme: str) -> tuple[bool, dict[str, Any] | None]:
        kept = self._kept.get(theme)
        if kept is None:
            return False, None
        at, style = kept
        return time.monotonic() - at < FRESH_S, style

    async def style(self, theme: str) -> dict[str, Any] | None:
        """The style of ``theme`` for the card, or ``None``: draw OpenFreeMap's."""
        fresh, style = self._fresh(theme)
        if fresh:
            return style
        async with self._lock:
            fresh, style = self._fresh(theme)
            if fresh:
                return style
            try:
                style = card_style(await self._client.basemap_style(theme), self._client.base_url)
                self._kept[theme] = (time.monotonic(), style)
            except VigieError:
                # Asked again in RETRY_S, the last good style served meanwhile.
                self._kept[theme] = (time.monotonic() - FRESH_S + RETRY_S, style)
            return style


def basemap_reader(hass: HomeAssistant, client: VigieClient) -> BasemapStyles:
    """The one reader of an instance, shared by its entries."""
    readers: dict[str, BasemapStyles] = hass.data.setdefault(DATA_BASEMAP, {})
    reader = readers.get(client.base_url)
    if reader is None:
        reader = readers[client.base_url] = BasemapStyles(client)
    return reader
