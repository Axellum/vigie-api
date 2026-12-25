"""The fresh snow forecast at the top of every ski area, read in batches once an hour and served as one answer (``GET /v1/ski/snowfall``,
ADR 0074).

An alert such as "15 cm or more of fresh snow in the next 48 hours at a ski area you follow" (lot 4 of the alerts of the site's
notification server) needs the snow to come at every followed area, every hour, whatever the number of people who follow them. Asking
``GET /v1/point?elevation=`` for each area would make one reading per area and per client. This module reads **every area of the list
at once** (``GET /v1/ski/areas``: the 245 of France, ``app/data/ski-areas.json.gz``, and those of other countries,
``app/data/ski-areas-abroad.json.gz``, ADR 0067) in a few batched requests and keeps **one answer ready**, as the weather of the
towns does (``towns_weather.py``, ADR 0052).

**Where the snow comes from.** Only from instances of our own, never from the public Open-Meteo API:

- in the box of metropolitan France and Corsica (``in_france_box``), the vigie-meteo gateway (``VIGIE_METEO_GATEWAY_URL``) with
  ``models=meteofrance_seamless``, the source ``GET /v1/point`` reads there (AROME HD to about +51 hours, then ARPEGE);
- elsewhere (the areas of the other countries outside that box), the self-hosted Open-Meteo (``VIGIE_OPEN_METEO_FORECAST_URL``,
  ADR 0039).

Each has a collector and a circuit breaker of its own: ``meteofrance_ski_snowfall`` for the gateway, a French source
(``french_source``, the Météo-France family of the alerts), and ``ski_snowfall`` for the self-hosted Open-Meteo. When every batch of
the gateway fails, its breaker counts it even if Open-Meteo answers: one collector for both counted a failure only when every batch of
both failed, so the gateway down looked healthy.

Both take a list of coordinates and of heights in one request: ``BATCH_SIZE`` areas a request, ``CONCURRENCY`` at a time for each. Measured on
2026-11-30 on the gateway of the public server: 100 areas in 0.5 s. An area is asked at the node of the weather grid it falls in
(``grid_deg``, as ``/v1/point``) and **at its top** (``top_m``, the highest lift station), so that its snow is the one the site and the
app show for "7 days at the top" (``/v1/point?elevation=top_m``); Open-Meteo picks the cell whose height is nearest, which changes the
snow (read on 2026-11-30: at La Grave, 0.4 cm at the top for 0 cm at the foot over 5 days). An area with no height is asked at the
ground of its point (``elevation_m`` null).

**What is served** for each area: its identifier, name, position and the height asked, then the source, when it was read, the first
hour counted, and the snowfall of the next 24 and 48 hours (``snowfall_24h_cm``, ``snowfall_48h_cm``: the sums of Open-Meteo's
``snowfall``, the snow of each hour, centimetres) with the end of the first and of the last hour that brings at least
``SNOW_HOUR_CM`` (``snow_from_utc``, ``snow_until_utc``: "by Thursday evening"). A sum is ``null`` when one hour of it is missing:
never a partial sum. An area no reading reached has only ``null`` snow. When a batch fails, its areas keep their previous reading,
with its own ``read_utc``; the answer says ``stale`` when its newest reading is older than ``STALE_S``.

**When.** On demand: an answer older than ``REFRESH_S`` is read again in the background when it is asked for, and served as it is
meanwhile (the notification server asks every half hour). Nothing is read while nobody asks.

A model forecast, not a measure, and not a statement that an area is open or that its slopes are safe.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.attribution import credit_text
from app.collectors.base import SELF_HOSTED_CONNECTION, BaseCollector, Collected
from app.collectors.grid import coord_str, snap_to_grid
from app.collectors.meteo_gateway import meteo_gateway_url_from_env
from app.collectors.meteofrance_weather import MODELS as METEOFRANCE_MODELS
from app.collectors.meteofrance_weather import in_france_box, meteo_weather_enabled_from_env
from app.etag import etag_of
from app.public_errors import public_error
from app.services import beaches
from app.services.towns_weather import self_hosted_forecast_url

log = logging.getLogger(__name__)

HOURS = 48
BATCH_SIZE = 100
CONCURRENCY = 2
REFRESH_S = 3600.0
STALE_S = 3 * 3600.0
SUMMARY_MAX_AGE_S = 24 * 3600.0  # the snow summary, which starts no read, gives a reading this long, with its time
TIMEOUT_S = 60.0
SNOW_HOUR_CM = 0.1  # an hour with less is not "snowing" for `snow_from_utc` and `snow_until_utc` (the app shows "—" below 0.1)
CACHE_CONTROL = "public, max-age=300, stale-while-revalidate=3600"
EXPECTED_UNIT = "cm"

SOURCE_METEOFRANCE = "meteofrance"
SOURCE_OPEN_METEO = "open-meteo"
SOURCE_CREDITS = {SOURCE_METEOFRANCE: ("meteofrance_weather",), SOURCE_OPEN_METEO: ("open_meteo",)}
# One provider a source, each with its circuit breaker (see the module).
PROVIDER_IDS = {SOURCE_METEOFRANCE: "meteofrance_ski_snowfall", SOURCE_OPEN_METEO: "ski_snowfall"}
PROVIDER_NAMES = {
    SOURCE_METEOFRANCE: "Fresh snow of the ski areas in the box of France (Météo-France models through the vigie-meteo gateway, in batches)",
    SOURCE_OPEN_METEO: "Fresh snow of the ski areas outside the box of France (self-hosted Open-Meteo, in batches)",
}
OFF_REASONS = {
    SOURCE_METEOFRANCE: "no vigie-meteo gateway with its weather on (VIGIE_METEO_GATEWAY_URL): the ski areas in the box of France are not read",
    SOURCE_OPEN_METEO: "no self-hosted Open-Meteo (VIGIE_OPEN_METEO_FORECAST_URL): the ski areas outside the box of France are not read",
}
# the list: the IGN and OpenStreetMap in France, OpenStreetMap and the Copernicus DEM (the heights asked) elsewhere (ADR 0067)
LIST_CREDITS = ("ign_bdtopo", "ign_rge_alti", "osm_beaches_ski", "copernicus_dem")
NOTE = (
    "The snowfall forecast at the top of every ski area of GET /v1/ski/areas (its highest lift station), read once an hour at the node of "
    "the weather grid it falls in: the sum of the model's snow of each hour over the next 24 and 48 hours. A model forecast, not a "
    "measure, and not a statement that an area is open or that its slopes are safe. Not for safety."
)


@dataclass(frozen=True)
class Area:
    """One ski area of the list: where its snow is asked, and at what height (``None``: the ground of the point)."""

    id: str
    name: str
    lat: float
    lon: float
    elevation_m: Optional[int]


@dataclass(frozen=True)
class Reading:
    """The snow of one node at one height, as the source gave it (``None`` for a sum it did not complete)."""

    source: str
    read_utc: int
    from_utc: int  # the start of the first hour counted
    snowfall_24h_cm: Optional[float]
    snowfall_48h_cm: Optional[float]
    snow_from_utc: Optional[int]
    snow_until_utc: Optional[int]


Node = tuple[float, float, Optional[int]]  # (lat, lon, height asked)


def load_areas() -> tuple[Area, ...]:
    """The ski areas of the bundled list, in its order, each at its top (else its foot, else the ground)."""
    found = []
    for entry in beaches.area_entries():
        area = entry.area
        height = area.top_m if area.top_m is not None else area.foot_m
        found.append(Area(area.id, area.name, area.lat, area.lon, None if height is None else int(height)))
    return tuple(found)


def _iso_utc(text: Any) -> Optional[int]:
    """An Open-Meteo time asked with ``timezone=GMT`` (``2026-11-30T17:00``) as epoch seconds; ``None`` when it is not one."""
    if not isinstance(text, str):
        return None
    try:
        return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        return None


def _amount(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or value < 0:
        return None
    return float(value)


def parse_location(item: Any, source: str, read_utc: int) -> Optional[Reading]:
    """The snow of the next 48 hours of one location of an Open-Meteo answer, from the hour after ``read_utc``'s.

    Open-Meteo's ``snowfall`` at a time is the snow of the hour that ends then: the hours counted end after the current hour and
    no later than 48 hours after it. ``None`` when the answer has no hourly snow in centimetres (nothing is placed)."""
    if not isinstance(item, dict):
        return None
    hourly = item.get("hourly")
    units = item.get("hourly_units") or {}
    if not isinstance(hourly, dict) or units.get("snowfall") != EXPECTED_UNIT:
        return None
    current_hour = (read_utc // 3600) * 3600
    by_end: dict[int, Optional[float]] = {}
    for moment, value in zip(hourly.get("time") or [], hourly.get("snowfall") or [], strict=False):
        end = _iso_utc(moment)
        if end is not None and current_hour < end <= current_hour + HOURS * 3600:
            by_end[end] = _amount(value)
    ends = [current_hour + 3600 * (k + 1) for k in range(HOURS)]

    def total(hours: int) -> Optional[float]:
        values = [by_end.get(end) for end in ends[:hours]]
        if any(value is None for value in values):
            return None  # a missing hour: the sum is unknown, never a partial sum
        return round(sum(values), 1)  # type: ignore[arg-type]

    snowy = [end for end in ends if (by_end.get(end) or 0.0) >= SNOW_HOUR_CM]
    return Reading(
        source=source,
        read_utc=read_utc,
        from_utc=current_hour,
        snowfall_24h_cm=total(24),
        snowfall_48h_cm=total(HOURS),
        snow_from_utc=snowy[0] if snowy else None,
        snow_until_utc=snowy[-1] if snowy else None,
    )


@dataclass(frozen=True)
class Readings:
    by_node: dict[tuple[str, Node], Reading]
    failed_batches: int
    batches: int
    problems: tuple[str, ...] = ()


class SkiSnowfallCollector(BaseCollector[Readings]):
    """The snow of the next 48 hours of the nodes of the ski areas of one source (the gateway in the box of France, the self-hosted
    Open-Meteo elsewhere), in batches. Its circuit breaker counts a failure when every batch of its source fails."""

    def __init__(
        self,
        source: str,
        nodes: Sequence[Node],
        url: str,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        super().__init__(
            provider_id=PROVIDER_IDS[source],
            name=PROVIDER_NAMES[source],
            domain="weather",
            ttl_seconds=int(REFRESH_S),
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=TIMEOUT_S,
            http_client=http_client,
            connection=SELF_HOSTED_CONNECTION,
        )
        self.source = source
        self._nodes = list(nodes)
        self._url = f"{url}/v1/forecast" if source == SOURCE_METEOFRANCE else url

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Readings]:
        previous_entry = kwargs.pop("previous", None)
        by_node: dict[tuple[str, Node], Reading] = dict(previous_entry.value.by_node) if previous_entry is not None else {}
        batches: list[list[Node]] = []
        # A request carries heights for all its locations or for none: the areas with no height go in batches of their own.
        for with_height in (True, False):
            group = [node for node in self._nodes if (node[2] is not None) == with_height]
            batches.extend(group[start : start + BATCH_SIZE] for start in range(0, len(group), BATCH_SIZE))
        semaphore = asyncio.Semaphore(CONCURRENCY)
        results = await asyncio.gather(*(self._batch(client, semaphore, nodes) for nodes in batches), return_exceptions=True)
        failed = 0
        problems: list[str] = []
        for result in results:
            if isinstance(result, BaseException):
                failed += 1
                problems.append(f"{self.source}: {self.redact(f'{type(result).__name__}: {result}')}")
                continue  # its areas keep their previous reading, with its own time
            by_node.update(result)
        if batches and failed == len(batches):
            raise ValueError(f"no batch of the ski areas could be read from {self.source}: " + "; ".join(problems[:3]))
        return Collected(Readings(by_node, failed, len(batches), tuple(problems[:3])), fresh_for_s=REFRESH_S)

    async def _batch(self, client: httpx.AsyncClient, semaphore: asyncio.Semaphore, nodes: list[Node]) -> dict[tuple[str, Node], Reading]:
        source = self.source
        params = {
            "latitude": ",".join(coord_str(lat) for lat, _, _ in nodes),
            "longitude": ",".join(coord_str(lon) for _, lon, _ in nodes),
            "hourly": "snowfall",
            "forecast_hours": str(HOURS + 1),  # the current hour (already under way) and the 48 after it
            "timezone": "GMT",
        }
        if nodes[0][2] is not None:
            params["elevation"] = ",".join(str(height) for _, _, height in nodes)
        if source == SOURCE_METEOFRANCE:
            params["models"] = METEOFRANCE_MODELS
        async with semaphore:
            response = await self._get(client, self._url, params=params)
        response.raise_for_status()
        read_utc = int(clock.wall())
        payload = response.json()
        items = payload if isinstance(payload, list) else [payload]
        if len(items) != len(nodes):
            raise ValueError(f"{len(items)} locations answered for {len(nodes)} asked")
        readings: dict[tuple[str, Node], Reading] = {}
        for node, item in zip(nodes, items, strict=True):
            reading = parse_location(item, source, read_utc)
            if reading is not None:
                readings[(source, node)] = reading
        return readings


class SkiSnowfallService:
    """The answer of ``GET /v1/ski/snowfall``, kept ready (see the module)."""

    def __init__(
        self,
        areas: Sequence[Area],
        grid_deg: float,
        gateway_url: Optional[str],
        open_meteo_url: Optional[str],
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.areas = tuple(areas)
        self.node_of: dict[str, Node] = {}
        self.source_of: dict[str, Optional[str]] = {}
        nodes: dict[str, list[Node]] = {SOURCE_METEOFRANCE: [], SOURCE_OPEN_METEO: []}
        seen: set[tuple[str, Node]] = set()
        for area in self.areas:
            lat, lon = snap_to_grid(area.lat, area.lon, grid_deg)
            node: Node = (lat, lon, area.elevation_m)
            if gateway_url and in_france_box(area.lat, area.lon):
                source: Optional[str] = SOURCE_METEOFRANCE
            elif open_meteo_url:
                source = SOURCE_OPEN_METEO
            else:
                source = None  # no instance of our own for this area: it is not read (null snow)
            self.node_of[area.id] = node
            self.source_of[area.id] = source
            if source is not None and (source, node) not in seen:
                seen.add((source, node))
                nodes[source].append(node)
        urls = {SOURCE_METEOFRANCE: gateway_url, SOURCE_OPEN_METEO: open_meteo_url}
        # One collector a source that has areas to read; a source with no instance of ours is off (``off_sources``).
        self.collectors: tuple[SkiSnowfallCollector, ...] = tuple(
            SkiSnowfallCollector(source, nodes[source], url, http_client=http_client)
            for source, url in urls.items()
            if url and nodes[source]
        )
        self._off = tuple(source for source, url in urls.items() if not url)
        self.configured = bool(self.collectors)
        self._readings: dict[tuple[str, Node], Reading] = {}
        self._generated_utc: Optional[int] = None
        self._body: Optional[bytes] = None
        self._etag: Optional[str] = None
        self._body_stale: Optional[bool] = None
        self._refresh_task: Optional[asyncio.Task[None]] = None
        self._reading = asyncio.Lock()
        self.last_refresh_s: Optional[float] = None
        self.last_error: Optional[str] = None

    def off_sources(self) -> list[dict[str, str]]:
        """The sources of the fresh snow this instance has no instance of its own for, and why (``disabled_sources``)."""
        return [
            {"provider_id": PROVIDER_IDS[source], "name": PROVIDER_NAMES[source], "domain": "weather", "reason": OFF_REASONS[source]}
            for source in self._off
        ]

    async def refresh(self) -> bool:
        """Read every batch of every source again (the batches that fail keep their areas' previous readings; a source whose
        batches all fail counts a failure in its own circuit breaker, the other is read all the same); True when something was read."""
        if not self.collectors:
            return False
        if self._reading.locked():  # a read is under way: its result is this one's, not a second read
            async with self._reading:
                return self._generated_utc is not None
        async with self._reading:
            started = clock.monotonic()
            results = await asyncio.gather(
                *(c.fetch_ex(cache_key="all", force_refresh=True, allow_stale_on_error=False) for c in self.collectors),
                return_exceptions=True,
            )
            problems: list[str] = []
            read = False
            for collector, result in zip(self.collectors, results, strict=True):
                if isinstance(result, BaseException):
                    if not isinstance(result, Exception):
                        raise result
                    problems.append(f"{collector.source}: {type(result).__name__}: {collector.redact(str(result))}")
                    continue
                problems.extend(result.value.problems)
                self._readings.update(result.value.by_node)
                read = True
            self.last_error = public_error("; ".join(problems)) or None
            if not read:
                return False
            self.last_refresh_s = round(clock.monotonic() - started, 2)
            self._generated_utc = int(clock.wall())
            self._body = None
            return True

    def needs_refresh(self, now_unix: float) -> bool:
        return self._generated_utc is None or now_unix - self._generated_utc >= REFRESH_S

    def _start_refresh(self) -> None:
        if not self.collectors or (self._refresh_task is not None and not self._refresh_task.done()):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:  # asked outside an event loop (a script, a test): nothing is started, the answer held is served
            return
        if self._refresh_task is not None and self._refresh_task.get_loop() is not loop:
            self._refresh_task = None
        self._refresh_task = loop.create_task(self._refresh_quietly())

    async def _refresh_quietly(self) -> None:
        try:
            await self.refresh()
        except Exception as exc:  # never let a background read fail loudly: the answer held is served
            self.last_error = public_error(f"{type(exc).__name__}: {exc}")

    def answer(self) -> tuple[bytes, str]:
        """The answer and its entity tag. Starts a read in the background when the answer is missing or older than ``REFRESH_S``."""
        now = clock.wall()
        if self.configured and self.needs_refresh(now):
            self._start_refresh()
        stale = self._is_stale(now)
        if self._body is None or self._body_stale != stale:
            self._body = self._serialize(stale)
            self._body_stale = stale
            self._etag = etag_of(self._body)
        assert self._etag is not None
        return self._body, self._etag

    def latest_if_ready(self) -> tuple[Optional[dict[str, Reading]], Optional[str], tuple[str, ...]]:
        """Return cached ``(readings_by_area_id, etag, credit_keys)`` purely from memory, without starting a refresh; a
        reading older than ``SUMMARY_MAX_AGE_S`` is left out: the 24 hours it told are over."""
        if self._generated_utc is None or not self._readings:
            return None, None, ()
        stale = self._is_stale(clock.wall())
        if self._body is None or self._body_stale != stale:
            self._body = self._serialize(stale)
            self._body_stale = stale
            self._etag = etag_of(self._body)
        now = clock.wall()
        by_area_id: dict[str, Reading] = {}
        sources_used: set[str] = set()
        for area in self.areas:
            source = self.source_of[area.id]
            if source is None:
                continue
            reading = self._readings.get((source, self.node_of[area.id]))
            if reading is not None and now - reading.read_utc <= SUMMARY_MAX_AGE_S:
                by_area_id[area.id] = reading
                sources_used.add(reading.source)
        credits = tuple(key for source in sorted(sources_used) for key in SOURCE_CREDITS[source])
        return by_area_id, self._etag, credits

    def _is_stale(self, now_unix: float) -> bool:
        if not self._readings:
            return False
        newest = max(reading.read_utc for reading in self._readings.values())
        return now_unix - newest > STALE_S

    def _serialize(self, stale: bool) -> bytes:
        if not self.configured:
            status = "not_configured"
        elif self._generated_utc is None:
            status = "pending"
        else:
            status = "ok"
        rows: list[dict[str, Any]] = []
        sources_used: set[str] = set()
        for area in self.areas:
            source = self.source_of[area.id]
            reading = self._readings.get((source, self.node_of[area.id])) if source is not None else None
            if reading is not None:
                sources_used.add(reading.source)
            rows.append(
                {
                    "id": area.id,
                    "name": area.name,
                    "lat": area.lat,
                    "lon": area.lon,
                    "elevation_m": area.elevation_m,
                    "source": None if reading is None else reading.source,
                    "read_utc": None if reading is None else reading.read_utc,
                    "from_utc": None if reading is None else reading.from_utc,
                    "snowfall_24h_cm": None if reading is None else reading.snowfall_24h_cm,
                    "snowfall_48h_cm": None if reading is None else reading.snowfall_48h_cm,
                    "snow_from_utc": None if reading is None else reading.snow_from_utc,
                    "snow_until_utc": None if reading is None else reading.snow_until_utc,
                }
            )
        generated = self._generated_utc
        credits = [*(key for source in sorted(sources_used) for key in SOURCE_CREDITS[source]), *LIST_CREDITS]
        body = {
            "status": status,
            "generated_utc": generated,
            "generated_at": None if generated is None else datetime.fromtimestamp(generated, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stale": stale,
            "hours": HOURS,
            "count": len(rows),
            "read_count": sum(1 for row in rows if row["read_utc"] is not None),
            "areas": rows,
            "sources": {source: credit_text(*SOURCE_CREDITS[source]) for source in sorted(sources_used)},
            "derived": ["snowfall_24h_cm", "snowfall_48h_cm", "snow_from_utc", "snow_until_utc", "elevation_m"],
            "note": NOTE,
            "attribution": credit_text(*credits),
        }
        return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

    def status(self) -> dict[str, Any]:
        return {
            "configured": self.configured,
            "areas": len(self.areas),
            "read": len(self._readings),
            "generated_utc": self._generated_utc,
            "last_refresh_s": self.last_refresh_s,
            "last_error": self.last_error,
        }


_shared: Optional[SkiSnowfallService] = None
_shared_lock = threading.Lock()  # built in a worker thread (the list of areas is read from disk): one build, whatever asks first


def shared(grid_deg: float) -> SkiSnowfallService:
    """The service of this instance, built at its first use from the environment (the gateway when its weather is on, and the
    self-hosted Open-Meteo), at the weather grid of ``GET /v1/point``."""
    global _shared
    with _shared_lock:
        if _shared is None:
            gateway_url, _problem = meteo_gateway_url_from_env()
            _shared = SkiSnowfallService(
                load_areas(),
                grid_deg,
                gateway_url if meteo_weather_enabled_from_env() else None,
                self_hosted_forecast_url(),
            )
        return _shared
