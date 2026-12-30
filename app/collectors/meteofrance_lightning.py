"""The lightning that Météo-France's AROME model forecasts, hour by hour, around a point (``storms`` of ``GET /v1/point``, ADR 0055).

**What is read.** AROME's lightning strike density cumulated over one hour, at the ground
(``LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___<run>_PT1H``: GRIB2 discipline 0, category 17, number 4,
accumulated over the hour that ends at the step; unit ``km-2`` in the description of the coverage), from the WCS of Météo-France's
API portal (``/public/arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS``, the key of the application in the ``apikey`` header
only). Measured on 2026-11-29: a run every 3 hours, steps of one hour up to 51 hours, a run not yet served 2 h 30 after its hour;
the grid of France, 12 W-16 E, 37.5-55.4 N at 0.025 degree (1121 x 717 points), is a GRIB2 file of 1.4 MB, sent in about 0.6 s.
The WCS answers one step of one parameter per request (a range of time is refused, ``InvalidSubsetting``), and a point of it costs
as much as the whole grid: so the grid is read, once per run, and every point is answered from it.

**What is kept.** Each hour's grid is reduced to blocks of 0.1 degree (4 x 4 points), each holding the largest value of its points;
a place is answered with the largest value of its block and of the eight around it, a square of about 30 km. A storm cell is small
and the model does not place it to the kilometre: the value of the area says "lightning around here", not "lightning on this
roof". 48 hours of blocks take about 10 MB.

**Requests.** A new run costs one request per hour still to come (up to 48), spaced out (``PACE_S``) to stay far under the 50 a minute
of the portal's plan, which the forecast wind and rain maps also use. Between runs, a check every 30 minutes costs one request (the
hour of the next run that ends the 24 hours to come, ``404`` until it is published). About 20 requests an hour in all.

**A run being published.** Météo-France puts the hours of a run out one after another, over a quarter of an hour or more (2026-12-30: at
15:13 UTC the run of 12 UTC stopped at 18 UTC). A run is taken once it covers the next 24 hours, the older one answers until then. An
hour that cannot be read is kept from the run before, and ``run_utc`` is then the older of the two: a storm forecast never vanishes
because its hour was not read.

**What it is not.** A forecast of a model, not a measure (no lightning detection network is read) and not a warning: the thunderstorm
warnings of Météo-France are in ``nearby_hazards``. The thresholds of the levels are ours, not Météo-France's, and are not yet
compared with real storms (the probe was made in late November, with no storm): see ADR 0055. ``None`` outside the model's domain.

Licence: Licence Ouverte 2.0 (Etalab), as for the other AROME fields (ADR 0041): the source and the date of the run are named, the
values are not altered (the unit changed to "per 100 km2" and the largest value of the area are said to be ours, in ``derived``).
"""

from __future__ import annotations

import asyncio
import math
import os
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlencode

import httpx
import numpy as np

from app import clock
from app.attribution import credit_text
from app.collectors.base import METEO_FRANCE_PORTAL_CONNECTION, BaseCollector, Collected, Fetched
from app.collectors.budget import BudgetExhaustedError
from app.collectors.grib import DECODE_LOCK, split_messages
from app.collectors.map_frames import pacer_for
from app.collectors.meteofrance_wind_field import FORMAT, WCS_HOST, run_stamp
from app.models.storms import StormHour, StormLevel, Storms, StormSpan

KEY_ENV = "VIGIE_METEOFRANCE_API_KEY"
SWITCH_ENV = "VIGIE_STORMS"
_KEY_SHAPE = re.compile(r"^[A-Za-z0-9._\-+/=]{16,}$")

SERVICE = "arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS"
COVERAGE = "LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___{run}_PT1H"
CYCLE_H = 3
DELAY_H = 2.0  # a run is asked from 2 hours after its hour (none served at 2 h 30 on 2026-11-29: the older run answers until then)
MAX_LEAD_H = 51
HOURS_AHEAD = 48
RUNS_TRIED = 3
MISSING_RETRY_S = 15 * 60
FRESH_S = 1800  # how long a field is served before the next run is looked for
RETRY_INCOMPLETE_S = 600
MAX_BYTES = 4_000_000  # one grid of France is 1.4 MB
PACE_S = 2.0  # between two requests of a run: at most 30 a minute, under the portal's 50 shared with the maps (which pace the same API together, map_frames.py)
WAIT_S = 2.0  # how long a point waits for a read in progress before it is answered with what is held
BLOCK_DEG = 0.1
DOMAIN_SOUTH, DOMAIN_NORTH, DOMAIN_WEST, DOMAIN_EAST = 37.5, 55.4, -12.0, 16.0  # read in the description of the coverage, 2026-11-29
AREA_KM = 30
PER_100KM2 = 100.0
PROBE_INDEX = 24  # the hour that tells whether a run is out: the last one of the next 24 hours, the hour under way counted

