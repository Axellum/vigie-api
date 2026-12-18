"""A cell without a river is an answer of the flood API, not a failure of it.

The Open-Meteo Flood API answers ``200`` with a series of ``null`` for a cell that the GloFAS river network does not cover
(Reykjavik, read on 2026-12-18: ``tests/fixtures/open_meteo_flood/no_river_reykjavik.json``). The collector used to raise
``ValueError`` on it: a ``parse`` error of ``open_meteo_flood`` for every visit of such a cell (150 in 24 hours on the public
instance), three in a row opening the circuit breaker that is shared by every point (the same as the marine collector for an
inland cell, seen on 2026-11-30). The empty answer is now kept for the cell, like a sea that is not there.

Nothing touches the network: the flood API is an ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app import metrics
from app.collectors.base import CollectorUnavailableError
from app.collectors.flood_air import OpenMeteoFloodCollector
from app.models.schemas import CircuitState
from tests.helpers import Provider, make_service

NO_RIVER_ANSWER = json.loads((Path(__file__).parent / "fixtures" / "open_meteo_flood" / "no_river_reykjavik.json").read_text(encoding="utf-8"))
RIVER_ANSWER = {
    "daily": {"river_discharge": [42.0, 41.0], "river_discharge_mean": [40.0, 40.0], "river_discharge_max": [46.0, 47.0]},
}
REYKJAVIK = (64.15, -21.94)
PARIS = (48.8566, 2.3522)
# Five cells of the flood grid (0.1 degree) along the coast of Iceland: more than the three failures that open the circuit.
COAST_OF_ICELAND = [(64.15, -21.94), (63.85, -22.43), (65.69, -18.1), (66.45, -15.95), (64.25, -15.2)]


def parse_errors() -> float:
    """What the metrics say about the ``parse`` errors of the flood provider since the start of the process."""
    return metrics.REGISTRY.get_sample_value("vigie_api_provider_errors_total", {"provider": "open_meteo_flood", "error_type": "parse"}) or 0.0


def collector_answering(answer: Any) -> tuple[OpenMeteoFloodCollector, Provider]:
    provider = Provider(answer=answer)
    return OpenMeteoFloodCollector(http_client=provider.client()), provider


def by_longitude(request: httpx.Request) -> httpx.Response:
    """The river of Paris, nothing along the coast of Iceland."""
    return httpx.Response(200, json=RIVER_ANSWER if float(request.url.params["longitude"]) > 0 else NO_RIVER_ANSWER)


def test_the_recorded_answer_is_well_formed_and_holds_no_value() -> None:
    assert len(NO_RIVER_ANSWER["daily"]["time"]) == 7
    assert NO_RIVER_ANSWER["daily"]["river_discharge"] == [None] * 7


def test_the_parser_says_no_river_with_its_own_error_and_keeps_raising_a_value_error() -> None:
    from app.collectors.flood_air import NoRiverDischargeError

    with pytest.raises(NoRiverDischargeError) as raised:
        OpenMeteoFloodCollector.parse_response(NO_RIVER_ANSWER)
    assert isinstance(raised.value, ValueError)


@pytest.mark.parametrize(
    "payload",
    [
        {},  # nothing at all
        {"daily": {}},  # the series is not there
        {"daily": {"river_discharge": []}},  # an empty series says nothing about a place
        {"daily": {"river_discharge": "none"}},  # not a series
        {"daily": {"river_discharge": ["", "n/a"]}},  # something that is not a number and not a null
        {"error": True, "reason": "Latitude must be in range of -90 to 90"},  # the provider's own error message
    ],
)
def test_an_answer_that_is_not_a_series_of_nulls_is_still_a_malformed_answer(payload: dict[str, Any]) -> None:
    from app.collectors.flood_air import NoRiverDischargeError

    with pytest.raises(ValueError) as raised:
        OpenMeteoFloodCollector.parse_response(payload)
    assert not isinstance(raised.value, NoRiverDischargeError)


async def test_a_cell_without_a_river_is_no_flood_risk_and_no_failure() -> None:
    collector, provider = collector_answering(by_longitude)
    errors_before = parse_errors()
    for lat, lon in COAST_OF_ICELAND:
        assert await collector.fetch_flood_risk(lat, lon) is None
    assert len(provider.requests) == len(COAST_OF_ICELAND)
    assert collector.consecutive_failures == 0
    assert collector.failures_total == 0
    assert collector.circuit_state == CircuitState.CLOSED
    assert collector.last_error is None
    assert parse_errors() == errors_before


async def test_the_cell_without_a_river_does_not_close_the_river_of_another_cell() -> None:
    collector, _ = collector_answering(by_longitude)
    for lat, lon in COAST_OF_ICELAND:
        assert await collector.fetch_flood_risk(lat, lon) is None
    paris = await collector.fetch_flood_risk(*PARIS)
    assert paris is not None
    assert paris.river_discharge_m3s == 42.0 and paris.river_discharge_max_m3s == 47.0 and paris.stale is False
    assert paris.flood_alert_level is None


async def test_the_answer_without_a_river_is_kept_and_the_cell_is_not_asked_again() -> None:
    collector, provider = collector_answering(by_longitude)
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(64.17, -21.92) is None  # the same 0.1 degree cell, (64.2, -21.9)
    assert len(provider.requests) == 1
    assert collector.reads_total == 1


def test_the_answer_without_a_river_is_kept_as_long_as_an_answer_with_one() -> None:
    # Nothing says that an empty series is for good (a hole of the model run looks the same), so it is not kept longer
    # than a real answer is: a cell is asked again at least as often as the 6 hours of the cache of the source.
    from app.collectors.flood_air import NO_RIVER_TTL_S

    collector = OpenMeteoFloodCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
    assert NO_RIVER_TTL_S == collector.ttl_seconds


async def test_a_real_failure_of_the_flood_api_still_counts() -> None:
    collector, _ = collector_answering(lambda request: httpx.Response(500))
    for lat, lon in COAST_OF_ICELAND[:3]:
        with pytest.raises(CollectorUnavailableError):
            await collector.fetch_flood_risk(lat, lon)
    assert collector.consecutive_failures >= 3 and collector.circuit_state == CircuitState.OPEN


async def test_an_answer_that_is_not_json_still_counts_as_a_parse_error() -> None:
    collector, _ = collector_answering(lambda request: httpx.Response(200, content=b"<html>maintenance</html>"))
    errors_before = parse_errors()
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch_flood_risk(*REYKJAVIK)
    assert collector.consecutive_failures == 1
    assert parse_errors() == errors_before + 1


async def test_an_answer_with_no_series_at_all_still_counts_as_a_parse_error() -> None:
    collector, _ = collector_answering(lambda request: httpx.Response(200, json={"latitude": 64.175, "longitude": -21.87}))
    errors_before = parse_errors()
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch_flood_risk(*REYKJAVIK)
    assert collector.consecutive_failures == 1
    assert parse_errors() == errors_before + 1


async def test_the_point_of_a_cell_without_a_river_has_no_flood_risk_and_the_source_stays_healthy(tmp_path: Path) -> None:
    """Reykjavik on ``/v1/point``: ``flood_risk`` is null, as before, but the source is not hurt by it and the cell is read once."""
    collector, provider = collector_answering(by_longitude)
    service = make_service(tmp_path / "flood.db", flood=collector)
    errors_before = parse_errors()

    for _ in range(4):  # four visits to the same cell
        point = await service.build_point_response(*REYKJAVIK)
        assert point.flood_risk is None

    assert len(provider.requests) == 1
    assert collector.failures_total == 0 and collector.consecutive_failures == 0
    assert collector.circuit_state == CircuitState.CLOSED
    assert parse_errors() == errors_before
