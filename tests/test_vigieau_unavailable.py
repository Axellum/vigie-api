"""A VigiEau answer that says ``unavailable`` for a point with no zone: asked again with the commune, and kept five minutes at most.

Recorded on 2026-12-18 (``tests/fixtures/vigieau/README.md``): ``GET /api/zones/v2?lat=45.76&lon=4.84`` (Lyon) answers HTTP 200 with
``zones: []`` and ``unavailable`` for the three water types, ``asOf: null``; the same request with ``&commune=69123`` answers
``confirmed_none`` with a date. Without a commune VigiEau finds the department only from the zones at the point: with no zone there is no
department, and it cannot say that nothing is in force. These tests replay both recorded answers; none reaches the network.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from app import metrics
from app.collectors.base import CollectorUnavailableError
from app.collectors.vigieau import (
    UNAVAILABLE_TTL_SECONDS,
    VigiEauCollector,
    commune_of_point,
    parse_zones_v2_payload,
)
from app.models.schemas import CircuitState
from app.services.catnat import default_catnat_index
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "vigieau"

LYON = (45.76, 4.84)
TOULOUSE = (43.60, 1.44)
PARIS = (48.8566, 2.3522)


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _by_commune(with_commune: Any, without_commune: Any) -> Callable[[httpx.Request], httpx.Response]:
    """VigiEau as recorded: one answer when the request names a commune, another when it does not."""

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=with_commune if "commune" in request.url.params else without_commune)

    return answer


def _lyon_provider() -> Provider:
    return Provider(answer=_by_commune(_fixture("zones_v2_lyon_latlon_commune.json"), _fixture("zones_v2_lyon_latlon.json")))


def _outcome(status: str) -> float:
    return metrics.REGISTRY.get_sample_value("vigie_api_provider_availability_outcomes_total", {"provider": "vigieau", "status": status}) or 0.0


# --- the recorded answers themselves -----------------------------------------------------------------------------------------------------


def test_the_recorded_answers_say_unavailable_without_a_commune_and_confirmed_none_with_one() -> None:
    without = parse_zones_v2_payload(_fixture("zones_v2_lyon_latlon.json"))
    assert without.status == "unavailable"
    assert without.zones == ()
    assert all(entry.as_of is None for entry in without.availability.values())

    with_commune = parse_zones_v2_payload(_fixture("zones_v2_lyon_latlon_commune.json"))
    assert with_commune.status == "confirmed_none"
    assert {entry.as_of for entry in with_commune.availability.values()} == {"2026-12-15T16:09:02.666Z"}


# --- the commune of a point, offline -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lat", "lon", "code"),
    [
        (*LYON, "69123"),
        (*TOULOUSE, "31555"),
        (48.84, 2.36, "75056"),
        (14.60, -61.08, "97209"),  # Fort-de-France: the overseas departments have three digits
        (41.92, 8.74, "2A004"),  # Ajaccio: Corsica
    ],
)
def test_the_commune_of_a_point_is_found_offline(lat: float, lon: float, code: str) -> None:
    assert commune_of_point(lat, lon) == code


def test_the_commune_of_a_point_is_always_one_of_the_department_that_holds_it() -> None:
    """VigiEau takes the department from the first digits of the commune and never checks that the point is in it.

    This point is in Paris (75), and the nearest commune centre of all is Issy-les-Moulineaux (92): a commune chosen from all of them would
    have VigiEau read the availability of the wrong department.
    """
    lat, lon = 48.835, 2.275
    cos_lat = math.cos(math.radians(lat))
    nearest_of_all = min(default_catnat_index().by_territory["FR"], key=lambda e: (e.lat - lat) ** 2 + ((e.lon - lon) * cos_lat) ** 2)
    assert nearest_of_all.dept == "92"
    assert commune_of_point(lat, lon) == "75056"


@pytest.mark.parametrize(("lat", "lon"), [(51.5074, -0.1278), (46.20, 6.14), (35.68, 139.65), (0.0, 0.0)])
def test_no_commune_is_given_to_a_point_outside_the_covered_departments(lat: float, lon: float) -> None:
    assert commune_of_point(lat, lon) is None


# --- cause 1: no commune, so no department ----------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_point_with_no_zone_is_asked_again_with_its_commune_and_reads_confirmed_none(tmp_path: Path) -> None:
    provider = _lyon_provider()
    collector = VigiEauCollector(http_client=provider.client())
    service = make_service(tmp_path / "lyon.db", vigieau=collector)

    point = await service.build_point_response(lat=LYON[0], lon=LYON[1])

    assert point.drought is not None
    assert point.drought.status == "confirmed_none"
    assert point.drought.restrictions_in_force is False
    assert point.drought.as_of == "2026-12-15T16:09:02.666Z"
    assert {entry.status for entry in point.drought.availability.values()} == {"confirmed_none"}
    assert provider.count == 2
    assert provider.query(0) == {"lat": "45.76", "lon": "4.84"}
    assert provider.query(1) == {"lat": "45.76", "lon": "4.84", "commune": "69123"}


@pytest.mark.asyncio
async def test_the_drought_route_of_a_point_reads_the_same_answer(tmp_path: Path) -> None:
    provider = _lyon_provider()
    service = make_service(tmp_path / "lyon-drought.db", vigieau=VigiEauCollector(http_client=provider.client()))

    answer = await service.get_drought_zones(lat=LYON[0], lon=LYON[1])

    assert answer.status == "confirmed_none"
    assert answer.restrictions_in_force is False
    assert answer.zones == []


@pytest.mark.asyncio
async def test_a_point_with_zones_is_not_asked_again() -> None:
    provider = Provider(payload=_fixture("zones_v2_paris.json"))
    collector = VigiEauCollector(http_client=provider.client())

    fetched = await collector.fetch_point(*PARIS)

    assert fetched.value.status == "available"
    assert len(fetched.value.zones) == 3
    assert provider.count == 1
    assert "commune" not in provider.query(0)


@pytest.mark.asyncio
async def test_a_point_whose_first_answer_is_dated_is_not_asked_again() -> None:
    """A ``confirmed_none`` or an ``unavailable`` that carries an ``asOf`` is VigiEau's own word for the point: nothing to ask again."""
    provider = Provider(payload=_fixture("zones_v2_lyon_latlon_commune.json"))
    collector = VigiEauCollector(http_client=provider.client())

    fetched = await collector.fetch_point(*LYON)

    assert fetched.value.status == "confirmed_none"
    assert provider.count == 1


