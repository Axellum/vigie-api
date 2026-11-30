"""The hourly history of each source, kept in the database (ADR 0069, ``app/services/provider_history.py``)."""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.base import BaseCollector, CollectorUnavailableError
from app.collectors.weather import OpenMeteoCollector
from app.main import FRENCH_SOURCES, french_source
from app.models.schemas import CircuitState
from app.services.provider_history import (
    FLUSH_S,
    ProviderHistory,
    keep_days_from_env,
    month_bounds,
    next_flush_in,
)
from app.services.storage_wal import SQLiteWALStorage
from tests.conftest import World
from tests.helpers import Provider, SimClock

SECRET = "s3cret-key"


class Source(BaseCollector[Any]):
    """A source read once per ``fetch``: its answers come from ``answers`` (a status code each)."""

    def __init__(self, provider: Provider, provider_id: str = "test_source") -> None:
        super().__init__(
            provider_id, "Test source", "test", ttl_seconds=1, failure_threshold=2, recovery_timeout_seconds=30,
            http_client=provider.client(),
        )
        self.secrets = (SECRET,)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        response = await self._get(client, f"https://source.test/feed?key={SECRET}")
        response.raise_for_status()
        return response.json()


def answers(*codes: int) -> Provider:
    """A provider that answers the given status codes in turn (200 with ``{}``), then 200."""
    queue = list(codes)
    return Provider(answer=lambda request: httpx.Response(queue.pop(0) if queue else 200, json={}))


async def read(collector: BaseCollector[Any], clock: SimClock, times: int = 1) -> None:
    for _ in range(times):
        clock.advance(2.0)  # past the TTL: every read asks the provider
        try:
            await collector.fetch(allow_stale_on_error=False)
        except CollectorUnavailableError:
            pass


def history(tmp_path: Path, *collectors: Any, keep_days: int = 400) -> tuple[ProviderHistory, SQLiteWALStorage]:
    storage = SQLiteWALStorage(db_path=tmp_path / "history.db")
    return ProviderHistory(lambda: storage, lambda: list(collectors), keep_days=keep_days), storage


