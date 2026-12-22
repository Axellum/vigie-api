"""The map of the tides of the card (ADR 0104), read once for every screen of Home Assistant.

The card never calls the instance (ADR 0048): the metadata and astronomical arguments (``/v1/tides/field``) go through the
websocket command ``vigie/card/tide_field``, and the binary ``vtid-1`` grid slices (``/v1/tides/field/grid``) go through
``TideFieldGridView``, an authenticated view of Home Assistant. One reader per instance, shared by all entries and screens:
metadata is cached for one hour (60 s retry on error; graceful ``status: "off"`` on 404 from older instances), and binary
grid slices are cached in an LRU of at most 16 entries. A slice the instance does not have is a 404 of the view, a failure of the
instance a 502: the card says which, and asks a failed one again a minute later.

The ports of France the map names (``vigie/card/tide_ports``) are the website's answer, one read of ``/data/tide-ports.json`` for
what would take some twenty of ``/v1/tides``: kept ten minutes, and a minute after a failure or an answer with a port missing. The
hours of a tide are computed days ahead and do not change, so the last answer is served meanwhile. An instance without the website
has none (``status: "off"``): the map says the tide without the names of the ports.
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

DATA_MAP_TIDES = f"{DOMAIN}_map_tides"
FIELD_FRESH_S = 3600  # metadata and astronomical arguments stay valid for days; refreshed hourly
PORTS_FRESH_S = 600  # the gauges measure every few minutes; the website keeps its own answer as long
RETRY_S = 60  # a read that failed, tried again after a minute
GRIDS_KEPT = 16  # LRU cache of binary vtid-1 slices
TIDE_BOX_RE = re.compile(r"^-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?,-?\d+(?:\.\d+)?$")
TIDE_VERSION_RE = re.compile(r"^[0-9a-f]{6,32}$")
WORLD_BOX = "-180,-66,180,66"
GRID_URL = "/api/vigie/{entry_id}/tide_field/grid.bin"
GRID_CACHE_IMMUTABLE = "private, max-age=86400, immutable"
GRID_CACHE_SHORT = "private, max-age=3600"
# The ports of the website's answer: fewer means that it could not read them all this time (vigie-web `TIDE_PORTS`).
PORTS_WHOLE = 10
PORTS_MAX, EXTREMES_MAX, COEFFICIENTS_MAX = 40, 80, 80  # far above what the website gives: a longer list is cut
TEXT_MAX = 1000


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value) else None


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _num_list(value: Any) -> list[float] | None:
    if not isinstance(value, list) or not value:
        return None
    out: list[float] = []
    for item in value:
        n = _num(item)
        if n is None:
            return None
        out.append(n)
    return out


def tide_field_meta(raw: Any) -> dict[str, Any] | None:
    """Validate and normalize a ``/v1/tides/field`` payload; ``None`` when essential fields are missing or invalid."""
    if not isinstance(raw, dict):
        return None
    version = _text(raw.get("version"))
    if version is None or not TIDE_VERSION_RE.match(version):
        return None
    if raw.get("format") != "vtid-1":
        return None
    raw_const = raw.get("constituents")
    if not isinstance(raw_const, list) or not raw_const:
        return None
    constituents = [_text(c) for c in raw_const]
    if any(c is None for c in constituents):
        return None
    omega = _num_list(raw.get("omega_rad_s"))
    phase = _num_list(raw.get("phase_rad"))
    factor = _num_list(raw.get("factor"))
    ref_utc = _num(raw.get("reference_utc"))
    if omega is None or phase is None or factor is None or ref_utc is None:
        return None
    n = len(constituents)
    if len(omega) != n or len(phase) != n or len(factor) != n:
        return None
    raw_bounds = raw.get("lat_bounds")
    if isinstance(raw_bounds, list) and len(raw_bounds) == 2 and all(_num(v) is not None for v in raw_bounds):
        lat_bounds = [float(raw_bounds[0]), float(raw_bounds[1])]
    else:
        lat_bounds = [-66.0, 66.0]
    step = _num(raw.get("native_step_deg"))
    window_days = _num(raw.get("valid_window_days"))
    scale_m = _num(raw.get("scale_m"))
    return {
        "status": "ok",
        "model": _text(raw.get("model")),  # the answer's own name, never one it did not give (AGENTS.md rule 1)
        "version": version,
        "format": "vtid-1",
        "native_step_deg": step if step is not None and step > 0 else 0.25,
        "lat_bounds": lat_bounds,
        "constituents": [c for c in constituents if c is not None],
        "reference_utc": ref_utc,
        "omega_rad_s": omega,
        "phase_rad": phase,
        "factor": factor,
        "valid_window_days": int(window_days) if window_days is not None and window_days > 0 else 7,
        "scale_m": scale_m if scale_m is not None and scale_m > 0 else 5.0,
        "limits": _text(raw.get("limits")) or "",
        "disclaimer": _text(raw.get("disclaimer")) or "",
        "attribution": _text(raw.get("attribution")),
    }


def _rows(raw: Any, most: int) -> list[dict[str, Any]]:
    return [row for row in raw if isinstance(row, dict)][:most] if isinstance(raw, list) else []


def _extremes(raw: Any) -> list[dict[str, Any]]:
    """The high and low waters of a port in time order: when (UTC epoch seconds), which, and the height above the mean level (m)."""
    out = []
    for row in _rows(raw, EXTREMES_MAX):
        at, height, kind = _num(row.get("t")), _num(row.get("h")), row.get("kind")
        if at is not None and height is not None and kind in ("high", "low"):
            out.append({"t": at, "h": height, "kind": kind})
    return sorted(out, key=lambda row: row["t"])


def tide_ports_answer(raw: Any) -> dict[str, Any] | None:
    """The website's answer as the card reads it, whatever is not of the expected type left out; ``None`` without a single port."""
    if not isinstance(raw, dict):
        return None
    ports = []
    for row in _rows(raw.get("ports"), PORTS_MAX):
        name, extremes = _text(row.get("id")), _extremes(row.get("extremes"))
        if name is not None and extremes:
            ports.append({"id": name, "extremes": extremes})
    if not ports:
        return None
    gaps = []
    for row in _rows(raw.get("gaps"), PORTS_MAX):
        station, cm, measured = _text(row.get("station")), _num(row.get("cm")), _num(row.get("measured"))
        if station is not None and cm is not None and measured is not None:
            gaps.append({"station": station, "cm": round(cm), "measured": measured})
    coefficients = []
    for row in _rows(raw.get("coefficients"), COEFFICIENTS_MAX):
        at, value = _num(row.get("t")), _num(row.get("value"))
        if at is not None and value is not None:
            coefficients.append({"t": at, "value": round(value)})
    credits = raw.get("attributions")
    return {
        "status": "ok",
        "ports": ports,
        "gaps": gaps,
        "coefficients": coefficients,
        "attributions": [text for item in credits if (text := _text(item)) and len(text) <= TEXT_MAX] if isinstance(credits, list) else [],
    }


