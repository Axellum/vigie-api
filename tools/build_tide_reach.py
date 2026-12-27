"""Where the tide of the open sea holds without its waves: ``app/data/tide-without-waves.json`` (``GET /v1/beaches/tides``, ADR 0139).

A beach behind a breakwater or a headland has no answer in ``tools/beach_exposure.py``: its waves are not told. Its tide can be: a
breakwater stops the waves, not the tide. This tool looks, for each beach and bathing site of mainland France and Corsica **without an
answer**, for the way the water takes to the open sea:

1. one starts in the water nearest to the beach, never across a bar of sand (between two waters as near, both must reach the sea);
2. one goes on through water where no land is nearer than half of ``WIDTH_KM``;
3. the tide holds when the wide sea of ``beach_exposure`` is reached within ``WAY_KM``.

Left out: a ``sheltered`` beach, the overseas (not measured against a gauge there), the Gironde above Royan (as wide as a sea, and its
tide comes later), and the pools the sea fills at high water (``POOLS``).

    python tools/build_tide_reach.py --cache-dir DIR  # the coast of the IGN kept there by build_beaches_ski_areas.py

To run again after ``build_beaches_ski_areas.py`` and ``build_bathing_exposures.py``. Nothing is downloaded.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from collections.abc import Sequence
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Optional

import numpy as np
import shapely
from shapely.geometry import Point, box
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import beaches
from tools.beach_exposure import SHORE_KM, _Sea, land_of, neighbours

OUTPUT = Path(__file__).resolve().parents[1] / "app" / "data" / "tide-without-waves.json"

WAY_KM = 2.0
WIDTH_KM = 0.3
STEP_KM = 0.05
START_KM = 0.35  # the water of the beach: what joins it this near, however narrow
OVERSEAS_SOUTH_OF = 41.0
PROCESSES = 4
# From the point between Royan and Saint-Georges-de-Didonne to the Pointe de Grave: the estuary is on the left of that line.
GIRONDE = ((45.607, -1.005), (45.571, -1.072))
GIRONDE_BOX = (44.9, -1.072, 45.65, -0.2)  # south, west, north, east

# Pools and basins behind a wall, that the limit at high water does not show. By the reference of the source.
POOLS = {
    "17093/559",  # Plan d'Eau Amenage, Le Château-d'Oléron
    "17168/576",  # Grande Retenue, Fouras
    "22055/711",  # Piscine du Quai, Binic
    "22325/805",  # La Piscine, Saint-Quay-Portrieux
    "44012/1902",  # Plan d'Eau Maurice Giros, La Bernerie-en-Retz
    "85194/3018",  # Plan d'Eau Dombret, Les Sables-d'Olonne
    "way/1494452692",  # La Piscine, Cannes
    "way/266456461",  # Plage du Bassin Dombret, Les Sables-d'Olonne
}


def in_the_gironde(lat: float, lon: float) -> bool:
    south, west, north, east = GIRONDE_BOX
    if not (south <= lat <= north and west <= lon <= east):
        return False
    (lat1, lon1), (lat2, lon2) = GIRONDE
    return (lon2 - lon1) * (lat - lat1) - (lat2 - lat1) * (lon - lon1) > 0


def _spread(start: np.ndarray, free: np.ndarray, far: float) -> np.ndarray:
    """The way through the ``free`` cells from those of ``start`` (its value there), up to ``far``; infinite where none goes."""
    way = np.where(free, start, np.inf)
    for _ in range(int(far / STEP_KM) * 4):
        around = np.pad(way, 1, constant_values=np.inf)
        rows, cols = way.shape
        best = np.minimum.reduce(
            [
                around[1 + i : 1 + i + rows, 1 + j : 1 + j + cols] + STEP_KM * math.hypot(i, j)
                for i in (-1, 0, 1)
                for j in (-1, 0, 1)
            ]
        )
        best = np.where(free & (best <= far), best, np.inf)
        if np.array_equal(best, way):
            break
        way = best
    return way


def way_to_the_sea(sea: _Sea, lat: float, lon: float) -> Optional[float]:
    """Kilometres of water from the beach to the wide sea, ``None`` beyond ``WAY_KM`` or by a passage narrower than ``WIDTH_KM``."""
    at = sea.km(Point(lon, lat))
    half = WAY_KM + START_KM
    along = np.arange(-round(half / STEP_KM), round(half / STEP_KM) + 1) * STEP_KM
    x, y = np.meshgrid(at.x + along, at.y + along)
    frame = box(at.x - half - 1, at.y - half - 1, at.x + half + 1, at.y + half + 1)
    near = sea._land.geometries.take(sea._land.query(frame))
    land = shapely.union_all(shapely.make_valid(shapely.clip_by_rect(near, *frame.bounds)))

    shapely.prepare(land)
    cells = shapely.points(x, y)

    def water(clear_km: float) -> np.ndarray:
        return ~shapely.dwithin(land, cells, clear_km)

    away = np.hypot(x - at.x, y - at.y)
    # Far enough from the land for a step of the grid, a diagonal one too, not to cross a thin breakwater.
    wet = water(STEP_KM * 0.71)
    if not wet.any() or away[wet].min() > SHORE_KM + STEP_KM:
        return None
    # The nearest water alone: that of a lagoon is not left for the ocean behind the bar. On a bar between two waters as near as each
    # other, nothing says which is that of the beach: both must reach the sea.
    beside = wet & (away <= away[wet].min() + STEP_KM)
    round_it, wide = wet & (away <= START_KM), water(WIDTH_KM / 2)
    offshore = shapely.contains_xy(sea._wide, x, y)
    longest = 0.0
    while beside.any():
        first = np.full(away.shape, np.inf)
        first.flat[np.where(beside, away, np.inf).argmin()] = 0.0
        start = _spread(first, round_it, START_KM)
        reached = _spread(start, wide, WAY_KM)[offshore]
        if not np.isfinite(reached).any():
            return None
        longest = max(longest, float(reached.min()))
        beside &= ~np.isfinite(start)
    return round(longest, 2)


def _square(job: tuple[tuple[int, int], list[BaseGeometry], list[tuple[float, float]]]) -> list[Optional[float]]:
    corner, land, places = job
    sea = _Sea(corner, STRtree(land), neighbours(), [])
    return [way_to_the_sea(sea, *place) for place in places]


def ways(places: Sequence[tuple[float, float]], land: Sequence[BaseGeometry], processes: int = 1) -> list[Optional[float]]:
    """``way_to_the_sea`` of each place (latitude, longitude), in their order; ``land`` comes from ``land_of``."""
    squares: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (lat, lon) in enumerate(places):
        squares[(math.floor(lat), math.floor(lon))].append(i)
    tree = STRtree(land)
    order = sorted(squares, key=lambda corner: -len(squares[corner]))
    jobs = []
    for lat, lon in order:
        around = tree.query(box(lon - 1, lat - 0.6, lon + 2, lat + 1.6), predicate="intersects")  # the frame of `_Sea`
        jobs.append(((lat, lon), list(tree.geometries.take(np.sort(around))), [places[i] for i in squares[(lat, lon)]]))
    if processes > 1:
        with Pool(processes) as pool:
            results = pool.map(_square, jobs, chunksize=1)
    else:
        results = [_square(job) for job in jobs]
    answer: list[Optional[float]] = [None] * len(places)
    for corner, found in zip(order, results, strict=True):
        for i, way in zip(squares[corner], found, strict=True):
            answer[i] = way
    return answer


def asked(ref: str, lat: float, lon: float, exposure: Optional[str]) -> bool:
    """Whether the tool looks for the way of a place: without an answer, near the gauges it was measured against, not a pool."""
    return exposure is None and lat > OVERSEAS_SOUTH_OF and not in_the_gironde(lat, lon) and ref not in POOLS


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cache-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    from tools.build_bathing_exposures import every_site
    from tools.build_beaches_ski_areas import WFS_COAST, lines_of, wfs

    coast = wfs(WFS_COAST, args.cache_dir, "ign-coast", True)
    places: list[Any] = [
        e.beach for e in beaches.beach_entries() if e.beach.water == "sea" and e.beach.country == "FR"
    ]
    places += [site.place for site in every_site()]
    kept = [p for p in places if asked(p.ref, p.lat, p.lon, p.exposure)]
    land = land_of([[(lon, lat) for lat, lon in line] for line in lines_of(coast["features"])])
    found = ways([(p.lat, p.lon) for p in kept], land, PROCESSES)
    ids = sorted(p.id for p, way in zip(kept, found, strict=True) if way is not None)
    # `id: true`, as `bathing-exposures.json`: in a plain list, two names in a row look like a secret to the scan of the repository.
    data = {"ign_read_utc": coast["timeStamp"], "tide": dict.fromkeys(ids, True)}
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(kept)} places without an answer looked at, the tide holds at {len(ids)}")


if __name__ == "__main__":
    main()
