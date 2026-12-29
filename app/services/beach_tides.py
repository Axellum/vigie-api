"""The high and low waters of every beach of France by the sea, in one answer (``GET /v1/beaches/tides``).

The maps draw on the pill of a beach how full the sea is, whether it rises, and the hour of its next high or low water. Asked one by
one (``GET /v1/tides``), that is one request per beach in view. Here the 3,603 beaches of the list of the towns (ADR 0095) are worked
out together: the same tide as ``GET /v1/tides`` at the point of the beach (the harmonic constants of the REFMAR gauge that covers it,
else the cells of FES2022b around it, ADR 0105), its turns only, over two days and more.

Beaches of one gauge share one curve, so the curves are listed apart and a beach names its own. Only a beach that faces the open sea
(``exposure``, ADR 0131) has a curve: the tide of the ocean is not that of a marine lake or a lagoon, and the clients show the waves of
the open sea with the tide. ``tide_without_waves`` names the beaches and bathing sites whose waves are not known and where the tide
holds all the same (ADR 0139). A beach inland has none, nor has one with no sea cell near: ``null``, never a tide borrowed from elsewhere. A coast that hardly has a tide keeps its small figures:
whether they are worth drawing is the client's choice.

Nothing is asked of a provider. The answer is worked out once per ``STEP_S`` and kept serialized.
"""

from __future__ import annotations

import asyncio
import json
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

import numpy as np

from app import clock
from app.attribution import TIDES, TIDES_CALIBRATED, credit_text
from app.etag import etag_of
from app.models.tides import NOT_FOR_NAVIGATION
from app.services import beaches, tides, towns_weather

# The ids that `tools/build_tide_reach.py` wrote: the beaches and the bathing sites the sea joins widely.
TIDE_ALONE_FILE = Path(__file__).resolve().parents[1] / "data" / "tide-without-waves.json"

# The answer is the same for six hours; it holds the turns of the 54 hours after the start of these six, so 48 at least from now.
STEP_S = 6 * 3600
WINDOW_S = 54 * 3600
CACHE_CONTROL = "public, max-age=900, stale-while-revalidate=3600"
# The curve is sampled every minute, as `GET /v1/tides` samples it: every 5 minutes, one turn in some was a minute off the one it gives.
SAMPLE_MINUTES = 1
# Read wider than the window on each side: the turn before it and the one after it are given too (a diurnal tide turns every 12 h).
PADDING_S = 36 * 3600
CURVES_AT_ONCE = 64  # some megabytes at a time
ROW_FIELDS = ("place_id", "lat", "lon", "curve")
DERIVED = ("curves", "beaches.curve", "tide_without_waves")
NOTE = (
    "The turns of the tide at the beaches of France of `GET /v1/towns/weather`, as `GET /v1/tides` gives them at the point of each beach. "
    "The tide of the open coast near the beach: inside a bay, a harbour or an estuary the real one can come later and be higher or lower, "
    "and the weather is not in it."
)


@dataclass(frozen=True)
class _Curve:
    """The constants one or several beaches share: a gauge's (with the indices of its constituents) or a blend of model cells."""

    constants: np.ndarray
    indices: Optional[np.ndarray]
    semidiurnal: bool


@dataclass(frozen=True)
class _Coast:
    """Every beach of the list with the number of its curve (``None``: no tide there)."""

    curves: tuple[_Curve, ...]
    beaches: tuple[tuple[str, float, float, Optional[int]], ...]
    has_gauge: bool


@lru_cache(maxsize=1)
def tide_without_waves() -> tuple[str, ...]:
    """The ids of the beaches and bathing sites whose waves are not known and where the tide of the open sea holds."""
    return tuple(json.loads(TIDE_ALONE_FILE.read_text(encoding="utf-8"))["tide"])


@lru_cache(maxsize=1)
def _coast() -> _Coast:
    """Which constants each beach reads. They depend on the bundled files only: worked out once."""
    model = tides.model()
    facing_the_sea = {entry.beach.id for entry in beaches.beach_entries() if entry.beach.exposure == "open"}
    curves: list[_Curve] = []
    of_gauge: dict[str, int] = {}
    rows: list[tuple[str, float, float, Optional[int]]] = []
    for town in towns_weather.load_towns():
        if town.kind != towns_weather.KIND_BEACH or town.place_id is None:
            continue
        number: Optional[int] = None
        if town.place_id in facing_the_sea:
            gauge = tides.harmonic_station_for(town.lat, town.lon)
            if gauge is not None:
                if gauge.station_id not in of_gauge:
                    of_gauge[gauge.station_id] = len(curves)
                    curves.append(_Curve(gauge.constants, model.constituent_indices(gauge.constituents), tides.is_semidiurnal(gauge.constituents, gauge.constants)))
                number = of_gauge[gauge.station_id]
            else:
                try:
                    cell = model.nearest_cells_idw(town.lat, town.lon)
                except tides.NoTideHere:
                    pass
                else:
                    number = len(curves)
                    curves.append(_Curve(cell.constants, None, tides.is_semidiurnal(model.constituents, cell.constants)))
        rows.append((town.place_id, town.lat, town.lon, number))
    return _Coast(tuple(curves), tuple(rows), bool(of_gauge))


