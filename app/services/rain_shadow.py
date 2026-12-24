"""The learned rain, worked out in shadow: at each radar image, at the public rain gauges of France, stored and served to nobody (ADR 0113).

On when ``VIGIE_RAIN_MODEL_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read, nothing is imported). It
needs the gateway (``VIGIE_METEO_GATEWAY_URL``, with its own shadow on) and the key of the stations (``VIGIE_METEOFRANCE_OBS_API_KEY``).

Every ``CHECK_EVERY_S`` the pilot:

1. makes sure the 6-minute package of the stations is read once for each publication, through the same collector and the same cache as
   the rest of the API: 240 requests a day in all, whoever asks for them. It keeps the last rains in memory;
2. asks the gateway, when its list of images shows a new one, what the radar sees around each gauge (``rain_inputs``);
3. works out the four probabilities (``app/services/rain_model.py``) in a thread and writes them to
   ``rain-shadow/<day>/<end of the image, UTC seconds>.npz``, next to the database.

With ``VIGIE_RAIN_ALOFT_SHADOW`` on as well, the same image is worked out a second time by trees that are also told of the terrain and of the air
above (``app/services/rain_aloft.py``, ADR 0114), and the file holds both. Without the hour of GFS it needs, it holds the first alone.

With ``VIGIE_RAIN_FORECASTS_SHADOW`` on as well, the chances of the first calculation are worked out again by trees told of what AROME-PI and
ICON-D2-RUC forecast (``app/services/rain_forecasts.py``, ADR 0115), and added to the file too. Without a run of AROME-PI, they are not there.

What is missing stays missing: without the five rains of the last 30 minutes (after a start, or a package that did not come), or
without the image, that image has no file.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import math
import os
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from app import clock
from app.collectors.meteofrance_obs import GroundReading, MeteoFranceObsCollector, latest_6min_utc
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import rain_aloft, rain_forecasts, rain_model
from app.services.forecasts_ahead import ForecastsAhead
from app.services.gfs_ahead import GfsAhead
from app.services.shadow_files import ShadowFiles, beside_the_database
from app.services.station_wind import names

logger = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_RAIN_MODEL_SHADOW"
ALOFT_FLAG = "VIGIE_RAIN_ALOFT_SHADOW"
FORECASTS_FLAG = "VIGIE_RAIN_FORECASTS_SHADOW"
CHECK_EVERY_S = 30.0
SLOT_S = 360
KEEP_SLOTS_S = 3600
#: A publication is asked for 6 minutes and this long after its hour (on 2026-12-23, 99 % of the rains were in it), then this many times in
#: all, spaced: the last try is 9 minutes and a half after the hour, in time for the first image that needs it.
SETTLED_S = 30.0
TRIES_PER_SLOT = 3
RETRY_S = 90.0
PROBABILITY_SCALE = 200  # a stored probability is one byte, to the nearest half point
BOX = (41.0, 51.5, -6.0, 10.5)  # south, north, west, east: metropolitan France and Corsica, as the trees were learned


def enabled(env: Optional[Mapping[str, str]] = None, flag: str = ENV_FLAG) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return (os.environ if env is None else env).get(flag, "0").strip().lower() in {"1", "true", "yes", "on"}


def _as_bytes(chances: np.ndarray) -> np.ndarray:
    return np.rint(chances * PROBABILITY_SCALE).astype(np.uint8)


@dataclass(frozen=True)
class RadarInputs:
    """What the radar sees around each gauge, for one image."""

    epoch: int
    points: rain_model.Points
    inputs: np.ndarray
    seen: np.ndarray


def _altitudes(stations: Iterable[int]) -> np.ndarray:
    known = names()
    found = (known.get(f"{number:08d}", (None, None))[1] for number in stations)
    return np.array([math.nan if alt is None else float(alt) for alt in found])


def parse_radar_inputs(body: bytes) -> RadarInputs:
    """The gateway's ``.npz``. Raises ``ValueError`` when it is not what the trees expect: the order of its columns is a contract."""
    with np.load(io.BytesIO(body), allow_pickle=False) as z:
        epoch, station = int(z["epoch"]), z["station"].astype(np.int64)
        lat, lon = z["lat"].astype(np.float64), z["lon"].astype(np.float64)
        inputs, seen = z["inputs"].astype(np.float32), z["seen"].astype(bool)
    n = len(station)
    if inputs.shape != (n, rain_model.RADAR_INPUTS) or not lat.shape == lon.shape == seen.shape == (n,) or not np.isfinite(inputs).all():
        raise ValueError(f"unexpected inputs of the learned rain: {inputs.shape} for {n} gauges")
    return RadarInputs(epoch, rain_model.Points(station, lat, lon, _altitudes(station.tolist())), inputs, seen)


