"""The tide gauges when their service fails: the four networks of other countries (ADR 0072) and REFMAR (SHOM, ADR 0017).

The networks of ``GET /v1/sea-level``, read through their collector and the map (``sea_level.sea_level_map``):

- a network that answered once and then fails (HTTP 503, its answer past its minutes) serves its last measures marked stale, and
  the map still lists them, ``stale`` set for the network and for the whole answer;
- three failures in a row open its circuit: while it is open (60 s) no request is sent and the last measures are still served
  stale; once the service answers again, the next read is fresh and closes the circuit;
- a network that never answered and fails is ``unavailable`` on the map, and another network still answers.

REFMAR, read for the correction of ``GET /v1/tides`` (``tide_correction.resolve``):

- a gauge that fails after a good read gives its last measures again: the correction still applies, from the same measure, while
  that measure is under ``MAX_AGE_MINUTES`` old, and then stops with ``no_recent_measure``;
- three failures open the circuit, for every gauge: a gauge never read is then ``measure_unavailable`` without a request, and
  the first read once the service is back closes it.

Each network is answered from its recorded files (``tests/fixtures/<network>/``), at the time they were recorded.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import httpx
import numpy as np
import pytest

from app.collectors import coops_sea_level, dmi_sea_level, fmi_sea_level, kartverket_sea_level, sea_level_registry
from app.collectors.refmar import TTL_SECONDS as REFMAR_TTL_S
from app.collectors.refmar import RefmarCollector
from app.collectors.sea_level_networks import SeaLevelNetworkCollector
from app.models.schemas import CircuitState
from app.services import sea_level, tides
from app.services import tide_correction as tc
from app.services.fires import parse_bbox
from app.services.tides import mjd_from_unix
from tests import station_samples
from tests.helpers import SimClock

Handler = Callable[[httpx.Request], httpx.Response]
WORLD = parse_bbox("-180,-90,180,90")
PAST_ITS_ANSWER_S = 15 * 60  # longer than the 6 or 10 minutes an answer of any of these networks is fresh
RECORDED = station_samples.hosts({})  # the recorded answers of the networks, by host


def utc(hour: int, minute: int) -> int:
    return int(datetime(2026, 11, 30, hour, minute, tzinfo=timezone.utc).timestamp())


def recorded(request: httpx.Request) -> httpx.Response:
    return RECORDED[request.url.host](request)


class Service:
    """A service: its answers while ``up``, HTTP 503 while it is down; every request is counted."""

    def __init__(self, answer: Handler) -> None:
        self.answer = answer
        self.up = True
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return self.answer(request) if self.up else httpx.Response(503, text="Service Unavailable")


# ------------------------------------------------------------------------------------------- the networks of other countries


@dataclass(frozen=True)
class Case:
    make: Callable[[httpx.AsyncClient], SeaLevelNetworkCollector]
    at_utc: int  # a time at which the recorded answer is the latest one


CASES: dict[str, Case] = {
    "dmi_sea_level": Case(lambda c: dmi_sea_level.DmiSeaLevelCollector(http_client=c), utc(16, 45)),
    "fmi_sea_level": Case(lambda c: fmi_sea_level.FmiSeaLevelCollector(http_client=c), utc(16, 45)),
    "kartverket_sea_level": Case(lambda c: kartverket_sea_level.KartverketSeaLevelCollector(http_client=c), utc(16, 55)),
    "coops_sea_level": Case(lambda c: coops_sea_level.CoopsSeaLevelCollector(http_client=c), utc(16, 52)),
}


def network(source: str, sim_clock: SimClock) -> tuple[Service, SeaLevelNetworkCollector]:
    """The collector of ``source`` on its recorded service, the clock at the time of its recording."""
    case = CASES[source]
    service = Service(recorded)
    collector = case.make(httpx.AsyncClient(transport=httpx.MockTransport(service)))
    assert collector.provider_id == source
    sim_clock.advance(case.at_utc - sim_clock.time())
    return service, collector


def test_every_network_of_tide_gauges_is_here() -> None:
    assert set(CASES) == set(sea_level_registry.FACTORIES)


@pytest.mark.parametrize("source", sorted(CASES))
def test_a_network_that_fails_serves_its_last_measures_marked_stale(source: str, sim_clock: SimClock) -> None:
    service, collector = network(source, sim_clock)
    first = asyncio.run(collector.fetch_latest())
    assert first.readings and not first.stale

    service.up = False
    sim_clock.advance(PAST_ITS_ANSWER_S)
    later = asyncio.run(collector.fetch_latest())
    assert later.stale and later.readings == first.readings
    assert collector.circuit_state == CircuitState.CLOSED and collector.consecutive_failures == 1

    answer = asyncio.run(sea_level.sea_level_map([sea_level.Network(collector.network, collector)], WORLD, sim_clock.time()))
    assert [(n.source, n.status, n.stale) for n in answer.networks] == [(source, "ok", True)]
    assert answer.status == "ok" and answer.stale and answer.count > 0


@pytest.mark.parametrize("source", sorted(CASES))
def test_three_failures_open_the_circuit_nothing_is_asked_while_it_is_open_and_the_next_read_closes_it(
    source: str, sim_clock: SimClock
) -> None:
    service, collector = network(source, sim_clock)
    first = asyncio.run(collector.fetch_latest())

    service.up = False
    sim_clock.advance(PAST_ITS_ANSWER_S)
    for _ in range(collector.failure_threshold):
        assert asyncio.run(collector.fetch_latest()).stale
    assert collector.circuit_state == CircuitState.OPEN

    asked = service.requests
    held = asyncio.run(collector.fetch_latest())
    assert held.stale and held.readings == first.readings
    assert service.requests == asked  # the circuit is open: the service is not asked

    service.up = True
    sim_clock.advance(collector.recovery_timeout_seconds)
    back = asyncio.run(collector.fetch_latest())
    assert not back.stale and back.readings == first.readings
    assert collector.circuit_state == CircuitState.CLOSED and collector.consecutive_failures == 0


@pytest.mark.parametrize("source", sorted(CASES))
def test_a_network_that_never_answered_is_unavailable_and_another_network_still_answers(source: str, sim_clock: SimClock) -> None:
    service, collector = network(source, sim_clock)
    service.up = False
    other_source = next(key for key in sorted(CASES) if key != source and abs(CASES[key].at_utc - CASES[source].at_utc) <= 600)
    other = CASES[other_source].make(httpx.AsyncClient(transport=httpx.MockTransport(recorded)))
    networks = [sea_level.Network(collector.network, collector), sea_level.Network(other.network, other)]

    answer = asyncio.run(sea_level.sea_level_map(networks, WORLD, sim_clock.time()))
    assert {n.source: n.status for n in answer.networks} == {source: "unavailable", other_source: "ok"}
    assert answer.status == "ok" and not answer.stale and answer.count > 0
    assert all(gauge.source == other_source for gauge in answer.gauges)
    assert service.requests > 0 and collector.circuit_state == CircuitState.CLOSED  # one failure: the circuit is not open yet


# ----------------------------------------------------------------------------------------------------------------- REFMAR

REFMAR_NOW = 1793188800  # 2026-10-28 12:00 UTC
BREST = (48.3829, -4.4950)  # next to the gauge of Brest ("3")


def measures(gap_m: float, until: float, minutes: int = 800) -> list[tuple[float, float]]:
    """What the gauge of Brest would have measured if the sea were ``gap_m`` above the model: one value a minute up to ``until``
    (as ``tests/test_tide_correction.py`` makes them)."""
    station = next(s for s in tc.stations() if s.id == "3")
    model = tides.model()
    moments = until - 60.0 * np.arange(minutes)[::-1]
    heights = model.heights(model.nearest_cell(station.lat, station.lon).constants, np.array([mjd_from_unix(m) for m in moments]))
    return [(float(m), float(h) + station.offset_m + gap_m) for m, h in zip(moments, heights, strict=True)]


def refmar_answer(observations: list[tuple[float, float]]) -> dict[str, Any]:
    """REFMAR's JSON of these measures (newest first, as the service sends them)."""
    rows = [
        {"timestamp": datetime.fromtimestamp(moment, tz=timezone.utc).strftime("%Y/%m/%d %H:%M:%S"), "value": value}
        for moment, value in reversed(observations)
    ]
    return {"data": rows}


