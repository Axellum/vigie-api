"""The lowest temperature of the next three days, worked out in shadow at public stations: stored next to the database and served to nobody
(ADR 0116).

On when ``VIGIE_DAILY_MINIMUM_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read nor worked out). It needs our own
Open-Meteo and the vigie-meteo gateway: **the public API is never asked for it**.

Four times a day (``TURNS_UTC``), the four models are read at the stations of ``app/data/daily-minimum.npz``, which none of the learning saw, and what
``app/services/daily_minimum.py`` makes of them is written to ``daily-minimum-shadow/<day>/<turn>.npz`` (``app/services/station_turns.py``).
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from typing import Optional

import numpy as np

from app.services import daily_minimum as dm
from app.services.station_turns import Answers, StationTurns, flag_is_on, request

ENV_FLAG = "VIGIE_DAILY_MINIMUM_SHADOW"
#: Nine hours after each run of 00, 06, 12 and 18 UTC, when the four models have it.
TURNS_UTC = (3, 9, 15, 21)
KEEP_DAYS = 120  # a season, about 20 KB a turn
FORECAST_DAYS = dm.DAYS_AHEAD[-1] + 1


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return flag_is_on(ENV_FLAG, env)


class DailyMinimumPilot(StationTurns):
    """Works out and stores the minima while the application runs."""

    about, what = "daily minimum", "the forecast of the four models"
    folder, turns_utc, keep_days = "daily-minimum-shadow", TURNS_UTC, KEEP_DAYS

    async def ask(self, places: dm.Places, part: slice) -> tuple[bytes, ...]:
        french = await self.french.hours_of_places(request(places, part, dm.VARIABLE, (dm.FRENCH,), FORECAST_DAYS))
        return french, await self.world.hours_of_places(request(places, part, dm.VARIABLE, dm.WORLD, FORECAST_DAYS))

    def store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: Answers, started: float) -> None:
        places = model.places
        days = [dm.day_of(turn, ahead) for ahead in dm.DAYS_AHEAD]
        told = np.full((len(dm.MODELS), len(days), len(dm.QUANTITIES), len(places.lat)), np.nan)
        for part, (french, world) in answers:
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