class StationMemory:
    """The packages of the last hour, by publication: enough for the rain of the last 30 minutes."""

    def __init__(self) -> None:
        self._slots: dict[int, dict[int, GroundReading]] = {}

    def keep(self, readings: Iterable[GroundReading]) -> None:
        south, north, west, east = BOX
        now = clock.wall()
        for reading in readings:
            # A station whose clock is ahead would make every true publication look old, and gone.
            if reading.measured_utc <= now and south <= reading.lat < north and west <= reading.lon < east:
                self._slots.setdefault(reading.measured_utc, {})[reading.station] = reading
        if self._slots:
            newest = max(self._slots)
            for slot in [s for s in self._slots if s < newest - KEEP_SLOTS_S]:
                del self._slots[slot]

    def has(self, slot: int) -> bool:
        """Whether the package of ``slot`` was read: a few stations whose clock is ahead are not a package."""
        return len(self._slots.get(slot, ())) >= rain_model.MIN_GAUGES

    def ground(self, epoch: int) -> Optional[rain_model.Ground]:
        """What the stations had measured 6 minutes at least before the image, as in the learning; ``None`` when a package is missing."""
        last = epoch // SLOT_S * SLOT_S - SLOT_S
        wanted = [last - k * SLOT_S for k in range(rain_model.SLOTS)]
        if not all(self.has(slot) for slot in wanted):
            return None
        slots = [self._slots[slot] for slot in wanted]
        rows = list(slots[0].values())
        station = [row.station for row in rows]
        rain = [[slot[s].rain_mm if s in slot else math.nan for s in station] for slot in slots]
        return rain_model.Ground(
            station=np.array(station, np.int64),
            lat=np.array([row.lat for row in rows]),
            lon=np.array([row.lon for row in rows]),
            alt_m=_altitudes(station),
            rain_mm=np.array(rain, np.float64),
            temp_c=np.array([row.temp_c for row in rows], np.float64),
            humidity_pct=np.array([row.humidity_pct for row in rows], np.float64),
            wind_ms=np.array([row.wind_ms for row in rows], np.float64),
        )


