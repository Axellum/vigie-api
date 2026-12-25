"""The archive of the official warnings (``app/services/vigilance_archive.py``, ``GET /v1/vigilances/archive``).

Every warning a source lists is kept once per message and area, as the API serves it, with when it was first and last seen; the
sources read are noted hour by hour; the archive sends no request of its own. Nothing reaches the network.
"""

from __future__ import annotations

import asyncio
import threading
import zlib
from collections import Counter
from pathlib import Path
from typing import Any, Optional
from unittest.mock import AsyncMock

import pytest
from shapely.geometry import Polygon

from app.collectors.base import Fetched
from app.collectors.meteoalarm import CapDocument, with_cap
from app.models.schemas import SeverityLevel
from app.models.vigilance import (
    Vigilance,
    VigilanceArchiveQuery,
    VigilanceArchiveResponse,
    VigilancePhenomenon,
    VigilanceStatus,
)
from app.services.storage_wal import SQLiteWALStorage
from app.services.vigilance import FollowedPoint
from app.services.vigilance_archive import (
    ARCHIVE_RETRY_AFTER_S,
    ARCHIVE_TOUCH_S,
    ARCHIVE_WAITING,
    STATS_TTL_S,
    ArchiveBusyError,
    VigilanceArchive,
    keep_days_from_env,
)
from tests import vigilance_samples as samples
from tests.conftest import World
from tests.helpers import SimClock
from tests.vigilance_upstream import Upstream, make_service

DAY_S = 86_400


def as_served(vigilance: Vigilance, extra: Any) -> Vigilance:
    """What ``VigilanceService`` gives the archive: the CAP words of a MeteoAlarm warning when the document is held."""
    return with_cap(vigilance, extra, None) if extra is not None else vigilance


@pytest.fixture()
def store(tmp_path: Path) -> SQLiteWALStorage:
    return SQLiteWALStorage(db_path=tmp_path / "archive.db")


@pytest.fixture()
def archive(store: SQLiteWALStorage, sim_clock: SimClock) -> VigilanceArchive:
    sim_clock.advance(samples.RECORDED_AT - SimClock.EPOCH)
    return VigilanceArchive(lambda: store, keep_days=0)


async def everything(archive: VigilanceArchive, **filters: Any) -> list[Any]:
    return (await archive.query(VigilanceArchiveQuery(limit=500, **filters))).items


async def test_a_warning_seen_again_is_one_row_whose_last_sighting_moves(archive: VigilanceArchive, sim_clock: SimClock) -> None:
    warning = samples.warning()
    first = int(sim_clock.time())
    await archive.observe([("meteoalarm", "FR")], [(warning, None)], as_served)
    sim_clock.advance(ARCHIVE_TOUCH_S - 1)
    await archive.observe([("meteoalarm", "FR")], [(warning, None)], as_served)
    items = await everything(archive)
    assert [(item.first_seen_utc, item.last_seen_utc) for item in items] == [(first, first)]  # not written again so soon
    sim_clock.advance(2)
    await archive.observe([("meteoalarm", "FR")], [(warning, None)], as_served)
    items = await everything(archive)
    assert [(item.first_seen_utc, item.last_seen_utc) for item in items] == [(first, first + ARCHIVE_TOUCH_S + 1)]
    assert items[0].vigilance == warning  # kept as served


async def test_an_update_of_the_source_is_a_new_row(archive: VigilanceArchive) -> None:
    first = samples.warning(identifier="msg.1")
    update = samples.warning(identifier="msg.2", level=SeverityLevel.ORANGE, status=VigilanceStatus.UPDATE)
    await archive.observe([("meteoalarm", "FR")], [(first, None)], as_served)
    await archive.observe([("meteoalarm", "FR")], [(update, None), (first, None)], as_served)
    items = await everything(archive)
    assert sorted(item.vigilance.identifier for item in items) == ["msg.1", "msg.2"]


