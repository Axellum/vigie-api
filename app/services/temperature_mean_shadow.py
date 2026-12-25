"""The temperature of the next five days as the mean of several models, worked out in shadow at public stations beside the one that is served, and
served to nobody (ADR 0124).

On when ``VIGIE_TEMPERATURE_MEAN_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read nor worked out). It needs our own
Open-Meteo and the vigie-meteo gateway: **the public API is never asked**. The models are ``MODELS`` of ``app/services/temperature_mean.py``.

Four times a day (``TURNS_UTC``), at the 279 stations of ``app/data/daily-minimum.npz``, into ``temperature-mean-shadow/<day>/<turn>.npz``
(``app/services/station_turns.py``): what each model said, hour by hour, their mean, and what Vigie serves (``served_of``).

**The height comes first.** Each request carries the height of the station: Open-Meteo brings each model from its own ground to that height, 6.5 °C a
kilometre, before anything is averaged. An answer that is not for the height asked is not used.

**A model that is missing does not stop the others.** What it does not say is taken from the last turn, and counts for less as it gets old. An
Open-Meteo whose copy of a model has stopped goes on answering with the last run it has: an answer that never changes ages in the same way.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Optional

import numpy as np

from app import clock
from app.collectors.meteofrance_weather import (
    HOURLY_FORECAST_HOURS,
    MeteoFranceWeatherCollector,
    with_later_temperatures,
    with_temp_hours,
)
from app.collectors.weather import OpenMeteoCollector, temp_hourly_of
from app.models.schemas import HourlyWeatherPoint
from app.services import daily_minimum as dm
from app.services import temperature_mean as tm
from app.services.shadow_files import ShadowFiles
from app.services.station_turns import Answers, OneByOne, flag_is_on

log = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_TEMPERATURE_MEAN_SHADOW"
#: Eleven hours after each run of 00, 06, 12 and 18 UTC: the slowest, the British, is out in seven. An hour after the rain in shadow.
TURNS_UTC = (5, 11, 17, 23)
KEEP_DAYS = 500  # judged over a winter and a summer, read once they are over
#: Not in the mean: what ``/v1/point`` serves after the models of Météo-France.
SERVED_LATER = "best_match"
DAYS_AHEAD = (1, 2, 3, 4, 5)
#: From the midnight (UTC) of the turn. A day more than is judged: what a model said yesterday still reaches the end of the fifth day.
HOURS_KEPT = 24 * (DAYS_AHEAD[-1] + 2)
#: How long a turn waits for a model that has just gone silent, asked again every five minutes, before it does without.
PATIENCE_S = 1800
#: As far back as a file still tells something of today.
TURNS_BACK = range(6, HOURS_KEPT, 6)
UNKNOWN = np.iinfo(np.int16).min
#: No air near the ground was ever measured beyond: a larger number is not a temperature.
WARMEST_C = 70.0


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return flag_is_on(ENV_FLAG, env)


def packed(temperature: np.ndarray, a_degree: int) -> np.ndarray:
    """Whole numbers, ``a_degree`` of them to a degree; ``UNKNOWN`` where there is no value."""
    return np.where(np.isfinite(temperature), np.rint(np.nan_to_num(temperature) * a_degree), UNKNOWN).astype(np.int16)


def unpacked(stored: np.ndarray, a_degree: int) -> np.ndarray:
    return np.where(stored == UNKNOWN, np.nan, stored / a_degree)


def hours_from(answer: Any, alt_m: np.ndarray, midnight: int) -> np.ndarray:
    """``(places, HOURS_KEPT)`` from ``midnight``. ``ValueError`` when the answer is not made of temperatures at the heights ``alt_m``."""
    at, (told,) = dm.hours_of(answer, len(alt_m), [dm.VARIABLE])
    heights = [place.get("elevation") for place in (answer if isinstance(answer, list) else [answer])]
    if not all(isinstance(height, (int, float)) and abs(height - asked) <= 1 for height, asked in zip(heights, alt_m, strict=True)):
        raise ValueError("not at the height that was asked")
    if (np.abs(told[~np.isnan(told)]) > WARMEST_C).any():
        raise ValueError("not a temperature")
    hours = np.full((len(told), HOURS_KEPT), np.nan)
    column = (at - midnight) // 3600
    here = (column >= 0) & (column < HOURS_KEPT)
    hours[:, column[here]] = told[:, here]
    return hours


def served_of(french: np.ndarray, later: np.ndarray, alt_m: float, midnight: int, now: int) -> np.ndarray:
    """What ``temp_hourly`` of ``/v1/point`` says at ``now`` of a place in France, hour by hour from ``midnight``: the very functions that serve it, on the
    hours of Météo-France's models and on Open-Meteo's."""

    def points(hours: np.ndarray, before: float) -> list[HourlyWeatherPoint]:
        # An hour without a temperature is an hour all the same: the collectors keep it, for what else it says.
        told = [(midnight + 3600 * k, float(c) if np.isfinite(c) else None) for k, c in enumerate(hours)]
        # The felt temperature and the dew point have to be there to be joined, and are not looked at.
        return [HourlyWeatherPoint(time_utc=t, temp_c=c, feels_like_c=c, dew_point_c=c) for t, c in told if t < before]

    public = points(later, np.inf)
    hourly_part = {"hourly_all": public, "elevation_m": alt_m, "temp_hours": [(point.time_utc, point.temp_c) for point in public]}
    bundle: Optional[dict[str, Any]] = {"hourly_all": points(french, now // 3600 * 3600 + 3600 * HOURLY_FORECAST_HOURS)}
    bundle = with_temp_hours(with_later_temperatures(bundle, hourly_part, alt_m, now), hourly_part)
    served = np.full(HOURS_KEPT, np.nan)
    curve = temp_hourly_of(bundle, now)
    if curve is not None:
        first = (curve.start_utc - midnight) // 3600
        for k, temp in enumerate(curve.temp_c[: HOURS_KEPT - first]):
            served[first + k] = np.nan if temp is None else temp
    return served


@dataclass(frozen=True)
class Told:
    """What the file of a turn says of each model."""

    turn: int
    temperature: np.ndarray  # (models, places, HOURS_KEPT) from the midnight of the turn, whole tenths of a degree
    first_read: np.ndarray  # the turn that first read these values
    heard: np.ndarray  # whether the model answered at this very turn
    weight: np.ndarray

    def seen_from(self, midnight: int) -> np.ndarray:
        """``temperature`` from another midnight, ``UNKNOWN`` where nothing was read."""
        moved = np.full(self.temperature.shape, UNKNOWN, np.int16)
        past = (midnight - self.turn // 86400 * 86400) // 3600
        if 0 <= past < HOURS_KEPT:
            moved[..., : HOURS_KEPT - past] = self.temperature[..., past:]
        return moved


def same_run(said: np.ndarray, before: np.ndarray) -> np.ndarray:
    """Whether what each model says is, to the tenth, what it said before, at every hour both have."""
    both = (said != UNKNOWN) & (before != UNKNOWN)
    return both.any(axis=(1, 2)) & ((said == before) | ~both).all(axis=(1, 2))


class TemperatureMeanPilot(OneByOne):
    """Works out and stores the mean while the application runs."""

    about, what = "temperature of several models", "their forecast"
    folder, turns_utc, keep_days = "temperature-mean-shadow", TURNS_UTC, KEEP_DAYS
    variable, forecast_days = dm.VARIABLE, HOURS_KEPT // 24
    at_the_gateway = tm.AT_THE_GATEWAY

    def __init__(
        self,
        french: MeteoFranceWeatherCollector,
        world: OpenMeteoCollector,
        files: Optional[ShadowFiles] = None,
        models: Sequence[str] = tm.MODELS,
    ) -> None:
        super().__init__(french, world, files)
        self.models = tuple(models)
        #: What is served is read too, whatever is in the mean.
        self.sources = tuple(dict.fromkeys((*self.models, dm.FRENCH, SERVED_LATER)))

    def told(self, turn: int, places: dm.Places) -> Optional[Told]:
        """What a turn stored, or ``None`` without a file that can be read, of these models at these places."""
        try:
            with np.load(self.files.path(turn), allow_pickle=False) as z:
                said = z["model_tenths"]
                same_places = np.array_equal(z["station"], places.station) and said.shape == (len(self.models), len(places.station), HOURS_KEPT)
                if tuple(z["models"].tolist()) != self.models or not same_places:
                    return None
                return Told(turn, said, z["first_read_utc"], (z["age_h"] >= 0) & ~z["from_before"], z["weight"].astype(np.float64))
        except FileNotFoundError:
            return None
        except Exception as error:  # cut short by a power failure: as if it were not there
            log.warning("%s, in shadow: the file of %d cannot be read (%s)", self.about, turn, type(error).__name__)
            return None

    def store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: Answers, started: float) -> None:
        places, midnight = model.places, turn // 86400 * 86400
        read = np.full((len(self.sources), len(places.lat), HOURS_KEPT), np.nan)
        for i, source in enumerate(self.sources):
            try:
                for part, said in answers:
                    read[i, part] = hours_from(json.loads(said[i]), places.alt_m[part], midnight)
            except Exception:  # not the hours of these places, in one part: nothing is taken from the others, and the other models go on
                log.debug("%s, in shadow: what %s answered cannot be used", self.about, source)
                read[i] = np.nan
        answered = np.isfinite(read).any(axis=(1, 2))
        self.keep_only({source for i, source in enumerate(self.sources) if answered[i]})
        heard = answered[: len(self.models)]
        last = next((found for found in (self.told(turn - 3600 * hours, places) for hours in TURNS_BACK) if found is not None), None)
        waited = ~answered
        if last is not None:  # one that was silent already is not waited for again
            waited[: len(self.models)] &= last.heard
        if not heard.any() or (waited.any() and read_utc - turn < PATIENCE_S):
            raise ValueError(f"nothing from {', '.join(np.array(self.sources)[~answered])}")

        said = packed(read[: len(self.models)], 10)
        first_read = np.full(len(self.models), turn, np.int64)
        from_before = np.zeros(len(self.models), bool)
        if last is not None:
            before = last.seen_from(midnight)
            from_before = ~heard & (before != UNKNOWN).any(axis=(1, 2))
            said = np.where(from_before[:, None, None], before, said)
            first_read = np.where(from_before | same_run(said, before), last.first_read, first_read)
        age_h = np.where(heard | from_before, (turn - first_read) // 3600, -1)
        weight = tm.weights_of(age_h) if last is None else tm.weights_of(age_h, last.weight, (turn - last.turn) // 3600)
        mean, count = tm.mean_of(unpacked(said, 10), weight)

        served = np.full(mean.shape, np.nan)
        french, later = (self.sources.index(source) for source in (dm.FRENCH, SERVED_LATER))
        if answered[french] and answered[later]:  # without one of the two, Vigie serves something else, or an answer it kept: not told
            for j, alt_m in enumerate(places.alt_m):
                served[j] = served_of(read[french, j], read[later, j], float(alt_m), midnight, read_utc)
        if not (weight == 1).all():
            log.warning("%s, in shadow: %s", self.about, ", ".join(f"{m} counts for {w:.2f}" for m, w in zip(self.models, weight, strict=True) if w < 1))
        self.files.write(
            turn,
            read_utc=read_utc,
            worked_out_utc=int(clock.wall()),
            station=places.station,
            alt_m=places.alt_m,
            first_hour_utc=midnight,
            models=np.array(self.models),
            model_tenths=said,
            mean_hundredths=packed(mean, 100),
            served_tenths=packed(served, 10),
            count=count.astype(np.uint8),
            weight=weight.astype(np.float32),
            first_read_utc=first_read,
            age_h=age_h.astype(np.int16),
            from_before=from_before,
            seconds=time.perf_counter() - started,
        )
        self.keep_only(set())
