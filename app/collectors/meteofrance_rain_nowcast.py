"""The rain of the next six hours every quarter of an hour, for the map (``nowcast`` of ``GET /v1/rain/field``): AROME-PI of Météo-France (ADR 0062).

**What is read.** AROME-PI, the immediate-forecast model of Météo-France (a run every hour, published about 20 minutes after its hour,
steps of 15 minutes up to +6 hours, a grid of 0.01 degree), total precipitation of the last 15 minutes
(``TOTAL_PRECIPITATION__GROUND_OR_WATER_SURFACE___<run>_PT15M``, ``units="kg m**-2"`` = mm, ``stepType="accum"``, a period of 15 minutes
ending at the step), from the WCS of the API portal (``/public/aromepi/1.0``, the key in the ``apikey`` header only). The
WCS answers one step per request and takes the step as seconds since the run (``time(5400)`` is 01:30 after the run); a range of time is
refused. The box asked is the one of the vigie-meteo gateway (``long(-6,10.5)``, ``lat(41,51.5)``: metropolitan France and Corsica; beyond it the
full map holds a mask that the decoder refuses): 1651 x 1051 points, 3.5 MB a message, about 0.7 s a request (measured on 2026-11-29).

**The gateway first, the portal when it cannot answer.** The vigie-meteo gateway already downloads this very product for its point
forecast (``GET /v1/shortterm``) and keeps each complete run as blocks of 0.04 degree, the 15-minute total being the mean of the block,
as below. With ``VIGIE_METEO_GATEWAY_URL`` set, a step is read from its ``GET /v1/shortterm/grid?run=<unix seconds>&step=<1..24>``
(16-bit floats, rows from the south, compressed): no request to the portal, no pacing. The gateway keeps a run only once it is whole
(a few minutes after it is published): until then it answers 404 with the runs it holds in ``X-Aromepi-Runs``, and the step waits as a
step not yet published does (the older run serves meanwhile). Any other failure of the gateway (no answer, an error, an answer that is
not the grid, a 404 without that header: a gateway without the route) sends the step to the portal, as without a gateway: the portal's
WCS is then read **for the steps that are still to come** (about 22 of the 24 of a run) and **only while a visitor asked for the map**,
paced at 12 requests a minute, sharing the 50 a minute of the AROME-PI API with the gateway's own reading. ``gateway_frames`` and
``portal_frames`` count the steps made each way, ``last_gateway_error`` says why the gateway was not used last.

**What is served.** The same overlay as the one-hour rain (``meteofrance_rain_field.py``): a Web Mercator RGBA PNG, in the same nine classes of
**mm/h**, so one legend serves both. A total of 15 minutes is multiplied by 4 to be an hourly rate. Each block of 4 x 4 points
(0.04 degree, about 4.4 x 2.9 km) is averaged, as the gateway does for a quantity. The image is 413 x 263 pixels.

A forecast, not a radar measure: the radar of the first hour is the PIAF mosaic (``GET /v1/radar/observed/...``).

Licence: Licence Ouverte 2.0 (Etalab), as for the other Météo-France models of the portal (ADR 0041): the source and the date of the run
are named, the data are not altered (the 15-minute total expressed as an hourly rate and averaged on blocks, said in the credit).
"""

from __future__ import annotations

import base64
import os
import re
import zlib
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
import numpy as np

from app import clock
from app.collectors.grib import DECODE_LOCK, split_messages
from app.collectors.map_frames import (
    HourlyMapCollector,
    RunMissingError,
    ceil_to_step,
    cycle_runs,
    pacer_for,
    steps_between,
)
from app.collectors.map_image_store import MapImageStore, StoredImage
from app.collectors.meteofrance_rain_field import (
    ModelGrid,
    RainFrameImage,
    RainLevel,
    frame_from_stored,
    frame_meta,
    make_grid,
    make_rain_image,
    read_regular_grid,
    run_of,
)
from app.collectors.meteofrance_wind_field import FORMAT, WCS_HOST, run_stamp

KEY_ENV = "VIGIE_METEOFRANCE_RAIN_API_KEY"
FALLBACK_KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
SWITCH_ENV = "VIGIE_RAIN_NOWCAST"
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")

