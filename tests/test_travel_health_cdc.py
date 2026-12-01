"""The CDC's Travel Health Notices next to the ECDC (``GET /v1/travel/health``), on the feed recorded on 2026-12-01.

What the CDC's feed holds is relayed in part only: the title as given, the level, the date and the link, never the description
(``app/collectors/health_cdc.py``). These tests pin that, and that the countries are Vigie's.
"""

from __future__ import annotations

import asyncio
import xml.etree.ElementTree as ET

import httpx
import pytest

from app.collectors.health import ECDCHealthCollector
from app.collectors.health_cdc import (
    CDC_FEED,
    LEVEL_WORDS,
    TTL_S,
    CDCNoticesCollector,
    NoticesFeed,
    level_of,
    parse_cdc,
)
from app.services.geoindex import default_countries
from app.services.health import HealthService
from tests import health_samples as samples
from tests.helpers import SimClock


def cdc_collector(host) -> CDCNoticesCollector:  # type: ignore[no-untyped-def]
    return CDCNoticesCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(host)))


def service(cdc_host, ecdc_host=samples.host) -> HealthService:  # type: ignore[no-untyped-def]
    ecdc = ECDCHealthCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(ecdc_host)))
    return HealthService(ecdc, default_countries(), cdc_collector(cdc_host))


def descriptions() -> list[str]:
    """The text of every ``description`` of the items of the recorded feed (the channel's own is not an item's)."""
    root = ET.fromstring(samples.raw(samples.CDC_NOTICES))
    return [(item.findtext("description") or "").strip() for item in root.iter("item")]


# --- the recorded feed -----------------------------------------------------------------------------------------------


def test_each_notice_keeps_its_title_its_level_its_date_and_its_link() -> None:
    items = parse_cdc(samples.raw(samples.CDC_NOTICES))
    assert len(items) == 25
    first = items[0]
    assert first.source == "cdc" and first.kind == "travel_notice"
    assert first.title == "Level 2 - Chikungunya in Honduras"
    assert first.url == "https://wwwnc.cdc.gov/travel/notices/level2/chikungunya-honduras"
    assert first.published_utc == 1795582800  # Wed, 25 Nov 2026 05:00:00 GMT
    assert first.level == 2 and first.level_text == "Practice Enhanced Precautions"
    assert first.derived == ["level"] and first.countries is None
    assert first.attribution.startswith("Source: U.S. Centers for Disease Control and Prevention (CDC)")
    assert all(item.published_utc is not None and item.url.startswith("https://wwwnc.cdc.gov/travel/notices/") for item in items)
    assert [item.published_utc for item in items] == sorted((item.published_utc for item in items), reverse=True)  # newest first


def test_the_levels_are_the_cdcs_own_one_to_four() -> None:
    items = parse_cdc(samples.raw(samples.CDC_NOTICES))
    assert {item.level for item in items} == {1, 2, 3, 4}
    for item in items:
        assert item.title.startswith(f"Level {item.level} - ")
        assert item.level_text == LEVEL_WORDS[item.level]
    four = next(item for item in items if item.level == 4)
    assert four.level_text == "Avoid All Travel"
    assert LEVEL_WORDS == {
        1: "Practice Usual Precautions",
        2: "Practice Enhanced Precautions",
        3: "Reconsider Nonessential Travel",
        4: "Avoid All Travel",
    }


def test_a_title_that_states_no_level_gives_none_never_a_guess() -> None:
    assert level_of("Level 3 - Reconsider Nonessential Travel") == 3
    assert level_of("Level 1 – Global Measles") == 1
    for title in ("Global Measles", "Level 5 - Something", "Level - Something", "Alert Level 2 - Something", "Level 12 - Something"):
        assert level_of(title) is None, title
    feed = b"<rss><channel><item><title>Global Measles</title><link>https://wwwnc.cdc.gov/travel/notices/x</link></item></channel></rss>"
    [item] = parse_cdc(feed)
    assert item.level is None and item.level_text is None and item.derived == [] and item.published_utc is None


