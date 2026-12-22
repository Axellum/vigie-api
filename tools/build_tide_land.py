"""Build the list of the lands the ocean tide grid takes for the sea, for the 3D columns of the Home Assistant card.

    python tools/build_tide_land.py           # rewrite the list in custom_components/vigie/frontend/vigie-card.js
    python tools/build_tide_land.py --check   # exit code 1 when the list is not the one the two files below give

The cells of the grid (``app/data/tides-fes2022b-ocean.npz``, 0.25 degree) are wider than an island such as Oleron or Belle-Ile, and
the mask of the model says "sea" there: the card drew a column of tide over the island. The card draws the column of a coastal cell
as up to four quarters around the point of the cell (``tidePrismQuads``). This tool lists the quarters it would draw that have at
least 5 % of land (``app/data/countries.geojson.gz``, Natural Earth 1:10m, **public domain**), an island or a cape of the coast: the
card leaves those out. With less land than that the column stays, or the coast would have gaps where only its line is touched. The
list stops at 66 degrees north and south, as the grid the card asks for. No network.

A quarter is numbered on a grid of 1/8 degree, 2,880 to a row, the rows from 80 N: ``row * 2880 + column``. The list is sorted; each
number is written as its difference with the one before, in groups of 7 bits, the lowest first (LEB128), then the whole in base64.

An island Natural Earth does not have at this scale (Groix, Houat, Sein) is not in the list.
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import sys
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import shape

ROOT = Path(__file__).resolve().parents[1]
GRID = ROOT / "app" / "data" / "tides-fes2022b-ocean.npz"
COUNTRIES = ROOT / "app" / "data" / "countries.geojson.gz"
CARD = ROOT / "custom_components" / "vigie" / "frontend" / "vigie-card.js"
LINE = re.compile(r"^const TIDE_LAND_QUARTERS = '([A-Za-z0-9+/=]*)';$", re.MULTILINE)

STEP = 0.25  # degrees, between two cells of the grid
HALF = 0.38 * STEP  # half the side of a column (`hw` and `hh` of the card)
COLUMNS = 2880  # quarters in a row, 1/8 degree each
NORTH = 80.0
LAT_LIMIT = 66.0  # `TIDE_LAT_LIMIT` of the card
LAND_SHARE = 0.05  # of a quarter, from which it is left out


def quarters_drawn() -> tuple[np.ndarray, np.ndarray]:
    """The quarters the rule on the neighbour cells keeps (``tidePrismQuads``): their numbers, and their boxes."""
    with np.load(GRID) as data:
        mask, step, south = data["mask"], float(data["step_deg"][0]), float(data["lat_origin"][0])
    if step != STEP:
        raise ValueError(f"a grid of {step} degree, the quarters are numbered for {STEP}")
    land = np.pad(mask == 0, ((1, 1), (0, 0)))  # past the poles of the grid: not land
    numbers, boxes = [], []
    for north in (1, -1):
        for east in (1, -1):
            beside = np.roll(land, -east, axis=1)
            blocked = beside[1:-1] | np.roll(land, -north, axis=0)[1:-1] | np.roll(beside, -north, axis=0)[1:-1]
            rows, cols = np.nonzero((mask == 2) & ~blocked)
            lat, lon = south + rows * step, (cols * step + 180.0) % 360.0 - 180.0
            row = np.rint((NORTH - lat) * 8).astype(np.int64) - (north > 0)
            column = (np.rint((lon + 180.0) * 8).astype(np.int64) - (east < 0)) % COLUMNS
            inside = np.abs(lat) <= LAT_LIMIT
            numbers.append((row * COLUMNS + column)[inside])
            edges = (np.minimum(lon, lon + east * HALF), np.minimum(lat, lat + north * HALF))
            boxes.append(shapely.box(edges[0], edges[1], edges[0] + HALF, edges[1] + HALF)[inside])
    return np.concatenate(numbers), np.concatenate(boxes)


def quarters_on_land() -> list[int]:
    features = json.loads(gzip.decompress(COUNTRIES.read_bytes()))["features"]
    lands = shapely.get_parts(shapely.make_valid(np.array([shape(f["geometry"]) for f in features])))
    numbers, boxes = quarters_drawn()
    lands = lands[shapely.get_dimensions(lands) == 2]
    land, box = shapely.STRtree(boxes).query(lands, predicate="intersects")
    area = np.bincount(box, shapely.area(shapely.intersection(lands[land], boxes[box])), minlength=len(boxes))
    return sorted({int(n) for n in numbers[area >= LAND_SHARE * HALF**2]})


def encode(numbers: list[int]) -> str:
    out, before = bytearray(), 0
    for number in numbers:
        gap, before = number - before, number
        while gap > 0x7F:
            out.append(gap & 0x7F | 0x80)
            gap >>= 7
        out.append(gap)
    return base64.b64encode(bytes(out)).decode("ascii")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="say whether the card has the list, write nothing")
    args = parser.parse_args()
    numbers = quarters_on_land()
    encoded = encode(numbers)
    card = CARD.read_bytes().decode("utf-8")
    held = LINE.search(card)
    if held is None:
        print("the card has no TIDE_LAND_QUARTERS line")
        return 1
    if held.group(1) == encoded:
        print(f"{len(numbers)} quarters on land, the card has them")
        return 0
    if args.check:
        print(f"{len(numbers)} quarters on land: the list of the card is another one, run python tools/build_tide_land.py")
        return 1
    CARD.write_bytes((card[: held.start(1)] + encoded + card[held.end(1) :]).encode("utf-8"))
    print(f"{len(numbers)} quarters on land written ({len(encoded)} characters)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