def refmar(sim_clock: SimClock) -> tuple[Service, RefmarCollector]:
    """REFMAR answering the measures of the last 800 minutes, the newest 5 minutes old, the sea 30 cm above the model."""
    sim_clock.advance(REFMAR_NOW - sim_clock.time())
    answer = refmar_answer(measures(0.30, REFMAR_NOW - 300))
    service = Service(lambda request: httpx.Response(200, json=answer))
    return service, RefmarCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(service)))


def correction(collector: RefmarCollector, at: tuple[float, float], sim_clock: SimClock) -> tc.Correction:
    return asyncio.run(tc.resolve(collector, at[0], at[1], sim_clock.time()))


def test_refmar_a_gauge_that_fails_gives_its_last_measures_and_the_correction_holds_while_they_are_under_an_hour_old(
    sim_clock: SimClock,
) -> None:
    service, collector = refmar(sim_clock)
    first = correction(collector, BREST, sim_clock)
    assert first.anomaly is not None and first.reason is None
    assert first.anomaly.anomaly_m == pytest.approx(0.30, abs=0.01)

    service.up = False
    sim_clock.advance(REFMAR_TTL_S + 5 * 60)  # 20 minutes: the newest measure is 25 minutes old
    held = correction(collector, BREST, sim_clock)
    assert collector.consecutive_failures == 1  # the service was asked, and failed
    assert held.anomaly is not None and held.reason is None
    assert held.anomaly.measured_mjd == first.anomaly.measured_mjd and held.anomaly.anomaly_m == first.anomaly.anomaly_m

    sim_clock.advance((tc.MAX_AGE_MINUTES - 25 + 1) * 60)  # the newest measure is now older than MAX_AGE_MINUTES
    late = correction(collector, BREST, sim_clock)
    assert late.anomaly is None and late.reason == "no_recent_measure" and late.station is not None and late.station.id == "3"


def test_refmar_three_failures_open_the_circuit_for_every_gauge_and_the_next_read_closes_it(sim_clock: SimClock) -> None:
    service, collector = refmar(sim_clock)
    first = asyncio.run(collector.fetch_recent("3"))
    assert first

    service.up = False
    sim_clock.advance(REFMAR_TTL_S + 60)
    for _ in range(collector.failure_threshold):
        assert asyncio.run(collector.fetch_recent("3")) == first
    assert collector.circuit_state == CircuitState.OPEN

    asked = service.requests
    assert asyncio.run(collector.fetch_recent("3")) == first
    other = next(s for s in tc.stations() if s.id != "3" and tc.nearest_station(s.lat, s.lon) is not None)
    never_read = correction(collector, (other.lat, other.lon), sim_clock)
    assert never_read.anomaly is None and never_read.reason == "measure_unavailable"
    assert service.requests == asked  # the circuit is open: no gauge is asked

    service.up = True
    sim_clock.advance(collector.recovery_timeout_seconds)
    assert asyncio.run(collector.fetch_recent("3")) == first
    assert service.requests == asked + 1 and collector.circuit_state == CircuitState.CLOSED
