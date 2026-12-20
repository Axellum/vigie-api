"""The hourly history of each source, kept in the database (ADR 0069).

The collectors count since the start: their reads, failures, outages and requests (``BaseCollector.reads_total``,
``failures_total``, ``outages_total``, ``requests_total``, ``budget_refusals``) and, for Open-Meteo, their use of a self-hosted
instance (ADR 0039). Those counters live in memory and start from zero at each restart. Every ``FLUSH_S`` seconds, and one second
before the end of each UTC hour, ``ProviderHistory.flush`` adds what each collector counted since its previous write to the row
of its source for the current hour (``provider_hours``, with the last failure of the hour). A restart loses at most the counts
of the last ``FLUSH_S`` seconds, and ``GET /v1/providers/month`` can say how often a source failed over a month.

All of it is Vigie's own count of its own requests: nothing comes from a provider.
"""

from __future__ import annotations

import asyncio
import calendar
import contextlib
import logging
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Callable, Optional

from app import clock
from app.models.provider_history import (
    ProviderHistoryResponse,
    ProviderHour,
    ProviderMonthResponse,
    ProviderMonthTotals,
)
from app.public_errors import public_error
from app.services.storage_wal import PROVIDER_HOUR_COLUMNS, SQLiteWALStorage

log = logging.getLogger(__name__)

# How often the counts are written. A restart loses at most this much of them; 12 writes an hour of about 70 small rows.
FLUSH_S = 300.0
KEEP_DAYS_ENV = "VIGIE_PROVIDER_HISTORY_KEEP_DAYS"
# Thirteen months: a month can be read next to the same month of the year before. ``0`` keeps everything.
DEFAULT_KEEP_DAYS = 400
MAX_HOURS = 744  # 31 days: the most ``GET /v1/providers/{provider_id}/history`` gives at once
PRUNE_EVERY_S = 86_400.0


def keep_days_from_env(env: Optional[Mapping[str, str]] = None) -> int:
    """``VIGIE_PROVIDER_HISTORY_KEEP_DAYS``: days of history kept (``0``: everything); ``DEFAULT_KEEP_DAYS`` when unset or unreadable."""
    raw = ((env if env is not None else os.environ).get(KEEP_DAYS_ENV) or "").strip()
    if not raw:
        return DEFAULT_KEEP_DAYS
    try:
        return max(0, int(raw))
    except ValueError:
        return DEFAULT_KEEP_DAYS


