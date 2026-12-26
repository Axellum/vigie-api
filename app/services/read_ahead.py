"""What the calculations in shadow need, read at its own hours (ADR 0114, 0115, 0116).

A radar image is worked out as soon as it is there: a forecast must be in memory by then. A subclass says in ``check`` what to read now; this class turns
it every ``CHECK_EVERY_S``, says a failure once, and remembers when what failed may be asked again.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from abc import ABC, abstractmethod
from collections.abc import Hashable
from typing import Optional

from app import clock

logger = logging.getLogger(__name__)

CHECK_EVERY_S = 30.0
RETRY_S = 300.0


class ReadAhead(ABC):
    """Reads and keeps while the application runs."""

    about = "learned rain"
    what = ""  # what a failure leaves unread, for the log
    where = ", in shadow"  # empty for what answers use

    def __init__(self) -> None:
        self._failed: dict[Hashable, tuple[int, float]] = {}  # how many times, and not to be asked again before
        self._error = ""
        self._task: Optional[asyncio.Task[None]] = None

    @abstractmethod
    async def check(self) -> bool:
        """One turn. True when something was read; what fails is raised."""

    @abstractmethod
    def redact(self, text: str) -> str:
        """An error as it may be written in the log."""

    def may_ask(self, key: Hashable) -> bool:
        return clock.wall() >= self._failed.get(key, (0, 0.0))[1]

    def note_failure(self, key: Hashable, cost: int, cheap: int) -> None:
        """Asked again ``RETRY_S`` later; twice as long each time when the failure cost more than ``cheap`` requests. Without any request (the
        circuit is open after another read, or the budget is short), it is not a failure of this one."""
        times = self._failed.get(key, (0, 0.0))[0]
        if cost > cheap:
            self._failed[key] = (times + 1, clock.wall() + RETRY_S * 2**times)
        elif cost:
            self._failed[key] = (times, clock.wall() + RETRY_S)

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                if await self.check():
                    self._error = ""
            except asyncio.CancelledError:
                raise
            except Exception as error:  # an experiment never stops the API (rule 3)
                said = self.redact(f"{type(error).__name__}: {error}")
                if said != self._error:  # said once, not at each try
                    logger.warning("%s%s: %s was not read (%s)", self.about, self.where, self.what, said)
                self._error = said
            await asyncio.sleep(CHECK_EVERY_S)
