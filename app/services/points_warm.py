"""The weather of the main towns, read ahead so that a map of the world does not wait for it (ADR 0087).

A map of the site draws a pill per town it names and asks ``GET /v1/points`` for their cells. A cell nobody asked for within the
cache lifetimes costs about 50 ms of the API's processor (measured on 2026-12-17: 40 cold cells in 2.1 s on the server, 95 cells of a
full-screen map in 8.6 to 15 s through the site), on one thread, while the self-hosted Open-Meteo answers in 5 to 18 ms. The same
cell asked again is 3 ms.

This module reads, before any client asks, the cells of the ``POINTS_WARM_CELLS`` most populous towns of the list of ADR 0052
(``app/data/towns.json.gz``: the towns a map of a continent names first), into the cache entries ``/v1/points`` reads. They are the
"now" part (15 minutes), the "daily" part (1 hour) and the "hourly" part (6 hours): one pass every ``POINTS_WARM_INTERVAL_S``, a little
under the shortest, so that a pass reads again what has expired and nothing else.

What it never does: ask the public Open-Meteo API or MET Norway (``AggregatorService.warm_point``; the public quota is kept for the
points clients ask), run on an instance that has no self-hosted Open-Meteo, or run when no client asked ``/v1/points`` within the last
day. A pass stops after ``MAX_FAILURES_IN_A_ROW`` places in a row that could not be read (the instance is late: the places stay cold).
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from app import clock
from app.collectors.grid import snap_to_grid
from app.services.aggregator import AggregatorService
from app.services.towns_weather import load_towns, self_hosted_forecast_url

log = logging.getLogger(__name__)

# One place of the forecast is about 165 kB in the cache (its three parts, measured on 2026-11-24): 600 places are about 100 MB, and
# 1,800 of the 4,096 entries the collector keeps, which leaves room for the places visitors ask.
POINTS_WARM_CELLS = 600
# A little under the 15 minutes of the "now" part.
POINTS_WARM_INTERVAL_S = 840.0
# The first pass of a process that has just started: the cache is empty (it is not kept across a restart) and every deployment is a
# restart, so a visitor of the next minutes would pay for every cell. Short enough to be ready within the minute, long enough for the
# start-up requests to go first.
POINTS_WARM_FIRST_PASS_S = 30.0
POINTS_WARM_CONCURRENCY = 2
MAX_FAILURES_IN_A_ROW = 5
WANTED_S = 86400.0


@dataclass(frozen=True)
class WarmResult:
    """What a pass did: the cells read (or already held), the cells that could not be read, and whether it gave up early."""

    read: int
    failed: int
    gave_up: bool


def warm_cells(grid_deg: float, count: int = POINTS_WARM_CELLS) -> list[tuple[float, float]]:
    """The first ``count`` distinct nodes of the forecast grid the towns of the list fall in, the most populous town first."""
    seen: set[tuple[float, float]] = set()
    cells: list[tuple[float, float]] = []
    for town in load_towns():
        cell = snap_to_grid(town.lat, town.lon, grid_deg)
        if cell in seen:
            continue
        seen.add(cell)
        cells.append(cell)
        if len(cells) >= count:
            break
    return cells


def configured() -> bool:
    """Whether this instance has a self-hosted Open-Meteo: without one a read would go to the public API, which is never asked here."""
    return self_hosted_forecast_url() is not None


def wanted(aggregator: AggregatorService, now_unix: Optional[float] = None) -> bool:
    return aggregator.points_wanted(clock.wall() if now_unix is None else now_unix, WANTED_S)


async def warm_main_towns(aggregator: AggregatorService, count: int = POINTS_WARM_CELLS) -> WarmResult:
    """One pass: read the cells of the main towns, ``POINTS_WARM_CONCURRENCY`` at a time (a cell already held costs a cache hit)."""
    cells = warm_cells(aggregator.open_meteo.grid_deg, count)
    queue: asyncio.Queue[tuple[float, float]] = asyncio.Queue()
    for cell in cells:
        queue.put_nowait(cell)
    counts = {"read": 0, "failed": 0, "in_a_row": 0}

    async def worker() -> None:
        while counts["in_a_row"] < MAX_FAILURES_IN_A_ROW:
            try:
                lat, lon = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            try:
                ok = await aggregator.warm_point(lat, lon)
            except Exception as exc:  # a place that cannot be read stays cold: a client who asks reads it
                log.debug("points warm: %s,%s: %s", lat, lon, type(exc).__name__)
                ok = False
            if ok:
                counts["read"] += 1
                counts["in_a_row"] = 0
            else:
                counts["failed"] += 1
                counts["in_a_row"] += 1
            await asyncio.sleep(0)  # a client's request is served between two places

    await asyncio.gather(*(worker() for _ in range(POINTS_WARM_CONCURRENCY)))
    return WarmResult(read=counts["read"], failed=counts["failed"], gave_up=counts["in_a_row"] >= MAX_FAILURES_IN_A_ROW)
