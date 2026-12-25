"""The last answer of two sources of the vigie-meteo gateway when the gateway fails after a good read: the days measured by a
Météo-France station (``meteofrance_station_daily``, ``GET /v1/climate/recent``) and the forest fire danger (``meteofrance_forests``,
``GET /v1/forest-fire``).

The other sources the gateway serves have such a test already: AROME-PI, the ensembles and the radar's next half hour keep their
last answer without the steps the clock has passed (``test_meteofrance_shortterm.py``, ``test_meteofrance_ensemble.py``,
``test_radar_half_hour.py``), and the list of the radar images is not served once expired, on purpose (``test_meteofrance_radar.py``).
A gateway that fails before any good read is ``unavailable`` for both (``test_climate_recent.py``, ``test_forest_fire.py``).

Here, after a good read, the gateway answers HTTP 503 once the answer is past its lifetime:

- the answer is the same, ``available``, with the time the gateway read it (``fetched_at_utc``, ``checked_at_utc``): an old copy
  keeps its old time;
- three failures in a row open the circuit; while it is open nothing is asked and the same answer is given; once the gateway is back
  and the 120 s are over, the next read is fresh and closes the circuit.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from app.collectors.base import BaseCollector
from app.collectors.meteofrance_forests import MeteoFranceForestsCollector
from app.collectors.meteofrance_station_daily import MeteoFranceStationDailyCollector
from app.models.schemas import CircuitState
from app.services.climate_recent import query_climate_recent
from app.services.forest_fire import query_forest_fire
from tests.helpers import SimClock
from tests.test_climate_recent import INDEX
from tests.test_climate_recent import payload as station_days
from tests.test_forest_fire import CARCASSONNE, available


class Gateway:
    """The gateway: ``answer`` (JSON) while ``up``, HTTP 503 while it is down; every request is counted."""

    def __init__(self, answer: Callable[[httpx.Request], Any]) -> None:
        self.answer = answer
        self.up = True
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return httpx.Response(200, json=self.answer(request)) if self.up else httpx.Response(503, json={"detail": "x"})

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def said(answer: Any) -> dict[str, Any]:
    """What an answer says, without the mark that it is an old one (the forest fire danger has it)."""
    return {key: value for key, value in answer.model_dump().items() if key not in ("stale", "fetched_age_s")}


@dataclass(frozen=True)
class Case:
    make: Callable[[httpx.AsyncClient], BaseCollector[Any]]
    answer: Callable[[httpx.Request], Any]
    query: Callable[[Any], Awaitable[Any]]
    read_time: str  # the field of the answer that says when the gateway read it


CASES: dict[str, Case] = {
    "meteofrance_station_daily": Case(
        lambda client: MeteoFranceStationDailyCollector("http://gateway.test/", http_client=client),
        lambda request: station_days(request.url.params["station"]),
        lambda collector: query_climate_recent(collector, lat=50.63, lon=3.06, days=2, max_distance_km=50.0, index=INDEX),
        "fetched_at_utc",
    ),
    "meteofrance_forests": Case(
        lambda client: MeteoFranceForestsCollector("http://gateway.test/", http_client=client),
        lambda request: available(request.url.params["department"], 2, 1),
        lambda collector: query_forest_fire(collector, lat=CARCASSONNE[0], lon=CARCASSONNE[1]),
        "checked_at_utc",
    ),
}


def source(name: str) -> tuple[Gateway, BaseCollector[Any], Case]:
    case = CASES[name]
    gateway = Gateway(case.answer)
    collector = case.make(gateway.client())
    assert collector.provider_id == name
    return gateway, collector, case


@pytest.mark.parametrize("name", sorted(CASES))
async def test_after_a_good_read_a_failing_gateway_leaves_the_same_answer_with_the_time_it_was_read(name: str, sim_clock: SimClock) -> None:
    gateway, collector, case = source(name)
    first = await case.query(collector)
    assert first.status == "available" and getattr(first, case.read_time) is not None

    gateway.up = False
    sim_clock.advance(collector.ttl_seconds + 1)
    later = await case.query(collector)
    assert said(later) == said(first)  # the same answer, its time of reading included: nothing in it is newer than it was
    assert collector.consecutive_failures == 1 and collector.circuit_state == CircuitState.CLOSED


@pytest.mark.parametrize("name", sorted(CASES))
async def test_three_failures_open_the_circuit_nothing_is_asked_while_it_is_open_and_the_next_read_closes_it(
    name: str, sim_clock: SimClock
) -> None:
    gateway, collector, case = source(name)
    first = await case.query(collector)

    gateway.up = False
    sim_clock.advance(collector.ttl_seconds + 1)
    for _ in range(collector.failure_threshold):
        assert said(await case.query(collector)) == said(first)
    assert collector.circuit_state == CircuitState.OPEN

    asked = gateway.requests
    assert said(await case.query(collector)) == said(first)
    assert gateway.requests == asked  # the circuit is open: the gateway is not asked

    gateway.up = True
    sim_clock.advance(collector.recovery_timeout_seconds)
    assert await case.query(collector) == first  # the gateway answers the same days, the same levels
    assert gateway.requests == asked + 1 and collector.circuit_state == CircuitState.CLOSED
