"""Offline tests for NVE's avalanche warnings (Norway and Svalbard, varsom.no) as the fourth avalanche source."""
from __future__ import annotations

import copy
import gzip
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.avalanches import resolve_avalanche_coverage
from app.collectors.base import CollectorUnavailableError
from app.collectors.nve_avalanche import (
    NVE_API_BASE,
    NVE_ATTRIBUTION,
    NVE_PROBLEMS,
    NVE_WEB_URL,
    NVEAvalancheCollector,
    aspects_of,
    elevation_of,
    get_nve_index,
    norwegian_date,
    nve_region_number,
    parse_nve_warning,
    parse_nve_warnings,
    warnings_url,
)
from app.models.avalanches import AvalancheElevation, AvalancheRegion
from app.models.schemas import SeverityLevel
from tests.conftest import World
from tests.helpers import SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "avalanches"
WINTER = gzip.decompress((FIXTURES / "nve_warnings_en_2026-03-10.json.gz").read_bytes())
OFF_SEASON = gzip.decompress((FIXTURES / "nve_warnings_en_2026-11-30.json.gz").read_bytes())

# 2026-03-10 12:00 UTC: the first day of the winter recording, its warnings in force (written on 9 March at 15:34 Norwegian time).
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
NEXT_DAY = datetime(2026, 3, 11, 12, 0, tzinfo=timezone.utc)
OFF_SEASON_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)

LYNGSEIDET = (69.576, 20.217)  # 3010 Lyngen (A)
NARVIK = (68.4385, 17.4273)  # 3015 Ofoten (A), level 3 on 2026-03-10
STRYN = (61.904, 6.716)  # 3027 Indre Fjordane (A)
LONGYEARBYEN = (78.2232, 15.6267)  # 3003 Nordenskiöld Land (A), Svalbard
OSLO = (59.9139, 10.7522)  # 3045 Oslo (B)
ABISKO = (68.35, 18.83)  # Sweden, 0.16 degree from Indre Troms
CHAMONIX = (45.9237, 6.8694)
DAVOS = (46.8043, 9.8374)
PARIS = (48.8566, 2.3522)


def _set_now(sim_clock: SimClock, when: datetime) -> None:
    sim_clock.now = when.timestamp() - SimClock.EPOCH


def _winter() -> list[dict[str, Any]]:
    return json.loads(WINTER)


def _item(region_id: int, day: str = "2026-03-10") -> dict[str, Any]:
    return copy.deepcopy(next(x for x in _winter() if x["RegionId"] == region_id and x["ValidFrom"].startswith(day)))


# --------------------------------------------------------------------------------------------------------------------- parser


def test_lyngen_warning_is_normalised_in_nve_words() -> None:
    feed = parse_nve_warnings(_winter(), NOW)
    [b] = [b for b in feed.match_region("NO-3010") if b.valid_from and b.valid_from.date() == date(2026, 3, 9)]
    assert (b.bulletin_id, b.source, b.lang) == ("454300", "nve_avalanche", "en")
    # Norwegian time, UTC+1 in March: the CAP version of this warning says 2026-03-09T15:34:29+01:00 and 2026-03-10T00:00:00+01:00.
    assert b.publication_time == datetime(2026, 3, 9, 14, 34, 29, 570000, tzinfo=timezone.utc)
    assert b.valid_from == datetime(2026, 3, 9, 23, 0, tzinfo=timezone.utc)
    assert b.valid_until == datetime(2026, 3, 10, 22, 59, 59, tzinfo=timezone.utc)
    assert b.next_update == datetime(2026, 3, 11, 15, 0, tzinfo=timezone.utc)
    assert (b.max_danger_level, b.max_danger_label, b.is_expired) == (2, "moderate", False)
    assert b.regions == [AvalancheRegion(region_id="NO-3010", name="Lyngen")]
    assert [(r.main_value, r.level, r.elevation) for r in b.danger_ratings] == [("moderate", 2, None)]

    wind, persistent = b.avalanche_problems
    assert (wind.problem_type, wind.danger_level, wind.danger_rating_value) == ("wind_slab", 2, "moderate")
    assert wind.aspects == ["N", "NE", "E", "SE", "S"]  # "11111000"; the text says sheltered east- and north-facing terrain
    assert wind.elevation == AvalancheElevation(lower_bound=500)  # fill 1: "over ca. 500 moh" in the text
    assert (wind.avalanche_size, wind.avalanche_type) == (2, "slab")
    assert wind.comment == "You can easily trigger avalanches on some steep slopes. Avalanches can get large enough to bury or even kill you (size 2)."
    assert persistent.problem_type == "persistent_weak_layers" and len(persistent.aspects) == 8 and persistent.avalanche_size == 3

    # The main message is in English; the long text of the danger stays in Norwegian, as NVE wrote it.
    assert b.avalanche_activity_highlights is not None and b.avalanche_activity_highlights.startswith("It’s possible to trigger avalanches")
    assert b.avalanche_activity_comment is not None and b.avalanche_activity_comment.startswith("Det er mogleg å løyse ut skred")
    assert b.snowpack_comment is not None and b.snowpack_comment.startswith("Det har vore ei mild og vindfull helg")
    assert b.advice[0].startswith("Avoid terrain steeper than 30 degrees") and len(b.advice) == 3
    assert b.mountain_weather == [
        "2-4 mm precipitation.",
        "Rain up to 200 m a.s.l.",
        "Strong breeze from west, changing to breeze from the southwest Tuesday night.",
        "-11 °C to 0 °C at 1100 m a.s.l.",
    ]
    assert b.bulletin_url == NVE_WEB_URL and b.attribution == NVE_ATTRIBUTION
    assert "Varsler fra Snøskredvarslingen i Norge og www.varsom.no" in NVE_ATTRIBUTION and "NLOD" in NVE_ATTRIBUTION


