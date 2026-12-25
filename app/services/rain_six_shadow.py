"""The chance of rain of the next five days learned on six models, worked out in shadow at public stations: stored next to the database and served to
nobody (ADR 0122).

On when ``VIGIE_RAIN_SIX_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read nor worked out). It needs our own Open-Meteo,
which has to copy the rain of ``ecmwf_aifs025_single`` and ``cmc_gem_gdps_15km`` too, and the vigie-meteo gateway: **the public API is never asked**.

At the same stations and hours as the plain mean of ADR 0121 (``app/services/station_turns.py``), into ``rain-six-shadow/<day>/<turn>.npz``.

**A model that is missing does not stop the others.** Each is asked alone. What one does not say is taken from the last turn, and the file tells how old
what was used is (``age_h``): the time since a turn first read those very values. An Open-Meteo whose copy of a model has stopped goes on answering
with the last run it has, so an answer that never changes ages in the same way. Past ``TOO_OLD_S``, the model is left out (``used``), and the
calculation does without it, as it learned to.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional

import numpy as np

from app import clock
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.services import daily_minimum as dm
from app.services import rain_six_models as six
from app.services.rain_mean_shadow import KEEP_DAYS, RAIN, TURNS_UTC
from app.services.shadow_files import ShadowFiles
from app.services.station_turns import Answers, StationTurns, flag_is_on, request, turn_of

log = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_RAIN_SIX_SHADOW"
#: How long a turn waits for a model that has just gone silent, asked again every five minutes, before it does without.
PATIENCE_S = 1800
#: A day: the oldest the trial took what a model had said in place of what it says (ADR 0122).
TOO_OLD_S = 86400
STEP_S = 3600 * six.STEP_H
#: A day more than the calculation reads: what a model said yesterday still reaches the end of the fifth day.
STEPS_KEPT = six.STEPS_READ + 86400 // STEP_S
FORECAST_DAYS = six.DAYS_AHEAD[-1] + 3
#: As far back as a file still tells something of today.
TURNS_BACK = range(6, 3 * STEPS_KEPT, 6)


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return flag_is_on(ENV_FLAG, env)


def by_steps(at: np.ndarray, rain: np.ndarray, midnight: int) -> np.ndarray:
    """``(places, STEPS_KEPT)`` from ``midnight``: the rain of each three hours, from ``rain`` ``(places, hours)`` at the hours ``at``. Open-Meteo gives an
    hour of rain at its end. ``NaN`` where one of the three hours is not told."""
    hours = np.full((len(rain), STEPS_KEPT * six.STEP_H), np.nan)
    column = (at - midnight) // 3600 - 1
    here = (column >= 0) & (column < hours.shape[1])
    hours[:, column[here]] = rain[:, here]
    return hours.reshape(len(rain), STEPS_KEPT, six.STEP_H).sum(axis=2)


@dataclass(frozen=True)
class Told:
    """What the file of a turn says of each model."""

    midnight: int
    rain: np.ndarray  # (models, places, STEPS_KEPT) from midnight
    first_read: np.ndarray  # the turn that first read these values
    heard: np.ndarray  # whether the model answered at this very turn
    used: np.ndarray

    def seen_from(self, midnight: int) -> np.ndarray:
        """``rain`` from another midnight, ``NaN`` where nothing was read."""
        moved = np.full(self.rain.shape, np.nan)
        past = (midnight - self.midnight) // STEP_S
        if 0 <= past < STEPS_KEPT:
            moved[..., : STEPS_KEPT - past] = self.rain[..., past:]
        return moved


def same_run(rain: np.ndarray, before: np.ndarray, was_used: np.ndarray) -> np.ndarray:
    """Whether what each model says is, to the last decimal, what it said before. Without a drop of rain, nothing can be told: it is taken as new,
    unless the model was already left out for its age."""
    both = np.isfinite(rain) & np.isfinite(before)
    told_apart = np.where(was_used, (both & (before > 0)).any(axis=(1, 2)), both.any(axis=(1, 2)))
    return told_apart & ((rain == before) | ~both).all(axis=(1, 2))


class RainSixPilot(StationTurns):
    """Works out and stores the chances while the application runs."""

    about, what = "rain of six models", "their forecast"
    folder, turns_utc, keep_days = "rain-six-shadow", TURNS_UTC, KEEP_DAYS

    def __init__(self, french: MeteoFranceWeatherCollector, world: OpenMeteoCollector, files: Optional[ShadowFiles] = None) -> None:
        super().__init__(french, world, files)
        self._turn: Optional[int] = None
        self._answers: dict[tuple[str, int], bytes] = {}  # of the turn in progress: only what is missing is asked again
        self._down: set[str] = set()  # models that failed at this attempt: not asked for the other places

    async def check(self) -> bool:
        turn = turn_of(clock.wall(), self.turns_utc)
        if turn != self._turn:
            self._turn, self._answers = turn, {}
        self._down.clear()
        return await super().check()

    async def ask(self, places: dm.Places, part: slice) -> tuple[bytes, ...]:
        """The answer of each model, empty when it could not be read."""
        for source in six.SOURCES:
            if source in self._down or (source, part.start) in self._answers:
                continue
            server = self.french if source == dm.FRENCH else self.world
            try:
                self._answers[source, part.start] = await server.hours_of_places(request(places, part, RAIN, (source,), FORECAST_DAYS))
            except Exception as error:  # a model that is missing does not stop the others
                self._down.add(source)
                log.debug("%s, in shadow: %s was not read (%s)", self.about, source, self.redact(f"{type(error).__name__}: {error}"))
        return tuple(self._answers.get((source, part.start), b"") for source in six.SOURCES)

    def told(self, turn: int, places: dm.Places) -> Optional[Told]:
        """What a turn stored, or ``None`` without a file that can be read, of these models at these places."""
        try:
            with np.load(self.files.path(turn), allow_pickle=False) as z:
                rain = z["rain_mm"].astype(np.float64)
                same_places = np.array_equal(z["station"], places.station) and rain.shape == (len(six.SOURCES), len(places.station), STEPS_KEPT)
                if tuple(z["models"].tolist()) != six.SOURCES or not same_places:
                    return None
                heard = (z["age_h"] >= 0) & ~z["from_before"]
                return Told(turn // 86400 * 86400, rain, z["first_read_utc"], heard, z["used"])
        except FileNotFoundError:
            return None
        except Exception as error:  # cut short by a power failure: as if it were not there
            log.warning("%s, in shadow: the file of %d cannot be read (%s)", self.about, turn, type(error).__name__)
            return None

    def store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: Answers, started: float) -> None:
        places, midnight = model.places, turn // 86400 * 86400
        rain = np.full((len(six.SOURCES), len(places.lat), STEPS_KEPT), np.nan)
        for i in range(len(six.SOURCES)):
            try:
                for part, said in answers:
                    at, (hours,) = dm.hours_of(json.loads(said[i]), len(places.lat[part]), [RAIN], unit="mm")
                    # As it will be read back from the file: a value that has not changed is then the very same.
                    rain[i, part] = by_steps(at, hours, midnight).astype(np.float32)
            except Exception:  # not the hours of these places, in one part: nothing is taken from the others, and the five other models go on
                rain[i] = np.nan
        heard = np.isfinite(rain).any(axis=(1, 2))
        self._answers = {key: said for key, said in self._answers.items() if heard[six.SOURCES.index(key[0])]}
        last = next((found for found in (self.told(turn - 3600 * hours, places) for hours in TURNS_BACK) if found is not None), None)
        waited = ~heard if last is None else ~heard & last.heard  # one that was silent already is not waited for again
        if not heard.any() or (waited.any() and read_utc - turn < PATIENCE_S):
            raise ValueError(f"nothing from {', '.join(np.array(six.SOURCES)[~heard])}")

        first_read = np.full(len(rain), turn, np.int64)
        from_before = np.zeros(len(rain), bool)
        if last is not None:
            before = last.seen_from(midnight)
            from_before = ~heard & np.isfinite(before).any(axis=(1, 2))
            rain = np.where(from_before[:, None, None], before, rain)
            first_read = np.where(from_before | same_run(rain, before, last.used), last.first_read, first_read)
        known = heard | from_before
        used = known & (turn - first_read <= TOO_OLD_S)
        yesterday = self.told(turn - 86400, places)
        chance = six.chances_of_days(
            np.where(used[:, None, None], rain, np.nan),
            np.full(rain.shape, np.nan) if yesterday is None else np.where(yesterday.used[:, None, None], yesterday.seen_from(midnight), np.nan),
            places.alt_m,
            six.load(),
        )
        if not used.all():
            log.warning("%s, in shadow: worked out without %s", self.about, ", ".join(np.array(six.SOURCES)[~used]))
        self.files.write(
            turn,
            read_utc=read_utc,
            station=places.station,
            day_utc=np.array([midnight + 86400 * ahead for ahead in six.DAYS_AHEAD], np.int64),
            models=np.array(six.SOURCES),
            rain_mm=rain.astype(np.float32),
            first_read_utc=first_read,
            age_h=np.where(known, (turn - first_read) // 3600, -1).astype(np.int16),
            from_before=from_before,
            used=used,
            thresholds_mm=np.array(six.THRESHOLDS_MM),
            chance=chance.astype(np.float32),
            seconds=time.perf_counter() - started,
        )
        self._answers = {}
