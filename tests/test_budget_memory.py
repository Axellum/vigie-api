"""What each call budget spent survives a restart (ADR 0138, ``app/services/budget_memory.py``): the providers go on counting.

Every provider is simulated here: no request is sent.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.collectors.base import CollectorUnavailableError
from app.collectors.budget import QUOTAS, CallBudget
from app.collectors.vigieau import VigiEauCollector
from app.main import aggregator, app
from app.services import budget_memory
from app.services.aggregator import AggregatorService
from tests.helpers import Provider, SimClock, make_service

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "vigieau" / "zones_v2_lyon_latlon_commune.json"
LIMIT = QUOTAS["vigieau"].limits[0]


class VigiEau(Provider):
    """VigiEau as it counts: 300 requests in 15 minutes, whoever restarts, then 429."""

    def __init__(self, sim_clock: SimClock) -> None:
        super().__init__(answer=self._answer)
        self.clock = sim_clock
        self.times: list[float] = []
        self.refused = 0

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.times = [t for t in self.times if t > self.clock.now - LIMIT.window_s]
        if len(self.times) >= LIMIT.calls:
            self.refused += 1
            return httpx.Response(429)
        self.times.append(self.clock.now)
        return httpx.Response(200, content=FIXTURE.read_bytes())


def _start(path: Path, provider: Provider) -> AggregatorService:
    """A process that starts: nothing in memory, the database of the one before it."""
    return make_service(path, vigieau=VigiEauCollector(http_client=provider.client()))


async def _ask(service: AggregatorService, count: int, first: int = 0) -> int:
    """Ask ``count`` places nobody asked before; how many got an answer."""
    answered = 0
    for step in range(first, first + count):
        try:
            await service.vigieau.fetch_point(44.0 + 0.02 * step, 2.0, with_commune=False)
            answered += 1
        except CollectorUnavailableError:
            pass
    return answered


async def test_a_restart_does_not_spend_the_budget_twice(tmp_path: Path, sim_clock: SimClock) -> None:
    provider = VigiEau(sim_clock)
    before = _start(tmp_path / "a.db", provider)
    assert await _ask(before, 200) == 200
    await before.budget_memory.stop()
    sim_clock.advance(20)

    after = _start(tmp_path / "a.db", provider)
    await after.budget_memory.restore()
    assert await _ask(after, 200, first=200) == 70  # 270 in all, then the budget says no
    assert provider.refused == 0
    assert after.vigieau.circuit_state.value == "CLOSED"

    sim_clock.advance(LIMIT.window_s + 60)  # the window is over for both
    assert await _ask(after, 10, first=400) == 10


async def test_the_counts_are_written_as_they_go_and_only_when_they_change(tmp_path: Path, sim_clock: SimClock) -> None:
    provider = VigiEau(sim_clock)
    before = _start(tmp_path / "b.db", provider)
    writes = []
    write = before.storage.write_provider_budgets
    before.storage.write_provider_budgets = lambda rows: (writes.append(rows), write(rows))[1]  # type: ignore[method-assign,assignment,func-returns-value]
    await before.budget_memory.write()
    assert writes == []
    await _ask(before, 50)
    await before.budget_memory.write()
    await before.budget_memory.write()
    assert len(writes) == 1
    # killed here, without stopping
    after = _start(tmp_path / "b.db", provider)
    await after.budget_memory.restore()
    assert after.vigieau.budget.used_part(sim_clock.now) == pytest.approx(50 / 270)
    # a second restart counts the same, not twice
    await after.budget_memory.stop()
    again = _start(tmp_path / "b.db", provider)
    await again.budget_memory.restore()
    assert again.vigieau.budget.used_part(sim_clock.now) == pytest.approx(50 / 270)
    await again.budget_memory.restore()
    assert again.vigieau.budget.used_part(sim_clock.now) == pytest.approx(50 / 270)


async def test_what_is_spent_is_written_without_waiting_for_the_stop(
    tmp_path: Path, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(budget_memory, "WRITE_S", 0.01)
    service = _start(tmp_path / "h.db", VigiEau(sim_clock))
    service.budget_memory.start()
    try:
        await _ask(service, 3)
        async with asyncio.timeout(10):
            while not service.storage.read_provider_budgets():
                await asyncio.sleep(0.01)
    finally:
        await service.budget_memory.stop()


async def test_the_shared_budget_keeps_its_weights_and_the_age_of_each(tmp_path: Path, sim_clock: SimClock) -> None:
    before = _start(tmp_path / "c.db", VigiEau(sim_clock))
    assert before.flood.budget is before.air_quality.budget
    assert before.flood.budget.try_spend(500.5, sim_clock.now)
    sim_clock.advance(2 * 3600)
    assert before.air_quality.budget.try_spend(400.25, sim_clock.now)
    await before.budget_memory.stop()
    sim_clock.advance(90)
    after = _start(tmp_path / "c.db", VigiEau(sim_clock))
    await after.budget_memory.restore()
    status = after.flood.budget.status(sim_clock.now)
    assert status is not None
    assert {limit.window_s: limit.used for limit in status.limits} == {86_400: 900.75, 3600: 400.25, 60: 0.0}


HUGE = "1" + "0" * 400  # an integer JSON reads and no float holds
UNREADABLE = {
    "not-json": "not json",
    "no-weight": "[[1]]",
    "minute-is-text": '[["a", 1]]',
    "negative-weight": "[[1, -5]]",
    "not-a-number": "[[1, NaN]]",
    "a-number": "3",
    "null": "null",
    "huge-minute": f"[[-{HUGE}, 1]]",
    "huge-weight": f"[[1, {HUGE}]]",
    "nested-too-deep": "[" * 200_000,
}


@pytest.mark.parametrize("row", UNREADABLE.values(), ids=UNREADABLE.keys())
async def test_a_row_that_cannot_be_read_leaves_the_budget_whole(tmp_path: Path, sim_clock: SimClock, row: str) -> None:
    service = _start(tmp_path / "d.db", VigiEau(sim_clock))
    service.storage.write_provider_budgets([("vigieau", row), ("a-group-of-an-older-version", "[]")])
    await service.budget_memory.restore()
    assert service.vigieau.budget.used_part(sim_clock.now) == 0.0
    assert await _ask(service, 1) == 1


async def test_minutes_still_to_come_or_past_the_window_do_not_count(tmp_path: Path, sim_clock: SimClock) -> None:
    service = _start(tmp_path / "e.db", VigiEau(sim_clock))
    minute = int(sim_clock.time() // 60)
    service.storage.write_provider_budgets([("vigieau", json.dumps([[minute - 20, 100], [minute - 5, 27], [minute + 600, 100]]))])
    await service.budget_memory.restore()
    assert service.vigieau.budget.used_part(sim_clock.now) == pytest.approx(0.1)


async def test_a_database_that_fails_never_stops_the_api(tmp_path: Path, sim_clock: SimClock) -> None:
    service = _start(tmp_path / "f.db", VigiEau(sim_clock))

    def broken(*_: object) -> None:
        raise OSError("disk")

    service.storage.read_provider_budgets = broken  # type: ignore[method-assign,assignment]
    service.storage.write_provider_budgets = broken  # type: ignore[method-assign,assignment]
    await service.budget_memory.restore()
    assert await _ask(service, 1) == 1
    await service.budget_memory.stop()


async def test_a_row_holds_the_group_and_the_minutes_only(tmp_path: Path, sim_clock: SimClock) -> None:
    service = _start(tmp_path / "g.db", VigiEau(sim_clock))
    await _ask(service, 3)
    await service.budget_memory.stop()
    minute = int(sim_clock.time() // 60)
    assert service.storage.read_provider_budgets() == [("vigieau", json.dumps([[minute, 3.0]]))]


def test_the_application_puts_the_budgets_back_when_it_starts(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    monkeypatch.setattr(aggregator.vigieau, "budget", CallBudget(QUOTAS["vigieau"]))
    aggregator.storage.write_provider_budgets([("vigieau", json.dumps([[int(sim_clock.time() // 60), 27]]))])
    with TestClient(app):
        assert aggregator.vigieau.budget.used_part(sim_clock.now) == pytest.approx(0.1)
        assert aggregator.vigieau.budget.try_spend(27, sim_clock.now)
    rows = dict(aggregator.storage.read_provider_budgets())
    assert sum(weight for _, weight in json.loads(rows["vigieau"])) == 54
    aggregator.storage.write_provider_budgets([("vigieau", "[]")])
