"""The lightning seen by Meteosat, read in shadow: stored next to the database (ADR 0064), and served to nobody unless
``VIGIE_LIGHTNING`` is on too (``app/services/lightning_recent.py``, ADR 0137).

On when ``VIGIE_LIGHTNING_SHADOW`` is ``1`` / ``true`` / ``yes`` / ``on`` (off by default: nothing is read).

Every five minutes, the flashes of the images that came since the last read are written to ``lightning-shadow/<day>/<time of the
read>.npz``. A file with no flash says that the layer was read and showed none; **no file says that nothing is known**. ``layer_utc`` is
the newest image that was there (the last one read whole when ``complete`` is false): a layer that stopped moving shows in it.

After a failure the next read goes back to where the last one stopped, six hours at most. After a start, the last hour is read again: a
flash can then be in two files, under the same number and time.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Optional

import numpy as np

from app import clock
from app.collectors.dwd_lightning import OVERLAP_S, READ_EVERY_S, DwdLightningCollector, LightningRead
from app.services.shadow_files import ShadowFiles, beside_the_database

if TYPE_CHECKING:
    from app.services.lightning_recent import LightningRecent

logger = logging.getLogger(__name__)

ENV_FLAG = "VIGIE_LIGHTNING_SHADOW"
CHECK_EVERY_S = 30.0
RETRY_S = 120.0
FIRST_READ_S = 3600
REACH_S = 6 * 3600


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the instance's owner turned the shadow on (off by default)."""
    return (os.environ if env is None else env).get(ENV_FLAG, "0").strip().lower() in {"1", "true", "yes", "on"}


class LightningShadowPilot:
    """Reads and stores the flashes while the application runs."""

    def __init__(self, collector: DwdLightningCollector, files: Optional[ShadowFiles] = None, recent: Optional[LightningRecent] = None) -> None:
        self.collector = collector
        self.recent = recent  # told of each read and each failure when the flashes are served (ADR 0137)
        self.files = ShadowFiles(beside_the_database("lightning-shadow")) if files is None else files
        self._read_to: Optional[int] = None  # the newest image stored, less the overlap when nothing is left to read
        self._next_at = 0.0
        self._known: set[tuple[int, int]] = set()  # the flashes already stored (number and time) that the overlap can bring back
        self._error = ""
        self._task: Optional[asyncio.Task[None]] = None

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
                await self.check()
            except asyncio.CancelledError:
                raise
            except Exception as error:  # an experiment never stops the API (rule 3); tried again two minutes later
                said = self.collector.redact(f"{type(error).__name__}: {error}")
                if said != self._error:  # said once, not at each try
                    logger.warning("lightning, in shadow: not read (%s)", said)
                self._error = said
            await asyncio.sleep(CHECK_EVERY_S)

    async def check(self) -> bool:
        """One turn. True when the layer was read and what it showed was stored."""
        now = clock.wall()
        if now < self._next_at:
            return False
        self._next_at = now + RETRY_S
        since = int(now) - FIRST_READ_S if self._read_to is None else max(self._read_to, int(now) - REACH_S)
        started = time.perf_counter()
        try:
            read = await self.collector.since(since)
        except Exception:
            if self.recent is not None:
                self.recent.failed()
            raise
        if self.recent is not None:
            self.recent.read(read)  # before the file: a full disk does not hide what was read
        await clock.run_blocking(self._store, int(now), read, time.perf_counter() - started)
        self._read_to = read.layer_utc - (OVERLAP_S if read.complete else 0)
        self._known |= {(flash.flash_id, flash.time_utc) for flash in read.flashes}
        self._known = {(number, at) for number, at in self._known if at > self._read_to - 2 * REACH_S}
        self._next_at = now + (READ_EVERY_S if read.complete else 0)
        self._error = ""
        return True

    def _store(self, epoch: int, read: LightningRead, seconds: float) -> None:
        new = [flash for flash in read.flashes if (flash.flash_id, flash.time_utc) not in self._known]
        self.files.write(
            epoch,
            flash=np.array([flash.flash_id for flash in new], np.int64),
            time_utc=np.array([flash.time_utc for flash in new], np.int64),
            lat=np.array([flash.lat for flash in new], np.float32),
            lon=np.array([flash.lon for flash in new], np.float32),
            radius_km=np.array([flash.radius_km for flash in new], np.float32),
            since_utc=read.since_utc,
            layer_utc=read.layer_utc,
            complete=read.complete,
            seconds=seconds,
        )
