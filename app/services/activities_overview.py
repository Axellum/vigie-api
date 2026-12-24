"""Every surf spot's activities in short (``GET /v1/activities/overview``; ADR 0016): one request for a list or a ranking.

Same verdicts as ``GET /v1/activities/{spot_id}``, worked out by the same code (``activities.build``), cut to the headline of each
activity: the best verdict of the daylight hours of the next 24 hours, why it is not ``good``, its best slot, and the verdict of the
current hour. No request is added to a provider: the swell and the wind of all the spots are the two every-spot answers that
``GET /v1/surf/overview`` reads and keeps (same cache entries), the tide is computed here, and the official coastal warnings are the
cached ones of ``GET /v1/vigilances``, asked once per spot and kept five minutes (and prewarmed by ``warm_overview`` while fresh).
Asking the warnings of every spot again takes seconds (about 17 on the server, up to 30 at the turn of the hour): while that is done,
the overview worked out last, if no older than ``PREVIOUS_SERVED_S``, is the answer, and the next one is worked out once, in the
background (``_rebuild``), rather than by every request that comes in meanwhile.

A spot the wave model gave nothing for is left out, never filled in. A spot whose warnings could not be read says so (``warnings:
unknown``) and nothing is capped there.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from app import clock
from app.attribution import SURF, credit_text
from app.collectors.surf import SurfForecastCollector
from app.models.activities import (
    ActivitiesOverview,
    ActivityAlert,
    ActivityOverview,
    BoatCategory,
    SpotActivities,
    WindRange,
)
from app.models.schemas import SeverityLevel
from app.models.surf import SurfSpot
from app.services import activities, surf, tides

_log = logging.getLogger("vigie.activities.overview")

HOUR = 3600
HEADLINE_HOURS = activities.HEADLINE_HOURS
WARNINGS_TTL_S = 300.0  # the answers cache says five minutes (ACTIVITIES_CACHE): a warning can come in
WARNINGS_PARALLEL = 6  # how many spots ask the warnings at once; the sources are cached, this only keeps the first call from piling up
PREVIOUS_SERVED_S = 2 * WARNINGS_TTL_S  # the overview of the last bucket is the answer while the next is worked out, up to this age
_LEVELS = (SeverityLevel.RED.value, SeverityLevel.ORANGE.value)  # the levels that change a verdict, the highest first

# Warnings read per spot: (5-minute wall bucket, alerts, whether they are known). Only an answer some source gave is
# kept: a failure is asked again on the next call.
_warnings_memo: dict[str, tuple[int, list[ActivityAlert], bool]] = {}
# The last overview worked out: what it was made from, the overview, and when it was worked out.
_memo: Optional[tuple[object, object, int, int, float, float, Optional[BoatCategory], ActivitiesOverview, float]] = None
# The overview being worked out again in the background, while the previous one is served (one at a time).
_rebuild: Optional[asyncio.Task[ActivitiesOverview]] = None


def _coastal_level(alerts: list[ActivityAlert], first_hour: int) -> Optional[str]:
    """The highest of ORANGE and RED among the warnings that stand at some moment of the 24 hours from ``first_hour``."""
    end_of_window = first_hour + HEADLINE_HOURS * HOUR
    standing = set()
    for alert in alerts:
        end = alert.ends_utc if alert.ends_utc is not None else alert.expires_utc
        if (alert.onset_utc is None or alert.onset_utc < end_of_window) and (end is None or end > first_hour):
            standing.add(alert.level)
    return next((level for level in _LEVELS if level in standing), None)


def summarize(
    spot: SurfSpot,
    swell: dict[str, Any],
    wind: Optional[dict[str, Any]],
    alerts: list[ActivityAlert],
    warnings_known: bool,
    wind_range: WindRange,
    now_unix: float,
    stale: bool = False,
    boat_category: Optional[BoatCategory] = None,
) -> SpotActivities:
    """One spot in short, from its parsed swell and wind: the forecast of ``GET /v1/activities/{spot_id}`` cut to its headlines."""
    base = surf.build_forecast(spot, swell, wind, 1, now_unix, stale)
    now_hour = int(now_unix // HOUR) * HOUR
    first = base.hours[0].time_utc if base.hours else now_hour
    context = activities.tide_context(spot, first, 1, now_unix)
    full = activities.build(base, context, alerts, warnings_known, [], wind_range, now_unix, boat_category)
    listed = []
    for a in full.activities:
        current = next((h.verdict for h in a.hours if h.time_utc == now_hour), None)
        listed.append(
            ActivityOverview(id=a.id, available=a.available, verdict=a.verdict, reason=a.reason, best_slot=a.best_slot, now=current)
        )
    return SpotActivities(
        id=spot.id,
        name=spot.name,
        place=spot.place,
        lat=spot.lat,
        lon=spot.lon,
        activities=listed,
        warnings="ok" if warnings_known else "unknown",
        coastal_level=_coastal_level(alerts, now_hour),
    )


def build(
    swell: dict[str, dict[str, Any]],
    wind: Optional[dict[str, dict[str, Any]]],
    warnings: dict[str, tuple[list[ActivityAlert], bool]],
    wind_range: WindRange,
    now_unix: float,
    stale: bool = False,
    boat_category: Optional[BoatCategory] = None,
) -> ActivitiesOverview:
    """Every spot in short from the parsed every-spot answers (pure: no request, no clock). ``warnings``: by spot id, the alerts and
    whether they could be read; a spot with no entry has its warnings unknown."""
    listed: list[SpotActivities] = []
    with tides.shared_oscillations():  # every spot asks the tide of the same hours: worked out once, not once per spot
        for raw in surf.spot_file()["spots"]:
            if raw["id"] not in swell:
                continue
            spot = surf.find_spot(raw["id"])
            alerts, known = warnings.get(spot.id, ([], False))
            try:
                listed.append(
                    summarize(spot, swell[spot.id], (wind or {}).get(spot.id), alerts, known, wind_range, now_unix, stale, boat_category)
                )
            except ValueError:
                _log.warning("activities overview: spot %s left out, its forecast could not be built", spot.id, exc_info=True)
    return ActivitiesOverview(
        generated_utc=int(now_unix),
        count=len(listed),
        wind_range=wind_range,
        boat_category=boat_category,
        spots=listed,
        rules=activities.RULES,
        derived=[
            "spots.activities",
            "spots.activities.verdict",
            "spots.activities.best_slot",
            "spots.activities.now",
            "spots.coastal_level",
        ],
        stale=stale,
        attribution=credit_text(*SURF),
    )


async def _warnings_of(
    vigilances: Any, spot_id: str, lat: float, lon: float, bucket: int, gate: asyncio.Semaphore
) -> tuple[list[ActivityAlert], bool]:
    kept = _warnings_memo.get(spot_id)
    if kept is not None and kept[0] == bucket:
        return kept[1], kept[2]
    async with gate:
        try:
            answer = await vigilances.for_point(lat, lon)
        except Exception:  # noqa: BLE001 - a failing source never fails the answer; the spot says its warnings are unknown
            _log.warning("coastal warnings unreadable for spot %s", spot_id, exc_info=True)
            return [], False
    alerts, known = activities.coastal_alerts(answer), activities.warnings_read(answer)
    # An answer too old to be known is kept too: asking every spot again at each request would not make it younger.
    if any(source.status != "unavailable" for source in answer.coverage):
        prev = _warnings_memo.get(spot_id)
        if prev is None or bucket >= prev[0]:
            _warnings_memo[spot_id] = (bucket, alerts, known)
    return alerts, known


async def overview(
    collector: SurfForecastCollector,
    vigilances: Any,
    now_unix: float,
    wind_min_kn: float = activities.DEFAULT_WIND_MIN_KN,
    wind_max_kn: float = activities.DEFAULT_WIND_MAX_KN,
    boat_category: Optional[BoatCategory] = None,
    *,
    demand: bool = True,
    cache_only: bool = False,
    previous: bool = True,
) -> ActivitiesOverview:
    """Every spot in short. ``surf.NoSurfForecast`` when the swell of no spot can be had; ``ValueError`` when the wind range is not one.

    ``demand=False`` is for the scheduler's prewarming read (forwarded to ``collector.fetch_all`` without recording client demand).
    ``cache_only=True`` reads only fresh cached surf answers without sending any upstream request.
    A request (``previous=True``, without ``cache_only``) whose overview is not worked out yet gets the one worked out last for the
    same wind range and boat category, when no older than ``PREVIOUS_SERVED_S``, and the next one is worked out in the background.
    """
    global _memo
    if not 0 < wind_min_kn < wind_max_kn <= activities.MAX_WIND_KN:
        raise ValueError(f"the wind range needs 0 < wind_min_kn < wind_max_kn <= {activities.MAX_WIND_KN:g}")
    points = tuple((raw["id"], raw["lat"], raw["lon"]) for raw in surf.spot_file()["spots"])
    quiet: dict[str, bool] = {}  # keep compatibility with stubs that omit ``demand`` / ``cache_only``
    if not demand:
        quiet["demand"] = False
    if cache_only:
        quiet["cache_only"] = True
    swell, wind = await asyncio.gather(
        collector.fetch_all("swell", points, **quiet),
        collector.fetch_all("wind", points, **quiet),
        return_exceptions=True,
    )
    if isinstance(swell, BaseException):
        raise surf.NoSurfForecast(f"the wave model gave no answer for the spots ({type(swell).__name__})")
    swell_data, swell_stale = swell
    wind_data: Optional[dict[str, dict[str, Any]]] = None
    wind_stale = False
    if not isinstance(wind, BaseException):
        wind_data, wind_stale = wind
    if cache_only and (swell_stale or isinstance(wind, BaseException) or wind_stale):
        raise surf.NoSurfForecast("cached surf answers are no longer fresh")
    hour = int(now_unix // HOUR)
    bucket = int(now_unix // WARNINGS_TTL_S)
    memo = _memo
    if (
        memo is not None
        and memo[0] is swell_data
        and memo[1] is wind_data
        and memo[2] == hour
        and memo[3] == bucket
        and (memo[4], memo[5], memo[6]) == (wind_min_kn, wind_max_kn, boat_category)
    ):
        return memo[7]
    if (
        previous
        and not cache_only
        and memo is not None
        and (memo[4], memo[5], memo[6]) == (wind_min_kn, wind_max_kn, boat_category)
        and 0 <= now_unix - memo[8] <= PREVIOUS_SERVED_S
    ):
        _rebuild_soon(collector, vigilances, now_unix, wind_min_kn, wind_max_kn, boat_category)
        return memo[7]
    gate = asyncio.Semaphore(WARNINGS_PARALLEL)
    asked = [(spot_id, lat, lon) for spot_id, lat, lon in points if spot_id in swell_data]
    answers = await asyncio.gather(*(_warnings_of(vigilances, spot_id, lat, lon, bucket, gate) for spot_id, lat, lon in asked))
    warnings = dict(zip((spot_id for spot_id, _, _ in asked), answers, strict=True))
    # Sea conditions rating and tide across all bundled spots: a fraction of a second of numpy, in a worker thread, as the surf overview.
    built = await clock.run_blocking(
        build,
        swell_data,
        wind_data,
        warnings,
        WindRange(min_kn=wind_min_kn, max_kn=wind_max_kn),
        now_unix,
        swell_stale or wind_stale,
        boat_category,
    )
    answered = all(spot_id in _warnings_memo and _warnings_memo[spot_id][0] >= bucket for spot_id in warnings)
    if answered and (_memo is None or (hour, bucket) >= (_memo[2], _memo[3])):
        _memo = (swell_data, wind_data, hour, bucket, wind_min_kn, wind_max_kn, boat_category, built, now_unix)
    return built


def _rebuild_soon(
    collector: SurfForecastCollector,
    vigilances: Any,
    now_unix: float,
    wind_min_kn: float,
    wind_max_kn: float,
    boat_category: Optional[BoatCategory],
) -> None:
    """Work the overview out again in the background, unless that is being done already (it then lands in ``_memo``)."""
    global _rebuild
    if _running() is not None:
        return
    _rebuild = asyncio.create_task(
        overview(collector, vigilances, now_unix, wind_min_kn, wind_max_kn, boat_category, demand=False, previous=False)
    )
    _rebuild.add_done_callback(_said)


def _said(task: asyncio.Task[ActivitiesOverview]) -> None:
    """A background overview that failed is logged; the requests go on with the previous one until it is too old."""
    if not task.cancelled() and task.exception() is not None:
        _log.warning("the activities overview could not be worked out again", exc_info=task.exception())


def _running() -> Optional[asyncio.Task[ActivitiesOverview]]:
    """The background overview still being worked out in this event loop (one left by a loop that is gone is not)."""
    task = _rebuild
    if task is None or task.done() or task.get_loop() is not asyncio.get_running_loop():
        return None
    return task


async def _rebuilt() -> None:
    """Wait for the overview being worked out in the background, if any (its failure was logged by ``_said``)."""
    task = _running()
    if task is not None:
        await asyncio.wait({task})


async def warm_overview(collector: SurfForecastCollector, vigilances: Any, now_unix: float) -> bool:
    """Keep the default ``GET /v1/activities/overview`` cache ready without adding provider demand.

    Rebuilds ``_memo`` (and refreshes expired ``_warnings_memo`` entries) for the default profile
    (``DEFAULT_WIND_MIN_KN``, ``DEFAULT_WIND_MAX_KN``, ``boat_category=None``) only when ``vigilances`` is available
    and both every-spot surf answers are already fresh in cache (``collector.all_fresh("swell") and
    collector.all_fresh("wind")``), passing ``demand=False`` and ``cache_only=True`` so no unrequested Open-Meteo
    call can ever be triggered. Skips pinning ``_memo`` if surf caches expired meanwhile or any spot's warnings
    could not be read. Returns ``True`` when ``_memo`` was rebuilt, ``False`` when skipped or already current.
    """
    if vigilances is None or not (collector.all_fresh("swell") and collector.all_fresh("wind")):
        return False
    before = _memo
    await _rebuilt()  # a request had it worked out already: the same warnings are not asked twice at once
    try:
        built = await overview(
            collector,
            vigilances,
            now_unix,
            activities.DEFAULT_WIND_MIN_KN,
            activities.DEFAULT_WIND_MAX_KN,
            None,
            demand=False,
            cache_only=True,
        )
    except surf.NoSurfForecast:
        return False
    return _memo is not before and _memo is not None and _memo[7] is built
