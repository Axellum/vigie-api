"""The weather of a fixed list of towns, read in batches twice an hour and served as one answer (``GET /v1/towns/weather``, ADR 0052).

The maps of the site, of the Android app and of the Home Assistant card draw a pill per town they name (the sky, the temperature,
the rain, a strong wind). Each town was read one cell at a time when it came into view (``GET /v1/points``, ADR 0047): the first
view of a map waited for tens of readings. This module reads the **same fields for a fixed list of about 2,200 towns**
(``app/data/towns.json.gz``, built by ``tools/build_towns.py``) before anyone asks, and keeps **one answer ready**, already serialized,
that a map loads in one request.

**Where the weather comes from.** Only from instances of our own, never from the public Open-Meteo API (whose free quota, 10,000
calls a day, could not hold 2,200 places an hour and is kept for the points):

- in the box of metropolitan France and Corsica (``in_france_box``), the vigie-meteo gateway (``VIGIE_METEO_GATEWAY_URL``) with
  ``models=meteofrance_seamless``, the source ``GET /v1/point`` reads there (AROME, ARPEGE); without the gateway, the instance below;
- elsewhere, the self-hosted Open-Meteo (``VIGIE_OPEN_METEO_FORECAST_URL``, ADR 0039), its own blend of models (``best_match``).

Both take a list of coordinates in one request (``latitude=a,b,...``): ``BATCH_SIZE`` towns a request, ``CONCURRENCY`` at a time.
A town is asked at the node of the weather grid it falls in (``grid_deg``, 0.05 degree as ``/v1/point``); two towns of one node share
one reading. Measured on 2026-11-29 on the instance of the public server: 100 places in 15.8 s when the instance read them from its
disk, 50 ms once in its memory; the whole list (20 batches) in 104 s cold and 1.8 s warm.

**What is served** for each town: its identifier, its names, its country, its position and its population as the list gives them,
then the source, the time of the conditions (``time_utc``, Open-Meteo's ``current.time``), the temperature, the weather code (WMO),
day or night, the mean wind, its direction, the gust, the rain of the hour in progress (``rain_1h_mm``, the hourly amount that
ends at the next whole hour) and the rain of the three hours from the start of that hour (``rain_3h_mm``, the sum of the three
hourly amounts the maps add up for a pill, ``RAIN_WINDOW_HOURS``). A value the source did not give is ``null``, and so is the sum of
three hours of which one is missing, not a number or negative: no zero stands for an hour nobody gave. A town no reading reached has only ``null`` weather.
At the end of the row, ``grid_lat`` and ``grid_lon`` are the node of the grid the town is read at, the very two numbers asked of the
instance (``GRID_FIELDS``): two towns of one node have the same, and a town no instance of ours reads has ``null``.
When a batch fails, its towns keep their previous reading, with its own ``time_utc``, through one missed read, not two: a reading more
than ``STALE_S`` older than the end of the read that made the answer (``generated_utc``) is served as a town no reading reached, its
weather ``null`` (``_served``, ADR 0093). Read at 7 and 47 past, a town that missed one read is 49 minutes old at most when the next
read lands, one that missed two is 64 or 69: the same margins as ``stale`` below. The age is taken at the read, not with the clock, so
the answer and its tag change only with a read or ``stale``. The reading stays held (in memory and on disk) until a newer one comes.
A reading whose ``time_utc`` is earlier than the one held for its node (an instance that went back to an older run) does not replace
it (``newer_reading``, ADR 0091): no town is ever older than in the answer before.
The answer says ``stale`` when its **newest** reading is older than ``STALE_S``, so one batch that keeps failing does not make it
stale while the others are read: its towns lose their weather at the second missed read instead. While the answer is not ``stale``,
no row is two hours old (``STALE_S`` before a read that is itself less than ``STALE_S`` old); a client that needs the age of a town
reads that row's own ``time_utc``, and ``oldest_time_utc`` (the oldest ``time_utc`` of the rows) says how far behind the worst row is.

**What is counted.** Three numbers that look alike count three different things. ``count`` is the number of rows (every town of the
list, always). ``read_count`` is the number of **rows** that have a reading: two towns of one node share one reading and both count.
``towns_weather.read`` of ``GET /v1/health`` (``status()``) is the number of **readings held**, one per node and source: fewer than
``read_count`` as soon as two towns share a node (2,165 and 1,933 on 2026-12-18).

**When.** With the scheduler on, at the minutes ``READ_MINUTES`` past each hour, 7 and 47 (ADR 0089, third change): the rain of a town
moves at the whole hour and when a model has a new run, which the read at 7 past and the read at 47 past take; the quarters of
``current`` between them only carry a temperature and a wind worked out between two hours. Only for a list a visitor asked for within
the last day: nobody asking, nothing is read and the answer only gets older. A visitor's request reads the list again in the background,
the answer being served as it is meanwhile, when the answer is older than ``REFRESH_S`` (30 minutes) without the scheduler, and older
than ``STALE_S`` (an hour) with it (``scheduled``, ADR 0091): the scheduler's reads, 20 or 40 minutes apart, never leave it that old, so
with the scheduler on a request reads only an answer nobody asked for within a day, one read back after a restart, or one whose reads
failed, never a third time in the hour. The last readings are written to ``<VIGIE_MAP_IMAGES_DIR>/towns-weather.json`` and read back at
the start, those of the last day (``WANTED_S``) only, so that a restart serves them at once. When a visitor last asked is written with
them and read back too when it is less than ``WANTED_S`` ago (ADR 0093): after a restart the scheduler reads at the next of 7 and 47
past without waiting for a visitor, and still reads nothing for a list nobody asked for within a day. It is written at each read, so a
restart forgets at most the visitors since the last read (40 minutes): the list stops being read that much earlier, never later.
"""

