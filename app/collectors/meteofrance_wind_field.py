"""The forecast wind for a map (``GET /v1/wind/field``): AROME and ARPEGE of Météo-France, as small images a browser animates.

**What is read.** The wind 10 m above the ground, east (``U``) and north (``V``) components, of every step of the time axis of the map
(ADR 0062), from the WCS of Météo-France's API portal (``/public/arome/1.0`` and ``/public/arpege/1.0``, the key of the application in
the ``apikey`` header, never in an address). Three grids, from the finest to the widest, each read whole (one GRIB2 message per
component and per grid, ``grid_simple`` packing, measured on 2026-11-22 for the run of 2026-11-21 18 UTC at +6 h):

=========  =========================================  ==============================  =====================  ===========  ============
level      service                                    area, step                      file (one component)   image        steps
=========  =========================================  ==============================  =====================  ===========  ============
``france`` ``MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS``   12 W-16 E, 37.5-55.4 N, 0.025   1.1 MB (1121 x 717)    every 2nd    every hour
                                                                                                              node: 0.05
``europe`` ``MF-NWP-GLOBAL-ARPEGE-01-EUROPE-WCS``     32 W-42 E, 20-72 N, 0.1         0.6 MB (741 x 521)     every 2nd    every 3 hours
                                                                                                              node: 0.2
``world``  ``MF-NWP-GLOBAL-ARPEGE-025-GLOBE-WCS``     the globe, 0.25                 1.6 MB (1440 x 721)    every 2nd    every 3 hours
                                                                                                              node: 0.5
=========  =========================================  ==============================  =====================  ===========  ============

AROME (1.3 km) is the model of France and the best there; ARPEGE is the global model AROME is run inside, so the two meet without
a jump at the edge of AROME. **The steps** are the hours from the one nearest to now to 48 hours later: every hour for AROME (49 steps,
98 requests for a run), every 3 hours (00, 03, 06 ... UTC) for the two ARPEGE grids (17 steps, 34 requests a grid and run), which the
map holds until the next one (what that costs the portal is in the ADR). The frames
are made by the engine of ``app/collectors/map_frames.py`` (in the background, spaced out, kept on disk).

**Which run.** AROME runs every 3 hours, ARPEGE every 6 (UTC). For a grid, the runs tried are the newest one old enough to be
published (``Level.delay_h`` after its time; AROME of 18 UTC was not yet listed at 21:51 UTC on 2026-11-29, and its steps were
listed one after the other) and the two before it; a run that has not the step answers 400 or 404, and the one before is asked.

**What is served.** Each grid becomes a PNG image of every second node after a light smoothing (a 3 x 3 binomial mean, which keeps
the mean wind and avoids a stairs effect), with the east component in red and the north component in green, both on one byte
(``value = (byte - 127.5) / 127.5 * scale_ms``, ``scale_ms`` the strongest component of the grid rounded up: a step of about
0.2 m/s), and blue at 255 where the model has a value (AROME has none outside its own area, in the corners of its grid). An image
weighs about 130 to 300 KB. The browser draws moving trails from them: the speed and the direction are the model's; nothing is drawn
where it has no value.

A forecast, never a measure (``GET /v1/stations/wind`` gives the wind measured).

**When the portal fails**, the AROME grid is read from Météo-France's AROME packages on data.gouv.fr for 10 minutes, the same
model, run and grid, giving the same images (``arome_open_data.py``, ADR 0070); the ARPEGE grids have no second way.

Licence: Licence Ouverte 2.0 (Etalab), as the licence documents of the AROME and ARPEGE APIs on the portal say (read on
2026-11-22): reuse, commercial included, with the source and the date of the run named and the data not altered; the reduced
resolution is said in the credit (see ADR 0038 and 0062).
"""

from __future__ import annotations

import math
import os
import re
import struct
import zlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
import numpy as np

