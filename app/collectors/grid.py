"""Point grids: the position sent upstream and used in cache keys is snapped to a grid.

The weather models are coarser than the 0.01 degree (about 1 km) the collectors used to round to:
AROME 1.5 km, ICON-D2 2 km, HRRR 3 km, IFS 9 km and more. Two clients a few kilometres apart get
the same model values, so they share one upstream call and one cache entry.

Only the upstream request and the cache key use the snapped point. The exact position of the client
is kept by the callers: it is what the responses report and what the distances to the hazards use.

The step of each grid (in degrees) comes from an environment variable:

=================================  =======  =========================================
Variable                           Default  Used for
=================================  =======  =========================================
``VIGIE_GRID_FORECAST_DEG``        0.05     Open-Meteo forecast and MET Norway
``VIGIE_GRID_AIR_QUALITY_DEG``     0.1      Open-Meteo Air Quality
``VIGIE_GRID_FLOOD_DEG``           0.1      Open-Meteo Flood (GloFAS)
``VIGIE_GRID_MARINE_DEG``          0.1      Open-Meteo Marine
``VIGIE_GRID_RAIN_NOWCAST_DEG``    0.01     Météo-France PIAF rain (vigie-meteo gateway)
``VIGIE_GRID_ELEVATION_M``         50       Elevation quantization step in metres (``GET /v1/point?elevation=``)
=================================  =======  =========================================

PIAF is the exception by default: its grid is about 1 km (0.01 degree) and a shower is often smaller than the 5 km cell of the
forecast grid, so the rain of the next hour is read at the client's own kilometre. On ``GET /v1/point``, a client may also ask
explicitly for ``forecast_grid=0.01`` on a ``0.01°`` node in metropolitan France and Corsica (for watched places, ADR 0098),
where the vigie-meteo gateway serves Météo-France's AROME France HD (~1.5 km) locally without Météo-France portal quota.

A value that is not a number between 0.0001 and 10 is ignored (the default is used).
"""

from __future__ import annotations

import math
import os
from typing import Optional

DEFAULT_FORECAST_GRID_DEG = 0.05
FINE_FORECAST_GRID_DEG = 0.01
ALLOWED_FORECAST_GRIDS_DEG: tuple[float, float] = (FINE_FORECAST_GRID_DEG, DEFAULT_FORECAST_GRID_DEG)
# The cells a client may say its position is the node of (`cell` of `/v1/point`, `/v1/avalanches` and `/v1/drought`, ADR 0092,
# amended on 2026-12-20): the grids the API serves, and nothing else. Any width was taken up to 0.1°: with a tiny one (0.0001°) any
# position was the "node" of its cell.
NODE_CELLS_DEG: tuple[float, float] = ALLOWED_FORECAST_GRIDS_DEG
# How close a ``cell`` must be to a served width to be that width: a client that works out its cell (``0.1 / 2``,
# ``0.05000000000000001``) is not refused for the last bit of a float, and nothing wider than a rounding error passes.
NODE_CELL_REL_TOL = 1e-9


def served_node_cell(cell: float) -> Optional[float]:
    """The served grid (``NODE_CELLS_DEG``) that ``cell`` is, within ``NODE_CELL_REL_TOL``, or None. The width returned is the
    API's own (``0.05``, never ``0.05000000000000001``), for the cache keys and the answer."""
    if isinstance(cell, bool) or not math.isfinite(cell):
        return None
    for step in NODE_CELLS_DEG:
        if math.isclose(float(cell), step, rel_tol=NODE_CELL_REL_TOL, abs_tol=0.0):
            return step
    return None
DEFAULT_AIR_QUALITY_GRID_DEG = 0.1
DEFAULT_FLOOD_GRID_DEG = 0.1
DEFAULT_MARINE_GRID_DEG = 0.1
DEFAULT_RAIN_NOWCAST_GRID_DEG = 0.01

