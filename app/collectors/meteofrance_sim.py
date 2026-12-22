"""The moisture of the soil in metropolitan France, from Météo-France's SIM2 chain (Safran-Isba-Modcou), ADR 0058.

Météo-France publishes every morning (about 08:00 UTC, read on 2026-11-29) the daily values of SIM2 for the last 60 days on its 8 km grid
(9,892 cells): ``QUOT_SIM2_latest.csv.gz`` (20 MB) of the dataset "Données changement climatique - SIM quotidienne" on data.gouv.fr (Licence
Ouverte 2.0). Two columns are kept:

- ``SWI``: the soil wetness index, ``(w - w_wilt) / (w_fc - w_wilt)`` over the root zone (about the first two metres): 1 is the soil at field
  capacity, 0 at the wilting point; it can be outside these bounds.
- ``SSWI_10J``: the standardized soil wetness index over 10 days: the SWI of the last 10 days placed in its distribution of the same time of the
  year over 1991-2020 and projected on a normal law (Météo-France, "Données SPI SSWI", 2026-11-05). -1.28 is a dryness that comes back one year in
  ten. Météo-France qualifies it in seven classes (``SSWI_CLASSES``).

The file is on Météo-France's storage (``meteofrance.s3.sbg.io.cloud.ovh.net``), asked conditionally (``If-None-Match``): a file that did not change
costs a 304. The parser runs in a thread (``clock.run_blocking``): 600,000 rows. Only the two columns are kept, in two arrays of float32.
"""

from __future__ import annotations

import csv
import gzip
import io
from dataclasses import dataclass
from typing import Any, Optional

import httpx
import numpy as np

from app import clock
from app.collectors.base import BaseCollector, CacheEntry, Collected

PROVIDER_ID = "meteofrance_sim"
URL = "https://meteofrance.s3.sbg.io.cloud.ovh.net/data/REF_CC/SIM/QUOT_SIM2_latest.csv.gz"
# 20 MB compressed on 2026-11-29 (60 days); the cap keeps a wrong answer out of the memory.
MAX_BYTES = 80_000_000
COLUMNS = ("LAMBX", "LAMBY", "DATE", "SWI", "SSWI_10J")

# Météo-France's seven classes of a standardized index (same document): the upper bound of each, inclusive on the dry side, and the return period.
# A value on a bound belongs to the drier class below -0.84 and to the wetter class above +0.84, as the table of Météo-France writes the bounds.
SSWI_CLASSES: tuple[tuple[str, float], ...] = (
    ("extremely_dry", -1.75),
    ("very_dry", -1.28),
    ("moderately_dry", -0.84),
    ("normal", 0.84),
    ("moderately_wet", 1.28),
    ("very_wet", 1.75),
    ("extremely_wet", float("inf")),
)


def sswi_class(value: float) -> str:
    """Météo-France's class of a standardized soil wetness index."""
    for name, upper in SSWI_CLASSES[:3]:
        if value <= upper:
            return name
    for name, upper in SSWI_CLASSES[3:]:
        if value < upper:
            return name
    return SSWI_CLASSES[-1][0]


@dataclass(frozen=True)
class SoilMoistureGrid:
    """The days of the file, oldest first, and per cell (``cells[(lambx_hm, lamby_hm)]`` = a row) the SWI and the SSWI of each day (NaN when the
    file gave none)."""

    dates: tuple[str, ...]  # YYYY-MM-DD
    cells: dict[tuple[int, int], int]
    swi: Any  # numpy float32 array, rows x days
    sswi: Any


def _text(content: bytes) -> str:
    """The CSV as text: the storage sends the gzip file as it is (``binary/octet-stream``), a proxy could have decoded it."""
    raw = gzip.decompress(content) if content[:2] == b"\x1f\x8b" else content
    return raw.decode("utf-8")


def _value(text: str) -> float:
    text = text.strip()
    return float(text) if text else float("nan")


def parse_sim(content: bytes) -> SoilMoistureGrid:
    """The SWI and the SSWI over 10 days of every cell and every day of the file. ``ValueError`` when a column is missing or no row has a date."""
    reader = csv.reader(io.StringIO(_text(content)), delimiter=";")
    header = next(reader, [])
    missing = [name for name in COLUMNS if name not in header]
    if missing:
        raise ValueError(f"the SIM2 file has no column {', '.join(missing)}")
    ix, iy, idate, iswi, isswi = (header.index(name) for name in COLUMNS)
    rows: list[tuple[int, int, str, float, float]] = []
    for row in reader:
        if len(row) <= max(ix, iy, idate, iswi, isswi):
            continue
        day = row[idate].strip()
        if len(day) != 8 or not day.isdigit():
            continue
        rows.append((int(row[ix]), int(row[iy]), day, _value(row[iswi]), _value(row[isswi])))
    if not rows:
        raise ValueError("the SIM2 file has no row with a date")
    days = sorted({day for _x, _y, day, _a, _b in rows})
    column = {day: i for i, day in enumerate(days)}
    cells: dict[tuple[int, int], int] = {}
    for x, y, _day, _a, _b in rows:
        cells.setdefault((x, y), len(cells))
    swi = np.full((len(cells), len(days)), np.nan, dtype=np.float32)
    sswi = np.full((len(cells), len(days)), np.nan, dtype=np.float32)
    for x, y, day, a, b in rows:
        r, c = cells[(x, y)], column[day]
        swi[r, c], sswi[r, c] = a, b
    return SoilMoistureGrid(dates=tuple(f"{d[:4]}-{d[4:6]}-{d[6:]}" for d in days), cells=cells, swi=swi, sswi=sswi)


class MeteoFranceSimCollector(BaseCollector[SoilMoistureGrid]):
    """The last 60 days of the soil moisture of every cell of SIM2 (Météo-France)."""

    # One file a day, of the day before: the last one is served while the next is looked for (ADR 0112).
    refresh_behind_s = 3 * 3600.0

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="Météo-France soil moisture, SIM2 chain (data.gouv.fr)",
            domain="weather",
            # Rewritten once a day (about 08:00 UTC) with the day before: asked every 3 hours, a 304 when nothing changed.
            ttl_seconds=3 * 3600,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=90.0,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[SoilMoistureGrid]:
        previous: Optional[CacheEntry[SoilMoistureGrid]] = kwargs.get("previous")
        etag = previous.validators.get("ETag") if previous is not None and previous.validators else None
        response = await self._get_capped(client, URL, max_bytes=MAX_BYTES, headers={"If-None-Match": etag} if etag else None)
        if response.status_code == 304:
            if previous is None:
                raise ValueError(f"{PROVIDER_ID}: 304 Not Modified to a request that was not conditional")
            return Collected(previous.value, validators=previous.validators)
        response.raise_for_status()
        value = await clock.run_blocking(parse_sim, response.content)
        new_etag = response.headers.get("ETag")
        return Collected(value, validators={"ETag": new_etag} if new_etag else None)

    async def fetch_grid(self) -> SoilMoistureGrid:
        return await self.fetch("france")
