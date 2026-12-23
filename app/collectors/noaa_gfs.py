"""NOAA GFS 0.25 degree: the wind, the humidity and the clouds above France for one hour, for the learned rain in shadow (ADR 0114).

**What is read.** NOAA's public archive on AWS (``noaa-gfs-bdp-pds``, no registration): one GRIB2 file for each hour of a run, about 500 MB, with
an index beside it (``.idx``) that says where each field starts. Only the fourteen fields of ``rain_aloft.FIELDS`` are asked for, each by its
range of bytes: about 11 MB for an hour. They cover the world and are cut to France.

**Which run.** The one whose files were there when the image was made: started at least ``RUN_AGE_S`` before it. On 2026-12-22 and 23 the files
needed came 3 h 33 to 3 h 48 after the start of the run. The trees were learned with the same rule, so the shadow is not told more than it will know.

**Licence.** "Can be used as desired" (https://registry.opendata.aws/noaa-gfs-bdp-pds/), with a credit to NOAA and no suggested endorsement.

A field that is not in the file is not replaced: the hour is not read.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, NamedTuple, Optional

import httpx
import numpy as np

from app import clock
from app.collectors.base import BaseCollector, CollectorUnavailableError
from app.collectors.grib import DECODE_LOCK, split_messages
from app.services.rain_aloft import FIELDS, GRID_NORTH, GRID_PER_DEG, GRID_SHAPE, GRID_WEST

URL = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
RUN_EVERY_S, RUN_AGE_S = 6 * 3600, 4.5 * 3600
REQUESTS = len(FIELDS) + 2  # an hour: two indexes and the fields
MAX_INDEX_BYTES, MAX_FIELD_BYTES = 200_000, 4_000_000  # an index is 45 KB, a field 0.5 to 1.3 MB
WORLD = (721, 1440)
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/")


class Hour(NamedTuple):
    """One hour of one run (UTC seconds)."""

    run: int
    valid: int


def hour_of(image: float) -> Hour:
    """The hour nearest to an image (half past goes to the even hour, as in the learning) in the run that was there."""
    return Hour(int((image - RUN_AGE_S) // RUN_EVERY_S * RUN_EVERY_S), round(image / 3600) * 3600)


def file_url(run: int, lead_h: int) -> str:
    start = datetime.fromtimestamp(run, tz=timezone.utc)
    return f"{URL}/gfs.{start:%Y%m%d}/{start:%H}/atmos/gfs.t{start:%H}z.pgrb2.0p25.f{lead_h:03d}"


def field_ranges(index: str, lead_h: int, wanted: list[tuple[str, str]]) -> list[tuple[int, int]]:
    """First and last byte of each field at ``lead_h`` (not its mean over the hours before). ``ValueError`` when one is not in the index."""
    lines = [line.split(":") for line in index.splitlines() if line.count(":") >= 6]
    starts = [int(line[1]) for line in lines]
    found = {(line[3], line[4]): i for i, line in reversed(list(enumerate(lines))) if line[5] == f"{lead_h} hour fcst"}
    ranges = []
    for name in wanted:
        i = found.get(name)
        if i is None or i + 1 >= len(starts):  # the last line of the file does not say where it ends; none of the fields is there
            raise ValueError(f"{name[0]} at {name[1]} is not in the index of the GFS file at {lead_h} h")
        ranges.append((starts[i], starts[i + 1] - 1))
    return ranges


def decode_field(data: bytes, hour: Hour, lead_h: int) -> np.ndarray:
    """One field of the world, cut to ``GRID_SHAPE``. ``ValueError`` when it is not the grid, the run or the hour asked for."""
    import eccodes  # imported only when a file is read

    (message,) = split_messages(data)
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(message)
        try:
            shape = (int(eccodes.codes_get(handle, "Nj")), int(eccodes.codes_get(handle, "Ni")))
            corner = tuple(float(eccodes.codes_get(handle, f"{axis}OfFirstGridPointInDegrees")) for axis in ("latitude", "longitude"))
            date, time = int(eccodes.codes_get(handle, "dataDate")), int(eccodes.codes_get(handle, "dataTime"))
            if shape != WORLD or corner != (90.0, 0.0) or eccodes.codes_get(handle, "gridType") != "regular_ll":
                raise ValueError(f"unexpected grid of GFS: {shape} from {corner}")
            start = datetime.fromtimestamp(hour.run, tz=timezone.utc)
            steps = (str(eccodes.codes_get(handle, "stepType")), int(eccodes.codes_get(handle, "endStep")))
            if (date, time) != (int(f"{start:%Y%m%d}"), start.hour * 100) or steps != ("instant", lead_h):
                raise ValueError(f"not the run or the hour asked for: {date} {time:04d}, {steps}")
            values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64)
            if eccodes.codes_get(handle, "bitmapPresent"):
                values = np.where(values == float(eccodes.codes_get(handle, "missingValue")), np.nan, values)
        finally:
            eccodes.codes_release(handle)
    rows = int((90 - GRID_NORTH) * GRID_PER_DEG) + np.arange(GRID_SHAPE[0])
    columns = (int(GRID_WEST * GRID_PER_DEG) + np.arange(GRID_SHAPE[1])) % WORLD[1]
    cut = values.reshape(WORLD)[np.ix_(rows, columns)]
    if not np.isfinite(cut).all():
        raise ValueError("a field of GFS has holes over France")
    return cut.astype(np.float32)


class NoaaGfsCollector(BaseCollector[np.ndarray]):
    """The fields of ``rain_aloft.FIELDS`` over France, ``(len(FIELDS), *GRID_SHAPE)``, for one hour of a run."""

    listed = False  # counted in the metrics, never in the public lists of the sources: nothing of it is served (ADR 0114)

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="noaa_gfs",
            name="NOAA GFS 0.25 degree (AWS open data), in shadow",
            domain="weather",
            ttl_seconds=3600,
            timeout_seconds=httpx.Timeout(30.0, connect=10.0),
            http_client=http_client,
        )

    async def hour(self, hour: Hour) -> np.ndarray:
        """The fields of ``hour``. Those of another hour are not an answer: ``CollectorUnavailableError``.

        Nothing is asked when a whole hour does not fit in the budget: the requests of a read cut short would be lost, and after a long
        failure the few that come back each minute would be spent that way for ever."""
        quota = self.budget.status(clock.monotonic())
        if quota is not None and any(limit.budget - limit.used < REQUESTS for limit in quota.limits):
            raise CollectorUnavailableError("a whole hour of GFS does not fit in what is left of the budget")
        fetched = await self.fetch_ex(force_refresh=True, hour=hour)
        if fetched.stale:
            raise CollectorUnavailableError(self.last_error or "NOAA's archive did not answer")
        return fetched.value

    async def _bytes(self, client: httpx.AsyncClient, url: str, first: int, last: int) -> bytes:
        response = await self._get_capped(client, url, max_bytes=MAX_FIELD_BYTES, headers={"Range": f"bytes={first}-{last}"})
        response.raise_for_status()
        told = _CONTENT_RANGE.match(response.headers.get("Content-Range", ""))
        if response.status_code != 206 or told is None or (int(told[1]), int(told[2])) != (first, last) or len(response.content) != last - first + 1:
            raise ValueError("NOAA's archive answered another range of bytes")
        return response.content

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> np.ndarray:
        hour: Hour = kwargs["hour"]
        parts: list[tuple[str, int, int, int]] = []
        for later in sorted({field[2] for field in FIELDS}):  # the table is in this order: every field at the hour, then those of two hours later
            wanted = [field[:2] for field in FIELDS if field[2] == later]
            lead_h = (hour.valid - hour.run) // 3600 + later
            url = file_url(hour.run, lead_h)
            index = await self._get_capped(client, f"{url}.idx", max_bytes=MAX_INDEX_BYTES)
            index.raise_for_status()
            parts += [(url, lead_h, first, last) for first, last in field_ranges(index.text, lead_h, wanted)]
        out: list[np.ndarray] = []
        for url, lead_h, first, last in parts:  # once both files are known to be there; one at a time, nothing waits for them
            data = await self._bytes(client, url, first, last)
            out.append(await clock.run_blocking(decode_field, data, hour, lead_h))
        return np.stack(out)
