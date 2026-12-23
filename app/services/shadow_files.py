"""The files of what is worked out or read in shadow (ADR 0113, ADR 0064): one small ``.npz`` a turn, by day, next to the database.

Nothing here is served to a client. Only folders named as a day are ever removed.
"""

from __future__ import annotations

import contextlib
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from app.services.storage_wal import default_db_path

KEEP_DAYS = 30


def beside_the_database(name: str) -> Path:
    return default_db_path().resolve().parent / name


class ShadowFiles:
    """One small file per turn, by day."""

    def __init__(self, directory: Path, keep_days: int = KEEP_DAYS) -> None:
        self.directory = directory
        self.keep_days = keep_days

    def path(self, epoch: int) -> Path:
        return self.directory / datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d") / f"{epoch}.npz"

    def write(self, epoch: int, **arrays: Any) -> None:
        self.purge(epoch)  # before writing: a full disk gets room again even when the write fails
        target = self.path(epoch)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        try:
            with part.open("wb") as handle:
                np.savez_compressed(handle, **arrays)
            os.replace(part, target)
        except BaseException:
            with contextlib.suppress(OSError):
                part.unlink()
            raise

    def purge(self, now: float) -> None:
        if not self.directory.is_dir():
            return
        oldest = int(now // 86400) - self.keep_days
        for day in self.directory.iterdir():
            with contextlib.suppress(ValueError):
                if datetime.strptime(day.name, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() // 86400 < oldest:
                    shutil.rmtree(day, ignore_errors=True)
