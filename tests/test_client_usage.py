"""The anonymous count of the clients that ask the API each day (ADR 0085)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.client_usage import (
    MAX_FAMILIES_A_DAY,
    ClientCounter,
    ClientCountMiddleware,
    ClientCountPilot,
    caller_address,
    client_family,
    enabled,
    read_usage,
)

DAY = 1_797_000_000.0  # 2026-12-11 UTC
NEXT_DAY = DAY + 86_400


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def test_off_unless_the_owner_turns_it_on() -> None:
    assert enabled({}) is False
    assert enabled({"VIGIE_CLIENT_COUNT": "0"}) is False
    assert enabled({"VIGIE_CLIENT_COUNT": ""}) is False
    assert enabled({"VIGIE_CLIENT_COUNT": "1"}) is True
    assert enabled({"VIGIE_CLIENT_COUNT": "true"}) is True


@pytest.mark.parametrize(
    ("user_agent", "family"),
    [
        ("HomeAssistant/2026.12.2 aiohttp/3.12 Python/3.14", "homeassistant"),
        ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36", "mozilla"),
        ("okhttp/4.12.0", "okhttp"),
        ("python-httpx/0.28.1", "python-httpx"),
        ("", "none"),
        (None, "none"),
        ("   ", "none"),
        ("(weird)", "unknown"),
        ("a" * 200 + "/1.0", "a" * 24),
    ],
)
def test_the_family_is_the_first_word_without_version(user_agent: str | None, family: str) -> None:
    assert client_family(user_agent) == family


def test_the_address_is_the_forwarded_one_and_an_ipv6_counts_by_its_64() -> None:
    assert caller_address("203.0.113.9, 10.0.0.1", "10.0.0.2") == "203.0.113.9"
    assert caller_address(None, "10.0.0.2") == "10.0.0.2"
    assert caller_address("2001:db8:1:2:aaaa:bbbb:cccc:dddd", None) == caller_address("2001:db8:1:2:1:2:3:4", None)
    assert caller_address("2001:db8:1:2::1", None) != caller_address("2001:db8:1:3::1", None)
    assert caller_address(None, None) == ""


def test_one_caller_asking_twice_is_one_caller_and_two_reads(tmp_path: Path) -> None:
    counter = ClientCounter(tmp_path / "v.db", clock=Clock(DAY))
    counter.observe("203.0.113.1", "HomeAssistant/2026.12.2")
    counter.observe("203.0.113.1", "HomeAssistant/2026.12.3")  # another version: the same family
    counter.observe("203.0.113.2", "HomeAssistant/2026.12.2")
    counter.observe("203.0.113.1", "okhttp/4.12.0")
    assert counter.flush() == 2
    rows = {row["family"]: row for row in read_usage(tmp_path / "v.db", days=3650)}
    assert rows["homeassistant"]["callers"] == 2
    assert rows["homeassistant"]["reads"] == 3
    assert rows["okhttp"]["callers"] == 1


def test_a_flush_twice_keeps_one_row_and_the_latest_counts(tmp_path: Path) -> None:
    counter = ClientCounter(tmp_path / "v.db", clock=Clock(DAY))
    counter.observe("203.0.113.1", "HomeAssistant/1")
    counter.flush()
    counter.observe("203.0.113.2", "HomeAssistant/1")
    counter.flush()
    (row,) = read_usage(tmp_path / "v.db", days=3650)
    assert (row["callers"], row["reads"], row["runs"]) == (2, 2, 1)


def test_the_database_holds_neither_an_address_nor_a_user_agent(tmp_path: Path) -> None:
    db = tmp_path / "v.db"
    counter = ClientCounter(db, clock=Clock(DAY))
    counter.observe("203.0.113.77", "HomeAssistant/2026.12.2 SecretProduct/9.9")
    counter.flush()
    counter.flush()
    raw = b"".join(path.read_bytes() for path in tmp_path.glob("v.db*"))
    for forbidden in (b"203.0.113.77", b"203.0.113", b"SecretProduct", b"2026.12.2", b"aiohttp"):
        assert forbidden not in raw
    with sqlite3.connect(db) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(client_usage)")]
    assert columns == ["day", "family", "segment", "callers", "reads"]


def test_the_key_of_a_day_is_forgotten_once_the_day_is_over(tmp_path: Path) -> None:
    clock = Clock(DAY)
    counter = ClientCounter(tmp_path / "v.db", clock=clock)
    counter.observe("203.0.113.1", "HomeAssistant/1")
    first_key = next(iter(counter._days.values())).key
    clock.now = NEXT_DAY
    counter.observe("203.0.113.1", "HomeAssistant/1")
    counter.flush()  # the first day is written, then dropped with its key and its hashes
    assert list(counter._days) == ["2026-12-12"]
    assert next(iter(counter._days.values())).key != first_key
    days = {row["day"] for row in read_usage(tmp_path / "v.db", days=3650)}
    assert days == {"2026-12-11", "2026-12-12"}


def test_a_restart_starts_a_new_row_and_the_reader_keeps_the_largest(tmp_path: Path) -> None:
    db = tmp_path / "v.db"
    before = ClientCounter(db, clock=Clock(DAY))
    for n in range(5):
        before.observe(f"203.0.113.{n}", "HomeAssistant/1")
    before.flush()
    after = ClientCounter(db, clock=Clock(DAY + 3600))  # another run of the server, the same day
    for n in range(3):
        after.observe(f"203.0.113.{n}", "HomeAssistant/1")
    after.flush()
    (row,) = read_usage(db, days=3650)
    assert (row["callers"], row["reads"], row["runs"]) == (5, 8, 2)


def test_a_script_that_makes_up_user_agents_fills_other_not_the_table(tmp_path: Path) -> None:
    counter = ClientCounter(tmp_path / "v.db", clock=Clock(DAY))
    for n in range(MAX_FAMILIES_A_DAY + 25):
        counter.observe("203.0.113.1", f"made-up-{n:03d}/1")
    rows = counter.flush()
    assert rows == MAX_FAMILIES_A_DAY + 1
    families = {row["family"] for row in read_usage(tmp_path / "v.db", days=3650)}
    assert "other" in families


def _app(counter: ClientCounter) -> FastAPI:
    app = FastAPI()
    app.add_middleware(ClientCountMiddleware, counter=counter)

    @app.get("/v1/point")
    def point() -> dict[str, int]:
        return {"ok": 1}

    @app.get("/v1/health")
    def health() -> dict[str, int]:
        return {"ok": 1}

    @app.get("/docs-elsewhere")
    def elsewhere() -> dict[str, int]:
        return {"ok": 1}

    @app.post("/v1/point")
    def write() -> dict[str, int]:
        return {"ok": 1}

    return app


def test_the_middleware_counts_the_reads_of_v1_and_nothing_else(tmp_path: Path) -> None:
    counter = ClientCounter(tmp_path / "v.db", clock=Clock(DAY))
    client = TestClient(_app(counter))
    assert client.get("/v1/point", headers={"user-agent": "HomeAssistant/1", "x-forwarded-for": "203.0.113.5"}).status_code == 200
    assert client.get("/v1/point", headers={"user-agent": "HomeAssistant/1", "x-forwarded-for": "203.0.113.6"}).status_code == 200
    assert client.get("/v1/health", headers={"user-agent": "Gatus/5"}).status_code == 200
    assert client.get("/docs-elsewhere", headers={"user-agent": "Mozilla/5.0"}).status_code == 200
    assert client.post("/v1/point", headers={"user-agent": "curl/8"}).status_code == 200
    counter.flush()
    rows = read_usage(tmp_path / "v.db", days=3650)
    assert [(row["family"], row["callers"], row["reads"]) for row in rows] == [("homeassistant", 2, 2)]


def test_a_counter_that_fails_never_fails_the_answer(tmp_path: Path) -> None:
    counter = ClientCounter(tmp_path / "v.db", clock=Clock(DAY))

    def broken(*_: object) -> None:
        raise RuntimeError("no")

    counter.observe = broken  # type: ignore[method-assign]
    assert TestClient(_app(counter)).get("/v1/point").status_code == 200


async def test_the_pilot_writes_on_stop(tmp_path: Path) -> None:
    counter = ClientCounter(tmp_path / "v.db", clock=Clock(DAY))
    pilot = ClientCountPilot(counter, every_s=3600)
    pilot.start()
    counter.observe("203.0.113.1", "HomeAssistant/1")
    await pilot.stop()
    assert [(row["family"], row["callers"]) for row in read_usage(tmp_path / "v.db", days=3650)] == [("homeassistant", 1)]


def test_the_application_does_not_count_unless_asked() -> None:
    import app.main as main

    assert main.client_counter is None  # VIGIE_CLIENT_COUNT is not set in the tests
    assert not any(m.cls is ClientCountMiddleware for m in main.app.user_middleware)


def test_the_reader_prints_the_counts_and_says_so_when_the_table_is_missing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from app.client_usage import main

    assert main(["--db", str(tmp_path / "absent.db")]) == 1
    assert "VIGIE_CLIENT_COUNT" in capsys.readouterr().err

    counter = ClientCounter(tmp_path / "v.db")  # the real clock: the reader looks at the last days
    counter.observe("203.0.113.1", "HomeAssistant/1")
    counter.observe("203.0.113.2", "HomeAssistant/1")
    counter.observe("203.0.113.1", "okhttp/4")
    counter.flush()
    assert main(["--db", str(tmp_path / "v.db"), "--days", "3"]) == 0
    out = capsys.readouterr().out
    assert "homeassistant" in out and "okhttp" in out
    assert "203.0.113" not in out
