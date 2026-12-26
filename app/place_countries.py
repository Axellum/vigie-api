"""Which countries the API is asked about each day (complement of ADR 0085).

**The country counted is the one of the PLACE asked, never the one of the caller.** Somebody in Canada who reads the weather of Lyon
adds one to France, and where that person is is not worked out.

Off unless ``VIGIE_PLACE_COUNTRY_COUNT=1``. When it is on, an accepted ``GET /v1/point`` or ``GET /v1/points`` adds one to the
country of its place, worked out from the borders bundled with the API (``app/services/geoindex.py``: no request to anybody). A
request that names several places adds one to each country it names, once. The position is used for that and forgotten.

- **A country is named only once ``MIN_CALLERS`` different callers asked about it that day**; until then its reads go to ``other``. A
  number of reads would not do: one home asks over a hundred times a day. To tell callers apart, the hash ``app/callers.py`` already
  makes of an address (under a key drawn at the start of the process and never written) is held in memory, at most ``MIN_CALLERS - 1``
  a country, until the country is named or the day is over.
- What is written is a power of ten (``100`` is "100 to 999"), never the exact number.
- It is not crossed with the software that asks (``client_usage``): that would say where the only user of a software looks.

The site's server and the checks on the machine are not counted: they come without ``X-Forwarded-For``, hence without a caller, and
the read-ahead of the towns goes through no route. An instance with no proxy counts nothing.

Read it with ``python -m app.place_countries [--days N] [--db PATH]`` on the server. Nothing serves it over HTTP, no metric and no log
line holds a country.
"""

from __future__ import annotations

import argparse
import logging
import os
import secrets
import sqlite3
import sys
import threading
import time
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional, Protocol

logger = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_PLACE_COUNTRY_COUNT"
#: Under this number of different callers in a day (of one run of the server), a country is not named. Five, because one person can
#: be three: the home over IPv4, the same home over IPv6, and the phone outside.
MIN_CALLERS = 5
#: How long a day is kept: thirteen months, to compare a month with the same one a year before.
KEEP_DAYS = 396
OTHER = "other"  # the countries fewer than MIN_CALLERS asked about, together
NO_COUNTRY = "none"  # a place in no country and near none (the open sea)


class Countries(Protocol):
    """What tells the country of a place (``CountryIndex``)."""

    def country_at(self, lat: float, lon: float) -> Optional[str]: ...


def enabled(environ: Optional[dict[str, str]] = None) -> bool:
    """True when the instance's owner turned the count on (off by default)."""
    value = (environ if environ is not None else os.environ).get(ENV_FLAG, "")
    return value.strip().lower() in ("1", "true", "yes", "on")


def at_least(reads: int) -> int:
    """The power of ten at or under ``reads`` (0 for none): 10 for 10 to 99, 100 for 100 to 999."""
    return 10 ** (len(str(reads)) - 1) if reads > 0 else 0


@dataclass
class _Country:
    reads: int = 0
    named: bool = False
    callers: set[bytes] = field(default_factory=set)  # emptied as soon as the country is named

    def note(self, caller: bytes) -> None:
        self.reads += 1
        if not self.named:
            self.callers.add(caller)
            if len(self.callers) >= MIN_CALLERS:
                self.named = True
                self.callers.clear()


def told(countries: dict[str, _Country]) -> dict[str, int]:
    """What may be written of a day: the countries enough callers asked about, by power of ten, the rest together under ``other``."""
    named = {code: at_least(country.reads) for code, country in countries.items() if country.named}
    rest = sum(country.reads for country in countries.values() if not country.named)
    return {**named, OTHER: at_least(rest)} if rest else named