@pytest.mark.asyncio
async def test_no_commune_found_offline_keeps_unavailable_and_sends_one_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.collectors.vigieau.commune_of_point", lambda _lat, _lon: None)
    provider = _lyon_provider()
    collector = VigiEauCollector(http_client=provider.client())

    fetched = await collector.fetch_point(*LYON)

    assert fetched.value.status == "unavailable"
    assert provider.count == 1
    assert fetched.value.availability["AEP"].as_of is None


@pytest.mark.asyncio
async def test_a_second_answer_that_is_still_unavailable_stays_unavailable() -> None:
    provider = Provider(payload=_fixture("zones_v2_lyon_latlon.json"))
    collector = VigiEauCollector(http_client=provider.client())

    fetched = await collector.fetch_point(*LYON)

    assert provider.count == 2
    assert fetched.value.status == "unavailable"
    assert fetched.value.zones == ()


def _failing_second_answer(kind: str) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        if "commune" not in request.url.params:
            return httpx.Response(200, json=_fixture("zones_v2_lyon_latlon.json"))
        if kind == "409":
            return httpx.Response(409, json=_fixture("zones_v2_commune_ambiguous.json"))
        if kind == "400":
            return httpx.Response(400, json={"statusCode": 400, "message": "Unknown commune"})
        if kind == "503":
            return httpx.Response(503)
        if kind == "not-json":
            return httpx.Response(200, content=b"<html>maintenance</html>")
        if kind == "timeout":
            raise httpx.ReadTimeout("the second request is late", request=request)
        if kind == "usages-not-a-list":
            # JSON that reads, with a zone whose usages are not a list: it used to raise a TypeError, which dropped the first answer.
            return httpx.Response(200, json={"zones": [{"id": 1, "nom": "Example", "type": "SUP", "usages": 1}]})
        raise AssertionError(kind)

    return answer


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["409", "400", "503", "not-json", "timeout", "usages-not-a-list"])
async def test_a_second_request_that_fails_keeps_the_first_answer_and_does_not_trip_the_breaker(kind: str) -> None:
    """The first answer is a valid HTTP 200: a hiccup of the second request must not drop the block, nor count against the provider."""
    provider = Provider(answer=_failing_second_answer(kind))
    collector = VigiEauCollector(http_client=provider.client())
    before = {status: _outcome(status) for status in ("available", "confirmed_none", "unavailable")}

    fetched = await collector.fetch_point(*LYON)

    assert provider.count == 2
    assert fetched.value.status == "unavailable"
    assert collector.consecutive_failures == 0 and collector.failures_total == 0
    assert collector.circuit_state == CircuitState.CLOSED
    # The answer kept, the first, is the one counted: one outcome for the two requests, whatever became of the second.
    after = {status: _outcome(status) for status in before}
    assert {status: after[status] - before[status] for status in before} == {"available": 0, "confirmed_none": 0, "unavailable": 1}