COVERAGE = "TOTAL_PRECIPITATION__GROUND_OR_WATER_SURFACE___{run}_PT15M"
BBOX = ("long(-6,10.5)", "lat(41,51.5)")
MAX_BYTES = 8_000_000  # one grid of France and Corsica is 3.5 MB
STEP_S = 900
HORIZON_H = 6
POOL = 4  # points of 0.01 degree averaged in each direction
NOTE = (
    "A forecast, not a radar measure: the rain forecast by AROME-PI every 15 minutes, expressed in mm/h (the total of 15 minutes times 4), "
    "from the next quarter of an hour to 6 hours. Not for safety."
)
LICENCE = "Licence Ouverte 2.0 (Etalab): name Météo-France and the run, do not alter the data"

LEVEL = RainLevel(
    "france_pi",
    "AROME-PI",
    "aromepi/1.0/wcs/MF-NWP-HIGHRES-AROMEPI-001-FRANCE-WCS",
    cycle_h=1,
    delay_h=20 / 60,
    max_lead_h=HORIZON_H,
    thin=1,  # the grid is averaged on blocks (``POOL``) before the image
    min_zoom=5.0,
    step_s=STEP_S,
    min_lead_h=STEP_S / 3600,
)
LEVELS: tuple[RainLevel, ...] = (LEVEL,)


def nowcast_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)``: ``VIGIE_METEOFRANCE_RAIN_API_KEY``, else ``VIGIE_METEOFRANCE_API_KEY``; ``(None, None)`` when switched off
    (``VIGIE_RAIN_NOWCAST=0``, or ``VIGIE_RAIN_FIELD=0`` which switches the whole rain map off)."""
    source = env if env is not None else os.environ
    for switch in (SWITCH_ENV, "VIGIE_RAIN_FIELD"):
        if (source.get(switch) or "").strip().lower() in ("0", "false", "no", "off"):
            return None, None
    for var_name in (KEY_ENV, FALLBACK_KEY_ENV):
        raw = (source.get(var_name) or "").strip()
        if not raw:
            continue
        if not _KEY_SHAPE.match(raw):
            return None, f"{var_name} is set but is not shaped as a Météo-France API token: the quarter-hour rain map is off"
        return raw, None
    return None, None


def decode_quarter_hour(data: bytes) -> ModelGrid:
    """Decode one AROME-PI 15-minute total precipitation GRIB2 message (mm, as read); ``ValueError`` otherwise."""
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
            if int(eccodes.codes_get(handle, "indicatorOfUnitForTimeRange")) != 0 or int(eccodes.codes_get(handle, "lengthOfTimeRange")) != 15:
                raise ValueError("expected an accumulation over 15 minutes")
            values, lat1, lat2, lon1, lon2 = read_regular_grid(handle)
            run = run_of(handle)
            vdate, vtime = int(eccodes.codes_get(handle, "validityDate")), int(eccodes.codes_get(handle, "validityTime"))
        finally:
            eccodes.codes_release(handle)
    valid = datetime(vdate // 10000, vdate // 100 % 100, vdate % 100, vtime // 100, vtime % 100, tzinfo=timezone.utc)
    return make_grid(run, valid, short_name, values, lat1, lat2, lon1, lon2)


def pooled_rate(grid: ModelGrid) -> ModelGrid:
    """The grid as an hourly rate (mm of 15 minutes times 4), each block of ``POOL`` x ``POOL`` points averaged (the edges repeated)."""
    values = grid.values.astype(np.float64)
    nj, ni = values.shape
    padded = np.pad(values, ((0, -nj % POOL), (0, -ni % POOL)), mode="edge")
    blocks = padded.reshape(padded.shape[0] // POOL, POOL, padded.shape[1] // POOL, POOL)
    rate = blocks.mean(axis=(1, 3)) * 4.0
    north = grid.north - (POOL - 1) / 2 * grid.step_lat  # the centre of the first block
    west = grid.west + (POOL - 1) / 2 * grid.step_lon
    return ModelGrid(
        run=grid.run,
        valid=grid.valid,
        short_name=grid.short_name,
        north=round(north, 6),
        south=round(north - (rate.shape[0] - 1) * grid.step_lat * POOL, 6),
        west=round(west, 6),
        east=round(west + (rate.shape[1] - 1) * grid.step_lon * POOL, 6),
        step_lat=round(grid.step_lat * POOL, 6),
        step_lon=round(grid.step_lon * POOL, 6),
        values=rate.astype(np.float32),
        whole_world=False,
    )


def make_nowcast_image(grid: ModelGrid) -> RainFrameImage:
    """The overlay of a quarter of an hour: the grid as an hourly rate, averaged on blocks, then the rain colours."""
    return make_rain_image(LEVEL, pooled_rate(grid))


GATEWAY_ROUTE = "/v1/shortterm/grid"
GATEWAY_RUNS_HEADER = "x-aromepi-runs"
GATEWAY_MAX_BYTES = 2_000_000  # one step is about 220 KB of 16-bit floats before compression
GATEWAY_TIMEOUT_S = 10.0
_MAX_SIDE = 4000


class GatewayGridError(ValueError):
    """The gateway's answer is not a grid of this run and step."""