def _utc_day(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")


def _days_before(now: float, days: int) -> str:
    return (datetime.fromtimestamp(now, tz=timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")


_FORGET = "DELETE FROM place_country_usage WHERE day < ?"


def forget_old(db_path: Optional[str | Path] = None, now: Optional[float] = None) -> int:
    """Delete the days older than ``KEEP_DAYS``. Called at the start even when the count is off: turned off, it still lets go."""
    from app.services.storage_wal import default_db_path

    path = default_db_path() if db_path is None else Path(db_path)
    try:
        with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=rw", uri=True, timeout=5.0)) as conn, conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'place_country_usage'").fetchone():
                return 0  # the count was never on here
            return conn.execute(_FORGET, (_days_before(time.time() if now is None else now, KEEP_DAYS),)).rowcount
    except sqlite3.Error:
        logger.warning("place country count: the old days could not be deleted", exc_info=True)
        return 0


class PlaceCountryCounter:
    """The reads of the day by country of the place, in memory, and their orders of magnitude, in the API's database."""

    def __init__(
        self,
        db_path: Optional[str | Path] = None,
        countries: Optional[Countries] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        from app.services.geoindex import default_countries
        from app.services.storage_wal import default_db_path

        self.db_path = default_db_path() if db_path is None else Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._countries: Countries = default_countries() if countries is None else countries
        self._countries.country_at(0.0, 0.0)  # what it builds at its first use is built now, not during a request
        self._clock = clock
        self._segment = secrets.randbits(31)  # one value per run of the server, shared with no other table: a restart starts new rows
        self._days: dict[str, dict[str, _Country]] = {}
        self._lock = threading.Lock()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS place_country_usage (
                    day TEXT NOT NULL,
                    country TEXT NOT NULL,
                    segment INTEGER NOT NULL,
                    reads_at_least INTEGER NOT NULL,
                    PRIMARY KEY (day, country, segment)
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return conn

    def note(self, places: Iterable[tuple[float, float]], caller: Optional[bytes]) -> None:
        """One read of ``places`` by ``caller`` (``app.callers.current_caller``): one for each country among them. Never raises,
        keeps no place, says none in a log. ``None`` is a request that came through no proxy, one of our own: not counted."""
        if caller is None:
            return
        try:
            asked = {self._countries.country_at(lat, lon) or NO_COUNTRY for lat, lon in places}
            with self._lock:
                day = self._days.setdefault(_utc_day(self._clock()), {})
                for code in asked:
                    day.setdefault(code, _Country()).note(caller)
        except Exception as error:  # counting never gets in the way of an answer; the message could hold a position: not logged
            logger.warning("place country count: a read could not be counted (%s)", type(error).__name__)

    def flush(self) -> int:
        """Write what may be told of the days held, then forget the days that are over. Rows written."""
        now = self._clock()
        today = _utc_day(now)
        with self._lock:
            for name, countries in self._days.items():
                if name < today:  # the callers of a day that is over go now, even when the write below fails
                    for country in countries.values():
                        country.callers.clear()
            days = {name: told(countries) for name, countries in self._days.items()}
        rows = [(name, country, self._segment, reads) for name, day in days.items() for country, reads in day.items()]
        with closing(self._connect()) as conn, conn:
            # The rows of this run are written anew: a country leaves "other" once enough callers asked about it
            conn.executemany("DELETE FROM place_country_usage WHERE day = ? AND segment = ?", [(name, self._segment) for name in days])
            conn.executemany("INSERT INTO place_country_usage VALUES (?, ?, ?, ?)", rows)
            conn.execute(_FORGET, (_days_before(now, KEEP_DAYS),))
        with self._lock:
            for name in days:
                if name < today:
                    del self._days[name]
        return len(rows)


def read_usage(db_path: str | Path, days: int = 14, now: Optional[float] = None) -> list[dict[str, object]]:
    """The last ``days`` days, one row per day and country, newest first, the most read first.

    ``reads_at_least`` is the sum of the lower bounds of the day's runs of the server: a lower bound too.
    """
    since = _days_before(time.time() if now is None else now, max(days - 1, 0))
    with closing(sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)) as conn:
        found = conn.execute(
            "SELECT day, country, SUM(reads_at_least) FROM place_country_usage WHERE day >= ? "
            "GROUP BY day, country ORDER BY day DESC, SUM(reads_at_least) DESC, country",
            (since,),
        ).fetchall()
    return [{"day": day, "country": country, "reads_at_least": reads} for day, country, reads in found]


def main(argv: Optional[list[str]] = None) -> int:
    """Print the countries of the places asked in the last days."""
    from app.services.storage_wal import default_db_path

    parser = argparse.ArgumentParser(
        prog="python -m app.place_countries", description="The countries of the places asked, never of the callers (ADR 0085)."
    )
    parser.add_argument("--days", type=int, default=14, help="how many days back (default 14)")
    parser.add_argument("--db", type=Path, default=None, help="the database (default: VIGIE_DB_PATH, else vigie.db)")
    args = parser.parse_args(argv)
    db = args.db or default_db_path()
    try:
        rows = read_usage(db, days=args.days)
    except sqlite3.Error as error:  # a missing database or table: the count was never turned on here
        print(f"Nothing to read in {db}: {error}. Is {ENV_FLAG}=1 set on this instance?", file=sys.stderr)
        return 1
    if not rows:
        print(f"No count in the last {args.days} days ({db}).")
        return 0
    print("The country is the one of the place asked, not of the caller. Reads: at least this many.")
    print(f"{'day (UTC)':<11}{'country':<9}{'reads':>9}")
    for row in rows:
        print(f"{row['day']:<11}{row['country']:<9}{row['reads_at_least']:>8}+")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
