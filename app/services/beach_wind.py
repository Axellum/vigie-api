"""The wind of the beaches of France for the next three days: that of the weather of the place (ADR 0152).

The surf page asks Open-Meteo for a wind without naming a model. An instance of our own that does not hold Météo-France's answers with ECMWF's, in a
cell of 9 km that is on land, some 6 km from the beach: a strong wind is told far too weak there. ``/v1/point`` reads Météo-France's models at the same
place, through the gateway. This module gives the beaches **the hours of the weather of the same cell**: speed, direction and gusts, those that are
told by several models included (ADR 0133 and 0145).

- **One beach** (``at``): the entries that the weather of the place keeps already (``MeteoFranceWeatherCollector.fetch_hours``, ``WindDirectionReader``),
  so that a beach and the weather of the same place tell the same number;
- **every beach** (``at_every``): one read of each of our two servers for the list of their cells, kept an hour or until midnight, when the days
  that several models tell change, and served three hours at most.

Never raises, and never holds an answer back for longer than ``WAIT_S``. Without Météo-France's hours the surf page tells what it told until then, and
so it does after their last hour, by a passage of ``SEAM_FADE_HOURS`` hours (``with_wind_of_place``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Optional, TypeVar

from app import clock
from app.attribution import credit_text
from app.collectors.grid import coord_str, snap_to_grid
from app.collectors.meteofrance_weather import (
    HOURLY_ASKED_HOURS,
    HOURLY_FORECAST_HOURS,
    LATER_HOURS,
    MODELS,
    MeteoFranceWeatherCollector,
    in_france_box,
)
from app.collectors.rain_chance import RAIN_CHANCE_KEEP_S
from app.collectors.surf import WIND_VARIABLES, Point, items_of
from app.collectors.weather import SEAM_FADE_HOURS, OpenMeteoCollector
from app.models.schemas import HourlyWeatherPoint
from app.services.gust_mean import with_mean_gusts
from app.services.wind_direction_mean import (
    WindDirectionReader,
    WindsOfModels,
    parse_winds,
    turn,
    wind_direction_params,
    with_mean_direction,
)

log = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_SURF_WIND_METEOFRANCE"
#: The models are updated every hour at best; the overview of the beaches was already kept three hours.
TTL_S, KEEP_S = 3600.0, 3 * 3600.0
RETRY_S = 300.0
WAIT_S = 3.0
PLACES_A_REQUEST = 100
_WARN_EVERY_S = 3600.0
_H = 3600
_T = TypeVar("_T")
Node = tuple[float, float]
HourOfWind = tuple[float, float, float]  # km/h, degrees it comes from, strongest gust of the hour (km/h)


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """On unless ``VIGIE_SURF_WIND_METEOFRANCE`` is ``0`` / ``false`` / ``no`` / ``off``."""
    return (os.environ if env is None else env).get(ENV_FLAG, "1").strip().lower() not in {"0", "false", "no", "off"}


@dataclass(frozen=True)
class WindOfPlace:
    """The wind that the weather of a place tells, by the start of the hour (UTC): every hour from the one in progress to ``last``, and those before
    it that are known."""

    hours: Mapping[int, HourOfWind]
    last: int
    attribution: Optional[str]


def wind_of_place(bundle: Mapping[str, Any], now_s: float) -> Optional[WindOfPlace]:
    """That of ``hourly_all``, up to the 72 hours that the weather tells and to the first hour that lacks one of the three; ``None`` when the hour
    in progress does."""
    known: dict[int, HourOfWind] = {
        p.time_utc: (p.wind_kmh, float(p.wind_deg), p.wind_gust_kmh)
        for p in bundle.get("hourly_all") or []
        if isinstance(p, HourlyWeatherPoint) and p.wind_kmh is not None and p.wind_deg is not None and p.wind_gust_kmh is not None
    }
    first = int(now_s) // _H * _H
    end = first
    while end in known and end < first + HOURLY_FORECAST_HOURS * _H:
        end += _H
    if end == first:
        return None
    return WindOfPlace({t: wind for t, wind in known.items() if t < end}, end - _H, bundle.get("attribution"))


def with_wind_of_place(wind: Mapping[str, Any], place: WindOfPlace) -> dict[str, Any]:
    """``wind`` (``parse_wind``: Open-Meteo's, with the gust of an hour at its end) with the hours of ``place``. In the hours after its last one, the
    difference between the two there fades out. ``wind`` is not changed: several beaches can share it."""
    row = {t: i for i, t in enumerate(wind["times"])}
    speeds, degs, gusts = (list(wind[name]) for name in WIND_VARIABLES)

    def read(series: list[Optional[float]], t: int) -> Optional[float]:
        return series[row[t]] if t in row else None

    speed, deg, gust = place.hours[place.last]
    there = read(speeds, place.last), read(degs, place.last), read(gusts, place.last + _H)
    stronger = 0.0 if there[0] is None else speed - there[0]
    turned = 0.0 if there[1] is None else turn(there[1], deg)
    gustier = 0.0 if there[2] is None else gust - there[2]
    for t, (own_speed, own_deg, own_gust) in place.hours.items():
        if t in row:
            speeds[row[t]], degs[row[t]] = own_speed, own_deg
        if t + _H in row:
            gusts[row[t + _H]] = own_gust
    for k in range(1, SEAM_FADE_HOURS):
        t, share = place.last + k * _H, (SEAM_FADE_HOURS - k) / SEAM_FADE_HOURS
        after = read(speeds, t), read(degs, t), read(gusts, t + _H)
        if after[0] is not None:
            speeds[row[t]] = round(max(0.0, after[0] + stronger * share), 1)
        if after[1] is not None:
            degs[row[t]] = round(after[1] + turned * share, 1) % 360.0
        if after[2] is not None:
            gusts[row[t + _H]] = round(max(after[2] + gustier * share, read(speeds, t) or 0.0), 1)
    return {**wind, **dict(zip(WIND_VARIABLES, (speeds, degs, gusts), strict=True)), "of_place": place}


class BeachWind:
    """Reads the wind of the weather for the beaches of the catalogue, all of them in France."""

    def __init__(
        self,
        french: MeteoFranceWeatherCollector,
        world: OpenMeteoCollector,
        models: Optional[WindDirectionReader],
        *,
        tells_direction: bool,
        tells_gusts: bool,
    ) -> None:
        self.french, self.world, self.models = french, world, models
        self.tells_direction, self.tells_gusts = tells_direction, tells_gusts
        self._every: Mapping[str, WindOfPlace] = {}
        # The last list joined: Open-Meteo's, the weather's, both together. The overviews are worked out again when the object changes.
        self._joined: Optional[tuple[Any, Any, dict[str, dict[str, Any]]]] = None
        #: What the two other models of the means said last, by cell: kept as long as by the reader of one place, for when they give no answer.
        self._winds: dict[Node, WindsOfModels] = {}
        self._read_at = self._next_at = self._warned_until = float("-inf")
        self._reading: Optional[asyncio.Task[None]] = None
        self._late: set[asyncio.Task[Any]] = set()  # the loop holds a task by a weak reference only

    async def at(self, lat: float, lon: float) -> Optional[WindOfPlace]:
        """The wind of the weather of one place, or ``None``."""
        if not in_france_box(lat, lon):
            return None
        france, winds = await asyncio.gather(
            self._in_time(self.french.fetch_hours(lat, lon)),
            self.models.at(*snap_to_grid(lat, lon, self.french.grid_deg)) if self.models is not None else _nothing(),
        )
        return None if france is None else self._told(france, winds, clock.wall())

    @staticmethod
    def joined(wind: dict[str, Any], place: Optional[WindOfPlace]) -> dict[str, Any]:
        return wind if place is None else with_wind_of_place(wind, place)

    def joined_every(self, winds: dict[str, dict[str, Any]], places: Mapping[str, WindOfPlace]) -> dict[str, dict[str, Any]]:
        """The same object as long as ``winds`` and ``places`` are the same objects."""
        if not places:
            return winds
        if self._joined is None or self._joined[0] is not winds or self._joined[1] is not places:
            self._joined = winds, places, {spot_id: self.joined(wind, places.get(spot_id)) for spot_id, wind in winds.items()}
        return self._joined[2]

    async def at_every(self, points: Sequence[Point], cache_only: bool = False) -> Mapping[str, WindOfPlace]:
        """The wind of the weather of each place, by id, those that have none left out. The same object until it is read again.
        ``cache_only``: what is kept, without a request."""
        if not cache_only and clock.monotonic() >= self._next_at:
            if self._reading is None or self._reading.done() or self._reading.get_loop() is not asyncio.get_running_loop():
                self._reading = asyncio.create_task(self._read(tuple(points)))
            await asyncio.wait({self._reading}, timeout=WAIT_S)
        if self._every and clock.monotonic() - self._read_at >= KEEP_S:
            self._every = {}
        return self._every

    async def _in_time(self, work: Coroutine[Any, Any, _T]) -> Optional[_T]:
        """What ``work`` gives within ``WAIT_S``, or ``None``. It goes on to its end: the next answer finds it in the cache."""
        task = asyncio.create_task(work)
        self._late.add(task)
        task.add_done_callback(self._ended)
        done, _ = await asyncio.wait({task}, timeout=WAIT_S)
        return task.result() if done and not task.cancelled() and task.exception() is None else None

    def _ended(self, task: asyncio.Task[Any]) -> None:
        self._late.discard(task)
        if not task.cancelled():
            task.exception()  # a gateway that does not answer is said by its own collector

    def _told(self, france: Mapping[str, Any], winds: Optional[WindsOfModels], now_s: float) -> Optional[WindOfPlace]:
        """The hours as ``/v1/point`` tells them (``AggregatorService._france_bundle``)."""
        hours = [*(france.get("hourly_all") or []), *(france.get("later_hours") or [])]
        bundle: dict[str, Any] = {
            "utc_offset_s": france.get("utc_offset_s"),
            "hourly_all": france.get("hourly_all") or [],
            "attribution": credit_text("meteofrance_weather"),
        }
        if self.tells_direction:
            bundle = with_mean_direction(bundle, winds, hours, now_s, counted=False)
        if self.tells_gusts:
            bundle = with_mean_gusts(bundle, winds, hours, now_s, counted=False)
        return wind_of_place(bundle, now_s)

    async def _read(self, points: tuple[Point, ...]) -> None:
        """One read of the list, shared by its callers and made to the end without them; never raises."""
        try:
            cells: dict[Node, list[Point]] = {}
            for point in points:
                if in_france_box(*point[1:]):
                    cells.setdefault(snap_to_grid(*point[1:], self.french.grid_deg), []).append(point)
            every: dict[str, WindOfPlace] = {}
            nodes, next_in = list(cells), TTL_S
            for start in range(0, len(nodes), PLACES_A_REQUEST):
                part = nodes[start : start + PLACES_A_REQUEST]
                french, world = await asyncio.gather(self._french_hours(part), self._winds_of_models(part))
                told, winds, midnight_in = await clock.run_blocking(self._told_of_list, french, world, part)
                self._winds |= winds
                next_in = min(next_in, midnight_in, RETRY_S if self.models is not None and not winds else TTL_S)
                every |= {spot_id: wind for node, wind in zip(part, told, strict=True) if wind is not None for spot_id, _, _ in cells[node]}
            if not every:
                raise ValueError("no wind in the answer")
            self._every, self._read_at = every, clock.monotonic()
            self._next_at = self._read_at + next_in
        except Exception as exc:
            now = clock.monotonic()
            self._next_at = now + RETRY_S
            if now >= self._warned_until:
                self._warned_until = now + _WARN_EVERY_S
                why = str(exc) if type(exc) is ValueError else type(exc).__name__  # the text of an error of the network has the address
                log.warning("the wind of the beaches could not be read from the weather of France (%s)", why)

    @staticmethod
    def _of_nodes(nodes: Sequence[Node]) -> dict[str, str]:
        return {"latitude": ",".join(coord_str(lat) for lat, _ in nodes), "longitude": ",".join(coord_str(lon) for _, lon in nodes)}

    async def _french_hours(self, nodes: Sequence[Node]) -> bytes:
        return await self.french.hours_of_places(
            {
                **self._of_nodes(nodes),
                "timezone": "auto",
                "models": MODELS,
                "hourly": ",".join(WIND_VARIABLES),
                "forecast_hours": str(HOURLY_ASKED_HOURS + LATER_HOURS),
            }
        )

    async def _winds_of_models(self, nodes: Sequence[Node]) -> Optional[bytes]:
        """What the two other models of the means say, or ``None``."""
        if self.models is None:
            return None
        try:
            return await self.world.hours_of_places({**wind_direction_params(*nodes[0]), **self._of_nodes(nodes)})
        except Exception:
            return None

    def _told_of_list(
        self, french: bytes, world: Optional[bytes], nodes: Sequence[Node]
    ) -> tuple[list[Optional[WindOfPlace]], dict[Node, WindsOfModels], float]:
        """The wind of each cell, what the two other models said, and the seconds before midnight there. Where those two have no answer, what they
        said last; without it the direction and the gusts are Météo-France's, as in the weather."""
        now_s, now = clock.wall(), clock.monotonic()
        winds = _winds_of_list(world, nodes)
        told: list[Optional[WindOfPlace]] = []
        midnight_in = 86400.0
        for node, said in zip(nodes, items_of(json.loads(french), len(nodes)), strict=True):
            if said is None:
                told.append(None)
                continue
            kept = winds.get(node) or self._winds.get(node)
            hours = _hours_of(said, now_s)
            told.append(self._told(hours, kept if kept is not None and now - kept.read_at < RAIN_CHANCE_KEEP_S else None, now_s))
            midnight_in = min(midnight_in, 86400.0 - (now_s + (hours["utc_offset_s"] or 0)) % 86400.0)
        return told, winds, midnight_in


def _hours_of(said: Mapping[str, Any], now_s: float) -> dict[str, Any]:
    """The hours of one place of a list, cut as those of the weather are: what is told, and the hours after it for the means."""
    parsed = OpenMeteoCollector.parse_hourly(dict(said), extra_hour=True)
    end = int(now_s) // _H * _H + HOURLY_FORECAST_HOURS * _H
    return {
        "utc_offset_s": parsed["utc_offset_s"],
        "hourly_all": [p for p in parsed["hourly_all"] if p.time_utc < end],
        "later_hours": [p for p in parsed["hourly_all"] if p.time_utc >= end],
    }


def _winds_of_list(world: Optional[bytes], nodes: Sequence[Node]) -> dict[Node, WindsOfModels]:
    """By cell, those that cannot be read left out."""
    try:
        said = items_of(json.loads(world or b"[]"), len(nodes))
    except ValueError:
        return {}
    winds: dict[Node, WindsOfModels] = {}
    for node, item in zip(nodes, said, strict=True):
        try:
            winds[node] = parse_winds(item, clock.monotonic())
        except ValueError:
            continue
    return winds


async def _nothing() -> None:
    return None