def test_every_region_is_named_and_an_entry_without_a_warning_is_no_bulletin() -> None:
    feed = parse_nve_warnings(_winter(), NOW)
    assert len(feed.regions_in_answer) == 46 and "NO-3045" in feed.regions_in_answer
    # The 24 A regions have a warning each day; the 22 B regions answer RegId 0 and level 0 ("not assessed").
    assert len(feed.bulletins) == 48 and feed.match_region("NO-3045") == []
    off = parse_nve_warnings(json.loads(OFF_SEASON), OFF_SEASON_NOW)
    assert off.bulletins == () and len(off.regions_in_answer) == 46


def test_the_heights_of_the_fills_seen_in_real_warnings() -> None:
    feed = parse_nve_warnings(_winter(), NOW)
    [svartisen] = [b for b in feed.match_region("NO-3017") if b.bulletin_id == "454307"]
    wet = next(p for p in svartisen.avalanche_problems if p.problem_type == "wet_snow")
    assert wet.elevation == AvalancheElevation(upper_bound=700)  # fill 2: below the height
    [fjordane] = [b for b in feed.match_region("NO-3027") if b.bulletin_id == "454311"]
    wet = next(p for p in fjordane.avalanche_problems if p.problem_type == "wet_snow")
    assert wet.elevation == AvalancheElevation(lower_bound=700, upper_bound=1100)  # fill 4: between ExposedHeight2 and ExposedHeight1


def test_heights_and_aspects_are_read_only_as_checked() -> None:
    assert elevation_of(1, 500, 500) == AvalancheElevation(lower_bound=500)
    assert elevation_of(2, 600, 600) == AvalancheElevation(upper_bound=600)
    assert elevation_of(4, 600, 300) == AvalancheElevation(lower_bound=300, upper_bound=600)
    assert elevation_of(4, 300, 600) is None  # not the order seen
    assert elevation_of(3, 900, 400) is None  # never seen in a warning: no height
    assert elevation_of(0, 500, 500) is None and elevation_of(1, None, None) is None
    assert aspects_of("11000111") == ["N", "NE", "SW", "W", "NW"]
    assert aspects_of("00000000") == []
    for bad in ("1111100", "111110001", "1111100x", None, 11111000):
        assert aspects_of(bad) == []


