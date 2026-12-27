"""An answer that is empty, incomplete or too old never passes for "nothing in force" (ADR 0140).

Every client of the API reads ``coverage`` the same way: ``ok``, or ``stale`` with a known age of three hours at most, in one general
source of the country, means that an empty list is "nothing in force". ``says_nothing_in_force`` is that rule.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app import clock
from app.collectors.dwd import DWDCollector
from app.collectors.kept import attach_kept_answers
from app.collectors.meteofrance import DEPARTMENTS, MAP_URL, MeteoFranceVigilanceCollector, parse_vigilance
from app.collectors.meteofrance_overseas_vigilance import FEED_URLS, MeteoFranceOverseasVigilanceCollector
from app.models.vigilance import SeverityLevel, VigilancePhenomenon
from app.services.vigilance import FollowedPoint, VigilanceService
from tests import vigilance_samples as samples
from tests.helpers import SimClock
from tests.test_kept_answers import started
from tests.test_meteofrance_overseas_vigilance import FIXTURES, POINTS, zip_bytes
from tests.test_meteofrance_overseas_vigilance import NOW as OVERSEAS_NOW
from tests.test_meteofrance_vigilance import SAMPLE_KEY, _sample_map_payload, whole_map
from tests.vigilance_upstream import Upstream, atom_entry, atom_feed, make_service, renewed

HOUR = 3600
PARIS = (48.8566, 2.3522)  # vie-privee-ok
BIARRITZ = (43.4832, -1.5586)  # vie-privee-ok
SINGLE_HAZARD = {"vigicrues", "tsunami"}


def says_nothing_in_force(answer: Any) -> bool:
    general = [c for c in answer.coverage if c.source not in SINGLE_HAZARD]
    read = any(c.status == "ok" or (c.status == "stale" and c.fetched_age_s is not None and c.fetched_age_s <= 3 * HOUR) for c in general)
    return read and not answer.vigilances


def statuses(answer: Any) -> dict[str, tuple[str, Any]]:
    return {c.source: (c.status, c.fetched_age_s) for c in answer.coverage}


class MeteoFrance:
    """The map of Météo-France as a test sets it: a payload, or an HTTP status."""

    def __init__(self) -> None:
        self.map: Any = whole_map(_sample_map_payload())
        self.map["product"]["periods"][0]["end_validity_time"] = "2026-10-22T00:00:00Z"

    def answer(self, request: httpx.Request) -> httpx.Response:
        if str(request.url) != MAP_URL:
            return httpx.Response(404)
        return httpx.Response(self.map) if isinstance(self.map, int) else httpx.Response(200, json=self.map)

    def collector(self) -> MeteoFranceVigilanceCollector:
        return MeteoFranceVigilanceCollector(SAMPLE_KEY, http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))

    def domains(self) -> list[dict[str, Any]]:
        return self.map["product"]["periods"][0]["timelaps"]["domain_ids"]


@pytest.fixture()
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture()
def france(upstream: Upstream, sim_clock: SimClock) -> tuple[VigilanceService, MeteoFrance]:
    """France an hour after a whole map, MeteoAlarm down: only Météo-France can say that nothing is in force."""
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    upstream.feeds["france"] = 503
    service = make_service(upstream, national=True)
    source = MeteoFrance()
    service.meteofrance = source.collector()
    return service, source


async def test_a_whole_map_says_that_paris_is_green(france: tuple[VigilanceService, MeteoFrance]) -> None:
    service, _ = france
    answer = await service.for_point(*PARIS)
    assert says_nothing_in_force(answer) and statuses(answer)["meteofrance"][0] == "ok"


def _without_departments(source: MeteoFrance) -> None:
    source.map["product"]["periods"][0]["timelaps"]["domain_ids"] = []


def _without_paris(source: MeteoFrance) -> None:
    source.domains()[:] = [d for d in source.domains() if d["domain_id"] != "75"]


def _with_unreadable_colours(source: MeteoFrance) -> None:
    for domain in source.domains():
        for item in domain["phenomenon_items"]:
            item["phenomenon_max_color_id"] = None


def _of_last_month(source: MeteoFrance) -> None:
    source.map["product"]["update_time"] = "2026-09-20T06:00:00Z"


def _over(source: MeteoFrance) -> None:
    source.map["product"]["periods"][0]["end_validity_time"] = "2026-10-20T06:00:00Z"


@pytest.mark.parametrize("spoil", [_without_departments, _without_paris, _with_unreadable_colours, _of_last_month, _over])
async def test_a_map_that_does_not_tell_paris_is_not_green(france: tuple[VigilanceService, MeteoFrance], spoil: Any) -> None:
    service, source = france
    spoil(source)
    assert not says_nothing_in_force(await service.for_point(*PARIS))


async def test_an_incomplete_map_still_shows_its_warnings_and_meteoalarm_tells_the_rest(
    france: tuple[VigilanceService, MeteoFrance], upstream: Upstream
) -> None:
    service, source = france
    source.domains()[:] = [d for d in source.domains() if d["domain_id"] != "26"]  # the Drôme
    storms = {"kind": "Thunderstorm", "expires": "2026-10-21T22:00:00+00:00"}
    upstream.feeds["france"] = atom_feed(atom_entry("a", **storms), atom_entry("b", code="FR615", name="Pyrénées-Atlantiques", **storms))
    answer = await service.for_country("FR")
    assert statuses(answer)["meteofrance"] == ("stale", None) and statuses(answer)["meteoalarm"][0] == "ok"
    by_source = {(v.source, v.area.description) for v in answer.vigilances if v.source != "vigicrues"}
    assert ("meteofrance", "Pyrénées-Atlantiques") in by_source
    assert {area for source_name, area in by_source if source_name == "meteoalarm"} == {"Drôme"}  # nothing twice


async def test_a_coast_missing_alone_does_not_list_the_warnings_of_its_department_twice(
    france: tuple[VigilanceService, MeteoFrance], upstream: Upstream
) -> None:
    service, source = france
    source.domains()[:] = [d for d in source.domains() if d["domain_id"] != "6410"]
    entry = {"code": "FR615", "name": "Pyrénées-Atlantiques", "expires": "2026-10-21T22:00:00+00:00"}
    upstream.feeds["france"] = atom_feed(atom_entry("a", kind="Wind", **entry), atom_entry("b", kind="Coastalevent", **entry))
    answer = await service.for_country("FR")
    here = [(v.source, v.phenomenon) for v in answer.vigilances if v.area.description == "Pyrénées-Atlantiques"]
    assert sorted(here) == [("meteoalarm", VigilancePhenomenon.COASTAL), ("meteofrance", VigilancePhenomenon.WIND)]
    # A copy that is stronger than what the map tells is not the same warning: it stays.
    upstream.feeds["france"] = atom_feed(atom_entry("c", kind="Wind", level="Red", **entry))
    service.meteoalarm._cache.clear()
    answer = await service.for_country("FR")
    here = [(v.source, v.level) for v in answer.vigilances if v.area.description == "Pyrénées-Atlantiques"]
    assert ("meteoalarm", SeverityLevel.RED) in here


async def test_an_incomplete_map_says_how_old_its_warnings_are(
    france: tuple[VigilanceService, MeteoFrance], sim_clock: SimClock
) -> None:
    service, source = france
    whole = next(c for c in (await service.for_country("FR")).coverage if c.source == "meteofrance")
    assert whole.status == "ok" and whole.copy_age_s is None
    source.domains()[:] = [d for d in source.domains() if d["domain_id"] != "26"]  # the Drôme
    sim_clock.advance(HOUR)
    for later_h, age_s in ((0, 0), (4, 4 * HOUR)):  # read now, then the same incomplete map while nothing answers any more
        sim_clock.advance(later_h * HOUR)
        line = next(c for c in (await service.for_country("FR")).coverage if c.source == "meteofrance")
        assert (line.status, line.fetched_age_s, line.copy_age_s) == ("stale", None, age_s)
        source.map = 503


async def test_a_long_failure_asks_meteoalarm_after_three_hours_and_drops_the_old_map_after_a_day(
    france: tuple[VigilanceService, MeteoFrance], upstream: Upstream, sim_clock: SimClock
) -> None:
    service, source = france
    before = await service.for_point(*BIARRITZ)
    assert {v.phenomenon for v in before.vigilances} == {VigilancePhenomenon.COASTAL, VigilancePhenomenon.WIND}
    source.map = 503
    sim_clock.advance(2 * HOUR)
    answer = await service.for_point(*BIARRITZ)
    assert statuses(answer)["meteofrance"] == ("stale", 2 * HOUR) and upstream.feed_requests == []
    sim_clock.advance(2 * HOUR)
    answer = await service.for_point(*BIARRITZ)  # MeteoAlarm fails too: the old warnings stay, with their age
    assert statuses(answer)["meteofrance"] == ("stale", 4 * HOUR) and upstream.feed_requests and answer.vigilances
    assert not says_nothing_in_force(await service.for_point(*PARIS))
    sim_clock.advance(21 * HOUR)
    answer = await service.for_point(*BIARRITZ)
    status, age_s = statuses(answer)["meteofrance"]
    assert status == "unavailable" and age_s >= 25 * HOUR and not answer.vigilances
    upstream.feeds["france"] = renewed("france", clock.wall())
    sim_clock.advance(HOUR)
    assert statuses(await service.for_point(*PARIS))["meteoalarm"][0] == "ok"


async def test_a_restart_during_the_failure_keeps_the_age_then_says_that_nothing_is_known(
    upstream: Upstream, sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIGIE_KEPT_ANSWERS", "1")
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    upstream.feeds["france"] = 503
    source = MeteoFrance()

    def process() -> VigilanceService:
        service = started(upstream, tmp_path / "vigie.db")
        service.meteofrance = source.collector()
        attach_kept_answers([service.meteofrance], lambda: tmp_path / "vigie.db")
        return service

    assert says_nothing_in_force(await process().for_point(*PARIS))
    source.map = 503
    sim_clock.advance(2 * HOUR)
    assert statuses(await process().for_point(*PARIS))["meteofrance"] == ("stale", 2 * HOUR)
    sim_clock.advance(2 * HOUR)
    assert not says_nothing_in_force(await process().for_point(*PARIS))
    sim_clock.advance(3 * HOUR)
    answer = await process().for_point(*PARIS)
    assert statuses(answer)["meteofrance"][0] == "unavailable" and not says_nothing_in_force(answer)


async def test_a_warning_the_map_leaves_out_has_not_ended_until_its_own_end(
    france: tuple[VigilanceService, MeteoFrance], sim_clock: SimClock
) -> None:
    service, source = france
    whole = copy.deepcopy(source.map)
    here = [FollowedPoint(key="biarritz", lat=BIARRITZ[0], lon=BIARRITZ[1], label={})]
    assert await service.poll_changes(here) == []
    source.domains()[:] = [d for d in source.domains() if d["domain_id"] not in ("64", "6410")]
    sim_clock.advance(700)
    assert await service.poll_changes(here) == []
    incomplete, source.map = source.map, 503  # the incomplete answer served again, stale
    sim_clock.advance(700)
    assert await service.poll_changes(here) == []
    source.map = whole
    sim_clock.advance(700)
    assert await service.poll_changes(here) == []  # still there: not told a second time
    source.map = incomplete
    source.map["product"]["update_time"] = "2026-10-22T06:00:00Z"
    source.map["product"]["periods"][0]["end_validity_time"] = "2026-10-23T00:00:00Z"
    sim_clock.advance(44 * HOUR)  # past the end of each of them, the map still incomplete
    assert {change.change for _, change in await service.poll_changes(here)} == {"ended"}


# ---------------------------------------------------------------- the rivers


async def test_an_empty_or_frozen_vigicrues_is_not_an_answer(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    recorded = json.loads(upstream.vigicrues)
    upstream.vigicrues = json.dumps({**recorded, "features": []}).encode()
    answer = await make_service(upstream, national=True).for_country("FR")
    assert statuses(answer)["vigicrues"][0] == "unavailable"
    frozen = Upstream()
    sim_clock.advance(3 * 24 * HOUR)
    assert statuses(await make_service(frozen, national=True).for_country("FR"))["vigicrues"][0] == "unavailable"


# ---------------------------------------------------------------- overseas


def overseas(zip_content: bytes, wall: float, monkeypatch: pytest.MonkeyPatch) -> VigilanceService:
    monkeypatch.setattr(clock, "_wall", lambda: wall)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=zip_content) if str(request.url) == FEED_URLS["zip"] else httpx.Response(503)

    service = make_service(Upstream(), national=True)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service.meteofrance_overseas = MeteoFranceOverseasVigilanceCollector(SAMPLE_KEY, http_client=client)
    return service


async def test_a_territory_missing_from_the_archive_is_unavailable_and_the_others_stay(monkeypatch: pytest.MonkeyPatch) -> None:
    reunion = [path.name for path in FIXTURES.iterdir() if path.suffix == ".txt" and '"VIGI974"' in path.read_text(encoding="utf-8")]
    assert reunion
    service = overseas(zip_bytes(skip=tuple(reunion)), OVERSEAS_NOW, monkeypatch)
    assert statuses(await service.for_point(*POINTS["RE"]))["meteofrance"][0] == "unavailable"
    assert says_nothing_in_force(await service.for_point(*POINTS["MQ"]))


async def test_an_archive_that_is_no_longer_renewed_is_not_green(monkeypatch: pytest.MonkeyPatch) -> None:
    assert says_nothing_in_force(await overseas(zip_bytes(), OVERSEAS_NOW, monkeypatch).for_point(*POINTS["RE"]))
    late = overseas(zip_bytes(), OVERSEAS_NOW + 30 * 24 * HOUR, monkeypatch)
    answer = await late.for_point(*POINTS["RE"])
    assert statuses(answer)["meteofrance"][0] == "unavailable" and not says_nothing_in_force(answer)


# ---------------------------------------------------------------- Europe


async def test_a_feed_of_meteoalarm_that_is_no_longer_renewed_is_not_green(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    service = make_service(upstream)
    upstream.feeds["denmark"] = atom_feed()
    assert says_nothing_in_force(await service.for_country("DK"))
    sim_clock.advance(8 * HOUR)
    answer = await service.for_country("DK")
    status, age_s = statuses(answer)["meteoalarm"]
    assert status == "stale" and age_s > 8 * HOUR and not says_nothing_in_force(answer)


async def test_a_warning_of_the_dwd_stays_at_its_place_when_the_copies_of_meteoalarm_have_no_shape(
    upstream: Upstream, sim_clock: SimClock
) -> None:
    """The areas of MeteoAlarm's German feed have no shape here: standing in, it would empty the place, and turn it green."""
    copy_of_it = atom_entry("c", code="DE999", name="Nirgendwo", expires="2026-10-25T00:00:00+00:00")
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    service = make_service(upstream, national=True)
    listed = (await service.for_country("DE")).vigilances
    lasting = max(listed, key=lambda v: max(v.ends_utc or 0, v.expires_utc or 0))
    place = lasting.shape.representative_point()
    upstream.dwd = 503
    sim_clock.advance(4 * HOUR)
    upstream.feeds["germany"] = atom_feed(copy_of_it)
    answer = await service.for_point(place.y, place.x)
    assert lasting.id in [v.id for v in answer.vigilances] and statuses(answer) == {"dwd": ("stale", 4 * HOUR)}
    # Once the last list of the DWD is a day old, MeteoAlarm is all there is: it cannot say that nothing is in force at this place.
    sim_clock.advance(21 * HOUR)
    upstream.feeds["germany"] = atom_feed(copy_of_it).replace(b"2026-10-20T10:00:00Z", b"2026-10-21T12:00:00Z")
    sim_clock.advance(700)
    answer = await service.for_point(place.y, place.x)
    assert statuses(answer)["dwd"][0] == "unavailable" and statuses(answer)["meteoalarm"] == ("stale", None)
    assert not says_nothing_in_force(answer)


