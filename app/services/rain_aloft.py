"""What the learned rain is told of the terrain and of the air above: the numbers added to those of ``rain_model.py`` (ADR 0114).

Three groups, in the order the trees were learned with (``NAMES``):

1. the **terrain** (10): how high and how rough the place is, how far the sea is, and what the showers that come to it have crossed: how much
   they climb, the highest ground upstream, the part of their way over the sea;
2. the **air above** (15): wind at 700 and 925 hPa (about 3,000 and 750 m), how it differs from the motion the radar shows, humidity and vertical
   motion, instability, water in the whole column, and the lift of these winds on the slopes;
3. the **clouds** (9): low, middle and high cover at the hour of the image, two hours later, and the change between the two.

The terrain comes from a file of the repository (``app/data/rain-terrain.md``), the rest from one run of NOAA's GFS
(``app/collectors/noaa_gfs.py``). A forecast is not a measure: these numbers only feed a calculation, they are never shown as an observation.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.services.rain_model import KM_PER_DEG, KM_PER_DEG_EAST

MODEL_FILE = Path(__file__).resolve().parents[1] / "data" / "rain-model-aloft.npz"
TERRAIN_FILE = MODEL_FILE.with_name("rain-terrain.npz")
SOUTH, WEST, CELLS_PER_DEG = 40.0, -8.0, 50  # the corner of the terrain grid, and its step: 0.02 degree
SEA_SCALE = 250  # a byte of the file is the part of the cell in the sea, in 250ths
FAR_FROM_SEA_KM = 200.0
STILL_KM = 0.15  # under this motion in 5 minutes there is no upstream

#: The fields of GFS, in the order of the table the collector gives: name in NOAA's index, level, and hours after the hour of the image.
FIELDS: tuple[tuple[str, str, int], ...] = (
    ("LCDC", "low cloud layer", 0),
    ("MCDC", "middle cloud layer", 0),
    ("HCDC", "high cloud layer", 0),
    ("UGRD", "700 mb", 0),
    ("VGRD", "700 mb", 0),
    ("UGRD", "925 mb", 0),
    ("VGRD", "925 mb", 0),
    ("RH", "700 mb", 0),
    ("VVEL", "700 mb", 0),
    ("CAPE", "surface", 0),
    ("PWAT", "entire atmosphere (considered as a single layer)", 0),
    ("LCDC", "low cloud layer", 2),
    ("MCDC", "middle cloud layer", 2),
    ("HCDC", "high cloud layer", 2),
)
#: The part of GFS's grid that is kept: 0.25 degree, from its north-west corner, 53 rows (to 40 N) and 73 columns (to 11 E).
GRID_NORTH, GRID_WEST, GRID_PER_DEG, GRID_SHAPE = 53.0, -7.0, 4, (53, 73)

TERRAIN = ("height", "hollow", "crest", "roughness", "sea_km", "sea_around", "climb_10km", "climb_30km", "shelter", "sea_upstream")
AIR = ("u700", "v700", "u925", "v925", "speed700", "speed925", "shear", "off_motion", "humidity700", "vertical700", "cape", "water", "lift925",
       "lift700", "sea_upwind")  # fmt: skip
CLOUDS = ("low", "middle", "high", "low_2h", "middle_2h", "high_2h", "low_change", "middle_change", "high_change")
NAMES = TERRAIN + AIR + CLOUDS


def _smooth(grid: np.ndarray, sigma_km: float) -> np.ndarray:
    """Gaussian mean around each cell; the edge of the grid is prolonged."""
    for axis, cell_km in ((0, KM_PER_DEG / CELLS_PER_DEG), (1, KM_PER_DEG_EAST / CELLS_PER_DEG)):
        sigma = sigma_km / cell_km
        reach = int(4 * sigma + 0.5)
        weight = np.exp(-0.5 * (np.arange(-reach, reach + 1) / sigma) ** 2)
        weight /= weight.sum()
        moved = np.moveaxis(grid, axis, 0)
        padded = np.concatenate([np.repeat(moved[:1], reach, axis=0), moved, np.repeat(moved[-1:], reach, axis=0)])
        total = np.zeros_like(moved, dtype=np.float64)
        for k, w in enumerate(weight):
            total += w * padded[k : k + len(moved)]
        grid = np.moveaxis(total, 0, axis)
    return grid


def _km_to_sea(sea: np.ndarray) -> np.ndarray:
    """The distance of each cell to the nearest one in the sea, up to ``FAR_FROM_SEA_KM``."""
    row_km, column_km = KM_PER_DEG / CELLS_PER_DEG, KM_PER_DEG_EAST / CELLS_PER_DEG
    along = np.where(sea, 0.0, np.inf)  # first along the columns, both ways, then across them
    for i in range(1, len(along)):
        along[i] = np.minimum(along[i], along[i - 1] + row_km)
    for i in range(len(along) - 2, -1, -1):
        along[i] = np.minimum(along[i], along[i + 1] + row_km)
    squared = along**2
    best = squared.copy()
    for k in range(1, int(FAR_FROM_SEA_KM / column_km) + 1):
        across = (k * column_km) ** 2
        best[:, k:] = np.minimum(best[:, k:], squared[:, :-k] + across)
        best[:, :-k] = np.minimum(best[:, :-k], squared[:, k:] + across)
    return np.minimum(np.sqrt(best), FAR_FROM_SEA_KM)


def _between(grid: np.ndarray, row: np.ndarray, column: np.ndarray) -> np.ndarray:
    """The value between the four nearest cells; outside the grid, that of its edge."""
    row, column = np.clip(row, 0, grid.shape[0] - 1), np.clip(column, 0, grid.shape[1] - 1)
    i, j = np.minimum(row.astype(np.int64), grid.shape[0] - 2), np.minimum(column.astype(np.int64), grid.shape[1] - 2)
    a, b = row - i, column - j
    return (1 - a) * ((1 - b) * grid[i, j] + b * grid[i, j + 1]) + a * ((1 - b) * grid[i + 1, j] + b * grid[i + 1, j + 1])


@dataclass(frozen=True)
class Terrain:
    """Mean heights around each cell (m), and the sea."""

    near: np.ndarray  # over 3 km
    wide: np.ndarray  # over 10 km
    region: np.ndarray  # over 20 km
    roughness: np.ndarray
    sea: np.ndarray
    sea_around: np.ndarray
    sea_km: np.ndarray
    slope_north: np.ndarray  # metres a metre, over 10 km
    slope_east: np.ndarray

    def at(self, grid: np.ndarray, lat: np.ndarray, lon: np.ndarray) -> np.ndarray:
        return _between(grid, (lat - SOUTH) * CELLS_PER_DEG - 0.5, (lon - WEST) * CELLS_PER_DEG - 0.5)


def build_terrain(height_m: np.ndarray, sea: np.ndarray) -> Terrain:
    """From the height of each cell and the part of it in the sea (first row in the south)."""
    height, sea = height_m.astype(np.float64), sea.astype(np.float64)
    wide = _smooth(height, 10)
    slope_north, slope_east = np.gradient(wide, KM_PER_DEG / CELLS_PER_DEG * 1000, KM_PER_DEG_EAST / CELLS_PER_DEG * 1000)
    grids = [
        _smooth(height, 3),
        wide,
        _smooth(height, 20),
        np.sqrt(np.maximum(_smooth(height**2, 10) - wide**2, 0)),
        sea,
        _smooth(sea, 15),
        _km_to_sea(sea >= 0.5),
        slope_north,
        slope_east,
    ]
    return Terrain(*(grid.astype(np.float32) for grid in grids))


@lru_cache(maxsize=1)
def load_terrain(path: Path = TERRAIN_FILE) -> Terrain:
    with np.load(path, allow_pickle=False) as z:
        return build_terrain(z["height_m"], z["sea"] / SEA_SCALE)


def _upstream(lat: np.ndarray, lon: np.ndarray, north: np.ndarray, east: np.ndarray, km: float) -> tuple[np.ndarray, np.ndarray]:
    """The places ``km`` back along a direction (a unit vector)."""
    return lat - north * km / KM_PER_DEG, lon - east * km / (KM_PER_DEG * np.cos(np.radians(lat)))


def _terrain(land: Terrain, lat: np.ndarray, lon: np.ndarray, north_km: np.ndarray, east_km: np.ndarray) -> np.ndarray:
    speed = np.hypot(north_km, east_km)
    moves = speed > STILL_KM
    north, east = (np.where(moves, v / np.maximum(speed, 0.01), 0) for v in (north_km, east_km))
    path = [_upstream(lat, lon, north, east, km) for km in (5, 10, 15, 20, 30, 40, 50, 60)]
    crossed = np.stack([land.at(land.near, *place) for place in path])
    over_sea = np.stack([land.at(land.sea, *place) for place in path]).mean(axis=0)
    height = land.at(land.near, lat, lon)
    columns = [
        height,
        land.at(land.region, lat, lon) - height,
        height - land.at(land.wide, lat, lon),
        land.at(land.roughness, lat, lon),
        land.at(land.sea_km, lat, lon),
        land.at(land.sea_around, lat, lon),
        *(np.where(moves, v, np.nan) for v in (height - crossed[1], height - crossed[4], crossed.max(axis=0) - height, over_sea)),
    ]
    return np.stack(columns, axis=1)


def _air(land: Terrain, sky: np.ndarray, lat: np.ndarray, lon: np.ndarray, north_ms: np.ndarray, east_ms: np.ndarray) -> np.ndarray:
    row, column = (GRID_NORTH - lat) * GRID_PER_DEG, (lon - GRID_WEST) * GRID_PER_DEG
    low, middle, high, u700, v700, u925, v925, humidity, vertical, cape, water, low2, middle2, high2 = (_between(f, row, column) for f in sky)
    speed925 = np.hypot(u925, v925)
    north, east = v925 / np.maximum(speed925, 0.1), u925 / np.maximum(speed925, 0.1)
    sea_upwind = np.stack([land.at(land.sea, *_upstream(lat, lon, north, east, km)) for km in (10, 20, 30, 40, 50, 60)]).mean(axis=0)
    slope_north, slope_east = land.at(land.slope_north, lat, lon), land.at(land.slope_east, lat, lon)
    moves = np.hypot(north_ms, east_ms) > STILL_KM * 1000 / 300
    columns = [
        *(u700, v700, u925, v925),
        *(np.hypot(u700, v700), speed925, np.hypot(u700 - u925, v700 - v925)),
        np.where(moves, np.hypot(u700 - east_ms, v700 - north_ms), np.nan),
        *(humidity, vertical, cape, water),
        *(v925 * slope_north + u925 * slope_east, v700 * slope_north + u700 * slope_east),
        sea_upwind,
        *(low, middle, high, low2, middle2, high2, low2 - low, middle2 - middle, high2 - high),
    ]
    return np.stack(columns, axis=1)


def inputs(lat: np.ndarray, lon: np.ndarray, north: np.ndarray, east: np.ndarray, sky: np.ndarray, land: Terrain) -> np.ndarray:
    """``(points, len(NAMES))``. ``north`` and ``east``: the motion of the showers, in cells of 0.01 degree in 5 minutes, as the gateway gives it;
    ``sky``: the fields of GFS, ``(len(FIELDS), *GRID_SHAPE)``."""
    if sky.shape != (len(FIELDS), *GRID_SHAPE):
        raise ValueError(f"unexpected fields of the air above: {sky.shape}")
    north_km, east_km = north * 0.01 * KM_PER_DEG, east * 0.01 * KM_PER_DEG_EAST
    ground = _terrain(land, lat, lon, north_km, east_km)
    above = _air(land, sky, lat, lon, north_km * 1000 / 300, east_km * 1000 / 300)
    return np.concatenate([ground, above], axis=1).astype(np.float32)