def grid_from_gateway(body: Mapping[str, Any], run: datetime, valid: datetime) -> ModelGrid:
    """The 15-minute total of one step from the gateway's ``/v1/shortterm/grid`` answer, as an hourly rate on its 0.04-degree blocks,
    first row the northern one; ``GatewayGridError`` when the answer is not that."""
    try:
        got_run = datetime.fromisoformat(str(body["run"]).replace("Z", "+00:00"))
        got_valid = datetime.fromisoformat(str(body["valid"]).replace("Z", "+00:00"))
        rows, cols = int(body["rows"]), int(body["cols"])
        south, west = float(body["south"]), float(body["west"])
        dlat, dlon = float(body["dlat"]), float(body["dlon"])
        form = (body["quantity"], body["dtype"], body["row_order"], body["encoding"])
        if not (1 < rows <= _MAX_SIDE and 1 < cols <= _MAX_SIDE):
            raise ValueError("size")
        inflate = zlib.decompressobj()
        raw = inflate.decompress(base64.b64decode(str(body["data"]), validate=True), rows * cols * 2 + 1)  # never more than it states
    except (KeyError, TypeError, ValueError, zlib.error) as exc:
        raise GatewayGridError(f"the gateway's grid cannot be read: {type(exc).__name__}") from None
    if got_run != run or got_valid != valid:
        raise GatewayGridError(f"the gateway's grid is of run {got_run:%Y-%m-%d %H} UTC valid {got_valid:%H:%M}, not the one asked")
    if form != ("rain_mm", "<f2", "south_to_north", "zlib+base64"):
        raise GatewayGridError("the gateway's grid is not the 15-minute rain in the expected form")
    if not (0 < dlat < 1 and 0 < dlon < 1) or len(raw) != rows * cols * 2:
        raise GatewayGridError("the gateway's grid has not the size it states")
    values = np.frombuffer(raw, dtype="<f2").reshape(rows, cols).astype(np.float32)
    if not np.isfinite(values).all() or float(values.min()) < 0.0:
        raise GatewayGridError("the gateway's grid holds values that are not rain")
    return ModelGrid(
        run=run,
        valid=valid,
        short_name="tp",
        north=round(south + (rows - 1) * dlat, 6),
        south=round(south, 6),
        west=round(west, 6),
        east=round(west + (cols - 1) * dlon, 6),
        step_lat=dlat,
        step_lon=dlon,
        values=np.ascontiguousarray(values[::-1] * 4.0),  # rows from the north; the total of 15 minutes as an hourly rate
        whole_world=False,
    )


