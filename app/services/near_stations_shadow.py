"""The temperature of the next 24 hours corrected by the stations around, worked out in shadow at public stations beside the one that is served, and served
to nobody (ADR 0126).

On when ``VIGIE_NEAR_STATIONS_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read nor worked out). It needs the vigie-meteo gateway
and the key of Météo-France's stations. **Nothing else is asked, Open-Meteo's public API least of all.**

Eight times a day (``TURNS_UTC``), twenty minutes after the hour, the forecast of the gateway and what the stations measured at the round hours are read at the
1,015 stations of ``app/data/near-stations.npz``: 150 where the correction is judged, and their neighbours. What ``app/services/near_stations.py`` makes of them is
written to ``near-stations-shadow/<day>/<turn>.npz``.

**Two forecasts are read, in the same requests.** The one that is served (``meteofrance_seamless``) is, for its first hours, an AROME worked out again every hour.
The recipe was learned on the errors of AROME HD, worked out every three hours, and corrects that one. What is judged is the corrected AROME HD against what is
served, not against AROME HD.
 **The files are the only memory**: the errors of the last two weeks are read again from them at each turn, so a
restart loses nothing.

**Where something is missing there is no correction, and the file says why** (``REASONS``). A station that is silent, frozen or impossible is not a neighbour.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from typing import Any, Optional

import numpy as np

from app import clock
from app.collectors.meteofrance_obs import GroundReading, MeteoFranceObsCollector
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.services import daily_minimum as dm
from app.services import near_stations as ns
from app.services.read_ahead import ReadAhead
from app.services.shadow_files import ShadowFiles, beside_the_database
from app.services.station_turns import PLACES_A_REQUEST, flag_is_on, request, turn_of

log = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_NEAR_STATIONS_SHADOW"
HOUR_S = 3600
STEP_H = 3
TURNS_UTC = tuple(range(0, 24, STEP_H))
#: 99 stations in 100 have sent their measure of the hour ten minutes after it (six hours of 2026-12-25).
AFTER_S = 20 * 60
#: How long what does not answer is asked again, every five minutes, before the turn is written without it.
PATIENCE_S = 30 * 60
KEEP_DAYS = 400  # judged over a winter, then over a summer
#: A forecast that has said the same for so long comes from a run older than any the recipe was learned on (15 hours).
OLD_FORECAST_S = 12 * HOUR_S
#: The forecast the recipe was learned on, and is added to.
AROME = "meteofrance_arome_france_hd"
FORECASTS = (AROME, dm.FRENCH)  # what is corrected, what is served
UNKNOWN = np.iinfo(np.int16).min

#: Why an hour of a place has no correction; the first one is that it has one.
REASONS = ("corrected", "no forecast", "old forecast", "no station near", "no measure around at this hour", "too few measures before")
CORRECTED, NO_FORECAST, OLD_FORECAST, NO_STATION, NO_MEASURE, TOO_FEW = range(len(REASONS))


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return flag_is_on(ENV_FLAG, env)


def packed(value: np.ndarray, a_degree: int) -> np.ndarray:
    """Whole numbers, ``a_degree`` of them to a degree; ``UNKNOWN`` where there is no value."""
    return np.where(np.isfinite(value), np.rint(np.nan_to_num(value) * a_degree), UNKNOWN).astype(np.int16)


def unpacked(stored: np.ndarray, a_degree: int) -> np.ndarray:
    return np.where(stored == UNKNOWN, np.nan, stored / a_degree)


def forecast_of(answer: Any, alt_m: np.ndarray, turn: int) -> np.ndarray:
    """``(FORECASTS, places, 48)``: the 24 hours that end with the turn, then the 24 to come. ``ValueError`` when the answer is not made of temperatures at these
    heights."""
    at, told = dm.hours_of(answer, len(alt_m), [f"{dm.VARIABLE}_{model}" for model in FORECASTS])
    heights = [place.get("elevation") for place in (answer if isinstance(answer, list) else [answer])]
    if not all(isinstance(height, (int, float)) and abs(height - asked) <= 1 for height, asked in zip(heights, alt_m, strict=True)):
        raise ValueError("not at the height that was asked")
    if (np.abs(told[~np.isnan(told)]) > 70).any():
        raise ValueError("not a temperature")
    hours = np.full((*told.shape[:2], 48), np.nan)
    column = (at - turn) // HOUR_S + 23
    here = (column >= 0) & (column < 48)
    hours[..., column[here]] = told[..., here]
    return hours


class NearStationsPilot(ReadAhead):
    """Reads, works out and stores while the application runs."""

    about, what = "temperature corrected by the stations around", "the forecast or the measures"

    def __init__(self, french: MeteoFranceWeatherCollector, stations: MeteoFranceObsCollector, files: Optional[ShadowFiles] = None) -> None:
        super().__init__()
        self.french, self.stations = french, stations
        self.files = ShadowFiles(beside_the_database("near-stations-shadow"), KEEP_DAYS) if files is None else files
        self._done: Optional[int] = None
        self._turn: Optional[int] = None
        self._measured: dict[int, np.ndarray] = {}  # of the turn in progress, by hour: only what is missing is asked again
        self._forecast: Optional[tuple[int, np.ndarray]] = None  # when it was read, and what it says

    def redact(self, text: str) -> str:
        return self.french.redact(self.stations.redact(text))

    async def check(self) -> bool:
        now = clock.wall()
        turn = turn_of(now - AFTER_S, TURNS_UTC)
        if turn is None or turn == self._done or not self.may_ask(turn):
            return False
        if await clock.run_blocking(self.files.path(turn).exists):
            self._done = turn
            return False
        started = time.perf_counter()
        if turn != self._turn:
            self._turn, self._measured, self._forecast = turn, {}, None
        try:
            recipe = await clock.run_blocking(ns.load)
            before = await clock.run_blocking(self.recall, turn, recipe)
            missing = [said for said in (await self._read_measures(turn, before[0], recipe), await self._read_forecast(turn, recipe)) if said]
            if missing and clock.wall() - turn < AFTER_S + PATIENCE_S:
                raise ValueError("; ".join(missing))
            await clock.run_blocking(self.store, turn, recipe, before, started)
        except Exception:
            self.note_failure(turn, 1, cheap=1)  # what did not answer, or a disk that is full: tried again every five minutes
            raise
        if missing:
            log.warning("%s, in shadow: the turn of %d was written without what was not read (%s)", self.about, turn, self.redact("; ".join(missing)))
        self._done, self._measured, self._forecast = turn, {}, None
        self._failed.clear()
        return True

    async def _read_measures(self, turn: int, known: np.ndarray, recipe: ns.Recipe) -> str:
        """The packages of the hours of the last day that no file holds: three a turn, 24 at the first one. Only the hour of the turn is waited for, and told when it
        could not be read; an older one is asked again at the next turn."""
        failures: list[str] = []
        for back in range(24):
            hour = turn - HOUR_S * back
            if hour in self._measured or np.isfinite(known[:, -1 - back]).any():
                continue
            try:
                self._measured[hour] = by_station(await self.stations.ground_at(hour), recipe.station)
            except Exception as error:
                failures.append(f"the measures of {back} h ago: {type(error).__name__}: {error}")
                log.debug("%s, in shadow: %s", self.about, self.redact(failures[-1]))
                if back == 0 or len(failures) > 1:  # the provider does not answer: it is not asked for the others now
                    break
        return "" if turn in self._measured or np.isfinite(known[:, -1]).any() else failures[0]

    async def _read_forecast(self, turn: int, recipe: ns.Recipe) -> str:
        if self._forecast is not None:
            return ""
        read_utc, parts = int(clock.wall()), []
        places = dm.Places(recipe.station, recipe.lat, recipe.lon, recipe.alt_m, recipe.alt_m)
        try:
            for start in range(0, len(recipe.station), PLACES_A_REQUEST):
                part = slice(start, start + PLACES_A_REQUEST)
                answer = await self.french.hours_of_places({**request(places, part, dm.VARIABLE, FORECASTS, 2), "past_days": "1"})
                parts.append(await clock.run_blocking(lambda said=answer, alt_m=recipe.alt_m[part]: forecast_of(json.loads(said), alt_m, turn)))
        except Exception as error:
            return f"the forecast: {type(error).__name__}: {error}"
        told = np.concatenate(parts, axis=1)
        if not np.isfinite(told[0, :, 24:]).any():
            return "the forecast: AROME says nothing"
        self._forecast = (read_utc, told)
        return ""

    def recall(self, turn: int, recipe: ns.Recipe) -> tuple[np.ndarray, np.ndarray, Optional[tuple[int, int, np.ndarray]]]:
        """What the files of the last two weeks say: the measures and the forecasts ``(stations, HOURS_BACK)`` up to the hour of the turn, the last file read
        having the last word on an hour, and of the last one its turn, since when its forecast says the same, and that forecast."""
        measured = np.full((len(recipe.station), ns.HOURS_BACK), np.nan)
        forecast, last = measured.copy(), None
        for past in range(turn - HOUR_S * (ns.HOURS_BACK // STEP_H * STEP_H + 24 - STEP_H), turn, HOUR_S * STEP_H):
            try:
                with np.load(self.files.path(past), allow_pickle=False) as z:
                    if not np.array_equal(z["station"], recipe.station):
                        continue
                    told = [unpacked(z[name], 10) for name in ("measured_tenths", "forecast_tenths")]
                    ahead = (past, int(z["same_since_utc"]), z["arome_tenths"])
            except FileNotFoundError:
                continue
            except Exception as error:  # cut short by a power failure: as if it were not there
                log.warning("%s, in shadow: the file of %d cannot be read (%s)", self.about, past, type(error).__name__)
                continue
            end = ns.HOURS_BACK - (turn - past) // HOUR_S  # the column after the hour of that turn
            columns = np.arange(max(0, end - 24), end)
            for kept, said in zip((measured, forecast), told, strict=True):
                said = said[:, 24 - len(columns) :]
                kept[:, columns] = np.where(np.isfinite(said), said, kept[:, columns])
            if ahead[1]:
                last = ahead
        return measured, forecast, last

    def store(self, turn: int, recipe: ns.Recipe, before: tuple[np.ndarray, np.ndarray, Optional[tuple[int, int, np.ndarray]]], started: float) -> None:
        measured, forecast, last = before
        for hour, said in self._measured.items():
            measured[:, (hour - turn) // HOUR_S - 1] = said
        read_utc, (told, by_vigie) = self._forecast if self._forecast is not None else (0, np.full((len(FORECASTS), len(recipe.station), 48), np.nan))
        forecast[:, -24:] = np.where(np.isfinite(told[:, :24]), told[:, :24], forecast[:, -24:])
        arome, served = told[recipe.judged, 24:], by_vigie[recipe.judged, 24:]

        same_since = turn if read_utc else 0  # since which turn the forecast says the same: a copy that has stopped goes on answering
        if read_utc and last is not None and (moved := (turn - last[0]) // HOUR_S) < 24:
            now, then = packed(arome, 10)[:, : 24 - moved], last[2][:, moved:]
            both = (now != UNKNOWN) & (then != UNKNOWN)
            if both.any() and ((now == then) | ~both).all():
                same_since = last[1]

        errors, aside = ns.errors_of(measured, forecast)
        signals = ns.signals_of(errors, recipe.neighbour, recipe.weight)
        corrected = ns.corrected(arome, signals, recipe.coefficients)
        reason = np.full(arome.shape, CORRECTED, np.uint8)
        # From the last looked at to the first: the first that holds is the one written.
        reason[~np.isfinite(signals).all(axis=-1)] = TOO_FEW
        reason[~np.isfinite(signals[..., 0])] = NO_MEASURE
        reason[~(recipe.weight > 0).any(axis=1)] = NO_STATION
        if read_utc and turn - same_since >= OLD_FORECAST_S:
            reason[:] = OLD_FORECAST
        reason[~np.isfinite(arome)] = NO_FORECAST
        corrected[reason != CORRECTED] = np.nan

        self.files.write(
            turn,
            read_utc=read_utc,  # when the forecast was asked; 0 when it was not read
            worked_out_utc=int(clock.wall()),
            same_since_utc=same_since,
            station=recipe.station,
            measured_tenths=packed(measured[:, -24:], 10),  # the 24 hours that end with the turn
            forecast_tenths=packed(forecast[:, -24:], 10),  # what AROME said of them, in the last run that began before each
            aside=aside[:, -24:],
            judged=recipe.station[recipe.judged],
            kind=recipe.kind,
            neighbour=np.where(recipe.weight > 0, recipe.station[recipe.neighbour], 0),
            used=(recipe.weight > 0) & np.isfinite(errors[recipe.neighbour, -1]),  # those that told their error of the hour of the turn
            arome_tenths=packed(arome, 10),  # 1 to 24 hours after the turn, like the three below
            served_tenths=packed(served, 10),
            corrected_hundredths=packed(corrected, 100),
            signals_hundredths=packed(signals, 100),
            reason=reason,
            reasons=np.array(REASONS),
            seconds=time.perf_counter() - started,
        )


def by_station(readings: list[GroundReading], station: np.ndarray) -> np.ndarray:
    """The temperature of each of ``station``, ``NaN`` for one that is silent. ``ValueError`` when more than half are: the package is not whole, and is asked again."""
    told = {reading.station: reading.temp_c for reading in readings}
    measured = np.array([told.get(int(number), np.nan) for number in station])
    if (there := int(np.isfinite(measured).sum())) * 2 < len(station):
        raise ValueError(f"only {there} of our {len(station)} stations are in the package")
    return measured
