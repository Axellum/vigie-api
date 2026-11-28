"""The wind layers of the card's Map page, read once for every screen of Home Assistant: the forecast wind of the hour
(``/v1/wind/field``, the instance's ADR 0038: three grids sent as PNG images) and the wind measured now by the Météo-France
stations (``/v1/stations/wind``) and the offshore buoys (``/v1/sea/buoys``), as the website's map draws them (vigie-web
``windField.ts`` and ``wind.ts``).

The card never calls the instance (ADR 0048): the lists go through the websocket commands ``vigie/card/wind_field`` and
``vigie/card/wind``, the images through ``WindFieldImageView``, a view of Home Assistant that asks for its login. One reader per
instance, for every entry and every card: the list of the grids is asked again every 10 minutes and when the hour turns; an
image is kept by its address (it never changes), for this hour and the one before; the stations and the buoys of the whole map
are read every 6 minutes, as often as they measure, and each screen gets those of its view. A read that fails keeps what was read
and is tried again a minute later.
"""

from __future__ import annotations

import asyncio
import math
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.http import KEY_HASS

from .api import VigieClient, VigieError, VigieNotFoundError
from .const import DOMAIN

DATA_MAP_WEATHER = f"{DOMAIN}_map_weather"
FIELD_FRESH_S = 600  # the list of the grids, asked again every 10 minutes (the instance makes it again as often)
RETRY_S = 60  # a read that failed, tried again after a minute
IMAGES_KEPT = 6  # the three grids of this hour and of the one before
WIND_FRESH_S = 360  # the stations measure every 6 minutes
WIND_LIMIT = 5000  # every station of the instance
FIELD_LEVELS = ("world", "europe", "france")
FIELD_STAMP = re.compile(r"^\d{10}-\d{10}$")  # `<hour>-<run>`: the only part of an address taken from the instance
IMAGE_URL = "/api/vigie/{entry_id}/wind_field/{level}/{stamp}.png"
IMAGE_CACHE = "private, max-age=86400, immutable"


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) else None


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def field_level(raw: Any) -> dict[str, Any] | None:
    """One grid of ``/v1/wind/field``, with what places and reads its image; ``None`` when it lacks any of it."""
    if not isinstance(raw, dict) or raw.get("id") not in FIELD_LEVELS:
        return None
    image = _text(raw.get("image")) or ""
    stamp = image.rsplit("/", 1)[-1].removesuffix(".png")
    bbox = raw.get("bbox")
    numbers = {key: _num(raw.get(key)) for key in ("run_utc", "valid_utc", "width", "height", "step_deg", "scale_ms")}
    if not FIELD_STAMP.match(stamp) or not isinstance(bbox, list) or len(bbox) != 4 or any(_num(v) is None for v in bbox):
        return None
    if any(v is None for v in numbers.values()) or numbers["width"] < 2 or numbers["height"] < 2:  # type: ignore[operator]
        return None
    if numbers["step_deg"] <= 0 or numbers["scale_ms"] <= 0:  # type: ignore[operator]
        return None
    return {
        "id": raw["id"],
        "model": _text(raw.get("model")) or "",
        **numbers,
        "width": int(numbers["width"]),  # type: ignore[arg-type]
        "height": int(numbers["height"]),  # type: ignore[arg-type]
        "bbox": [float(v) for v in bbox],
        "whole_world": raw.get("whole_world") is True,
        "min_zoom": _num(raw.get("min_zoom")) or 0.0,
        "stamp": stamp,
    }


def wind_station(raw: Any) -> dict[str, Any] | None:
    """A station of ``/v1/stations/wind`` as a point of the map; ``None`` without an id, a position, a wind or a date."""
    if not isinstance(raw, dict):
        return None
    lat, lon, kmh, measured = (_num(raw.get(k)) for k in ("lat", "lon", "wind_speed_kmh", "measured_utc"))
    ident = _text(raw.get("id"))
    if ident is None or lat is None or lon is None or kmh is None or kmh < 0 or measured is None:
        return None
    direction = _num(raw.get("wind_from_deg"))
    return {
        "id": ident,
        "name": _text(raw.get("name")),
        "lat": lat,
        "lon": lon,
        "alt_m": _num(raw.get("alt_m")),
        "kmh": kmh,
        "gust_kmh": _num(raw.get("wind_gust_kmh")),
        "from_deg": None if direction is None else direction % 360,
        "measured_utc": measured,
        "buoy": False,
    }


def wind_buoy(raw: Any) -> dict[str, Any] | None:
    """A buoy of ``/v1/sea/buoys`` that measured a wind, as a point of the map (vigie-web ``windFromBuoys``)."""
    point = wind_station(raw)
    if point is None or _text(raw.get("name")) is None:
        return None
    return {**point, "id": f"buoy-{point['id']}", "alt_m": None, "buoy": True}


def in_box(box: tuple[float, float, float, float], lat: float, lon: float) -> bool:
    """Inside ``(west, south, east, north)``; a west greater than the east crosses the antimeridian."""
    west, south, east, north = box
    if not south <= lat <= north:
        return False
    return west <= lon <= east if west <= east else lon >= west or lon <= east