def test_a_cancellation_and_an_ended_warning_are_kept_too(recorded: World) -> None:
    """The feeds list warnings that no answer returns (cancelled, past their end): the archive keeps what the source listed."""
    recorded.client.get("/v1/vigilances", params={"country": "FR"})
    answer = recorded.client.get("/v1/vigilances", params={"country": "FR"}).json()
    archived = recorded.client.get("/v1/vigilances/archive", params={"country": "FR", "limit": 500}).json()
    listed = samples.feed("FR").vigilances
    assert archived["total"] == len({(v.id, v.identifier) for v in listed})
    assert archived["total"] > len(answer["vigilances"])  # the Hérault orange of the day before is over: archived, not served


async def test_the_words_of_a_meteoalarm_warning_come_when_the_document_is_held(archive: VigilanceArchive, sim_clock: SimClock) -> None:
    document = samples.cap()
    warning = next(v for v in samples.feed("FR").vigilances if v.link and v.link.endswith("b77d3bc0-76a2-4886-8da8-bac8d99f57fc"))
    first = int(sim_clock.time())
    await archive.observe([("meteoalarm", "FR")], [(warning, None)], as_served)
    assert (await everything(archive))[0].vigilance.texts == []
    sim_clock.advance(60)
    await archive.observe([("meteoalarm", "FR")], [(warning, document)], as_served)
    item = (await everything(archive))[0]
    assert item.first_seen_utc == first
    assert item.vigilance.texts == list(document.texts)  # every language, untouched
    assert item.vigilance.issuer == document.issuer


async def test_the_words_once_archived_are_never_lost(archive: VigilanceArchive, store: SQLiteWALStorage, sim_clock: SimClock) -> None:
    """A pass without the CAP document (it left the cache, or the instance restarted) keeps the words and moves the sighting."""
    document = samples.cap()
    warning = next(v for v in samples.feed("FR").vigilances if v.link and v.link.endswith("b77d3bc0-76a2-4886-8da8-bac8d99f57fc"))
    await archive.observe([("meteoalarm", "FR")], [(warning, document)], as_served)
    sim_clock.advance(ARCHIVE_TOUCH_S + 1)
    await archive.observe([("meteoalarm", "FR")], [(warning, None)], as_served)
    item = (await everything(archive))[0]
    assert item.vigilance.texts == list(document.texts)
    assert item.last_seen_utc == int(sim_clock.time())
    restarted = VigilanceArchive(lambda: store, keep_days=0)  # remembers nothing of the pass before
    sim_clock.advance(60)
    await restarted.observe([("meteoalarm", "FR")], [(warning, None)], as_served)
    [item] = await everything(restarted)
    assert item.vigilance.texts == list(document.texts)  # untouched
    assert item.vigilance.issuer == document.issuer
    assert item.last_seen_utc == int(sim_clock.time())


async def test_the_filters(archive: VigilanceArchive) -> None:
    seen = [
        (samples.warning("FR713", identifier="a", onset=1_000, expires=2_000), None),
        (samples.warning("FR813", SeverityLevel.ORANGE, VigilancePhenomenon.WIND, identifier="b", onset=3_000, expires=4_000), None),
        (samples.warning("CH012", SeverityLevel.RED, VigilancePhenomenon.RAIN, identifier="c", country="CH", onset=5_000, expires=None), None),
    ]
    await archive.observe([("meteoalarm", "FR"), ("meteoalarm", "CH")], seen, as_served)

    async def ids(**filters: Any) -> list[str]:
        return sorted(item.vigilance.identifier for item in await everything(archive, **filters))

    assert await ids() == ["a", "b", "c"]
    assert await ids(country="CH") == ["c"]
    assert await ids(phenomenon=VigilancePhenomenon.WIND) == ["b"]
    assert await ids(level=SeverityLevel.YELLOW) == ["a"]
    assert await ids(min_level=SeverityLevel.ORANGE) == ["b", "c"]
    assert await ids(area="FR813") == ["b"]
    assert await ids(area="NUTS3:FR713") == ["a"]
    assert await ids(area="fr8") == ["b"]  # a part of the name, case ignored
    assert await ids(area="FR8") == ["b"]  # not a code: no row has the code "FR8"
    assert await ids(area="100%") == []  # the wildcards of LIKE are escaped
    assert await ids(since_utc=2_500, until_utc=3_500) == ["b"]  # the periods that overlap
    assert await ids(since_utc=4_500) == ["c"]  # no end and no expiry: it lasts until its last sighting
    assert await ids(source="meteoalarm") == ["a", "b", "c"]
    assert await ids(source="dwd") == []


