"""Forecast precipitation map overlays (``GET /v1/rain/field``): AROME and ARPEGE 1-hour totals from Météo-France WCS.

**What is read.** Total 1-hour accumulated precipitation at the ground or water surface (``TOTAL_PRECIPITATION__GROUND_OR_WATER_SURFACE___<run>_PT1H``,
GRIB2 ``shortName="tp"``, ``units="kg m**-2"`` = mm over 1 hour = mm/h, ``stepType="accum"`` with ``endStep - startStep == 1``)
from the WCS of Météo-France's API portal (``/public/arome/1.0`` and ``/public/arpege/1.0``, key in the ``apikey`` header only).
Because ``_PT1H`` already provides exact 1-hour accumulations on all three services (measured on 2026-11-22), no step subtraction
is needed: one request yields one forecast hour.

Three grids, from widest to finest (measured on 2026-11-22):

=========  =========================================  ==============================  ================  ====================  =============
level      service                                    area, step                      GRIB2 (1 hour)    RGBA PNG (thin=2)     steps
=========  =========================================  ==============================  ================  ====================  =============
``world``  ``MF-NWP-GLOBAL-ARPEGE-025-GLOBE-WCS``     the globe, 0.25 (1440 x 721)    2.0 MB, ~0.3 s    ~23 KB (721 x 360)    every 3 hours
``europe`` ``MF-NWP-GLOBAL-ARPEGE-01-EUROPE-WCS``     32 W-42 E, 20-72 N, 0.1         0.75 MB, ~0.15 s  ~9 KB  (371 x 260)    every 3 hours
``france`` ``MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS``   12 W-16 E, 37.5-55.4 N, 0.025   1.4 MB, ~0.2 s    ~15 KB (561 x 358)    every hour
=========  =========================================  ==============================  ================  ====================  =============

**The steps** (ADR 0062) are the hours of the one time axis of the map, from 1 hour after the hour nearest to now to 48 hours later:
every hour for AROME, every 3 hours (00, 03, 06 ... UTC) for the two ARPEGE grids. The frames are made by the engine of
``app/collectors/map_frames.py``: in the background, one request at a time spaced out for the portal, kept on disk, and served from
one run per level.

**When the portal fails**, the AROME grid is read from Météo-France's AROME packages on data.gouv.fr for 10 minutes, the same
model, run and grid, giving the same images (``arome_open_data.py``, ADR 0070); the ARPEGE grids have no second way.

**Projection and rendering.** Each grid is rendered to a lightweight 8-bit RGBA PNG whose rows are linearly spaced in Web Mercator
Y (clamped to ±85° latitude for the global grid, wrapping longitude cleanly from -180° to +180°), so a Web Mercator map client
(MapLibre ``type: "image"`` source) places the overlay without latitude distortion. Pixels below 0.1 mm/h or outside the model
domain (AROME bitmap corners) are fully transparent; wet pixels use the exact same 9-class intensity palette as Vigie's radar
mosaics.

Licence: Licence Ouverte 2.0 (Etalab), as the licence documents of the AROME and ARPEGE APIs on the portal say (read on
2026-11-22): reuse, commercial included, with the source and the date of the run named and the data not altered (see ADR 0041).
"""

from __future__ import annotations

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
from app.collectors.arome_open_data import TOTAL_PRECIPITATION, SecondWay
from app.collectors.base import CircuitState, CollectorUnavailableError
from app.collectors.budget import BudgetExhaustedError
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
)
from app.collectors.map_image_store import MapImageStore, StoredImage
from app.collectors.meteofrance_wind_field import FORMAT, WCS_HOST, _roll_to_dateline, run_stamp

KEY_ENV = "VIGIE_METEOFRANCE_RAIN_API_KEY"
FALLBACK_KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
SWITCH_ENV = "VIGIE_RAIN_FIELD"
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")

COVERAGE = "TOTAL_PRECIPITATION__GROUND_OR_WATER_SURFACE___{run}_PT1H"
MAX_BYTES = 8_000_000  # one world GRIB2 is ~2.0 MB
MERCATOR_MAX_LAT = 85.0

NOTE = "A forecast, not a radar measure. One-hour model accumulation (mm/h) from AROME and ARPEGE. Not for safety."
LICENCE = "Licence Ouverte 2.0 (Etalab): name Météo-France and the run, do not alter the data"