class MapWeather:
    """The wind layers of one instance, for every screen of Home Assistant."""

    def __init__(self, client: VigieClient, clock: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time) -> None:
        self._client = client
        self._clock = clock
        self._wall = wall
        self._field: dict[str, Any] | None = None
        self._field_next = -math.inf
        self._known: set[tuple[str, str]] = set()  # the images of the last two lists: the only ones the view relays
        self._images: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self._points: list[dict[str, Any]] = []
        self._wind_about: dict[str, Any] = {"stale": False, "attribution": None}
        self._wind_read = False
        self._wind_next = -math.inf
        self._field_lock = asyncio.Lock()
        self._image_lock = asyncio.Lock()
        self._wind_lock = asyncio.Lock()

    # ---- the forecast wind

    async def wind_field(self) -> dict[str, Any]:
        """The grids of the hour: ``status`` ``ok``, ``off`` (an instance without a forecast wind) or ``unavailable``."""
        async with self._field_lock:
            now = self._clock()
            hour = round(self._wall() / 3600) * 3600
            other_hour = self._field is not None and self._field.get("valid_utc") not in (None, hour)
            if now >= self._field_next or (other_hour and now >= self._field_next - FIELD_FRESH_S + RETRY_S):
                await self._read_field(now)
            return self._field or {"status": "unavailable", "valid_utc": None, "stale": False, "levels": [], "attribution": None}

    async def _read_field(self, now: float) -> None:
        try:
            raw = await self._client.wind_field()
        except VigieNotFoundError:  # an instance older than the route
            raw = {"status": "not_configured"}
        except VigieError:
            self._field_next = now + RETRY_S
            return
        raw = raw if isinstance(raw, dict) else {}
        levels = [level for level in map(field_level, raw.get("levels") or []) if level is not None]
        status = "off" if raw.get("status") == "not_configured" else "ok" if raw.get("status") == "ok" and levels else "unavailable"
        if status == "unavailable" and self._field is not None and self._field["status"] == "ok":
            self._field_next = now + RETRY_S  # an answer without grids: the one held stays drawn
            return
        self._known = {(level["id"], level["stamp"]) for level in (self._field or {}).get("levels", [])}
        self._known |= {(level["id"], level["stamp"]) for level in levels}
        for key in [key for key in self._images if key not in self._known]:  # two hours old: no screen asks it any more
            del self._images[key]
        self._field = {
            "status": status,
            "valid_utc": _num(raw.get("valid_utc")),
            "stale": raw.get("stale") is True,
            "levels": levels,
            "attribution": _text(raw.get("attribution")),
        }
        self._field_next = now + FIELD_FRESH_S

    async def image(self, level: str, stamp: str) -> bytes | None:
        """An image of a list given out (kept by its address), else ``None``."""
        key = (level, stamp)
        if key not in self._known:
            return None
        async with self._image_lock:
            if key in self._images:
                self._images.move_to_end(key)
                return self._images[key]
            try:
                png = await self._client.wind_field_image(level, stamp)
            except VigieError:
                return None
            self._images[key] = png
            while len(self._images) > IMAGES_KEPT:
                self._images.popitem(last=False)
            return png

    # ---- the wind measured

    async def wind(self, box: tuple[float, float, float, float]) -> dict[str, Any]:
        """The stations and the buoys of a box (``west, south, east, north``), the strongest first."""
        async with self._wind_lock:
            now = self._clock()
            if now >= self._wind_next:
                await self._read_wind(now)
        points = [p for p in self._points if in_box(box, p["lat"], p["lon"])]
        return {
            "points": points,
            "measured_utc": max((p["measured_utc"] for p in points), default=None),
            "stale": self._wind_about["stale"],
            "attribution": self._wind_about["attribution"],
            "available": self._wind_read,
        }

    async def _read_wind(self, now: float) -> None:
        stations, buoys = await asyncio.gather(self._client.station_wind(-180, -90, 180, 90, limit=WIND_LIMIT), self._client.sea_buoys(), return_exceptions=True)
        if isinstance(stations, BaseException) and isinstance(buoys, BaseException):
            for err in (stations, buoys):
                if not isinstance(err, VigieError):
                    raise err
            self._wind_next = now + RETRY_S  # what was read stays shown
            return
        points: list[dict[str, Any]] = []
        credits: list[str] = []
        stale = False
        for answer, of in ((stations, wind_station), (buoys, wind_buoy)):
            if isinstance(answer, BaseException):
                if not isinstance(answer, VigieError):
                    raise answer
                # One source alone failed: its points of the last read are kept.
                points += [p for p in self._points if p["buoy"] is (of is wind_buoy)]
                continue
            answer = answer if isinstance(answer, dict) else {}
            found = [p for p in map(of, answer.get("stations" if of is wind_station else "buoys") or []) if p is not None]
            points += found
            stale = stale or answer.get("stale") is True
            if (attribution := _text(answer.get("attribution"))) and (found or of is wind_station):
                credits.append(attribution)
        points.sort(key=lambda p: (-p["kmh"], p["id"]))
        self._points = points
        self._wind_about = {"stale": stale, "attribution": " · ".join(credits) or None}
        self._wind_read = True
        self._wind_next = now + WIND_FRESH_S


@callback
def map_weather(hass: HomeAssistant, client: VigieClient) -> MapWeather:
    """The one reader of an instance, shared by its entries."""
    readers: dict[str, MapWeather] = hass.data.setdefault(DATA_MAP_WEATHER, {})
    reader = readers.get(client.base_url)
    if reader is None:
        reader = readers[client.base_url] = MapWeather(client)
    return reader


class WindFieldImageView(HomeAssistantView):
    """An image of the forecast wind, relayed from the entry's instance for the card (only the images of a list it gave out)."""

    url = IMAGE_URL
    name = "api:vigie:wind_field"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str, level: str, stamp: str) -> web.Response:
        hass = request.app[KEY_HASS]
        if level not in FIELD_LEVELS or not FIELD_STAMP.match(stamp):
            return web.Response(status=404)
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            return web.Response(status=404)
        png = await map_weather(hass, entry.runtime_data.client).image(level, stamp)
        if png is None:
            return web.Response(status=404)
        return web.Response(body=png, content_type="image/png", headers={"Cache-Control": IMAGE_CACHE})
