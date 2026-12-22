"""The measured wind of the networks of other countries when their service fails (ADR 0065): DWD, GeoSphere, DMI, FMI, ECCC, KNMI.

What each of these networks serves in an outage, read through its collector and through the map of ``GET /v1/stations/wind``:

- a network that answered once and then fails (HTTP 503, its answer past its 10 minutes) serves its last readings marked stale,
  and the map still shows them, ``stale`` set for the network and for the whole answer;
- three failures in a row open its circuit: while it is open (60 s) no request is sent and the last readings are still served
  stale; once the service answers again, the read made behind the next caller closes the circuit, and the one after is fresh;
- a network that never answered and fails is ``unavailable`` on the map, and another network still answers.

Each network is answered from its recorded files (``tests/fixtures/<network>/``), at the time they were recorded.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import dmi_stations, dwd_stations, eccc_swob, fmi_stations, geosphere_stations, knmi_stations
from app.collectors.meteoswiss_smn import MeteoSwissSmnCollector
from app.collectors.station_networks import LatestStations, StationNetworkCollector
from app.models.schemas import CircuitState
from app.services import station_wind
from app.services.fires import parse_bbox
from tests import station_samples
from tests.helpers import SimClock

Handler = Callable[[httpx.Request], httpx.Response]
FIXTURES = Path(__file__).parent / "fixtures"
WORLD = parse_bbox("-180,-90,180,90")
# Longer than the 10 minutes an answer of any of these networks is fresh, and than the 10 it is then served while it is read again.
PAST_ITS_ANSWER_S = 25 * 60
RECORDED = station_samples.hosts({})  # the recorded answers of the networks, by host

KNMI_API = "api.dataplatform.knmi.nl"
KNMI_FILE = "KMDS__OPER_P___10M_OBS_L2_202611301110.nc"


def utc(hour: int, minute: int) -> int:
    return int(datetime(2026, 11, 30, hour, minute, tzinfo=timezone.utc).timestamp())


def recorded(request: httpx.Request) -> httpx.Response:
    return RECORDED[request.url.host](request)


def knmi(request: httpx.Request) -> httpx.Response:
    """KNMI's Open Data API as recorded: the listing names the recorded file, whose signed address leads to its content."""
    if request.url.host == KNMI_API:
        if request.url.path.endswith("/files"):
            return httpx.Response(200, content=(FIXTURES / "knmi_stations" / "listing.json").read_bytes())
        name = request.url.path.split("/")[-2]
        return httpx.Response(200, json={"contentType": "application/x-netcdf", "temporaryDownloadUrl": f"https://storage.test/{name}"})
    return httpx.Response(200, content=(FIXTURES / "knmi_stations" / KNMI_FILE).read_bytes())


@dataclass(frozen=True)
class Case:
    make: Callable[[httpx.AsyncClient], StationNetworkCollector]
    answer: Handler
    at_utc: int  # a time at which the recorded answer is the latest one


CASES: dict[str, Case] = {
    "dwd_stations": Case(lambda c: dwd_stations.DwdStationsCollector(http_client=c), recorded, utc(9, 35)),
    "geosphere_tawes": Case(lambda c: geosphere_stations.GeoSphereTawesCollector(http_client=c), recorded, utc(9, 40)),
    "dmi_stations": Case(lambda c: dmi_stations.DmiStationsCollector(http_client=c), recorded, utc(10, 1)),
    "fmi_stations": Case(lambda c: fmi_stations.FmiStationsCollector(http_client=c), recorded, utc(9, 40)),
    "eccc_swob": Case(lambda c: eccc_swob.EcccSwobCollector(http_client=c), recorded, utc(10, 5)),
    "knmi_stations": Case(lambda c: knmi_stations.KnmiStationsCollector(api_key="made-up-knmi-key", http_client=c), knmi, utc(11, 15)),
}


class Service:
    """A network's service: its recorded answers while ``up``, HTTP 503 while it is down; every request is counted."""

    def __init__(self, answer: Handler) -> None:
        self.answer = answer
        self.up = True
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return self.answer(request) if self.up else httpx.Response(503, text="Service Unavailable")


def network(source: str, sim_clock: SimClock) -> tuple[Service, StationNetworkCollector]:
    """The collector of ``source`` on its recorded service, the clock at the time of its recording."""
    case = CASES[source]
    service = Service(case.answer)
    collector = case.make(httpx.AsyncClient(transport=httpx.MockTransport(service)))
    assert collector.provider_id == source
    sim_clock.advance(case.at_utc - sim_clock.time())
    return service, collector


def read(collector: StationNetworkCollector) -> LatestStations:
    """What a caller gets, once the request it started behind itself (ADR 0112) is over."""

    async def and_settle() -> LatestStations:
        answer = await collector.fetch_latest()
        await asyncio.gather(*list(collector._inflight.values()), return_exceptions=True)
        await asyncio.sleep(0)
        return answer

    return asyncio.run(and_settle())


def test_every_network_of_another_country_with_a_collector_of_its_own_is_here() -> None:
    """The six networks the audit of 2026-12-19 found without an outage test; MeteoSwiss has one in ``test_station_wind.py``."""
    from app.collectors import station_registry

    assert set(CASES) == set(station_registry.FACTORIES) - {"meteoswiss_smn"}


@pytest.mark.parametrize("source", sorted(CASES))
def test_a_network_that_fails_serves_its_last_readings_marked_stale(source: str, sim_clock: SimClock) -> None:
    service, collector = network(source, sim_clock)
    first = asyncio.run(collector.fetch_latest())
    assert first.readings and not first.stale

    service.up = False
    sim_clock.advance(PAST_ITS_ANSWER_S)
    later = asyncio.run(collector.fetch_latest())
    assert later.stale and later.readings == first.readings
    assert collector.circuit_state == CircuitState.CLOSED and collector.consecutive_failures == 1

    answer = asyncio.run(station_wind.wind_map([station_wind.Network(collector.network, collector)], WORLD, sim_clock.time()))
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
        assert read(collector).stale
    assert collector.circuit_state == CircuitState.OPEN

    asked = service.requests
    held = asyncio.run(collector.fetch_latest())
    assert held.stale and held.readings == first.readings
    assert service.requests == asked  # the circuit is open: the service is not asked

    service.up = True
    sim_clock.advance(collector.recovery_timeout_seconds)
    assert read(collector).stale  # served at once; the service is read again behind it
    back = asyncio.run(collector.fetch_latest())
    assert not back.stale and back.readings == first.readings
    assert collector.circuit_state == CircuitState.CLOSED and collector.consecutive_failures == 0


@pytest.mark.parametrize("source", sorted(CASES))
def test_a_network_that_never_answered_is_unavailable_and_another_network_still_answers(source: str, sim_clock: SimClock) -> None:
    service, collector = network(source, sim_clock)
    service.up = False
    switzerland = MeteoSwissSmnCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(recorded)))
    networks = [station_wind.Network(collector.network, collector), station_wind.Network(switzerland.network, switzerland)]

    answer = asyncio.run(station_wind.wind_map(networks, WORLD, sim_clock.time()))
    assert {n.source: n.status for n in answer.networks} == {source: "unavailable", "meteoswiss_smn": "ok"}
    assert answer.status == "ok" and not answer.stale
    assert all(station.source == "meteoswiss_smn" for station in answer.stations)
    assert service.requests > 0 and collector.circuit_state == CircuitState.CLOSED  # one failure: the circuit is not open yet