def next_flush_in(now: float, every: float = FLUSH_S) -> float:
    """Seconds to the next write: ``every`` at most, and one second before the end of the UTC hour, so that the counts of an hour
    are written in its own row (those of its last second go to the next hour)."""
    until_end = (now // 3600 + 1) * 3600 - 1.0 - now
    return until_end if 0 < until_end <= every else every


@dataclass(frozen=True)
class Counted:
    """The counters of a collector at one moment (``None``: it asked no self-hosted instance)."""

    reads: int = 0
    failures: int = 0
    outages: int = 0
    requests: int = 0
    budget_refusals: int = 0
    self_hosted_calls: Optional[int] = None
    kept_answers: Optional[int] = None
    public_fallbacks: Optional[int] = None
    last_failure_utc: Optional[int] = None

    @classmethod
    def of(cls, collector: Any) -> "Counted":
        asked = bool(getattr(collector, "self_hosted_asked", False))
        return cls(
            reads=collector.reads_total,
            failures=collector.failures_total,
            outages=collector.outages_total,
            requests=collector.requests_total,
            budget_refusals=collector.budget_refusals,
            self_hosted_calls=collector.self_hosted_calls if asked else None,
            kept_answers=collector.kept_answers if asked else None,
            public_fallbacks=collector.public_fallbacks if asked else None,
            last_failure_utc=collector.last_failure_utc,
        )

    def counts(self) -> tuple[int, int, int, int, int]:
        return (self.reads, self.failures, self.outages, self.requests, self.budget_refusals)


def _since(now: Optional[int], before: Optional[int]) -> Optional[int]:
    return None if now is None else now - (before or 0)


def month_bounds(month: str) -> tuple[int, int]:
    """The start and the end of the UTC month ``YYYY-MM`` (epoch seconds)."""
    year, number = int(month[:4]), int(month[5:7])
    start = calendar.timegm((year, number, 1, 0, 0, 0, 0, 0, 0))
    end = calendar.timegm((year + 1, 1, 1, 0, 0, 0, 0, 0, 0) if number == 12 else (year, number + 1, 1, 0, 0, 0, 0, 0, 0))
    return start, end


class ProviderHistory:
    """Writes the counts of the collectors hour by hour (``flush``) and reads them back (``hours``, ``month``)."""

    def __init__(
        self, storage: Callable[[], SQLiteWALStorage], collectors: Callable[[], list[Any]], keep_days: Optional[int] = None
    ) -> None:
        self._storage = storage  # read at each pass: the application may replace its storage (a test does)
        self._collectors = collectors
        self.keep_days = keep_days_from_env() if keep_days is None else max(0, int(keep_days))
        # What was written for each collector (by provider id and object: a collector made anew counts from zero again)
        self._written: dict[tuple[str, int], Counted] = {}
        self._lock: Optional[tuple[asyncio.AbstractEventLoop, asyncio.Lock]] = None  # one write at a time (see ``_write_lock``)
        self._task: Optional[asyncio.Task[None]] = None
        self._pruned_at: Optional[float] = None
        self.last_write_utc: Optional[int] = None
        self.last_rows: Optional[int] = None
        self.last_error: Optional[str] = None

    # ------------------------------------------------------------------ writing

    def pending_rows(self, now_utc: float) -> tuple[list[tuple[Any, ...]], dict[tuple[str, int], Counted]]:
        """The rows of what each collector counted since its last write, for the hour of ``now_utc``, and the counters they reach."""
        hour = int(now_utc // 3600 * 3600)
        rows: list[tuple[Any, ...]] = []
        reached: dict[tuple[str, int], Counted] = {}
        for collector in self._collectors():
            key = (collector.provider_id, id(collector))
            now = Counted.of(collector)
            before = self._written.get(key, Counted())
            if any(n < b for n, b in zip(now.counts(), before.counts(), strict=True)):
                before = Counted()  # counters that went back: not the collector written before
            reached[key] = now
            counts = tuple(n - b for n, b in zip(now.counts(), before.counts(), strict=True))
            self_hosted = (
                _since(now.self_hosted_calls, before.self_hosted_calls),
                _since(now.kept_answers, before.kept_answers),
                _since(now.public_fallbacks, before.public_fallbacks),
            )
            failed = now.last_failure_utc is not None and now.last_failure_utc != before.last_failure_utc
            if not any(counts) and not any(self_hosted) and not failed:
                continue
            error = getattr(collector, "last_failure_error", None) if failed else None
            rows.append((collector.provider_id, hour, *counts, *self_hosted, error, now.last_failure_utc if failed else None))
        return rows, reached

    async def flush(self) -> int:
        """Write what the collectors counted since the last write; the number of rows written. A failed write is tried again with
        the next one (its counts are not lost, they go to the hour of that write)."""
        async with self._write_lock():
            rows, reached = self.pending_rows(clock.wall())
            if rows:
                try:
                    await clock.run_blocking(self._storage().add_provider_hours, rows)
                except Exception as exc:  # noqa: BLE001 - the history never makes the API fail
                    self.last_error = (public_error(f"{type(exc).__name__}: {exc}") or "")[:240]
                    log.warning("provider history: write failed (%s)", self.last_error)
                    return 0
                self.last_write_utc = int(clock.wall())
                self.last_error = None
            self.last_rows = len(rows)
            self._written.update(reached)
        await self._prune_if_due()
        return len(rows)

    def _write_lock(self) -> asyncio.Lock:
        """The lock that keeps two writes from adding the same counts twice; one per event loop (a test runs several)."""
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock[0] is not loop:
            self._lock = (loop, asyncio.Lock())
        return self._lock[1]

    async def _prune_if_due(self) -> None:
        if not self.keep_days:
            return
        now = clock.monotonic()
        if self._pruned_at is not None and now - self._pruned_at < PRUNE_EVERY_S:
            return
        self._pruned_at = now
        before = int(clock.wall() // 3600 * 3600) - self.keep_days * 86_400
        try:
            await clock.run_blocking(self._storage().prune_provider_hours, before)
        except Exception as exc:  # noqa: BLE001
            self.last_error = (public_error(f"{type(exc).__name__}: {exc}") or "")[:240]

    def start(self) -> None:
        """Write every ``FLUSH_S`` seconds and before the end of each hour, in the background (when the application starts)."""
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        """Stop the writes and write what was counted since the last one (when the application stops)."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self.flush()

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(next_flush_in(time.time()))
            try:
                await self.flush()
            except Exception as exc:  # noqa: BLE001 - the loop goes on
                self.last_error = (public_error(f"{type(exc).__name__}: {exc}") or "")[:240]

    # ------------------------------------------------------------------ reading

    def known(self, provider_id: str) -> bool:
        return any(collector.provider_id == provider_id for collector in self._collectors())

    async def hours(self, provider_id: str, hours: int) -> Optional[ProviderHistoryResponse]:
        """The last ``hours`` hours of a source (the current one included), oldest first; ``None`` for a source this instance does
        not have and never wrote in that time."""
        until = int(clock.wall() // 3600 * 3600) + 3600
        since = until - max(1, min(MAX_HOURS, hours)) * 3600
        rows = await clock.run_blocking(self._storage().provider_hours, provider_id, since, until)
        if not rows and not self.known(provider_id):
            return None
        return ProviderHistoryResponse(
            provider_id=provider_id,
            since_utc=since,
            until_utc=until,
            keep_days=self.keep_days or None,
            last_write_utc=self.last_write_utc,
            hours=[ProviderHour(**dict(zip(PROVIDER_HOUR_COLUMNS[1:], row[1:], strict=True))) for row in rows],
        )

    async def month(self, month: Optional[str] = None) -> ProviderMonthResponse:
        """Every source over the UTC month ``YYYY-MM`` (the current one by default, up to the end of the current hour)."""
        now = clock.wall()
        month = month or time.strftime("%Y-%m", time.gmtime(now))
        since, end = month_bounds(month)
        until = max(since, min(end, int(now // 3600 * 3600) + 3600))
        totals, errors, observed = await clock.run_blocking(self._storage().provider_totals, since, until)
        names = {collector.provider_id: collector.name for collector in self._collectors()}
        providers = []
        for (provider_id, reads, failures, outages, requests, refusals, calls, kept, public, hours, with_failures, all_failed) in totals:
            error, error_utc = errors.get(provider_id, (None, None))
            providers.append(
                ProviderMonthTotals(
                    provider_id=provider_id,
                    name=names.get(provider_id),
                    reads=reads,
                    failures=failures,
                    failure_share=round(failures / reads, 4) if reads else None,
                    outages=outages,
                    hours_read=hours,
                    hours_with_failures=with_failures,
                    hours_all_failed=all_failed,
                    requests=requests,
                    budget_refusals=refusals,
                    self_hosted_calls=calls,
                    kept_answers=kept,
                    public_fallbacks=public,
                    last_error=error,
                    last_error_utc=error_utc,
                )
            )
        return ProviderMonthResponse(
            month=month,
            since_utc=since,
            until_utc=until,
            hours_in_month=(until - since) // 3600,
            hours_observed=observed,
            keep_days=self.keep_days or None,
            last_write_utc=self.last_write_utc,
            providers=providers,
        )

    def health(self) -> dict[str, Any]:
        """For ``GET /v1/health``: when the counts were last written, how many rows then, how long they are kept, the last error.
        Nothing is read from the database for it."""
        return {
            "last_write_utc": self.last_write_utc,
            "last_rows": self.last_rows,
            "keep_days": self.keep_days or None,
            "last_error": self.last_error,
        }
