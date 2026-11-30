"""KNMI: the public weather warnings of the Netherlands, read from the snapshots recorded on 2026-11-29 and 30 (``tests/fixtures/knmi``).

The listing and the download address of the Open Data API are written here (**synthetic**, in the shape of the answers seen on
2026-11-30: a real download address is signed and is not recorded); the snapshots are KNMI's own. Nothing reaches the network.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.attribution import credit_text
from app.collectors.base import CollectorUnavailableError
from app.collectors.knmi import (
    FILES_URL,
    KEY_ENV,
    KNMICollector,
    derive_level,
    derive_phenomenon,
    knmi_key_from_env,
    parse_snapshot,
    redact_signed,
)
from app.collectors.meteoalarm import MeteoAlarmCollector
from app.models.schemas import SeverityLevel
from app.models.vigilance import VigilanceCountry, VigilancePhenomenon
from app.services.vigilance import VigilanceService
from tests.helpers import SimClock
from tests.vigilance_upstream import Upstream, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "knmi"
FOG = "public_warnings_2026-11-29T234246359987Z.json"  # a yellow fog warning in force, over most of the country
FOG_OVER = "public_warnings_2026-11-30T024058638696Z.json"  # the same warning, expired ("AllClear"), in its last snapshot
NOTHING = "public_warnings_2026-11-30T094613200388Z.json"  # no warning set at all
KEY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"  # made up, in the shape of a key (low entropy on purpose: the secret scan reads a key-like literal as a leak)
DOWNLOAD_HOST = "download.knmi.example"  # SYNTHETIC: the real address is another host's, signed, and expires
# SYNTHETIC: the query of a signed address, in the shape of the real one (AWS signature version 4), with made-up values
SIGNED = "X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Security-Token=made-up-token&x-user=made-up-user&X-Amz-Signature=made-up-signature"
IN_THE_FOG = 1_795_998_600  # 2026-11-30T00:30:00Z, between the onset (29th, 18:00) and the end (30th, 09:00) of the fog warning
GRONINGEN, AMSTERDAM, MAASTRICHT = (53.219, 6.567), (52.372, 4.900), (50.851, 5.691)  # inside, inside, outside its polygons


def recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))  # type: ignore[no-any-return]


class Platform:
    """The Open Data API (SYNTHETIC listing and address answers) and the download host (the recorded snapshots)."""

    def __init__(self, newest: str = FOG, signed: bool = False) -> None:
        self.newest = newest
        self.signed = signed  # the download address carries a signed query, like the real one
        self.requests: list[httpx.Request] = []
        self.fail: Optional[int] = None
        self.download_fails: Optional[int] = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail is not None:
            return httpx.Response(self.fail, text="boom")
        url = str(request.url)
        if request.url.host == DOWNLOAD_HOST:
            if self.download_fails is not None:
                return httpx.Response(self.download_fails, text=f"no access to {url}")
            return httpx.Response(200, json=recorded(request.url.path.rsplit("/", 1)[-1]))
        if url.startswith(FILES_URL + "/") and url.endswith("/url"):
            name = request.url.path.split("/")[-2]
            address = f"https://{DOWNLOAD_HOST}/{name}" + (f"?{SIGNED}" if self.signed else "")
            return httpx.Response(200, json={"contentType": "application/json", "temporaryDownloadUrl": address})
        if url.startswith(FILES_URL):
            listing = {"isTruncated": True, "resultCount": 1, "maxResults": 1, "files": [{"filename": self.newest, "size": 1}]}
            return httpx.Response(200, json=listing)
        return httpx.Response(404)

    def downloads(self) -> list[str]:
        return [r.url.path.rsplit("/", 1)[-1] for r in self.requests if r.url.host == DOWNLOAD_HOST]


def collector_on(platform: Callable[[httpx.Request], httpx.Response]) -> KNMICollector:
    return KNMICollector(KEY, http_client=httpx.AsyncClient(transport=httpx.MockTransport(platform)))


# ------------------------------------------------------------------------------------------------------------------ the snapshot


def test_a_fog_warning_keeps_knmis_words_in_dutch_and_english_and_derives_the_rest() -> None:
    snapshot = parse_snapshot(recorded(FOG), FOG)
    assert (snapshot.file, snapshot.outlooks, snapshot.not_active, snapshot.skipped) == (FOG, 0, 0, 0)
    [fog] = snapshot.vigilances
    assert (fog.id, fog.source, fog.country, fog.identifier) == ("knmi:14459954-dca4-4ca8-8c87-f4ed4d2a9241", "knmi", "NL", fog.id[5:])
    assert (fog.level, fog.level_original, fog.phenomenon, fog.phenomenon_original, fog.event) == (
        SeverityLevel.YELLOW,
        "yellow",
        VigilancePhenomenon.FOG,
        "fog",
        "fog",
    )
    assert fog.derived == ["level", "phenomenon"] and fog.issuer == "KNMI"
    assert (fog.onset_utc, fog.expires_utc, fog.sent_utc) == (1_795_975_200, 1_796_029_200, 1_795_995_762)
    dutch, english = fog.texts
    assert (dutch.language, dutch.headline) == ("nl", "Plaatselijk dichte mist.")
    assert (english.language, english.headline) == ("en", "Locally dense fog")
    assert english.instruction is not None and english.instruction.startswith("Drive more slowly")
    assert dutch.instruction is not None and dutch.instruction.startswith("Rijd langzamer")
    assert {p.name: p.value for p in dutch.parameters}["detailed_description"] == "In dichte mist is het zicht minder dan 200 m."
    assert {p.name: p.value for p in dutch.parameters}["severity"] == "Moderate"  # the CAP words of the part, kept once
    assert {p.name: p.value for p in dutch.parameters}["probability_percentage_range"] == "60-90"
    assert fog.area.description == "Northern Netherlands, eastern Netherlands and western Netherlands and parts of: North Brabant"
    assert fog.area.has_polygon and fog.attribution == credit_text("knmi_warnings")


def test_an_expired_warning_in_its_last_snapshot_and_an_empty_snapshot_give_nothing() -> None:
    over = parse_snapshot(recorded(FOG_OVER))
    assert over.vigilances == () and over.not_active == 1
    nothing = parse_snapshot(recorded(NOTHING))
    assert nothing.vigilances == () and nothing.generated_utc == 1_796_031_973


def synthetic(change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """The recorded fog snapshot with one change written here (SYNTHETIC)."""
    payload = copy.deepcopy(recorded(FOG))
    change(payload)
    return payload


def test_an_early_indication_of_potentially_dangerous_weather_is_counted_not_served() -> None:
    snapshot = parse_snapshot(synthetic(lambda p: p["warnings"][0].update(warning_type="potentially-dangerous-weather")))
    assert snapshot.vigilances == () and snapshot.outlooks == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["warnings"][0].update(operational_status="Exercise"),
        lambda p: p["warnings"][0].update(status="cancelled"),
        lambda p: p["warnings"][0]["parts"][0].update(status="cancelled"),
        lambda p: p["metadata"].update(publication_type="test"),
    ],
    ids=["not actual", "set cancelled", "part cancelled", "test publication"],
)
def test_only_an_actual_active_warning_is_served(change: Callable[[dict[str, Any]], None]) -> None:
    snapshot = parse_snapshot(synthetic(change))
    assert snapshot.vigilances == () and snapshot.not_active == 1


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.update(num_warnings=2),
        lambda p: p.update(num_warning_sets=0),
        lambda p: p.pop("metadata"),
        lambda p: p.update(warnings={}),
    ],
    ids=["parts", "sets", "metadata", "warnings"],
)
def test_a_snapshot_whose_counters_or_shape_do_not_match_raises(change: Callable[[dict[str, Any]], None]) -> None:
    with pytest.raises(ValueError):
        parse_snapshot(synthetic(change))


def test_a_part_without_identifier_is_skipped_and_counted() -> None:
    snapshot = parse_snapshot(synthetic(lambda p: p["warnings"][0]["parts"][0].pop("part_uuid")))
    assert snapshot.vigilances == () and snapshot.skipped == 1


def test_a_colour_or_a_phenomenon_no_table_covers_is_not_guessed() -> None:
    def change(payload: dict[str, Any]) -> None:
        payload["warnings"][0]["phenomenon"] = "volcanic-ash"
        payload["warnings"][0]["parts"][0]["color"] = "purple"

    snapshot = parse_snapshot(synthetic(change))
    [warning] = snapshot.vigilances
    assert (warning.level, warning.level_original) == (None, "purple")
    assert (warning.phenomenon, warning.phenomenon_original) == (VigilancePhenomenon.OTHER, "volcanic-ash")
    assert warning.derived == ["phenomenon"]


@pytest.mark.parametrize(
    "word, phenomenon",
    [
        ("fog", VigilancePhenomenon.FOG),
        ("road-ice", VigilancePhenomenon.SNOW_ICE),
        ("snow", VigilancePhenomenon.SNOW_ICE),
        ("high-temperature", VigilancePhenomenon.HEAT),
        ("low_temperature", VigilancePhenomenon.COLD),
        ("thunderstorm", VigilancePhenomenon.THUNDERSTORM),
        ("rain", VigilancePhenomenon.RAIN),
        ("waterspouts", VigilancePhenomenon.WIND),
        ("wind", VigilancePhenomenon.WIND),
    ],
)
def test_the_documented_phenomena(word: str, phenomenon: VigilancePhenomenon) -> None:
    assert derive_phenomenon(word) is phenomenon


def test_the_three_colours_and_nothing_else() -> None:
    assert [derive_level(c) for c in ("yellow", "Orange", "red", "green", None)] == [SeverityLevel.YELLOW, SeverityLevel.ORANGE, SeverityLevel.RED, None, None]


# ------------------------------------------------------------------------------------------------------------------ the collector


def test_the_key_is_read_from_the_environment_only() -> None:
    assert knmi_key_from_env({}) is None and knmi_key_from_env({KEY_ENV: "  "}) is None
    assert knmi_key_from_env({KEY_ENV: f" {KEY} "}) == KEY


def test_the_newest_snapshot_is_listed_then_downloaded_and_the_key_never_leaves_the_api(sim_clock: SimClock) -> None:
    platform = Platform()
    collector = collector_on(platform)
    warnings = asyncio.run(collector.fetch_warnings()).value
    assert len(warnings.vigilances) == 1 and warnings.file == FOG
    listing, address, download = platform.requests
    assert listing.url.params["orderBy"] == "filename" and listing.url.params["sorting"] == "desc" and listing.url.params["maxKeys"] == "1"
    assert listing.headers["Authorization"] == KEY and address.headers["Authorization"] == KEY
    assert "Authorization" not in download.headers and KEY not in str(download.url)
    assert all(KEY not in str(request.url) for request in platform.requests)


def test_a_snapshot_already_read_is_not_downloaded_again(sim_clock: SimClock) -> None:
    platform = Platform()
    collector = collector_on(platform)
    asyncio.run(collector.fetch_warnings())
    sim_clock.advance(601)
    again = asyncio.run(collector.fetch_warnings()).value
    assert len(again.vigilances) == 1 and platform.downloads() == [FOG] and len(platform.requests) == 4  # one more listing only
    platform.newest = FOG_OVER
    sim_clock.advance(601)
    over = asyncio.run(collector.fetch_warnings()).value
    assert over.vigilances == () and platform.downloads() == [FOG, FOG_OVER]


def test_a_day_of_reads_every_90_seconds_costs_at_most_one_listing_per_ten_minutes(sim_clock: SimClock) -> None:
    """The scheduler's cycle (90 s) on a day the dataset publishes nothing new: the cache, not the clients, sets the cost."""
    platform = Platform()
    collector = collector_on(platform)

    async def day() -> None:
        for _ in range(24 * 3600 // 90):
            await collector.fetch_warnings()
            sim_clock.advance(90)

    asyncio.run(day())
    listings = [r for r in platform.requests if str(r.url).startswith(FILES_URL) and not str(r.url).endswith("/url")]
    assert len(listings) <= 144 and platform.downloads() == [FOG]


def test_when_the_api_fails_no_message_carries_the_key(sim_clock: SimClock) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url} with {request.headers.get('Authorization')}")

    collector = collector_on(handler)
    with pytest.raises(CollectorUnavailableError) as raised:
        asyncio.run(collector.fetch_warnings())
    assert KEY not in str(raised.value) and KEY not in (collector.last_error or "")


