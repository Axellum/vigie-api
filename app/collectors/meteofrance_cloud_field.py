"""The forecast clouds for a map (``GET /v1/cloud/field``): AROME's low, medium and high cloud cover, as one image per hour (ADR 0062).

**What is read.** The cloud cover of the three layers of the atmosphere, in percent (0 to 100), at the ground-or-water surface level
of AROME's output, from the WCS of Météo-France's API portal (``/public/arome/1.0``, the key in the ``apikey`` header only):

* ``LOW_CLOUD_COVER__GROUND_OR_WATER_SURFACE___<run>`` (GRIB2 ``shortName="lcc"``, ``units="%"``),
* ``MEDIUM_CLOUD_COVER__GROUND_OR_WATER_SURFACE___<run>`` (``mcc``),
* ``HIGH_CLOUD_COVER__GROUND_OR_WATER_SURFACE___<run>`` (``hcc``),

instants (``stepType="instant"``) of every hour from +1 to +51 hours of a run, on AROME's grid of France (12 W-16 E, 37.5-55.4 N, 0.025
degree, 1121 x 717 points, 0.77 MB a message, about 0.3 s a request, measured on 2026-11-29). A request answers one step of one layer: one hour is three requests. The values go a little outside 0-100 (up to 100.003 measured),
and are clamped. How the model defines the three layers (the pressure limits) is not read here: the credit says "low, medium and high
cloud cover of the model" and no more.

**Only AROME over France, for now.** The cloud cover of ARPEGE (Europe, the world) is in the same portal and could be added as the
rain and the wind have it; the map would then show clouds outside France. It is left out of this lot: it would add three requests a
step of a grid, and the site has not yet drawn the France layers (ADR 0062).

**What is served.** Data, not a drawing: one RGBA PNG per hour whose red is the low cloud cover, green the medium and blue the high
one (``value_percent = byte / 255 * 100``) and whose alpha is 255 where the model has a value and 0 outside its domain. The rows are
linearly spaced in Web Mercator Y, as the rain overlays are, every second node (0.05 degree, 561 x 358): a Web Mercator map
(MapLibre ``type: "image"``) places it without latitude distortion. The site draws the three layers (colour, texture, opacity).
A browser that decodes the PNG to read the numbers gets them exactly where the alpha is 255.

**When the portal fails**, the AROME grid is read from Météo-France's AROME packages on data.gouv.fr for 10 minutes, the same
model, run and grid, giving the same images (``arome_open_data.py``, ADR 0070).

A forecast of a model, not an observation of the sky (no satellite image is read), not a weather warning. Not for safety.

Licence: Licence Ouverte 2.0 (Etalab), as the licence document of the AROME API on the portal says (read on 2026-11-22 and
2026-11-29): reuse, commercial included, with the source and the date of the run named and the data not altered; Vigie serves
every second node in a Web Mercator image and says so in the credit.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
import numpy as np

from app import clock
from app.collectors.arome_open_data import HIGH_CLOUDS, LOW_CLOUDS, MEDIUM_CLOUDS, SecondWay
from app.collectors.grib import DECODE_LOCK, split_messages
from app.collectors.map_frames import (
    HourlyMapCollector,
    RunMissingError,
    cycle_runs,
    hours_of_window,
    image_stamp,
    nearest_hour,
    pacer_for,
)
from app.collectors.map_image_store import MapImageStore, StoredImage
from app.collectors.meteofrance_rain_field import (
    ModelGrid,
    make_grid,
    mercator_sample,
    png_rgba,
    read_regular_grid,
    run_of,
)
from app.collectors.meteofrance_wind_field import FORMAT, WCS_HOST, run_stamp

KEY_ENV = "VIGIE_METEOFRANCE_CLOUD_API_KEY"
FALLBACK_KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
SWITCH_ENV = "VIGIE_CLOUD_FIELD"
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")

MAX_BYTES = 4_000_000  # one grid of France is 0.77 MB
LAYERS: tuple[tuple[str, str, str], ...] = (
    ("low", "lcc", "LOW_CLOUD_COVER__GROUND_OR_WATER_SURFACE___{run}"),
    ("medium", "mcc", "MEDIUM_CLOUD_COVER__GROUND_OR_WATER_SURFACE___{run}"),
    ("high", "hcc", "HIGH_CLOUD_COVER__GROUND_OR_WATER_SURFACE___{run}"),
)
NOTE = (
    "A forecast of the AROME model, not an observation of the sky and not a warning: the cloud cover of the low, medium and high layers "
    "in percent. Red is the low layer, green the medium one, blue the high one (value = byte / 255 * 100), alpha 255 where the model has "
    "a value. Not for safety."
)
LICENCE = "Licence Ouverte 2.0 (Etalab): name Météo-France and the run, do not alter the data"


@dataclass(frozen=True)
class CloudLevel:
    """One grid of the cloud map: where it is read, how often its model runs, from what zoom the map wants it."""

    id: str
    model: str
    service: str
    cycle_h: float
    delay_h: float
    max_lead_h: float
    thin: int
    min_zoom: float
    step_s: int = 3600
    min_lead_h: float = 1


LEVELS: tuple[CloudLevel, ...] = (CloudLevel("france", "AROME", "arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS", 3, 2.0, 51, 2, 5.0),)
LEVEL_IDS = tuple(level.id for level in LEVELS)


def cloud_field_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)``: ``VIGIE_METEOFRANCE_CLOUD_API_KEY``, else ``VIGIE_METEOFRANCE_API_KEY``; ``(None, None)`` when switched off."""
    source = env if env is not None else os.environ
    if (source.get(SWITCH_ENV) or "").strip().lower() in ("0", "false", "no", "off"):
        return None, None
    for var_name in (KEY_ENV, FALLBACK_KEY_ENV):
        raw = (source.get(var_name) or "").strip()
        if not raw:
            continue
        if not _KEY_SHAPE.match(raw):
            return None, f"{var_name} is set but is not shaped as a Météo-France API token: the forecast cloud map is off"
        return raw, None
    return None, None