def hour_of(clock: SimClock) -> int:
    return int(clock.time() // 3600 * 3600)


# ------------------------------------------------------------------------------------------------ the counters of a collector


async def test_a_collector_counts_its_reads_failures_requests_and_outages(sim_clock: SimClock) -> None:
    source = Source(answers(200, 503, 503, 503, 200, 503, 503))
    await read(source, sim_clock)  # a success
    assert (source.reads_total, source.failures_total, source.requests_total, source.outages_total) == (1, 0, 1, 0)
    await read(source, sim_clock, times=2)  # two failures: the circuit opens, an outage begins
    assert source.circuit_state == CircuitState.OPEN
    assert (source.failures_total, source.outages_total) == (2, 1)
    await read(source, sim_clock)  # the circuit is open: no read at all
    assert source.reads_total == 3
    sim_clock.advance(30.0)
    await read(source, sim_clock)  # the retry fails: the same outage goes on
    assert (source.reads_total, source.failures_total, source.outages_total) == (4, 3, 1)
    sim_clock.advance(30.0)
    await read(source, sim_clock)  # the provider is back
    await read(source, sim_clock, times=2)  # and fails again: a second outage
    assert (source.reads_total, source.failures_total, source.outages_total) == (7, 5, 2)
    assert source.last_failure_utc == int(sim_clock.time())
    assert source.last_failure_error is not None and SECRET not in source.last_failure_error


# ------------------------------------------------------------------------------------------------ writing the hours


async def test_the_counts_are_written_by_hour_and_add_up(sim_clock: SimClock, tmp_path: Path) -> None:
    source = Source(answers(200, 503))
    recorder, storage = history(tmp_path, source)
    await read(source, sim_clock, times=2)
    assert await recorder.flush() == 1
    assert await recorder.flush() == 0  # nothing new: nothing written
    await read(source, sim_clock)
    assert await recorder.flush() == 1
    hour = hour_of(sim_clock)
    [row] = storage.provider_hours("test_source", hour, hour + 3600)
    assert row[:7] == ("test_source", hour, 3, 1, 0, 3, 0)
    assert row[7:10] == (None, None, None)  # no self-hosted instance
    assert "503" in row[10] and SECRET not in row[10] and row[11] is not None
    assert recorder.health()["last_rows"] == 1 and recorder.health()["last_error"] is None


async def test_a_new_hour_gets_its_own_row_and_the_error_stays_with_its_hour(sim_clock: SimClock, tmp_path: Path) -> None:
    source = Source(answers(503))
    recorder, storage = history(tmp_path, source)
    await read(source, sim_clock)
    await recorder.flush()
    first_hour = hour_of(sim_clock)
    sim_clock.advance(3600.0)
    await read(source, sim_clock)  # a success
    await recorder.flush()
    rows = storage.provider_hours("test_source", first_hour, first_hour + 7200)
    assert [(row[1], row[2], row[3]) for row in rows] == [(first_hour, 1, 1), (first_hour + 3600, 1, 0)]
    assert rows[0][10] is not None and rows[1][10] is None


async def test_the_self_hosted_counts_are_written_for_open_meteo(sim_clock: SimClock, tmp_path: Path) -> None:
    collector = OpenMeteoCollector()
    collector.self_hosted_asked = True
    collector.reads_total, collector.self_hosted_calls, collector.kept_answers, collector.public_fallbacks = 5, 5, 2, 1
    recorder, storage = history(tmp_path, collector)
    await recorder.flush()
    hour = hour_of(sim_clock)
    [row] = storage.provider_hours("open_meteo_hd", hour, hour + 3600)
    assert row[2] == 5 and row[7:10] == (5, 2, 1)
    collector.reads_total = 6  # one more read, nothing else: the self-hosted counts of this write are 0, not null
    await recorder.flush()
    [row] = storage.provider_hours("open_meteo_hd", hour, hour + 3600)
    assert row[2] == 6 and row[7:10] == (5, 2, 1)


async def test_a_collector_made_anew_counts_from_zero(sim_clock: SimClock, tmp_path: Path) -> None:
    first = Source(answers())
    collectors: list[Any] = [first]
    storage = SQLiteWALStorage(db_path=tmp_path / "history.db")
    recorder = ProviderHistory(lambda: storage, lambda: collectors)
    await read(first, sim_clock, times=3)
    await recorder.flush()
    collectors[0] = Source(answers())  # the same source, a new object (its counters start again)
    await read(collectors[0], sim_clock)
    await recorder.flush()
    hour = hour_of(sim_clock)
    assert storage.provider_hours("test_source", hour, hour + 3600)[0][2] == 4


async def test_a_failed_write_keeps_its_counts_for_the_next(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = Source(answers())
    recorder, storage = history(tmp_path, source)
    await read(source, sim_clock, times=2)

    def locked(rows: Any) -> None:
        raise RuntimeError("database is locked")

    with monkeypatch.context() as patched:  # not ``monkeypatch.undo()``: it would also give back the real clock
        patched.setattr(storage, "add_provider_hours", locked)
        assert await recorder.flush() == 0 and recorder.health()["last_error"] == "RuntimeError: database is locked"
    assert await recorder.flush() == 1
    hour = hour_of(sim_clock)
    assert storage.provider_hours("test_source", hour, hour + 3600)[0][2] == 2


async def test_old_hours_are_forgotten(sim_clock: SimClock, tmp_path: Path) -> None:
    source = Source(answers())
    recorder, storage = history(tmp_path, source, keep_days=1)
    old = hour_of(sim_clock) - 3 * 86_400
    storage.add_provider_hours([("test_source", old, 1, 0, 0, 1, 0, None, None, None, None, None)])
    await read(source, sim_clock)
    await recorder.flush()
    assert storage.provider_hours("test_source", old, old + 3600) == []
    assert storage.provider_hours_summary()[0] == 1


def test_the_writes_fall_one_second_before_the_end_of_the_hour() -> None:
    assert next_flush_in(7200.0) == FLUSH_S
    assert next_flush_in(7200.0 + 3480.0) == 119.0  # 58:00 -> 59:59
    assert next_flush_in(7200.0 + 3599.5) == FLUSH_S  # the last second: the next write is the usual one


def test_keep_days_from_the_environment() -> None:
    assert keep_days_from_env({}) == 400
    assert keep_days_from_env({"VIGIE_PROVIDER_HISTORY_KEEP_DAYS": "0"}) == 0
    assert keep_days_from_env({"VIGIE_PROVIDER_HISTORY_KEEP_DAYS": "x"}) == 400


async def test_stop_writes_what_was_counted_since_the_last_write(sim_clock: SimClock, tmp_path: Path) -> None:
    source = Source(answers())
    recorder, storage = history(tmp_path, source)
    recorder.start()
    await asyncio.sleep(0)
    await read(source, sim_clock)
    await recorder.stop()
    hour = hour_of(sim_clock)
    assert storage.provider_hours("test_source", hour, hour + 3600)[0][2] == 1


# ------------------------------------------------------------------------------------------------ reading them back


def test_month_bounds() -> None:
    assert month_bounds("2026-11") == (1_793_491_200, 1_796_083_200)
    start, end = month_bounds("2026-12")
    assert (end - start) // 3600 == 744 and time.gmtime(end)[:3] == (2027, 1, 1)


async def test_the_month_sums_each_source(sim_clock: SimClock, tmp_path: Path) -> None:
    source = Source(answers(503, 503))
    other = Source(answers(), provider_id="other_source")
    recorder, storage = history(tmp_path, source, other)
    await read(source, sim_clock, times=2)  # two failures: every read of the hour failed, one outage
    await read(other, sim_clock)
    await recorder.flush()
    sim_clock.advance(3600.0)
    sim_clock.advance(30.0)
    await read(source, sim_clock)  # a success, the next hour
    await recorder.flush()
    month = time.strftime("%Y-%m", time.gmtime(sim_clock.time()))
    answer = await recorder.month(month)
    assert answer.month == month and answer.hours_observed == 2
    assert answer.hours_in_month == (answer.until_utc - answer.since_utc) // 3600
    by_id = {p.provider_id: p for p in answer.providers}
    totals = by_id["test_source"]
    assert (totals.reads, totals.failures, totals.failure_share, totals.outages) == (3, 2, 0.6667, 1)
    assert (totals.hours_read, totals.hours_with_failures, totals.hours_all_failed) == (2, 1, 1)
    assert totals.name == "Test source" and totals.last_error is not None and totals.self_hosted_calls is None
    assert by_id["other_source"].failures == 0 and by_id["other_source"].last_error is None


async def test_a_month_with_nothing_counted_is_empty(sim_clock: SimClock, tmp_path: Path) -> None:
    recorder, _ = history(tmp_path, Source(answers()))
    answer = await recorder.month("2030-01")  # not yet
    assert answer.providers == [] and answer.hours_in_month == 0 and answer.hours_observed == 0


async def test_the_hours_of_a_source_and_an_unknown_one(sim_clock: SimClock, tmp_path: Path) -> None:
    source = Source(answers(503))
    recorder, _ = history(tmp_path, source)
    await read(source, sim_clock, times=2)
    await recorder.flush()
    answer = await recorder.hours("test_source", 24)
    assert answer is not None and len(answer.hours) == 1
    assert (answer.hours[0].reads, answer.hours[0].failures) == (2, 1)
    assert answer.until_utc - answer.since_utc == 24 * 3600 and answer.last_write_utc is not None
    assert (await recorder.hours("nobody", 24)) is None


# ------------------------------------------------------------------------------------------------ the routes and the health


def test_the_routes_read_the_history(world: World) -> None:
    month = world.client.get("/v1/providers/month")
    assert month.status_code == 200 and re.fullmatch(r"\d{4}-\d{2}", month.json()["month"])
    assert world.client.get("/v1/providers/month", params={"month": "2026-13"}).status_code == 422
    history_answer = world.client.get("/v1/providers/usgs_eq/history", params={"hours": 6})
    assert history_answer.status_code == 200 and history_answer.json()["provider_id"] == "usgs_eq"
    assert world.client.get("/v1/providers/nobody/history").status_code == 404
    assert world.client.get("/v1/providers/usgs_eq/history", params={"hours": 745}).status_code == 422


def test_the_health_lists_the_open_circuits_and_those_of_france(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(world.aggregator.usgs, "circuit_state", CircuitState.OPEN)
    monkeypatch.setattr(world.aggregator.vigicrues, "circuit_state", CircuitState.OPEN)
    health = world.client.get("/v1/health").json()
    summary = health["providers_summary"]
    assert {"usgs_eq", "vigicrues_flow"} <= set(summary["circuits_open"])
    assert "vigicrues_flow" in summary["france_circuits_open"] and "usgs_eq" not in summary["france_circuits_open"]
    assert set(health["provider_history"]) == {"last_write_utc", "last_rows", "keep_days", "last_error"}


def test_the_french_sources_are_providers_of_the_code() -> None:
    """Every name of ``FRENCH_SOURCES`` is a provider id written in the code (a renamed source would leave it behind)."""
    code = "\n".join(path.read_text(encoding="utf-8") for path in Path("app").rglob("*.py") if path.name != "main.py")
    for name in FRENCH_SOURCES:
        assert f'"{name}"' in code, name
    assert french_source("meteofrance_vigilance") and not french_source("usgs_eq")
