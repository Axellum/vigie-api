"""The weather of the towns of the card's Map page: what the instance's ``/v1/points`` (its ADR 0047) gives for the towns the
background names in view, kept per cell of the weather grid and asked at the pace the public server allows.

The public server answers ``/v1/points`` 20 times a minute and 100 times an hour for an address (vigie-web
``deploy/vps/Caddyfile``, zones ``points_minute`` and ``points_hour``), and every screen of a house shares that address. So one
reader per instance, for every entry and every card of Home Assistant: a cell is kept as long as a point's forecast (15 minutes);
the cells the screens ask meanwhile go in one request of 40 at most, one request every ``GAP_S`` seconds and ``PER_HOUR`` an hour
at most (three quarters of the limits: a quarter is left to another client of the house); a 429 waits for its ``Retry-After``.
A screen that asks too soon gets what is kept and the seconds to wait.

What was read is kept on disk too (``kept.py``, ``.storage/vigie.towns.<digest of the address>``) with the time it was read, and
read back at the first request after a restart: a cell within its 15 minutes answers without a request; one past them but read
less than ``KEPT_S`` ago is served at once and read again in the background, and the card, told to ask again in a few seconds,
then gets the new one. A cell the reader never read waits for the request, as before.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.core import HomeAssistant, callback

from .api import VigieClient, VigieError, VigieRateLimitedError
from .const import DOMAIN
from .kept import Kept, towns_key

DATA_TOWNS = f"{DOMAIN}_towns_readers"
GRID_DEG = 0.05  # the API's weather grid (vigie-web `WEATHER_GRID_DEG`): two towns of a cell share one reading
PER_REQUEST = 40  # the API's limit
HOURS = 40  # enough for tomorrow afternoon at any hour of today
DAYS = 4  # today and the next three
FRESH_S = 900  # as a point's forecast
RETRY_S = 60  # a cell the API could not read, asked again after a minute
GAP_S = 4  # 15 a minute: three quarters of the 20 a minute of the public server
PER_HOUR = 75  # three quarters of the 100 an hour of the public server
KEPT_S = 3 * 3600  # a cell nobody asked for so long is forgotten
MAX_CELLS = 3000

CURRENT_FIELDS = ("temp_c", "feels_like_c", "humidity_pct", "wind_kmh", "gust_kmh", "wind_deg", "weather_code")
HOUR_FIELDS = (
    "time_utc",
    "temp_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "wind_kmh",
    "wind_gust_kmh",
    "wind_deg",
    "cloud_cover_pct",
    "weather_code",
    "is_day",
)
DAY_FIELDS = ("date", "code", "tmin", "tmax", "rain_mm", "rain_probability_pct", "wind_max")
NOWCAST_FIELDS = ("interval_minutes", "start_utc", "horizon_minutes", "mm_per_step", "rate_5m_mm_h")


def cell_of(lat: float, lon: float) -> tuple[float, float]:
    """The point of the weather grid nearest to a position, as the API and the website round it (4 decimals at most)."""

    def snap(value: float) -> float:
        return round(round(value / GRID_DEG) * GRID_DEG, 4) + 0.0

    lon_c = snap(lon)
    if lon_c > 180:
        lon_c -= 360
    elif lon_c < -180:
        lon_c += 360
    return (min(90.0, max(-90.0, snap(lat))), lon_c)


def _pick(item: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    return {k: item.get(k) for k in keys} if isinstance(item, dict) else {}


def town_weather(place: Any) -> dict[str, Any] | None:
    """What the card draws of a place of ``/v1/points``: now, the rain of the hour, the hours and the days; ``None`` for a place
    the API could not read (``current`` null)."""
    if not isinstance(place, dict) or not isinstance(place.get("current"), dict):
        return None
    nowcast = place.get("rain_nowcast")
    return {
        "utc_offset_s": place.get("utc_offset_s"),
        "current": _pick(place["current"], CURRENT_FIELDS),
        "rain_nowcast": _pick(nowcast, NOWCAST_FIELDS) if isinstance(nowcast, dict) else None,
        "hourly": [_pick(h, HOUR_FIELDS) for h in place.get("hourly") or [] if isinstance(h, dict)][:HOURS],
        "daily": [_pick(d, DAY_FIELDS) for d in place.get("daily") or [] if isinstance(d, dict)][:DAYS],
    }


class TownsReader:
    """The towns' weather of one instance, for every screen of Home Assistant."""

    def __init__(
        self,
        client: VigieClient,
        clock: Callable[[], float] = time.monotonic,
        *,
        kept: Kept | None = None,
        spawn: Callable[[Coroutine[Any, Any, None]], Any] | None = None,
        wall: Callable[[], float] = time.time,
    ) -> None:
        self._client = client
        self._clock = clock
        self._wall = wall  # the time of the disk, where a monotonic clock means nothing after a restart
        self._kept = kept
        self._loaded = kept is None
        self._spawn = spawn  # without it (the unit tests), a cell past its time always waits for its request
        self._again: Any = None  # the read in the background, while it runs
        self._cells: dict[tuple[float, float], tuple[float, dict[str, Any] | None, float]] = {}  # cell: read at, weather, asked at
        self._sent: deque[float] = deque()  # the requests of the last hour
        self._not_before = 0.0
        self._lock = asyncio.Lock()  # two screens asking at once: one request, the second reads what it brought
        self.attribution: str | None = None

    def _due_in(self, cell: tuple[float, float], now: float) -> float:
        """Seconds before a cell is to be read again (0 or less: now)."""
        known = self._cells.get(cell)
        return 0.0 if known is None else known[0] + (FRESH_S if known[1] is not None else RETRY_S) - now

    def _wait(self, now: float) -> float:
        """Seconds before the next request may go."""
        while self._sent and now - self._sent[0] >= 3600:
            self._sent.popleft()
        wait = self._not_before - now
        if self._sent:
            wait = max(wait, self._sent[-1] + GAP_S - now)
        if len(self._sent) >= PER_HOUR:
            wait = max(wait, self._sent[0] + 3600 - now)
        return max(0.0, wait)

    def _forget(self, now: float) -> None:
        old = [cell for cell, (_, _, asked) in self._cells.items() if now - asked > KEPT_S]
        for cell in old:
            del self._cells[cell]
        if len(self._cells) > MAX_CELLS:
            for cell, _ in sorted(self._cells.items(), key=lambda kv: kv[1][2])[: len(self._cells) - MAX_CELLS]:
                del self._cells[cell]

    async def read(self, positions: list[tuple[float, float]]) -> dict[str, Any]:
        """The weather of the cells of these positions (40 at most), in their order: what is kept, after one request for the
        missing or old ones when the pace allows it. ``retry_s``: when to ask again, the soonest a cell of these is to be read
        again and the pace allows it; ``paused``: one is missing or old and the hour's share is used up."""
        cells = list(dict.fromkeys(cell_of(lat, lon) for lat, lon in positions))[:PER_REQUEST]
        async with self._lock:
            if not self._loaded:
                await self._load()
            now = self._clock()
            for cell in cells:
                read_at, weather, _ = self._cells.get(cell, (-1e9, None, now))
                self._cells[cell] = (read_at, weather, now)
            due = [cell for cell in cells if self._due_in(cell, now) <= 0]
            if due and self._wait(now) == 0:
                if self._spawn is not None and all(self._cells[cell][1] is not None for cell in due):
                    # Every one of them has a reading, only older than its time: served now, read again behind.
                    if self._again is None or self._again.done():
                        self._again = self._spawn(self._read_again(due))
                else:
                    await self._fetch(due, now)
            now = self._clock()
            self._forget(now)
            soonest = min(self._due_in(cell, now) for cell in cells)
            wait = self._wait(now)
        return {
            "towns": [{"lat": lat, "lon": lon, "weather": self._cells.get((lat, lon), (0, None, 0))[1]} for lat, lon in cells],
            "attribution": self.attribution,
            "retry_s": max(1, round(max(soonest, wait))),
            "paused": soonest <= 0 and len(self._sent) >= PER_HOUR,
        }

    async def _read_again(self, cells: list[tuple[float, float]]) -> None:
        async with self._lock:
            now = self._clock()
            due = [cell for cell in cells if self._due_in(cell, now) <= 0]
            if due and self._wait(now) == 0:
                await self._fetch(due, now)

    async def _load(self) -> None:
        """What the disk kept, once (``{"attribution", "cells": [[lat, lon, read_utc, weather], ...]}``)."""
        self._loaded = True
        stored = await self._kept.async_load() if self._kept is not None else {}
        if isinstance(stored.get("attribution"), str) and self.attribution is None:
            self.attribution = stored["attribution"]
        self.seed(stored.get("cells") or [])

    def seed(self, cells: Any) -> int:
        """Readings the reader did not make itself, ``[lat, lon, read_utc, weather]`` each (``weather`` as ``town_weather``
        gives it): what the disk kept, and the place where a snapshot of the towns made by the instance could be given. Each
        takes the age it has; one older than ``KEPT_S``, from the future, unreadable, or of a cell already read is left out.
        Returns how many were taken."""
        now, wall, taken = self._clock(), self._wall(), 0
        for item in cells if isinstance(cells, list) else []:
            if not (isinstance(item, list) and len(item) == 4 and isinstance(item[3], dict)):
                continue
            lat, lon, read_utc, weather = item
            if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lat, lon, read_utc)):
                continue
            age, cell = wall - read_utc, (float(lat), float(lon))
            if 0 <= age < KEPT_S and cell not in self._cells:
                self._cells[cell] = (now - age, weather, now)
                taken += 1
        return taken

    def _kept_data(self) -> dict[str, Any]:
        now, wall = self._clock(), self._wall()
        return {
            "attribution": self.attribution,
            "cells": [[lat, lon, int(wall - (now - read_at)), weather] for (lat, lon), (read_at, weather, _) in self._cells.items() if weather is not None],
        }

    async def _fetch(self, due: list[tuple[float, float]], now: float) -> None:
        self._sent.append(now)
        try:
            answer = await self._client.points(due, hours=HOURS, days=DAYS)
        except VigieRateLimitedError as err:
            self._not_before = now + max(GAP_S, err.retry_after_s or 60)
            return
        except VigieError:
            for cell in due:  # what was read before stays shown; asked again after a minute
                _, weather, asked = self._cells[cell]
                self._cells[cell] = (now - FRESH_S + RETRY_S if weather is not None else now, weather, asked)
            return
        places = answer.get("places") if isinstance(answer, dict) else None
        places = places if isinstance(places, list) else []
        if isinstance(answer, dict) and isinstance(answer.get("attribution"), str):
            self.attribution = answer["attribution"]
        for i, cell in enumerate(due):
            weather = town_weather(places[i]) if i < len(places) else None
            self._cells[cell] = (now, weather, self._cells[cell][2])
        if self._kept is not None:
            self._kept.save(self._kept_data)


@callback
def towns_reader(hass: HomeAssistant, client: VigieClient) -> TownsReader:
    """The one reader of an instance, shared by its entries (the limit of the public server is per address, not per entry)."""
    readers: dict[str, TownsReader] = hass.data.setdefault(DATA_TOWNS, {})
    reader = readers.get(client.base_url)
    if reader is None:
        reader = readers[client.base_url] = TownsReader(
            client,
            kept=Kept(hass, towns_key(client.base_url)),
            spawn=lambda job: hass.async_create_background_task(job, f"{DOMAIN} towns read"),
        )
    return reader