def _turns(extremes: list[tides.Extreme], start: int, end: int) -> list[list[Any]]:
    """The turns from the last one at or before ``start`` to the first one at or after ``end``: minutes from ``start``, 1 for a high
    water and 0 for a low one, height in centimetres."""
    at = [round((tides.unix_from_mjd(extreme.mjd) - start) / 60.0) for extreme in extremes]
    last = (end - start) // 60
    first = max((i for i, minute in enumerate(at) if minute <= 0), default=0)
    after = min((i for i, minute in enumerate(at) if minute >= last), default=len(at) - 1)
    return [[at[i], int(extremes[i].kind == "high"), round(extremes[i].height_m * 100)] for i in range(first, after + 1)]


def curves_over(start: int, end: int) -> list[list[list[Any]]]:
    """The turns of every curve of the coast over ``start`` to ``end`` (Unix seconds)."""
    model, coast = tides.model(), _coast()
    first, last = tides.mjd_from_unix(start - PADDING_S), tides.mjd_from_unix(end + PADDING_S)
    if first < model.first_mjd or last > model.last_mjd:
        raise ValueError("time outside the table of the tide arguments")
    moments = first + np.arange(int(round((last - first) * 1440 / SAMPLE_MINUTES)) + 1) * SAMPLE_MINUTES * tides.MINUTE
    out: list[list[list[Any]]] = [[] for _ in coast.curves]
    cells = [i for i, curve in enumerate(coast.curves) if curve.indices is None]
    with tides.shared_oscillations():
        for at in range(0, len(cells), CURVES_AT_ONCE):
            some = cells[at : at + CURVES_AT_ONCE]
            heights = model.heights(np.stack([coast.curves[i].constants for i in some]), moments)
            for i, row in zip(some, heights, strict=True):
                out[i] = _turns(tides.find_extremes(moments, row, semidiurnal=coast.curves[i].semidiurnal), start, end)
        for i, curve in enumerate(coast.curves):
            if curve.indices is not None:
                height = model.harmonic_heights(curve.indices, curve.constants, moments)
                out[i] = _turns(tides.find_extremes(moments, height, semidiurnal=curve.semidiurnal), start, end)
    return out


def serialize(now: float) -> tuple[bytes, str]:
    """The answer of the six hours that hold ``now``, as UTF-8 JSON and its entity tag."""
    coast = _coast()
    start = int(now // STEP_S) * STEP_S
    curves = curves_over(start, start + WINDOW_S)
    payload = {
        "status": "ok",
        "start_utc": start,
        "end_utc": start + WINDOW_S,
        "count": len(coast.beaches),
        "curves": curves,
        "fields": list(ROW_FIELDS),
        # A curve that never turns over the window says nothing: its beaches have none.
        "beaches": [
            [place_id, lat, lon, number if number is not None and len(curves[number]) >= 2 else None]
            for place_id, lat, lon, number in coast.beaches
        ],
        "tide_without_waves": tide_without_waves(),
        "derived": list(DERIVED),
        "note": NOTE,
        "disclaimer": NOT_FOR_NAVIGATION,
        "attribution": credit_text(*(TIDES_CALIBRATED if coast.has_gauge else TIDES)),
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return body, etag_of(body)


_lock = threading.Lock()
_kept: Optional[tuple[int, tuple[bytes, str]]] = None


def clear_cache() -> None:
    """Forget the answer kept (for tests)."""
    global _kept
    with _lock:
        _kept = None


_running: Optional[asyncio.Task[tuple[bytes, str]]] = None


async def ready() -> tuple[bytes, str]:
    """The answer of now without blocking the loop: the requests that come while it is worked out wait for the same thread (the first
    after a start takes a few seconds, and the threads are those of every route). A request that gives up leaves the work to the others."""
    global _running
    kept = _kept
    if kept is not None and kept[0] == int(clock.wall() // STEP_S):
        return kept[1]
    if _running is None or _running.done() or _running.get_loop() is not asyncio.get_running_loop():
        _running = asyncio.create_task(clock.run_blocking(answer))
    return await asyncio.shield(_running)


def answer() -> tuple[bytes, str]:
    """The answer of now, worked out by the first request of each six hours while the others wait for it (blocking: run in a thread)."""
    global _kept
    now = clock.wall()
    step = int(now // STEP_S)
    with _lock:
        if _kept is None or _kept[0] != step:
            _kept = (step, serialize(now))
        return _kept[1]