def test_problem_types_levels_and_the_emergency_text() -> None:
    assert set(NVE_PROBLEMS.values()) == {"new_snow", "wind_slab", "persistent_weak_layers", "wet_snow", "gliding_snow"}
    item = _item(3010)
    item["AvalancheProblems"][0]["AvalancheProblemTypeId"] = 0  # "not given"
    item["AvalancheProblems"][1]["AvalancheProblemTypeId"] = 99  # unknown
    item["EmergencyWarning"] = "Large natural avalanches"
    b = parse_nve_warning(item, NOW)
    assert b is not None and b.avalanche_problems == []
    assert b.avalanche_activity_highlights is not None and b.avalanche_activity_highlights.endswith("\n\nLarge natural avalanches")
    # Level 0 ("not assessed") is no level.
    item["DangerLevel"] = "0"
    b = parse_nve_warning(item, NOW)
    assert b is not None and (b.max_danger_level, b.max_danger_label, b.danger_ratings) == (None, None, [])
    # No validity, no region or RegId 0: not a warning.
    for key, value in (("ValidTo", None), ("RegionId", None), ("RegId", 0)):
        broken = _item(3010)
        broken[key] = value
        assert parse_nve_warning(broken, NOW) is None


def test_a_changed_answer_is_refused() -> None:
    with pytest.raises(ValueError):
        parse_nve_warnings({"unexpected": "format"}, NOW)
    with pytest.raises(ValueError):
        parse_nve_warnings([{"RegId": 1}], NOW)
    assert parse_nve_warnings([], NOW).regions_in_answer == frozenset()


def test_the_norwegian_date_follows_the_european_summer_time_rule() -> None:
    assert norwegian_date(datetime(2026, 3, 10, 22, 59, tzinfo=timezone.utc)) == date(2026, 3, 10)
    assert norwegian_date(datetime(2026, 3, 10, 23, 0, tzinfo=timezone.utc)) == date(2026, 3, 11)  # UTC+1
    assert norwegian_date(datetime(2026, 7, 10, 21, 59, tzinfo=timezone.utc)) == date(2026, 7, 10)
    assert norwegian_date(datetime(2026, 7, 10, 22, 0, tzinfo=timezone.utc)) == date(2026, 7, 11)  # UTC+2
    assert warnings_url(date(2026, 3, 10)) == f"{NVE_API_BASE}/Warning/All/2/2026-03-10/2026-03-11"


# ------------------------------------------------------------------------------------------------------------------ coverage


def test_the_regions_are_found_offline() -> None:
    index = get_nve_index()
    assert len(index.ids()) == 46
    assert index.kind_of("NO-3010") == "A" and index.kind_of("NO-3045") == "B" and index.kind_of("FR-BRA-3") is None
    assert resolve_avalanche_coverage(*LYNGSEIDET) == ("nve_avalanche", [AvalancheRegion(region_id="NO-3010", name="Lyngen")])
    assert resolve_avalanche_coverage(*LONGYEARBYEN)[1] == [AvalancheRegion(region_id="NO-3003", name="Nordenskiöld Land")]
    assert resolve_avalanche_coverage(*OSLO)[1][0].region_id == "NO-3045"
    assert resolve_avalanche_coverage(*STRYN)[1][0].region_id == "NO-3027"
    assert nve_region_number("NO-3015") == 3015 and nve_region_number("CH-3311") is None and nve_region_number("NO-x") is None


def test_the_other_sources_keep_their_territory_and_sweden_is_outside() -> None:
    assert resolve_avalanche_coverage(*ABISKO) == (None, [])
    assert resolve_avalanche_coverage(*CHAMONIX)[0] == "meteofrance_bra"
    assert resolve_avalanche_coverage(*DAVOS) == ("slf_avalanche", [])
    assert resolve_avalanche_coverage(*NARVIK, preferred_source="nve")[0] == "nve_avalanche"
    assert resolve_avalanche_coverage(*PARIS, preferred_source="nve") == (None, [])
    assert resolve_avalanche_coverage(*NARVIK, preferred_source="slf") == (None, [])
    assert resolve_avalanche_coverage(*NARVIK, preferred_source="meteofrance") == (None, [])


# ----------------------------------------------------------------------------------------------------------------- collector


def _nve_client(seen: list[httpx.Request], body: bytes = WINTER) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body, headers={"Content-Type": "application/json; charset=utf-8"})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_one_cached_request_for_the_whole_of_norway(sim_clock: SimClock) -> None:
    _set_now(sim_clock, NOW)
    seen: list[httpx.Request] = []
    collector = NVEAvalancheCollector(http_client=_nve_client(seen))
    first = await collector.fetch_feed()
    assert len(first.value.bulletins) == 48
    assert str(seen[0].url) == f"{NVE_API_BASE}/Warning/All/2/2026-03-10/2026-03-11"
    assert seen[0].headers["Accept"] == "application/json"
    await collector.fetch_feed()  # inside the 30 minutes: no new request
    assert len(seen) == 1
    sim_clock.advance(1801)
    await collector.fetch_feed()
    assert len(seen) == 2


