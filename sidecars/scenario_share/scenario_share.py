# SPDX-License-Identifier: MIT
"""Once a day: how many of ECMWF's 51 scenarios see rain between 8:00 and 20:00 in France, from the fourth to the thirteenth day.

A program of its own, not a part of the API: it reads Open-Meteo's files with ``omfiles`` (GPL-2.0-only, which cannot be combined with the AGPL
of the API), and its memory and its failures stay out of the API. The two share one file, ``scenario-share.npz``, which the API reads
(``app/services/icon_certainty.py``, ADR 0151).

**What is read.** The rain of the 00:00 UTC run of ``ecmwf_ifs_europe_ensemble`` in Open-Meteo's public archive on AWS
(https://github.com/open-meteo/open-data), by ranges of bytes, for the points of metropolitan France only: about 35 MB a day. The whole country and
never a place: no request says where anybody is.

**What is written.** ``run`` (the date), ``lat`` and ``lon`` of the points, ``days`` (after the date of the run), and ``share`` [day, point]: the part
of the scenarios with ``WET_MM`` or more over the daytime of Paris, ``nan`` when one of them is unknown. The file is replaced whole, or left alone.

Usage: ``python scenario_share.py <folder>``. Exit 0: the run of today is there (just read, or already); 2: it is not published yet;
1: it could not be read. Run it several times in the morning: once the file is of today, nothing is asked.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import numpy as np
import omfiles

BASE = "https://openmeteo.s3.amazonaws.com/data_run/ecmwf_ifs_europe_ensemble"
FILE = "scenario-share.npz"
DAYS = range(4, 14)
MEMBERS = 51
WET_MM = 1.0
DAY_START_H, DAY_HOURS = 8, 12
MAX_BYTES = 100_000_000  # in one run of the program
MAX_UNKNOWN = 0.02  # part of the points that may be unknown
AT_ONCE = 6
PARIS = ZoneInfo("Europe/Paris")
# A rough outline of metropolitan France (longitude, latitude), some twenty kilometres off its coasts and borders; Corsica is a box.
OUTLINE = [
    (2.5, 51.3), (4.4, 50.4), (6.1, 49.75), (8.4, 49.15), (7.8, 47.35), (7.3, 46.2), (7.4, 45.2), (7.9, 43.8), (6.5, 42.8), (3.3, 42.2), (1.5, 42.2),
    (-0.8, 42.6), (-2.1, 43.1), (-1.8, 44.5), (-1.6, 45.5), (-2.9, 46.6), (-5.4, 47.7), (-5.5, 48.9), (-2.2, 49.0), (-2.2, 50.0), (0.0, 50.05), (1.2, 51.1),
]  # fmt: skip
CORSICA = (41.2, 43.2, 8.4, 9.7)


class NotPublishedError(Exception):
    """The run is not in the archive yet."""


def grid() -> tuple[np.ndarray, np.ndarray]:
    """Latitude and longitude of each point of the file: ECMWF's O1280 grid, cut to Europe by Open-Meteo."""
    n = 1280
    latitudes = 90 - (np.arange(2 * n) + 0.75) * 180 / (2 * n + 0.5)
    north = 20 + 4 * np.arange(n)
    around = np.concatenate([north, north[::-1]])
    lat, lon = [], []
    for row in np.nonzero((latitudes >= 33.0) & (latitudes <= 70.97))[0]:
        step = 360 / around[row]
        first, last = int(np.ceil(-11 / step - 1e-6)), int(np.floor(37 / step + 1e-6))
        lon.append(np.arange(first, last + 1) * step)
        lat.append(np.full(last - first + 1, latitudes[row]))
    return np.concatenate(lat), np.concatenate(lon)