class RainShadowPilot:
    """Works out each new image while the application runs."""

    def __init__(
        self,
        radar: MeteoFranceRadarCollector,
        stations: MeteoFranceObsCollector,
        files: Optional[ShadowFiles] = None,
        sky: Optional[GfsAhead] = None,
        forecasts: Optional[ForecastsAhead] = None,
    ) -> None:
        self.radar = radar
        self.stations = stations
        self.sky = sky  # the air above, and the rain forecast by two models: without them, the first calculation alone
        self.forecasts = forecasts
        self.files = ShadowFiles(beside_the_database("rain-shadow")) if files is None else files
        self.memory = StationMemory()
        stations.on_ground = self.memory.keep  # every read of the package feeds the memory, whoever asked for it
        self._tries: tuple[int, int, float] = (0, 0, 0.0)  # the publication last asked for, how many times, and when
        self._inputs: Optional[RadarInputs] = None
        self._done = 0
        self._error = ""
        self._left_out: dict[str, str] = {}  # why a calculation beside the first one was not worked out, said once
        self._task: Optional[asyncio.Task[None]] = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._loop())
        for ahead in (self.sky, self.forecasts):
            if ahead is not None:
                ahead.start()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        for ahead in (self.sky, self.forecasts):
            if ahead is not None:
                await ahead.stop()

    async def _loop(self) -> None:
        while True:
            try:
                await self.check()
                self._error = ""
            except asyncio.CancelledError:
                raise
            except Exception as error:  # an experiment never stops the API (rule 3); the next check tries again
                if repr(error) != self._error:  # said once, not twice a minute
                    logger.warning("learned rain, in shadow: an image could not be worked out", exc_info=True)
                self._error = repr(error)
            await asyncio.sleep(CHECK_EVERY_S)

    async def check(self) -> bool:
        """One turn. True when an image was worked out and stored."""
        await self._read_stations()
        await self._read_radar()
        inputs = self._inputs
        if inputs is None or inputs.epoch <= self._done:
            return False
        ground = self.memory.ground(inputs.epoch)
        if ground is None:  # tried again at the next turn: the last package may still come
            return False
        self._done = inputs.epoch  # before the work: an image that fails is not worked out again every 30 seconds
        return bool(await clock.run_blocking(self._work_out, inputs, ground))

    async def _read_stations(self) -> None:
        slot = int(latest_6min_utc(clock.wall() - SETTLED_S).timestamp())
        if self.memory.has(slot):
            return
        asked, tries, last = self._tries
        if asked != slot:
            tries = 0
        elif tries >= TRIES_PER_SLOT or clock.wall() - last < RETRY_S:
            return
        self._tries = (slot, tries + 1, clock.wall())
        try:
            await self.stations.fetch_latest(force_refresh=True)
        except Exception as error:  # counted by the collector, as any failure of the source
            logger.info("learned rain, in shadow: no package of the stations (%s)", self.stations.redact(str(error)))

    async def _read_radar(self) -> None:
        frames = await self.radar.frames()
        if frames is None or not frames.epochs:
            return
        if self._inputs is not None and max(frames.epochs) <= self._inputs.epoch:
            return
        body = await self.radar.rain_inputs()
        if body is not None:
            self._inputs = await clock.run_blocking(parse_radar_inputs, body)

    def _work_out(self, radar: RadarInputs, ground: rain_model.Ground) -> bool:
        started = time.perf_counter()
        x = rain_model.inputs(radar.points, radar.inputs, radar.seen, ground)
        if x is None:
            return False
        chances = rain_model.probabilities(x)
        stored: dict[str, Any] = {
            "station": radar.points.station.astype(np.int32),
            "chances": _as_bytes(chances),
            "seen": radar.seen,
            "gauges": int(np.isfinite(ground.rain_mm.sum(axis=0)).sum()),
            "computed_at": clock.wall(),
            "seconds": time.perf_counter() - started,
        }
        self.files.write(radar.epoch, **stored)
        self._add(radar.epoch, stored, "aloft", "the terrain and the air above were", lambda: self._aloft(radar, x))
        self._add(radar.epoch, stored, "forecasts", "the rain forecasts were", lambda: self._forecasts(radar, chances))
        return True

    def _add(self, epoch: int, stored: dict[str, Any], name: str, what: str, work: Callable[[], dict[str, Any]]) -> None:
        """One more calculation, added to the file once what came before is in it: what goes wrong here never costs the others."""
        started = time.perf_counter()
        try:
            more = work()
            if not more:
                return
            more[f"seconds_{name}"] = time.perf_counter() - started
            self.files.write(epoch, **stored, **more)
        except Exception as error:
            if repr(error) != self._left_out.get(name):  # said once, not at each image
                logger.warning("learned rain, in shadow: %s left out", what, exc_info=True)
            self._left_out[name] = repr(error)
        else:
            self._left_out.pop(name, None)
            stored.update(more)

    def _aloft(self, radar: RadarInputs, x: np.ndarray) -> dict[str, Any]:
        above = None if self.sky is None else self.sky.at(radar.epoch)
        if above is None:
            return {}
        hour, fields = above
        motion = (radar.inputs[:, c].astype(np.float64) for c in (rain_model.NORTH_COLUMN, rain_model.EAST_COLUMN))
        more = rain_aloft.inputs(radar.points.lat, radar.points.lon, *motion, fields, rain_aloft.load_terrain())
        chances = rain_model.probabilities(np.concatenate([x, more], axis=1), rain_aloft.MODEL_FILE)
        return {"chances_aloft": _as_bytes(chances), "gfs_run": hour.run, "gfs_hour": hour.valid}

    def _forecasts(self, radar: RadarInputs, chances: np.ndarray) -> dict[str, Any]:
        runs = None if self.forecasts is None else self.forecasts.at(radar.epoch)
        if runs is None:
            return {}
        around, n = rain_forecasts.Around(radar.points.lat, radar.points.lon), len(chances)
        french, german = (rain_forecasts.forecast_inputs(around, forecast, radar.epoch, n) for forecast in (runs.french, runs.german))
        x = rain_forecasts.inputs(chances, radar.epoch - runs.run, french, german)
        told = rain_model.probabilities(x, rain_forecasts.MODEL_FILE, rain_forecasts.ANSWERS)
        return {"chances_forecasts": _as_bytes(told), "forecast_run": runs.run, "forecast_german": runs.german is not None}