# ------------------------------------------------------------------------------------------------------------------ service


def _service(tmp_path: Path, seen: list[httpx.Request], body: bytes = WINTER):  # type: ignore[no-untyped-def]
    return make_service(tmp_path / "nve.db", nve_avalanche=NVEAvalancheCollector(http_client=_nve_client(seen, body)))


@pytest.mark.asyncio
async def test_narvik_answers_with_the_warning_of_its_region(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, NOW)
    seen: list[httpx.Request] = []
    service = _service(tmp_path, seen)

    res = await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])
    assert (res.status, res.covered_by, res.region_id, res.region_name) == ("active", "nve_avalanche", "NO-3015", "Ofoten")
    assert (res.max_danger_level, res.max_danger_label) == (3, "considerable")
    # The warning in force only: the one of 11 March, already written, is not served yet.
    assert [b.bulletin_id for b in res.bulletins] == ["454305"]
    assert res.attribution == NVE_ATTRIBUTION and "Ofoten" in res.note

    summary = await service.get_avalanche_safe(*NARVIK)
    assert summary is not None
    assert (summary.status, summary.covered_by, summary.region_id, summary.max_danger_level) == ("active", "nve_avalanche", "NO-3015", 3)
    assert summary.problem_types == ["new_snow", "persistent_weak_layers"] and summary.bulletin_url == NVE_WEB_URL
    assert len(seen) == 1  # one request for every region, then the cache


@pytest.mark.asyncio
async def test_a_b_region_without_a_warning_is_confirmed_none(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, NOW)
    service = _service(tmp_path, [])
    res = await service.get_avalanches(lat=OSLO[0], lon=OSLO[1])
    assert (res.status, res.covered_by, res.region_id, res.max_danger_level, res.bulletins) == ("confirmed_none", "nve_avalanche", "NO-3045", None, [])
    assert "type B" in res.note and "level 0" in res.note
    assert (await service.get_avalanche_safe(*OSLO)).status == "confirmed_none"


@pytest.mark.asyncio
async def test_the_next_day_and_the_expired_warning(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, NEXT_DAY)
    service = _service(tmp_path, [])
    res = await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])
    assert [b.bulletin_id for b in res.bulletins] == ["454503"] and res.max_danger_level == 3
    both = await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1], include_expired=True)
    assert [(b.bulletin_id, b.is_expired) for b in both.bulletins] == [("454503", False), ("454305", True)]


@pytest.mark.asyncio
async def test_off_season_every_region_is_confirmed_none(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, OFF_SEASON_NOW)
    service = _service(tmp_path, [], OFF_SEASON)
    res = await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])
    assert (res.status, res.max_danger_level, res.bulletins) == ("confirmed_none", None, [])
    assert "type A" in res.note and res.attribution == NVE_ATTRIBUTION


@pytest.mark.asyncio
async def test_a_region_the_answer_does_not_name_is_unavailable(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, NOW)
    without_ofoten = json.dumps([x for x in _winter() if x["RegionId"] != 3015]).encode("utf-8")
    service = _service(tmp_path, [], without_ofoten)
    res = await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])
    assert (res.status, res.covered_by, res.region_id, res.attribution) == ("unavailable", "nve_avalanche", "NO-3015", None)
    assert "out of date" in res.note
    assert await service.get_avalanche_safe(*NARVIK) is None
    assert (await service.get_avalanches(lat=LYNGSEIDET[0], lon=LYNGSEIDET[1])).status == "active"