def leaks(text: str) -> bool:
    """Whether ``text`` holds a part of the signed query (the token, the user, the signature)."""
    return any(part in text for part in ("X-Amz-", "made-up-token", "made-up-user", "made-up-signature"))


def test_a_signed_address_loses_its_query_and_any_other_address_is_untouched() -> None:
    signed = f"GET https://{DOWNLOAD_HOST}/{FOG}?{SIGNED} \"HTTP/1.1 200 OK\""
    assert redact_signed(signed) == f"GET https://{DOWNLOAD_HOST}/{FOG}?REDACTED \"HTTP/1.1 200 OK\""
    listing = f"{FILES_URL}?maxKeys=1&sorting=desc&orderBy=filename&begin=public_warnings"
    assert redact_signed(listing) == listing


def test_the_log_of_httpx_never_holds_the_signed_query(sim_clock: SimClock, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="httpx")
    platform = Platform(signed=True)
    asyncio.run(collector_on(platform).fetch_warnings())
    assert SIGNED in str(platform.requests[-1].url)  # the download was asked with its signature
    lines = [record.getMessage() for record in caplog.records if record.name == "httpx"]
    assert len(lines) == 3 and any(f"{DOWNLOAD_HOST}/{FOG}?REDACTED" in line for line in lines)
    assert not any(leaks(line) for line in lines) and not leaks(caplog.text)