async def test_a_status_of_the_dwd_that_is_no_longer_renewed_is_not_green(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH + 30 * 24 * HOUR)  # the recorded file, dated 2026-10-20
    answer = await make_service(upstream, national=True).for_country("DE")
    assert statuses(answer)["dwd"][0] == "unavailable" and not says_nothing_in_force(answer)


async def test_a_german_document_that_cannot_be_read_forbids_green(upstream: Upstream, sim_clock: SimClock, monkeypatch: Any) -> None:
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    service = make_service(upstream, national=True)
    assert isinstance(service.dwd, DWDCollector)
    status = (await service.dwd.fetch_status()).value
    entry = next(iter(service.dwd._cache.values()))  # noqa: SLF001 - the same answer, with one document that was not understood
    object.__setattr__(entry, "value", type(status)(**{**vars(status), "vigilances": (), "broken": 1}))
    answer = await service.for_country("DE")
    assert statuses(answer)["dwd"] == ("stale", None) and not says_nothing_in_force(answer)


def test_every_department_is_told_or_named_as_unread() -> None:
    assert parse_vigilance(whole_map(_sample_map_payload())).unread == ()
    partial = parse_vigilance(_sample_map_payload())
    assert len(partial.unread) == len(DEPARTMENTS) - 2  # 64 (with its coast) and 26 are told


async def test_meteoalarm_stands_in_on_a_border_whose_other_country_does_not_answer(
    france: tuple[VigilanceService, MeteoFrance], upstream: Upstream, sim_clock: SimClock
) -> None:
    """Spain's feed down, asked beside that of France near the border, and Météo-France silent for three hours: a red warning only
    MeteoAlarm has is told."""
    service, source = france
    upstream.feeds["spain"] = 503
    await service.for_point(*BIARRITZ)
    source.map = 503
    for _ in range(3):
        await service.for_country("ES")
        sim_clock.advance(1)
    sim_clock.advance(3 * HOUR + 60)
    for _ in range(3):  # the feed of Spain is asked again, and fails again, before that of France is needed
        await service.for_country("ES")
    red = atom_entry("a", level="Red", kind="Thunderstorm", code="FR615", name="Pyrénées-Atlantiques")
    upstream.feeds["france"] = atom_feed(red)
    answer = await service.for_point(*BIARRITZ)
    assert {c.country: c.status for c in answer.coverage if c.source == "meteoalarm"} == {"FR": "ok"}
    assert ("meteoalarm", SeverityLevel.RED) in {(v.source, v.level) for v in answer.vigilances}