@dataclass(frozen=True)
class RainLegendClass:
    """One precipitation intensity class (shared palette with Météo-France radar & PIAF)."""

    min_mm_h: float
    color: str
    alpha: float

    @property
    def rgba(self) -> tuple[int, int, int, int]:
        hex_code = self.color.lstrip("#")
        return (
            int(hex_code[0:2], 16),
            int(hex_code[2:4], 16),
            int(hex_code[4:6], 16),
            round(self.alpha * 255),
        )


RAIN_LEGEND: tuple[RainLegendClass, ...] = (
    RainLegendClass(0.1, "#a6cee3", 0.67),
    RainLegendClass(0.5, "#60a5fa", 0.78),
    RainLegendClass(1.0, "#2563eb", 0.84),
    RainLegendClass(2.0, "#22c55e", 0.88),
    RainLegendClass(4.0, "#facc15", 0.92),
    RainLegendClass(8.0, "#f97316", 0.94),
    RainLegendClass(16.0, "#dc2626", 0.96),
    RainLegendClass(32.0, "#a21caf", 0.98),
    RainLegendClass(64.0, "#581c87", 1.0),
)


@dataclass(frozen=True)
class RainLevel:
    """One precipitation grid: WCS service, run cycle, publication delay, max _PT1H lead, thinning and map zoom."""

    id: str
    model: str
    service: str
    cycle_h: float
    delay_h: float
    max_lead_h: float
    thin: int
    min_zoom: float
    step_s: int = 3600  # the steps of the time axis: every hour (AROME) or every 3 hours (ARPEGE)
    min_lead_h: float = 1  # the first step of a run is the accumulation of its first hour


LEVELS: tuple[RainLevel, ...] = (
    RainLevel("world", "ARPEGE", "arpege/1.0/wcs/MF-NWP-GLOBAL-ARPEGE-025-GLOBE-WCS", 6, 3.5, 48, 2, 0.0, step_s=10800),
    RainLevel("europe", "ARPEGE", "arpege/1.0/wcs/MF-NWP-GLOBAL-ARPEGE-01-EUROPE-WCS", 6, 3.5, 48, 2, 3.0, step_s=10800),
    RainLevel("france", "AROME", "arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS", 3, 2.0, 51, 2, 5.0),
)
LEVEL_IDS = tuple(level.id for level in LEVELS)
FRANCE = LEVELS[-1]