from __future__ import annotations

import asyncio
import functools
import gzip
import json
import logging
import math
import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx

from app import clock
from app.attribution import credit_text
from app.collectors.base import BaseCollector, Collected
from app.collectors.budget import QUOTAS, budget_fraction_from_env
from app.collectors.grid import coord_str, snap_to_grid
from app.collectors.gust_floor import gust_over_wind
from app.collectors.meteofrance_weather import MODELS as METEOFRANCE_MODELS
from app.collectors.meteofrance_weather import in_france_box
from app.collectors.warm_snow import rain_if_warm
from app.etag import etag_of
from app.public_errors import public_error

log = logging.getLogger(__name__)

TOWNS_PATH = Path(__file__).resolve().parents[1] / "data" / "towns.json.gz"
BATCH_SIZE = 100
CONCURRENCY = 2
# The minutes past the hour the scheduler reads the list at (ADR 0089, third change). The rain of a town (the hourly amounts) moves at the
# whole hour and when a new run of a model comes, not with the quarters of ``current``, whose temperature and wind are worked out
# between two hours. 7 past takes the new hour (and a run that came just before it); 47 past takes the run of AROME of the hour, which
# reaches the gateway's instance 33 to 43 minutes after its hour when the instance looks for it every 10 minutes (vigie-meteo).
READ_MINUTES = (7, 47)
REFRESH_S = 3600.0 / len(READ_MINUTES)  # 30 minutes on average: the age at which an answer is read again without the scheduler
# Read at 7 past, the newest reading is the whole hour's and is 49 minutes old when the read of 47 past lands (a read takes about two
# minutes); a missed read makes it 64 or 69 minutes old. ``stale`` comes between the two.
STALE_S = 3600.0
WANTED_S = 86400.0
TIMEOUT_S = 60.0  # a batch of 100 places read from the instance's disk took 15.8 s
# A cache keeps the answer 5 minutes and may serve it for 15 more while it asks again: 20 minutes, the shortest time between two reads
# (47 past to 7 past), so a copy a cache serves has missed one read at most, on top of its readings' own age (up to 49 minutes). It was
# an hour of grace when the list was read once an hour, which is too long for a map that says "now" (ADR 0089).
MAX_AGE_S = 300
SHORTEST_GAP_S = 60 * min((after - before) % 60 for before, after in zip(READ_MINUTES, READ_MINUTES[1:] + READ_MINUTES[:1], strict=True))
CACHE_CONTROL = f"public, max-age={MAX_AGE_S}, stale-while-revalidate={SHORTEST_GAP_S - MAX_AGE_S}"

# The rain of a pill is the sum of the three hours that start at the start of the hour in progress (``sumOf(next3)`` of the site's
# ``readAt`` and of the Home Assistant card). Open-Meteo labels an amount by the END of its hour and ``forecast_hours`` starts at
# the hour in progress, so those three amounts are the 2nd, 3rd and 4th steps of the answer: four hours are asked, no fewer.
RAIN_WINDOW_HOURS = 3
FORECAST_HOURS = RAIN_WINDOW_HOURS + 1

CURRENT_VARS = ("temperature_2m", "weather_code", "is_day", "wind_speed_10m", "wind_direction_10m", "wind_gusts_10m")
HOURLY_VARS = ("precipitation",)
# The units the fields are served in; a reading in other units is not used (the field is left null rather than converted by guess).
EXPECTED_UNITS = {
    "temperature_2m": "°C",
    "wind_speed_10m": "km/h",
    "wind_gusts_10m": "km/h",
    "wind_direction_10m": "°",
    "precipitation": "mm",
}
SOURCE_METEOFRANCE = "meteofrance"
SOURCE_OPEN_METEO = "open-meteo"
SOURCE_CREDITS = {SOURCE_METEOFRANCE: ("meteofrance_weather",), SOURCE_OPEN_METEO: ("open_meteo",)}

