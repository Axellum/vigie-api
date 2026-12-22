"""An answer whose lifetime just ended is served at once while the provider is read again (``refresh_behind_s``, ADR 0112).

Only the collectors that say so do it: a warning, a hazard and the weather are still waited for.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from app import freshness, metrics
from app.collectors.atmo_pollen import AtmoPollenCollector
from app.collectors.base import BaseCollector, BudgetExhaustedError, CircuitState, CollectorUnavailableError
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_sim import MeteoFranceSimCollector
from app.collectors.station_networks import StationNetworkCollector
from tests.helpers import SimClock

TTL_S = 600
BEHIND_S = 900.0


class _Slow(BaseCollector[int]):
    """A provider that answers 1, 2, 3... once ``gate`` is open."""

    refresh_behind_s = BEHIND_S

    def __init__(self) -> None:
        super().__init__(provider_id="refresh_behind_test", name="Slow", domain="weather", ttl_seconds=TTL_S, recovery_timeout_seconds=60)
        self.gate = asyncio.Event()
        self.gate.set()
        self.reads = 0
        self.fails = False
        self.refused = False

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> int:
        self.reads += 1
        read = self.reads
        await self.gate.wait()
        if self.refused:
            raise BudgetExhaustedError("budget spent")
        if self.fails:
            raise RuntimeError("provider down")
        return read


async def _settle(collector: BaseCollector[Any]) -> None:
    """Let the reads made behind the callers end."""
    await asyncio.gather(*list(collector._inflight.values()), return_exceptions=True)
    await asyncio.sleep(0)


def _behind() -> float:
    labels = {"provider": "refresh_behind_test", "outcome": "behind"}
    return metrics.REGISTRY.get_sample_value("vigie_api_provider_cache_requests_total", labels) or 0.0


async def test_a_just_expired_answer_is_served_without_waiting(sim_clock: SimClock) -> None:
    collector = _Slow()
    assert (await collector.fetch_ex("k")).value == 1
    sim_clock.advance(TTL_S + 1)
    collector.gate.clear()  # the provider does not answer
    counted = _behind()

    served = await asyncio.wait_for(asyncio.gather(*(collector.fetch_ex("k") for _ in range(5))), timeout=1)

    assert [(f.value, f.stale) for f in served] == [(1, False)] * 5
    await asyncio.sleep(0)
    assert collector.reads == 2, "one request behind the five callers"
    assert _behind() - counted == 5
    collector.gate.set()
    await _settle(collector)
    assert (await collector.fetch_ex("k")).value == 2
    assert collector.reads == 2


async def test_past_the_delay_the_caller_waits_for_the_provider(sim_clock: SimClock) -> None:
    collector = _Slow()
    await collector.fetch("k")
    sim_clock.advance(TTL_S + BEHIND_S + 1)
    assert (await collector.fetch_ex("k")).value == 2


async def test_a_first_read_a_forced_read_and_a_caller_that_refuses_old_values_wait(sim_clock: SimClock) -> None:
    collector = _Slow()
    assert await collector.fetch("k") == 1
    sim_clock.advance(TTL_S + 1)
    assert await collector.fetch("k", force_refresh=True) == 2
    sim_clock.advance(TTL_S + 1)
    assert await collector.fetch("k", allow_stale_on_error=False) == 3


async def test_a_failure_behind_is_said_at_the_next_read_and_opens_the_circuit(sim_clock: SimClock) -> None:
    collector = _Slow()
    await collector.fetch("k")
    sim_clock.advance(TTL_S + 1)
    collector.fails = True
    flags = []
    for _ in range(4):
        flags.append((await collector.fetch_ex("k")).stale)
        await _settle(collector)
    assert flags == [False, True, True, True]
    assert collector.circuit_state is CircuitState.OPEN
    assert collector.reads == 4, "the open circuit stops the reads"

    # It fails for long, and slowly: nobody waits, and the answer says it is stale whatever its age.
    for _ in range(40):
        sim_clock.advance(61)
        collector.gate.clear()
        assert (await asyncio.wait_for(collector.fetch_ex("k"), timeout=1)).stale
        collector.gate.set()
        await _settle(collector)
    assert collector.reads > 20
    collector.fails = False
    sim_clock.advance(61)
    await collector.fetch("k")
    await _settle(collector)
    fetched = await collector.fetch_ex("k")
    assert (fetched.stale, fetched.value) == (False, collector.reads)


async def test_a_read_refused_by_the_budget_is_said_too(sim_clock: SimClock) -> None:
    collector = _Slow()
    await collector.fetch("k")
    sim_clock.advance(TTL_S + 1)
    collector.refused = True
    flags = []
    for _ in range(3):
        flags.append((await collector.fetch_ex("k")).stale)
        await _settle(collector)
    assert flags == [False, True, True]
    assert collector.consecutive_failures == 0  # a refusal of ours is not a failure of the provider


async def test_the_success_of_one_key_does_not_hide_the_failures_of_another(sim_clock: SimClock) -> None:
    """A network of stations: its list fails while its measures are read."""
    collector = _Slow()
    await collector.fetch("list")
    await collector.fetch("measures")
    sim_clock.advance(TTL_S + 1)
    flags = []
    for _ in range(12):  # an hour, a read of both every five minutes
        collector.fails = True
        collector.gate.clear()
        flags.append((await asyncio.wait_for(collector.fetch_ex("list"), timeout=1)).stale)
        collector.gate.set()
        await _settle(collector)
        collector.fails = False
        assert not (await collector.fetch_ex("measures", ttl_seconds=60)).stale
        await _settle(collector)
        sim_clock.advance(300)
    assert flags == [False, *[True] * 11]


async def test_an_old_failure_does_not_serve_an_old_answer(sim_clock: SimClock) -> None:
    collector = _Slow()
    await collector.fetch("k")
    sim_clock.advance(TTL_S + 1)
    collector.fails = True
    await collector.fetch("k")
    await _settle(collector)
    collector.fails = False
    sim_clock.advance(6 * 3600)  # nobody asked for hours: the next caller waits for a fresh answer
    fetched = await collector.fetch_ex("k")
    assert (fetched.value, fetched.stale) == (3, False)


async def test_a_ready_answer_is_not_kept_on_an_expired_entry(sim_clock: SimClock) -> None:
    collector = _Slow()
    await collector.fetch("k")
    sim_clock.advance(TTL_S + 1)
    with freshness.watching() as witness:
        await collector.fetch("k")
    assert witness.why_not() == "expired: refresh_behind_test"
    await _settle(collector)


async def test_the_other_collectors_still_wait(sim_clock: SimClock) -> None:
    class _Warning(_Slow):
        refresh_behind_s = BaseCollector.refresh_behind_s

    collector = _Warning()
    await collector.fetch("k")
    sim_clock.advance(TTL_S + 1)
    assert await collector.fetch("k") == 2
    collector.fails = True
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch("new")


def _all_collectors(cls: type) -> Iterator[type]:
    for child in cls.__subclasses__():
        yield child
        yield from _all_collectors(child)


def test_only_the_sources_of_the_adr_are_served_while_they_are_read_again() -> None:
    import app.main  # noqa: F401 - every collector is imported

    named = {c for c in _all_collectors(BaseCollector) if c.__module__.startswith("app.") and c.refresh_behind_s > 0}  # type: ignore[attr-defined]
    networks = {StationNetworkCollector, *_all_collectors(StationNetworkCollector)}
    assert {c for c in named if c not in networks} == {AtmoPollenCollector, MeteoFranceObsCollector, MeteoFranceSimCollector}
    # The delays of the table of the ADR: a longer one is an older answer.
    assert (AtmoPollenCollector.refresh_behind_s, MeteoFranceSimCollector.refresh_behind_s) == (3 * 3600, 3 * 3600)
    assert MeteoFranceObsCollector.refresh_behind_s == 360
    assert {c.refresh_behind_s for c in networks if c in named} == {600}