@pytest.mark.asyncio
async def test_a_first_request_that_fails_is_still_a_failure_of_the_provider() -> None:
    provider = Provider(answer=lambda _request: httpx.Response(503))
    collector = VigiEauCollector(http_client=provider.client())

    with pytest.raises(CollectorUnavailableError):
        await collector.fetch_point(*LYON)

    assert provider.count == 1  # no second request after a failure
    assert collector.consecutive_failures == 1


# --- cause 2: an unavailable answer is not kept an hour ---------------------------------------------------------------------------------


def test_an_unavailable_answer_is_kept_five_minutes() -> None:
    assert UNAVAILABLE_TTL_SECONDS == 300


@pytest.mark.asyncio
async def test_an_unavailable_point_is_read_again_after_five_minutes(sim_clock: SimClock) -> None:
    provider = Provider(payload=_fixture("zones_v2_lyon_latlon.json"))  # still unavailable with the commune: a real hole of the source
    collector = VigiEauCollector(http_client=provider.client())

    await collector.fetch_point(*TOULOUSE)
    assert provider.count == 2

    sim_clock.advance(UNAVAILABLE_TTL_SECONDS - 1)
    await collector.fetch_point(*TOULOUSE)
    assert provider.count == 2, "still fresh just before five minutes"

    sim_clock.advance(2)
    await collector.fetch_point(*TOULOUSE)
    assert provider.count == 4, "asked again (the point, then its commune) after five minutes"


@pytest.mark.asyncio
async def test_an_unavailable_commune_is_read_again_after_five_minutes(sim_clock: SimClock) -> None:
    provider = Provider(payload=_fixture("zones_v2_lyon_latlon.json"))
    collector = VigiEauCollector(http_client=provider.client())

    await collector.fetch_commune("31555")
    sim_clock.advance(UNAVAILABLE_TTL_SECONDS - 1)
    await collector.fetch_commune("31555")
    assert provider.count == 1
    sim_clock.advance(2)
    await collector.fetch_commune("31555")
    assert provider.count == 2


@pytest.mark.asyncio
async def test_the_other_answers_keep_their_hour(sim_clock: SimClock) -> None:
    """``confirmed_none`` and ``available`` are still kept 3600 s: only ``unavailable`` is short."""
    lyon = _lyon_provider()
    lyon_collector = VigiEauCollector(http_client=lyon.client())
    paris = Provider(payload=_fixture("zones_v2_paris.json"))
    paris_collector = VigiEauCollector(http_client=paris.client())

    await lyon_collector.fetch_point(*LYON)
    await paris_collector.fetch_point(*PARIS)
    assert (lyon.count, paris.count) == (2, 1)

    sim_clock.advance(UNAVAILABLE_TTL_SECONDS + 60)
    await lyon_collector.fetch_point(*LYON)
    await paris_collector.fetch_point(*PARIS)
    assert (lyon.count, paris.count) == (2, 1), "five minutes later both are still fresh"

    sim_clock.advance(3600 - UNAVAILABLE_TTL_SECONDS - 60 - 1)
    await lyon_collector.fetch_point(*LYON)
    await paris_collector.fetch_point(*PARIS)
    assert (lyon.count, paris.count) == (2, 1), "one second before the hour"

    sim_clock.advance(2)
    await lyon_collector.fetch_point(*LYON)
    await paris_collector.fetch_point(*PARIS)
    assert paris.count == 2, "an hour: available is read again"
    assert lyon.count == 4, "an hour: confirmed_none is read again, the point and then its commune (the point alone still says unavailable)"