async def test_a_page_and_the_total(archive: VigilanceArchive, sim_clock: SimClock) -> None:
    for index in range(5):
        await archive.observe([("meteoalarm", "FR")], [(samples.warning(identifier=f"m{index}"), None)], as_served)
        sim_clock.advance(1)
    page = await archive.query(VigilanceArchiveQuery(limit=2, offset=1))
    assert page.total == 5
    assert [item.vigilance.identifier for item in page.items] == ["m3", "m2"]  # the newest first seen first


async def test_a_shape_shared_by_several_warnings_is_kept_once(archive: VigilanceArchive, store: SQLiteWALStorage) -> None:
    square = Polygon([(6.0, 53.0), (7.0, 53.0), (7.0, 54.0), (6.0, 54.0)])
    one = samples.warning("cell1", identifier="x", source="dwd", country="DE").with_shape(square)
    two = samples.warning("cell1", identifier="y", source="dwd", country="DE").with_shape(square)
    await archive.observe([("dwd", "DE")], [(one, None), (two, None)], as_served)
    stats = await archive.stats(1)
    assert stats.warnings == 2
    assert stats.shape_bytes == len(zlib.compress(square.wkb, 6))
    with store._connect() as conn:
        boxes = conn.execute("SELECT DISTINCT shape_hash, min_lon, min_lat, max_lon, max_lat FROM vigilance_archive").fetchall()
    assert [tuple(row)[1:] for row in boxes] == [(6.0, 53.0, 7.0, 54.0)]