def _off() -> dict[str, Any]:
    return {"status": "off"}


def _unavailable() -> dict[str, Any]:
    return {"status": "unavailable"}


class MapTides:
    """The open-ocean tide field of one instance, shared by every screen of Home Assistant."""

    def __init__(self, client: VigieClient, clock: Callable[[], float] = time.monotonic) -> None:
        self._client = client
        self._clock = clock
        self._field: dict[str, Any] | None = None
        self._field_next = -math.inf
        self._grids: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self._ports: dict[str, Any] | None = None
        self._ports_next = -math.inf
        self._field_lock = asyncio.Lock()
        self._grid_lock = asyncio.Lock()
        self._ports_lock = asyncio.Lock()

    async def field(self) -> dict[str, Any]:
        """The tide field metadata: ``status`` ``ok``, ``off`` (older instance without route) or ``unavailable``."""
        async with self._field_lock:
            now = self._clock()
            if now >= self._field_next:
                await self._read_field(now)
            return dict(self._field) if self._field is not None else _unavailable()

    async def _read_field(self, now: float) -> None:
        try:
            raw = await self._client.tide_field()
        except VigieNotFoundError:  # an instance older than /v1/tides/field
            self._field = _off()
            self._grids.clear()
            self._field_next = now + FIELD_FRESH_S
            return
        except VigieError:
            self._field_next = now + RETRY_S
            return
        parsed = tide_field_meta(raw)
        if parsed is None:
            if self._field is not None and self._field.get("status") == "ok":
                self._field_next = now + RETRY_S  # keep the previous valid metadata
                return
            self._field = _unavailable()
            self._field_next = now + RETRY_S
            return
        old_version = self._field.get("version") if self._field else None
        if old_version and old_version != parsed["version"]:
            for key in [k for k in self._grids if k[0] and k[0] != parsed["version"]]:
                del self._grids[key]
        self._field = parsed
        self._field_next = now + FIELD_FRESH_S

    async def ports(self) -> dict[str, Any]:
        """The ports of France: ``status`` ``ok``, ``off`` (an instance without the website) or ``unavailable``."""
        async with self._ports_lock:
            now = self._clock()
            if now >= self._ports_next:
                await self._read_ports(now)
            return dict(self._ports) if self._ports is not None else _unavailable()

    async def _read_ports(self, now: float) -> None:
        try:
            read = tide_ports_answer(await self._client.tide_ports())
        except VigieNotFoundError:
            # A website put back to an older version for a while: the hours already read still hold.
            if self._ports is None or self._ports.get("status") != "ok":
                self._ports = _off()
            self._ports_next = now + FIELD_FRESH_S
            return
        except VigieError:
            read = None
        if read is not None:
            self._ports = read
        whole = read is not None and len(read["ports"]) >= PORTS_WHOLE
        self._ports_next = now + (PORTS_FRESH_S if whole else RETRY_S)

    def version_matches(self, version: str | None) -> bool:
        """True when ``version`` equals the currently cached metadata version."""
        return (
            version is not None
            and self._field is not None
            and self._field.get("status") == "ok"
            and self._field.get("version") == version
        )

    async def grid(self, bbox: str, version: str | None = None) -> tuple[bytes, bool] | None:
        """Fetch or return a cached ``vtid-1`` grid slice and whether ``version`` matched the current version.

        ``None`` for a request that is not valid or a slice the instance does not have; a failure of the instance raises its
        ``VigieError``, so that the card can tell "not available" from "could not be loaded" (and ask again later)."""
        if not TIDE_BOX_RE.match(bbox):
            return None
        if version is not None and not TIDE_VERSION_RE.match(version):
            return None
        key = (version or "", bbox)
        async with self._grid_lock:
            if key in self._grids:
                self._grids.move_to_end(key)
                return self._grids[key], self.version_matches(version)
            try:
                payload = await self._client.tide_field_grid(bbox, version)
            except VigieNotFoundError:
                return None
            self._grids[key] = payload
            while len(self._grids) > GRIDS_KEPT:
                self._grids.popitem(last=False)
            return payload, self.version_matches(version)


