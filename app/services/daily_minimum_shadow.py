"""The lowest temperature of the next three days, worked out in shadow at public stations: stored next to the database and served to nobody
(ADR 0116).

On when ``VIGIE_DAILY_MINIMUM_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read nor worked out). It needs our own
Open-Meteo and the vigie-meteo gateway: **the public API is never asked for it**.

Four times a day (``TURNS_UTC``), the four models are read at the stations of ``app/data/daily-minimum.npz``, which none of the learning saw, and what
``app/services/daily_minimum.py`` makes of them is written to ``daily-minimum-shadow/<day>/<turn>.npz``. A turn that fails is tried again every five
minutes for two hours, then left: no file says that nothing is known. A turn already written before a restart is not worked out again.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Mapping, Sequence
from typing import Optional

import numpy as np

from app import clock
from app.collectors.grid import coord_str
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.services import daily_minimum as dm
from app.services.read_ahead import ReadAhead
from app.services.shadow_files import ShadowFiles, beside_the_database

ENV_FLAG = "VIGIE_DAILY_MINIMUM_SHADOW"
#: Nine hours after each run of 00, 06, 12 and 18 UTC, when the four models have it.
TURNS_UTC = (3, 9, 15, 21)
LATE_S = 2 * 3600
PLACES_A_REQUEST = 50
KEEP_DAYS = 120  # a season, about 20 KB a turn


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


def turn_of(now: float) -> Optional[int]:
    """The turn to work out at ``now`` (UTC seconds), or ``None`` between two."""
    midnight = int(now // 86400) * 86400
    return next((midnight + 3600 * hour for hour in TURNS_UTC if 0 <= now - midnight - 3600 * hour < LATE_S), None)


def request(places: dm.Places, part: slice, models: Sequence[str]) -> dict[str, str]:
    """The hours of today and of the next three days, at the height of each place."""
    return {
        "latitude": ",".join(coord_str(lat) for lat in places.lat[part]),
        "longitude": ",".join(coord_str(lon) for lon in places.lon[part]),
        "elevation": ",".join(f"{alt:.0f}" for alt in places.alt_m[part]),
        "hourly": dm.VARIABLE,
        "models": ",".join(models),
        "timezone": "GMT",
        "timeformat": "unixtime",
        "forecast_days": str(dm.DAYS_AHEAD[-1] + 1),
    }


class DailyMinimumPilot(ReadAhead):
    """Works out and stores the minima while the application runs."""

    about, what = "daily minimum", "the forecast of the four models"

    def __init__(self, french: MeteoFranceWeatherCollector, world: OpenMeteoCollector, files: Optional[ShadowFiles] = None) -> None:
        super().__init__()
        self.french, self.world = french, world
        self.files = ShadowFiles(beside_the_database("daily-minimum-shadow"), KEEP_DAYS) if files is None else files
        self._done: Optional[int] = None

    def redact(self, text: str) -> str:
        return self.french.redact(self.world.redact(text))

    async def check(self) -> bool:
        turn = turn_of(clock.wall())
        if turn is None or turn == self._done or not self.may_ask(turn):
            return False
        if await clock.run_blocking(self.files.path(turn).exists):
            self._done = turn
            return False
        started = time.perf_counter()
        try:
            model = await clock.run_blocking(dm.load)
            read_utc, answers = int(clock.wall()), []
            for start in range(0, len(model.places.lat), PLACES_A_REQUEST):
                part = slice(start, start + PLACES_A_REQUEST)
                french = await self.french.hours_of_places(request(model.places, part, (dm.FRENCH,)))
                world = await self.world.hours_of_places(request(model.places, part, dm.WORLD))
                answers.append((part, french, world))
            await clock.run_blocking(self._store, turn, read_utc, model, answers, started)
        except Exception:
            self.note_failure(turn, 1, cheap=1)  # both servers are ours: asked again every five minutes
            raise
        self._done = turn
        self._failed.clear()
        return True

    def _store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: list[tuple[slice, bytes, bytes]], started: float) -> None:
        places = model.places
        days = [dm.day_of(turn, ahead) for ahead in dm.DAYS_AHEAD]
        told = np.full((len(dm.MODELS), len(days), len(dm.QUANTITIES), len(places.lat)), np.nan)
        for part, french, world in answers:
            count = len(places.lat[part])
            by_model = []
            for answer, names in ((french, [dm.VARIABLE]), (world, [f"{dm.VARIABLE}_{m}" for m in dm.WORLD])):
                at, hours = dm.hours_of(json.loads(answer), count, names)
                by_model += [(at, own) for own in hours]
            for i, (at, own) in enumerate(by_model):
                for k, (first, last) in enumerate(days):
                    told[i, k][:, part] = dm.quantities(at, own, first, last)
        x = [dm.inputs(list(told[:, k]), places) for k in range(len(days))]
        lines, minima = zip(*(dm.minima(x[k], ahead, model) for k, ahead in enumerate(dm.DAYS_AHEAD)), strict=True)
        if not np.isfinite(minima).any():
            raise ValueError("a model says nothing at every station")
        self.files.write(
            turn,
            read_utc=read_utc,
            station=places.station,
            day_utc=np.array(days, np.int64),
            weather=np.stack(x)[:, :, : len(dm.WEATHER)].astype(np.float32),
            line=np.array(lines, np.float32),
            minimum=np.array(minima, np.float32),
            seconds=time.perf_counter() - started,
        )