TOWN_FIELDS = ("id", "name", "name_fr", "country", "lat", "lon", "population")
# What a row is (ADR 0095): a town (``kind`` ``town``, ``place_id`` null), or a beach or a ski area of France read like a town, with the
# identifier the catalogue of beaches or of ski areas gives it (``GET /v1/beaches``, ``GET /v1/ski/areas``), so that a map can offer the
# weather of the place or its own page. Facts of the list, at the end of the row after the node (a column is only ever added at the end).
PLACE_FIELDS = ("kind", "place_id")
KIND_TOWN = "town"
KIND_BEACH = "beach"
KIND_SKI_AREA = "ski_area"
KINDS = (KIND_TOWN, KIND_BEACH, KIND_SKI_AREA)
# How the identifier of a beach and of a ski area begins in its catalogue (``app/data/beaches.json.gz``, ``app/data/ski-areas.json.gz``).
PLACE_ID_PREFIXES = {KIND_BEACH: "beach-", KIND_SKI_AREA: "ski-"}
# The columns of ``app/data/towns.json.gz``; a list written before ADR 0095 has the first seven only, and its rows are towns.
LIST_FIELDS = TOWN_FIELDS + PLACE_FIELDS
# A column is only ever added at the END (a client reads a row by the position of a name in ``fields``, and the old ones do not move).
WEATHER_FIELDS = (
    "source", "time_utc", "temp_c", "weather_code", "is_day", "wind_kmh", "wind_dir_deg", "gust_kmh", "rain_1h_mm", "rain_3h_mm"
)  # fmt: skip
# The node of the weather grid each town is read at (``snap_to_grid``, ``grid_deg``): not a reading, a fact of the town, so it is there
# before the first read and null only for a town no instance of ours reads. A client takes it from here instead of snapping the
# town's position itself: Python rounds half to even and JavaScript half up, so the two do not agree on a town on a half step.
GRID_FIELDS = ("grid_lat", "grid_lon")
FIELDS = TOWN_FIELDS + WEATHER_FIELDS + GRID_FIELDS + PLACE_FIELDS
UNITS = {
    "temp_c": "°C", "wind_kmh": "km/h", "gust_kmh": "km/h", "wind_dir_deg": "degree", "rain_1h_mm": "mm", "rain_3h_mm": "mm", "time_utc": "s",
    "grid_lat": "degree", "grid_lon": "degree",
}  # fmt: skip
NOTE = (
    "The weather of a fixed list of towns (chosen by Vigie from the communes of France of at least 10,000 inhabitants, the main "
    "places of Natural Earth and the places of the base map of the site) and of the beaches and ski areas of France (`kind`), read "
    "twice an hour at the node of the weather grid each falls in. A model forecast of the conditions now, not a measure; "
    "GET /v1/points or GET /v1/point gives a place's full forecast. Not for safety."
)
PUBLIC_OPEN_METEO_HOSTS = ("open-meteo.com",)


@dataclass(frozen=True)
class Town:
    """One row of the list, as ``tools/build_towns.py`` wrote it: a town, or a beach or a ski area of France (``kind``, ADR 0095)."""

    id: str
    name: str
    name_fr: Optional[str]
    country: str
    lat: float
    lon: float
    population: Optional[int]
    kind: str = KIND_TOWN
    place_id: Optional[str] = None  # the identifier of the beach or the ski area in its catalogue; ``None`` for a town


@dataclass(frozen=True)
class Reading:
    """The conditions of one node of the grid, as the source gave them (``None`` for what it did not give)."""

    source: str
    time_utc: int
    temp_c: Optional[float]
    weather_code: Optional[int]
    is_day: Optional[bool]
    wind_kmh: Optional[float]
    wind_dir_deg: Optional[int]
    gust_kmh: Optional[float]
    rain_1h_mm: Optional[float]
    # Added after the first release: a reading written to disk before it has none (``None``, not worked out), until the next read.
    rain_3h_mm: Optional[float] = None


@functools.lru_cache(maxsize=4)
def load_towns(path: Path = TOWNS_PATH) -> tuple[Town, ...]:
    """The rows of the bundled list, in its order (the towns, largest population first, then the beaches and the ski areas); read once."""
    data = json.loads(gzip.decompress(path.read_bytes()))
    fields = tuple(data["fields"])
    if fields not in (LIST_FIELDS, TOWN_FIELDS):
        raise ValueError(f"the list of towns has the fields {list(fields)}, not {list(LIST_FIELDS)}")
    towns: list[Town] = []
    for row in data["towns"]:
        if not isinstance(row, list) or len(row) != len(fields):
            raise ValueError(f"a row of the list of towns has {len(row) if isinstance(row, list) else 'no'} values for its {len(fields)} fields: {row!r:.80}")
        town = Town(*row)
        if not _kind_agrees(town):
            raise ValueError(f"the row {town.id} of the list of towns is of kind {town.kind!r} with place_id {town.place_id!r}")
        towns.append(town)
    return tuple(towns)