# ============================================================================
# Decoding and image
# ============================================================================


def decode_cloud(data: bytes, expected: str) -> ModelGrid:
    """Decode one cloud-cover GRIB2 message (``expected`` is its short name: ``lcc``, ``mcc`` or ``hcc``); ``ValueError`` otherwise."""
    import eccodes  # imported lazily when a file is decoded

    messages = split_messages(data)
    if len(messages) != 1:
        raise ValueError(f"{len(messages)} messages where one cloud cover grid was expected")
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(messages[0])
        try:
            short_name = str(eccodes.codes_get(handle, "shortName"))
            if short_name != expected:
                raise ValueError(f"{short_name} is not the cloud cover {expected}")
            values, lat1, lat2, lon1, lon2 = read_regular_grid(handle)
            run = run_of(handle)
            step_units = str(eccodes.codes_get(handle, "stepUnits"))
            end_step = int(eccodes.codes_get(handle, "endStep"))
        finally:
            eccodes.codes_release(handle)
    if step_units not in ("1", "h"):
        raise ValueError(f"steps in unit {step_units} are not read")
    return make_grid(run, run + timedelta(hours=end_step), short_name, values, lat1, lat2, lon1, lon2)


def colorize_cloud(low: "np.ndarray[Any, Any]", medium: "np.ndarray[Any, Any]", high: "np.ndarray[Any, Any]") -> "np.ndarray[Any, Any]":
    """``(rows, columns, 4)`` uint8: red, green, blue the low, medium and high cover (0-100 % on 0-255), alpha 255 where all three have
    a value and 0 elsewhere."""
    have = np.isfinite(low) & np.isfinite(medium) & np.isfinite(high)
    rgba = np.zeros((low.shape[0], low.shape[1], 4), dtype=np.uint8)
    for index, layer in enumerate((low, medium, high)):
        clean = np.where(np.isfinite(layer), layer, 0.0)
        rgba[..., index] = np.where(have, np.clip(np.round(clean / 100.0 * 255.0), 0, 255), 0).astype(np.uint8)
    rgba[..., 3] = np.where(have, 255, 0).astype(np.uint8)
    return rgba


@dataclass(frozen=True)
class CloudFrameImage:
    """One rendered cloud-cover image: low, medium and high in red, green and blue."""

    level: CloudLevel
    run: datetime
    valid: datetime
    bounds: tuple[float, float, float, float]  # west, south, east, north
    width: int
    height: int
    png: bytes
    stamp: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "stamp", image_stamp(self.valid, self.run))


def make_cloud_image(level: CloudLevel, low: ModelGrid, medium: ModelGrid, high: ModelGrid) -> CloudFrameImage:
    """The image of three layers on the same grid and the same step (``ValueError`` when they are not)."""
    keys = {(g.run, g.valid, g.shape, g.north, g.west, g.step_lat, g.step_lon) for g in (low, medium, high)}
    if (low.short_name, medium.short_name, high.short_name) != ("lcc", "mcc", "hcc") or len(keys) != 1:
        raise ValueError("the three layers are not on the same grid or not of the same step")
    sampled = [mercator_sample(g, level.thin) for g in (low, medium, high)]
    bounds = sampled[0][1]
    rgba = colorize_cloud(sampled[0][0], sampled[1][0], sampled[2][0])
    return CloudFrameImage(
        level=level,
        run=low.run,
        valid=low.valid,
        bounds=bounds,
        width=int(rgba.shape[1]),
        height=int(rgba.shape[0]),
        png=png_rgba(rgba),
    )


