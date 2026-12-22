"""The last answer of a source, kept in the API's database so that it can be served stale after a restart (ADR 0099).

A collector holds its answers in memory (``BaseCollector._cache``), and a restart loses them. A source with no second provider that
was down while the API restarted went from ``stale`` to ``unavailable`` (or HTTP 503) until it came back. The sources of
``KEPT_MAX_AGE_S`` write their last answer to the table ``collector_kept`` after a fresh read, and read it back only when they fail
with nothing in memory for that key:

- a copy read back is always stale, however recent, and its age is counted from the wall-clock time of the read it keeps
  (``read_utc``), not from the start of this process;
- past the maximum age of its source it is not served: the source is ``unavailable``, as it was without a copy;
- it is held apart from the cache of the collector, so ``get_health`` counts what it counted (ADR 0097);
- a key that names a position (``48.85,2.35``, ``48,2``, ``lat=48``) is never written: the places the visitors ask for stay in
  memory;
- the rows of a source no longer in ``KEPT_MAX_AGE_S`` (taken off the list, or removed) are deleted the first time a process opens
  the database: nothing reads them again, and they would take the room of the others (``TABLE_MAX_BYTES``). A source of the list
  keeps its rows, even in an instance that has no collector for it (no key).

A row is the answer and, for a collector that holds part of it outside its cache (the vigilances of the NWS, the storms of the NHC),
that part too (``BaseCollector.kept_state_type``), as JSON through pydantic, compressed with zlib. pydantic does not write the private
attributes of a model (the shape of a warning's area, the key that tells the same storm in two sources): they are written beside it,
a shape as WKB, and set again on the models read back, in the same order. A row the code can no longer read (a field added without a
default since it was written) is left aside, never served in part.

The answers are written one at a time (``KeptAnswers.keep``): one of them waits for the write lock of the database, not every thread
of the process. When another writer holds that lock past ``busy_timeout``, the answers wait in memory and are written a little later,
outside the reads they come from.

``VIGIE_KEPT_ANSWERS=0`` turns it off (the tests do, since they share one database).
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import os
import re
import sqlite3
import threading
import zlib
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Optional

import shapely
from pydantic import BaseModel, TypeAdapter
from shapely.geometry.base import BaseGeometry

from app import clock

log = logging.getLogger(__name__)

HOUR = 3600

# The maximum age of a copy read back, per source (ADR 0099). Past it the source is ``unavailable``, as without a copy.
# - warnings, Vigicrues, cyclones, tsunamis and GDACS: 6 h. Météo-France issues its map at least at 6:00 and 16:00 and at every
#   change, a cyclone advisory comes every 6 h; past that an old "no warning" says nothing useful;
# - avalanche bulletins: 36 h, one a day, valid until the next day;
# - pollens (Atmo) and sargassum (Madininair): 48 h, bulletins for the day and the two after;
# - ASNR notices: 7 days, published for weeks.
KEPT_MAX_AGE_S: dict[str, int] = {
    "meteofrance_vigilance": 6 * HOUR,
    "meteofrance_vigilance_overseas": 6 * HOUR,
    "vigicrues_flow": 6 * HOUR,
    "meteofrance_bra": 36 * HOUR,
    "atmo_pollen": 48 * HOUR,
    "madininair_sargassum": 48 * HOUR,
    "asnr_nuclear_notices": 7 * 24 * HOUR,
    "meteoalarm_atom": 6 * HOUR,
    "dwd_cap": 6 * HOUR,
    "knmi_warnings": 6 * HOUR,
    "smhi_warnings": 6 * HOUR,
    "geosphere_warnings": 6 * HOUR,
    "eccc_alerts": 6 * HOUR,
    "noaa_nws": 6 * HOUR,
    "metservice_cap": 6 * HOUR,
    "slf_avalanche": 36 * HOUR,
    "euregio_avalanche": 36 * HOUR,
    "nve_avalanche": 36 * HOUR,
    "nhc_storms": 6 * HOUR,
    "jtwc_storms": 6 * HOUR,
    "tsunami_warning_centers": 6 * HOUR,
    "gdacs_global": 6 * HOUR,
}

ROW_MAX_BYTES = 2 * 1024 * 1024  # compressed; a bigger answer is not written (a warning in the log)
TABLE_MAX_BYTES = 64 * 1024 * 1024  # compressed, the whole table; a new row past it is not written
# An answer that did not change is not written again; the time of its read is, at most this often. So the age of a copy read back
# is at most this much older than the last read that answered (never younger).
TOUCH_EVERY_S = 15 * 60
# The waits before each new try of the answers that found the database locked: about ten minutes, then they are given up (the next
# fresh answer of the source is written as any other).
RETRY_AFTER_S = (5, 10, 20, 40, 60, 60, 60, 60, 60, 60, 60, 60)
# A number as the code writes a coordinate in a key: a whole degree too (``coord_str(48.0)`` is ``48``), a sign, a fraction,
# fixed decimals (``f"{lat:.2f}"``), ``repr`` (``48.0``, ``1e-05``).
_NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
# Two numbers side by side (``48,2.35``, ``-21.11, 55.53``, ``48;2``), or one named as a latitude or a longitude (``lat=48``). A key
# of a source whose answers are kept never holds two numbers that way (``massif:12``, ``atom:FR``, ``status``): a test reads them.
POSITION_KEY = re.compile(
    rf"{_NUMBER}\s*[,;]\s*{_NUMBER}|\b(?:lat|latitude|lon|lng|longitude)\s*[=:]\s*{_NUMBER}", re.IGNORECASE
)


def kept_answers_enabled() -> bool:
    """On unless ``VIGIE_KEPT_ANSWERS`` is ``0`` / ``false`` / ``no`` / ``off``."""
    return os.environ.get("VIGIE_KEPT_ANSWERS", "1").strip().lower() not in {"0", "false", "no", "off"}


def names_a_position(cache_key: str) -> bool:
    """Whether ``cache_key`` holds a latitude and a longitude: such a key is never written."""
    return POSITION_KEY.search(cache_key) is not None


def database_is_busy(exc: BaseException) -> bool:
    """Whether another writer held the lock of the database past ``busy_timeout`` ("database is locked"): worth another try."""
    code = getattr(exc, "sqlite_errorcode", None)
    return isinstance(exc, sqlite3.OperationalError) and code is not None and code & 0xFF in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)


def type_name(kind: Any) -> str:
    """The name of a type as the table keeps it (``schema``): its module and name, or how Python writes a generic one."""
    if isinstance(kind, type):
        return f"{kind.__module__}.{kind.__qualname__}"
    return repr(kind)


def models_in(value: Any) -> Iterator[BaseModel]:
    """Every pydantic model in ``value``, the model before its fields, in the order of the fields and items: the same order for an
    answer and for the copy read back from it."""
    if isinstance(value, BaseModel):
        yield value
        for name in type(value).model_fields:
            yield from models_in(getattr(value, name))
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        for field in dataclasses.fields(value):
            yield from models_in(getattr(value, field.name))
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from models_in(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from models_in(item)


def _private_of(model: BaseModel) -> dict[str, Any]:
    """The private attributes of ``model`` that are set, as JSON: a shape as WKB (hex), a text or a number as it is."""
    written: dict[str, Any] = {}
    for name, value in (model.__pydantic_private__ or {}).items():
        if value is None:
            continue
        if isinstance(value, BaseGeometry):
            written[name] = {"wkb": shapely.to_wkb(value, hex=True)}
        elif isinstance(value, (str, int, float, bool)):
            written[name] = value
        else:
            raise TypeError(f"{type(model).__name__}.{name} ({type(value).__name__}) cannot be kept for a restart")
    return written


def _private_from(written: Any) -> Any:
    return shapely.from_wkb(written["wkb"]) if isinstance(written, dict) else written


def privates(value: Any) -> list[list[Any]]:
    """``[index, attributes]`` for each model of ``value`` (``models_in``) that has private attributes set."""
    found = []
    for index, model in enumerate(models_in(value)):
        written = _private_of(model)
        if written:
            found.append([index, written])
    return found


def set_privates(value: Any, found: list[list[Any]]) -> None:
    """Set again on the models of ``value`` what ``privates`` found; raises when ``value`` has not the models it had."""
    models = list(models_in(value))
    for index, written in found:
        if index >= len(models):
            raise ValueError("the copy has fewer models than the answer it was written from")
        private = models[index].__pydantic_private__
        if private is None:
            raise ValueError(f"{type(models[index]).__name__} has no private attributes")
        for name, encoded in written.items():
            if name not in private:
                raise ValueError(f"{type(models[index]).__name__} has no private attribute {name}")
            private[name] = _private_from(encoded)


@dataclass(frozen=True)
class KeptCodec:
    """How a collector writes and reads its answer (``value``) and what it holds outside its cache (``state``, or ``None``)."""

    value: TypeAdapter[Any]
    state: Optional[TypeAdapter[Any]]
    schema: str

    @classmethod
    def of(cls, value_type: Any, state_type: Any = None) -> "KeptCodec":
        schema = type_name(value_type) if state_type is None else f"{type_name(value_type)} + {type_name(state_type)}"
        return cls(TypeAdapter(value_type), None if state_type is None else TypeAdapter(state_type), schema)

    def encode(self, value: Any, state: Any) -> bytes:
        document = {
            "value": self.value.dump_python(value, mode="json"),
            "value_private": privates(value),
            "state": None if self.state is None else self.state.dump_python(state, mode="json"),
            "state_private": [] if self.state is None else privates(state),
        }
        return zlib.compress(json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)

    def decode(self, blob: bytes) -> tuple[Any, Any]:
        """The answer and the state of a row; raises when the row cannot be read whole."""
        document = json.loads(zlib.decompress(blob))
        value = self.value.validate_python(document["value"])
        set_privates(value, document["value_private"])
        state = None
        if self.state is not None:
            state = self.state.validate_python(document["state"])
            set_privates(state, document["state_private"])
        return value, state


@dataclass(frozen=True)
class KeptRow:
    read_utc: int
    schema: str
    blob: bytes


@dataclass(frozen=True)
class KeptCopy:
    """A copy read back: the answer, what the collector held outside its cache, and the wall-clock time of the read it keeps."""

    value: Any
    state: Any
    read_utc: int


class KeptAnswers:
    """The table ``collector_kept`` of the database of the moment (``db_path()``; ``None``: a storage without a file keeps nothing)."""

    def __init__(self, db_path: Callable[[], Optional[Path]]) -> None:
        self._db_path = db_path
        self._ready: set[Path] = set()
        self._lock = threading.Lock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None  # the loop ``_turn`` and ``_retry`` belong to
        self._turn = asyncio.Lock()
        self._later: dict[tuple[str, str], Callable[[], None]] = {}  # the writes that found the database locked, the last per key
        self._retry: Optional[asyncio.Task[None]] = None

    async def keep(self, provider_id: str, cache_key: str, write: Callable[[], None]) -> None:
        """Run ``write`` (it writes the row of this key) in a thread, one at a time, and later when the database is locked.

        Reads of 37 countries that end together would each hold a thread of the process for the whole ``busy_timeout`` while another
        writer has the lock, and nothing else could run in a thread (seen in production on 2026-12-21: 14 answers not kept, the 8
        threads taken for 10 s). Here one thread at most waits, the other reads wait for their turn in the event loop; once one
        found the database locked, those that wait and those that come are put aside with it at once and ``_write_later`` writes
        them all. An error that is not a lock is raised.
        """
        loop = asyncio.get_running_loop()
        if self._loop is not loop:  # another loop (a test, a restarted server): a lock and a task belong to the one that made them
            self._loop, self._turn, self._retry = loop, asyncio.Lock(), None
            self._later.clear()
        async with self._turn:
            if self._retry is None:
                try:
                    await clock.run_blocking(write)
                    return
                except sqlite3.OperationalError as exc:
                    if not database_is_busy(exc):
                        raise
                self._retry = loop.create_task(self._write_later())
            self._later[(provider_id, cache_key)] = write  # a newer answer of the key takes the place of the one that waits

    async def _write_later(self) -> None:
        """Write what ``keep`` put aside, once the lock is free; given up after the last of ``RETRY_AFTER_S``."""
        try:
            for wait_s in RETRY_AFTER_S:
                await clock.sleep(wait_s)
                while self._later:
                    key, write = next(iter(self._later.items()))
                    try:
                        await clock.run_blocking(write)
                    except Exception as exc:
                        if database_is_busy(exc):
                            break  # still locked: the next wait
                        log.warning("the answer of %s (%s) could not be kept for a restart", *key, exc_info=True)
                    if self._later.get(key) is write:  # else a newer answer came during the write: it is written next
                        del self._later[key]
                if not self._later:
                    return
            log.warning(
                "%d answers could not be kept for a restart, the database stayed locked: %s",
                len(self._later),
                ", ".join(f"{provider_id} ({cache_key})" for provider_id, cache_key in self._later),
            )
            self._later.clear()
        finally:
            if self._retry is asyncio.current_task():
                self._retry = None

    def _connect(self) -> Optional[sqlite3.Connection]:
        path = self._db_path()
        if path is None:
            return None
        path = Path(path)
        conn = sqlite3.connect(str(path), timeout=5.0)
        conn.execute("PRAGMA busy_timeout=5000;")
        with self._lock:
            if path not in self._ready:
                with conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS collector_kept (
                            provider_id TEXT NOT NULL,
                            cache_key TEXT NOT NULL,
                            read_utc INTEGER NOT NULL,
                            schema TEXT NOT NULL,
                            value BLOB NOT NULL,
                            PRIMARY KEY (provider_id, cache_key)
                        )
                        """
                    )
                    dropped = drop_sources_no_longer_kept(conn)
                for provider_id, rows in dropped.items():
                    log.info("the %d answers of %s kept for a restart are deleted: the source is no longer kept", rows, provider_id)
                self._ready.add(path)
        return conn

    def write(self, provider_id: str, cache_key: str, read_utc: int, schema: str, blob: bytes) -> str:
        """Replace the row of ``(provider_id, cache_key)``: ``"written"``, or why not (``"too_big"``, ``"table_full"``,
        ``"no_database"``)."""
        if len(blob) > ROW_MAX_BYTES:
            return "too_big"
        conn = self._connect()
        if conn is None:
            return "no_database"
        with closing(conn):
            # The size of the table is read under the write lock (``BEGIN IMMEDIATE``): two writers at once (the threads of one
            # process, or two processes on one database) cannot both find room for the last row and pass ``TABLE_MAX_BYTES``. The
            # database is the storage's, which puts it in WAL when it starts (``storage_wal.py``; the mode stays in the file): the
            # readers of the other tables are not held by this lock, only another writer, for the time of one row (``busy_timeout``).
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT length(value) FROM collector_kept WHERE provider_id = ? AND cache_key = ?", (provider_id, cache_key)
                ).fetchone()
                (total,) = conn.execute("SELECT coalesce(sum(length(value)), 0) FROM collector_kept").fetchone()
                if total - (row[0] if row else 0) + len(blob) > TABLE_MAX_BYTES:
                    conn.execute("ROLLBACK")
                    return "table_full"
                conn.execute(
                    "INSERT OR REPLACE INTO collector_kept (provider_id, cache_key, read_utc, schema, value) VALUES (?, ?, ?, ?, ?)",
                    (provider_id, cache_key, read_utc, schema, sqlite3.Binary(blob)),
                )
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        return "written"

    def touch(self, provider_id: str, cache_key: str, read_utc: int) -> None:
        """The answer kept did not change: only the time of its read moves."""
        conn = self._connect()
        if conn is None:
            return
        with closing(conn), conn:
            conn.execute(
                "UPDATE collector_kept SET read_utc = ? WHERE provider_id = ? AND cache_key = ?", (read_utc, provider_id, cache_key)
            )

    def read(self, provider_id: str, cache_key: str) -> Optional[KeptRow]:
        conn = self._connect()
        if conn is None:
            return None
        with closing(conn):
            row = conn.execute(
                "SELECT read_utc, schema, value FROM collector_kept WHERE provider_id = ? AND cache_key = ?", (provider_id, cache_key)
            ).fetchone()
        return None if row is None else KeptRow(int(row[0]), str(row[1]), bytes(row[2]))

    def sizes(self) -> dict[tuple[str, str], int]:
        """The compressed size of each row, by ``(provider_id, cache_key)`` (for the tests and a look at the table)."""
        conn = self._connect()
        if conn is None:
            return {}
        with closing(conn):
            rows = conn.execute("SELECT provider_id, cache_key, length(value) FROM collector_kept").fetchall()
        return {(str(provider), str(key)): int(size) for provider, key, size in rows}