@pytest.mark.asyncio
async def test_an_upstream_error_without_cache_is_a_503_error_and_stale_is_flagged(tmp_path: Path, sim_clock: SimClock) -> None:
    _set_now(sim_clock, NOW)
    mode = {"ok": True}

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=WINTER) if mode["ok"] else httpx.Response(502, text="bad gateway")

    collector = NVEAvalancheCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    service = make_service(tmp_path / "err.db", nve_avalanche=collector)
    assert (await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])).stale is False
    mode["ok"] = False
    sim_clock.advance(1900)
    stale = await service.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])
    assert stale.stale is True and stale.status == "active"

    down = make_service(tmp_path / "down.db", nve_avalanche=NVEAvalancheCollector(
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(502)))
    ))
    with pytest.raises(CollectorUnavailableError):
        await down.get_avalanches(lat=NARVIK[0], lon=NARVIK[1])
    assert await down.get_avalanche_safe(*NARVIK) is None


# ----------------------------------------------------------------------------------------------------------------- HTTP route


def test_http_route_and_point_summary(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    _set_now(sim_clock, NOW)
    seen: list[httpx.Request] = []
    monkeypatch.setattr(world.aggregator, "nve_avalanche", NVEAvalancheCollector(http_client=_nve_client(seen)))

    r = world.client.get(f"/v1/avalanches?lat={LYNGSEIDET[0]}&lon={LYNGSEIDET[1]}")
    assert r.status_code == 200
    body = r.json()
    assert (body["status"], body["covered_by"], body["region_id"], body["region_name"]) == ("active", "nve_avalanche", "NO-3010", "Lyngen")
    bulletin = body["bulletins"][0]
    assert bulletin["avalanche_problems"][0]["aspects"] == ["N", "NE", "E", "SE", "S"]
    assert bulletin["avalanche_problems"][0]["elevation"] == {"lower_bound": 500, "upper_bound": None}
    assert len(bulletin["advice"]) == 3 and bulletin["mountain_weather"][0] == "2-4 mm precipitation."

    forced = world.client.get(f"/v1/avalanches?lat={NARVIK[0]}&lon={NARVIK[1]}&source=nve")
    assert forced.status_code == 200 and forced.json()["region_id"] == "NO-3015" and forced.json()["max_danger_level"] == 3
    assert world.client.get(f"/v1/avalanches?lat={PARIS[0]}&lon={PARIS[1]}&source=nve").json()["status"] == "outside_coverage"

    point = world.client.get(f"/v1/point?lat={NARVIK[0]}&lon={NARVIK[1]}")
    assert point.status_code == 200
    block = point.json()["avalanche"]
    assert (block["status"], block["covered_by"], block["max_danger_level"], block["region_name"]) == ("active", "nve_avalanche", 3, "Ofoten")
    assert point.json()["local_alert_level"] == SeverityLevel.GREEN.value  # informative only

    health = world.client.get("/v1/health").json()
    assert "nve_avalanche" in {p["provider_id"] for p in health["providers"]}
    assert len(seen) == 1


def test_the_application_of_the_tests_answers_off_season_in_norway(world: World) -> None:
    body = world.client.get(f"/v1/avalanches?lat={NARVIK[0]}&lon={NARVIK[1]}").json()
    assert (body["status"], body["covered_by"], body["bulletins"]) == ("confirmed_none", "nve_avalanche", [])


# ------------------------------------------------------------------------------------------------------------- build tool


def test_the_build_tool_reads_latitude_first_and_writes_a_deterministic_file(tmp_path: Path) -> None:
    from tools import build_nve_regions as tool

    square = "69.0,18.0 69.0,19.0 70.0,19.0 70.0,18.0 69.0,18.0"
    payload = [
        {"Id": 3999, "Name": "Test", "TypeId": 10, "TypeName": "A", "Polygon": [square]},
        {"Id": "x", "Name": "bad id", "Polygon": [square]},
        {"Id": 3998, "Name": "no outline", "Polygon": []},
        {"Id": 3997, "Name": "broken outline", "Polygon": ["69.0,18.0 69.1"]},
    ]
    collection = tool.convert(payload)
    assert [f["properties"] for f in collection["features"]] == [{"id": 3999, "name": "Test", "type": "A"}]
    ring = collection["features"][0]["geometry"]["coordinates"][0]
    assert [18.0, 69.0] in ring and [19.0, 70.0] in ring  # lon, lat
    assert collection["license"].startswith("Norwegian Licence for Open Government Data")
    first, second = tmp_path / "a.gz", tmp_path / "b.gz"
    tool.write_collection(first, collection)
    tool.write_collection(second, collection)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(ValueError):
        tool.convert({"not": "a list"})