async def test_the_hours_each_source_was_read(archive: VigilanceArchive, sim_clock: SimClock) -> None:
    """A source that answered with nothing is a read: the archive can then say that nothing was in force."""
    start = int(sim_clock.time())
    await archive.observe([("meteoalarm", "DK")], [], as_served)
    sim_clock.advance(3600)
    await archive.observe([("meteoalarm", "DK"), ("swic:mx-smn-es", "MX")], [], as_served)
    answer = await archive.query(VigilanceArchiveQuery(country="DK"))
    assert answer.items == []
    assert (start // 3600) % 24 == 10  # 2026-10-20 10:05 UTC, then 11:05 the same day
    assert [(read.source, read.country, read.day, read.hours) for read in answer.reads] == [("meteoalarm", "DK", "2026-10-20", [10, 11])]
    assert (answer.reads[0].first_utc, answer.reads[0].last_utc) == (start, start + 3600)


async def test_keep_days_forgets_the_old_warnings(store: SQLiteWALStorage, sim_clock: SimClock) -> None:
    sim_clock.advance(samples.RECORDED_AT - SimClock.EPOCH)
    archive = VigilanceArchive(lambda: store, keep_days=30)
    await archive.observe([("meteoalarm", "FR")], [(samples.warning(identifier="old"), None)], as_served)
    sim_clock.advance(31 * DAY_S)
    await archive.observe([("meteoalarm", "FR")], [(samples.warning(identifier="new"), None)], as_served)
    assert [item.vigilance.identifier for item in await everything(archive)] == ["new"]
    assert (await archive.query(VigilanceArchiveQuery())).keep_days == 30


def test_keep_days_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for raw, expected in (("", 0), ("400", 400), ("-3", 0), ("ten", 0)):
        monkeypatch.setenv("VIGIE_ARCHIVE_KEEP_DAYS", raw)
        assert keep_days_from_env() == expected


def test_a_broken_archive_never_fails_an_answer(recorded: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(recorded.aggregator.storage, "archive_vigilances", broken)
    response = recorded.client.get("/v1/vigilances", params={"country": "FR"})
    assert response.status_code == 200 and response.json()["vigilances"]
    health = recorded.client.get("/v1/health").json()["vigilance_archive"]
    assert health["last_error"] == "OSError: disk full"


# ---------------------------------------------------------------------------------------------- the routes


@pytest.fixture()
def recorded(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> World:
    """The application with the recorded feeds of 2026-10-20 (MeteoAlarm with one CAP document, the DWD) in place of the providers."""
    sim_clock.advance(samples.RECORDED_AT - SimClock.EPOCH)

    async def feed(country: str, **_: Any) -> Fetched[Any]:
        if country in samples.FEED_FILES:
            return Fetched(samples.feed(country))
        return Fetched(samples.feed("DK").__class__(country=country, updated_utc=None, vigilances=()))

    async def document(url: str) -> Fetched[Any]:
        if url.endswith("b77d3bc0-76a2-4886-8da8-bac8d99f57fc"):
            return Fetched(samples.cap())
        return Fetched(CapDocument(available=False))

    monkeypatch.setattr(world.aggregator.meteoalarm, "fetch_country", AsyncMock(side_effect=feed))
    monkeypatch.setattr(world.aggregator.meteoalarm_cap, "fetch_document", AsyncMock(side_effect=document))
    monkeypatch.setattr(world.aggregator.dwd, "fetch_status", AsyncMock(return_value=Fetched(samples.dwd_status())))
    monkeypatch.setattr(world.aggregator.vigicrues, "fetch_flow", AsyncMock(return_value=Fetched(samples.all_green_flow())))
    return world


def test_the_route_returns_what_an_answer_served(recorded: World) -> None:
    served = recorded.client.get("/v1/vigilances", params={"country": "FR"}).json()["vigilances"]
    answer = recorded.client.get("/v1/vigilances/archive", params={"country": "FR", "limit": 500}).json()
    archived = {item["vigilance"]["id"]: item["vigilance"] for item in answer["items"]}
    for vigilance in served:  # the same warning, with the same words
        assert archived[vigilance["id"]] == vigilance
    with_texts = [v for v in archived.values() if v["texts"]]
    assert with_texts and all(v["link"].endswith("b77d3bc0-76a2-4886-8da8-bac8d99f57fc") for v in with_texts)
    assert answer["attribution"] and "MeteoAlarm" in answer["attribution"]
    assert answer["disclaimer"]
    assert answer["note"] and "only if `reads`" in answer["note"]
    assert {(read["source"], read["country"]) for read in answer["reads"]} >= {("meteoalarm", "FR"), ("vigicrues", "FR")}


def test_the_route_asks_no_provider(recorded: World) -> None:
    recorded.client.get("/v1/vigilances", params={"country": "DE"})
    calls = recorded.aggregator.dwd.fetch_status.call_count  # type: ignore[attr-defined]
    answer = recorded.client.get("/v1/vigilances/archive", params={"country": "DE", "source": "dwd"}).json()
    assert answer["total"] == len(samples.dwd_status().vigilances)
    assert recorded.aggregator.dwd.fetch_status.call_count == calls  # type: ignore[attr-defined]
    assert recorded.aggregator.meteoalarm.fetch_country.call_count == 0  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "params",
    [
        {"country": "FRA"},
        {"source": "met_office"},
        {"level": "PURPLE"},
        {"phenomenon": "meteor"},
        {"since": 10, "until": 5},
        {"since": 253_402_300_800},  # the year 10000: no date of a warning
        {"until": 253_402_300_800},
        {"limit": 501},
        {"area": "x"},
    ],
)
def test_the_route_refuses_a_bad_query(recorded: World, params: dict[str, Any]) -> None:
    assert recorded.client.get("/v1/vigilances/archive", params=params).status_code == 422


def test_the_stats_route(recorded: World) -> None:
    recorded.client.get("/v1/vigilances", params={"country": "FR"})
    stats = recorded.client.get("/v1/vigilances/archive/stats", params={"days": 3}).json()
    today = stats["days"][0]
    assert stats["warnings"] == today["warnings_first_seen"] > 0
    assert today["payload_bytes"] == stats["payload_bytes"] > 0
    assert today["sources_read"] >= 2 and today["countries_read"] == 1
    assert stats["database_bytes"] > 0
    assert stats["keep_days"] is None
    health = recorded.client.get("/v1/health").json()["vigilance_archive"]
    assert health["warnings"] == stats["warnings"] and health["last_error"] is None


def test_the_route_writes_the_answer_of_the_model(recorded: World) -> None:
    """The route serializes the page itself, in the thread that read it: the JSON is the one of its response model."""
    recorded.client.get("/v1/vigilances", params={"country": "FR"})
    response = recorded.client.get("/v1/vigilances/archive", params={"country": "FR"})
    assert response.headers["content-type"] == "application/json"
    page = VigilanceArchiveResponse.model_validate_json(response.content)
    assert page.items and page.model_dump_json().encode("utf-8") == response.content


def test_the_route_says_when_to_come_back(recorded: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recorded.aggregator.vigilance_archive, "query_json", AsyncMock(side_effect=ArchiveBusyError("busy")))
    response = recorded.client.get("/v1/vigilances/archive")
    assert response.status_code == 503 and response.headers["retry-after"] == str(ARCHIVE_RETRY_AFTER_S)


# ---------------------------------------------------------------------------------------------- one read at a time


class _Gate:
    """In place of a read of the storage: holds each one until ``open``, and counts those that run at once."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.open = threading.Event()
        self.lock = threading.Lock()
        self.running = self.most = self.calls = 0

    def __call__(self, *_: Any, **__: Any) -> Any:
        assert threading.current_thread() is not threading.main_thread()
        with self.lock:
            self.calls += 1
            self.running += 1
            self.most = max(self.most, self.running)
        assert self.open.wait(5)
        with self.lock:
            self.running -= 1
        return self.answer


async def started(gate: _Gate) -> None:
    while not gate.calls:
        await asyncio.sleep(0.001)


async def test_the_archive_is_read_one_request_at_a_time_and_few_wait(store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    archive, gate = VigilanceArchive(lambda: store, keep_days=0), _Gate((0, []))
    monkeypatch.setattr(store, "query_vigilance_archive", gate)
    asked = [asyncio.create_task(archive.query_json(VigilanceArchiveQuery())) for _ in range(1 + ARCHIVE_WAITING)]
    await started(gate)
    with pytest.raises(ArchiveBusyError):
        await archive.query_json(VigilanceArchiveQuery())
    gate.open.set()
    assert all(VigilanceArchiveResponse.model_validate_json(body).total == 0 for body in await asyncio.gather(*asked))
    assert (gate.calls, gate.most) == (1 + ARCHIVE_WAITING, 1)
    await archive.query(VigilanceArchiveQuery())  # the turn is free again


async def test_a_caller_that_leaves_does_not_free_the_turn_of_its_thread(store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    archive, gate = VigilanceArchive(lambda: store, keep_days=0), _Gate((0, []))
    monkeypatch.setattr(store, "query_vigilance_archive", gate)
    gone = asyncio.create_task(archive.query(VigilanceArchiveQuery()))
    await started(gate)
    gone.cancel()
    with pytest.raises(asyncio.CancelledError):
        await gone
    after = asyncio.create_task(archive.query(VigilanceArchiveQuery()))
    await asyncio.sleep(0.05)
    assert gate.calls == 1
    gate.open.set()
    await after
    assert gate.most == 1


async def test_the_reads_that_wait_are_dropped_when_the_application_stops(store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    """None of those that wait opens the storage again once it is closed, and none keeps its place in the queue."""
    archive, gate = VigilanceArchive(lambda: store, keep_days=0), _Gate((0, []))
    monkeypatch.setattr(store, "query_vigilance_archive", gate)
    monkeypatch.setattr(store, "vigilance_archive_days", gate)
    asked: list[asyncio.Task[Any]] = [asyncio.create_task(archive.query(VigilanceArchiveQuery())) for _ in range(5)]
    asked.append(asyncio.create_task(archive.stats(1)))
    await started(gate)
    archive.stop()
    gate.open.set()
    assert all(isinstance(end, asyncio.CancelledError) for end in await asyncio.gather(*asked, return_exceptions=True))
    await asyncio.sleep(0.05)
    assert gate.calls == 1 and not archive._waiting and archive._counting is None


def test_another_event_loop_starts_with_an_empty_queue(store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = VigilanceArchive(lambda: store, keep_days=0)

    async def leave_them_waiting() -> None:
        archive._own_loop()
        archive._waiting.update(asyncio.create_task(asyncio.sleep(0)) for _ in range(1 + ARCHIVE_WAITING))
        archive._waiting = set(archive._waiting)  # as when the loop closed before their callbacks ran

    asyncio.run(leave_them_waiting())
    assert asyncio.run(archive.query(VigilanceArchiveQuery())).total == 0


async def test_warnings_first_seen_together_keep_one_order_from_page_to_page(archive: VigilanceArchive) -> None:
    seen = [(samples.warning(identifier=f"m{index}"), None) for index in range(7)]
    await archive.observe([("meteoalarm", "FR")], seen, as_served)
    pages = [await archive.query(VigilanceArchiveQuery(limit=2, offset=offset)) for offset in (0, 2, 4, 6)]
    assert [item.vigilance.identifier for page in pages for item in page.items] == [f"m{index}" for index in reversed(range(7))]


async def test_the_page_is_built_and_written_in_the_thread_that_read_it(store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    archive = VigilanceArchive(lambda: store, keep_days=0)
    await archive.observe([("meteoalarm", "FR")], [(samples.warning(), None)], as_served)
    threads: set[threading.Thread] = set()
    real = VigilanceArchiveResponse.model_dump_json

    def noted(self: VigilanceArchiveResponse, **kwargs: Any) -> str:
        threads.add(threading.current_thread())
        return real(self, **kwargs)

    monkeypatch.setattr(VigilanceArchiveResponse, "model_dump_json", noted)
    assert b"meteoalarm" in await archive.query_json(VigilanceArchiveQuery())
    assert threads and threading.main_thread() not in threads


async def test_the_counts_are_taken_once_for_everyone(archive: VigilanceArchive, store: SQLiteWALStorage, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    counted = 0
    real = store.vigilance_archive_days

    def noted(since: int) -> Any:
        nonlocal counted
        counted += 1
        return real(since)

    monkeypatch.setattr(store, "vigilance_archive_days", noted)
    for index in range(3):
        await archive.observe([("meteoalarm", "FR")], [(samples.warning(identifier=f"m{index}"), None)], as_served)
        sim_clock.advance(DAY_S)
    answers = await asyncio.gather(*(archive.stats(days) for days in (1, 2, 3, 30)))
    assert counted == 1
    assert [len(answer.days) for answer in answers] == [1, 2, 3, 3]
    assert {answer.warnings for answer in answers} == {3} and answers[0].days == answers[3].days[:1]  # the latest first

    await archive.observe([("meteoalarm", "FR")], [(samples.warning(identifier="new"), None)], as_served)
    sim_clock.advance(STATS_TTL_S - 1)
    held = await archive.stats(30)
    assert (counted, held.warnings, held.server_utc) == (1, 3, answers[0].server_utc)  # it says when it was counted
    sim_clock.advance(1)
    assert (await archive.stats(30)).warnings == 4 and counted == 2


async def test_the_counts_take_their_turn_after_the_pages(store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    archive, gate = VigilanceArchive(lambda: store, keep_days=0), _Gate((0, []))
    monkeypatch.setattr(store, "query_vigilance_archive", gate)
    page = asyncio.create_task(archive.query(VigilanceArchiveQuery()))
    await started(gate)
    counts = asyncio.create_task(archive.stats(1))
    await asyncio.sleep(0.05)
    assert not counts.done()
    gate.open.set()
    await page
    assert (await counts).warnings == 0


async def test_the_counts_are_those_of_the_storage_in_use(store: SQLiteWALStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither the counts held nor those being taken outlive the storage they come from."""
    used, other = [store], SQLiteWALStorage(tmp_path / "other.db")
    archive = VigilanceArchive(lambda: used[0], keep_days=0)
    await archive.observe([("meteoalarm", "FR")], [(samples.warning(), None)], as_served)
    assert (await archive.stats(1)).warnings == 1
    used[0] = other
    assert (await archive.stats(1)).warnings == 0

    gate = _Gate(([], {}, 0, 0))
    monkeypatch.setattr(other, "vigilance_archive_days", gate)
    archive._counts = None
    late = asyncio.create_task(archive.stats(1))
    await started(gate)
    used[0] = store
    fresh = asyncio.create_task(archive.stats(1))
    await asyncio.sleep(0)
    gate.open.set()
    assert ((await late).warnings, (await fresh).warnings, (await archive.stats(1)).warnings) == (0, 1, 1)

    used[0], gate.calls = other, 0
    gate.open.clear()
    late = asyncio.create_task(archive.stats(1))
    await started(gate)
    used[0] = store
    page = asyncio.create_task(archive.query(VigilanceArchiveQuery()))  # sees the change first
    await asyncio.sleep(0)
    gate.open.set()
    assert ((await late).warnings, (await page).total, (await archive.stats(1)).warnings) == (0, 1, 1)
    other.close()


async def test_counts_that_failed_are_taken_again(archive: VigilanceArchive, store: SQLiteWALStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(store, "vigilance_archive_days", lambda since: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            await archive.stats(1)
    assert (await archive.stats(1)).warnings == 0


# ---------------------------------------------------------------------------------------------- what it costs


async def test_a_day_of_the_scheduler_with_the_archive_asks_nothing_more(tmp_path: Path, sim_clock: SimClock) -> None:
    """The five default zones for a day, with and without the archive: the same requests, and the archive writes little."""
    from app.services.storage_wal import DEFAULT_WATCHLIST_SEED

    sim_clock.advance(samples.RECORDED_AT - SimClock.EPOCH)
    zones = [dict(zone) for zone in DEFAULT_WATCHLIST_SEED]
    points = [FollowedPoint(key=f"zone:{z['id']}", lat=float(z["lat"]), lon=float(z["lon"]), label={}, audience="all") for z in zones]  # type: ignore[arg-type]

    async def day(store: Optional[SQLiteWALStorage]) -> tuple[Counter[str], int, int]:
        upstream = Upstream()
        upstream.default_cap = samples.fixture("cap_france_b77d3bc0.xml")
        service = make_service(upstream, zones)
        writes = 0
        if store is not None:
            service.archive = VigilanceArchive(lambda: store, keep_days=0)
            real = store.archive_vigilances

            def counted(*args: Any) -> None:
                nonlocal writes
                writes += 1
                real(*args)

            store.archive_vigilances = counted  # type: ignore[method-assign]
        start = sim_clock.now
        while sim_clock.now < start + DAY_S:
            await service.refresh(points)
            await service.poll_changes(points)
            sim_clock.advance(90)
        return Counter(upstream.feed_requests), len(upstream.cap_requests), writes

    without, documents_without, _ = await day(None)
    store = SQLiteWALStorage(db_path=tmp_path / "day.db")
    with_archive, documents_with, writes = await day(store)
    assert with_archive == without and documents_with == documents_without == 0
    warnings, _, _ = store.vigilance_archive_summary()
    print(f"\na day of the 5 default zones: {warnings} warnings archived in {writes} writes, {store.database_bytes()} bytes")
    assert warnings > 0
    # 960 cycles look at the five zones (5,760 passes); the archive writes when a country's warnings are due for a touch (every ten
    # minutes, France and Iceland apart) and once an hour for the reads of each source.
    assert writes <= 2 * (DAY_S // ARCHIVE_TOUCH_S + 1) + 3 * 24
