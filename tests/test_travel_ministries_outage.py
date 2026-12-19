"""The travel advice of the ministries of the United States, Canada, Australia and the Netherlands when their feed fails.

The FCDO keeps its pages on disk and is tested apart (``state: "kept"``, ``tests/test_travel_api.py``). The four others keep their last
feed in memory only; read through ``GET /v1/travel`` (``TravelService.overview``):

- a ministry that answered once and then fails (HTTP 503, its feed past its hour) is ``stale``: its last feed is served, its advices
  still in the countries, and the other ministries are ``ok``;
- three failures in a row open its circuit: while it is open (60 s) nothing is asked and it is still ``stale``; once its feed answers
  again, the next answer is ``ok`` and the circuit closed;
- a ministry that never answered is ``unavailable``, and the others are still read.

Every ministry answers its recorded feed (``tests/fixtures/travel/``); the one of the test answers HTTP 503 while it is down.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from app.collectors import travel as collectors
from app.models.schemas import CircuitState
from app.models.travel import TravelOverview
from app.services.geoindex import default_countries
from app.services.travel import TravelService
from app.services.travel_store import TravelStore
from tests import travel_samples as samples
from tests.helpers import SimClock

Handler = Callable[[httpx.Request], httpx.Response]

MINISTRIES: dict[str, tuple[str, Callable[..., collectors.BaseCollector]]] = {  # id -> host of its feed, collector
    "us": ("cadataapi.state.gov", collectors.USTravelCollector),
    "ca": ("data.international.gc.ca", collectors.CanadaTravelCollector),
    "au": ("www.smartraveller.gov.au", collectors.SmartravellerCollector),
    "nl": ("opendata.nederlandwereldwijd.nl", collectors.NetherlandsTravelCollector),
}


class Feeds:
    """Every ministry's recorded feed; the hosts in ``down`` answer HTTP 503. Every request is counted by host."""

    def __init__(self) -> None:
        self.recorded = samples.hosts()
        self.down: set[str] = set()
        self.asked: Counter[str] = Counter()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.asked[host] += 1
        if host in self.down:
            return httpx.Response(503, text="Service Unavailable")
        return self.recorded[host](request)


def travel(tmp_path: Path, feeds: Feeds) -> TravelService:
    """The four ministries that keep their feed in memory, on the recorded feeds (the FCDO is not read here)."""
    client = httpx.AsyncClient(transport=httpx.MockTransport(feeds))
    sources = {ministry: make(http_client=client) for ministry, (_, make) in MINISTRIES.items()}
    return TravelService(sources, default_countries(), TravelStore(tmp_path / "travel.db"))


def states(overview: TravelOverview) -> dict[str, str | None]:
    return {m.id: m.state for m in overview.ministries if m.id in MINISTRIES}


def advices(overview: TravelOverview) -> dict[str, int | None]:
    return {m.id: m.advices for m in overview.ministries if m.id in MINISTRIES}


def listed_of(overview: TravelOverview, ministry: str) -> int:
    """How many advices of ``ministry`` the countries of the answer hold."""
    return sum(1 for country in overview.countries for advice in country.advices if advice.ministry == ministry)


def test_every_ministry_that_keeps_its_feed_in_memory_is_here() -> None:
    assert {f"travel_{m}" for m in MINISTRIES} == {"travel_us", "travel_ca", "travel_au", "travel_nl"}
    assert all(make(http_client=httpx.AsyncClient()).provider_id == f"travel_{m}" for m, (_, make) in MINISTRIES.items())


@pytest.mark.parametrize("ministry", sorted(MINISTRIES))
def test_a_ministry_that_fails_is_stale_and_its_last_feed_is_still_served(ministry: str, tmp_path: Path, sim_clock: SimClock) -> None:
    feeds = Feeds()
    service = travel(tmp_path, feeds)
    first = asyncio.run(service.overview())
    assert states(first) == dict.fromkeys(MINISTRIES, "ok")
    assert advices(first)[ministry] and listed_of(first, ministry) > 0

    feeds.down.add(MINISTRIES[ministry][0])
    sim_clock.advance(collectors.TTL_S + 1)
    later = asyncio.run(service.overview())
    assert states(later) == {**dict.fromkeys(MINISTRIES, "ok"), ministry: "stale"}
    assert advices(later) == advices(first) and listed_of(later, ministry) == listed_of(first, ministry)
    assert service.sources[ministry].consecutive_failures == 1


@pytest.mark.parametrize("ministry", sorted(MINISTRIES))
def test_three_failures_open_the_circuit_nothing_is_asked_while_it_is_open_and_the_next_read_is_ok(
    ministry: str, tmp_path: Path, sim_clock: SimClock
) -> None:
    feeds = Feeds()
    service = travel(tmp_path, feeds)
    asyncio.run(service.overview())
    collector = service.sources[ministry]
    host = MINISTRIES[ministry][0]

    feeds.down.add(host)
    sim_clock.advance(collectors.TTL_S + 1)
    for _ in range(collector.failure_threshold):
        assert states(asyncio.run(service.overview()))[ministry] == "stale"
    assert collector.circuit_state == CircuitState.OPEN

    asked = feeds.asked[host]
    assert states(asyncio.run(service.overview()))[ministry] == "stale"
    assert feeds.asked[host] == asked  # the circuit is open: the ministry is not asked

    feeds.down.clear()
    sim_clock.advance(collector.recovery_timeout_seconds)
    assert states(asyncio.run(service.overview()))[ministry] == "ok"
    assert feeds.asked[host] > asked and collector.circuit_state == CircuitState.CLOSED


@pytest.mark.parametrize("ministry", sorted(MINISTRIES))
def test_a_ministry_that_never_answered_is_unavailable_and_the_others_are_still_read(ministry: str, tmp_path: Path) -> None:
    feeds = Feeds()
    feeds.down.add(MINISTRIES[ministry][0])
    overview = asyncio.run(travel(tmp_path, feeds).overview())
    assert states(overview) == {**dict.fromkeys(MINISTRIES, "ok"), ministry: "unavailable"}
    assert listed_of(overview, ministry) == 0
    assert all(listed_of(overview, other) > 0 for other in MINISTRIES if other != ministry)