def _kind_agrees(town: Town) -> bool:
    """A town has no ``place_id`` and no identifier of a catalogue; a beach or a ski area has its catalogue's identifier, a prefix and
    something after it, which is also its row's ``id``."""
    if not isinstance(town.id, str):
        return False
    if town.kind == KIND_TOWN:
        return town.place_id is None and not town.id.startswith(tuple(PLACE_ID_PREFIXES.values()))
    prefix = PLACE_ID_PREFIXES.get(town.kind)
    return (
        prefix is not None
        and isinstance(town.place_id, str)
        and town.place_id.startswith(prefix)
        and len(town.place_id) > len(prefix)
        and town.place_id == town.id
    )


def requests_a_read(nodes: Mapping[str, Sequence[tuple[float, float]]]) -> int:
    """The requests one read of these nodes takes, each instance its own batches of ``BATCH_SIZE`` (``TownsWeatherCollector``)."""
    return sum(math.ceil(len(points) / BATCH_SIZE) for points in nodes.values())


def requests_allowed_a_read(fraction: float) -> int:
    """How many requests one read may take: the ceiling of ``towns_weather`` an hour (``app/collectors/budget.py``), held to
    ``fraction`` of it, shared by the reads of an hour and one more, which a restart or a read made up after a stale answer adds
    (ADR 0090, ADR 0095). 170 an hour held to 90 %: 153, three reads of 51."""
    calls = next(limit.calls for limit in QUOTAS["towns_weather"].limits if limit.window_s == 3600)
    return int(calls * fraction // (3600 / REFRESH_S + 1))


def self_hosted_forecast_url(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """``VIGIE_OPEN_METEO_FORECAST_URL`` when it points to an instance of our own; ``None`` for the public API or when it is unset."""
    raw = ((env if env is not None else os.environ).get("VIGIE_OPEN_METEO_FORECAST_URL") or "").strip()
    if not raw:
        return None
    parts = urlsplit(raw)
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not host:
        return None
    if any(host == public or host.endswith("." + public) for public in PUBLIC_OPEN_METEO_HOSTS):
        return None
    return raw


def _number(value: Any) -> Optional[float]:
    """A number the source gave; ``None`` for anything else, ``NaN`` and infinity included (no value is made up from them)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _iso_utc(text: Any) -> Optional[int]:
    """An Open-Meteo time asked with ``timezone=GMT`` (``2026-11-29T07:00``) as epoch seconds; ``None`` when it is not one."""
    if not isinstance(text, str):
        return None
    try:
        return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def parse_location(item: Any, source: str) -> Optional[Reading]:
    """The reading of one location of an Open-Meteo answer; ``None`` when it has no time for its conditions (nothing is placed)."""
    if not isinstance(item, dict):
        return None
    current = item.get("current")
    if not isinstance(current, dict):
        return None
    time_utc = _iso_utc(current.get("time"))
    if time_utc is None:
        return None
    units = {**(item.get("current_units") or {}), **(item.get("hourly_units") or {})}

    def field(name: str) -> Optional[float]:
        expected = EXPECTED_UNITS.get(name)
        if expected is not None and units.get(name) != expected:
            return None
        return _number(current.get(name))

    rain: Optional[float] = None
    rain_3h: Optional[float] = None
    hourly = item.get("hourly")
    if isinstance(hourly, dict) and units.get("precipitation") == EXPECTED_UNITS["precipitation"]:
        hour_start = (time_utc // 3600) * 3600  # the hour in progress; its amount is labelled by its end, the next whole hour
        times = hourly.get("time") or []
        amounts = hourly.get("precipitation") or []
        by_end: dict[int, Optional[float]] = {}
        for moment, amount in zip(times, amounts, strict=False):  # a shorter list of amounts gives no rain, not a guess
            end = _iso_utc(moment)
            if end is not None and end not in by_end:
                by_end[end] = _number(amount)
        rain = by_end.get(hour_start + 3600)
        rain_3h = rain_of_hours(by_end, hour_start)
    code = _number(current.get("weather_code"))
    day = _number(current.get("is_day"))
    direction = field("wind_direction_10m")
    return Reading(
        source=source,
        time_utc=time_utc,
        temp_c=field("temperature_2m"),
        weather_code=rain_if_warm(int(code) if code is not None else None, field("temperature_2m")),
        is_day=bool(day) if day is not None else None,
        wind_kmh=field("wind_speed_10m"),
        wind_dir_deg=int(round(direction)) % 360 if direction is not None else None,
        gust_kmh=gust_over_wind(field("wind_gusts_10m"), field("wind_speed_10m")),
        rain_1h_mm=rain,
        rain_3h_mm=rain_3h,
    )


def rain_of_hours(amount_by_end: Mapping[int, Optional[float]], hour_start: int, hours: int = RAIN_WINDOW_HOURS) -> Optional[float]:
    """The rain of the ``hours`` hours that start at ``hour_start`` (epoch seconds), mm; ``None`` unless every one of them has an amount.

    ``amount_by_end`` holds the hourly amounts as Open-Meteo gives them, by the epoch of the END of their hour. The hours looked up are
    the consecutive ones from ``hour_start`` (the amounts that end 1, 2 and 3 hours after it), so a gap in the answer is a missing
    amount, never a neighbour's. The sum needs ``hours`` amounts that are finite numbers (``_number``) and not negative: one that is
    missing, not a number or below zero makes the whole sum ``None``, never the sum of the others and never a zero put in its place
    (AGENTS.md, rule 1). Each amount is rounded to two decimals as ``GET /v1/points`` rounds it before the maps add them up as
    ``next3``, which hides the noise of adding floats.

    Two differences from the maps, both on purpose: a map counts an hour nobody gave as 0, and ``GET /v1/points`` clamps a negative
    amount to 0 (ADR 0080). A summary that did the same would show a pill a number the source did not say; ``null`` sends the client to
    ``GET /v1/points``, which says what it says.
    """
    total = 0.0
    for hour in range(1, hours + 1):
        amount = amount_by_end.get(hour_start + hour * 3600)
        if amount is None or not math.isfinite(amount) or amount < 0.0:
            return None
        total += round(amount, 2)
    return round(total, 2)


def newer_reading(held: Optional[Reading], read: Reading) -> Reading:
    """The reading to keep for a node: ``read``, unless the one ``held`` has a later ``time_utc`` (an instance that answers an earlier
    ``current.time`` than before went back to an older run, or restarted on older data: the town does not go back with it). One of the
    same time is ``read``: an instance changes what it says under the same time (ADR 0089), and the newer word is kept."""
    return held if held is not None and held.time_utc > read.time_utc else read


@dataclass(frozen=True)
class Readings:
    """The readings of every node asked, by node; ``failed`` counts the batches that did not answer in the last read."""

    by_node: dict[tuple[float, float], Reading]
    failed_batches: int
    batches: int
    problems: tuple[str, ...] = ()


class TownsWeatherCollector(BaseCollector[Readings]):
    """The conditions of the nodes of the towns, from the gateway (France) and the self-hosted Open-Meteo (elsewhere), in batches."""

    def __init__(
        self,
        nodes: Mapping[str, Sequence[tuple[float, float]]],
        gateway_url: Optional[str],
        open_meteo_url: Optional[str],
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(
            provider_id="towns_weather",
            name="Weather of the towns (vigie-meteo gateway and self-hosted Open-Meteo, in batches)",
            domain="weather",
            ttl_seconds=int(REFRESH_S),
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=TIMEOUT_S,
            http_client=http_client,
        )
        self._nodes = {source: list(points) for source, points in nodes.items() if points}
        self._urls = {SOURCE_METEOFRANCE: f"{gateway_url}/v1/forecast" if gateway_url else None, SOURCE_OPEN_METEO: open_meteo_url}

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Readings]:
        previous_entry = kwargs.pop("previous", None)
        previous: dict[tuple[float, float], Reading] = dict(previous_entry.value.by_node) if previous_entry is not None else {}
        batches: list[tuple[str, list[tuple[float, float]]]] = []
        for source, points in self._nodes.items():
            batches.extend((source, points[start : start + BATCH_SIZE]) for start in range(0, len(points), BATCH_SIZE))
        semaphore = asyncio.Semaphore(CONCURRENCY)
        results = await asyncio.gather(*(self._batch(client, semaphore, source, points) for source, points in batches), return_exceptions=True)
        by_node = dict(previous)
        failed = 0
        problems: list[str] = []
        for (source, _points), result in zip(batches, results, strict=True):
            if isinstance(result, BaseException):
                failed += 1
                problems.append(f"{source}: {self.redact(f'{type(result).__name__}: {result}')}")
                continue  # its towns keep their previous reading, with its own time
            for node, reading in result.items():
                by_node[node] = newer_reading(by_node.get(node), reading)
        if batches and failed == len(batches):
            raise ValueError("no batch of the towns could be read: " + "; ".join(problems[:3]))
        readings = Readings(by_node=by_node, failed_batches=failed, batches=len(batches), problems=tuple(problems[:3]))
        return Collected(readings, fresh_for_s=REFRESH_S)

    async def _batch(
        self, client: httpx.AsyncClient, semaphore: asyncio.Semaphore, source: str, points: list[tuple[float, float]]
    ) -> dict[tuple[float, float], Reading]:
        url = self._urls[source]
        if url is None:
            raise ValueError(f"no instance for {source}")
        params = {
            "latitude": ",".join(coord_str(lat) for lat, _ in points),
            "longitude": ",".join(coord_str(lon) for _, lon in points),
            "current": ",".join(CURRENT_VARS),
            "hourly": ",".join(HOURLY_VARS),
            "forecast_hours": str(FORECAST_HOURS),
            "timezone": "GMT",
        }
        if source == SOURCE_METEOFRANCE:
            params["models"] = METEOFRANCE_MODELS
        async with semaphore:
            response = await self._get(client, url, params=params)
        response.raise_for_status()
        payload = response.json()
        items = payload if isinstance(payload, list) else [payload]
        if len(items) != len(points):
            raise ValueError(f"{len(items)} locations answered for {len(points)} asked")
        readings: dict[tuple[float, float], Reading] = {}
        for point, item in zip(points, items, strict=True):
            reading = parse_location(item, source)
            if reading is not None:
                readings[point] = reading
        return readings


class TownsWeatherService:
    """The answer of ``GET /v1/towns/weather``, kept ready (see the module)."""

    def __init__(
        self,
        towns: Sequence[Town],
        grid_deg: float,
        gateway_url: Optional[str],
        open_meteo_url: Optional[str],
        store_path: Optional[Path] = None,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.towns = tuple(towns)
        self.grid_deg = grid_deg
        self.store_path = store_path
        self.node_of: dict[str, tuple[float, float]] = {}
        self.source_of: dict[str, Optional[str]] = {}
        nodes: dict[str, list[tuple[float, float]]] = {SOURCE_METEOFRANCE: [], SOURCE_OPEN_METEO: []}
        seen: set[tuple[str, tuple[float, float]]] = set()
        for town in self.towns:
            node = snap_to_grid(town.lat, town.lon, grid_deg)
            if gateway_url and in_france_box(town.lat, town.lon):
                source: Optional[str] = SOURCE_METEOFRANCE
            elif open_meteo_url:
                source = SOURCE_OPEN_METEO
            else:
                source = None  # no instance of our own for this town: it is not read (null weather)
            self.node_of[town.id] = node
            self.source_of[town.id] = source
            if source is not None and (source, node) not in seen:
                seen.add((source, node))
                nodes[source].append(node)
        # The nodes the answer names in ``grid_lat`` and ``grid_lon``: the cells a client can read from it, whichever the source.
        self.summary_nodes: frozenset[tuple[float, float]] = frozenset(
            self.node_of[town.id] for town in self.towns if self.source_of[town.id] is not None
        )
        self.configured = any(nodes.values())
        # One read must fit the ceiling of ``towns_weather`` (ADR 0095). ``tools/build_towns.py`` checks it on the grid of 0.05 degree,
        # but the grid is the deployment's (``VIGIE_GRID_FORECAST_DEG``): a finer one gives more nodes (58 requests a read at 0.025,
        # for 51). Said at start and in ``GET /v1/health``; the list is still read, and the batches past the ceiling are refused in the
        # worst hour, their places keeping their reading of before (ADR 0093).
        self.requests_a_read = requests_a_read(nodes)
        self.requests_allowed = requests_allowed_a_read(budget_fraction_from_env())
        if self.configured and self.requests_a_read > self.requests_allowed:
            log.warning(
                "one read of the towns takes %d requests on the grid of %s degree, more than the %d the ceiling of towns_weather lets"
                " it take (app/collectors/budget.py): the last batches of a third read in an hour will be refused",
                self.requests_a_read,
                grid_deg,
                self.requests_allowed,
            )
        self.collector: Optional[TownsWeatherCollector] = (
            TownsWeatherCollector(nodes, gateway_url, open_meteo_url, http_client=http_client) if self.configured else None
        )
        self._readings: dict[tuple[str, tuple[float, float]], Reading] = {}
        self._generated_utc: Optional[int] = None
        self._body: Optional[bytes] = None
        self._etag: Optional[str] = None
        self._body_stale: Optional[bool] = None
        self._refresh_task: Optional[asyncio.Task[None]] = None
        self._reading = asyncio.Lock()  # one read at a time (the scheduler's and one started by a visitor)
        # Set by the scheduler's loop while it runs (``_towns_loop``): it reads the list at ``READ_MINUTES``, so a visitor's request
        # reads it only once the answer is ``STALE_S`` old, not ``REFRESH_S`` (``needs_refresh``).
        self.scheduled = False
        # When a visitor last asked (``answer``); written with the readings and read back after a restart (``restore``, ADR 0093).
        self.last_asked_utc: Optional[float] = None
        self.last_refresh_utc: Optional[int] = None
        self.last_refresh_s: Optional[float] = None
        self.last_error: Optional[str] = None

    # ------------------------------------------------------------------ reading

    async def refresh(self) -> bool:
        """Read every batch again (the batches that fail keep their towns' previous readings); True when something was read."""
        if self.collector is None:
            return False
        if self._reading.locked():  # a read is under way: its result is this one's, not a second read
            async with self._reading:
                return self._generated_utc is not None
        async with self._reading:
            return await self._read(self.collector)

    async def _read(self, collector: TownsWeatherCollector) -> bool:
        started = clock.monotonic()
        try:
            fetched = await collector.fetch_ex(cache_key="all", force_refresh=True, allow_stale_on_error=False)
        except Exception as exc:
            self.last_error = public_error(f"{type(exc).__name__}: {collector.redact(str(exc))}")
            return False
        self.last_refresh_s = round(clock.monotonic() - started, 2)
        self.last_refresh_utc = int(clock.wall())
        self.last_error = public_error("; ".join(fetched.value.problems)) or None  # the batches that failed (their towns kept their reading)
        for town in self.towns:
            source = self.source_of[town.id]
            if source is None:
                continue
            node = self.node_of[town.id]
            reading = fetched.value.by_node.get(node)
            if reading is not None and reading.source == source:
                # The collector keeps the newer reading of the reads it made; the one read back after a restart is weighed here.
                self._readings[(source, node)] = newer_reading(self._readings.get((source, node)), reading)
        self._generated_utc = self.last_refresh_utc
        self._body = None
        await self._save()
        return True

    def cells_in_summary(self, places: Sequence[tuple[float, float]]) -> tuple[int, int]:
        """``(in, not in)``: how many of the distinct cells of ``places`` (snapped to the grid of the answer) are among the nodes the
        answer names in ``grid_lat`` and ``grid_lon``, and how many are not. A count only: no place is kept (``GET /v1/points``)."""
        cells = {snap_to_grid(lat, lon, self.grid_deg) for lat, lon in places}
        inside = sum(1 for cell in cells if cell in self.summary_nodes)
        return inside, len(cells) - inside

    def needs_refresh(self, now_unix: float) -> bool:
        """Whether a visitor's request reads the list again: no answer yet, or an answer ``REFRESH_S`` old without the scheduler and
        ``STALE_S`` old with it (its reads, 20 or 40 minutes apart, never leave one that old: a request does not add a read between
        them; ADR 0091)."""
        if self._generated_utc is None:
            return True
        return now_unix - self._generated_utc >= (STALE_S if self.scheduled else REFRESH_S)

    def wanted(self, now_unix: float) -> bool:
        """Whether a visitor asked for the answer within the last day (the scheduler reads only then), before a restart included: who
        asked is read back from disk (``restore``, ADR 0093)."""
        return self.last_asked_utc is not None and now_unix - self.last_asked_utc < WANTED_S

    def _start_refresh(self) -> None:
        if self.collector is None or (self._refresh_task is not None and not self._refresh_task.done()):
            return
        loop = asyncio.get_running_loop()
        if self._refresh_task is not None and self._refresh_task.get_loop() is not loop:
            self._refresh_task = None
        self._refresh_task = loop.create_task(self._refresh_quietly())

    async def _refresh_quietly(self) -> None:
        try:
            await self.refresh()
        except Exception as exc:  # never let a background read fail loudly: the answer held is served
            self.last_error = public_error(f"{type(exc).__name__}: {exc}")

    # ------------------------------------------------------------------ answering

    def answer(self) -> tuple[bytes, str]:
        """The answer and its entity tag. Starts a read in the background when ``needs_refresh`` says so (missing, or older than
        ``REFRESH_S`` without the scheduler and ``STALE_S`` with it)."""
        now = clock.wall()
        self.last_asked_utc = now
        if self.configured and self.needs_refresh(now):
            self._start_refresh()
        stale = self._is_stale(now)
        if self._body is None or self._body_stale != stale:
            self._body = self._serialize(stale)
            self._body_stale = stale
            self._etag = etag_of(self._body)
        assert self._etag is not None
        return self._body, self._etag

    def _is_stale(self, now_unix: float) -> bool:
        if not self._readings:
            return False
        newest = max(reading.time_utc for reading in self._readings.values())
        return now_unix - newest > STALE_S

    def _served(self, reading: Optional[Reading]) -> Optional[Reading]:
        """``reading`` as the answer serves it: ``None`` (the town's weather ``null``, as for a town no reading reached) when it is more
        than ``STALE_S`` older than the end of the read that made the answer, its batch having missed two reads in a row (ADR 0093).
        Taken at the read (``generated_utc``), not with the clock: the answer changes only with a read or ``stale``."""
        if reading is None or self._generated_utc is None or self._generated_utc - reading.time_utc <= STALE_S:
            return reading
        return None

    def _serialize(self, stale: bool) -> bytes:
        if not self.configured:
            status = "not_configured"
        elif self._generated_utc is None:
            status = "pending"
        else:
            status = "ok"
        rows: list[list[Any]] = []
        rows_read = 0  # ``read_count``: the rows that have a reading, however many of them share one
        oldest: Optional[int] = None  # the oldest ``time_utc`` of the rows
        sources_used: set[str] = set()
        for town in self.towns:
            source = self.source_of[town.id]
            reading = self._served(self._readings.get((source, self.node_of[town.id]))) if source is not None else None
            row: list[Any] = [town.id, town.name, town.name_fr, town.country, town.lat, town.lon, town.population]
            if reading is None:
                row.extend([None] * len(WEATHER_FIELDS))
            else:
                rows_read += 1
                oldest = reading.time_utc if oldest is None else min(oldest, reading.time_utc)
                sources_used.add(reading.source)
                row.extend(
                    [
                        reading.source,
                        reading.time_utc,
                        None if reading.temp_c is None else round(reading.temp_c, 1),
                        reading.weather_code,
                        reading.is_day,
                        None if reading.wind_kmh is None else round(reading.wind_kmh, 1),
                        reading.wind_dir_deg,
                        None if reading.gust_kmh is None else round(reading.gust_kmh, 1),
                        None if reading.rain_1h_mm is None else round(reading.rain_1h_mm, 2),
                        None if reading.rain_3h_mm is None else round(reading.rain_3h_mm, 2),
                    ]
                )
            node = self.node_of[town.id]
            row.extend([None, None] if source is None else [node[0], node[1]])  # GRID_FIELDS
            row.extend([town.kind, town.place_id])  # PLACE_FIELDS
            rows.append(row)
        generated = self._generated_utc
        credits = [*(key for source in sorted(sources_used) for key in SOURCE_CREDITS[source]), "towns_list"]
        body = {
            "status": status,
            "generated_utc": generated,
            "generated_at": None if generated is None else datetime.fromtimestamp(generated, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stale": stale,
            "oldest_time_utc": oldest,
            "count": len(rows),
            "read_count": rows_read,
            "grid_deg": self.grid_deg,
            "fields": list(FIELDS),
            "units": UNITS,
            "sources": {source: credit_text(*SOURCE_CREDITS[source]) for source in sorted(sources_used)},
            "towns": rows,
            "note": NOTE,
            "attribution": credit_text(*credits),
        }
        return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

    # ------------------------------------------------------------------ disk

    async def _save(self) -> None:
        if self.store_path is None:
            return
        payload = {
            "generated_utc": self._generated_utc,
            # Who asked, so that a restart reads the list at its minutes without waiting for a visitor (ADR 0093). Written at each read:
            # a restart forgets at most the visitors since the last one, never makes the list wanted for longer.
            "last_asked_utc": self.last_asked_utc,
            "readings": [[source, node[0], node[1], asdict(reading)] for (source, node), reading in self._readings.items()],
        }
        try:
            await clock.run_blocking(_write_json, self.store_path, payload)
        except OSError as exc:
            log.warning("the weather of the towns could not be written to %s: %s", self.store_path, exc)

    async def restore(self) -> int:
        """Read back the readings written before a restart (those older than ``WANTED_S`` are left) and when a visitor last asked (when
        it is less than ``WANTED_S`` ago, ADR 0093); how many readings were read back."""
        if self.store_path is None or not self.configured:
            return 0
        try:
            payload = await clock.run_blocking(_read_json, self.store_path)
        except (OSError, ValueError) as exc:
            if not isinstance(exc, FileNotFoundError):
                log.warning("the weather of the towns could not be read back from %s: %s", self.store_path, exc)
            return 0
        now = clock.wall()
        asked = _asked_back(payload.get("last_asked_utc") if isinstance(payload, dict) else None, now)
        if asked is not None:
            self.last_asked_utc = asked if self.last_asked_utc is None else max(self.last_asked_utc, asked)
        count = 0
        try:
            for source, lat, lon, fields in payload.get("readings", []):
                reading = Reading(**fields)
                if now - reading.time_utc > WANTED_S or source not in SOURCE_CREDITS or reading.source != source:
                    continue
                self._readings[(source, (float(lat), float(lon)))] = reading
                count += 1
            generated = payload.get("generated_utc")
        except (TypeError, ValueError, KeyError) as exc:
            log.warning("the weather of the towns kept on disk is not readable: %s", exc)
            self._readings.clear()
            return 0
        if count and isinstance(generated, int):
            self._generated_utc = generated
            self._body = None
        return count

    def status(self) -> dict[str, Any]:
        """What ``GET /v1/health`` says of it. ``read`` is the number of readings held, one per node and source (1,933 on 2026-12-18),
        not the ``read_count`` of the answer, which counts the rows that have one (2,165): a node read for two towns is one here."""
        return {
            "configured": self.configured,
            "towns": len(self.towns),
            "read": len(self._readings),
            "generated_utc": self._generated_utc,
            "last_refresh_utc": self.last_refresh_utc,
            "last_refresh_s": self.last_refresh_s,
            "last_error": self.last_error,
            "requests_a_read": self.requests_a_read,
            "requests_allowed": self.requests_allowed,
        }


def _asked_back(value: Any, now_unix: float) -> Optional[float]:
    """When a visitor last asked, as the file kept it: ``None`` when it is missing (a file of an earlier version), not a finite number,
    or ``WANTED_S`` ago or more (nobody asked within a day: nothing is read, as before the restart). A time to come (a clock set back)
    is taken as now, so that it never makes the list wanted for more than a day."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    asked = min(float(value), now_unix)
    return asked if now_unix - asked < WANTED_S else None


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
