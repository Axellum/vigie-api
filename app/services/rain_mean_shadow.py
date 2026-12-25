"""The rain of the next five days as the plain mean of several models, worked out in shadow at public stations: stored next to the database and
served to nobody (ADR 0121).

On when ``VIGIE_RAIN_MEAN_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read nor worked out). It needs our own
Open-Meteo and the vigie-meteo gateway: **the public API is never asked for it**.

Four times a day (``TURNS_UTC``), the rain of the models and the share of ECMWF's members with rain are read at the 279 stations of
``app/data/daily-minimum.npz``, and written by three hours to ``rain-mean-shadow/<day>/<turn>.npz`` (``app/services/station_turns.py``). Nothing
is learned: the mean has no weight. What each model said is kept beside it, so that a calculation can be learned later on forecasts of our own.

A model that is missing leaves the mean empty: a mean of three models is not the one that is judged. When it is missing everywhere for a day the turn
has failed, and is tried again.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from typing import Optional

import numpy as np

from app.collectors.rain_chance import RAIN_CHANCE_MODEL
from app.services import daily_minimum as dm
from app.services.station_turns import Answers, StationTurns, flag_is_on, request

ENV_FLAG = "VIGIE_RAIN_MEAN_SHADOW"
#: Ten hours after each run of 00, 06, 12 and 18 UTC: the models have it, and the daily minimum (ADR 0116) has made its own reads.
TURNS_UTC = (4, 10, 16, 22)
KEEP_DAYS = 400  # a year, to learn on every season
RAIN, CHANCE = "precipitation", "precipitation_probability"
DAYS_AHEAD = (1, 2, 3, 4, 5)
#: The last three hours of the last day end at the first hour of the day after.
FORECAST_DAYS = DAYS_AHEAD[-1] + 2
#: What the mean is made of. ICON-EU and the models of Météo-France do not reach the end of the fifth day.
NEAR, FAR = dm.MODELS, ("ecmwf_ifs", "ncep_gfs013")
MEAN_OF = {1: NEAR, 2: NEAR, 3: NEAR, 4: FAR, 5: FAR}
#: Not in the mean: what ``/v1/point`` serves once the models of Météo-France end, to be compared with it.
SERVED_LATER = "best_match"
OF_THE_WORLD = (*dm.WORLD, SERVED_LATER)
MODELS = (dm.FRENCH, *OF_THE_WORLD)
STEP_H = 3
STEPS = 24 // STEP_H


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return flag_is_on(ENV_FLAG, env)


def hours_of_day(at: np.ndarray, values: np.ndarray, midnight: int) -> np.ndarray:
    """``(places, STEPS, STEP_H)``: the hours of the UTC day that starts at ``midnight``, from ``values`` ``(places, hours)`` at the hours ``at``.
    Open-Meteo gives an hour of rain at its end: the first is the one of 01:00, the last the one of the next midnight. ``NaN`` when the answer does
    not have them all."""
    here = (at > midnight) & (at <= midnight + 86400)
    if here.sum() != 24:
        return np.full((len(values), STEPS, STEP_H), np.nan)
    return values[:, here].reshape(len(values), STEPS, STEP_H)


def mean_of(rain: np.ndarray, ahead: int) -> np.ndarray:
    """The mean of the models of the day ``ahead``, from ``rain`` (one row a model of ``MODELS``). ``NaN`` where one of them says nothing."""
    return rain[[MODELS.index(model) for model in MEAN_OF[ahead]]].mean(axis=0)


class RainMeanPilot(StationTurns):
    """Works out and stores the mean while the application runs."""

    about, what = "rain of several models", "their forecast"
    folder, turns_utc, keep_days = "rain-mean-shadow", TURNS_UTC, KEEP_DAYS

    async def ask(self, places: dm.Places, part: slice) -> tuple[bytes, ...]:
        french = await self.french.hours_of_places(request(places, part, RAIN, (dm.FRENCH,), FORECAST_DAYS))
        world = await self.world.hours_of_places(request(places, part, RAIN, OF_THE_WORLD, FORECAST_DAYS))
        return french, world, await self.world.hours_of_places(request(places, part, CHANCE, (RAIN_CHANCE_MODEL,), FORECAST_DAYS))

    def store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: Answers, started: float) -> None:
        places = model.places
        midnights = [turn // 86400 * 86400 + 86400 * ahead for ahead in DAYS_AHEAD]
        rain = np.full((len(MODELS), len(midnights), len(places.lat), STEPS), np.nan)
        chance = np.full(rain.shape[1:], np.nan)
        for part, (french, world, share) in answers:
            count = len(places.lat[part])
            by_model = []
            for answer, names in ((french, [RAIN]), (world, [f"{RAIN}_{name}" for name in OF_THE_WORLD])):
                at, hours = dm.hours_of(json.loads(answer), count, names, unit="mm")
                by_model += [(at, own) for own in hours]
            at, (members,) = dm.hours_of(json.loads(share), count, [CHANCE], unit="%")
            for k, midnight in enumerate(midnights):
                for i, (own_at, own) in enumerate(by_model):
                    rain[i, k, part] = hours_of_day(own_at, own, midnight).sum(axis=2)
                # The ensemble has steps of three hours, six at its far end: the share is the one at their end, and Open-Meteo carries over the others.
                chance[k, part] = hours_of_day(at, members, midnight)[:, :, -1]
        mean = np.stack([mean_of(rain[:, k], ahead) for k, ahead in enumerate(DAYS_AHEAD)])
        # Each day has its own models: what is known of the fifth says nothing of the first.
        needed = np.stack([mean, chance, rain[MODELS.index(SERVED_LATER)]])
        if not np.isfinite(needed).any(axis=(2, 3)).all():
            raise ValueError("a model says nothing at every station for a whole day")
        self.files.write(
            turn,
            read_utc=read_utc,
            station=places.station,
            day_utc=np.array(midnights, np.int64),
            models=np.array(MODELS),
            rain_mm=rain.astype(np.float32),
            mean_mm=mean.astype(np.float32),
            chance_pct=chance.astype(np.float32),
            seconds=time.perf_counter() - started,
        )
