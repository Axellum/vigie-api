"""What the calculations in shadow share when they read forecasts at public stations, a few turns a day (ADR 0116, 0121, 0122, 0124).

The stations are the 279 of ``app/data/daily-minimum.npz``. They are asked by parts, of the vigie-meteo gateway and of our own Open-Meteo: **the
public API is never asked**. A turn that fails is tried again every five minutes for two hours, then left: no file says that nothing is known. A
turn already written before a restart is not worked out again.
"""

from __future__ import annotations

import logging
import os
import time
from abc import abstractmethod
from collections.abc import Collection, Mapping, Sequence
from typing import Optional

from app import clock
from app.collectors.grid import coord_str
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.services import daily_minimum as dm
from app.services.read_ahead import ReadAhead
from app.services.shadow_files import ShadowFiles, beside_the_database

LATE_S = 2 * 3600
PLACES_A_REQUEST = 50

#: What each request answered, by part of the places.
Answers = list[tuple[slice, tuple[bytes, ...]]]


def flag_is_on(flag: str, env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned a shadow on (off by default)."""
    return (os.environ if env is None else env).get(flag, "0").strip().lower() in {"1", "true", "yes", "on"}


def turn_of(now: float, turns_utc: Sequence[int]) -> Optional[int]:
    """The turn to work out at ``now`` (UTC seconds), or ``None`` between two."""
    midnight = int(now // 86400) * 86400
    return next((midnight + 3600 * hour for hour in turns_utc if 0 <= now - midnight - 3600 * hour < LATE_S), None)


def request(places: dm.Places, part: slice, variable: str, models: Sequence[str], forecast_days: int) -> dict[str, str]:
    """The hours of today and of the next days, at the height of each place."""
    return {
        "latitude": ",".join(coord_str(lat) for lat in places.lat[part]),
        "longitude": ",".join(coord_str(lon) for lon in places.lon[part]),
        "elevation": ",".join(f"{alt:.0f}" for alt in places.alt_m[part]),
        "hourly": variable,
        "models": ",".join(models),
        "timezone": "GMT",
        "timeformat": "unixtime",
        "forecast_days": str(forecast_days),
    }


class StationTurns(ReadAhead):
    """Reads the forecasts at the stations at its own hours, and stores what a subclass makes of them."""

    folder: str
    turns_utc: tuple[int, ...]
    keep_days: int

    def __init__(self, french: MeteoFranceWeatherCollector, world: OpenMeteoCollector, files: Optional[ShadowFiles] = None) -> None:
        super().__init__()
        self.french, self.world = french, world
        self.files = ShadowFiles(beside_the_database(self.folder), self.keep_days) if files is None else files
        self._done: Optional[int] = None

    @abstractmethod
    async def ask(self, places: dm.Places, part: slice) -> tuple[bytes, ...]:
        """The answers for a part of the places. What fails is raised."""

    @abstractmethod
    def store(self, turn: int, read_utc: int, model: dm.DailyMinimum, answers: Answers, started: float) -> None:
        """Works out and writes the file of the turn. ``ValueError`` when there is nothing to write."""

    def redact(self, text: str) -> str:
        return self.french.redact(self.world.redact(text))

    async def check(self) -> bool:
        turn = turn_of(clock.wall(), self.turns_utc)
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
                answers.append((part, await self.ask(model.places, part)))
            await clock.run_blocking(self.store, turn, read_utc, model, answers, started)
        except Exception:
            self.note_failure(turn, 1, cheap=1)  # both servers are ours: asked again every five minutes
            raise
        self._done = turn
        self._failed.clear()
        return True


class OneByOne(StationTurns):
    """Asks each model alone, so that one that is missing does not stop the others, and asks again only for what is missing (ADR 0122)."""

    sources: tuple[str, ...]
    at_the_gateway: Collection[str] = frozenset({dm.FRENCH})  # our own Open-Meteo has the others
    variable: str
    forecast_days: int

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
        for source in self.sources:
            if source in self._down or (source, part.start) in self._answers:
                continue
            server = self.french if source in self.at_the_gateway else self.world
            try:
                asked = request(places, part, self.variable, (source,), self.forecast_days)
                self._answers[source, part.start] = await server.hours_of_places(asked)
            except Exception as error:  # a model that is missing does not stop the others
                self._down.add(source)
                log = logging.getLogger(type(self).__module__)
                log.debug("%s, in shadow: %s was not read (%s)", self.about, source, self.redact(f"{type(error).__name__}: {error}"))
        return tuple(self._answers.get((source, part.start), b"") for source in self.sources)

    def keep_only(self, sources: Collection[str]) -> None:
        """Forgets the answers of the other models: they are asked again at the next attempt."""
        self._answers = {key: said for key, said in self._answers.items() if key[0] in sources}