class MeteoFranceRainNowcastCollector(HourlyMapCollector):
    """The rain of AROME-PI every 15 minutes up to 6 hours, as images (see the module and ``map_frames.py``)."""

    kind = "rainpi"
    levels = LEVELS
    minutes_in_stamp = True

    def __init__(
        self,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
        store: Optional[MapImageStore] = None,
        gateway_url: Optional[str] = None,
    ) -> None:
        super().__init__(
            provider_id="meteofrance_rain_nowcast",
            name="Météo-France AROME-PI precipitation every 15 minutes (forecast map)",
            api_key=api_key,
            http_client=http_client,
            store=store,
            timeout_seconds=45.0,
        )
        self._gateway = gateway_url.rstrip("/") if gateway_url else None
        self.gateway_frames = 0
        self.portal_frames = 0
        self.last_gateway_error: Optional[str] = None

    def targets(self, level: Any, now: float) -> list[datetime]:
        """From the step that ends first from now (the quarter of an hour in progress) to six hours later."""
        moment = datetime.fromtimestamp(now, tz=timezone.utc)
        first = ceil_to_step(moment, STEP_S)
        return steps_between(first, moment + timedelta(hours=HORIZON_H), STEP_S)

    def candidate_runs(self, level: Any, now: float) -> list[datetime]:
        return cycle_runs(level.cycle_h, level.delay_h, now)

    def can_hold(self, level: Any, run: datetime, valid: datetime) -> bool:
        return level.min_lead_h <= (valid - run).total_seconds() / 3600 <= level.max_lead_h

    def fresh_for(self, now: float, complete: bool) -> float:
        """Until the next quarter of an hour, a minute when a run is still being read."""
        if not complete:
            return 60.0
        return max(60.0, min(900.0, STEP_S - (now % STEP_S)))

    def frame_meta(self, frame: Any) -> dict[str, Any]:
        return frame_meta(frame)

    def frame_from_stored(self, stored: StoredImage) -> Optional[Any]:
        return frame_from_stored(stored, LEVELS)

    async def make_frame(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> RainFrameImage:
        """From the gateway when it holds the run (``RunMissingError`` while it does not yet), else from the portal."""
        if self._gateway is not None:
            grid = await self._from_gateway(client, run, valid)
            if grid is not None:
                image = await clock.run_blocking(make_rain_image, LEVEL, grid)
                self.gateway_frames += 1
                return image
        image = await self._from_portal(client, level, run, valid)
        self.portal_frames += 1
        return image

    async def _from_gateway(self, client: httpx.AsyncClient, run: datetime, valid: datetime) -> Optional[ModelGrid]:
        """The step's grid from the gateway; ``None`` when the gateway cannot give it (the portal is then asked)."""
        step = int((valid - run).total_seconds()) // STEP_S
        url = f"{self._gateway}{GATEWAY_ROUTE}?{urlencode({'run': int(run.timestamp()), 'step': step})}"
        try:
            response = await client.get(url, timeout=GATEWAY_TIMEOUT_S)
        except httpx.HTTPError as exc:
            self.last_gateway_error = f"no answer: {type(exc).__name__}"
            return None
        if response.status_code == 404 and GATEWAY_RUNS_HEADER in response.headers:
            self.last_gateway_error = None
            held = response.headers[GATEWAY_RUNS_HEADER] or "none"
            raise RunMissingError(f"{LEVEL.id}: the gateway does not hold run {run_stamp(run)} yet (it holds {held})")
        if response.status_code != 200 or len(response.content) > GATEWAY_MAX_BYTES:
            self.last_gateway_error = f"HTTP {response.status_code}" if response.status_code != 200 else "answer too large"
            return None
        try:
            grid = await clock.run_blocking(grid_from_gateway, response.json(), run, valid)
        except ValueError as exc:  # GatewayGridError, or a body that is not JSON
            self.last_gateway_error = str(exc)[:200]
            return None
        self.last_gateway_error = None
        return grid

    async def _from_portal(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> RainFrameImage:
        seconds = int((valid - run).total_seconds())
        query = [
            ("service", "WCS"),
            ("version", "2.0.1"),
            ("coverageid", COVERAGE.format(run=run_stamp(run))),
            ("format", FORMAT),
            ("subset", f"time({seconds})"),
            *[("subset", box) for box in BBOX],
        ]
        url = f"{WCS_HOST}/{level.service}/GetCoverage?{urlencode(query)}"
        await pacer_for(level.service).wait()
        response = await self._get_capped(client, url, max_bytes=MAX_BYTES, headers={"apikey": self._key, "accept": "*/*"})
        if response.status_code in (400, 404):
            raise RunMissingError(f"{level.id}: run {run_stamp(run)} lacks +{seconds // 60} min (HTTP {response.status_code})")
        response.raise_for_status()
        grid = await clock.run_blocking(decode_quarter_hour, response.content)
        if grid.run != run or grid.valid != valid:
            raise ValueError(f"{level.id}: the file is of run {grid.run:%Y-%m-%d %H} UTC valid {grid.valid:%H:%M}, not the one asked")
        return await clock.run_blocking(make_nowcast_image, grid)
