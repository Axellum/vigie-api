"""The scheduler keeps ``GET /v1/activities/overview`` ready alongside ``GET /v1/surf/overview``.

When surf data is fresh in cache, ``run_warm_cycle()`` prewarms the default ``activities_overview`` memo (and refreshes
expired per-spot coastal warning caches) with ``demand=False``, without adding any Open-Meteo call or extending client demand.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.collectors.surf import SurfForecastCollector
from app.main import aggregator, app
from app.services import activities, activities_overview, surf
from app.services.scheduler import BackgroundAlertScheduler
from tests.helpers import Provider, SimClock
from tests.test_activities import FakeVigilances, response
from tests.test_surf_warm import CYCLE_S, SPOT_FILE, SPOTS, answer


@pytest.fixture()
def isolated(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use the 3-spot test fixture and clear surf/activities module-level memos."""
    monkeypatch.setattr(surf, "spot_file", lambda: SPOT_FILE)
    monkeypatch.setattr(surf, "_overview_memo", None)
    monkeypatch.setattr(activities_overview, "_memo", None)
    monkeypatch.setattr(activities_overview, "_warnings_memo", {})


def make(
    provider: Provider, vigilances: Any = None
) -> tuple[SurfForecastCollector, BackgroundAlertScheduler]:
    collector = SurfForecastCollector(http_client=provider.client())
    agg = SimpleNamespace(surf=collector, vigilances=vigilances)
    scheduler = BackgroundAlertScheduler(aggregator=agg, ws_hub=None, interval_seconds=CYCLE_S)  # type: ignore[arg-type]
    return collector, scheduler