from app import clock
from app.collectors.arome_open_data import WIND_U, WIND_V, SecondWay
from app.collectors.grib import DECODE_LOCK, split_messages
from app.collectors.map_frames import (
    HourlyMapCollector,
    RunMissingError,
    cycle_runs,
    floor_to_step,
    hours_of_window,
    image_stamp,
    nearest_hour,
    pacer_for,
    seconds_to_next_hour_change,
)
from app.collectors.map_image_store import MapImageStore, StoredImage

__all__ = ["RunMissingError", "image_stamp", "nearest_hour", "seconds_to_next_hour_change"]

KEY_ENV = "VIGIE_METEOFRANCE_WIND_API_KEY"
FALLBACK_KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
SWITCH_ENV = "VIGIE_WIND_FIELD"
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")

WCS_HOST = "https://public-api.meteofrance.fr/public"
COVERAGE = "{component}_COMPONENT_OF_WIND__SPECIFIC_HEIGHT_LEVEL_ABOVE_GROUND___{run}"
FORMAT = "application/wmo-grib"
MAX_BYTES = 8_000_000  # one component of the world grid is 1.6 MB
SCALE_MIN_MS = 10.0
SCALE_MAX_MS = 90.0
CREDIT = (
    "Source: Météo-France, forecast models AROME (France) and ARPEGE (Europe, world), wind at 10 m "
    "(https://portail-api.meteofrance.fr, Licence Ouverte 2.0), run dated in the answer; drawn by Vigie at a reduced resolution"
)
NOTE = "A forecast for the hour, not a measure: the wind measured by the stations is GET /v1/stations/wind. Not for safety."


@dataclass(frozen=True)
class Level:
    """One grid of the map: where it is read, how often its model runs, from what zoom the map wants it."""

    id: str
    model: str
    service: str  # ``<api>/1.0/wcs/<service id>`` under ``WCS_HOST``
    cycle_h: int
    delay_h: float  # a run is first asked this long after its time
    max_lead_h: int
    thin: int  # one node out of ``thin`` in each direction
    min_zoom: float
    step_s: int = 3600  # the steps of the time axis: every hour (AROME) or every 3 hours (ARPEGE)
    min_lead_h: int = 0


LEVELS: tuple[Level, ...] = (
    Level("world", "ARPEGE", "arpege/1.0/wcs/MF-NWP-GLOBAL-ARPEGE-025-GLOBE-WCS", 6, 3.5, 54, 2, 0.0, step_s=10800),
    Level("europe", "ARPEGE", "arpege/1.0/wcs/MF-NWP-GLOBAL-ARPEGE-01-EUROPE-WCS", 6, 3.5, 54, 2, 3.0, step_s=10800),
    Level("france", "AROME", "arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS", 3, 2.0, 51, 2, 5.0),
)
LEVEL_IDS = tuple(level.id for level in LEVELS)