def test_an_item_without_a_title_or_a_usable_link_is_skipped_and_a_page_that_is_not_a_feed_raises() -> None:
    feed = (
        b"<rss><channel><item><title>Level 1 - A</title></item>"
        b"<item><title>Level 1 - B</title><link>javascript:alert(1)</link></item>"
        b"<item><link>https://wwwnc.cdc.gov/travel/notices/c</link></item>"
        b"<item><title>Level 1 - D</title><link>https://wwwnc.cdc.gov/travel/notices/d</link></item></channel></rss>"
    )
    assert [item.title for item in parse_cdc(feed)] == ["Level 1 - D"]
    with pytest.raises(ValueError):
        parse_cdc(b"<html><body>maintenance</body></html>")


# --- never the description -------------------------------------------------------------------------------------------


def test_no_description_is_ever_relayed() -> None:
    texts = descriptions()
    assert len(texts) == 25 and all(len(text) > 40 for text in texts)
    items = parse_cdc(samples.raw(samples.CDC_NOTICES))
    assert all(item.summary is None for item in items)
    dumped = " ".join(item.model_dump_json() for item in items)
    for text in texts:
        assert text[:40] not in dumped, text[:40]
    assert "mosquito bites" not in dumped


def test_a_description_made_of_a_marker_stays_out_of_the_whole_answer() -> None:
    marker = "ZZ-THIRD-PARTY-TEXT-ZZ Kenya Honduras"
    feed = (
        "<rss><channel><item><title>Level 2 - Malaria in Panama</title>"
        f"<description><![CDATA[{marker}]]></description>"
        "<link>https://wwwnc.cdc.gov/travel/notices/level2/malaria-panama</link>"
        "<pubDate>Tue, 17 Nov 2026 05:00:00 GMT</pubDate></item></channel></rss>"
    ).encode()
    answer = asyncio.run(service(lambda request: httpx.Response(200, content=feed)).answer())
    cdc = [item for item in answer.items if item.source == "cdc"]
    assert [item.title for item in cdc] == ["Level 2 - Malaria in Panama"]
    assert cdc[0].countries == ["PA"]  # the countries come from the title: the marker names two others, which are not matched
    assert "ZZ-THIRD-PARTY-TEXT-ZZ" not in answer.model_dump_json()


# --- the countries are Vigie's ---------------------------------------------------------------------------------------


def test_the_countries_of_a_notice_are_matched_on_its_title_and_said_to_be_ours() -> None:
    answer = asyncio.run(service(samples.cdc_host).answer())
    cdc = {item.title: item for item in answer.items if item.source == "cdc"}
    assert len(cdc) == 25
    assert all(item.derived == ["level", "countries"] for item in cdc.values())
    assert cdc["Level 2 - Chikungunya in Honduras"].countries == ["HN"]
    assert cdc["Level 2 - Yellow Fever in the Republic of South Sudan"].countries == ["SS"]  # not "Sudan"
    assert cdc["Level 2 - Yellow Fever in Burkina Faso, Côte d’Ivoire, and Ghana"].countries == ["BF", "CI", "GH"]
    assert cdc["Level 1 - Ebola Bundibugyo Virus Disease in Kenya"].countries == ["KE"]
    assert cdc["Level 2 - Global Polio"].countries == []  # no country named: "nothing near", not "not worked out"
    drc = [item for title, item in cdc.items() if "Democratic Republic of the Congo" in title]
    assert drc and all("CD" in item.countries for item in drc)
    kenya = asyncio.run(service(samples.cdc_host).answer("KE"))
    assert [item.title for item in kenya.items if item.source == "cdc"] == ["Level 1 - Ebola Bundibugyo Virus Disease in Kenya"]


# --- the cache and the conditional request ---------------------------------------------------------------------------


