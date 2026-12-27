"""GeoSphere Austria: the warnings of Austria, read from the answers recorded on 2026-11-30 (``tests/fixtures/geosphere``).

Nothing reaches the network.
"""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest
from shapely.geometry import Point

from app.attribution import credit_text
from app.collectors.geosphere import (
    COORDS_URL,
    EVENT_NAMES,
    LEVELS,
    MAX_LOOKUPS,
    PHENOMENA,
    THUNDERSTORMS_URL,
    WARNSTATUS_URL,
    GeoSphereCollector,
    derive_level,
    derive_phenomenon,
    parse_create,
    parse_thunderstorms,
    parse_warnstatus,
    warning_key,
)
from app.models.schemas import SeverityLevel
from app.models.vigilance import VigilanceCountry, VigilancePhenomenon
from tests.helpers import SimClock
from tests.vigilance_upstream import Upstream, make_service, renewed

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "geosphere"
RECORDED = 1_796_040_780  # 2026-11-30T12:13:00Z, when the answers were recorded
WIEN, NEUBERG, INNSBRUCK, LINZ = (48.21, 16.37), (47.66, 15.53), (47.26, 11.39), (48.31, 14.29)
WARNID = "w20c202611300v31"
# The example of ``getGewitterAuto`` in the specification (no automated thunderstorm warning was in force on 2026-11-30).
SPEC_THUNDERSTORM = {"type": "Feature", "geometry": {"type": "MultiPoint", "coordinates": [[164746, 341580]]}, "properties": {"gemeinde": "1234", "intensitaet": 1}}


def fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def collection(*features: dict[str, Any]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": list(features)}


# ------------------------------------------------------------------------------------------------------------------ the answers


def test_the_recorded_warning_is_read_with_its_outline_in_wgs84() -> None:
    warnings, skipped = parse_warnstatus(fixture("warnstatus-2026-11-30.json"))
    assert skipped == 0
    [cold] = warnings
    assert (cold.warnid, cold.key, cold.wtype, cold.wlevel) == (WARNID, (20, 202611300, 31), 7, 1)
    assert (cold.start, cold.end) == (1_796_166_000, 1_796_252_340)  # 2026-12-02 00:00 and 23:59 in Vienna
    assert cold.shape is not None and cold.shape.geom_type == "MultiPolygon"
    west, south, east, north = cold.shape.bounds
    assert 12.6 < west < 12.7 and 46.3 < south < 46.4 and 17.1 < east < 17.2 and 49.0 < north < 49.1  # Austria, in degrees
    for lat, lon in (WIEN, NEUBERG):
        assert cold.shape.contains(Point(lon, lat))  # Vienna, Styria: in the warning
    for lat, lon in (INNSBRUCK, LINZ):
        assert not cold.shape.contains(Point(lon, lat))  # Tyrol, Upper Austria: not


def test_a_feature_that_cannot_be_read_is_skipped_and_what_is_not_a_collection_raises() -> None:
    payload = fixture("warnstatus-2026-11-30.json")
    broken = [copy.deepcopy(payload["features"][0]) for _ in range(3)]
    broken[0]["properties"].pop("wlevel")
    broken[1]["geometry"]["coordinates"] = [[[[16.37, 48.21], [16.38, 48.21], [16.38, 48.22], [16.37, 48.21]]]]  # degrees
    broken[2]["properties"]["warnid"] = ""
    warnings, skipped = parse_warnstatus(collection(*payload["features"], *broken))
    assert (len(warnings), skipped) == (1, 3)
    with pytest.raises(ValueError):
        parse_warnstatus({"features": []})
    with pytest.raises(ValueError):
        parse_thunderstorms([])


def test_the_tables_follow_the_specification() -> None:
    assert LEVELS == {1: SeverityLevel.YELLOW, 2: SeverityLevel.ORANGE, 3: SeverityLevel.RED}  # "1=yellow, 2=orange, 3=red"
    assert set(PHENOMENA) == set(EVENT_NAMES) == set(range(1, 8))  # "1=storm ... 7=cold"
    assert derive_level(4) is None and derive_level(None) is None
    assert derive_phenomenon(8) is VigilancePhenomenon.OTHER and derive_phenomenon(None) is None
    assert warning_key("w4147c0v2") == (4147, 0, 2) and warning_key("4147") is None
    assert parse_create("2026-11-30 08:00:00+00") == 1_796_025_600 and parse_create("2026-11-30 08:00:00") is None


def test_the_example_thunderstorm_of_the_specification_is_read() -> None:
    [storm], skipped = parse_thunderstorms(collection(SPEC_THUNDERSTORM))
    assert (storm.municipality, storm.intensity, skipped) == ("1234", 1, 0)
    assert storm.point is not None and 9.5 < storm.point[0] < 10.5 and 46.9 < storm.point[1] < 47.6  # Vorarlberg
    [named], _ = parse_thunderstorms(collection({**SPEC_THUNDERSTORM, "properties": {"gemeindenr": "62144", "intensitaet": 2}}))
    assert (named.municipality, named.intensity) == ("62144", 2)
    assert parse_thunderstorms(collection({"type": "Feature", "geometry": None, "properties": {"intensitaet": 1}}))[1] == 1


# ------------------------------------------------------------------------------------------------------------------ the collector


class Server:
    """GeoSphere's Warn API as it answered on 2026-11-30 (``thunderstorms`` and ``status`` change it for a test)."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.thunderstorms: dict[str, Any] = fixture("gewitterauto-2026-11-30.json")
        self.status: Optional[int] = None
        self.coords_status: Optional[int] = None

    def asked(self, url: str) -> list[httpx.Request]:
        return [r for r in self.requests if str(r.url).split("?")[0] == url]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status is not None:
            return httpx.Response(self.status)
        url = str(request.url).split("?")[0]
        if url == WARNSTATUS_URL:
            return httpx.Response(200, json=fixture("warnstatus-2026-11-30.json"))
        if url == THUNDERSTORMS_URL:
            return httpx.Response(200, json=self.thunderstorms)
        if url == COORDS_URL:
            if self.coords_status is not None:
                return httpx.Response(self.coords_status, json=fixture("coords-outside-2026-11-30.json"))
            return httpx.Response(200, json=fixture(f"coords-{request.url.params['lang']}-2026-11-30.json"))
        return httpx.Response(404)


def collector_on(server: Server) -> GeoSphereCollector:
    return GeoSphereCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)))


def test_the_warning_gets_geospheres_words_in_german_and_english(sim_clock: SimClock) -> None:
    server = Server()
    warnings = asyncio.run(collector_on(server).fetch_warnings()).value
    assert (warnings.warnings, warnings.thunderstorms, warnings.skipped, warnings.without_words) == (1, 0, 0, 0)
    [cold] = warnings.vigilances
    assert (cold.id, cold.identifier, cold.source, cold.country, cold.issuer) == (
        f"geosphere:{WARNID}",
        WARNID,
        "geosphere",
        "AT",
        "GeoSphere Austria",
    )
    assert (cold.level, cold.level_original, cold.phenomenon, cold.phenomenon_original) == (
        SeverityLevel.YELLOW,
        "1",
        VigilancePhenomenon.COLD,
        "7",
    )
    assert cold.event == "Cold Stress" and cold.derived == ["level", "phenomenon"]
    assert (cold.onset_utc, cold.expires_utc, cold.sent_utc) == (1_796_166_000, 1_796_252_340, 1_796_025_600)
    assert cold.attribution == credit_text("geosphere_warnings")
    assert cold.area.has_polygon and cold.area.geocodes == [] and cold.area.description is None
    german, english = cold.texts
    assert (german.language, german.event, german.headline) == ("de", "Kälte", None)
    assert german.description == "Es ist mit erhöhter Kältebelastung zu rechnen."
    assert english.description == "Enhanced cold stress can be expected."
    assert german.instruction is None and german.parameters == []  # the empty texts of that day are not invented
    lookups = server.asked(COORDS_URL)
    assert [r.url.params["lang"] for r in lookups] == ["de", "en"]
    point = Point(float(lookups[0].url.params["lon"]), float(lookups[0].url.params["lat"]))
    assert cold.shape is not None and cold.shape.contains(point)  # asked at a point inside the warning


def test_the_words_are_asked_once_per_version_and_the_answers_every_five_minutes(sim_clock: SimClock) -> None:
    server = Server()
    collector = collector_on(server)

    async def hour() -> None:
        for _ in range(3600 // 90):
            assert len((await collector.fetch_warnings()).value.vigilances) == 1
            sim_clock.advance(90)

    asyncio.run(hour())
    assert 1 < len(server.asked(WARNSTATUS_URL)) <= 12 and len(server.asked(WARNSTATUS_URL)) == len(server.asked(THUNDERSTORMS_URL))
    assert len(server.asked(COORDS_URL)) == 2


def test_words_that_could_not_be_read_are_asked_again_and_said(sim_clock: SimClock) -> None:
    server = Server()
    server.coords_status = 404
    collector = collector_on(server)
    first = asyncio.run(collector.fetch_warnings()).value
    assert first.without_words == 1 and first.vigilances[0].texts == [] and first.vigilances[0].sent_utc is None
    server.coords_status = None
    sim_clock.advance(301)
    again = asyncio.run(collector.fetch_warnings()).value
    assert again.without_words == 0 and len(again.vigilances[0].texts) == 2


def test_an_automated_thunderstorm_warning_gets_the_outline_and_name_of_its_municipality(sim_clock: SimClock) -> None:
    server = Server()
    server.thunderstorms = collection({**SPEC_THUNDERSTORM, "properties": {"gemeindenr": "62144", "intensitaet": 2}})
    warnings = asyncio.run(collector_on(server).fetch_warnings()).value
    assert (warnings.thunderstorms, warnings.without_outline) == (1, 0)
    storm = next(v for v in warnings.vigilances if v.identifier.startswith("gewitterauto:"))
    assert (storm.id, storm.level, storm.level_original, storm.phenomenon, storm.phenomenon_original) == (
        "geosphere:gewitterauto:62144",
        None,  # no documented level
        "2",
        VigilancePhenomenon.THUNDERSTORM,
        None,
    )
    assert storm.derived == ["phenomenon"] and storm.event == "Thunderstorm"
    assert (storm.onset_utc, storm.expires_utc, storm.texts) == (None, None, [])  # the feed gives no time and no text
    assert storm.area.description == "Neuberg an der Mürz" and [(g.scheme, g.value) for g in storm.area.geocodes] == [("gemeindenr", "62144")]
    assert storm.shape is not None and storm.shape.contains(Point(NEUBERG[1], NEUBERG[0]))


def test_an_outline_of_another_municipality_is_not_claimed(sim_clock: SimClock) -> None:
    server = Server()
    server.thunderstorms = collection(SPEC_THUNDERSTORM)  # municipality 1234; the recorded lookup answers 62144
    warnings = asyncio.run(collector_on(server).fetch_warnings()).value
    storm = next(v for v in warnings.vigilances if v.identifier == "gewitterauto:1234")
    assert storm.shape is None and storm.area.description is None and warnings.without_outline == 1


def test_the_lookups_of_one_refresh_are_capped(sim_clock: SimClock) -> None:
    server = Server()
    storms = []
    for number in range(40):
        storm = copy.deepcopy(SPEC_THUNDERSTORM)
        storm["properties"] = {"gemeindenr": str(10000 + number), "intensitaet": 1}
        storms.append(storm)
    server.thunderstorms = collection(*storms)
    collector = collector_on(server)
    first = asyncio.run(collector.fetch_warnings()).value
    assert len(server.asked(COORDS_URL)) == MAX_LOOKUPS  # 2 for the words of the warning, then 28 municipalities
    assert (first.thunderstorms, first.without_outline) == (40, 40)  # none of them is 62144, the recorded answer
    sim_clock.advance(301)
    asyncio.run(collector.fetch_warnings())
    assert len(server.asked(COORDS_URL)) == MAX_LOOKUPS + 12  # the 12 left, each municipality once


# ------------------------------------------------------------------------------------------------------------------ the service


@pytest.fixture
def upstream() -> Upstream:
    upstream = Upstream()
    upstream.feeds["austria"] = (Path(__file__).resolve().parent / "fixtures" / "meteoalarm" / "atom_empty.xml").read_bytes()
    return upstream


async def test_austria_is_answered_by_geosphere_and_meteoalarm_is_not_asked(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(RECORDED - SimClock.EPOCH)
    service = make_service(upstream)
    service.geosphere = collector_on(Server())
    wien = await service.for_point(*WIEN)
    assert [(c.source, c.status) for c in wien.coverage] == [("geosphere", "ok")]
    assert [v.id for v in wien.vigilances] == [f"geosphere:{WARNID}"]
    assert wien.attribution == credit_text("geosphere_warnings")
    assert (await service.for_point(*INNSBRUCK)).vigilances == []
    assert upstream.feed_requests == []  # one country, one issuer
    [austria] = [c for c in service.countries_listing() if c.country == "AT"]
    assert isinstance(austria, VigilanceCountry) and (austria.sources, austria.licence_verified) == (["geosphere"], True)


async def test_meteoalarm_stands_in_when_geosphere_gives_no_answer(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(RECORDED - SimClock.EPOCH)
    server = Server()
    server.status = 503
    service = make_service(upstream)
    service.geosphere = collector_on(server)
    upstream.feeds["austria"] = renewed("austria", RECORDED)
    answer = await service.for_country("AT")
    assert [(c.source, c.status) for c in answer.coverage] == [("geosphere", "unavailable"), ("meteoalarm", "ok")]
    assert "Used because the national service gave no answer" in (answer.coverage[1].note or "")
    assert upstream.feed_requests == ["austria"]


async def test_the_answer_says_what_is_not_read_yet(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(RECORDED - SimClock.EPOCH)
    server = Server()
    server.coords_status = 404
    server.thunderstorms = collection(SPEC_THUNDERSTORM)
    service = make_service(upstream)
    service.geosphere = collector_on(server)
    answer = await service.for_country("AT")
    note = answer.coverage[0].note or ""
    assert "1 warnings are served without their words" in note
    assert "1 automated thunderstorm warnings are served without the outline of their municipality" in note