# The levels (strikes per 100 km2 in the hour): ours, not Météo-France's, to be compared with real storms (ADR 0055).
LEVELS: tuple[tuple[float, StormLevel], ...] = ((5.0, "strong"), (1.0, "likely"), (0.1, "possible"))

NOTE = (
    "A forecast of the AROME model, not a measure and not a warning: the lightning strikes it forecasts in the hour, per 100 km2, the largest "
    "value of an area of about 30 km around the point. The levels are ours. Not for safety."
)


def storms_key_from_env(env: Optional[Mapping[str, str]] = None) -> tuple[Optional[str], Optional[str]]:
    """``(key, problem)``: ``VIGIE_METEOFRANCE_API_KEY``; ``(None, None)`` when it is not set or ``VIGIE_STORMS`` is off."""
    source = env if env is not None else os.environ
    if (source.get(SWITCH_ENV) or "").strip().lower() in ("0", "false", "no", "off"):
        return None, None
    raw = (source.get(KEY_ENV) or "").strip()
    if not raw:
        return None, None
    if not _KEY_SHAPE.match(raw):
        return None, f"{KEY_ENV} is set but is not shaped as a Météo-France API token: the storms of the points are off"
    return raw, None


def in_arome_domain(lat: float, lon: float) -> bool:
    """Whether ``lat, lon`` is in the box of the grid read (12 W-16 E, 37.5-55.4 N); the model's own edges are then in the grid."""
    return DOMAIN_SOUTH <= lat <= DOMAIN_NORTH and DOMAIN_WEST <= lon <= DOMAIN_EAST


def level_of(per_100km2: float) -> StormLevel:
    """The level of a number of strikes per 100 km2 in the hour (``LEVELS``)."""
    for floor, level in LEVELS:
        if per_100km2 >= floor:
            return level
    return "none"


def candidate_runs(now_unix: float) -> list[datetime]:
    """The runs that may be served at ``now_unix``, newest first."""
    cycle_s = CYCLE_H * 3600
    newest = math.floor((now_unix - DELAY_H * 3600) / cycle_s) * cycle_s
    return [datetime.fromtimestamp(newest - k * cycle_s, tz=timezone.utc) for k in range(RUNS_TRIED)]


def wanted_hours(run: datetime, now_unix: float) -> list[datetime]:
    """The ends of the hours to read from ``run``: those not entirely past, up to ``HOURS_AHEAD``, within the run's steps."""
    first = datetime.fromtimestamp(math.floor(now_unix / 3600) * 3600 + 3600, tz=timezone.utc)
    out: list[datetime] = []
    for k in range(HOURS_AHEAD):
        valid = first + timedelta(hours=k)
        if 1 <= (valid - run).total_seconds() / 3600 <= MAX_LEAD_H:
            out.append(valid)
    return out


# ============================================================================
# The grid
# ============================================================================


@dataclass(frozen=True)
class BlockGrid:
    """One hour of AROME's lightning density reduced to blocks: the largest value (per km2) of each, ``nan`` outside the model."""

    run: datetime
    valid: datetime  # end of the hour
    north: float  # latitude of the first row of points
    west: float  # longitude of the first column of points
    step_lat: float
    step_lon: float
    block: int  # points per block side
    rows: int  # points
    cols: int
    blocks: "np.ndarray[Any, Any]"  # float32, (block rows, block columns), north to south, west to east

    def value_at(self, lat: float, lon: float) -> Optional[float]:
        """The largest value (per km2) of the block of ``lat, lon`` and its eight neighbours; ``None`` outside the grid or the model."""
        row = round((self.north - lat) / self.step_lat)
        col = round((lon - self.west) / self.step_lon)
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            return None
        br, bc = row // self.block, col // self.block
        window = self.blocks[max(0, br - 1) : br + 2, max(0, bc - 1) : bc + 2]
        if not np.isfinite(window).any():
            return None
        return float(np.nanmax(window))