@pytest.mark.asyncio
async def test_warm_cycle_warms_activities_overview_and_http_route_hits_cache(
    sim_clock: SimClock, isolated: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a surf overview demand, ``run_warm_cycle()`` warms ``activities_overview._memo`` so HTTP and direct reads hit cache."""
    provider = Provider(answer=answer, latency_ticks=0)
    collector = SurfForecastCollector(http_client=provider.client())
    vigilances = FakeVigilances(response([], ["ok"]))
    monkeypatch.setattr(aggregator, "surf", collector)
    monkeypatch.setattr(aggregator, "vigilances", vigilances)
    scheduler = BackgroundAlertScheduler(aggregator=aggregator, ws_hub=None, interval_seconds=CYCLE_S)

    # First, a client asks for /v1/surf/overview (populates fresh swell/wind caches and records client demand).
    await surf.overview(collector, sim_clock.time())
    assert activities_overview._memo is None
    requests_after_surf = provider.count
    assert requests_after_surf == 2

    # Scheduler warm cycle prewarms activities_overview._memo without any Open-Meteo call.
    await scheduler.run_warm_cycle()
    assert provider.count == requests_after_surf
    assert len(vigilances.calls) == len(SPOTS)
    assert activities_overview._memo is not None
    warmed_memo = activities_overview._memo

    # Direct service call hits the exact warmed object with 0 Open-Meteo and 0 vigilance calls.
    direct = await activities_overview.overview(collector, vigilances, sim_clock.time())
    assert direct is warmed_memo[7]
    assert provider.count == requests_after_surf
    assert len(vigilances.calls) == len(SPOTS)

    # HTTP GET /v1/activities/overview hits the warmed cache with 0 extra provider/vigilance calls.
    client = TestClient(app)
    reply = client.get("/v1/activities/overview")
    assert reply.status_code == 200
    body = reply.json()
    assert body["count"] == len(SPOTS)
    assert [s["id"] for s in body["spots"]] == list(SPOTS)
    assert provider.count == requests_after_surf
    assert len(vigilances.calls) == len(SPOTS)


@pytest.mark.asyncio
async def test_warm_cycle_rewarms_after_five_minute_bucket_rollover(
    sim_clock: SimClock, isolated: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Crossing a 5-minute ``WARNINGS_TTL_S`` bucket rollover causes ``run_warm_cycle()`` to refresh warnings and rebuild ``_memo``."""
    provider = Provider(answer=answer, latency_ticks=0)
    collector = SurfForecastCollector(http_client=provider.client())
    vigilances = FakeVigilances(response([], ["ok"]))
    monkeypatch.setattr(aggregator, "surf", collector)
    monkeypatch.setattr(aggregator, "vigilances", vigilances)
    scheduler = BackgroundAlertScheduler(aggregator=aggregator, ws_hub=None, interval_seconds=CYCLE_S)

    # Align on the start of a 5-minute bucket so _warnings_memo and bucket expire together cleanly.
    sim_clock.advance(activities_overview.WARNINGS_TTL_S - (sim_clock.time() % activities_overview.WARNINGS_TTL_S))
    first = await activities_overview.overview(collector, vigilances, sim_clock.time())
    assert provider.count == 2
    assert len(vigilances.calls) == len(SPOTS)
    first_memo = activities_overview._memo
    assert first_memo is not None
    first_bucket = first_memo[3]
    first_warnings_ts = {spot_id: kept[0] for spot_id, kept in activities_overview._warnings_memo.items()}

    # Within the same 5-minute bucket, warm_overview is a no-op.
    sim_clock.advance(60.0)
    assert await activities_overview.warm_overview(collector, vigilances, sim_clock.time()) is False
    assert activities_overview._memo is first_memo
    assert len(vigilances.calls) == len(SPOTS)

    # Advance across the 5-minute boundary (WARNINGS_TTL_S): both _warnings_memo and _memo are expired.
    sim_clock.advance(activities_overview.WARNINGS_TTL_S - 60.0 + 1.0)
    assert await scheduler.run_warm_cycle() is False  # upstream swell/wind are still fresh (3h TTL)
    assert provider.count == 2  # 0 extra Open-Meteo calls
    assert len(vigilances.calls) == 2 * len(SPOTS)  # coastal warnings refreshed once per spot
    second_memo = activities_overview._memo
    assert second_memo is not None and second_memo is not first_memo
    assert second_memo[3] == first_bucket + 1
    assert second_memo[7] is not first
    for spot_id in SPOTS:
        assert activities_overview._warnings_memo[spot_id][0] > first_warnings_ts[spot_id]

    # Next HTTP visitor receives the rewarmed overview with 0 extra Open-Meteo or vigilance calls.
    client = TestClient(app)
    reply = client.get("/v1/activities/overview")
    assert reply.status_code == 200
    assert reply.json()["generated_utc"] == int(sim_clock.time())
    assert provider.count == 2
    assert len(vigilances.calls) == 2 * len(SPOTS)


@pytest.mark.asyncio
async def test_no_demand_sobriety_makes_zero_provider_and_vigilance_calls(
    sim_clock: SimClock, isolated: None
) -> None:
    """When nobody asked for surf or activities overview, ``run_warm_cycle()`` triggers 0 Open-Meteo and 0 vigilance calls."""
    provider = Provider(answer=answer, latency_ticks=0)
    vigilances = FakeVigilances(response([], ["ok"]))
    collector, scheduler = make(provider, vigilances)

    for _ in range(10):
        assert await scheduler.run_warm_cycle() is False
        sim_clock.advance(CYCLE_S)

    assert provider.count == 0
    assert vigilances.calls == []
    assert activities_overview._memo is None
    assert scheduler.get_status()["last_warm_error"] is None


@pytest.mark.asyncio
async def test_warm_overview_does_not_extend_client_demand(sim_clock: SimClock, isolated: None) -> None:
    """``activities_overview.warm_overview`` passes ``demand=False`` so warming still stops 24 h after the last client."""
    provider = Provider(answer=answer, latency_ticks=0)
    vigilances = FakeVigilances(response([], ["ok"]))
    collector, scheduler = make(provider, vigilances)

    await activities_overview.overview(collector, vigilances, sim_clock.time())
    asked_at = collector._asked_all_at
    assert asked_at is not None

    sim_clock.advance(activities_overview.WARNINGS_TTL_S + 1.0)
    await scheduler.run_warm_cycle()
    assert collector._asked_all_at == asked_at  # demand=False did not refresh _asked_all_at

    # Advance past WARM_DEMAND_SECONDS + SWELL_TTL_SECONDS: cache expires and is not re-warmed.
    sim_clock.advance(SurfForecastCollector.WARM_DEMAND_SECONDS + SurfForecastCollector.SWELL_TTL_SECONDS)
    before_http = provider.count
    before_vig = len(vigilances.calls)
    assert await scheduler.run_warm_cycle() is False
    assert provider.count == before_http
    assert len(vigilances.calls) == before_vig


@pytest.mark.asyncio
async def test_resilience_when_activities_warm_fails_preserves_surf_refresh_and_loop(
    sim_clock: SimClock, isolated: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An exception in ``activities_overview.warm_overview`` is recorded in ``last_warm_error`` without losing surf's refresh."""
    provider = Provider(answer=answer, latency_ticks=0)
    vigilances = FakeVigilances(response([], ["ok"]))
    collector, scheduler = make(provider, vigilances)

    await surf.overview(collector, sim_clock.time())
    sim_clock.advance(SurfForecastCollector.SWELL_TTL_SECONDS - 100)

    async def boom(*_: Any, **__: Any) -> bool:
        raise RuntimeError("activities boom")

    monkeypatch.setattr(activities_overview, "warm_overview", boom)
    refreshed = await scheduler.run_warm_cycle()
    assert refreshed is True  # surf_service.warm_overview still succeeded and is not discarded
    status = scheduler.get_status()
    assert status["last_warm_run_utc"] == int(sim_clock.time())
    assert status["last_warm_refreshed_utc"] == int(sim_clock.time())
    assert status["last_warm_error"] is not None and "RuntimeError: activities boom" in status["last_warm_error"]


@pytest.mark.asyncio
async def test_resilience_when_surf_warm_fails_still_warms_activities_and_keeps_loop_alive(
    sim_clock: SimClock, isolated: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An exception in ``surf.warm_overview`` is isolated so ``activities_overview.warm_overview`` still runs and ``_warm_loop`` survives."""
    provider = Provider(answer=answer, latency_ticks=0)
    vigilances = FakeVigilances(response([], ["ok"]))
    collector, scheduler = make(provider, vigilances)
    # Populate fresh surf caches first.
    await surf.overview(collector, sim_clock.time())

    async def surf_boom(*_: Any, **__: Any) -> bool:
        raise RuntimeError("surf boom")

    monkeypatch.setattr(surf, "warm_overview", surf_boom)
    refreshed = await scheduler.run_warm_cycle()
    assert refreshed is False
    assert activities_overview._memo is not None
    status = scheduler.get_status()
    assert status["last_warm_run_utc"] == int(sim_clock.time())
    assert status["last_warm_error"] is not None and "RuntimeError: surf boom" in status["last_warm_error"]

    # Verify _warm_loop stays alive across cycle errors.
    scheduler.running = True
    sleep_calls = 0

    async def fake_sleep(_: float) -> None:
        nonlocal sleep_calls
        sleep_calls += 1
        if sleep_calls >= 2:
            scheduler.running = False

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    await scheduler._warm_loop()
    assert sleep_calls == 2


@pytest.mark.asyncio
async def test_stub_aggregator_without_vigilances_attribute_works_safely(
    sim_clock: SimClock, isolated: None
) -> None:
    """Minimal aggregator stubs without ``.vigilances`` must not fail ``run_warm_cycle()``."""
    provider = Provider(answer=answer, latency_ticks=0)
    collector = SurfForecastCollector(http_client=provider.client())
    scheduler = BackgroundAlertScheduler(aggregator=SimpleNamespace(surf=collector), ws_hub=None, interval_seconds=CYCLE_S)  # type: ignore[arg-type]

    await surf.overview(collector, sim_clock.time())
    assert await scheduler.run_warm_cycle() is False
    assert activities_overview._memo is None
    assert scheduler.get_status()["last_warm_error"] is None
    assert await activities_overview.warm_overview(collector, None, sim_clock.time()) is False


def test_warm_delay_aligns_to_five_minute_bucket_rollovers(sim_clock: SimClock) -> None:
    """``warm_delay()`` shortens to wake ~1 s after every 5-minute ``WARNINGS_TTL_S`` boundary as well as every hour."""
    _, scheduler = make(Provider(answer=answer, latency_ticks=0))
    # 100 s into a 5-minute bucket -> capped at interval_seconds (90 s)
    sim_clock.advance(300.0 - (sim_clock.time() % 300.0) + 100.0)
    assert scheduler.warm_delay() == CYCLE_S
    # 30 s before the next 5-minute bucket -> 31 s (1 s after rollover)
    sim_clock.advance(300.0 - 100.0 - 30.0)
    assert scheduler.warm_delay() == pytest.approx(31.0)
    # 0.5 s before the next 5-minute bucket -> ~1.5 s
    sim_clock.advance(29.5)
    assert 1.0 <= scheduler.warm_delay() <= 2.5


@pytest.mark.asyncio
async def test_warm_overview_uses_exact_default_profile(
    sim_clock: SimClock, isolated: None
) -> None:
    """``warm_overview`` builds the exact default profile ``(DEFAULT_WIND_MIN_KN, DEFAULT_WIND_MAX_KN, None)``."""
    provider = Provider(answer=answer, latency_ticks=0)
    vigilances = FakeVigilances(response([], ["ok"]))
    collector, _ = make(provider, vigilances)

    await surf.overview(collector, sim_clock.time())
    assert await activities_overview.warm_overview(collector, vigilances, sim_clock.time()) is True
    memo = activities_overview._memo
    assert memo is not None
    assert (memo[4], memo[5], memo[6]) == (activities.DEFAULT_WIND_MIN_KN, activities.DEFAULT_WIND_MAX_KN, None)