def in_france(lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
    inside = np.zeros(len(lat), bool)
    for (x1, y1), (x2, y2) in zip(OUTLINE, OUTLINE[1:] + OUTLINE[:1], strict=True):
        if y1 != y2:
            inside ^= ((y1 > lat) != (y2 > lat)) & (lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1)
    south, north, west, east = CORSICA
    return inside | ((lat > south) & (lat < north) & (lon > west) & (lon < east))


def rows_of(points: np.ndarray) -> list[tuple[int, int]]:
    """The numbers of the points as runs that follow each other: (first, last + 1)."""
    return [(int(part[0]), int(part[-1]) + 1) for part in np.split(points, np.nonzero(np.diff(points) > 1)[0] + 1)]


def share_of(rain: np.ndarray, ends_h: np.ndarray, run: datetime) -> np.ndarray:
    """[day of ``DAYS``, point] from the rain [point, scenario, step] (mm since the step before) of a run; ``ends_h``: the hours from the run to
    the end of each step. The rain of a step of three or six hours is spread evenly over its hours. The daytime is that of Paris, summer or winter."""
    lengths = np.diff(np.concatenate([[ends_h[0] - 1], ends_h]))
    out = np.full((len(DAYS), rain.shape[0]), np.nan, np.float32)
    for i, day in enumerate(DAYS):
        date = run.date() + timedelta(days=day)
        start = datetime(date.year, date.month, date.day, DAY_START_H, tzinfo=PARIS).astimezone(timezone.utc)
        hours = int((start - run) / timedelta(hours=1)) + 1 + np.arange(DAY_HOURS)  # the end of each hour of the daytime
        if hours[-1] > ends_h[-1]:
            continue
        steps = np.searchsorted(ends_h, hours)
        # Rounded to 32 bits, as in the trial: 1 mm sharp, spread over its hours and added again, comes out just under in 64.
        total = (rain[..., steps] / lengths[steps]).sum(-1).astype(np.float32)
        known = np.isfinite(total).all(-1)
        out[i, known] = (total[known] >= WET_MM).mean(-1)
    return out


class Archive:
    """The little of ``fsspec`` that ``omfiles`` asks for: exact ranges, counted, and none past ``MAX_BYTES``."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client
        self.held: dict[tuple[int, int], asyncio.Future[bytes]] = {}
        self.size: int | None = None
        self.bytes = 0
        self.requests = 0

    async def _ask(self, call: Callable[[], Awaitable[httpx.Response]]) -> httpx.Response:
        for attempt in range(5):
            if attempt:
                await asyncio.sleep(2**attempt)
            try:
                self.requests += 1
                response = await call()
            except httpx.TransportError:
                continue
            if response.status_code in (403, 404):  # the bucket says 403 or 404 for a file that is not there
                raise NotPublishedError
            if response.status_code < 400:
                return response
        raise OSError("the archive does not answer")

    async def _size(self, url: str) -> int:
        if self.size is None:
            self.size = int((await self._ask(lambda: self.client.head(url))).headers["Content-Length"])
        return self.size

    async def _range(self, url: str, first: int, end: int) -> bytes:
        self.bytes += end - first
        if self.bytes > MAX_BYTES:
            raise OSError(f"more than {MAX_BYTES} bytes asked for in one go")
        response = await self._ask(lambda: self.client.get(url, headers={"Range": f"bytes={first}-{end - 1}"}))
        if response.status_code != 206 or len(response.content) != end - first:
            raise OSError("another range than the one asked for")
        return response.content

    async def _cat_file(self, path: str, start: int, end: int) -> bytes:
        key = (start, end)
        if key not in self.held:
            self.held[key] = asyncio.ensure_future(self._range(path, start, end))
        return await self.held[key]


async def read(run: datetime, client: httpx.AsyncClient) -> tuple[dict[str, np.ndarray], Archive]:
    """The content of the file for ``run``. ``ValueError`` when what is read is not what is expected."""
    lat, lon = grid()
    points = np.nonzero(in_france(lat, lon))[0]
    archive = Archive(client)
    reader = await omfiles.OmFileReaderAsync.from_fsspec(archive, f"{BASE}/{run:%Y/%m/%d}/{run:%H}00Z/precipitation.om")
    if len(reader.shape) != 4 or tuple(reader.shape[:3]) != (1, len(lat), MEMBERS):
        raise ValueError(f"unexpected shape: {tuple(reader.shape)}")
    times = np.asarray(await (await reader.get_child_by_name("time")).read_array((slice(None),)))
    ends_h = np.round((times - run.timestamp()) / 3600).astype(int)
    if len(ends_h) != reader.shape[3] or ends_h[0] != 1 or (np.diff(ends_h) <= 0).any():
        raise ValueError("unexpected steps of time")
    turn = asyncio.Semaphore(AT_ONCE)

    async def part(first: int, end: int) -> np.ndarray:
        async with turn:
            rain = await reader.read_array((0, slice(first, end), slice(None), slice(None)))
            archive.held.clear()  # what the others still wait for stays theirs
        return share_of(rain, ends_h, run)

    share = np.concatenate(await asyncio.gather(*(part(first, end) for first, end in rows_of(points))), axis=1)
    if np.isnan(share).mean(1).max() > MAX_UNKNOWN:
        raise ValueError("too many points without a value")
    content = {
        "run": np.array(run.date().isoformat()),
        "lat": lat[points].astype(np.float32),
        "lon": lon[points].astype(np.float32),
        "days": np.array(DAYS, dtype=np.int16),
        "share": share,
    }
    return content, archive


def run_held(folder: Path) -> str | None:
    try:
        with np.load(folder / FILE, allow_pickle=False) as held:
            return str(held["run"])
    except Exception:  # none, or not a file of ours: it is made again
        return None


def write(folder: Path, content: dict[str, Any]) -> int:
    """Replace the file in one move: who reads it has the old one or the new one."""
    new = folder / f".{FILE}.new.npz"
    np.savez_compressed(new, **content)
    os.chmod(new, 0o644)
    os.replace(new, folder / FILE)
    return (folder / FILE).stat().st_size


async def main(folder: Path) -> int:
    run = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if run_held(folder) == run.date().isoformat():
        return 0
    start = time.monotonic()
    limits = httpx.Limits(max_connections=16)
    headers = {"User-Agent": "vigie-scenario-share (+https://github.com/Axellum/vigie-api)"}
    async with httpx.AsyncClient(timeout=60, limits=limits, headers=headers) as client:
        try:
            content, archive = await read(run, client)
        except NotPublishedError:
            print(json.dumps({"run": run.date().isoformat(), "status": "not published yet"}))
            return 2
        except Exception as exc:
            print(json.dumps({"run": run.date().isoformat(), "status": "failed", "error": f"{type(exc).__name__}: {exc}"[:300]}))
            return 1
    written = write(folder, content)
    told = {"run": run.date().isoformat(), "status": "written", "points": len(content["lat"]), "read_mb": round(archive.bytes / 1e6, 1)}
    print(json.dumps(told | {"requests": archive.requests, "seconds": round(time.monotonic() - start, 1), "written_bytes": written}))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        sys.exit("usage: scenario_share.py <an existing folder>")
    sys.exit(asyncio.run(main(Path(sys.argv[1]))))
