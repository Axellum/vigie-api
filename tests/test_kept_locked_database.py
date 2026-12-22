"""The answers kept for a restart when another writer holds the write lock of the database (ADR 0099).

On 2026-12-21 the answers of 14 countries were not kept ("database is locked"): one writer held the lock for 10 s, and the 14 writes
waited for it in the threads of the process, all of them taken. The lock is played here by a real second connection.
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
import time
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from app import clock
from app.collectors import kept as K
from app.models.vigilance import Vigilance, VigilanceArea
from app.services import storage_wal
from app.services.storage_wal import ARCHIVE_COLUMNS, SQLiteWALStorage
from app.services.vigilance_archive import VigilanceArchive

COUNTRIES = [f"atom:{n:02d}" for n in range(14)]


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """A ``busy_timeout`` of 50 ms rather than 5 s for the connections of the kept answers."""
    connect = sqlite3.connect

    class Quick(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:  # type: ignore[override]
            return super().execute(sql.replace("busy_timeout=5000", "busy_timeout=50"), *args)

    monkeypatch.setattr(K.sqlite3, "connect", lambda *args, **kwargs: connect(*args, **{"factory": Quick, **kwargs}))


@pytest.fixture
def locked(tmp_path: Path) -> sqlite3.Connection:
    """The database of an instance, its write lock held by another writer."""
    db = tmp_path / "vigie.db"
    SQLiteWALStorage(db_path=db).close()
    K.KeptAnswers(lambda: db).sizes()  # the table exists, as after the first start
    other = sqlite3.connect(db, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    return other


def write_of(store: K.KeptAnswers, key: str, blob: bytes = b"x") -> partial[Any]:
    return partial(store.write, "meteoalarm_atom", key, 1, "s", blob)


async def test_answers_that_find_the_database_locked_are_written_when_it_is_free(
    tmp_path: Path, locked: sqlite3.Connection, quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = K.KeptAnswers(lambda: tmp_path / "vigie.db")
    waits: list[float] = []

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 3:  # the database stays locked for the first two new tries
            locked.execute("COMMIT")

    monkeypatch.setattr(clock, "_sleep", wait)
    in_threads = most = tries = 0
    guard = threading.Lock()

    def counted(write: partial[Any]) -> None:
        nonlocal in_threads, most, tries
        with guard:
            in_threads, tries = in_threads + 1, tries + 1
            most = max(most, in_threads)
        try:
            write()
        finally:
            with guard:
                in_threads -= 1

    await asyncio.gather(*(store.keep("meteoalarm_atom", key, partial(counted, write_of(store, key))) for key in COUNTRIES))
    assert tries <= 2, "one read waited for the lock, the others were put aside with it"
    retry = store._retry
    if retry is not None:
        await retry

    assert sorted(key for _, key in store.sizes()) == COUNTRIES
    assert most == 1, "the writes never hold more than one thread"
    assert waits == list(K.RETRY_AFTER_S[:3])
    assert store._retry is None and not store._later


async def test_the_newest_answer_of_a_key_is_the_one_written(
    tmp_path: Path, locked: sqlite3.Connection, quick: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = K.KeptAnswers(lambda: tmp_path / "vigie.db")
    free = asyncio.Event()

    async def wait(_: float) -> None:
        await free.wait()

    monkeypatch.setattr(clock, "_sleep", wait)
    await store.keep("meteoalarm_atom", "atom:FR", write_of(store, "atom:FR", b"old"))
    await store.keep("meteoalarm_atom", "atom:FR", write_of(store, "atom:FR", b"newer"))
    locked.execute("COMMIT")
    free.set()
    assert store._retry is not None
    await store._retry
    row = store.read("meteoalarm_atom", "atom:FR")
    assert row is not None and row.blob == b"newer"
    await store.keep("meteoalarm_atom", "atom:FR", write_of(store, "atom:FR", b"after"))  # and the next one is written at once
    row = store.read("meteoalarm_atom", "atom:FR")
    assert row is not None and row.blob == b"after"


async def test_a_database_that_stays_locked_is_said_once(
    tmp_path: Path, locked: sqlite3.Connection, quick: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = K.KeptAnswers(lambda: tmp_path / "vigie.db")

    async def wait(_: float) -> None:
        await asyncio.sleep(0)

    monkeypatch.setattr(clock, "_sleep", wait)
    with caplog.at_level(logging.WARNING, logger=K.__name__):
        for key in COUNTRIES[:2]:
            await store.keep("meteoalarm_atom", key, write_of(store, key))
        assert store._retry is not None
        await store._retry
    assert [record.getMessage() for record in caplog.records] == [
        "2 answers could not be kept for a restart, the database stayed locked: meteoalarm_atom (atom:00), meteoalarm_atom (atom:01)"
    ]
    assert not store._later


async def test_another_error_is_raised_and_nothing_is_tried_again(tmp_path: Path) -> None:
    store = K.KeptAnswers(lambda: tmp_path / "vigie.db")

    def broken() -> None:
        raise sqlite3.OperationalError("no such table: collector_kept")

    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        await store.keep("meteoalarm_atom", "atom:FR", broken)
    assert store._retry is None and not store._later


def test_a_pass_of_the_archive_leaves_the_lock_to_a_writer_that_waits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The first pass after a restart writes thousands of warnings: another writer gets its turn before the end of the pass."""
    db = tmp_path / "vigie.db"
    storage = SQLiteWALStorage(db_path=db)
    monkeypatch.setattr(storage_wal, "ARCHIVE_BATCH", 10)
    first_batch = threading.Event()
    upserts = 0

    class Slow(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:  # type: ignore[override]
            nonlocal upserts
            if sql == storage_wal._ARCHIVE_UPSERT:
                upserts += 1
                first_batch.set()
                time.sleep(0.01)  # a busy disk: 100 ms a batch, 1 s the pass
            return super().execute(sql, *args)

    connect = sqlite3.connect
    monkeypatch.setattr(storage_wal.sqlite3, "connect", lambda *args, **kwargs: connect(*args, **{"factory": Slow, **kwargs}))

    def warning(n: int) -> dict[str, Any]:
        row = dict.fromkeys(ARCHIVE_COLUMNS)
        row.update(id=f"w{n}", identifier="1", source="test", first_seen_utc=1, last_seen_utc=1, has_texts=1, shape_hash=f"s{n % 3}")
        return row

    written = [(warning(n), b"payload") for n in range(100)]
    shapes = {f"s{n}": b"shape" for n in range(3)}
    touched = [(f"w{n}", "1") for n in range(100)]
    reads = [("test", "FR", "2026-12-21", 1, 5)]
    archive = threading.Thread(target=storage.archive_vigilances, args=(written, shapes, touched, reads, 5))
    archive.start()
    assert first_batch.wait(5)
    other = connect(db, timeout=5.0, isolation_level=None)
    other.execute("BEGIN IMMEDIATE")
    seen_by_the_other = upserts
    other.execute("COMMIT")
    archive.join(30)

    assert seen_by_the_other < 100, "the other writer waited for the whole pass"
    assert other.execute("SELECT count(*), min(last_seen_utc) FROM vigilance_archive").fetchone() == (100, 5)
    assert other.execute("SELECT count(*) FROM vigilance_archive_payload").fetchone() == (100,)
    assert other.execute("SELECT count(*) FROM vigilance_shapes").fetchone() == (3,)
    assert other.execute("SELECT count(*) FROM vigilance_reads").fetchone() == (1,)
    other.close()
    storage.close()


def test_a_small_pass_of_the_archive_does_not_wait(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The usual pass (a new warning, others seen again) is awaited by an answer: no pause in it."""
    storage = SQLiteWALStorage(db_path=tmp_path / "vigie.db")
    pauses: list[float] = []
    monkeypatch.setattr(storage_wal.time, "sleep", pauses.append)
    row = dict.fromkeys(ARCHIVE_COLUMNS)
    row.update(id="w", identifier="1", source="test", first_seen_utc=1, last_seen_utc=1, has_texts=1)
    storage.archive_vigilances([(row, b"payload")], {}, [("w", "1")], [], 5)
    assert pauses == []
    storage.close()


@pytest.mark.parametrize("cancelled", [False, True], ids=["awaited", "its caller cancelled"])
async def test_an_older_pass_of_the_archive_never_ends_after_a_newer_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancelled: bool
) -> None:
    """Two answers just after a restart: the first pass lists the former version of a warning last, the second its new one first."""
    monkeypatch.setattr(storage_wal, "ARCHIVE_BATCH", 10)
    storage = SQLiteWALStorage(db_path=tmp_path / "vigie.db")
    archive = VigilanceArchive(lambda: storage, keep_days=0)
    first_batch, sleep = threading.Event(), time.sleep

    def pause(seconds: float) -> None:
        first_batch.set()
        sleep(seconds)

    monkeypatch.setattr(storage_wal.time, "sleep", pause)

    def warning(key: str, level: str) -> tuple[Vigilance, None]:
        area = VigilanceArea(description="z")
        return Vigilance(id=key, source="dwd", attribution="x", identifier="1", area=area, level_original=level), None

    others = [warning(f"w{n}", "x") for n in range(30)]
    older = asyncio.create_task(archive.observe([], [*others, warning("changed", "former")], lambda vigilance, _: vigilance))
    while not first_batch.is_set():
        await asyncio.sleep(0.001)
    if cancelled:
        older.cancel()
    await archive.observe([], [warning("changed", "new"), *others], lambda vigilance, _: vigilance)
    await asyncio.gather(older, *archive._passes, return_exceptions=True)
    assert archive.last_error is None
    with storage._session() as conn:
        rows = conn.execute("SELECT level_original FROM vigilance_archive WHERE id = 'changed'").fetchall()
        assert [tuple(row) for row in rows] == [("new",)]
        assert conn.execute("SELECT count(*) FROM vigilance_archive").fetchone()[0] == 31
    storage.close()


async def test_an_answer_does_not_wait_for_the_pass_of_another_and_a_stop_drops_the_passes_that_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = SQLiteWALStorage(db_path=tmp_path / "vigie.db")
    archive = VigilanceArchive(lambda: storage, keep_days=0)
    writing, free, passes = threading.Event(), threading.Event(), []

    def slow(*args: Any) -> None:
        passes.append(args)
        writing.set()
        assert free.wait(5)

    monkeypatch.setattr(storage, "archive_vigilances", slow)
    first = asyncio.create_task(archive.observe([("a", "FR")], [], lambda vigilance, _: vigilance))
    while not writing.is_set():
        await asyncio.sleep(0.001)
    await asyncio.wait_for(archive.observe([("b", "FR")], [], lambda vigilance, _: vigilance), 1)  # the first one still writes
    assert not first.done() and len(archive._passes) == 2
    archive.stop()
    free.set()
    await first
    await asyncio.gather(*archive._passes, return_exceptions=True)
    assert len(passes) == 1 and not archive._passes
    storage.close()
