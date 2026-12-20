"""Two writers of the table ``collector_kept`` at once never pass ``TABLE_MAX_BYTES`` (R12, review of #366).

The size of the table is read, then the row written. Without the write lock taken first, a second writer (another thread, or another
process on the same database) can write between the two: both found room for the last row, and the table passes its maximum. The
test makes that second writer write at the worst moment, just before the first one writes its row.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from app.collectors import kept as K


def test_a_second_writer_between_the_size_read_and_the_write_never_passes_the_maximum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "vigie.db"
    sqlite3.connect(db).execute("PRAGMA journal_mode=WAL;").fetchone()  # as the storage leaves vigie.db
    monkeypatch.setattr(K, "TABLE_MAX_BYTES", 1000)
    first, second = K.KeptAnswers(lambda: db), K.KeptAnswers(lambda: db)
    outcome: dict[str, str] = {}
    connect = sqlite3.connect
    armed = [True]
    others: list[threading.Thread] = []

    def other_writer() -> None:
        outcome["second"] = second.write("gdacs_global", "global", 1, "s", b"y" * 600)

    class FirstConnection(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:  # type: ignore[override]
            if armed[0] and sql.startswith("INSERT OR REPLACE INTO collector_kept"):
                armed[0] = False
                thread = threading.Thread(target=other_writer)
                others.append(thread)
                thread.start()
                thread.join(timeout=1.0)  # the second writer writes now, unless the first holds the write lock
            return super().execute(sql, *args)

    def connect_first(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        return connect(*args, factory=FirstConnection, **kwargs)

    monkeypatch.setattr(K.sqlite3, "connect", connect_first)
    outcome["first"] = first.write("nhc_storms", "status", 1, "s", b"x" * 600)
    monkeypatch.setattr(K.sqlite3, "connect", connect)
    others[0].join(timeout=10)  # with the lock, the second writer waited for the first one to end

    assert outcome == {"first": "written", "second": "table_full"}
    assert sum(first.sizes().values()) == 600 <= K.TABLE_MAX_BYTES