@pytest.mark.asyncio
async def test_a_hiccup_of_the_source_does_not_poison_a_cell_for_an_hour(sim_clock: SimClock) -> None:
    """The 18 December case: the source answers ``unavailable`` for Paris while it is unwell; five minutes later it answers again."""
    state = {"unwell": True}

    def answer(request: httpx.Request) -> httpx.Response:
        if state["unwell"]:
            return httpx.Response(200, json=_fixture("zones_v2_lyon_latlon.json"))
        return httpx.Response(200, json=_fixture("zones_v2_paris.json"))

    provider = Provider(answer=answer)
    collector = VigiEauCollector(http_client=provider.client())

    first = await collector.fetch_point(*PARIS)
    assert first.value.status == "unavailable"

    state["unwell"] = False
    sim_clock.advance(UNAVAILABLE_TTL_SECONDS + 1)
    second = await collector.fetch_point(*PARIS)
    assert second.value.status == "available"
    assert len(second.value.zones) == 3


# --- the count of what the source says --------------------------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_what_the_source_says_is_counted_by_status_and_never_by_place() -> None:
    before = {status: _outcome(status) for status in ("available", "confirmed_none", "unavailable")}

    lyon = VigiEauCollector(http_client=_lyon_provider().client())
    await lyon.fetch_point(*LYON)  # unavailable, then confirmed_none: one outcome, the last
    paris = VigiEauCollector(http_client=Provider(payload=_fixture("zones_v2_paris.json")).client())
    await paris.fetch_point(*PARIS)
    hole = VigiEauCollector(http_client=Provider(payload=_fixture("zones_v2_lyon_latlon.json")).client())
    await hole.fetch_point(*TOULOUSE)

    after = {status: _outcome(status) for status in before}
    assert after["confirmed_none"] - before["confirmed_none"] == 1
    assert after["available"] - before["available"] == 1
    assert after["unavailable"] - before["unavailable"] == 1


@pytest.mark.asyncio
async def test_the_series_has_only_a_provider_and_a_status_and_exists_before_the_first_answer() -> None:
    collector = VigiEauCollector(http_client=Provider(payload=_fixture("zones_v2_paris.json")).client())
    metrics._sync_collectors([collector])

    series = [
        sample
        for family in metrics.REGISTRY.collect()
        if family.name == "vigie_api_provider_availability_outcomes"
        for sample in family.samples
        if sample.name == "vigie_api_provider_availability_outcomes_total"
    ]
    assert {sample.labels["status"] for sample in series if sample.labels["provider"] == "vigieau"} == {"available", "confirmed_none", "unavailable"}
    assert all(set(sample.labels) == {"provider", "status"} for sample in series)
    assert {sample.labels["status"] for sample in series} <= {"available", "confirmed_none", "unavailable"}


@pytest.mark.asyncio
async def test_the_list_of_departments_is_not_an_availability_outcome() -> None:
    before = {status: _outcome(status) for status in ("available", "confirmed_none", "unavailable")}
    collector = VigiEauCollector(http_client=Provider(payload=_fixture("departements.json")).client())
    await collector.fetch_departments()
    assert {status: _outcome(status) for status in before} == before


@pytest.mark.asyncio
async def test_a_409_or_a_400_is_not_an_availability_outcome() -> None:
    before = {status: _outcome(status) for status in ("available", "confirmed_none", "unavailable")}
    ambiguous = VigiEauCollector(http_client=Provider(answer=lambda r: httpx.Response(409, json=_fixture("zones_v2_commune_ambiguous.json"))).client())
    await ambiguous.fetch_commune("31555")
    invalid = VigiEauCollector(http_client=Provider(answer=lambda r: httpx.Response(400, json={"message": "Unknown commune"})).client())
    await invalid.fetch_commune("00000")
    assert {status: _outcome(status) for status in before} == before


# Empty values that are not a list too: given, they are not "no usage" (that is a null, a list left out or an empty list).
@pytest.mark.parametrize("usages", [1, "none", {"nom": "Arrosage"}, True, "", 0, False, {}])
def test_usages_given_but_not_a_list_are_a_malformed_answer(usages: Any) -> None:
    """A ``ValueError``, which the request with the commune turns into "keep the first answer"; a ``TypeError`` was not."""
    zone = {"id": 1, "nom": "Example", "type": "SUP", "usages": usages}
    with pytest.raises(ValueError):
        parse_zones_v2_payload({"zones": [zone]})


@pytest.mark.parametrize("usages", [None, []])
def test_usages_left_out_null_or_empty_are_no_usage(usages: Any) -> None:
    zone: dict[str, Any] = {"id": 1, "nom": "Example", "type": "SUP"}
    if usages is not None:
        zone["usages"] = usages
    for raw in (zone, {**zone, "usages": None}):
        parsed = parse_zones_v2_payload({"zones": [raw]})
        assert len(parsed.zones) == 1 and parsed.zones[0].usages == []