def frame_meta(frame: CloudFrameImage) -> dict[str, Any]:
    """What places a frame on the map, written beside its PNG (``MapImageStore``)."""
    return {
        "level": frame.level.id,
        "run_utc": int(frame.run.timestamp()),
        "valid_utc": int(frame.valid.timestamp()),
        "bounds": list(frame.bounds),
        "width": frame.width,
        "height": frame.height,
    }


def frame_from_stored(stored: StoredImage) -> Optional[CloudFrameImage]:
    """The frame a file holds, or ``None`` when the file is not one of a known grid (its stamp, its level, its numbers)."""
    level = next((item for item in LEVELS if item.id == stored.level_id), None)
    meta = stored.meta
    if level is None or meta.get("level") != level.id:
        return None
    try:
        bounds = tuple(float(value) for value in meta["bounds"])
        if len(bounds) != 4:
            return None
        frame = CloudFrameImage(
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


class MeteoFranceCloudFieldCollector(HourlyMapCollector):
    """The cloud cover of AROME over France at every hour of the time axis, as images (see the module and ``map_frames.py``)."""

    kind = "cloud"
    levels = LEVELS

    def __init__(
        self,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
        store: Optional[MapImageStore] = None,
        second_way: Optional[SecondWay] = None,
    ) -> None:
        super().__init__(
            provider_id="meteofrance_cloud_field",
            name="Météo-France AROME low, medium and high cloud cover (forecast map)",
            api_key=api_key,
            http_client=http_client,
            store=store,
            timeout_seconds=45.0,
            second_way=second_way,
        )

    def targets(self, level: Any, now: float) -> list[datetime]:
        base = nearest_hour(now)
        return hours_of_window(base, base, level.step_s)

    def candidate_runs(self, level: Any, now: float) -> list[datetime]:
        return cycle_runs(level.cycle_h, level.delay_h, now)

    def can_hold(self, level: Any, run: datetime, valid: datetime) -> bool:
        return level.min_lead_h <= (valid - run).total_seconds() / 3600 <= level.max_lead_h

    def frame_meta(self, frame: Any) -> dict[str, Any]:
        return frame_meta(frame)

    def frame_from_stored(self, stored: StoredImage) -> Optional[Any]:
        return frame_from_stored(stored)

    async def make_frame(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> CloudFrameImage:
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
        self, client: httpx.AsyncClient, second_way: SecondWay, level: CloudLevel, run: datetime, valid: datetime
    ) -> CloudFrameImage:
        step = int((valid - run).total_seconds() // 3600)
        grids: list[ModelGrid] = []
        for (_name, short_name, _coverage), parameter in zip(LAYERS, (LOW_CLOUDS, MEDIUM_CLOUDS, HIGH_CLOUDS), strict=True):
            data = await second_way.packages.message(client, run, parameter, step, step, second_way.tally)
            grids.append(await clock.run_blocking(decode_cloud, data, short_name))
        return await self._image(level, run, valid, grids)

    async def _portal_frame(self, client: httpx.AsyncClient, level: CloudLevel, run: datetime, valid: datetime) -> CloudFrameImage:
        grids: list[ModelGrid] = []
        for _name, short_name, coverage in LAYERS:
            query = [
                ("service", "WCS"),
                ("version", "2.0.1"),
                ("coverageid", coverage.format(run=run_stamp(run))),
                ("format", FORMAT),
                ("subset", f"time({valid:%Y-%m-%dT%H:%M:%SZ})"),
            ]
            url = f"{WCS_HOST}/{level.service}/GetCoverage?{urlencode(query)}"
            await pacer_for(level.service).wait()
            response = await self._get_capped(client, url, max_bytes=MAX_BYTES, headers={"apikey": self._key, "accept": "*/*"})
            if response.status_code in (400, 404):
                raise RunMissingError(f"{level.id}: run {run_stamp(run)} lacks {valid:%Y-%m-%d %H} UTC (HTTP {response.status_code})")
            response.raise_for_status()
            grids.append(await clock.run_blocking(decode_cloud, response.content, short_name))
        return await self._image(level, run, valid, grids)

    async def _image(self, level: CloudLevel, run: datetime, valid: datetime, grids: list[ModelGrid]) -> CloudFrameImage:
        if any(grid.run != run or grid.valid != valid for grid in grids):
            raise ValueError(f"{level.id}: a file is not of the run {run:%Y-%m-%d %H} UTC valid {valid:%Y-%m-%d %H} UTC")
        return await clock.run_blocking(make_cloud_image, level, grids[0], grids[1], grids[2])