def drop_sources_no_longer_kept(conn: sqlite3.Connection) -> dict[str, int]:
    """Delete the rows of the sources that are not in ``KEPT_MAX_AGE_S``; the number of rows deleted, per source."""
    kept = sorted(KEPT_MAX_AGE_S)
    others = f"provider_id NOT IN ({', '.join('?' * len(kept))})"
    rows = conn.execute(f"SELECT provider_id, count(*) FROM collector_kept WHERE {others} GROUP BY provider_id", kept).fetchall()
    if rows:
        conn.execute(f"DELETE FROM collector_kept WHERE {others}", kept)
    return {str(provider): int(count) for provider, count in rows}


def attach_kept_answers(collectors: Iterable[Any], db_path: Callable[[], Optional[Path]]) -> Optional[KeptAnswers]:
    """Give the store to each collector of ``KEPT_MAX_AGE_S`` (``keep_answers``); ``None`` when ``VIGIE_KEPT_ANSWERS`` turns it off."""
    if not kept_answers_enabled():
        return None
    store = KeptAnswers(db_path)
    for collector in collectors:
        max_age_s = KEPT_MAX_AGE_S.get(getattr(collector, "provider_id", ""))
        if max_age_s is not None and hasattr(collector, "keep_answers"):
            collector.keep_answers(store, max_age_s)
    return store
