"""What each call budget has spent, kept in the database across a restart (ADR 0138).

The windows of ``CallBudget`` live in memory. A provider goes on counting while the API restarts: without this, a process that has just
started believes it may send a whole budget again, on top of what the one before it sent, and more than the provider allows.

Every ``WRITE_S`` seconds, and when the application stops, ``BudgetMemory.write`` replaces the row of each budget that spent something
since (``provider_budgets``: the group of the quota, the weight of each minute). ``restore`` puts them back in the windows at the
start, before the first request. A row holds no place, no caller and no request; what is older than the longest window is not written
again and is not read back.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
from typing import Any, Callable, Optional

from app import clock
from app.collectors.budget import CallBudget
from app.services.storage_wal import SQLiteWALStorage

log = logging.getLogger(__name__)

# A process that dies without stopping loses at most this much of the counts.
WRITE_S = 60.0


def minutes_of(budget: CallBudget, mono: float, wall: float) -> list[tuple[int, float]]:
    """What ``budget`` spent, minute by minute (epoch minute, weight), oldest first."""
    minutes: dict[int, float] = {}
    for at, weight in budget.spent(mono):
        minute = int((wall - (mono - at)) // 60)
        minutes[minute] = minutes.get(minute, 0.0) + weight
    return [(minute, round(weight, 4)) for minute, weight in sorted(minutes.items())]


def spent_from(row: str, mono: float, wall: float) -> list[tuple[float, float]]:
    """The spendings of a row on the monotonic clock of this process, oldest first. A minute counts at its end (a little late rather than a
    little early); one that is still to come (the clock of the machine was set back) is left out. ``ValueError`` for a row that is
    not a list of minutes and weights."""
    out: list[tuple[float, float]] = []
    for minute, weight in json.loads(row):
        if type(minute) is not int or not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight < 0:
            raise ValueError("not a minute and its weight")
        if minute * 60 <= wall:
            out.append((mono - max(0.0, wall - (minute * 60 + 59.999)), float(weight)))
    return sorted(out)


class BudgetMemory:
    """Writes what the budgets spent, and puts it back after a restart. It never makes the API fail: an error is logged."""

    def __init__(self, storage: Callable[[], SQLiteWALStorage], collectors: Callable[[], list[Any]]) -> None:
        self._storage = storage
        self._collectors = collectors
        self._written: dict[str, list[tuple[int, float]]] = {}
        self._task: Optional[asyncio.Task[None]] = None

    def _budgets(self) -> dict[str, CallBudget]:
        """The budgets by the group of their quota (the collectors of a group share one)."""
        budgets = (getattr(collector, "budget", None) for collector in self._collectors())
        return {budget.quota.group: budget for budget in budgets if isinstance(budget, CallBudget) and budget.quota is not None}

    async def restore(self) -> None:
        """Count again what was spent before the restart. Called once, before any request is sent."""
        try:
            rows = await clock.run_blocking(self._storage().read_provider_budgets)
        except Exception:  # noqa: BLE001 - the API starts all the same, with its budgets whole
            log.warning("what the call budgets spent before the restart could not be read", exc_info=True)
            return
        budgets = self._budgets()
        mono, wall = clock.monotonic(), clock.wall()
        for group, row in rows:
            budget = budgets.get(group)
            if budget is None or budget.spent(mono):  # one that already counts is not counted twice
                continue
            try:
                budget.restore(spent_from(row, mono, wall), mono)
            except Exception:  # noqa: BLE001 - whatever the row holds (a number no float holds, lists without end), the API starts
                log.warning("what the call budget of %s spent before the restart could not be read", group)

    async def write(self) -> None:
        mono, wall = clock.monotonic(), clock.wall()
        now = {group: minutes_of(budget, mono, wall) for group, budget in self._budgets().items()}
        changed = {group: minutes for group, minutes in now.items() if minutes != self._written.get(group, [])}
        if not changed:
            return
        try:
            await clock.run_blocking(self._storage().write_provider_budgets, [(group, json.dumps(minutes)) for group, minutes in changed.items()])
        except Exception:  # noqa: BLE001 - tried again with the next one
            log.warning("what the call budgets spent could not be written", exc_info=True)
            return
        self._written.update(changed)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self) -> None:
        """Stop the writes and write once more (when the application stops)."""
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self.write()

    async def _run(self) -> None:
        while True:
            await asyncio.sleep(WRITE_S)
            try:
                await self.write()
            except Exception:  # noqa: BLE001 - the loop goes on
                log.warning("what the call budgets spent could not be written", exc_info=True)
