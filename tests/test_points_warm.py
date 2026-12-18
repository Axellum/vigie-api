"""The cells of the main towns read ahead for ``GET /v1/points`` (ADR 0087, ``app/services/points_warm.py``).

Zero network calls: every provider is simulated with ``httpx.MockTransport`` or mocked.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from app import clock
from app.collectors.open_meteo_hosts import get_open_meteo, without_public_fallback
from app.collectors.weather import DEFAULT_OPEN_METEO_FORECAST_URL, OpenMeteoCollector
from app.services import points_warm
from app.services.scheduler import BackgroundAlertScheduler
from app.services.towns_weather import load_towns
from tests.helpers import SimClock, make_service
from tests.test_open_meteo_hosts import OWN, PARAMS, WITH_VALUES, Upstream
from tests.test_point_elevation import CHAMONIX, open_meteo_router


async def _ask(collector: OpenMeteoCollector, upstream: Upstream) -> httpx.Response:
    async with upstream.client() as client:
        return await get_open_meteo(collector, client, OWN, DEFAULT_OPEN_METEO_FORECAST_URL, PARAMS)


async def test_a_read_ahead_never_asks_the_public_api_when_the_instance_is_late(sim_clock: SimClock) -> None:
    late = Upstream(own=httpx.ReadTimeout("late"))
    with without_public_fallback(), pytest.raises(httpx.ReadTimeout):
        await _ask(OpenMeteoCollector(), late)
    assert late.hosts == ["open-meteo.internal"]

    # The same read made for a client does fall back to the public API: the switch is for the read ahead only.
    for_a_client = Upstream(own=httpx.ReadTimeout("late"))
    response = await _ask(OpenMeteoCollector(), for_a_client)
    assert response.json() == WITH_VALUES
    assert for_a_client.hosts == ["open-meteo.internal", "api.open-meteo.com"]


async def test_a_read_ahead_never_asks_the_public_api_when_the_instance_has_no_data(sim_clock: SimClock) -> None:
    empty = Upstream(own={"current": {"time": 1, "temperature_2m": None}})
    with without_public_fallback():
        await _ask(OpenMeteoCollector(), empty)
    assert empty.hosts == ["open-meteo.internal"]


def test_the_cells_are_those_of_the_most_populous_towns_each_once() -> None:
    cells = points_warm.warm_cells(0.05, 50)
    assert len(cells) == len(set(cells)) == 50
    first = load_towns()[0]
    assert cells[0] == (round(round(first.lat / 0.05) * 0.05, 2), round(round(first.lon / 0.05) * 0.05, 2))
    assert len(points_warm.warm_cells(0.05, 10_000)) < len(load_towns()) + 1  # two towns of one node share a cell


async def test_a_cell_read_ahead_costs_a_client_no_request(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "warm.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))

    assert await service.warm_point(*CHAMONIX) is True
    read = len(provider.requests)
    assert read == 3  # now, daily, hourly

    answer = await service.build_points_response([CHAMONIX])
    assert answer.places[0].current is not None and answer.places[0].hourly
    assert len(provider.requests) == read  # all from the cache the pass filled


async def test_points_are_wanted_for_a_day_after_a_client_asked(sim_clock: SimClock, tmp_path: Path) -> None:
    service = make_service(tmp_path / "wanted.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    assert not service.points_wanted(clock.wall())
    await service.build_points_response([CHAMONIX])
    assert service.points_wanted(clock.wall())
    assert not service.points_wanted(clock.wall() + points_warm.WANTED_S + 1, points_warm.WANTED_S)


async def test_a_pass_reads_every_cell_and_gives_up_when_the_instance_is_late(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "pass.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    asked: list[tuple[float, float]] = []

    async def read(lat: float, lon: float) -> bool:
        asked.append((lat, lon))
        return True

    monkeypatch.setattr(service, "warm_point", read)
    done = await points_warm.warm_main_towns(service, count=30)
    assert (done.read, done.failed, done.gave_up) == (30, 0, False)
    assert len(set(asked)) == 30

    async def late(lat: float, lon: float) -> bool:
        return False

    monkeypatch.setattr(service, "warm_point", late)
    done = await points_warm.warm_main_towns(service, count=100)
    assert done.gave_up and done.read == 0
    assert points_warm.MAX_FAILURES_IN_A_ROW <= done.failed < 100  # it stopped, it did not ask all 100


async def test_the_scheduler_warms_only_for_an_instance_with_its_own_open_meteo_that_a_client_asked(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "sched.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    scheduler = BackgroundAlertScheduler(service, ws_hub=None)
    passes: list[int] = []

    async def warm(aggregator: Any, count: int = 0) -> points_warm.WarmResult:
        passes.append(1)
        return points_warm.WarmResult(read=600, failed=0, gave_up=False)

    monkeypatch.setattr(points_warm, "warm_main_towns", warm)

    monkeypatch.setattr(points_warm, "configured", lambda: False)
    await service.build_points_response([CHAMONIX])
    assert await scheduler.run_points_warm_cycle() is False  # no self-hosted instance: the public API would be asked

    monkeypatch.setattr(points_warm, "configured", lambda: True)
    service.points_asked_utc = None
    assert await scheduler.run_points_warm_cycle() is False  # nobody asked /v1/points

    await service.build_points_response([CHAMONIX])
    assert await scheduler.run_points_warm_cycle() is True
    assert passes == [1]
    # The first pass of a process needs no client: its memory of them is empty, and so is its cache.
    service.points_asked_utc = None
    assert await scheduler.run_points_warm_cycle(after_restart=True) is True
    assert passes == [1, 1]
    monkeypatch.setattr(points_warm, "configured", lambda: False)
    assert await scheduler.run_points_warm_cycle(after_restart=True) is False  # still never the public API
    monkeypatch.setattr(points_warm, "configured", lambda: True)
    status = scheduler.get_status()
    assert (status["last_points_warm_read"], status["last_points_warm_failed"], status["last_points_warm_error"]) == (600, 0, None)
    assert status["last_points_warm_utc"] is not None


async def test_the_loop_reads_the_towns_soon_after_the_start_not_after_a_whole_interval(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = make_service(tmp_path / "loop.db", open_meteo=OpenMeteoCollector(http_client=open_meteo_router().client()))
    scheduler = BackgroundAlertScheduler(service, ws_hub=None)
    sleeps: list[float] = []
    calls: list[bool] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) >= 3:
            scheduler.running = False

    async def cycle(after_restart: bool = False) -> bool:
        calls.append(after_restart)
        return True

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(scheduler, "run_points_warm_cycle", cycle)
    scheduler.running = True
    await scheduler._points_warm_loop()
    assert points_warm.POINTS_WARM_FIRST_PASS_S < 60.0 < points_warm.POINTS_WARM_INTERVAL_S
    assert sleeps[0] == points_warm.POINTS_WARM_FIRST_PASS_S  # the first pass is waited for a few seconds only
    assert sleeps[1] == points_warm.POINTS_WARM_INTERVAL_S
    assert calls[:2] == [True, False]  # the first is the one of the restart, the next ones need a client
