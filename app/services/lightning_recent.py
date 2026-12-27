"""The flashes of the last hour for a map, from what is already read (ADR 0137): **no request to the source is made here**.

Off unless ``VIGIE_LIGHTNING`` is ``1`` / ``true`` / ``yes`` / ``on``, and it needs the reader of ``VIGIE_LIGHTNING_SHADOW``: without both, the
route does not exist.

"No lightning" is only said of an image that was read and that is recent. In every other case ``flashes`` is null and ``reason`` says why.
"""

from __future__ import annotations

import asyncio
import json
import math
from collections.abc import Iterable
from typing import Any, Optional

from app import clock
from app.attribution import credit_text
from app.collectors.dwd_lightning import BOX, KM_PER_DEGREE, DwdLightningCollector, Flash, LightningRead

ENV_FLAG = "VIGIE_LIGHTNING"
WINDOW_S = 3600
#: Between 2026-12-23 and 26 the newest image read was less than 7.6 minutes old 95 % of the time, 11.8 minutes 99 % of the time, 19.1 at worst.
LATE_S = 600
UNKNOWN_S = 1200
#: The flashes are seen about 9 km north and 3 km east of the heavy rain under them: the shift that brings them closest to the radar images of
#: 2025-08-27 and of 2026-08-24, the same on both days (ADR 0137).
SHIFT_SOUTH_KM = 8.9
SHIFT_WEST_KM = 3.1
#: One flash a square and a quarter of an hour: about 3.3 km by 3.1 to 3.8 km.
CELL_LAT = 0.03
CELL_LON = 0.045
SLOT_S = 900
#: An answer is made again after this long, for everyone.
MADE_EVERY_S = 30.0
COLUMNS = ["lon", "lat", "age_min", "radius_km"]


class ServedDwdLightningCollector(DwdLightningCollector):
    """The same when the flashes are served: in the public lists of the sources."""

    shown_as = "DWD lightning seen by Meteosat (maps.dwd.de)"
    listed = True


def _placed(flash: Flash) -> tuple[float, float]:
    """The place of a flash brought back from the top of the cloud: longitude, latitude."""
    lat = flash.lat - SHIFT_SOUTH_KM / KM_PER_DEGREE
    return flash.lon - SHIFT_WEST_KM / (KM_PER_DEGREE * math.cos(math.radians(lat))), lat


def thinned(flashes: Iterable[Flash], now: float) -> list[tuple[float, float, float, int]]:
    """The rows of the answer, the newest first."""
    rows: list[tuple[float, float, float, int]] = []
    seen: set[tuple[int, int, int]] = set()
    for flash in sorted(flashes, key=lambda one: (-one.time_utc, one.flash_id)):
        age = max(0.0, now - flash.time_utc)
        if age > WINDOW_S:
            break
        lon, lat = _placed(flash)
        cell = (int(lat // CELL_LAT), int(lon // CELL_LON), flash.time_utc // SLOT_S)
        if cell not in seen:
            seen.add(cell)
            rows.append((round(lon, 3), round(lat, 3), round(age / 60, 1), math.ceil(flash.radius_km)))
    return rows


class LightningRecent:
    """The flashes of the reads of the last hour, kept in memory by the reader, and the answer made from them."""

    def __init__(self) -> None:
        self._flashes: dict[tuple[int, int], Flash] = {}
        self._image_utc: Optional[int] = None
        self._known_to = 0.0  # the time of the image, or of its read when the image is dated later than it
        self._complete = True
        self._failed = False
        self._made: Optional[tuple[float, bytes]] = None
        self._version = 0  # one more at each read and at each failure
        self._lock = asyncio.Lock()

    def read(self, read: LightningRead) -> None:
        self._flashes.update({(flash.flash_id, flash.time_utc): flash for flash in read.flashes})
        self._known_to = min(clock.wall(), read.layer_utc)
        oldest = self._known_to - WINDOW_S  # the time of the image too: a clock that jumps ahead does not empty the hour
        self._flashes = {key: flash for key, flash in self._flashes.items() if flash.time_utc >= oldest}
        self._image_utc, self._complete, self._failed = read.layer_utc, read.complete, False
        self._changed()

    def failed(self) -> None:
        if not self._failed:
            self._failed = True
            self._changed()

    def _changed(self) -> None:
        self._made = None
        self._version += 1

    def _reason(self) -> str:
        if self._failed:
            return "source_unreachable"
        if self._image_utc is None:
            return "starting"
        return "source_stopped" if self._complete else "catching_up"

    def _head(self, now: float) -> dict[str, Any]:
        delay = None if self._image_utc is None else max(0, int(now - self._known_to))
        status = "unknown" if delay is None or delay > UNKNOWN_S else "late" if delay > LATE_S else "ok"
        south, west, north, east = BOX
        return {
            "status": status,
            "reason": None if status == "ok" else self._reason(),
            "server_utc": int(now),
            "image_utc": self._image_utc,
            "delay_s": delay,
            "window_s": WINDOW_S,
            "area": {"south": south, "west": west, "north": north, "east": east},
            "shift_km": {"south": SHIFT_SOUTH_KM, "west": SHIFT_WEST_KM},
            "columns": COLUMNS,
            "flashes": None,
            "derived": ["status", "reason", "delay_s", "flashes"],
            "attribution": credit_text("dwd_lightning"),
        }

    async def answer(self) -> bytes:
        """The answer, already serialized: made once for everyone, again after a read, a failure or half a minute."""
        async with self._lock:
            now = clock.wall()
            if self._made is not None and 0 <= now - self._made[0] < MADE_EVERY_S:
                return self._made[1]
            version, head = self._version, self._head(now)
            flashes = None if head["status"] == "unknown" else tuple(self._flashes.values())
            body = await clock.run_blocking(_encoded, head, flashes, now)
            if version == self._version:  # a read that ended meanwhile makes the next answer a new one
                self._made = (now, body)
            return body


def _encoded(head: dict[str, Any], flashes: Optional[tuple[Flash, ...]], now: float) -> bytes:
    if flashes is not None:
        head = {**head, "flashes": thinned(flashes, now)}
    return json.dumps(head, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