def wind_field_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)``: ``VIGIE_METEOFRANCE_WIND_API_KEY``, else ``VIGIE_METEOFRANCE_API_KEY``; ``(None, None)`` when switched off."""
    source = env if env is not None else os.environ
    if (source.get(SWITCH_ENV) or "").strip().lower() in ("0", "false", "no", "off"):
        return None, None
    for var_name in (KEY_ENV, FALLBACK_KEY_ENV):
        raw = (source.get(var_name) or "").strip()
        if not raw:
            continue
        if not _KEY_SHAPE.match(raw):
            return None, f"{var_name} is set but is not shaped as a Météo-France API token: the forecast wind map is off"
        return raw, None
    return None, None


def run_stamp(run: datetime) -> str:
    """A run as the WCS names it in a coverage, e.g. ``2026-11-21T18.00.00Z``."""
    return run.strftime("%Y-%m-%dT%H.%M.%SZ")


# ============================================================================
# Grids
# ============================================================================


@dataclass(frozen=True)
class Grid:
    """One component on a regular grid: rows from north to south, columns from west to east (longitudes in -180..180 or beyond 180
    only for a grid that crosses it), ``nan`` where the model has no value."""

    run: datetime
    valid: datetime
    short_name: str
    north: float
    west: float
    step_lat: float
    step_lon: float
    values: "np.ndarray[Any, Any]"  # float32, (rows, columns)
    whole_world: bool

    @property
    def shape(self) -> tuple[int, int]:
        return (int(self.values.shape[0]), int(self.values.shape[1]))


def decode_component(data: bytes) -> Grid:
    """The one 10 m wind component of a GRIB2 file of the WCS; ``ValueError`` when the file is not that."""
    import eccodes  # imported only when a file is read

    messages = split_messages(data)
    if len(messages) != 1:
        raise ValueError(f"{len(messages)} messages where one component of the wind was expected")
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(messages[0])
        try:
            short_name = str(eccodes.codes_get(handle, "shortName"))
            if short_name not in ("10u", "10v"):
                raise ValueError(f"{short_name} is not a component of the wind at 10 m")
            if eccodes.codes_get(handle, "gridType") != "regular_ll":
                raise ValueError(f"grid {eccodes.codes_get(handle, 'gridType')} is not read")
            ni, nj = int(eccodes.codes_get(handle, "Ni")), int(eccodes.codes_get(handle, "Nj"))
            lat1 = float(eccodes.codes_get(handle, "latitudeOfFirstGridPointInDegrees"))
            lat2 = float(eccodes.codes_get(handle, "latitudeOfLastGridPointInDegrees"))
            lon1 = float(eccodes.codes_get(handle, "longitudeOfFirstGridPointInDegrees"))
            lon2 = float(eccodes.codes_get(handle, "longitudeOfLastGridPointInDegrees"))
            if int(eccodes.codes_get(handle, "iScansNegatively")) != 0 or int(eccodes.codes_get(handle, "jPointsAreConsecutive")) != 0:
                raise ValueError("the grid is not scanned along the parallels from west to east")
            values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64).reshape(nj, ni)
            if bool(eccodes.codes_get(handle, "bitmapPresent")):
                values = np.where(values == float(eccodes.codes_get(handle, "missingValue")), np.nan, values)
            data_date, data_time = int(eccodes.codes_get(handle, "dataDate")), int(eccodes.codes_get(handle, "dataTime"))
            step_units = str(eccodes.codes_get(handle, "stepUnits"))
            end_step = int(eccodes.codes_get(handle, "endStep"))
        finally:
            eccodes.codes_release(handle)
    if step_units not in ("1", "h"):
        raise ValueError(f"steps in unit {step_units} are not read")
    run = datetime(data_date // 10000, data_date // 100 % 100, data_date % 100, data_time // 100, data_time % 100, tzinfo=timezone.utc)
    if lat1 < lat2:  # scanned from south to north: turned so that the first row is the northern one
        values = values[::-1]
        lat1, lat2 = lat2, lat1
    if lon2 < lon1:
        lon2 += 360.0
    step_lat = (lat1 - lat2) / (nj - 1) if nj > 1 else 0.0
    step_lon = (lon2 - lon1) / (ni - 1) if ni > 1 else 0.0
    if step_lat <= 0 or step_lon <= 0:
        raise ValueError("a grid of one row or one column is not read")
    whole_world = abs((lon2 - lon1) + step_lon - 360.0) < step_lon / 2
    if whole_world:
        # 0..359.75: turned to begin at 180 W, so that the columns run from west to east as the map does.
        values, lon1 = _roll_to_dateline(values, lon1, step_lon)
    elif lon1 >= 180.0:
        lon1 -= 360.0
    return Grid(
        run=run,
        valid=run + timedelta(hours=end_step),
        short_name=short_name,
        north=round(lat1, 6),
        west=round(lon1, 6),
        step_lat=round(step_lat, 6),
        step_lon=round(step_lon, 6),
        values=values.astype(np.float32),
        whole_world=whole_world,
    )


def _roll_to_dateline(values: "np.ndarray[Any, Any]", lon1: float, step: float) -> tuple["np.ndarray[Any, Any]", float]:
    """The columns of a whole-world grid turned so that the first one is at or just east of 180 W."""
    first = ((lon1 + 180.0) % 360.0) - 180.0  # the first column, in -180..180
    shift = int(round(((first - (-180.0)) % 360.0) / step))  # columns from 180 W to the first one
    count = values.shape[1]
    start = (count - shift) % count  # the column now at 180 W (or the first one after it)
    rolled = np.roll(values, -start, axis=1)
    west = first + start * step
    west = ((west + 180.0) % 360.0) - 180.0
    return rolled, west


def thin_grid(values: "np.ndarray[Any, Any]", every: int, whole_world: bool) -> "np.ndarray[Any, Any]":
    """One node out of ``every`` in each direction, after a 3 x 3 binomial mean of the nodes that have a value (columns wrap around a
    whole-world grid). ``every`` 1 keeps the grid as it is. A node with no value stays without one."""
    if every <= 1:
        return values.astype(np.float32)
    have = np.isfinite(values)
    filled = np.where(have, values, 0.0).astype(np.float64)
    weight = have.astype(np.float64)

    def smooth(a: "np.ndarray[Any, Any]") -> "np.ndarray[Any, Any]":
        # rows: [1, 2, 1] with the edge row repeated; columns: the same, wrapped around the world when it is whole
        up = np.vstack([a[:1], a[:-1]])
        down = np.vstack([a[1:], a[-1:]])
        a = up + 2 * a + down
        if whole_world:
            left, right = np.roll(a, 1, axis=1), np.roll(a, -1, axis=1)
        else:
            left = np.hstack([a[:, :1], a[:, :-1]])
            right = np.hstack([a[:, 1:], a[:, -1:]])
        return left + 2 * a + right

    total, count = smooth(filled), smooth(weight)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(count > 0, total / np.where(count > 0, count, 1.0), np.nan)
    mean = np.where(have, mean, np.nan)
    return mean[::every, ::every].astype(np.float32)


# ============================================================================
# Images
# ============================================================================


def wind_scale(u: "np.ndarray[Any, Any]", v: "np.ndarray[Any, Any]") -> float:
    """The strongest component of the grid in m/s, rounded up, within ``SCALE_MIN_MS`` and ``SCALE_MAX_MS``."""
    both = np.concatenate([np.abs(u[np.isfinite(u)]), np.abs(v[np.isfinite(v)])])
    strongest = float(both.max()) if both.size else 0.0
    return float(min(SCALE_MAX_MS, max(SCALE_MIN_MS, math.ceil(strongest))))


def to_bytes(values: "np.ndarray[Any, Any]", scale: float) -> "np.ndarray[Any, Any]":
    """``value = (byte - 127.5) / 127.5 * scale``, rounded to the nearest byte (0 where there is no value)."""
    clean = np.where(np.isfinite(values), values, 0.0)
    return np.clip(np.round(clean / scale * 127.5 + 127.5), 0, 255).astype(np.uint8)


def png_rgb(rgb: "np.ndarray[Any, Any]") -> bytes:
    """A PNG (8-bit RGB, no alpha so that a browser gives the bytes back as they are) of ``rgb`` (rows, columns, 3), each row with the
    ``Sub`` filter (the difference with the pixel on the left: a smooth field compresses about a third better)."""
    rows, columns, channels = rgb.shape
    if channels != 3:
        raise ValueError("an image of three channels was expected")
    raw = rgb.astype(np.int16)
    diff = raw.copy()
    diff[:, 1:, :] = raw[:, 1:, :] - raw[:, :-1, :]
    body = np.concatenate([np.ones((rows, 1), np.uint8), (diff % 256).astype(np.uint8).reshape(rows, columns * 3)], axis=1)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", columns, rows, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(body.tobytes(), 9)) + chunk(b"IEND", b"")


@dataclass(frozen=True)
class LevelImage:
    """One grid made into an image, with what a map needs to place and read it."""

    level: Level
    run: datetime
    valid: datetime
    north: float
    west: float
    step_lat: float
    step_lon: float
    width: int
    height: int
    scale_ms: float
    whole_world: bool
    png: bytes
    stamp: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "stamp", image_stamp(self.valid, self.run))

    @property
    def bbox(self) -> tuple[float, float, float, float]:
        """West, south, east, north of the nodes (the centres of the image's pixels)."""
        south = self.north - (self.height - 1) * self.step_lat
        east = self.west + (self.width - 1) * self.step_lon
        return (round(self.west, 4), round(south, 4), round(east, 4), round(self.north, 4))


def make_image(level: Level, u: Grid, v: Grid) -> LevelImage:
    """The image of a grid from its two components (``ValueError`` when they do not match)."""
    if (u.short_name, v.short_name) != ("10u", "10v"):
        raise ValueError("the two components are not the east and north wind")
    if (u.run, u.valid, u.shape, u.north, u.west, u.step_lat, u.step_lon) != (v.run, v.valid, v.shape, v.north, v.west, v.step_lat, v.step_lon):
        raise ValueError("the two components are not on the same grid or not of the same hour")
    tu = thin_grid(u.values, level.thin, u.whole_world)
    tv = thin_grid(v.values, level.thin, u.whole_world)
    scale = wind_scale(tu, tv)
    have = np.isfinite(tu) & np.isfinite(tv)
    rgb = np.stack([to_bytes(tu, scale), to_bytes(tv, scale), np.where(have, 255, 0).astype(np.uint8)], axis=-1)
    return LevelImage(
        level=level,
        run=u.run,
        valid=u.valid,
        north=u.north,
        west=u.west,
        step_lat=round(u.step_lat * level.thin, 6),
        step_lon=round(u.step_lon * level.thin, 6),
        width=int(tu.shape[1]),
        height=int(tu.shape[0]),
        scale_ms=scale,
        whole_world=u.whole_world,
        png=png_rgb(rgb),
    )


def image_meta(image: LevelImage) -> dict[str, Any]:
    """What places an image on the map, written beside its PNG (``MapImageStore``)."""
    return {
        "level": image.level.id,
        "run_utc": int(image.run.timestamp()),
        "valid_utc": int(image.valid.timestamp()),
        "north": image.north,
        "west": image.west,
        "step_lat": image.step_lat,
        "step_lon": image.step_lon,
        "width": image.width,
        "height": image.height,
        "scale_ms": image.scale_ms,
        "whole_world": image.whole_world,
    }


def image_from_stored(stored: StoredImage) -> Optional[LevelImage]:
    """The image a file holds, or ``None`` when the file is not one of a known grid (its stamp, its level, its numbers)."""
    level = next((item for item in LEVELS if item.id == stored.level_id), None)
    meta = stored.meta
    if level is None or meta.get("level") != level.id:
        return None
    try:
        image = LevelImage(
            level=level,
            run=datetime.fromtimestamp(int(meta["run_utc"]), tz=timezone.utc),
            valid=datetime.fromtimestamp(int(meta["valid_utc"]), tz=timezone.utc),
            north=float(meta["north"]),
            west=float(meta["west"]),
            step_lat=float(meta["step_lat"]),
            step_lon=float(meta["step_lon"]),
            width=int(meta["width"]),
            height=int(meta["height"]),
            scale_ms=float(meta["scale_ms"]),
            whole_world=bool(meta["whole_world"]),
            png=stored.png,
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return image if image.stamp == stored.stamp else None




# ============================================================================
# The collector
# ============================================================================


class MeteoFranceWindFieldCollector(HourlyMapCollector):
    """The wind at every step of the time axis from AROME and ARPEGE, as images (see the module and ``map_frames.py``)."""

    kind = "wind"
    levels = LEVELS

    def __init__(
        self,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
        store: Optional[MapImageStore] = None,
        second_way: Optional[SecondWay] = None,
    ) -> None:
        super().__init__(
            provider_id="meteofrance_wind_field",
            name="Météo-France AROME / ARPEGE wind at 10 m (forecast map)",
            api_key=api_key,
            http_client=http_client,
            store=store,
            timeout_seconds=40.0,
            second_way=second_way,
        )

    def targets(self, level: Any, now: float) -> list[datetime]:
        base = nearest_hour(now)
        return hours_of_window(floor_to_step(base, level.step_s), base, level.step_s)

    def candidate_runs(self, level: Any, now: float) -> list[datetime]:
        return cycle_runs(level.cycle_h, level.delay_h, now)

    def can_hold(self, level: Any, run: datetime, valid: datetime) -> bool:
        return level.min_lead_h <= (valid - run).total_seconds() / 3600 <= level.max_lead_h

    def frame_meta(self, frame: Any) -> dict[str, Any]:
        return image_meta(frame)

    def frame_from_stored(self, stored: StoredImage) -> Optional[Any]:
        return image_from_stored(stored)

    async def make_frame(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> LevelImage:
        second_way = self.second_way
        if second_way is not None and level.model == "AROME":  # the packages of data.gouv.fr when the portal fails (ADR 0070)
            return await second_way.make(
                lambda: self._portal_frame(client, level, run, valid),
                lambda: self._packages_frame(client, second_way, level, run, valid),
                self.redact,
                self._note_made_up_failure,
            )
        return await self._portal_frame(client, level, run, valid)

    async def _portal_frame(self, client: httpx.AsyncClient, level: Level, run: datetime, valid: datetime) -> LevelImage:
        u = await self._component(client, level, run, valid, "U")
        v = await self._component(client, level, run, valid, "V")
        return await self._image(level, run, valid, u, v)

    async def _packages_frame(
        self, client: httpx.AsyncClient, second_way: SecondWay, level: Level, run: datetime, valid: datetime
    ) -> LevelImage:
        step = int((valid - run).total_seconds() // 3600)
        grids = []
        for parameter in (WIND_U, WIND_V):
            data = await second_way.packages.message(client, run, parameter, step, step, second_way.tally)
            grids.append(await clock.run_blocking(decode_component, data))
        return await self._image(level, run, valid, grids[0], grids[1])

    async def _image(self, level: Level, run: datetime, valid: datetime, u: Grid, v: Grid) -> LevelImage:
        image = await clock.run_blocking(make_image, level, u, v)
        if image.run != run or image.valid != valid:
            raise ValueError(f"{level.id}: the file is of the run {image.run:%Y-%m-%d %H} UTC at {image.valid:%H} UTC, not the one asked")
        return image

    async def _component(self, client: httpx.AsyncClient, level: Level, run: datetime, valid: datetime, component: str) -> Grid:
        query = [
            ("service", "WCS"),
            ("version", "2.0.1"),
            ("coverageid", COVERAGE.format(component=component, run=run_stamp(run))),
            ("format", FORMAT),
            ("subset", f"time({valid:%Y-%m-%dT%H:%M:%SZ})"),
            ("subset", "height(10)"),
        ]
        url = f"{WCS_HOST}/{level.service}/GetCoverage?{urlencode(query)}"
        await pacer_for(level.service).wait()
        response = await self._get_capped(client, url, max_bytes=MAX_BYTES, headers={"apikey": self._key, "accept": "*/*"})
        if response.status_code in (400, 404):
            raise RunMissingError(f"{level.id}: the run {run_stamp(run)} has not {valid:%d %H} UTC (HTTP {response.status_code})")
        response.raise_for_status()
        return await clock.run_blocking(decode_component, response.content)
