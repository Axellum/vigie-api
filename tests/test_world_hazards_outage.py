"""Three sources of the hazards of the world when their service fails: the river discharge of GloFAS (``open_meteo_flood``), the
volcanoes under an elevated alert of the USGS (``usgs_volcano_gvp``) and the planetary Kp index of NOAA SWPC (``noaa_swpc``).

For each, after one good read the service fails (HTTP 503) once the answer is past its lifetime:

- the collector serves its last answer marked stale; three failures in a row open its circuit, nothing is asked while it is open
  (60 s), and the first read once the service is back is fresh and closes it;
- and what the API makes of it: the river discharge of ``GET /v1/point`` is served with ``stale`` set; the volcanoes are still
  listed among the hazards, but the source no longer counts as answering: it is listed as stale, with the age of its answer; and the
  Kp is still given, marked ``stale`` with the age of the answer (until then, both read as fresh: fixed with these tests);
- a source that never answered gives nothing: no river discharge, the volcanoes left out and the source not counted, every value of
  the space weather unknown.

The other providers of the service answer HTTP 503 (``make_service``).
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.flood_air import OpenMeteoFloodCollector, USGSVolcanoCollector
from app.collectors.space_weather import NOAASWPCCollector
from app.models.schemas import CircuitState, SpaceWeatherStatus
from app.services.aggregator import AggregatorService
from tests.helpers import SimClock, make_service

PARIS = (48.8566, 2.3522)
SYDNEY = (-33.87, 151.21)  # another cell of the flood grid
FLOOD_ANSWER = {"daily": {"river_discharge": [42.0], "river_discharge_mean": [40.0], "river_discharge_max": [46.0]}}
VOLCANOES = [  # the shape of the USGS feed (vName, lat, long, colorCode, sentUtc)
    {"vName": "Great Sitkin", "vnum": "311120", "lat": 52.0765, "long": -176.1109, "alertLevel": "WATCH", "colorCode": "ORANGE", "sentUtc": "2026-10-19 20:01:42"}
]
KP = [{"time_tag": "2026-10-20T00:00:00", "Kp": 3.33}, {"time_tag": "2026-10-20T03:00:00", "Kp": 6.33}]


class Service:
    """A provider: ``answer`` (JSON) while ``up``, HTTP 503 while it is down; every request is counted."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.up = True
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        return httpx.Response(200, json=self.answer) if self.up else httpx.Response(503, text="Service Unavailable")

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def open_the_circuit(collector: Any, service: Service, read: Any) -> int:
    """``read`` fails (the service is down, the answer past its lifetime) until the circuit opens, and one more read sends nothing;
    then the service is back. The number of requests sent so far."""
    for _ in range(collector.failure_threshold):
        read()
    assert collector.circuit_state == CircuitState.OPEN
    asked = service.requests
    read()
    assert service.requests == asked  # the circuit is open: the provider is not asked
    service.up = True
    return asked


# --------------------------------------------------------------------------------------------------- GloFAS river discharge


def test_the_river_discharge_of_a_point_is_served_stale_when_glofas_fails(tmp_path: Path, sim_clock: SimClock) -> None:
    glofas = Service(FLOOD_ANSWER)
    flood = OpenMeteoFloodCollector(http_client=glofas.client())
    api = make_service(tmp_path / "flood.db", flood=flood)

    first = asyncio.run(api.get_flood_risk_safe(*PARIS))
    assert first is not None and first.river_discharge_m3s == 42.0 and first.stale is False

    glofas.up = False
    sim_clock.advance(flood.ttl_seconds + 1)
    later = asyncio.run(api.get_flood_risk_safe(*PARIS))
    assert later is not None and later.river_discharge_m3s == 42.0 and later.stale is True
    assert flood.consecutive_failures == 1


def test_three_failures_of_glofas_open_its_circuit_for_every_cell_and_a_cell_never_read_has_no_discharge(
    tmp_path: Path, sim_clock: SimClock
) -> None:
    glofas = Service(FLOOD_ANSWER)
    flood = OpenMeteoFloodCollector(http_client=glofas.client())
    api = make_service(tmp_path / "flood.db", flood=flood)
    asyncio.run(api.get_flood_risk_safe(*PARIS))

    glofas.up = False
    sim_clock.advance(flood.ttl_seconds + 1)
    for _ in range(flood.failure_threshold):
        assert asyncio.run(api.get_flood_risk_safe(*PARIS)).stale is True  # type: ignore[union-attr]
    assert flood.circuit_state == CircuitState.OPEN
    asked = glofas.requests
    assert asyncio.run(api.get_flood_risk_safe(*PARIS)).stale is True  # type: ignore[union-attr]
    assert asyncio.run(api.get_flood_risk_safe(*SYDNEY)) is None  # never read: nothing, rather than a value of another cell
    assert glofas.requests == asked  # the circuit is open, for every cell: GloFAS is not asked

    glofas.up = True
    sim_clock.advance(flood.recovery_timeout_seconds)
    back = asyncio.run(api.get_flood_risk_safe(*PARIS))
    assert back is not None and back.stale is False and glofas.requests == asked + 1
    assert flood.circuit_state == CircuitState.CLOSED


# ---------------------------------------------------------------------------------------------------------- USGS volcanoes


