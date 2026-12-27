"""SMHI: the impact-based weather warnings and messages of Sweden, read from the document recorded on 2026-11-30 (``tests/fixtures/smhi``).

Nothing reaches the network.
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.attribution import credit_text
from app.collectors.smhi import PHENOMENA, WARNINGS_URL, SMHICollector, derive_level, derive_phenomenon, parse_warnings
from app.models.schemas import SeverityLevel
from app.models.vigilance import VigilanceCountry, VigilancePhenomenon
from app.services.vigilance import VigilanceService
from tests.helpers import SimClock
from tests.vigilance_upstream import Upstream, make_service, renewed

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "smhi"
RECORDED = 1_796_037_420  # 2026-11-30T11:17:00Z, when the document was downloaded
OSTERSUND, LULEA, MALMO, STOCKHOLM = (63.18, 14.64), (65.58, 22.15), (55.60, 13.0), (59.33, 18.07)
ETAG = 'W/"15597-ycj+mhs193+4y45OE3VzRRf7XHk"'
LAST_MODIFIED = "Mon, 30 Nov 2026 11:17:12 GMT"


def recorded() -> list[dict[str, Any]]:
    return json.loads((FIXTURES / "warning-2026-11-30.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def area(document: Any, area_id: int) -> Any:
    [found] = [v for v in document.vigilances if v.id.endswith(f":{area_id}")]
    return found


# ------------------------------------------------------------------------------------------------------------------ the document


def test_the_recorded_document_is_read_whole() -> None:
    document = parse_warnings(recorded())
    assert (document.warnings, len(document.vigilances), document.skipped) == (11, 15, 0)
    assert all(v.area.has_polygon and v.country == "SE" and v.source == "smhi" for v in document.vigilances)
    assert all(v.attribution == credit_text("smhi_warnings") for v in document.vigilances)


def test_a_black_ice_warning_keeps_smhis_words_in_swedish_and_english() -> None:
    ice = area(parse_warnings(recorded()), 10830)
    assert (ice.id, ice.identifier, ice.issuer) == ("smhi:3406:10830", "3406:10830", "SMHI")
    assert (ice.level, ice.level_original, ice.phenomenon, ice.phenomenon_original, ice.event) == (
        SeverityLevel.YELLOW,
        "YELLOW",
        VigilancePhenomenon.SNOW_ICE,
        "BLACK_ICE",
        "Black ice",
    )
    assert ice.derived == ["level", "phenomenon"]
    assert ice.area.description == "Northwesternmost Svealand and parts of southern Norrland"
    swedish, english = ice.texts
    assert (swedish.language, swedish.headline, english.headline) == ("sv", "Plötslig ishalka", "Black ice")
    assert swedish.description is not None and swedish.description.startswith("Måndag kväll och natt till tisdag regn som fryser")
    assert swedish.instruction is not None and swedish.instruction.startswith("Kör försiktigt")
    assert [p.name for p in swedish.parameters] == ["Vad händer?", "Kommentar", "Var?"]  # the other texts, under SMHI's titles
    assert [p.name for p in english.parameters] == ["What happens?", "Comments", "Where?"]
    assert ice.sent_utc == 1_796_029_449  # published 09:04:09.830Z
    assert ice.expires_utc == 1_796_104_800  # 2026-12-01T06:00:00.119Z


def test_a_message_is_served_with_no_level_and_no_end() -> None:
    shortage = area(parse_warnings(recorded()), 9873)  # the risk of water shortage in Skåne, since April
    assert (shortage.level, shortage.level_original) == (None, "MESSAGE")
    assert (shortage.phenomenon, shortage.phenomenon_original) == (VigilancePhenomenon.OTHER, "WATER_SHORTAGE")
    assert shortage.derived == ["phenomenon"] and shortage.expires_utc is None
    assert shortage.area.description == "Skåne län"  # no English name in the document: the Swedish one


def test_every_event_and_level_of_smhis_lists_is_in_the_tables() -> None:
    events = json.loads((FIXTURES / "events-2026-11-30.json").read_text(encoding="utf-8"))["events"]
    assert {e["code"] for e in events} == set(PHENOMENA)
    levels = json.loads((FIXTURES / "warninglevels-2026-11-30.json").read_text(encoding="utf-8"))["warningLevels"]
    assert {level["code"]: derive_level(level["code"]) for level in levels} == {
        "RED": SeverityLevel.RED,
        "YELLOW": SeverityLevel.YELLOW,
        "ORANGE": SeverityLevel.ORANGE,
        "MESSAGE": None,
    }
    assert derive_phenomenon("SOMETHING_NEW") is VigilancePhenomenon.OTHER and derive_phenomenon(None) is None


def test_an_area_without_id_is_skipped_and_what_is_not_a_list_raises() -> None:
    payload = copy.deepcopy(recorded())
    payload[0]["warningAreas"][0].pop("id")
    assert parse_warnings(payload).skipped == 1
    with pytest.raises(ValueError):
        parse_warnings({"warnings": []})


# ------------------------------------------------------------------------------------------------------------------ the collector


class Server:
    """SMHI's server as it answered on 2026-11-30: the document with its validators, ``304`` to a request that carries them."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.status: Optional[int] = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status is not None:
            return httpx.Response(self.status)
        if str(request.url) != WARNINGS_URL:
            return httpx.Response(404)
        if request.headers.get("If-None-Match") == ETAG:
            return httpx.Response(304, headers={"ETag": ETAG, "Last-Modified": LAST_MODIFIED})
        return httpx.Response(200, json=recorded(), headers={"ETag": ETAG, "Last-Modified": LAST_MODIFIED})