@pytest.mark.parametrize("status", [403, 500])
def test_a_failed_download_records_no_part_of_the_signed_address(sim_clock: SimClock, status: int) -> None:
    platform = Platform(signed=True)
    platform.download_fails = status
    collector = collector_on(platform)
    with pytest.raises(CollectorUnavailableError) as raised:
        asyncio.run(collector.fetch_warnings())
    assert f"HTTP {status}" in str(raised.value)
    assert not leaks(str(raised.value)) and not leaks(collector.last_error or "")


def test_a_download_that_cannot_connect_records_no_part_of_the_signed_address(sim_clock: SimClock) -> None:
    platform = Platform(signed=True)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == DOWNLOAD_HOST:
            raise httpx.ConnectError(f"cannot reach {request.url}")
        return platform(request)

    collector = collector_on(handler)
    with pytest.raises(CollectorUnavailableError) as raised:
        asyncio.run(collector.fetch_warnings())
    assert "ConnectError" in str(raised.value)
    assert not leaks(str(raised.value)) and not leaks(collector.last_error or "")


def test_a_listing_without_a_json_snapshot_raises(sim_clock: SimClock) -> None:
    platform = Platform(newest="2.49.0.0.528.0.NL.20261130020733.x_8.xml")
    with pytest.raises(CollectorUnavailableError):
        asyncio.run(collector_on(platform).fetch_warnings())
    assert platform.downloads() == []


