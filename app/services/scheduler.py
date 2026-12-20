"""Background scheduler and differential push detector (``app/services/scheduler.py``).

This service:

1. Refreshes the world snapshot periodically without blocking (``run_single_cycle``), serialized once for every client
   (``GET /v1/snapshot`` serves these bytes), saves its copy to SQLite (never in a request), and works out again the answers of
   ``GET /v1/snapshot``, ``GET /v1/geojson/hazards`` and ``GET /v1/events`` that visitors asked for within the last day and that
   no longer hold (``events_cache.EventsAnswers.warm``), so that the next visitor gets them ready.
2. Detects every **new alert** or **severity increase** (``detect_new_or_upgraded_hazards``:
   ``GREEN -> YELLOW -> ORANGE -> RED``, or a higher magnitude / intensity).
3. Pushes urgent alerts over WebSocket (``/v1/stream``) together with the updated embedded
   frame (``embedded_frame``) for the displays.
4. Watches the official weather warnings (MeteoAlarm, NWS) of the watched zones and of the positions the
   clients follow, and pushes the changes (``vigilance_push``): a warning that appears, whose level goes up,
   or that ends. The feeds of the countries that are needed are kept fresh (a cached feed costs no request).
5. Keeps the travel advice of the ministries fresh, in a loop of its own (``run_travel_cycle``, every ``TRAVEL_INTERVAL_S``): each new
   version of an advice is archived even when nobody asks, and the first read of the FCDO's 226 pages never delays a cycle.
6. Keeps what is slow to work out when its cache is cold ready, in a loop of its own (``run_warm_cycle``, every cycle and
   just after each 5-minute coastal-warnings bucket and hour rollover): the two every-spot answers of ``GET /v1/surf/overview``
   are read again a few minutes before they expire, and both ``GET /v1/surf/overview`` and ``GET /v1/activities/overview`` are
   worked out ahead of visitors (3.3 s and 7-8 s measured on cold hits). The same cache entries and requests as the route (at
   most one read per cache lifetime, a few minutes early), and none for an answer nobody asked for within the last day.
7. Makes the forecast wind, rain, cloud and quarter-hour rain maps of the next hour before it comes, in a loop of its own
   (``_maps_loop``): ``MAPS_PREPARE_LEAD_S`` before the half past (when ``nearest_hour`` changes) the frames of the coming hour are made
   from the GRIB files of Météo-France (``prepare`` of each collector: it starts the background fill of ``map_frames.py``, which makes
   the steps that are missing, one request at a time, and waits for it at most ``PREPARE_WAIT_S``), and just after the half past the
   answer of the hour is put together from them (``field``), so that no visitor waits for the portal. The same requests as a
   visitor would cause, a few minutes early, and none for a map nobody asked for within the last day (ADR 0062).
8. Reads the weather of the fixed list of towns twice an hour, at the minutes ``towns_weather.READ_MINUTES`` past the hour (7 and 47), in a
   loop of its own (``_towns_loop``, ADR 0052, ADR 0089): batches to the gateway and the self-hosted Open-Meteo only, and nothing when nobody
   asked for ``GET /v1/towns/weather`` within the last day (before a restart included: who asked is read back from disk, ADR 0093).
9. Keeps the weather of the main towns' cells warm for ``GET /v1/points``, in a loop of its own (``_points_warm_loop``, ADR 0087): the
   cells of the ``POINTS_WARM_CELLS`` most populous towns are read again just before their "now" part expires, from the self-hosted
   Open-Meteo and the gateway only (never the public API), whoever asked: the cells it holds must not wait for a client of
   ``/v1/points`` (ADR 0087, amended on 2026-12-20).
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any, Optional

from app import clock, metrics
from app.collectors.meteofrance_wind_field import nearest_hour
from app.models.schemas import SEVERITY_RANK, HazardAlert
from app.public_errors import public_error
from app.services import activities_overview as activities_overview_service
from app.services import points_warm
from app.services import surf as surf_service
from app.services.aggregator import AggregatorService
from app.services.earthquakes import is_felt_only
from app.services.embedded_frame import serialize_embedded_frame
from app.services.towns_weather import READ_MINUTES as TOWNS_READ_MINUTES
from app.services.vigilance import FollowedPoint

# How often the travel advice is looked at: each ministry is asked only when its cache (an hour) is over, so a look costs nothing
# most of the time.
TRAVEL_INTERVAL_S = 600

# The images of the next hour of the forecast wind and rain maps are made this long before the half past (a build takes a few
# seconds, the portal is sometimes slow), and the answer of the hour is put together this long after it.
MAPS_PREPARE_LEAD_S = 300.0
MAPS_SWITCH_DELAY_S = 2.0
MAPS_WANTED_S = 86400.0  # a map nobody asked for within this long is not made ahead


def seconds_to_hour_change(now_unix: float) -> float:
    """Seconds until ``nearest_hour`` changes (the next half past), exactly (``seconds_to_next_hour_change`` keeps at least a minute)."""
    return 3600.0 - ((now_unix - 1800.0) % 3600.0)


def seconds_to_towns_read(now_unix: float) -> float:
    """Seconds until the next read of the towns: the nearest of the minutes ``TOWNS_READ_MINUTES`` past an hour that is still to come (the
    next one when it is one of those moments now)."""
    return min(((minute * 60.0 - now_unix) % 3600.0) or 3600.0 for minute in TOWNS_READ_MINUTES)


def _value_increased(previous: Optional[float], current: Optional[float]) -> bool:
    """True when both values are known and the value went up."""
    return previous is not None and current is not None and current > previous


def detect_new_or_upgraded_hazards(
    previous_by_id: dict[str, HazardAlert],
    current_hazards: list[HazardAlert],
) -> list[HazardAlert]:
    """Return the alerts that are new or whose severity / intensity increased."""
    changed: list[HazardAlert] = []
    for h in current_hazards:
        if is_felt_only(h):
            continue  # an earthquake below the world feeds (ADR 0076) is shown, never pushed: its magnitude is revised often
        prev = previous_by_id.get(h.id)
        if prev is None:
            changed.append(h)
        elif SEVERITY_RANK[h.severity] > SEVERITY_RANK[prev.severity]:
            changed.append(h)
        elif _value_increased(prev.value_primary, h.value_primary) or (
            h.tsunami_warning and not prev.tsunami_warning
        ):
            changed.append(h)
    return changed


class BackgroundAlertScheduler:
    """Asynchronous scheduler of periodic collection and WebSocket push notification."""

    def __init__(
        self,
        aggregator: AggregatorService,
        ws_hub: Any,
        interval_seconds: int = 90,
    ) -> None:
        self.aggregator = aggregator
        self.ws_hub = ws_hub
        self.interval_seconds = max(10, int(interval_seconds))

        self.running: bool = False
        self.cycles_count: int = 0
        self.last_run_utc: Optional[int] = None
        self.last_push_utc: Optional[int] = None
        self.last_new_or_upgraded_count: int = 0
        self.last_error: Optional[str] = None
        self.last_vigilance_changes_count: int = 0
        self.last_vigilance_error: Optional[str] = None
        self._known_hazards: dict[str, HazardAlert] = {}
        self._task: Optional[asyncio.Task[None]] = None
        self._travel_task: Optional[asyncio.Task[None]] = None
        self.last_travel_run_utc: Optional[int] = None
        self.last_travel_error: Optional[str] = None
        self._warm_task: Optional[asyncio.Task[None]] = None
        self.last_warm_run_utc: Optional[int] = None
        self.last_warm_refreshed_utc: Optional[int] = None
        self.last_warm_error: Optional[str] = None
        self._maps_task: Optional[asyncio.Task[None]] = None
        self.last_maps_prepare_utc: Optional[int] = None
        self.last_maps_prepared: Optional[int] = None
        self.last_maps_switch_utc: Optional[int] = None
        self.last_maps_error: Optional[str] = None
        self._towns_task: Optional[asyncio.Task[None]] = None
        self.last_towns_run_utc: Optional[int] = None
        self.last_towns_error: Optional[str] = None
        self._points_warm_task: Optional[asyncio.Task[None]] = None
        self.last_points_warm_utc: Optional[int] = None
        self.last_points_warm_read: Optional[int] = None
        self.last_points_warm_failed: Optional[int] = None
        self.last_points_warm_error: Optional[str] = None
        self._saved_snapshot: Optional[Any] = None  # the snapshot whose copy SQLite holds
        self.last_ready_answers_worked: Optional[int] = None  # answers worked out again by the last cycle before a visitor asked

    def followed_points(self) -> list[FollowedPoint]:
        """The positions whose official warnings are watched: the watched zones (everyone is told), then the clients' own."""
        points = [
            FollowedPoint(
                key=f"zone:{zone['id']}",
                lat=float(zone["lat"]),
                lon=float(zone["lon"]),
                label={"zone_id": str(zone["id"]), "zone_name": str(zone["name"])},
                audience="all",
            )
            for zone in self.aggregator.monitored_zones
        ]
        client_points = getattr(self.ws_hub, "followed_points", lambda: set())()
        points.extend(
            FollowedPoint(key=f"point:{lat},{lon}", lat=lat, lon=lon, label={}, audience="followers")
            for lat, lon in sorted(client_points)
        )
        return points

    async def run_vigilance_cycle(self) -> int:
        """Look at the official warnings of the followed positions and push what changed; returns how many changes."""
        start = time.perf_counter()
        ok = False
        try:
            points = self.followed_points()
            await self.aggregator.vigilances.refresh(points)
            changes = await self.aggregator.vigilances.poll_changes(points)
            for point, change in changes:
                message = change.model_dump(mode="json")
                if point.audience == "all":
                    await self.ws_hub.broadcast(message)
                else:
                    await self.ws_hub.send_to_followers((point.lat, point.lon), message)
            self.last_vigilance_changes_count = len(changes)
            self.last_vigilance_error = None
            ok = True
            return len(changes)
        except Exception as exc:
            self.last_vigilance_error = f"{type(exc).__name__}: {exc}"
            return 0
        finally:
            metrics.record_scheduler_job("vigilance", time.perf_counter() - start, ok=ok)

    async def run_single_cycle(self) -> dict[str, Any]:
        """Run one full cycle: collect, compute the difference, push over WebSocket if needed."""
        start = time.perf_counter()
        ok = False
        now_utc = int(time.time())
        try:
            # The snapshot of the displays, made and serialized once for every client (``GET /v1/snapshot`` serves these bytes).
            await self.aggregator.snapshot_answer(asked=False)
            snapshot = self.aggregator.ready_snapshot()
            if snapshot is None:  # the answer was worked out by another caller meanwhile and not kept: make one for the diff
                snapshot = await self.aggregator.build_snapshot()
            if snapshot is not self._saved_snapshot:  # a new one: its copy in SQLite is written here, never by a request
                await self.aggregator.save_snapshot(snapshot)
                self._saved_snapshot = snapshot
            self.last_ready_answers_worked = await self.aggregator.warm_ready_answers()
            diff = detect_new_or_upgraded_hazards(self._known_hazards, snapshot.hazards)
            self._known_hazards = {h.id: h for h in snapshot.hazards}

            self.cycles_count += 1
            self.last_run_utc = now_utc
            self.last_new_or_upgraded_count = len(diff)
            self.last_error = None

            if diff:
                self.last_push_utc = now_utc
                frame_str = serialize_embedded_frame(snapshot=snapshot)
                await self.ws_hub.broadcast(
                    {
                        "event": "alert_push",
                        "server_utc": now_utc,
                        "global_status": snapshot.global_status.model_dump(),
                        "new_or_upgraded_count": len(diff),
                        "new_or_upgraded_hazards": [h.model_dump() for h in diff],
                        "embedded_frame": frame_str,
                    }
                )

            vigilance_changes = await self.run_vigilance_cycle()
            ok = True

            return {
                "status": "ok",
                "cycles_count": self.cycles_count,
                "last_run_utc": self.last_run_utc,
                "total_hazards": len(snapshot.hazards),
                "new_or_upgraded_count": len(diff),
                "new_or_upgraded_ids": [h.id for h in diff],
                "vigilance_changes_count": vigilance_changes,
                "max_severity": (
                    snapshot.global_status.max_severity.value
                    if snapshot.global_status.max_severity is not None
                    else None
                ),
            }
        except Exception as exc:
            self.last_error = public_error(f"{type(exc).__name__}: {exc}")
            return {
                "status": "error",
                "cycles_count": self.cycles_count,
                "last_run_utc": self.last_run_utc,
                "error": self.last_error,
            }
        finally:
            metrics.record_scheduler_job("main", time.perf_counter() - start, ok=ok)

    async def run_travel_cycle(self) -> None:
        """Keep the travel advice fresh and archive its new versions (a ministry that fails is only noted)."""
        start = time.perf_counter()
        ok = False
        try:
            await self.aggregator.travel.refresh()
            self.last_travel_run_utc = int(time.time())
            self.last_travel_error = None
            ok = True
        except Exception as exc:
            self.last_travel_error = f"{type(exc).__name__}: {exc}"
        finally:
            metrics.record_scheduler_job("travel", time.perf_counter() - start, ok=ok)

    async def run_warm_cycle(self) -> bool:
        """Keep the surf and activities overviews ready (see ``surf.warm_overview`` and ``activities_overview.warm_overview``).

        Returns True when an every-spot surf answer was read again. Failures in either warm step are isolated and
        noted in ``last_warm_error`` without discarding the other step's refresh or crashing the warm loop.
        """
        start = time.perf_counter()
        now_utc = int(clock.wall())
        refreshed = False
        errors: list[str] = []
        ok = False
        try:
            try:
                refreshed = await surf_service.warm_overview(self.aggregator.surf, clock.wall())
            except Exception as exc:
                errors.append(f"surf: {type(exc).__name__}: {exc}")
            try:
                vigilances = getattr(self.aggregator, "vigilances", None)
                await activities_overview_service.warm_overview(self.aggregator.surf, vigilances, clock.wall())
            except Exception as exc:
                errors.append(f"activities: {type(exc).__name__}: {exc}")
            self.last_warm_run_utc = now_utc
            self.last_warm_error = "; ".join(errors) or None
            if refreshed:
                self.last_warm_refreshed_utc = now_utc
            ok = not errors
            return refreshed
        finally:
            metrics.record_scheduler_job("warm", time.perf_counter() - start, ok=ok)

    def _map_collectors(self) -> list[Any]:
        """The collectors of the forecast wind and rain maps that this instance has and that a visitor asked for within the last day."""
        now = clock.wall()
        collectors = (
            getattr(self.aggregator, "meteofrance_wind_field", None),
            getattr(self.aggregator, "meteofrance_rain_field", None),
            getattr(self.aggregator, "meteofrance_cloud_field", None),
            getattr(self.aggregator, "meteofrance_rain_nowcast", None),
        )
        return [
            collector
            for collector in collectors
            if collector is not None and collector.last_asked_utc is not None and now - collector.last_asked_utc < MAPS_WANTED_S
        ]

    async def run_maps_prepare(self) -> int:
        """Make the images of the hour that begins at the next half past; how many grids are ready (a failure is only noted)."""
        start = time.perf_counter()
        ok = False
        try:
            now = clock.wall()
            switch_at = now + seconds_to_hour_change(now)
            coming = nearest_hour(switch_at + 1.0)
            ready = 0
            problems: list[str] = []
            for collector in self._map_collectors():
                try:
                    ready += await collector.prepare(coming, switch_at)
                    if collector.last_prepare_error:
                        problems.append(f"{collector.provider_id}: {collector.last_prepare_error}")
                except Exception as exc:
                    problems.append(f"{collector.provider_id}: {type(exc).__name__}: {exc}")
            self.last_maps_prepare_utc = int(now)
            self.last_maps_prepared = ready
            self.last_maps_error = "; ".join(problems) or None
            ok = not problems
            return ready
        finally:
            metrics.record_scheduler_job("maps_prepare", time.perf_counter() - start, ok=ok)

    async def run_maps_switch(self) -> None:
        """Just after the half past, put the answer of the new hour together from the images made before (a failure is only noted)."""
        start = time.perf_counter()
        ok = True
        try:
            for collector in self._map_collectors():
                try:
                    await collector.field(asked=False)
                except Exception as exc:
                    ok = False
                    self.last_maps_error = f"{collector.provider_id}: {type(exc).__name__}: {exc}"
            self.last_maps_switch_utc = int(clock.wall())
        finally:
            metrics.record_scheduler_job("maps_switch", time.perf_counter() - start, ok=ok)

    async def _maps_loop(self) -> None:
        while self.running:
            to_change = seconds_to_hour_change(clock.wall())
            if to_change > MAPS_PREPARE_LEAD_S:
                await asyncio.sleep(to_change - MAPS_PREPARE_LEAD_S)
                continue
            await self.run_maps_prepare()
            await asyncio.sleep(seconds_to_hour_change(clock.wall()) + MAPS_SWITCH_DELAY_S)
            await self.run_maps_switch()

    async def run_towns_cycle(self) -> bool:
        """Read the weather of the towns when a visitor asked for it within the last day; True when something was read."""
        towns = getattr(self.aggregator, "towns_weather", None)
        if towns is None or not towns.configured or not towns.wanted(clock.wall()):
            return False
        start = time.perf_counter()
        ok = False
        try:
            read = await towns.refresh()
            ok = getattr(towns, "last_error", None) is None
        except Exception as exc:  # the loop goes on: the answer held is served
            read = False
            towns.last_error = public_error(f"{type(exc).__name__}: {exc}")
        finally:
            metrics.record_scheduler_job("towns", time.perf_counter() - start, ok=ok)
        self.last_towns_run_utc = int(clock.wall())
        self.last_towns_error = towns.last_error
        return read

    async def _towns_loop(self) -> None:
        # While this loop runs the list is read at its minutes: a visitor's request reads it only once it is an hour old (ADR 0091).
        towns = getattr(self.aggregator, "towns_weather", None)
        if towns is not None:
            towns.scheduled = True
        try:
            while self.running:
                await clock.sleep(seconds_to_towns_read(clock.wall()))  # ``asyncio.sleep``; the tests play hours of it on a simulated clock
                await self.run_towns_cycle()
        finally:
            if towns is not None:
                towns.scheduled = False

    async def run_points_warm_cycle(self) -> bool:
        """Read the cells of the main towns ahead; True when a pass ran. Every pass runs, whoever asked (ADR 0087, amended on
        2026-12-20): the entries it reads are held in the caches for an hour after the last pass that read them, and a process that
        waited for a client of ``/v1/points`` (one it knows of: that memory starts empty at each restart) let them go an hour after
        its first pass, to the first flow of places. Only an instance without its own Open-Meteo stays out: the public API would be
        asked."""
        if not points_warm.configured():
            return False
        start = time.perf_counter()
        ok = False
        try:
            result = await points_warm.warm_main_towns(self.aggregator)
            self.last_points_warm_read = result.read
            self.last_points_warm_failed = result.failed
            self.last_points_warm_error = "the instance was late: the pass stopped early" if result.gave_up else None
            ok = not result.gave_up
        except Exception as exc:  # the loop goes on: a client who asks reads the place
            self.last_points_warm_error = f"{type(exc).__name__}: {exc}"
        finally:
            metrics.record_scheduler_job("points_warm", time.perf_counter() - start, ok=ok)
        self.last_points_warm_utc = int(clock.wall())
        return True

    async def _points_warm_loop(self) -> None:
        await asyncio.sleep(points_warm.POINTS_WARM_FIRST_PASS_S)
        await self.run_points_warm_cycle()
        while self.running:
            await asyncio.sleep(points_warm.POINTS_WARM_INTERVAL_S)
            await self.run_points_warm_cycle()

    async def _loop(self) -> None:
        while self.running:
            await self.run_single_cycle()
            await asyncio.sleep(self.interval_seconds)

    async def _travel_loop(self) -> None:
        while self.running:
            await self.run_travel_cycle()
            await asyncio.sleep(TRAVEL_INTERVAL_S)

    def warm_delay(self) -> float:
        """Seconds to the next warm cycle: the usual interval, shortened to land just after each 5-minute coastal-warnings
        bucket (and every turn of the hour), when the surf or activities overview has to be worked out again."""
        return min(float(self.interval_seconds), 300.0 - (clock.wall() % 300.0) + 1.0)

    async def _warm_loop(self) -> None:
        while self.running:
            await self.run_warm_cycle()
            await asyncio.sleep(self.warm_delay())

    def start(self) -> None:
        """Start the periodic collection loop as an asyncio background task."""
        if self.running:
            return
        self.running = True
        self._task = asyncio.create_task(self._loop())
        self._travel_task = asyncio.create_task(self._travel_loop())
        self._warm_task = asyncio.create_task(self._warm_loop())
        self._maps_task = asyncio.create_task(self._maps_loop())
        self._towns_task = asyncio.create_task(self._towns_loop())
        self._points_warm_task = asyncio.create_task(self._points_warm_loop())

    async def stop(self) -> None:
        """Stop the asyncio background task cleanly."""
        self.running = False
        for task in (self._task, self._travel_task, self._warm_task, self._maps_task, self._towns_task, self._points_warm_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self._task = None
        self._travel_task = None
        self._warm_task = None
        self._maps_task = None
        self._towns_task = None
        self._points_warm_task = None

    def get_status(self) -> dict[str, Any]:
        """Return the operational state of the scheduler."""
        return {
            "running": self.running,
            "interval_seconds": self.interval_seconds,
            "cycles_count": self.cycles_count,
            "last_run_utc": self.last_run_utc,
            "last_push_utc": self.last_push_utc,
            "last_new_or_upgraded_count": self.last_new_or_upgraded_count,
            "tracked_hazards_count": len(self._known_hazards),
            "last_error": self.last_error,
            "last_vigilance_changes_count": self.last_vigilance_changes_count,
            "last_vigilance_error": self.last_vigilance_error,
            "last_travel_run_utc": self.last_travel_run_utc,
            "last_travel_error": self.last_travel_error,
            "last_warm_run_utc": self.last_warm_run_utc,
            "last_warm_refreshed_utc": self.last_warm_refreshed_utc,
            "last_warm_error": self.last_warm_error,
            "last_maps_prepare_utc": self.last_maps_prepare_utc,
            "last_maps_prepared": self.last_maps_prepared,
            "last_maps_switch_utc": self.last_maps_switch_utc,
            "last_maps_error": self.last_maps_error,
            "last_towns_run_utc": self.last_towns_run_utc,
            "last_towns_error": self.last_towns_error,
            "last_points_warm_utc": self.last_points_warm_utc,
            "last_points_warm_read": self.last_points_warm_read,
            "last_points_warm_failed": self.last_points_warm_failed,
            "last_points_warm_error": self.last_points_warm_error,
            "last_ready_answers_worked": self.last_ready_answers_worked,
        }
