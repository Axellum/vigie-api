"""How many clients ask the API each day, without knowing which (ADR 0085).

Off unless ``VIGIE_CLIENT_COUNT=1``. When it is on, a read of ``/v1`` (not ``/v1/health``) adds its caller to a set of the day,
kept in memory only, under the *family* of the client: the first word of its ``User-Agent`` (``HomeAssistant``, ``Mozilla``,
``okhttp``...), never the whole header and never a version. The set holds a short keyed hash of the address, made with a random
key drawn for the day and never written anywhere; at midnight the key is forgotten, so the hashes can no longer be matched with
any address, not even by the person who runs the server. What reaches the database is a count: for a day and a family, how many
different callers and how many reads (table ``client_usage``). No address, no header, no path, no position.

Read the counts with ``python -m app.client_usage [--days N] [--db PATH]`` (inside the image: ``podman exec vigie-api python -m app.client_usage``).

A count of callers is a count of addresses, not of people: several clients behind one home address count once, one phone that
changes address counts twice. It is an order of magnitude, said as such in ``docs/``. After a restart the day's set starts again:
the day then holds one row per run of the server and the reader keeps the largest (a lower bound), see ``read_usage``.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import logging
import os
import re
import sqlite3
import sys
import threading
import time
from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Protocol

from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_CLIENT_COUNT"
#: Families a day holds at most: a script that makes up user agents fills a day with "other", not the memory or the disk.
MAX_FAMILIES_A_DAY = 40
#: Callers kept per family and day (8 bytes each): the memory guard, far above the number of clients of an instance.
MAX_CALLERS_PER_FAMILY = 100_000
FLUSH_EVERY_S = 600.0

_PRODUCT = re.compile(r"^([A-Za-z][A-Za-z0-9_.+-]{0,23})")
_NOT_COUNTED = ("/v1/health",)


def enabled(environ: Optional[dict[str, str]] = None) -> bool:
    """True when the instance's owner turned the count on (off by default)."""
    value = (environ if environ is not None else os.environ).get(ENV_FLAG, "")
    return value.strip().lower() in ("1", "true", "yes", "on")


def client_family(user_agent: Optional[str]) -> str:
    """The first word of a User-Agent, in lower case (``HomeAssistant/2026.12.2 aiohttp/3.9`` -> ``homeassistant``).

    ``none`` for no header, ``unknown`` for one that does not start with a word. The version and the rest are dropped here, before
    anything is counted.
    """
    if not user_agent or not user_agent.strip():
        return "none"
    found = _PRODUCT.match(user_agent.strip())
    return found.group(1).lower() if found else "unknown"


def caller_address(forwarded_for: Optional[str], peer: Optional[str]) -> str:
    """The address to count: the first of ``X-Forwarded-For`` (the proxy of the project sets it), else the peer's.

    An IPv6 address counts by its /64, as the proxy's rate limit does (a device has a whole /64 and changes inside it).
    """
    raw = (forwarded_for or "").split(",")[0].strip() or (peer or "")
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return raw
    if address.version == 6:
        return str(ipaddress.ip_network(f"{address}/64", strict=False).network_address)
    return str(address)


@dataclass
class _Day:
    key: bytes = field(default_factory=lambda: os.urandom(16))
    callers: dict[str, set[bytes]] = field(default_factory=dict)
    reads: dict[str, int] = field(default_factory=dict)