@callback
def map_tides(hass: HomeAssistant, client: VigieClient) -> MapTides:
    """The one tide field reader of an instance, shared by its entries."""
    readers: dict[str, MapTides] = hass.data.setdefault(DATA_MAP_TIDES, {})
    reader = readers.get(client.base_url)
    if reader is None:
        reader = readers[client.base_url] = MapTides(client)
    return reader


class TideFieldGridView(HomeAssistantView):
    """A binary ``vtid-1`` tide field slice relayed from the entry's instance for the card."""

    url = GRID_URL
    name = "api:vigie:tide_field_grid"
    requires_auth = True

    async def get(self, request: web.Request, entry_id: str) -> web.Response:
        hass = request.app[KEY_HASS]
        bbox = request.query.get("bbox", WORLD_BOX)
        if not TIDE_BOX_RE.match(bbox):
            return web.Response(status=400)
        version = request.query.get("v")
        if version is not None and not TIDE_VERSION_RE.match(version):
            return web.Response(status=400)
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            return web.Response(status=404)
        try:
            result = await map_tides(hass, entry.runtime_data.client).grid(bbox, version)
        except VigieError:  # the instance failed: said apart from a slice it does not have
            return web.Response(status=502)
        if result is None:
            return web.Response(status=404)
        payload, immutable = result
        cache = GRID_CACHE_IMMUTABLE if (version is not None and immutable) else GRID_CACHE_SHORT
        return web.Response(
            body=payload,
            content_type="application/octet-stream",
            headers={"Cache-Control": cache},
        )
