"""The count of the countries of the places asked, never of the callers (complement of ADR 0085)."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import place_countries
from app.client_usage import ClientCountPilot
from app.place_countries import KEEP_DAYS, MIN_CALLERS, PlaceCountryCounter, at_least, enabled, forget_old, read_usage
from app.services.geoindex import default_countries

DAY = 1_797_000_000.0  # 2026-12-11 UTC
LYON, OSLO, REYKJAVIK, MID_ATLANTIC = (45.76, 4.83), (59.91, 10.75), (64.15, -21.94), (30.0, -40.0)


def _proxy(caller: int = 77) -> dict[str, str]:
    return {"x-forwarded-for": f"203.0.113.{caller}", "user-agent": "SecretProduct/9.9"}


class Clock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _rows(db: Path, now: float = DAY) -> dict[str, object]:
    return {str(row["country"]): row["reads_at_least"] for row in read_usage(db, days=1, now=now)}


def _note(counter: PlaceCountryCounter, times: int, *places: tuple[float, float], callers: int = MIN_CALLERS) -> None:
    """``times`` reads of ``places``, by ``callers`` different callers in turn."""
    for n in range(times):
        counter.note(places, bytes([n % callers]))


def _reads(counter: PlaceCountryCounter) -> dict[str, int]:
    (day,) = counter._days.values()
    return {code: country.reads for code, country in day.items()}


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "v.db"


@pytest.fixture
def counter(db: Path) -> PlaceCountryCounter:
    return PlaceCountryCounter(db, clock=Clock(DAY))


def test_off_unless_the_owner_turns_it_on() -> None:
    assert not enabled({})
    assert not enabled({"VIGIE_PLACE_COUNTRY_COUNT": "0"})
    assert not enabled({"VIGIE_CLIENT_COUNT": "1"})  # the other count does not turn this one on
    assert enabled({"VIGIE_PLACE_COUNTRY_COUNT": "1"})
    assert main.place_country_counter is None and main.place_country_pilot is None


@pytest.mark.parametrize(("reads", "written"), [(0, 0), (1, 1), (9, 1), (10, 10), (99, 10), (100, 100), (12_345, 10_000)])
def test_a_number_is_written_as_the_power_of_ten_under_it(reads: int, written: int) -> None:
    assert at_least(reads) == written


def test_one_home_that_asks_all_day_does_not_name_its_country(counter: PlaceCountryCounter, db: Path) -> None:
    _note(counter, 144, REYKJAVIK, callers=1)  # the Home Assistant integration, every ten minutes
    _note(counter, 144, OSLO, callers=MIN_CALLERS - 1)
    _note(counter, 20, LYON, callers=MIN_CALLERS)
    counter.flush()
    assert _rows(db) == {"FR": 10, "other": 100}


def test_the_hashes_of_the_callers_are_few_and_go(db: Path) -> None:
    clock = Clock(DAY)
    counter = PlaceCountryCounter(db, clock=clock)
    _note(counter, 50, OSLO, callers=MIN_CALLERS - 1)
    _note(counter, 50, LYON, callers=50)
    (day,) = counter._days.values()
    assert len(day["NO"].callers) == MIN_CALLERS - 1
    assert day["FR"].named and day["FR"].callers == set()  # named: nobody is held any more
    clock.now += 86_400
    counter.flush()
    assert counter._days == {}


def test_the_country_is_the_one_of_the_place(counter: PlaceCountryCounter, db: Path) -> None:
    _note(counter, 10, LYON)
    _note(counter, 10, MID_ATLANTIC)
    counter.flush()
    assert _rows(db) == {"FR": 10, "none": 10}


def test_several_places_add_one_to_each_country_among_them(counter: PlaceCountryCounter, db: Path) -> None:
    _note(counter, 10, LYON, (48.85, 2.35), (43.6, 1.44), OSLO)  # three places in France: ten reads of France, not thirty
    assert _reads(counter) == {"FR": 10, "NO": 10}


def test_a_read_that_came_through_no_proxy_is_ours(counter: PlaceCountryCounter) -> None:
    counter.note([LYON], None)
    assert counter._days == {}


def test_a_country_leaves_other_once_enough_callers_asked(counter: PlaceCountryCounter, db: Path) -> None:
    _note(counter, 12, OSLO, callers=MIN_CALLERS - 1)
    counter.flush()
    assert _rows(db) == {"other": 10}
    counter.note([OSLO], b"one more")
    counter.flush()
    assert _rows(db) == {"NO": 10}  # and the row "other" of before is gone


def test_the_database_holds_no_position_and_no_exact_number(counter: PlaceCountryCounter, db: Path) -> None:
    _note(counter, 37, LYON)
    counter.flush()
    with closing(sqlite3.connect(db)) as conn:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(place_country_usage)")]
        rows = conn.execute("SELECT * FROM place_country_usage").fetchall()
    assert columns == ["day", "country", "segment", "reads_at_least"]
    assert rows == [("2026-12-11", "FR", counter._segment, 10)]
    assert counter._segment != PlaceCountryCounter(db, clock=Clock(DAY))._segment  # not the time of the start, which client_usage holds


def test_a_day_that_is_over_is_written_then_forgotten(db: Path) -> None:
    clock = Clock(DAY)
    counter = PlaceCountryCounter(db, clock=clock)
    _note(counter, 10, LYON)
    clock.now = DAY + 86_400
    _note(counter, 10, OSLO)
    counter.flush()
    assert list(counter._days) == ["2026-12-12"]
    assert [(row["day"], row["country"]) for row in read_usage(db, days=2, now=clock.now)] == [("2026-12-12", "NO"), ("2026-12-11", "FR")]


def test_a_write_that_fails_loses_nothing(counter: PlaceCountryCounter, db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _note(counter, 10, LYON)

    def broken() -> sqlite3.Connection:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(counter, "_connect", broken)
        with pytest.raises(sqlite3.OperationalError):
            counter.flush()
    counter.flush()
    assert _rows(db) == {"FR": 10}


def test_the_callers_of_a_day_that_is_over_go_even_when_the_write_fails(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = Clock(DAY)
    counter = PlaceCountryCounter(db, clock=clock)
    _note(counter, 10, OSLO, callers=1)
    clock.now += 86_400

    def broken() -> sqlite3.Connection:
        raise sqlite3.OperationalError("database is locked")

    with monkeypatch.context() as patch:
        patch.setattr(counter, "_connect", broken)
        with pytest.raises(sqlite3.OperationalError):
            counter.flush()
    assert counter._days["2026-12-11"]["NO"].callers == set()
    counter.flush()
    assert _rows(db) == {"other": 10}  # the number itself was not lost


def test_the_runs_of_a_day_add_up_and_old_days_go(db: Path) -> None:
    clock = Clock(DAY)
    _note(first := PlaceCountryCounter(db, clock=clock), 10, LYON)
    first.flush()
    clock.now += 3600
    _note(second := PlaceCountryCounter(db, clock=clock), 20, LYON)
    second.flush()
    assert _rows(db) == {"FR": 20}
    clock.now = DAY + (KEEP_DAYS + 1) * 86_400
    second.flush()
    assert read_usage(db, days=5000, now=clock.now) == []


def test_the_old_days_go_even_when_the_count_is_off(counter: PlaceCountryCounter, db: Path, tmp_path: Path) -> None:
    _note(counter, 10, LYON)
    counter.flush()
    assert forget_old(db, now=DAY + KEEP_DAYS * 86_400) == 0
    assert forget_old(db, now=DAY + (KEEP_DAYS + 1) * 86_400) == 1
    assert _rows(db) == {}
    assert forget_old(tmp_path / "absent.db") == 0  # never on: no database is made
    assert not (tmp_path / "absent.db").exists()


def test_the_application_starts_the_count_or_forgets_its_old_days(
    counter: PlaceCountryCounter, db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forgotten: list[bool] = []
    monkeypatch.setattr(place_countries, "forget_old", lambda: forgotten.append(True))
    with TestClient(main.app):
        assert forgotten == [True]  # off, as in every other test
    pilot = ClientCountPilot(counter, every_s=3600)
    monkeypatch.setattr(main, "place_country_pilot", pilot)
    with TestClient(main.app):
        assert pilot._task is not None and not pilot._task.done()
        _note(counter, 10, LYON)
    assert _rows(db) == {"FR": 10}  # written when the application stops
    assert forgotten == [True]


def test_a_count_that_fails_says_no_position(counter: PlaceCountryCounter, caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        def country_at(self, lat: float, lon: float) -> str:
            raise ValueError(f"cannot place {lat}, {lon}")

    counter._countries = Broken()
    with caplog.at_level(logging.DEBUG):
        counter.note([LYON], b"x")
    assert "ValueError" in caplog.text
    assert "45.7" not in caplog.text and "4.83" not in caplog.text


@pytest.fixture
def client(counter: PlaceCountryCounter, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The real application with the count on, the weather itself left out (its services answer nothing)."""

    async def nothing(*args: object, **kwargs: object) -> None:
        raise main.HTTPException(status_code=503, detail="not in this test")

    monkeypatch.setattr(main, "place_country_counter", counter)
    monkeypatch.setattr(main.aggregator, "build_point_response", nothing)
    monkeypatch.setattr(main.aggregator, "build_points_response", nothing)
    return TestClient(main.app)


