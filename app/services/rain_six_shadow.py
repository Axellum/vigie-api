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

from app.services import daily_minimum as dm
from app.services import rain_six_models as six
from app.services.rain_mean_shadow import FORECAST_DAYS, KEEP_DAYS, RAIN, TURNS_UTC
from app.services.station_turns import Answers, StationTurns, flag_is_on, request

log = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_RAIN_SIX_SHADOW"
#: How long a turn waits for a model that says nothing, asked again every five minutes, before it does without.
PATIENCE_S = 1800
#: A day: the oldest the trial took what a model had said in place of what it says (ADR 0122).
TOO_OLD_S = 86400
STEP_S = 3600 * six.STEP_H


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return flag_is_on(ENV_FLAG, env)


def by_steps(at: np.ndarray, rain: np.ndarray, midnight: int) -> np.ndarray:
    """``(places, STEPS_READ)`` from ``midnight``: the rain of each three hours, from ``rain`` ``(places, hours)`` at the hours ``at``. Open-Meteo gives an
    hour of rain at its end. ``NaN`` where one of the three hours is not told."""
    hours = np.full((len(rain), six.STEPS_READ * six.STEP_H), np.nan)
    column = (at - midnight) // 3600 - 1
    here = (column >= 0) & (column < hours.shape[1])
    hours[:, column[here]] = rain[:, here]
    return hours.reshape(len(rain), six.STEPS_READ, six.STEP_H).sum(axis=2)


@dataclass(frozen=True)
class Told:
    """What the models said at a turn: ``rain`` ``(models, places, STEPS_READ)`` from ``midnight``, and the turn that first read it."""

    midnight: int
    rain: np.ndarray
    first_read: np.ndarray

    def seen_from(self, midnight: int) -> np.ndarray:
        """``rain`` from another midnight, ``NaN`` where nothing was read."""
        moved = np.full(self.rain.shape, np.nan)
        past = (midnight - self.midnight) // STEP_S
        if 0 <= past < six.STEPS_READ:
            moved[..., : six.STEPS_READ - past] = self.rain[..., past:]
        return moved


def with_what_was_told(turn: int, midnight: int, rain: np.ndarray, last: Optional[Told]) -> tuple[Told, np.ndarray]:
    """What is known of each model at ``turn``, from what it says now (``NaN`` where it says nothing) and what the last turn knew of it; and which ones are
    not from this turn."""
    first_read = np.full(len(rain), turn, np.int64)
    silent = ~np.isfinite(rain).any(axis=(1, 2))
    if last is None:
        return Told(midnight, rain, first_read), silent
    before = last.seen_from(midnight)
    rain = np.where(silent[:, None, None], before, rain)
    both = np.isfinite(rain) & np.isfinite(before)
    unchanged = both.any(axis=(1, 2)) & ((rain == before) | ~both).all(axis=(1, 2))
    return Told(midnight, rain, np.where(unchanged, last.first_read, first_read)), silent


class RainSixPilot(StationTurns):
    """Works out and stores the chances while the application runs."""

    about, what = "rain of six models", "their forecast"
    folder, turns_utc, keep_days = "rain-six-shadow", TURNS_UTC, KEEP_DAYS

    async def ask(self, places: dm.Places, part: slice) -> tuple[bytes, ...]:
        """The answer of each model, empty when it could not be read."""
        said = []
        for source in six.SOURCES:
            server = self.french if source == dm.FRENCH else self.world
            try:
                said.append(await server.hours_of_places(request(places, part, RAIN, (source,), FORECAST_DAYS)))
            except Exception as error:  # a model that is missing does not stop the others
                log.debug("%s, in shadow: %s was not read (%s)", self.about, source, self.redact(f"{type(error).__name__}: {error}"))
                said.append(b"")
        return tuple(said)

    def told(self, turn: int) -> Optional[Told]:
        """What a turn stored, or ``None`` without its file."""
        try:
            with np.load(self.files.path(turn), allow_pickle=False) as z:
                if tuple(z["models"].tolist()) != six.SOURCES:
                    return None
                return Told(turn // 86400 * 86400, z["rain_mm"].astype(np.float64), z["first_read_utc"])
        except FileNotFoundError:
            return None

    def store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: Answers, started: float) -> None:
        places, midnight = model.places, turn // 86400 * 86400
        rain = np.full((len(six.SOURCES), len(places.lat), six.STEPS_READ), np.nan)
        for i in range(len(six.SOURCES)):
            try:
                for part, said in answers:
                    at, (hours,) = dm.hours_of(json.loads(said[i]), len(places.lat[part]), [RAIN], unit="mm")
                    # As it will be read back from the file: a value that has not changed is then the very same.
                    rain[i, part] = by_steps(at, hours, midnight).astype(np.float32)
            except ValueError:  # not the hours of these places, in one part: nothing is taken from the others
                rain[i] = np.nan
        silent = [source for source, own in zip(six.SOURCES, rain, strict=True) if not np.isfinite(own).any()]
        if len(silent) == len(six.SOURCES) or (silent and read_utc - turn < PATIENCE_S):
            raise ValueError(f"nothing from {', '.join(silent)}")
        earlier = [turn - 3600 * hours for hours in (6, 12, 18, 24)]
        last = next((found for found in map(self.told, earlier) if found is not None), None)
        now, from_before = with_what_was_told(turn, midnight, rain, last)
        known = np.isfinite(now.rain).any(axis=(1, 2))
        used = known & (turn - now.first_read <= TOO_OLD_S)
        day_before = self.told(turn - 86400)
        chance = six.chances_of_days(
            np.where(used[:, None, None], now.rain, np.nan),
            np.full(now.rain.shape, np.nan) if day_before is None else day_before.seen_from(midnight),
            places.alt_m,
            six.load(),
        )
        if not used.all():
            log.warning("%s, in shadow: worked out without %s", self.about, ", ".join(s for s, there in zip(six.SOURCES, used, strict=True) if not there))
        self.files.write(
            turn,
            read_utc=read_utc,
            station=places.station,
            day_utc=np.array([midnight + 86400 * ahead for ahead in six.DAYS_AHEAD], np.int64),
            models=np.array(six.SOURCES),
            rain_mm=now.rain.astype(np.float32),
            first_read_utc=now.first_read,
            age_h=np.where(known, (turn - now.first_read) // 3600, -1).astype(np.int16),
            from_before=from_before,
            used=used,
            thresholds_mm=np.array(six.THRESHOLDS_MM),
            chance=chance.astype(np.float32),
            seconds=time.perf_counter() - started,
        )