# 4 decimals is also the most MET Norway accepts (a request with more returns 403).
MIN_GRID_DEG = 0.0001
MAX_GRID_DEG = 10.0


def grid_step_from_env(name: str, default: float) -> float:
    """Read a grid step in degrees from the environment variable ``name``; ``default`` when unusable."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if not math.isfinite(value) or not (MIN_GRID_DEG <= value <= MAX_GRID_DEG):
        return default
    return value


def snap_to_grid(lat: float, lon: float, step_deg: float) -> tuple[float, float]:
    """Return the grid point nearest to ``(lat, lon)`` for a grid of ``step_deg`` degrees.

    The grid is made of the multiples of ``step_deg``. The result has at most 4 decimals, the latitude
    stays within [-90, 90] and the longitude within [-180, 180].
    """
    snapped_lat = round(float(lat) / step_deg) * step_deg
    snapped_lon = round(float(lon) / step_deg) * step_deg
    snapped_lat = min(90.0, max(-90.0, snapped_lat))
    if snapped_lon > 180.0:
        snapped_lon -= 360.0
    elif snapped_lon < -180.0:
        snapped_lon += 360.0
    # ``+ 0.0`` turns a negative zero into 0.0 so that the cache key never reads "-0.0000".
    return round(snapped_lat, 4) + 0.0, round(snapped_lon, 4) + 0.0


def is_grid_node(lat: float, lon: float, step_deg: float) -> bool:
    """Whether ``(lat, lon)`` is already a node of the ``step_deg`` grid (within 1e-9 degree; never a raw position, ADR 0092)."""
    if (
        isinstance(lat, bool)
        or isinstance(lon, bool)
        or isinstance(step_deg, bool)
        or not (
            math.isfinite(lat)
            and math.isfinite(lon)
            and math.isfinite(step_deg)
            and step_deg > 0.0
            and -90.0 <= lat <= 90.0
            and -180.0 <= lon <= 180.0
        )
    ):
        return False
    raw_lat = round(float(lat) / step_deg) * step_deg
    raw_lon = round(float(lon) / step_deg) * step_deg
    return abs(float(lat) - raw_lat) <= 1e-9 and abs(float(lon) - raw_lon) <= 1e-9


# The altitudes a point's weather can be asked for (m above sea level): the shores of the Dead Sea, a little above Everest.
MIN_ELEVATION_M = -500
MAX_ELEVATION_M = 9000
DEFAULT_ELEVATION_STEP_M = 50
MIN_ELEVATION_STEP_M = 1
MAX_ELEVATION_STEP_M = 1000


def elevation_step_from_env(
    name: str = "VIGIE_GRID_ELEVATION_M",
    default: int = DEFAULT_ELEVATION_STEP_M,
) -> int:
    """Read an elevation quantization step in metres from ``name``; ``default`` when unusable."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    if not (MIN_ELEVATION_STEP_M <= value <= MAX_ELEVATION_STEP_M):
        return default
    return value


def snap_elevation_m(elevation_m: float, step_m: Optional[int] = None) -> int:
    """Snap ``elevation_m`` to the nearest multiple of ``step_m`` (default ``VIGIE_GRID_ELEVATION_M`` or 50 m), clamped to valid bounds."""
    step = elevation_step_from_env() if step_m is None else int(step_m)
    if step <= 0:
        step = DEFAULT_ELEVATION_STEP_M
    snapped = int(round(float(elevation_m) / step)) * step
    return max(MIN_ELEVATION_M, min(MAX_ELEVATION_M, snapped))


def elevation_key(elevation_m: Optional[int]) -> str:
    """The end of a cache key for weather asked at ``elevation_m`` metres: empty when no altitude was asked (the cell's own)."""
    return "" if elevation_m is None else f"@{elevation_m}m"


def coord_str(value: float) -> str:
    """Format a coordinate for a URL: at most 4 decimals, no trailing zeros."""
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text