def rain_field_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)``: ``VIGIE_METEOFRANCE_RAIN_API_KEY``, else ``VIGIE_METEOFRANCE_API_KEY``; ``(None, None)`` when off."""
    source = env if env is not None else os.environ
    if (source.get(SWITCH_ENV) or "").strip().lower() in ("0", "false", "no", "off"):
        return None, None
    for var_name in (KEY_ENV, FALLBACK_KEY_ENV):
        raw = (source.get(var_name) or "").strip()
        if not raw:
            continue
        if not _KEY_SHAPE.match(raw):
            return None, f"{var_name} is set but is not shaped as a Météo-France API token: the forecast rain map is off"
        return raw, None
    return None, None


# ============================================================================
# GRIB2 decoding
# ============================================================================


@dataclass(frozen=True)
class ModelGrid:
    """One field of a model on a regular grid: rows north to south, columns west to east, ``nan`` outside the model's domain.
    The 1-hour precipitation in mm/h (``RainGrid``), a quarter-hour total in mm/h, or a cloud cover in %."""

    run: datetime
    valid: datetime
    short_name: str
    north: float
    south: float
    west: float
    east: float
    step_lat: float
    step_lon: float
    values: "np.ndarray[Any, Any]"  # float32, (rows, columns)
    whole_world: bool

    @property
    def shape(self) -> tuple[int, int]:
        return (int(self.values.shape[0]), int(self.values.shape[1]))


RainGrid = ModelGrid


def read_regular_grid(handle: Any) -> tuple["np.ndarray[Any, Any]", float, float, float, float]:
    """The values ``(rows, columns)`` and the first and last latitude and longitude of the open GRIB2 message of a regular
    latitude-longitude grid scanned along the parallels from west to east; ``nan`` where its bitmap says there is no value."""
    import eccodes  # imported lazily when a file is decoded

    if eccodes.codes_get(handle, "gridType") != "regular_ll":
        raise ValueError(f"grid {eccodes.codes_get(handle, 'gridType')} is not read")
    ni, nj = int(eccodes.codes_get(handle, "Ni")), int(eccodes.codes_get(handle, "Nj"))
    lat1 = float(eccodes.codes_get(handle, "latitudeOfFirstGridPointInDegrees"))
    lat2 = float(eccodes.codes_get(handle, "latitudeOfLastGridPointInDegrees"))
    lon1 = float(eccodes.codes_get(handle, "longitudeOfFirstGridPointInDegrees"))
    lon2 = float(eccodes.codes_get(handle, "longitudeOfLastGridPointInDegrees"))
    if int(eccodes.codes_get(handle, "iScansNegatively")) != 0 or int(eccodes.codes_get(handle, "jPointsAreConsecutive")) != 0:
        raise ValueError("the grid is not scanned along parallels from west to east")
    values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64).reshape(nj, ni)
    if bool(eccodes.codes_get(handle, "bitmapPresent")):
        values = np.where(values == float(eccodes.codes_get(handle, "missingValue")), np.nan, values)
    return values, lat1, lat2, lon1, lon2


def run_of(handle: Any) -> datetime:
    """The run of an open GRIB2 message (its data date and time, UTC)."""
    import eccodes

    data_date, data_time = int(eccodes.codes_get(handle, "dataDate")), int(eccodes.codes_get(handle, "dataTime"))
    return datetime(data_date // 10000, data_date // 100 % 100, data_date % 100, data_time // 100, data_time % 100, tzinfo=timezone.utc)


def make_grid(
    run: datetime,
    valid: datetime,
    short_name: str,
    values: "np.ndarray[Any, Any]",
    lat1: float,
    lat2: float,
    lon1: float,
    lon2: float,
) -> ModelGrid:
    """Turn the grid of a message so that the first row is the northern one and the longitudes run from west to east in -180..180."""
    nj, ni = values.shape
    if lat1 < lat2:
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
        values, lon1 = _roll_to_dateline(values, lon1, step_lon)
        lon2 = lon1 + (ni - 1) * step_lon
    elif lon1 >= 180.0:
        lon1 -= 360.0
        lon2 -= 360.0
    return ModelGrid(
        run=run,
        valid=valid,
        short_name=short_name,
        north=round(lat1, 6),
        south=round(lat2, 6),
        west=round(lon1, 6),
        east=round(lon2, 6),
        step_lat=round(step_lat, 6),
        step_lon=round(step_lon, 6),
        values=values.astype(np.float32),
        whole_world=whole_world,
    )


def decode_precipitation(data: bytes) -> RainGrid:
    """Decode one 1-hour total precipitation GRIB2 message from Météo-France WCS; raises ``ValueError`` otherwise."""
    import eccodes  # imported lazily when a file is decoded

    messages = split_messages(data)
    if len(messages) != 1:
        raise ValueError(f"{len(messages)} messages where one precipitation grid was expected")
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(messages[0])
        try:
            short_name = str(eccodes.codes_get(handle, "shortName"))
            if short_name not in ("tp", "apcp"):
                raise ValueError(f"{short_name} is not total precipitation")
            values, lat1, lat2, lon1, lon2 = read_regular_grid(handle)
            run = run_of(handle)
            step_units = str(eccodes.codes_get(handle, "stepUnits"))
            start_step = int(eccodes.codes_get(handle, "startStep"))
            end_step = int(eccodes.codes_get(handle, "endStep"))
        finally:
            eccodes.codes_release(handle)
    if step_units not in ("1", "h"):
        raise ValueError(f"steps in unit {step_units} are not read")
    if end_step - start_step != 1:
        raise ValueError(f"expected a 1-hour accumulation, got {start_step}-{end_step} h")
    return make_grid(run, run + timedelta(hours=end_step), short_name, values, lat1, lat2, lon1, lon2)


def _read_accumulation(data: bytes) -> tuple["np.ndarray[Any, Any]", float, float, float, float, datetime, str, int, int]:
    """The values, the corners, the run, the short name and the steps of one GRIB2 message of total precipitation."""
    import eccodes  # imported lazily when a file is decoded

    messages = split_messages(data)
    if len(messages) != 1:
        raise ValueError(f"{len(messages)} messages where one precipitation grid was expected")
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(messages[0])
        try:
            short_name = str(eccodes.codes_get(handle, "shortName"))
            if short_name not in ("tp", "apcp"):
                raise ValueError(f"{short_name} is not total precipitation")
            values, lat1, lat2, lon1, lon2 = read_regular_grid(handle)
            run = run_of(handle)
            step_units = str(eccodes.codes_get(handle, "stepUnits"))
            start_step = int(eccodes.codes_get(handle, "startStep"))
            end_step = int(eccodes.codes_get(handle, "endStep"))
        finally:
            eccodes.codes_release(handle)
    if step_units not in ("1", "h"):
        raise ValueError(f"steps in unit {step_units} are not read")
    return values, lat1, lat2, lon1, lon2, run, short_name, start_step, end_step


def decode_accumulated_hour(total: bytes, before: Optional[bytes]) -> RainGrid:
    """The precipitation of the hour ending at the step of ``total`` from totals accumulated since the start of the run (the AROME
    packages of data.gouv.fr, ADR 0070): ``total - before`` (``before`` one hour shorter), or ``total`` alone for the first hour. What
    the packing makes a hair below zero is zero. ``ValueError`` when the two messages are not two such totals of one run and grid."""
    values, lat1, lat2, lon1, lon2, run, short_name, start, end = _read_accumulation(total)
    if start != 0 or end < 1:
        raise ValueError(f"expected a total from the start of the run, got {start}-{end} h")
    if before is None:
        if end != 1:
            raise ValueError(f"the total to {end} h needs the one to {end - 1} h")
        hour = values
    else:
        earlier, e_lat1, e_lat2, e_lon1, e_lon2, earlier_run, _name, earlier_start, earlier_end = _read_accumulation(before)
        if (earlier_run, earlier_start, earlier_end) != (run, 0, end - 1) or (e_lat1, e_lat2, e_lon1, e_lon2) != (lat1, lat2, lon1, lon2):
            raise ValueError("the two totals are not of the same run and grid, one hour apart")
        if earlier.shape != values.shape:
            raise ValueError("the two totals are not on the same grid")
        hour = np.maximum(values - earlier, 0.0)
    return make_grid(run, run + timedelta(hours=end), short_name, hour, lat1, lat2, lon1, lon2)


# ============================================================================
# Web Mercator RGBA PNG rendering
# ============================================================================


def _mercator_y(lat_deg: "np.ndarray[Any, Any] | float") -> Any:
    rad = np.radians(lat_deg)
    return np.log(np.tan(np.pi / 4.0 + rad / 2.0))


def _inv_mercator_y(y: "np.ndarray[Any, Any]") -> "np.ndarray[Any, Any]":
    return np.degrees(2.0 * np.arctan(np.exp(y)) - np.pi / 2.0)


def png_rgba(rgba: "np.ndarray[Any, Any]") -> bytes:
    """Encode an 8-bit RGBA array ``(rows, columns, 4)`` as a PNG (zero Pillow dependency)."""
    rows, columns, channels = rgba.shape
    if channels != 4:
        raise ValueError("an image of four RGBA channels was expected")
    body = np.concatenate([np.zeros((rows, 1), np.uint8), rgba.astype(np.uint8).reshape(rows, columns * 4)], axis=1)

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", columns, rows, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(body.tobytes(), 6)) + chunk(b"IEND", b"")


def colorize_rain(values: "np.ndarray[Any, Any]") -> "np.ndarray[Any, Any]":
    """Map mm/h values ``(rows, columns)`` to ``(rows, columns, 4)`` uint8 RGBA; dry (<0.1) and NaN are transparent."""
    rgba = np.zeros((values.shape[0], values.shape[1], 4), dtype=np.uint8)
    valid = np.isfinite(values)
    for entry in RAIN_LEGEND:
        mask = valid & (values >= entry.min_mm_h)
        rgba[mask] = entry.rgba
    return rgba


@dataclass(frozen=True)
class RainFrameImage:
    """One rendered RGBA forecast precipitation overlay."""

    level: RainLevel
    run: datetime
    valid: datetime
    bounds: tuple[float, float, float, float]  # west, south, east, north
    width: int
    height: int
    png: bytes
    stamp: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "stamp", image_stamp(self.valid, self.run, minutes=self.level.step_s < 3600))


def mercator_sample(grid: ModelGrid, thin: int) -> tuple["np.ndarray[Any, Any]", tuple[float, float, float, float]]:
    """The values of a grid on rows linearly spaced in Web Mercator Y (one column out of ``thin``), and the box ``(west, south, east,
    north)`` the image covers: latitudes clamped to +-85 degrees, a whole-world grid closed from -180 to +180."""
    nj, _ = grid.shape
    thin = max(1, thin)
    m_north = min(grid.north, MERCATOR_MAX_LAT)
    m_south = max(grid.south, -MERCATOR_MAX_LAT)
    if m_north <= m_south:
        raise ValueError("grid lies outside Web Mercator latitude bounds")

    cols = grid.values[:, ::thin]
    if grid.whole_world:
        # Append column 0 at the right edge so the global overlay wraps seamlessly from -180 to +180.
        cols = np.concatenate([cols, cols[:, :1]], axis=1)
        west, east = -180.0, 180.0
    else:
        west = round(grid.west, 4)
        east = round(grid.west + (cols.shape[1] - 1) * grid.step_lon * thin, 4)

    out_h = max(2, int(round(nj / thin)))
    ys = np.linspace(float(_mercator_y(m_north)), float(_mercator_y(m_south)), out_h)
    lats = _inv_mercator_y(ys)
    row_i = np.clip(np.round((grid.north - lats) / grid.step_lat).astype(np.int32), 0, nj - 1)
    return cols[row_i, :], (west, round(m_south, 4), east, round(m_north, 4))


def make_rain_image(level: RainLevel, grid: RainGrid) -> RainFrameImage:
    """Project a decoded 1-hour precipitation grid onto Web Mercator rows and render a lightweight RGBA PNG."""
    sampled, bounds = mercator_sample(grid, level.thin)
    return RainFrameImage(
        level=level,
        run=grid.run,
        valid=grid.valid,
        bounds=bounds,
        width=int(sampled.shape[1]),
        height=int(sampled.shape[0]),
        png=png_rgba(colorize_rain(sampled)),
    )


def frame_meta(frame: RainFrameImage) -> dict[str, Any]:
    """What places a frame on the map, written beside its PNG (``MapImageStore``)."""
    return {
        "level": frame.level.id,
        "run_utc": int(frame.run.timestamp()),
        "valid_utc": int(frame.valid.timestamp()),
        "bounds": list(frame.bounds),
        "width": frame.width,
        "height": frame.height,
    }


def frame_from_stored(stored: StoredImage, levels: tuple[RainLevel, ...] = LEVELS) -> Optional[RainFrameImage]:
    """The frame a file holds, or ``None`` when the file is not one of a known grid (its stamp, its level, its numbers)."""
    level = next((item for item in levels if item.id == stored.level_id), None)
    meta = stored.meta
    if level is None or meta.get("level") != level.id:
        return None
    try:
        bounds = tuple(float(value) for value in meta["bounds"])
        if len(bounds) != 4:
            return None
        frame = RainFrameImage(
            level=level,
            run=datetime.fromtimestamp(int(meta["run_utc"]), tz=timezone.utc),
            valid=datetime.fromtimestamp(int(meta["valid_utc"]), tz=timezone.utc),
            bounds=(bounds[0], bounds[1], bounds[2], bounds[3]),
            width=int(meta["width"]),
            height=int(meta["height"]),
            png=stored.png,
        )
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return frame if frame.stamp == stored.stamp else None


# ============================================================================
# Collector
# ============================================================================


class MeteoFranceRainFieldCollector(HourlyMapCollector):
    """Global, Europe and France forecast rain overlays from Météo-France AROME/ARPEGE WCS, at every step of the time axis."""

    kind = "rain"
    levels = LEVELS

    def __init__(
        self,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
        store: Optional[MapImageStore] = None,
        second_way: Optional[SecondWay] = None,
    ) -> None:
        super().__init__(
            provider_id="meteofrance_rain_field",
            name="Météo-France AROME / ARPEGE precipitation (forecast map)",
            api_key=api_key,
            http_client=http_client,
            store=store,
            timeout_seconds=45.0,
            second_way=second_way,
        )

    def targets(self, level: Any, now: float) -> list[datetime]:
        base = nearest_hour(now)
        # From the step at or before base + 1 h: hourly over France that is base + 1 h; every 3 hours elsewhere it is the step that
        # holds "now" (the one in progress), without which the map had no image of the current time for two hours out of three.
        return hours_of_window(floor_to_step(base + timedelta(hours=1), level.step_s), base, level.step_s)

    def candidate_runs(self, level: Any, now: float) -> list[datetime]:
        return cycle_runs(level.cycle_h, level.delay_h, now)

    def can_hold(self, level: Any, run: datetime, valid: datetime) -> bool:
        return level.min_lead_h <= (valid - run).total_seconds() / 3600 <= level.max_lead_h

    def frame_meta(self, frame: Any) -> dict[str, Any]:
        return frame_meta(frame)

    def frame_from_stored(self, stored: StoredImage) -> Optional[Any]:
        return frame_from_stored(stored)

    async def make_frame(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> RainFrameImage:
        second_way = self.second_way
        if second_way is not None and level.model == "AROME":  # the packages of data.gouv.fr when the portal fails (ADR 0070)
            return await second_way.make(
                lambda: self._portal_frame(client, level, run, valid),
                lambda: self._packages_frame(client, second_way, level, run, valid),
                self.redact,
                self._note_made_up_failure,
            )
        return await self._portal_frame(client, level, run, valid)

    async def _packages_frame(
        self, client: httpx.AsyncClient, second_way: SecondWay, level: RainLevel, run: datetime, valid: datetime
    ) -> RainFrameImage:
        step = int((valid - run).total_seconds() // 3600)
        total = await second_way.packages.message(client, run, TOTAL_PRECIPITATION, 0, step, second_way.tally)
        before = None
        if step > 1:
            before = await second_way.packages.message(client, run, TOTAL_PRECIPITATION, 0, step - 1, second_way.tally)
        grid = await clock.run_blocking(decode_accumulated_hour, total, before)
        return await self._image(level, run, valid, grid)

    async def hour_over_france(self, run: datetime, valid: datetime) -> RainGrid:
        """The rain of the hour ending at ``valid`` in a run of AROME, from the portal, for a calculation: the frames of the map stay as they are, and a failure does
        not count towards opening its circuit. One circuit that waited for a try (``HALF_OPEN``) is opened again when the try is this one and fails.

        ``RunMissingError`` when the run does not have it (yet); ``CollectorUnavailableError``, and nothing sent, while the circuit is open."""
        if not self._can_attempt_network("field"):
            raise CollectorUnavailableError("circuit breaker open")
        self.reads_total += 1  # a read outside ``_upstream``: counted here for the history (ADR 0069)
        try:
            return await self._portal_grid(self._http_client(), FRANCE, run, valid)
        except RunMissingError:
            raise
        except BudgetExhaustedError:
            self.budget_refusals += 1
            raise
        except Exception as exc:
            waited_for_a_try = self.circuit_state == CircuitState.HALF_OPEN
            note = self._note_failure if waited_for_a_try else self._note_made_up_failure
            note(f"{type(exc).__name__}: {exc}")
            raise

    async def _portal_frame(self, client: httpx.AsyncClient, level: RainLevel, run: datetime, valid: datetime) -> RainFrameImage:
        return await self._image(level, run, valid, await self._portal_grid(client, level, run, valid))

    async def _portal_grid(self, client: httpx.AsyncClient, level: RainLevel, run: datetime, valid: datetime) -> RainGrid:
        query = [
            ("service", "WCS"),
            ("version", "2.0.1"),
            ("coverageid", COVERAGE.format(run=run_stamp(run))),
            ("format", FORMAT),
            ("subset", f"time({valid:%Y-%m-%dT%H:%M:%SZ})"),
        ]
        url = f"{WCS_HOST}/{level.service}/GetCoverage?{urlencode(query)}"
        await pacer_for(level.service).wait()
        response = await self._get_capped(client, url, max_bytes=MAX_BYTES, headers={"apikey": self._key, "accept": "*/*"})
        if response.status_code in (400, 404):
            raise RunMissingError(f"{level.id}: run {run_stamp(run)} lacks {valid:%Y-%m-%d %H} UTC (HTTP {response.status_code})")
        response.raise_for_status()
        grid = await clock.run_blocking(decode_precipitation, response.content)
        self._check_hour(level, run, valid, grid)
        return grid

    @staticmethod
    def _check_hour(level: RainLevel, run: datetime, valid: datetime, grid: RainGrid) -> None:
        if grid.run != run or grid.valid != valid:
            raise ValueError(
                f"{level.id}: the file is of run {grid.run:%Y-%m-%d %H} UTC valid {grid.valid:%Y-%m-%d %H} UTC, not the one asked"
            )

    async def _image(self, level: RainLevel, run: datetime, valid: datetime, grid: RainGrid) -> RainFrameImage:
        self._check_hour(level, run, valid, grid)
        return await clock.run_blocking(make_rain_image, level, grid)