def reduce_to_blocks(values: "np.ndarray[Any, Any]", block: int) -> "np.ndarray[Any, Any]":
    """The largest value of each ``block`` x ``block`` square of ``values`` (rows, columns); ``nan`` where every point is ``nan``."""
    nj, ni = values.shape
    rows, cols = -(-nj // block), -(-ni // block)
    padded = np.full((rows * block, cols * block), -1.0, dtype=np.float32)
    padded[:nj, :ni] = np.where(np.isfinite(values), values, -1.0)
    out = padded.reshape(rows, block, cols, block).max(axis=(1, 3))
    return np.where(out < 0.0, np.nan, out).astype(np.float32)


def decode_lightning(data: bytes) -> BlockGrid:
    """Decode one GRIB2 file of AROME's lightning density over one hour and reduce it to blocks; ``ValueError`` when it is not that."""
    import eccodes  # imported lazily when a file is decoded

    messages = split_messages(data)
    if len(messages) != 1:
        raise ValueError(f"{len(messages)} messages where one lightning grid was expected")
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(messages[0])
        try:
            parameter = tuple(int(eccodes.codes_get(handle, k)) for k in ("discipline", "parameterCategory", "parameterNumber"))
            if parameter != (0, 17, 4):
                raise ValueError(f"parameter {parameter} is not the lightning strike density (0, 17, 4)")
            if int(eccodes.codes_get(handle, "typeOfStatisticalProcessing")) != 1:
                raise ValueError("the lightning density is not accumulated over its interval")
            if eccodes.codes_get(handle, "gridType") != "regular_ll":
                raise ValueError(f"grid {eccodes.codes_get(handle, 'gridType')} is not read")
            if int(eccodes.codes_get(handle, "iScansNegatively")) != 0 or int(eccodes.codes_get(handle, "jPointsAreConsecutive")) != 0:
                raise ValueError("the grid is not scanned along parallels from west to east")
            ni, nj = int(eccodes.codes_get(handle, "Ni")), int(eccodes.codes_get(handle, "Nj"))
            lat1 = float(eccodes.codes_get(handle, "latitudeOfFirstGridPointInDegrees"))
            lat2 = float(eccodes.codes_get(handle, "latitudeOfLastGridPointInDegrees"))
            lon1 = float(eccodes.codes_get(handle, "longitudeOfFirstGridPointInDegrees"))
            lon2 = float(eccodes.codes_get(handle, "longitudeOfLastGridPointInDegrees"))
            values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64).reshape(nj, ni)
            if bool(eccodes.codes_get(handle, "bitmapPresent")):
                values = np.where(values == float(eccodes.codes_get(handle, "missingValue")), np.nan, values)
            data_date, data_time = int(eccodes.codes_get(handle, "dataDate")), int(eccodes.codes_get(handle, "dataTime"))
            step_units = str(eccodes.codes_get(handle, "stepUnits"))
            start_step = int(eccodes.codes_get(handle, "startStep"))
            end_step = int(eccodes.codes_get(handle, "endStep"))
        finally:
            eccodes.codes_release(handle)
    if step_units not in ("1", "h"):
        raise ValueError(f"steps in unit {step_units} are not read")
    if end_step - start_step != 1:
        raise ValueError(f"expected an accumulation over one hour, got {start_step}-{end_step} h")
    if lat1 < lat2:
        values = values[::-1]
        lat1, lat2 = lat2, lat1
    if lon1 >= 180.0:
        lon1 -= 360.0
    if lon2 >= 180.0:
        lon2 -= 360.0
    step_lat = (lat1 - lat2) / (nj - 1) if nj > 1 else 0.0
    step_lon = (lon2 - lon1) / (ni - 1) if ni > 1 else 0.0
    if step_lat <= 0 or step_lon <= 0:
        raise ValueError("a grid of one row or one column is not read")
    values = np.where(values < 0.0, 0.0, values)  # the packing of the file gives -0.0 or a hair below for "none"
    run = datetime(data_date // 10000, data_date // 100 % 100, data_date % 100, data_time // 100, data_time % 100, tzinfo=timezone.utc)
    block = max(1, round(BLOCK_DEG / step_lat))
    return BlockGrid(
        run=run,
        valid=run + timedelta(hours=end_step),
        north=round(lat1, 6),
        west=round(lon1, 6),
        step_lat=round(step_lat, 6),
        step_lon=round(step_lon, 6),
        block=block,
        rows=nj,
        cols=ni,
        blocks=reduce_to_blocks(values.astype(np.float32), block),
    )


@dataclass(frozen=True)
class LightningField:
    """The hours held, by the end of each hour (UTC seconds): of ``run``, but for those it could not give, kept from the run before."""

    run: datetime
    grids: dict[int, BlockGrid] = field(default_factory=dict)


def storms_at(field: LightningField, lat: float, lon: float, now_unix: float, attribution: str) -> Optional[Storms]:
    """The ``storms`` block of a point from ``field``: the hours not entirely past; ``None`` when the point is outside the model."""
    hours: list[StormHour] = []
    runs: list[datetime] = []
    for to_utc in sorted(field.grids):
        if to_utc <= now_unix:
            continue
        value = field.grids[to_utc].value_at(lat, lon)
        if value is None:
            continue
        per_100 = round(value * PER_100KM2, 2)
        hours.append(StormHour(to_utc=to_utc, lightning_per_100km2=per_100, level=level_of(per_100)))
        runs.append(field.grids[to_utc].run)
    if not hours:
        return None
    return Storms(
        run_utc=int(min(runs[:HOURS_AHEAD]).timestamp()),
        area_km=AREA_KM,
        hours=hours[:HOURS_AHEAD],
        next_24h=span_of(hours, now_unix),
        next_24h_until_utc=known_until(hours, now_unix),
        attribution=attribution,
        note=NOTE,
    )


def known_until(hours: list[StormHour], now_unix: float) -> Optional[int]:
    """Until when no hour is missing, when that is before the next 24 hours are over (the run ends, or an hour could not be read)."""
    until = int(now_unix)
    for hour in hours:
        if hour.to_utc - 3600 > until:
            break
        until = hour.to_utc
    return until if until < now_unix + 86400 else None


def span_of(hours: list[StormHour], now_unix: float) -> Optional[StormSpan]:
    """The hours of the next 24 at ``possible`` or above, from the first to the last, and the peak; ``None`` when there is none."""
    day = [h for h in hours if h.to_utc - 3600 < now_unix + 86400]
    stormy = [h for h in day if h.level != "none"]
    if not stormy:
        return None
    peak = max(stormy, key=lambda h: (h.lightning_per_100km2, -h.to_utc))
    return StormSpan(
        from_utc=stormy[0].to_utc - 3600,
        to_utc=stormy[-1].to_utc,
        peak_to_utc=peak.to_utc,
        peak_per_100km2=peak.lightning_per_100km2,
        level=peak.level,
    )


def compact(storms: Storms) -> Storms:
    """The compact profile (``/v1/point`` by default): the span of the next 24 hours, without the hours."""
    return storms.model_copy(update={"hours": []})


class RunMissingError(Exception):
    """The run does not serve this hour (yet)."""


class MeteoFranceLightningCollector(BaseCollector[LightningField]):
    """AROME's forecast lightning over France, the last run that covers the next 24 hours, kept as blocks; points are answered from memory."""

    def __init__(
        self,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
        pace_s: float = PACE_S,
        wait_s: float = WAIT_S,
        sleep: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        super().__init__(
            provider_id="meteofrance_lightning",
            name="Météo-France AROME lightning (forecast)",
            domain="weather",
            ttl_seconds=FRESH_S,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=30.0,
            http_client=http_client,
            connection=METEO_FRANCE_PORTAL_CONNECTION,
        )
        self._key = api_key
        self.secrets = (api_key,)
        self._pace_s = pace_s
        self._wait_s = wait_s
        self._sleep = sleep or asyncio.sleep  # the spacing of the requests of a run (a test passes its simulated clock's)
        self._missing: dict[datetime, float] = {}
        self._held: Optional[LightningField] = None

    async def storms(self, lat: float, lon: float) -> Optional[Storms]:
        """The ``storms`` block of ``lat, lon``; ``None`` outside the model, or before a run was read (a read is then started: it goes on
        after this call when it takes longer than ``wait_s``, and the next points get it)."""
        try:
            fetched: Optional[Fetched[LightningField]] = await asyncio.wait_for(asyncio.shield(self.fetch_ex("field")), timeout=self._wait_s)
        except Exception:  # a read longer than the wait (it goes on), or a portal that fails with nothing held
            fetched = None
        held = fetched.value if fetched is not None else self._held
        if held is None:
            return None
        return storms_at(held, lat, lon, clock.wall(), credit_text("meteofrance_lightning"))

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[LightningField]:
        previous_entry = kwargs.pop("previous", None)
        previous: Optional[LightningField] = previous_entry.value if previous_entry is not None else self._held
        now = clock.wall()
        chosen: Optional[datetime] = None
        first: Optional[BlockGrid] = None
        last_exc: Optional[Exception] = None
        complete = True
        for run in candidate_runs(now):
            hours = wanted_hours(run, now)
            if not hours:
                continue
            if previous is not None and run == previous.run:
                chosen = run
                break
            missing_at = self._missing.get(run)
            if missing_at is not None and clock.monotonic() - missing_at < MISSING_RETRY_S:
                continue
            try:
                first = await self._grid(client, run, hours[min(PROBE_INDEX, len(hours) - 1)])
            except RunMissingError as exc:
                self._missing[run] = clock.monotonic()
                last_exc = exc
                continue
            except BudgetExhaustedError:
                raise
            except Exception as exc:
                if previous is not None:  # what is held answers, and the failure is told
                    raise
                last_exc, complete = exc, False  # nothing held (a start): the run before is better than no storm at all
                continue
            chosen = run
            break
        if chosen is None:
            raise last_exc if last_exc is not None else ValueError("no run of AROME can serve the next hours")

        held = previous.grids if previous is not None else {}
        grids: dict[int, BlockGrid] = {}
        if first is not None:
            grids[int(first.valid.timestamp())] = first
        for valid in wanted_hours(chosen, now):
            key = int(valid.timestamp())
            if key in grids:
                continue
            if key in held and held[key].run == chosen:
                grids[key] = held[key]
                continue
            await self._sleep(self._pace_s)
            try:
                grids[key] = await self._grid(client, chosen, valid)
            except BudgetExhaustedError:  # the budget of the portal is spent: the hours left are asked at the next read
                complete = False
                break
            except Exception:  # an hour that fails is asked again at the next read; the others are kept
                complete = False
        # What this run did not give is what the run before said of the same hours, asked again at the next read.
        grids.update({key: grid for key, grid in held.items() if key > now and key not in grids})
        if not grids:
            raise ValueError(f"no hour of the run {run_stamp(chosen)} could be read")
        result = LightningField(run=chosen, grids=grids)
        self._held = result
        return Collected(result, fresh_for_s=FRESH_S if complete else RETRY_INCOMPLETE_S)

    async def _grid(self, client: httpx.AsyncClient, run: datetime, valid: datetime) -> BlockGrid:
        query = [
            ("service", "WCS"),
            ("version", "2.0.1"),
            ("coverageid", COVERAGE.format(run=run_stamp(run))),
            ("format", FORMAT),
            ("subset", f"time({valid:%Y-%m-%dT%H:%M:%SZ})"),
        ]
        url = f"{WCS_HOST}/{SERVICE}/GetCoverage?{urlencode(query)}"
        await pacer_for(SERVICE).wait()  # the requests of the maps and of this one to the AROME API share one pace (ADR 0062)
        response = await self._get_capped(client, url, max_bytes=MAX_BYTES, headers={"apikey": self._key, "accept": "*/*"})
        if response.status_code in (400, 404):
            raise RunMissingError(f"run {run_stamp(run)} lacks {valid:%Y-%m-%d %H} UTC (HTTP {response.status_code})")
        response.raise_for_status()
        grid = await clock.run_blocking(decode_lightning, response.content)
        if grid.run != run or grid.valid != valid:
            raise ValueError(f"the file is of run {grid.run:%Y-%m-%d %H} UTC valid {grid.valid:%Y-%m-%d %H} UTC, not the one asked")
        return grid