def test_the_quota_is_the_one_of_the_registered_key_and_the_listing_is_asked_every_ten_minutes_at_most() -> None:
    collector = collector_on(Platform())
    quota = collector.budget.status(0.0)
    assert quota is not None and [(limit.window_s, limit.limit) for limit in quota.limits] == [(3600, 1000.0)]
    assert collector.ttl_seconds == 600  # the fair use policy: not more often than the dataset changes (see knmi.py)


# ------------------------------------------------------------------------------------------------------------------ the service


def knmi_service(upstream: Upstream, platform: Optional[Platform]) -> VigilanceService:
    """The vigilance service with KNMI wired (``platform``) or not (``None``: an instance without a key)."""
    service = make_service(upstream)
    if platform is not None:
        service.knmi = collector_on(platform)
    return service


@pytest.fixture
def upstream() -> Upstream:
    upstream = Upstream()
    upstream.feeds["netherlands"] = (Path(__file__).resolve().parent / "fixtures" / "meteoalarm" / "atom_empty.xml").read_bytes()
    return upstream


async def test_the_netherlands_are_answered_by_knmi_and_meteoalarm_is_not_asked(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(IN_THE_FOG - SimClock.EPOCH)
    service = knmi_service(upstream, Platform())
    inside = await service.for_point(*GRONINGEN)
    assert [(c.source, c.status) for c in inside.coverage] == [("knmi", "ok")]
    assert [v.id for v in inside.vigilances] == ["knmi:14459954-dca4-4ca8-8c87-f4ed4d2a9241"]
    assert inside.attribution == credit_text("knmi_warnings")
    assert len((await service.for_point(*AMSTERDAM)).vigilances) == 1
    assert (await service.for_point(*MAASTRICHT)).vigilances == []  # the south-east was not in the fog
    assert upstream.feed_requests == []  # one country, one issuer
    [netherlands] = [c for c in service.countries_listing() if c.country == "NL"]
    assert isinstance(netherlands, VigilanceCountry) and (netherlands.sources, netherlands.licence_verified) == (["knmi"], True)


async def test_meteoalarm_stands_in_when_knmi_gives_no_answer(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(IN_THE_FOG - SimClock.EPOCH)
    platform = Platform()
    platform.fail = 503
    answer = await knmi_service(upstream, platform).for_country("NL")
    assert [(c.source, c.status) for c in answer.coverage] == [("knmi", "unavailable"), ("meteoalarm", "ok")]
    assert "Used because the national service gave no answer" in (answer.coverage[1].note or "")


async def test_without_a_key_meteoalarm_answers_for_the_netherlands(upstream: Upstream, sim_clock: SimClock) -> None:
    sim_clock.advance(IN_THE_FOG - SimClock.EPOCH)
    answer = await knmi_service(upstream, None).for_country("NL")
    assert [(c.source, c.status) for c in answer.coverage] == [("meteoalarm", "ok")]
    assert upstream.feed_requests == ["netherlands"]


def test_the_aggregator_wires_knmi_only_with_a_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from tests.helpers import make_service as make_aggregator

    monkeypatch.delenv(KEY_ENV, raising=False)
    without = make_aggregator(tmp_path / "a.db")
    assert without.knmi is None and without.vigilances.knmi is None
    assert "knmi_warnings" in {entry["provider_id"] for entry in without.disabled_sources()}
    monkeypatch.setenv(KEY_ENV, KEY)
    with_key = make_aggregator(tmp_path / "b.db")
    assert isinstance(with_key.knmi, KNMICollector) and with_key.vigilances.knmi is with_key.knmi
    assert isinstance(with_key.meteoalarm, MeteoAlarmCollector)