def collector_on(server: Callable[[httpx.Request], httpx.Response]) -> SMHICollector:
    return SMHICollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)))


def test_the_document_is_asked_again_only_conditionally_every_five_minutes(sim_clock: SimClock) -> None:
    server = Server()
    collector = collector_on(server)

    async def day() -> None:
        for _ in range(3600 // 90):
            assert len((await collector.fetch_warnings()).value.vigilances) == 15
            sim_clock.advance(90)

    asyncio.run(day())
    assert 1 < len(server.requests) <= 12  # one an hour's worth of 5-minute cache lifetimes, at most
    first, *others = server.requests
    assert "If-None-Match" not in first.headers
    assert all(r.headers.get("If-None-Match") == ETAG and r.headers.get("If-Modified-Since") == LAST_MODIFIED for r in others)


def test_the_recorded_headers_are_the_ones_the_collector_relies_on() -> None:
    headers = (FIXTURES / "warning-2026-11-30.headers.txt").read_text(encoding="utf-8")
    assert f"ETag: {ETAG}" in headers and f"Last-Modified: {LAST_MODIFIED}" in headers


# ------------------------------------------------------------------------------------------------------------------ the service


@pytest.fixture
def upstream() -> Upstream:
    upstream = Upstream()
    upstream.feeds["sweden"] = (Path(__file__).resolve().parent / "fixtures" / "meteoalarm" / "atom_empty.xml").read_bytes()
    return upstream


def smhi_service(upstream: Upstream, server: Server) -> VigilanceService:
    service = make_service(upstream)
    service.smhi = collector_on(server)
    return service


async def test_sweden_is_answered_by_smhi_and_meteoalarm_is_not_asked(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(RECORDED - SimClock.EPOCH)
    service = smhi_service(upstream, Server())
    ostersund = await service.for_point(*OSTERSUND)
    assert [(c.source, c.status) for c in ostersund.coverage] == [("smhi", "ok")]
    assert [v.id for v in ostersund.vigilances] == ["smhi:3406:10830"]
    assert ostersund.attribution == credit_text("smhi_warnings")
    assert [v.id for v in (await service.for_point(*LULEA)).vigilances] == ["smhi:3406:10836"]
    assert [v.phenomenon_original for v in (await service.for_point(*MALMO)).vigilances] == ["WATER_SHORTAGE"]
    assert (await service.for_point(*STOCKHOLM)).vigilances == []
    assert upstream.feed_requests == []  # one country, one issuer
    [sweden] = [c for c in service.countries_listing() if c.country == "SE"]
    assert isinstance(sweden, VigilanceCountry) and (sweden.sources, sweden.licence_verified) == (["smhi"], True)


async def test_meteoalarm_stands_in_when_smhi_gives_no_answer(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(RECORDED - SimClock.EPOCH)
    server = Server()
    server.status = 503
    upstream.feeds["sweden"] = renewed("sweden", RECORDED)
    answer = await smhi_service(upstream, server).for_country("SE")
    assert [(c.source, c.status) for c in answer.coverage] == [("smhi", "unavailable"), ("meteoalarm", "ok")]
    assert "Used because the national service gave no answer" in (answer.coverage[1].note or "")
    assert upstream.feed_requests == ["sweden"]
