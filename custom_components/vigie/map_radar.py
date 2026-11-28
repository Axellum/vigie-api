"""The rain radar of the card's Map page, read once for every screen of Home Assistant: the images the Météo-France radars
measured over France, the Antilles, La Réunion and New Caledonia (``/v1/radar/{area}``, every 5 minutes), drawn as on the
website's map and the app's (vigie-web ``radar.ts``, ``radarLayer.svelte.ts``, the app's ``MapWeather.kt``).

The card never calls the instance (ADR 0048): the list goes through the websocket command ``vigie/card/radar``, the tiles through
``RadarTileView``, a view of Home Assistant that asks for its login. One reader per instance, for every entry and every card:

- the list of an area is asked again at most every 2 minutes (an image is published about 2 minutes after its date), a minute
  after a failure; only its last 8 images are given (35 minutes, as the website and the app show);
- a tile is relayed only for an image of the last two lists given, inside the zooms of the list and of the map; it never changes,
  so it is kept (1,500 at most, some 6 kB each) and two screens that ask it at once share one request;
- the tiles go to the instance 4 at a time and 200 a minute at most: a public server answers 300 requests a minute for an
  address, which the integration shares with every other read of the house; a 429 pauses them for its ``Retry-After``.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.http import KEY_HASS

from .api import VigieClient, VigieError, VigieNotFoundError, VigieRateLimitedError
from .const import DOMAIN

DATA_MAP_RADAR = f"{DOMAIN}_map_radar"
RADAR_AREAS = ("france", "antilles", "reunion", "new-caledonia")
LIST_FRESH_S = 120  # a new image every 5 minutes, published about 2 minutes after its date
RETRY_S = 60  # a read that failed, tried again after a minute
FRAMES_GIVEN = 8  # the last 35 minutes, as the website and the app
TILES_KEPT = 1500  # some 6 kB each
TILE_PARALLEL = 4
TILE_RATE = 200  # tiles a minute at most, under the 300 requests a minute of a public server for an address
TILE_WAIT_S = 20  # a tile that cannot be asked within this time is refused (the map asks it again when it moves)
ZOOMS = (0, 14)  # what a list may say; the map asks within its own
COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
TILE_URL = "/api/vigie/{entry_id}/radar/{area}/{epoch}/{z}/{x}/{y}.png"
TILE_CACHE = "private, max-age=86400, immutable"


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) else None


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def radar_list(raw: Any) -> dict[str, Any]:
    """What the card needs of ``/v1/radar/{area}``: the last images, where the tiles are, their zooms and the legend."""
    raw = raw if isinstance(raw, dict) else {}
    epochs = sorted({int(e) for f in raw.get("frames") or [] if isinstance(f, dict) and (e := _num(f.get("epoch"))) is not None and e > 0})
    bounds = raw.get("bounds")
    bounds = [float(v) for v in bounds] if isinstance(bounds, list) and len(bounds) == 4 and all(_num(v) is not None for v in bounds) else None
    low, high = _num(raw.get("min_zoom")), _num(raw.get("max_zoom"))
    low = int(low) if low is not None and ZOOMS[0] <= low <= ZOOMS[1] else 3
    high = int(high) if high is not None and low <= high <= ZOOMS[1] else 10
    legend = [
        {"min_mm_h": _num(c.get("min_mm_h")), "color": c["color"].lower(), "alpha": min(1.0, max(0.0, _num(c.get("alpha")) or 1.0))}
        for c in raw.get("legend") or []
        if isinstance(c, dict) and _num(c.get("min_mm_h")) is not None and isinstance(c.get("color"), str) and COLOUR.match(c["color"])
    ]
    status = "off" if raw.get("status") == "not_configured" else "ok" if raw.get("status") == "ok" and epochs else "unavailable"
    return {
        "status": status,
        "frames": epochs[-FRAMES_GIVEN:] if status == "ok" else [],
        "interval_minutes": int(_num(raw.get("interval_minutes")) or 5),
        "bounds": bounds,
        "min_zoom": low,
        "max_zoom": high,
        "legend": legend,
        "attribution": _text(raw.get("attribution")),
    }


class _Pace:
    """At most ``rate`` starts a minute and ``parallel`` at once; a 429 pauses every start for its ``Retry-After``."""

    def __init__(self, clock: Callable[[], float], sleep: Callable[[float], Awaitable[Any]]) -> None:
        self._clock = clock
        self._sleep = sleep
        self._starts: deque[float] = deque()
        self._paused_until = -math.inf
        self._gate = asyncio.Semaphore(TILE_PARALLEL)

    def pause(self, seconds: float | None) -> None:
        self._paused_until = max(self._paused_until, self._clock() + (seconds if seconds and seconds > 0 else RETRY_S))

    async def run(self, read: Callable[[], Awaitable[bytes]]) -> bytes | None:
        """``read()`` when its turn comes within ``TILE_WAIT_S``, else ``None``."""
        give_up = self._clock() + TILE_WAIT_S
        async with self._gate:
            while True:
                now = self._clock()
                while self._starts and self._starts[0] <= now - 60:
                    self._starts.popleft()
                wait = max(self._paused_until - now, (self._starts[0] + 60 - now) if len(self._starts) >= TILE_RATE else 0.0)
                if wait <= 0:
                    break
                if now + wait > give_up:
                    return None
                await self._sleep(wait)
            self._starts.append(now)
            return await read()


class MapRadar:
    """The rain radar of one instance, for every screen of Home Assistant."""

    def __init__(self, client: VigieClient, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep) -> None:
        self._client = client
        self._clock = clock
        self._lists: dict[str, dict[str, Any]] = {}
        self._next: dict[str, float] = {}
        self._known: dict[str, set[int]] = {}  # the images of the last two lists of an area: the only ones the view relays
        self._locks = {area: asyncio.Lock() for area in RADAR_AREAS}
        self._tiles: OrderedDict[tuple[str, int, int, int, int], bytes] = OrderedDict()
        self._asking: dict[tuple[str, int, int, int, int], asyncio.Future[bytes | None]] = {}
        self._pace = _Pace(clock, sleep)

    async def radar(self, area: str) -> dict[str, Any]:
        """The last images of an area: ``status`` ``ok``, ``off`` (an instance without the radar) or ``unavailable``."""
        async with self._locks[area]:
            now = self._clock()
            if now >= self._next.get(area, -math.inf):
                await self._read(area, now)
            held = self._lists.get(area)
            return held or {**radar_list({}), "status": "unavailable"}

    async def _read(self, area: str, now: float) -> None:
        try:
            raw = await self._client.radar(area)
        except VigieNotFoundError:  # an instance older than the route
            raw = {"status": "not_configured"}
        except VigieError:
            self._next[area] = now + RETRY_S
            return
        answer = radar_list(raw)
        held = self._lists.get(area)
        if answer["status"] == "unavailable" and held is not None and held["status"] == "ok":
            self._next[area] = now + RETRY_S  # an answer without images: the ones held stay drawn
            return
        self._known[area] = set(held["frames"] if held else []) | set(answer["frames"])
        for key in [k for k in self._tiles if k[0] == area and k[1] not in self._known[area]]:  # no screen shows it any more
            del self._tiles[key]
        self._lists[area] = answer
        self._next[area] = now + LIST_FRESH_S

    def listed(self, area: str, epoch: int, z: int, x: int, y: int) -> bool:
        """A tile of an image given out, inside the zooms of its list and of the map."""
        held = self._lists.get(area)
        if held is None or epoch not in self._known.get(area, ()):
            return False
        return held["min_zoom"] <= z <= held["max_zoom"] and 0 <= x < 2**z and 0 <= y < 2**z

    async def tile(self, area: str, epoch: int, z: int, x: int, y: int) -> bytes | None:
        """A tile of an image given out (``listed``): its PNG, else ``None`` (not read in time, or the instance failed)."""
        key = (area, epoch, z, x, y)
        if key in self._tiles:
            self._tiles.move_to_end(key)
            return self._tiles[key]
        if key in self._asking:  # another screen asks it: one request for both
            return await asyncio.shield(self._asking[key])
        future: asyncio.Future[bytes | None] = asyncio.get_running_loop().create_future()
        self._asking[key] = future
        png: bytes | None = None
        try:
            png = await self._pace.run(lambda: self._client.radar_tile(area, epoch, z, x, y))
        except VigieRateLimitedError as err:
            self._pace.pause(err.retry_after_s)
        except VigieError:
            pass
        finally:
            del self._asking[key]
            future.set_result(png)
        if png is not None and epoch in self._known.get(area, ()):
            self._tiles[key] = png
            while len(self._tiles) > TILES_KEPT:
                self._tiles.popitem(last=False)
        return png


@callback
def map_radar(hass: HomeAssistant, client: VigieClient) -> MapRadar:
    """The one reader of an instance, shared by its entries."""
    readers: dict[str, MapRadar] = hass.data.setdefault(DATA_MAP_RADAR, {})
    reader = readers.get(client.base_url)
    if reader is None:
        reader = readers[client.base_url] = MapRadar(client)
    return reader


class RadarTileView(HomeAssistantView):
    """A tile of the rain radar, relayed from the entry's instance for the card (only the tiles of an image it gave out)."""

    url = TILE_URL
    name = "api:vigie:radar"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, area: str, epoch: str, z: str, x: str, y: str) -> web.Response:
        hass = request.app[KEY_HASS]
        if area not in RADAR_AREAS or not all(v.isdecimal() and len(v) <= 12 for v in (epoch, z, x, y)):
            return web.Response(status=404)
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            return web.Response(status=404)
        reader = map_radar(hass, entry.runtime_data.client)
        where = (area, int(epoch), int(z), int(x), int(y))
        if not reader.listed(*where):
            return web.Response(status=404)
        png = await reader.tile(*where)
        if png is None:
            return web.Response(status=503, headers={"Retry-After": str(RETRY_S)})
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": TILE_CACHE})