def test_the_two_routes_count_what_the_proxy_brings_and_nothing_else(client: TestClient, counter: PlaceCountryCounter) -> None:
    point, points = "/v1/point?lat=45.76&lon=4.83", "/v1/points?at=45.76,4.83&at=59.91,10.75"
    assert client.get(point).status_code == 503  # no X-Forwarded-For: the site's server
    assert client.get(points).status_code == 503
    assert counter._days == {}
    client.get(point, headers=_proxy())
    client.get(points, headers=_proxy())
    assert client.get("/v1/point?lat=95&lon=0", headers=_proxy()).status_code == 422  # refused: not counted
    assert _reads(counter) == {"FR": 2, "NO": 1}


def test_nothing_of_the_caller_or_the_place_is_on_disk_or_in_the_metrics(client: TestClient, counter: PlaceCountryCounter, db: Path) -> None:
    for n in range(12):
        client.get("/v1/point?lat=64.15&lon=-21.94", headers=_proxy(n))
    counter.flush()
    raw = b"".join(path.read_bytes() for path in db.parent.glob("v.db*"))
    assert b"IS" in raw
    for forbidden in (b"203.0.113", b"SecretProduct", b"secretproduct", b"64.1", b"21.9"):
        assert forbidden not in raw
    assert "place_countr" not in client.get("/metrics").text