class RecordingHost:
    """The recorded CDC host, which keeps the headers of each request; it can be asked to give a validator."""

    def __init__(self, etag: str | None = None) -> None:
        self.etag = etag
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.etag is not None and request.headers.get("If-None-Match") == self.etag:
            return httpx.Response(304, headers={"ETag": self.etag})
        response = samples.cdc_host(request)
        if self.etag is not None:
            response.headers["ETag"] = self.etag
        return response


@pytest.mark.asyncio
async def test_the_feed_is_asked_once_per_ttl_and_without_a_validator_the_request_is_plain(sim_clock: SimClock) -> None:
    host = RecordingHost()
    source = cdc_collector(host)
    first: NoticesFeed = await source.fetch_feed()
    await source.fetch_feed()
    assert len(host.requests) == 1  # served from the cache
    sim_clock.advance(TTL_S + 1)
    second: NoticesFeed = await source.fetch_feed()
    assert len(host.requests) == 2
    assert [str(request.url) for request in host.requests] == [CDC_FEED, CDC_FEED]
    assert all("If-None-Match" not in request.headers and "If-Modified-Since" not in request.headers for request in host.requests)
    assert [item.title for item in second.items] == [item.title for item in first.items]
    assert TTL_S == 6 * 3600  # 4 requests a day


@pytest.mark.asyncio
async def test_a_validator_the_server_gives_is_sent_back_and_a_304_keeps_the_items(sim_clock: SimClock) -> None:
    host = RecordingHost(etag='"abc123"')
    source = cdc_collector(host)
    first: NoticesFeed = await source.fetch_feed()
    sim_clock.advance(TTL_S + 1)
    second: NoticesFeed = await source.fetch_feed()
    assert host.requests[1].headers["If-None-Match"] == '"abc123"'
    assert second.items == first.items and len(second.items) == 25
    sim_clock.advance(TTL_S + 1)
    await source.fetch_feed()  # the validator is kept across a 304
    assert host.requests[2].headers["If-None-Match"] == '"abc123"'


@pytest.mark.asyncio
async def test_an_empty_feed_is_an_error_not_an_empty_answer() -> None:
    source = cdc_collector(lambda request: httpx.Response(200, content=b"<rss><channel></channel></rss>"))
    with pytest.raises(Exception):  # noqa: B017 - the collector's own unavailable error wraps the ValueError
        await source.fetch_feed()


# --- the two agencies are independent --------------------------------------------------------------------------------


def test_the_cdc_down_leaves_the_ecdc_and_says_so() -> None:
    answer = asyncio.run(service(lambda request: httpx.Response(500)).answer())
    assert {item.source for item in answer.items} == {"ecdc"}
    ecdc, _, cdc = answer.agencies
    assert ecdc.state == "ok" and ecdc.items == 30
    assert cdc.read is True and cdc.state == "unavailable" and cdc.items is None


def test_the_ecdc_down_leaves_the_cdc() -> None:
    answer = asyncio.run(service(samples.cdc_host, lambda request: httpx.Response(500)).answer())
    assert {item.source for item in answer.items} == {"cdc"}
    ecdc, _, cdc = answer.agencies
    assert ecdc.state == "unavailable" and cdc.state == "ok" and cdc.items == 25
    assert answer.attribution is None  # the ECDC's credit goes with its items only; the CDC's is on each of its items and on its agency


def test_the_items_of_both_agencies_are_merged_newest_first_and_each_carries_its_credit() -> None:
    answer = asyncio.run(service(samples.cdc_host).answer())
    assert len(answer.items) == 55
    dates = [item.published_utc or 0 for item in answer.items]
    assert dates == sorted(dates, reverse=True)
    assert {item.source for item in answer.items} == {"ecdc", "cdc"}
    assert all(item.attribution.startswith("Source: ") for item in answer.items)
    cdc_agency = answer.agencies[2]
    assert cdc_agency.id == "cdc" and cdc_agency.read and cdc_agency.licence and "never the text" in cdc_agency.licence
