"""A cell whose discharge is unavailable is an answer of the flood API, not a failure of it.

The Open-Meteo Flood API answers ``200`` with a series of ``null`` for some cells (Reykjavik, read on 2026-12-18:
``tests/fixtures/open_meteo_flood/null_discharge_reykjavik.json``). That says the discharge is unavailable for the cell, not that
no river flows there: a coast, an island and a hole of the model run all answer the same. The collector used to raise
``ValueError`` on it: a ``parse`` error of ``open_meteo_flood`` for every visit of such a cell (150 in 24 hours on the public
instance), three in a row opening the circuit breaker that is shared by every point (the same as the marine collector for an
inland cell, seen on 2026-11-30). The empty answer is now kept for the cell, like a sea that is not there.

Each cell is answered its own recorded answer, looked up by the exact coordinates the collector sends: on the coast of Iceland,
two cells read on 2026-12-19 have no discharge and the one between them has one, so a test that answered every cell alike would not
see a cell read for another. A cell no answer is recorded for is answered 404 (a failure the tests would see).

Nothing touches the network: the flood API is an ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app import metrics
from app.collectors.base import CollectorUnavailableError
from app.collectors.flood_air import NULL_DISCHARGE_TTL_S, NullDischargeError, OpenMeteoFloodCollector
from app.models.schemas import CircuitState
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).parent / "fixtures" / "open_meteo_flood"


def recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


NULL_REYKJAVIK = recorded("null_discharge_reykjavik.json")
NULL_RAUFARHOFN = recorded("null_discharge_raufarhofn.json")
AKUREYRI = recorded("discharge_akureyri.json")
PARIS_ANSWER = {
    "daily": {"river_discharge": [42.0, 41.0], "river_discharge_mean": [40.0, 40.0], "river_discharge_max": [46.0, 47.0]},
}
# A place, then the node of the flood grid (0.1 degree) the collector asks for it, as it writes it in the request.
REYKJAVIK = (64.15, -21.94)
PARIS = (48.8566, 2.3522)
ANSWERS: dict[tuple[str, str], dict[str, Any]] = {
    ("64.2", "-21.9"): NULL_REYKJAVIK,
    ("66.5", "-16"): NULL_RAUFARHOFN,
    ("65.7", "-18.1"): AKUREYRI,
    ("48.9", "2.4"): PARIS_ANSWER,
}
# Points of three cells of the coast of Iceland, asked in this order: no discharge, a discharge, no discharge; each is asked at its own
# node and given its own answer.
ICELAND = [((64.17, -21.92), ("64.2", "-21.9")), ((65.68, -18.09), ("65.7", "-18.1")), ((66.46, -16.04), ("66.5", "-16"))]


def parse_errors() -> float:
    """What the metrics say about the ``parse`` errors of the flood provider since the start of the process."""
    return metrics.REGISTRY.get_sample_value("vigie_api_provider_errors_total", {"provider": "open_meteo_flood", "error_type": "parse"}) or 0.0


def cell_of(request: httpx.Request) -> tuple[str, str]:
    return request.url.params["latitude"], request.url.params["longitude"]


def by_cell(request: httpx.Request) -> httpx.Response:
    """The recorded answer of the cell asked; 404 for a cell no answer is recorded for."""
    answer = ANSWERS.get(cell_of(request))
    return httpx.Response(200, json=answer) if answer is not None else httpx.Response(404)


def collector_answering(answer: Any) -> tuple[OpenMeteoFloodCollector, Provider]:
    provider = Provider(answer=answer)
    return OpenMeteoFloodCollector(http_client=provider.client()), provider


def test_the_recorded_answers_are_well_formed_and_differ_from_one_cell_to_the_next() -> None:
    for answer in (NULL_REYKJAVIK, NULL_RAUFARHOFN, AKUREYRI):
        assert len(answer["daily"]["time"]) == 7
    assert NULL_REYKJAVIK["daily"]["river_discharge"] == [None] * 7
    assert NULL_RAUFARHOFN["daily"]["river_discharge"] == [None] * 7
    assert all(isinstance(value, float) for value in AKUREYRI["daily"]["river_discharge"])


def test_the_parser_says_the_discharge_is_null_with_its_own_error_and_keeps_raising_a_value_error() -> None:
    for answer in (NULL_REYKJAVIK, NULL_RAUFARHOFN):
        with pytest.raises(NullDischargeError) as raised:
            OpenMeteoFloodCollector.parse_response(answer)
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
    with pytest.raises(ValueError) as raised:
        OpenMeteoFloodCollector.parse_response(payload)
    assert not isinstance(raised.value, NullDischargeError)


# The series of the day's discharge and of the ensemble maximum, read as they are: a value of another day or of another series is
# never given as the one asked. On 2026-12-19 every series of 45 cells read (rivers, coasts, islands, deserts) was either whole or
# nothing but null, so these are answers the API could give, not ones it was seen giving.
WHOLE = {"river_discharge": [42.0, 41.0, 40.0], "river_discharge_mean": [40.0, 40.0, 40.0], "river_discharge_max": [46.0, 47.0, 45.0]}


def test_a_null_discharge_of_the_day_is_unavailable_not_the_discharge_of_the_next_day() -> None:
    with pytest.raises(NullDischargeError):
        OpenMeteoFloodCollector.parse_response({"daily": {**WHOLE, "river_discharge": [None, 42.0, 40.0]}})


@pytest.mark.parametrize(
    "maximum",
    [
        [None, None, None],  # the ensemble gives no maximum
        [46.0, None, 45.0],  # the maximum of a day is missing: the highest of the others may be lower than the real one
    ],
)
def test_a_missing_ensemble_maximum_is_unavailable_not_taken_from_another_series(maximum: list[Optional[float]]) -> None:
    with pytest.raises(NullDischargeError):
        OpenMeteoFloodCollector.parse_response({"daily": {**WHOLE, "river_discharge_max": maximum}})


@pytest.mark.parametrize(
    "daily",
    [
        {"river_discharge": [5.0, 7.0]},  # no maximum at all: it was asked, so the answer is malformed (it used to say 7, a discharge)
        {**WHOLE, "river_discharge": "12.5"},  # a string is not a series (it used to be read digit by digit: 1, then a maximum of 5)
        {**WHOLE, "river_discharge": 12.5},  # nor is a number (it used to raise a TypeError)
        {**WHOLE, "river_discharge_max": "46"},
        {**WHOLE, "river_discharge_mean": "40"},
        {**WHOLE, "river_discharge": [12.0, "13"]},  # a value that is not a number and not a null
        {**WHOLE, "river_discharge": [True, 3.0]},  # a boolean is not a number (it used to be dropped: 3 given as the day's)
    ],
)
def test_a_series_that_is_not_a_list_of_numbers_and_nulls_is_a_malformed_answer(daily: dict[str, Any]) -> None:
    with pytest.raises(ValueError) as raised:
        OpenMeteoFloodCollector.parse_response({"daily": daily})
    assert not isinstance(raised.value, NullDischargeError)


def test_a_whole_answer_is_read_as_before() -> None:
    status = OpenMeteoFloodCollector.parse_response({"daily": WHOLE})
    assert (status.river_discharge_m3s, status.river_discharge_max_m3s, status.river_discharge_mean_m3s) == (42.0, 47.0, 40.0)


async def test_a_cell_whose_discharge_of_the_day_is_null_is_unavailable_kept_and_not_a_failure() -> None:
    hole = {"daily": {**AKUREYRI["daily"], "river_discharge": [None, *AKUREYRI["daily"]["river_discharge"][1:]]}}
    collector, provider = collector_answering(lambda request: httpx.Response(200, json=hole))
    errors_before = parse_errors()
    assert await collector.fetch_flood_risk(65.68, -18.09) is None
    assert await collector.fetch_flood_risk(65.68, -18.09) is None
    assert len(provider.requests) == 1
    assert collector.failures_total == 0 and parse_errors() == errors_before


async def test_each_cell_is_asked_at_its_own_node_and_read_from_its_own_answer() -> None:
    collector, provider = collector_answering(by_cell)
    errors_before = parse_errors()
    read = [await collector.fetch_flood_risk(*point) for point, _ in ICELAND]

    assert [cell_of(request) for request in provider.requests] == [node for _, node in ICELAND]
    assert read[0] is None and read[2] is None
    assert read[1] is not None
    assert read[1].river_discharge_m3s == 23.1 and read[1].river_discharge_max_m3s == 23.1 and read[1].stale is False
    assert collector.consecutive_failures == 0 and collector.failures_total == 0
    assert collector.circuit_state == CircuitState.CLOSED
    assert collector.last_error is None
    assert parse_errors() == errors_before


async def test_more_cells_with_a_null_discharge_than_the_failures_that_open_the_circuit_leave_it_closed() -> None:
    nodes = [(f"{64.2 + k / 10:.1f}", "-21.9") for k in range(5)]  # five distinct cells, more than the three failures that open it
    collector, provider = collector_answering(lambda request: httpx.Response(200, json=NULL_REYKJAVIK))
    for lat, _ in nodes:
        assert await collector.fetch_flood_risk(float(lat), -21.9) is None
    assert sorted(cell_of(request) for request in provider.requests) == sorted(nodes)
    assert collector.consecutive_failures == 0 and collector.circuit_state == CircuitState.CLOSED


async def test_a_cell_with_a_null_discharge_does_not_close_the_river_of_another_cell() -> None:
    collector, _ = collector_answering(by_cell)
    for point, _ in ICELAND:
        await collector.fetch_flood_risk(*point)
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    paris = await collector.fetch_flood_risk(*PARIS)
    assert paris is not None
    assert paris.river_discharge_m3s == 42.0 and paris.river_discharge_max_m3s == 47.0 and paris.stale is False
    assert paris.flood_alert_level is None


async def test_the_answer_with_a_null_discharge_is_kept_and_the_cell_is_not_asked_again() -> None:
    collector, provider = collector_answering(by_cell)
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(64.17, -21.92) is None  # the same 0.1 degree cell, (64.2, -21.9)
    assert [cell_of(request) for request in provider.requests] == [("64.2", "-21.9")]
    assert collector.reads_total == 1


async def test_the_answer_with_a_null_discharge_expires_with_an_answer_with_a_discharge(sim_clock: SimClock) -> None:
    # Nothing says that an empty series is for good (a hole of the model run looks the same), so it is not kept longer than a real
    # answer is: each cell is asked again once the 6 hours of the cache of the source are over, not before.
    assert NULL_DISCHARGE_TTL_S == OpenMeteoFloodCollector().ttl_seconds == 21600
    collector, provider = collector_answering(by_cell)
    asked = lambda node: sum(1 for request in provider.requests if cell_of(request) == node)  # noqa: E731

    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(65.68, -18.09) is not None
    sim_clock.advance(NULL_DISCHARGE_TTL_S - 1)
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(65.68, -18.09) is not None
    assert (asked(("64.2", "-21.9")), asked(("65.7", "-18.1"))) == (1, 1)

    sim_clock.advance(2)
    assert await collector.fetch_flood_risk(*REYKJAVIK) is None
    assert await collector.fetch_flood_risk(65.68, -18.09) is not None
    assert (asked(("64.2", "-21.9")), asked(("65.7", "-18.1"))) == (2, 2)
    assert collector.failures_total == 0


async def test_a_real_failure_of_the_flood_api_still_counts() -> None:
    collector, _ = collector_answering(lambda request: httpx.Response(500))
    for point, _ in ICELAND:
        with pytest.raises(CollectorUnavailableError):
            await collector.fetch_flood_risk(*point)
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


async def test_the_point_of_a_cell_with_a_null_discharge_has_no_flood_risk_and_the_source_stays_healthy(tmp_path: Path) -> None:
    """Reykjavik on ``/v1/point``: ``flood_risk`` is null, as before, but the source is not hurt by it and the cell is read once."""
    collector, provider = collector_answering(by_cell)
    service = make_service(tmp_path / "flood.db", flood=collector)
    errors_before = parse_errors()

    for _ in range(4):  # four visits to the same cell
        point = await service.build_point_response(*REYKJAVIK)
        assert point.flood_risk is None

    assert [cell_of(request) for request in provider.requests] == [("64.2", "-21.9")]
    assert collector.failures_total == 0 and collector.consecutive_failures == 0
    assert collector.circuit_state == CircuitState.CLOSED
    assert parse_errors() == errors_before