def volcanoes_of(api: AggregatorService) -> tuple[list[str], int, int]:
    hazards, sources_ok, sources_total = asyncio.run(api.collect_hazards_with_status())
    return [h.title for h in hazards if "Great Sitkin" in h.title], sources_ok, sources_total


def test_the_volcanoes_stay_listed_when_the_usgs_fails_and_the_source_is_said_stale_not_answering(tmp_path: Path, sim_clock: SimClock) -> None:
    usgs = Service(VOLCANOES)
    volcano = USGSVolcanoCollector(http_client=usgs.client())
    api = make_service(tmp_path / "volcano.db", volcano=volcano)

    listed, sources_ok, sources_total = volcanoes_of(api)
    assert len(listed) == 1 and sources_ok == 1 and sources_total == len(api.hazard_collectors())  # the others answer HTTP 503

    usgs.up = False
    sim_clock.advance(volcano.ttl_seconds + 1)
    assert asyncio.run(volcano.fetch_ex()).stale is True  # the collector knows its answer is old
    again, sources_ok_later, _ = volcanoes_of(api)
    assert again == listed and sources_ok_later == 0  # the volcano is still listed, but the source no longer counts as answering
    reading = asyncio.run(api.collect_hazards_reading())
    assert [(s.provider, s.fetched_age_s) for s in reading.stale] == [("usgs_volcano_gvp", volcano.ttl_seconds + 1)]
    assert volcano.consecutive_failures == 3  # the three reads past the 10 minutes asked the USGS


def test_three_failures_of_the_usgs_open_its_circuit_and_the_next_read_closes_it(sim_clock: SimClock) -> None:
    usgs = Service(VOLCANOES)
    volcano = USGSVolcanoCollector(http_client=usgs.client())
    first = asyncio.run(volcano.fetch())

    usgs.up = False
    sim_clock.advance(volcano.ttl_seconds + 1)
    asked = open_the_circuit(volcano, usgs, lambda: asyncio.run(volcano.fetch_ex()))
    sim_clock.advance(volcano.recovery_timeout_seconds)
    back = asyncio.run(volcano.fetch_ex())
    assert not back.stale and back.value == first and usgs.requests == asked + 1
    assert volcano.circuit_state == CircuitState.CLOSED


def test_a_usgs_that_never_answered_leaves_the_volcanoes_out_and_is_not_counted(tmp_path: Path) -> None:
    usgs = Service(VOLCANOES)
    usgs.up = False
    api = make_service(tmp_path / "volcano.db", volcano=USGSVolcanoCollector(http_client=usgs.client()))
    listed, sources_ok, _ = volcanoes_of(api)
    assert listed == [] and sources_ok == 0 and usgs.requests == 1


# ------------------------------------------------------------------------------------------------------------ NOAA SWPC Kp


def test_the_kp_of_a_point_is_still_given_when_swpc_fails_and_said_stale_with_its_age(tmp_path: Path, sim_clock: SimClock) -> None:
    swpc = Service(KP)
    collector = NOAASWPCCollector(http_client=swpc.client())
    api = make_service(tmp_path / "swpc.db", swpc=collector)

    first = asyncio.run(api.get_space_weather_safe())
    assert first.solar_kp == 6.3 and first.solar_storm_level == "G2"
    assert "stale" not in first.model_dump()  # a fresh answer reads as it always did

    swpc.up = False
    sim_clock.advance(collector.ttl_seconds + 1)
    assert asyncio.run(collector.fetch_ex()).stale is True  # the collector knows its answer is old
    later = asyncio.run(api.get_space_weather_safe())
    assert (later.solar_kp, later.solar_storm_level, later.attribution) == (first.solar_kp, first.solar_storm_level, first.attribution)
    assert later.model_dump()["stale"] is True and later.model_dump()["fetched_age_s"] == collector.ttl_seconds + 1  # and so does the answer


def test_three_failures_of_swpc_open_its_circuit_and_the_next_read_closes_it(sim_clock: SimClock) -> None:
    swpc = Service(KP)
    collector = NOAASWPCCollector(http_client=swpc.client())
    first = asyncio.run(collector.fetch())

    swpc.up = False
    sim_clock.advance(collector.ttl_seconds + 1)
    asked = open_the_circuit(collector, swpc, lambda: asyncio.run(collector.fetch_ex()))
    sim_clock.advance(collector.recovery_timeout_seconds)
    back = asyncio.run(collector.fetch_ex())
    assert not back.stale and back.value == first and swpc.requests == asked + 1
    assert collector.circuit_state == CircuitState.CLOSED


def test_a_swpc_that_never_answered_leaves_every_value_of_the_space_weather_unknown(tmp_path: Path) -> None:
    swpc = Service(KP)
    swpc.up = False
    api = make_service(tmp_path / "swpc.db", swpc=NOAASWPCCollector(http_client=swpc.client()))
    status = asyncio.run(api.get_space_weather_safe())
    assert status == SpaceWeatherStatus() and swpc.requests == 1


@pytest.mark.parametrize("collector", [OpenMeteoFloodCollector, USGSVolcanoCollector, NOAASWPCCollector])
def test_each_source_here_opens_its_circuit_after_three_failures(collector: type) -> None:
    """The failures counted above are those of the collector's own setting, not of a breaker turned off (as FIRMS's)."""
    assert collector(http_client=Service([]).client()).failure_threshold == 3