def _utc_day(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")


class ClientCounter:
    """The callers of the day, in memory, and their counts, in the API's database."""

    def __init__(self, db_path: Optional[str | Path] = None, clock: Callable[[], float] = time.time) -> None:
        from app.services.storage_wal import default_db_path

        self.db_path = default_db_path() if db_path is None else Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._clock = clock
        self._segment = int(clock())  # one value per run of the server: a restart starts a new row
        self._days: dict[str, _Day] = {}
        self._lock = threading.Lock()
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS client_usage (
                    day TEXT NOT NULL,
                    family TEXT NOT NULL,
                    segment INTEGER NOT NULL,
                    callers INTEGER NOT NULL,
                    reads INTEGER NOT NULL,
                    PRIMARY KEY (day, family, segment)
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def observe(self, address: str, user_agent: Optional[str]) -> None:
        """Count one read from ``address`` under the family of ``user_agent``. Keeps neither of them."""
        family = client_family(user_agent)
        with self._lock:
            day = self._days.setdefault(_utc_day(self._clock()), _Day())
            if family not in day.callers and len(day.callers) >= MAX_FAMILIES_A_DAY:
                family = "other"
            day.reads[family] = day.reads.get(family, 0) + 1
            seen = day.callers.setdefault(family, set())
            if len(seen) < MAX_CALLERS_PER_FAMILY:
                seen.add(hashlib.blake2b(address.encode(), digest_size=8, key=day.key).digest())

    def flush(self) -> int:
        """Write the counts of the days held, forget the keys and sets of the days that are over. Rows written."""
        today = _utc_day(self._clock())
        with self._lock:
            rows = [
                (name, family, self._segment, len(day.callers[family]), day.reads[family])
                for name, day in self._days.items()
                for family in day.callers
            ]
            for name in [name for name in self._days if name < today]:
                del self._days[name]  # the key of that day goes with it
        if rows:
            with closing(self._connect()) as conn, conn:
                conn.executemany("INSERT OR REPLACE INTO client_usage VALUES (?, ?, ?, ?, ?)", rows)
        return len(rows)


class ClientCountMiddleware:
    """Counts the reads of ``/v1`` (but not the health check) on their way, and changes nothing about them."""

    def __init__(self, app: ASGIApp, counter: ClientCounter) -> None:
        self.app = app
        self.counter = counter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("method") == "GET":
            path = scope.get("path", "")
            if path.startswith("/v1/") and path not in _NOT_COUNTED:
                headers = {name: value for name, value in scope.get("headers", ()) if name in (b"x-forwarded-for", b"user-agent")}
                peer = scope["client"][0] if scope.get("client") else None
                address = caller_address(headers.get(b"x-forwarded-for", b"").decode("latin-1") or None, peer)
                try:
                    self.counter.observe(address, headers.get(b"user-agent", b"").decode("latin-1") or None)
                except Exception:  # counting never gets in the way of an answer
                    logger.warning("client count: a read could not be counted", exc_info=True)
        await self.app(scope, receive, send)


class Flushed(Protocol):
    """A count held in memory and written from time to time (``ClientCounter``, ``PlaceCountryCounter``)."""

    def flush(self) -> int: ...


class ClientCountPilot:
    """Writes the counts every ``FLUSH_EVERY_S`` while the application runs, and once more when it stops."""

    def __init__(self, counter: Flushed, every_s: float = FLUSH_EVERY_S) -> None:
        self.counter = counter
        self.every_s = every_s
        self._task: Optional[asyncio.Task[None]] = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self._flush()

    async def _flush(self) -> None:
        try:
            await asyncio.to_thread(self.counter.flush)
        except Exception:  # a database that cannot be written loses a count, not the API
            logger.warning("client count: the counts of %s could not be written", type(self.counter).__name__, exc_info=True)

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.every_s)
            await self._flush()


def read_usage(db_path: str | Path, days: int = 14) -> list[dict[str, object]]:
    """The counts of the last ``days`` days, one row per day and family, newest first.

    ``callers`` is the largest of the day's rows (one per run of the server: a lower bound when the server restarted), ``reads`` their sum.
    """
    since = _utc_day(time.time() - max(days - 1, 0) * 86400)
    with closing(sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)) as conn:
        found = conn.execute(
            "SELECT day, family, MAX(callers), SUM(reads), COUNT(*) FROM client_usage WHERE day >= ? "
            "GROUP BY day, family ORDER BY day DESC, MAX(callers) DESC",
            (since,),
        ).fetchall()
    return [{"day": d, "family": f, "callers": c, "reads": r, "runs": n} for d, f, c, r, n in found]


def main(argv: Optional[list[str]] = None) -> int:
    """Print the counts of the last days, one row per day and family, then the average and the largest per family."""
    from app.services.storage_wal import default_db_path

    parser = argparse.ArgumentParser(prog="python -m app.client_usage", description="The anonymous count of the clients of this instance (ADR 0085).")
    parser.add_argument("--days", type=int, default=14, help="how many days back (default 14)")
    parser.add_argument("--db", type=Path, default=None, help="the database (default: VIGIE_DB_PATH, else vigie.db)")
    args = parser.parse_args(argv)
    db = args.db or default_db_path()
    try:
        rows = read_usage(db, days=args.days)
    except Exception as error:  # a missing database or table: the count was never turned on here
        print(f"Nothing to read in {db}: {error}. Is {ENV_FLAG}=1 set on this instance?", file=sys.stderr)
        return 1
    if not rows:
        print(f"No count in the last {args.days} days ({db}).")
        return 0
    print(f"{'day (UTC)':<11}{'family':<26}{'callers':>8}{'reads':>9}  note")
    per_family: dict[str, list[int]] = defaultdict(list)
    for row in rows:
        note = f"{row['runs']} runs: lower bound" if int(str(row["runs"])) > 1 else ""
        print(f"{row['day']:<11}{row['family']:<26}{row['callers']:>8}{row['reads']:>9}  {note}")
        per_family[str(row["family"])].append(int(str(row["callers"])))
    print()
    print("Per family, over the days read (callers a day: average, largest):")
    for family, counts in sorted(per_family.items(), key=lambda item: -max(item[1])):
        print(f"  {family:<26}{sum(counts) / len(counts):>7.1f}{max(counts):>7}   ({len(counts)} days)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