async def test_the_pilot_writes_on_stop(counter: PlaceCountryCounter, db: Path) -> None:
    pilot = ClientCountPilot(counter, every_s=3600)
    pilot.start()
    _note(counter, 10, LYON)
    await pilot.stop()
    assert _rows(db) == {"FR": 10}


def test_country_at_agrees_with_the_list_of_the_countries_near() -> None:
    index = default_countries()
    for place, code in ((LYON, "FR"), (OSLO, "NO"), (REYKJAVIK, "IS"), (MID_ATLANTIC, None), ((43.29, 5.30), "FR"), ((-21.1, 55.5), "RE")):
        assert index.country_at(*place) == code
        near = index.countries_for_point(*place)
        assert (code in near) if code else near == []


def test_the_reader_prints_the_counts_and_says_whose_country(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert place_countries.main(["--db", str(tmp_path / "absent.db")]) == 1
    assert "VIGIE_PLACE_COUNTRY_COUNT" in capsys.readouterr().err
    counter = PlaceCountryCounter(tmp_path / "v.db")  # the real clock: the reader looks at the last days
    assert place_countries.main(["--db", str(tmp_path / "v.db")]) == 0
    assert "No count" in capsys.readouterr().out
    _note(counter, 120, LYON)
    counter.flush()
    assert place_countries.main(["--db", str(tmp_path / "v.db"), "--days", "3"]) == 0
    out = capsys.readouterr().out
    assert "not of the caller" in out and "FR" in out and "100+" in out and "120" not in out
