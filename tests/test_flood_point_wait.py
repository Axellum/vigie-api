"""``GET /v1/point`` does not wait for the river discharge for more than a moment.

``flood_risk`` is one block among many and never enters ``local_alert_level``, but ``build_point_response`` used to wait for
it as long as the Open-Meteo flood API took (6 s) whenever the circuit of that source let a request through (every minute while
the circuit was open: one probe in the half-open state). Now the answer goes out without it, ``flood_risk: null``, and the read
goes on in its own task: the next answer for the same cell has the value from the cache.

Nothing touches the network: the flood API is an ``httpx.MockTransport`` that answers once the test opens a gate.
"""

from __future__ import annotations

import asyncio
import gc
import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from app.collectors.base import CollectorUnavailableError
from app.collectors.flood_air import OpenMeteoFloodCollector
from app.models.schemas import CircuitState
from app.services import aggregator as aggregator_module
from tests.helpers import SimClock, make_service

PARIS = (48.8566, 2.3522)
NEXT_DOOR = (48.8620, 2.3700)  # about 1.3 km away: both snap to (48.9, 2.4), the same 0.1 degree cell of the flood grid
FLOOD_ANSWER = {"daily": {"river_discharge": [42.0], "river_discharge_mean": [40.0], "river_discharge_max": [46.0]}}
SOME_SECONDS = 3.0  # far more than the wait of the point, far less than a hang


class GatedFlood:
    """The flood API: it receives the request and answers only when the test opens the gate (HTTP ``status``)."""

    def __init__(self, status: int = 200) -> None:
        self.status = status
        self.gate = asyncio.Event()
        self.requests: list[httpx.Request] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        await self.gate.wait()
        return httpx.Response(self.status, json=FLOOD_ANSWER)

    def collector(self) -> OpenMeteoFloodCollector:
        return OpenMeteoFloodCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self)))


async def point_of(service: Any, place: tuple[float, float]) -> Any:
    """The `/v1/point` answer of the service, with a guard: a point that waits for the flood API fails the test, it does not hang it."""
    return await asyncio.wait_for(service.build_point_response(*place), timeout=SOME_SECONDS)


async def read_finished(collector: OpenMeteoFloodCollector) -> None:
    """Let the upstream task of the collector run to its end (a bounded number of turns of the loop)."""
    for _ in range(200):
        if not collector._inflight:
            return
        await asyncio.sleep(0)
    raise AssertionError("the upstream request of the flood collector is still running")


@pytest.fixture()
def short_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wait of the point for the river discharge, shortened so that the tests do not wait for it."""
    monkeypatch.setattr(aggregator_module, "FLOOD_POINT_WAIT_S", 0.05)


def test_the_wait_is_well_under_the_time_out_of_the_source() -> None:
    assert 0 < aggregator_module.FLOOD_POINT_WAIT_S <= 1.0


async def test_a_point_does_not_wait_for_a_flood_api_that_does_not_answer(tmp_path: Path) -> None:
    flood = GatedFlood()
    service = make_service(tmp_path / "flood.db", flood=flood.collector())
    try:
        started = time.monotonic()
        point = await point_of(service, PARIS)
        elapsed = time.monotonic() - started

        assert point.flood_risk is None  # not known in time: unknown, nothing invented
        assert len(flood.requests) == 1  # the source was asked, the answer is awaited elsewhere
        assert elapsed < SOME_SECONDS
    finally:
        flood.gate.set()
        await read_finished(service.flood)


async def test_the_next_answer_of_the_cell_has_the_value_the_first_read_cached(tmp_path: Path, short_wait: None) -> None:
    flood = GatedFlood()
    service = make_service(tmp_path / "flood.db", flood=flood.collector())

    first = await point_of(service, PARIS)
    assert first.flood_risk is None

    flood.gate.set()  # the flood API answers, after the first answer went out
    await read_finished(service.flood)

    second = await point_of(service, NEXT_DOOR)
    assert second.flood_risk is not None
    assert second.flood_risk.river_discharge_m3s == 42.0
    assert second.flood_risk.stale is False
    assert len(flood.requests) == 1  # no request more: the value came from the cache of the cell


async def test_a_read_that_fails_after_the_wait_leaves_no_error_nobody_retrieved(tmp_path: Path, short_wait: None) -> None:
    flood = GatedFlood(status=500)
    service = make_service(tmp_path / "flood.db", flood=flood.collector())
    loop = asyncio.get_running_loop()
    seen: list[dict[str, Any]] = []
    loop.set_exception_handler(lambda _loop, context: seen.append(context))
    try:
        point = await point_of(service, PARIS)
        assert point.flood_risk is None
        flood.gate.set()
        await read_finished(service.flood)
        assert service.flood.failures_total == 1  # the failure was recorded by the read that went on alone
        del point
        gc.collect()
        await asyncio.sleep(0)
        gc.collect()
        assert seen == []  # no "Task exception was never retrieved", no "Future exception was never retrieved"
    finally:
        loop.set_exception_handler(None)
        flood.gate.set()


async def test_the_probe_of_a_circuit_that_closes_again_does_not_hold_the_point(
    tmp_path: Path, sim_clock: SimClock, short_wait: None
) -> None:
    """The case seen in production: the circuit has been open, a minute passes, the next request is the probe."""
    flood = GatedFlood()
    collector = flood.collector()
    service = make_service(tmp_path / "flood.db", flood=collector)
    collector.circuit_state = CircuitState.OPEN
    collector.opened_at_monotonic = sim_clock.monotonic()
    collector.consecutive_failures = collector.failure_threshold

    during = await point_of(service, PARIS)  # inside the minute: no request, nothing to wait for
    assert during.flood_risk is None and flood.requests == []

    sim_clock.advance(collector.recovery_timeout_seconds + 1)
    probe = await point_of(service, PARIS)
    assert probe.flood_risk is None and len(flood.requests) == 1  # the probe is in flight, the answer did not wait for it
    assert collector.circuit_state == CircuitState.HALF_OPEN

    flood.gate.set()
    await read_finished(collector)
    assert collector.circuit_state == CircuitState.CLOSED  # the read that went on alone closed the circuit
    assert (await point_of(service, PARIS)).flood_risk is not None


def test_the_route_answers_without_the_river_discharge_when_the_read_hangs(
    world: Any, monkeypatch: pytest.MonkeyPatch, short_wait: None
) -> None:
    async def hang(lat: float, lon: float) -> None:
        await asyncio.sleep(2 * SOME_SECONDS)  # a source that does not answer; bounded, so that a point that waits fails the test

    monkeypatch.setattr(world.aggregator.flood, "fetch_flood_risk", hang)

    started = time.monotonic()
    response = world.client.get("/v1/point?lat=47.75&lon=-3.36")
    elapsed = time.monotonic() - started

    assert response.status_code == 200
    assert response.json()["flood_risk"] is None
    assert response.json()["air_quality"] is not None  # the other blocks did not wait for it, nor lose anything
    assert elapsed < SOME_SECONDS


def test_the_route_keeps_the_river_discharge_that_answers_in_time(world: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = world.client.get("/v1/point?lat=47.75&lon=-3.36").json()
    assert payload["flood_risk"]["river_discharge_m3s"] == 42.0  # the sample of the ``world`` fixture, answered at once


async def test_a_flood_api_that_is_down_is_still_unknown_at_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = make_service(tmp_path / "flood.db")
    monkeypatch.setattr(service.flood, "fetch_flood_risk", AsyncMock(side_effect=CollectorUnavailableError("down")))
    assert (await point_of(service, PARIS)).flood_risk is None
