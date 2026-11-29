"""Measure the CAPE of Météo-France's AROME and ARPEGE against the lightning AROME forecasts at short range (ADR 0055).

    VIGIE_METEOFRANCE_API_KEY=... python tools/measure_cape_lightning.py --start 2026-11-27T00 --end 2026-11-29T12 --cache-dir DIR

For each valid time (every ``--step-h`` hours), over a box around metropolitan France and Corsica, on a common grid of
0.1 degree where each cell holds the largest value of an area of about 30 km (its own block and the eight around, as
``meteofrance_lightning`` answers a point):

- ``L``: AROME's lightning strike density over the hour that ends at the valid time, from the run 3 hours before, per
  100 km2 (the "truth" here: a model at +3 h, not a lightning detection network, which no open source gives);
- ``C``: AROME's CAPE at the valid time, same run;
- ``P<lead>``: ARPEGE Europe's CAPE at the valid time from the run ``lead`` hours before (ARPEGE's CAPE goes to +102 h,
  its lightning only to +48 h, as AROME's).

It prints one JSON line per valid time: how many cells have lightning (``L >= 0.1``), how many have a CAPE over a
threshold, and how many of these have lightning. The portal keeps about five days of runs: to measure a stormy week,
run it within five days. Requests are spaced 3 seconds apart (the key's plan allows 50 a minute, shared with a running
instance); files are kept in ``--cache-dir`` and not asked again.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

import httpx
import numpy as np

HOST = "https://public-api.meteofrance.fr/public"
AROME = "arome/1.0/wcs/MF-NWP-HIGHRES-AROME-0025-FRANCE-WCS"
ARPEGE = "arpege/1.0/wcs/MF-NWP-GLOBAL-ARPEGE-01-EUROPE-WCS"
LIGHTNING = "LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___{run}_PT1H"
CAPE = "CONVECTIVE_AVAILABLE_POTENTIAL_ENERGY__GROUND_OR_WATER_SURFACE___{run}"
SOUTH, NORTH, WEST, EAST = 41.0, 51.5, -5.5, 10.0
CELL = 0.1
PACE_S = 3.0
CAPE_THRESHOLDS = (100, 250, 500, 1000)
LIGHTNING_MIN = 0.1  # per 100 km2 in the hour: the ``possible`` level of ADR 0055


def stamp(run: datetime) -> str:
    return run.strftime("%Y-%m-%dT%H.%M.%SZ")


class Fetcher:
    def __init__(self, key: str, cache: Path) -> None:
        self.key, self.cache, self.last = key, cache, 0.0
        cache.mkdir(parents=True, exist_ok=True)

    def get(self, service: str, coverage: str, valid: datetime) -> Optional[bytes]:
        path = self.cache / f"{coverage}_{valid:%Y%m%d%H}.grib2"
        if path.exists():
            return path.read_bytes()
        wait = PACE_S - (time.monotonic() - self.last)
        if wait > 0:
            time.sleep(wait)
        query = [
            ("service", "WCS"),
            ("version", "2.0.1"),
            ("coverageid", coverage),
            ("format", "application/wmo-grib"),
            ("subset", f"time({valid:%Y-%m-%dT%H:%M:%SZ})"),
            ("subset", f"lat({SOUTH},{NORTH})"),
            ("subset", f"long({WEST},{EAST})"),
        ]
        response = httpx.get(
            f"{HOST}/{service}/GetCoverage?{urlencode(query)}", headers={"apikey": self.key}, timeout=120
        )
        self.last = time.monotonic()
        if response.status_code != 200:
            print(f"# HTTP {response.status_code} for {coverage} at {valid:%Y-%m-%d %H} UTC", file=sys.stderr)
            return None
        path.write_bytes(response.content)
        return response.content


def area_grid(data: bytes) -> np.ndarray:
    """The field on the common grid of ``CELL`` degree, each cell the largest value of its block and the eight around."""
    import eccodes

    handle = eccodes.codes_new_from_message(data)
    try:
        ni, nj = int(eccodes.codes_get(handle, "Ni")), int(eccodes.codes_get(handle, "Nj"))
        values = np.asarray(eccodes.codes_get_values(handle), dtype=np.float64).reshape(nj, ni)
        lat1 = float(eccodes.codes_get(handle, "latitudeOfFirstGridPointInDegrees"))
        lat2 = float(eccodes.codes_get(handle, "latitudeOfLastGridPointInDegrees"))
        lon1 = float(eccodes.codes_get(handle, "longitudeOfFirstGridPointInDegrees"))
        lon2 = float(eccodes.codes_get(handle, "longitudeOfLastGridPointInDegrees"))
    finally:
        eccodes.codes_release(handle)
    if lat1 < lat2:
        values, lat1, lat2 = values[::-1], lat2, lat1
    lon1 = lon1 - 360.0 if lon1 >= 180.0 else lon1
    lon2 = lon2 - 360.0 if lon2 >= 180.0 else lon2
    values = np.where(values < 0.0, 0.0, values)
    lats = lat1 - np.arange(nj) * ((lat1 - lat2) / (nj - 1))
    lons = lon1 + np.arange(ni) * ((lon2 - lon1) / (ni - 1))
    rows, cols = round((NORTH - SOUTH) / CELL), round((EAST - WEST) / CELL)
    blocks = np.full((rows, cols), np.nan)
    row_of = np.floor((NORTH - lats) / CELL).astype(int)
    col_of = np.floor((lons - WEST) / CELL).astype(int)
    keep = (col_of >= 0) & (col_of < cols)
    for i in np.where((row_of >= 0) & (row_of < rows))[0]:
        np.fmax.at(blocks[row_of[i]], col_of[keep], values[i, keep])
    padded = np.pad(blocks, 1, constant_values=np.nan)
    around = [padded[1 + dy : 1 + dy + rows, 1 + dx : 1 + dx + cols] for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
    return np.nanmax(np.stack(around), axis=0)


def score(name: str, cape: np.ndarray, lightning: np.ndarray, out: dict) -> None:
    out[f"{name}_max"] = round(float(np.nanmax(cape)))
    stormy = lightning >= LIGHTNING_MIN
    for threshold in CAPE_THRESHOLDS:
        over = cape >= threshold
        out[f"{name}_ge{threshold}"] = int(np.nansum(over))
        out[f"{name}_ge{threshold}_with_lightning"] = int(np.nansum(over & stormy))
    out[f"lightning_cells_{name}_ge100"] = int(np.nansum(stormy & (cape >= 100)))


def main() -> int:
    parser = argparse.ArgumentParser(description="CAPE of AROME and ARPEGE against AROME lightning (ADR 0055)")
    parser.add_argument("--start", required=True, help="first valid time, UTC, e.g. 2026-11-27T00")
    parser.add_argument("--end", required=True, help="last valid time, UTC")
    parser.add_argument("--step-h", type=int, default=6)
    parser.add_argument(
        "--arpege-leads", default="24,48,60,72,96", help="ARPEGE leads in hours (runs at 00, 06, 12, 18 UTC)"
    )
    parser.add_argument("--cache-dir", type=Path, required=True)
    args = parser.parse_args()
    key = (os.environ.get("VIGIE_METEOFRANCE_API_KEY") or "").strip()
    if not key:
        print("VIGIE_METEOFRANCE_API_KEY is not set", file=sys.stderr)
        return 2
    fetcher = Fetcher(key, args.cache_dir)
    start = datetime.strptime(args.start, "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
    end = datetime.strptime(args.end, "%Y-%m-%dT%H").replace(tzinfo=timezone.utc)
    leads = [int(x) for x in args.arpege_leads.split(",") if x.strip()]
    valid = start
    while valid <= end:
        run = valid - timedelta(hours=3)
        lightning_data = fetcher.get(AROME, LIGHTNING.format(run=stamp(run)), valid)
        cape_data = fetcher.get(AROME, CAPE.format(run=stamp(run)), valid)
        if lightning_data and cape_data:
            lightning = area_grid(lightning_data) * 100.0  # per km2 -> per 100 km2
            out: dict = {
                "valid": f"{valid:%Y-%m-%dT%H}Z",
                "lightning_max": round(float(np.nanmax(lightning)), 2),
                "lightning_cells": int(np.nansum(lightning >= LIGHTNING_MIN)),
                "lightning_cells_ge1": int(np.nansum(lightning >= 1.0)),
            }
            score("arome_cape", area_grid(cape_data), lightning, out)
            for lead in leads:
                arpege_run = valid - timedelta(hours=lead)
                if arpege_run.hour % 6:
                    continue
                data = fetcher.get(ARPEGE, CAPE.format(run=stamp(arpege_run)), valid)
                if data:
                    score(f"arpege_cape_{lead}h", area_grid(data), lightning, out)
            print(json.dumps(out), flush=True)
        valid += timedelta(hours=args.step_h)
    return 0


if __name__ == "__main__":
    sys.exit(main())
