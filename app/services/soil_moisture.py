"""The moisture of the soil at a position (``GET /v1/soil-moisture``, Météo-France SIM2, ADR 0058).

The cell is the centre of the SIM2 grid (8 km) nearest the position, found offline in ``meteofrance-sim2-grid.json.gz`` (Météo-France's table of
the cells); a position outside metropolitan France (the department is found as for the forest fire danger) or farther than ``MAX_CELL_KM`` from
any centre is ``outside_coverage``. The values are Météo-France's, for that cell; the class of the index is Météo-France's table
(``sswi_class``), applied by Vigie. Météo-France warns that a standardized index is not averaged over an area: Vigie gives one cell, never a mean.
"""

from __future__ import annotations

import gzip
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Optional

import numpy as np

from app.attribution import credit_text
from app.collectors.meteofrance_sim import MeteoFranceSimCollector, sswi_class
from app.models.soil_moisture import SoilMoistureCell, SoilMoistureDay, SoilMoistureResponse
from app.services.forest_fire import department_of
from app.services.geodesy import haversine_km
from app.services.geoindex import GeometryIndex

GRID_FILE = Path(__file__).resolve().parents[1] / "data" / "meteofrance-sim2-grid.json.gz"
CREDIT = ("meteofrance_sim",)
# Half the diagonal of a cell of 8 km is 5.7 km: a position of the coast or the border can be a little farther from the nearest centre.
MAX_CELL_KM = 8.0
NOTE = (
    "The moisture of the root zone of the soil (about the first two metres) modelled by Météo-France's SIM2 chain on an 8 km grid, for the cell "
    "nearest the position: the soil wetness index (1 at field capacity, 0 at the wilting point) and the standardized index over 10 days, which "
    "places the last 10 days among the same days of 1991-2020 (-0.84, -1.28 and -1.75: as dry as one year in 5, 10 and 25). The day before its "
    "publication; a model of the cell, not a measure of a field or a garden."
)


@lru_cache(maxsize=1)
def sim_grid() -> tuple[np.ndarray, list[tuple[int, int]]]:
    """The centres of the cells (lat, lon in degrees, one row each) and their Lambert coordinates, read once."""
    with gzip.open(GRID_FILE, "rt", encoding="utf-8") as fh:
        cells = json.load(fh)["cells"]
    centres = np.array([[c[2], c[3]] for c in cells], dtype=np.float64)
    return centres, [(int(c[0]), int(c[1])) for c in cells]


def nearest_cell(lat: float, lon: float) -> Optional[tuple[int, int, float, float, float]]:
    """``(lambx_hm, lamby_hm, lat, lon, distance_km)`` of the nearest centre within ``MAX_CELL_KM``, else ``None``."""
    centres, keys = sim_grid()
    cos_lat = math.cos(math.radians(lat))
    squared = (centres[:, 0] - lat) ** 2 + ((centres[:, 1] - lon) * cos_lat) ** 2
    i = int(np.argmin(squared))
    distance = haversine_km(lat, lon, float(centres[i, 0]), float(centres[i, 1]))
    if distance > MAX_CELL_KM:
        return None
    return keys[i][0], keys[i][1], float(centres[i, 0]), float(centres[i, 1]), distance


def _number(value: float) -> Optional[float]:
    return None if math.isnan(value) else round(float(value), 3)


async def query_soil_moisture(
    collector: Optional[MeteoFranceSimCollector], *, lat: float, lon: float, geometries: Optional[GeometryIndex] = None
) -> SoilMoistureResponse:
    """The moisture of the soil at the cell nearest a position, or why there is none."""
    base = {"lat": lat, "lon": lon, "attribution": credit_text(*CREDIT)}
    found = nearest_cell(lat, lon) if department_of(lat, lon, geometries) is not None else None
    if found is None:
        return SoilMoistureResponse(
            status="outside_coverage",
            note="Météo-France's SIM2 chain covers metropolitan France (Corsica included): nothing is estimated elsewhere.",
            **base,
        )
    x, y, cell_lat, cell_lon, distance = found
    cell = SoilMoistureCell(lambx_hm=x, lamby_hm=y, lat=cell_lat, lon=cell_lon, distance_km=round(distance, 1))
    try:
        if collector is None:
            raise RuntimeError("no soil moisture collector")
        grid = await collector.fetch_grid()
    except Exception:
        return SoilMoistureResponse(
            status="unavailable", cell=cell, note="Météo-France's soil moisture cannot be read right now; try again later.", **base
        )
    row = grid.cells.get((x, y))
    series = (
        [SoilMoistureDay(date=d, swi=_number(grid.swi[row, i]), sswi_10d=_number(grid.sswi[row, i])) for i, d in enumerate(grid.dates)]
        if row is not None
        else []
    )
    latest = next((day for day in reversed(series) if day.sswi_10d is not None), None)
    if latest is None:
        return SoilMoistureResponse(
            status="unavailable", cell=cell, series=series, note="Météo-France's file gave no soil moisture for this cell.", **base
        )
    return SoilMoistureResponse(
        status="available",
        cell=cell,
        date=latest.date,
        swi=latest.swi,
        sswi_10d=latest.sswi_10d,
        sswi_class=sswi_class(latest.sswi_10d),  # type: ignore[arg-type]
        series=series,
        derived=["cell", "sswi_class"],
        note=NOTE,
        **base,
    )
