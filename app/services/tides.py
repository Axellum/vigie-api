"""The tide at a coastal or estuarine point, computed from Layer 1 (REFMAR 49-constituent FES nodal harmonics where a validated
French gauge covers the point; ADR 0105) or Layer 2 (the bundled FES2022b 1/30-degree ocean tide model with IDW interpolation),
or the official prediction of a national service where ``GET /v1/tides`` serves one (ADR 0073, ``official_answer``).

No provider is asked at run time: the harmonic constants of the model cells near a coast, the fitted REFMAR station constants,
and a unified table of astronomical arguments (50 constituents, 2024 to 2045) are bundled in ``app/data``. The height at a time is

    h(t) = sum over the constituents k of f_k(t) * (Re(H_k) * cos(theta_k(t)) - Im(H_k) * sin(theta_k(t)))

where ``H`` are the complex constants of the cell or station, ``f`` the nodal factors and ``theta = omega * (t - origin) + phase(t)``
the equilibrium argument plus the nodal angle; ``f`` and ``phase`` vary slowly and are interpolated in the table. This matches
pyTMD's prediction with the FES nodal corrections.

A point gets either its nearest validated REFMAR harmonic station (within that station's adaptive radius: 15 km on the open
coast, 3 to 4 km in a confined bay, lagoon or estuary, and never in another water: ``OTHER_WATER_SHARE``) or the IDW-interpolated FES2022b ocean cells within ``MAX_DISTANCE_KM``:
neither near, no tide (``NoTideHere``). Heights are relative to mean sea level, not to the chart datum of a port. Not for navigation.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Iterator, Literal, Optional, Sequence

import numpy as np

from app.attribution import TIDES, TIDES_CALIBRATED, credit_text
from app.models.tides import (
    MODEL_DATUM,
    OFFICIAL_DISCLAIMER,
    OFFICIAL_LIMITS,
    CoastalTideFeature,
    CoastalTideProperties,
    CoastalTides,
    CoastalTidesMetadata,
    TideCalibration,
    TideCell,
    TideCoefficient,
    TideExtreme,
    TideHeight,
    TideNow,
    TidePrediction,
    TidesQuery,
    TidesResponse,
)
from app.services.geodesy import haversine_km

if TYPE_CHECKING:
    from app.collectors.official_tides import OfficialTide
    from app.services.official_tides import Resolved
    from app.services.tide_correction import Correction

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CONSTANTS_FILE = DATA_DIR / "tides-fes2022b.npz"
ARGUMENTS_FILE = DATA_DIR / "tides-arguments.npz"
CALIBRATION_FILE = DATA_DIR / "tides-calibration.json"
HARMONICS_FILE = DATA_DIR / "tides-harmonics-fr.json.gz"

# A point further than this from every model cell kept by the build has no tide (inland, or a coast the model does not resolve).
MAX_DISTANCE_KM = 30.0
# IDW interpolation uses up to IDW_MAX_CELLS ocean cells within IDW_RADIUS_KM of the point.
IDW_RADIUS_KM = 15.0
IDW_MAX_CELLS = 6
IDW_MIN_DISTANCE_KM = 0.25
# Seconds between the Unix epoch and the Modified Julian Date 0 is not needed: MJD = Unix days + this.
UNIX_EPOCH_MJD = 40587.0
# The heights are computed every minute to find the high and low waters.
EXTREMES_STEP_MINUTES = 1
# Two neighbouring extremes closer than this in height are a ripple of the curve, not a tide: the dip between them is dropped.
MIN_EXTREME_DIFFERENCE_M = 0.02
# One high water per tide where the tide is semi-diurnal (ADR 0105, amendment of 2026-12-29). In shallow water (the mouth of the Charente,
# the bay of Seine) the top of a tide can have two bumps a few hours apart with a dip between them: one high water, not two with a low
# water in the middle. Two waters of one kind are of the same tide when less than half the period of M2 (12 h 25) is between them, and the
# dip is a ripple when it is under this share of the rise or the fall it interrupts (0.17 at most over 2025 to 2035 at Port-des-Barques).
# A ripple leaves two waters of each kind close to each other: two low waters alone, five hours apart around a high water that is twelve
# from the next, are the diurnal inequality of a neap tide (the bay of Bengal), and that high water is a real one.
SAME_TIDE_DAYS = 12.4206 / 2.0 / 24.0
OTHER_WATERS_DAYS = 1.5 * SAME_TIDE_DAYS  # 9 h 19; 7 h 31 at most between those of a ripple on the coasts of France
SAME_TIDE_SHARE = 0.25
# The usual form factor of a tide, (K1 + O1) / (M2 + S2): under this one it is semi-diurnal. Above, two high waters can be close and real.
SEMIDIURNAL_FORM = 0.25

# The estimated French coefficient (ours, unofficial; ADR 0015): the range of a semi-diurnal tide at Brest divided by this unit, times 100.
# 6.10 m is the unit that secondary sources give for Brest (the mean range of equinoctial spring tides). SHOM's data sheet on tide prediction
# (Refmar, May 2024) was read: it gives C = (H - N0) / U x 100 (H the high water above the chart datum, N0 the mid-tide level, U the unit),
# says the coefficient is worked out at Brest only and applies to the whole coast, but gives no value of U or N0. ADR 0018 measured that
# form against the one used here: it did not come closer to the observed tide of Brest, so the range form stays.
COEFFICIENT_UNIT_M = 6.10
# The tide gauge of Brest (REFMAR 3, the SHOM's position): the model cell nearest to it gives the coefficient.
BREST = (48.3829, -4.4950)


class NoTideHere(LookupError):
    """No model cell within the radius of the point: the model gives no tide there."""


@dataclass(frozen=True)
class Cell:
    """A cell of the model grid, with its constants (metres, complex, in the order of the model's constituents)."""

    lat: float
    lon: float
    distance_km: float
    constants: np.ndarray


@dataclass(frozen=True)
class Extreme:
    """A high or a low water: its time (MJD) and height (m)."""

    mjd: float
    kind: Literal["high", "low"]
    height_m: float


class TideModel:
    """The bundled model: the cells near a coast, and the table of the arguments."""

    def __init__(self, constants_file: Path = CONSTANTS_FILE, arguments_file: Path = ARGUMENTS_FILE) -> None:
        with np.load(constants_file, allow_pickle=False) as data:
            self.model = str(data["model"][0])
            self.step_deg = float(data["step_deg"][0])
            self.lat_origin = float(data["lat_origin"][0])
            self.columns = int(data["columns"][0])
            # The cells are stored as differences from the previous cell (it compresses three times better): add them up again.
            # The constants wrap around in int16 when they are differenced; summing in int16 wraps back to the exact values.
            self.keys = np.cumsum(data["cell_delta"].astype(np.int64))
            self.raw_constants = np.cumsum(data["constants_delta"], axis=-1, dtype=np.int16)
            # 1 for a cell next to the model's land, up to the width of the band kept by the build.
            self.rings = data["ring"]
            self.constituents = [str(name) for name in data["constituents"]]
        with np.load(arguments_file, allow_pickle=False) as data:
            self.all_constituents = [str(name) for name in data["constituents"]]
            self.omega = data["omega"]
            self.origin_mjd = float(data["origin_mjd"][0])
            self.table_mjd = data["mjd"]
            self.table_phase = data["phase"]
            self.table_factor = data["factor"]
            self.inference = data["inference"] if "inference" in data.files else np.zeros((0, len(self.constituents)), dtype=np.float64)
        self._constituent_index = {name: i for i, name in enumerate(self.all_constituents)}
        if self.all_constituents[: len(self.constituents)] != self.constituents:
            raise ValueError("the two tide files do not list the constituents in the same order")
        self._model_indices = np.array([self._constituent_index[name] for name in self.constituents], dtype=np.intp)

    @property
    def first_mjd(self) -> float:
        return float(self.table_mjd[0])

    @property
    def last_mjd(self) -> float:
        return float(self.table_mjd[-1])

    def cell_position(self, key: int) -> tuple[float, float]:
        """Latitude and longitude (-180 to 180) of the centre of a cell."""
        row, column = divmod(int(key), self.columns)
        lon = column * self.step_deg
        return self.lat_origin + row * self.step_deg, lon - 360.0 if lon >= 180.0 else lon

    def nearest_cell(self, lat: float, lon: float, max_km: float = MAX_DISTANCE_KM) -> Cell:
        """The model cell nearest to a point, within ``max_km``; ``NoTideHere`` when there is none."""
        row0 = round((lat - self.lat_origin) / self.step_deg)
        column0 = round((lon % 360.0) / self.step_deg) % self.columns
        rows_out = math.ceil(max_km / (111.0 * self.step_deg)) + 1
        cos_lat = max(math.cos(math.radians(min(abs(lat), 89.0))), 0.01)
        columns_out = min(math.ceil(max_km / (111.0 * self.step_deg * cos_lat)) + 1, self.columns // 2)
        rows = np.arange(row0 - rows_out, row0 + rows_out + 1)
        rows = rows[(rows >= 0) & (rows * self.step_deg + self.lat_origin <= 90.0)]
        columns = np.arange(column0 - columns_out, column0 + columns_out + 1) % self.columns
        candidates = (rows[:, None] * self.columns + columns[None, :]).ravel()
        positions = np.searchsorted(self.keys, candidates)
        inside = positions < len(self.keys)
        positions, candidates = positions[inside], candidates[inside]
        found = positions[self.keys[positions] == candidates]
        best: Optional[tuple[float, int]] = None
        for position in found:
            cell_lat, cell_lon = self.cell_position(int(self.keys[position]))
            distance = haversine_km(lat, lon, cell_lat, cell_lon)
            if distance <= max_km and (best is None or distance < best[0]):
                best = (distance, int(position))
        if best is None:
            raise NoTideHere(f"no cell of the {self.model} model within {max_km:g} km of this point")
        distance, position = best
        cell_lat, cell_lon = self.cell_position(int(self.keys[position]))
        return Cell(lat=cell_lat, lon=cell_lon, distance_km=distance, constants=self.constants_at(position))

    def constants_at(self, positions: np.ndarray | int) -> np.ndarray:
        """The complex constants (metres) of the cells at ``positions`` (one cell: shape (17,); several: (cells, 17))."""
        raw = self.raw_constants[:, :, positions].astype(np.float64) / 1000.0  # millimetres -> metres
        return np.moveaxis(raw[:, 0] + 1j * raw[:, 1], 0, -1)

    def oscillations(self, mjd: np.ndarray) -> np.ndarray:
        """``f * exp(i * theta)`` of every constituent at the times ``mjd`` (Modified Julian Dates, UTC): shape (times, 34).

        They depend on the times only, not on the place: within ``shared_oscillations()`` the ones of a set of times are worked out
        once and given again (read-only) to the next place asking the same times.
        """
        mjd = np.asarray(mjd, dtype=np.float64)
        kept = _shared_oscillations.get()
        key = (mjd.shape, mjd.tobytes()) if kept is not None else None
        if kept is not None and key in kept:
            return kept[key]
        answer = self._oscillations(mjd)
        if kept is not None:
            answer.flags.writeable = False
            kept[key] = answer
        return answer

    def _oscillations(self, mjd: np.ndarray) -> np.ndarray:
        if mjd.size and (mjd.min() < self.first_mjd or mjd.max() > self.last_mjd):
            raise ValueError("time outside the table of the tide arguments")
        index = np.clip(np.searchsorted(self.table_mjd, mjd, side="right") - 1, 0, len(self.table_mjd) - 2)
        weight = ((mjd - self.table_mjd[index]) / (self.table_mjd[index + 1] - self.table_mjd[index]))[:, None]
        phase = self.table_phase[index] * (1.0 - weight) + self.table_phase[index + 1] * weight
        factor = self.table_factor[index] * (1.0 - weight) + self.table_factor[index + 1] * weight
        return factor * np.exp(1j * (self.omega[None, :] * (mjd - self.origin_mjd)[:, None] + phase))

    def heights(self, constants: np.ndarray, mjd: np.ndarray) -> np.ndarray:
        """The heights (m, relative to the model's mean sea level) at the times ``mjd`` of a cell (constants of shape (C,):
        heights of shape (times,)) or of several (shape (cells, C): heights of shape (cells, times))."""
        osc = self.oscillations(mjd)
        if self.inference.shape[0] > 0:
            every = np.concatenate([constants, constants @ self.inference.T], axis=-1)
            return np.real(every @ osc[:, : every.shape[-1]].T)
        return np.real(constants @ osc[:, self._model_indices].T)

    def harmonic_heights(self, indices: np.ndarray, constants: np.ndarray, mjd: np.ndarray) -> np.ndarray:
        """The heights (m, relative to mean sea level) for an arbitrary subset of constituents in ``self.all_constituents``."""
        osc = self.oscillations(mjd)
        return np.real(constants @ osc[:, indices].T)

    def constituent_indices(self, names: tuple[str, ...] | list[str]) -> np.ndarray:
        return np.array([self._constituent_index[name] for name in names], dtype=np.intp)

    def nearest_cells_idw(
        self, lat: float, lon: float, max_km: float = MAX_DISTANCE_KM, k: int = IDW_MAX_CELLS
    ) -> Cell:
        """The nearest ocean cell's coordinates and distance, with IDW-interpolated complex constants over up to ``k``
        ocean cells within ``min(max_km, IDW_RADIUS_KM)`` (falling back to the single nearest cell beyond that)."""
        row0 = round((lat - self.lat_origin) / self.step_deg)
        column0 = round((lon % 360.0) / self.step_deg) % self.columns
        rows_out = math.ceil(max_km / (111.0 * self.step_deg)) + 1
        cos_lat = max(math.cos(math.radians(min(abs(lat), 89.0))), 0.01)
        columns_out = min(math.ceil(max_km / (111.0 * self.step_deg * cos_lat)) + 1, self.columns // 2)
        rows = np.arange(row0 - rows_out, row0 + rows_out + 1)
        rows = rows[(rows >= 0) & (rows * self.step_deg + self.lat_origin <= 90.0)]
        columns = np.arange(column0 - columns_out, column0 + columns_out + 1) % self.columns
        candidates = (rows[:, None] * self.columns + columns[None, :]).ravel()
        positions = np.searchsorted(self.keys, candidates)
        inside = positions < len(self.keys)
        positions, candidates = positions[inside], candidates[inside]
        found = positions[self.keys[positions] == candidates]
        matches: list[tuple[float, int, float, float]] = []
        for position in found:
            cell_lat, cell_lon = self.cell_position(int(self.keys[position]))
            distance = haversine_km(lat, lon, cell_lat, cell_lon)
            if distance <= max_km:
                matches.append((distance, int(position), cell_lat, cell_lon))
        if not matches:
            raise NoTideHere(f"no cell of the {self.model} model within {max_km:g} km of this point")
        matches.sort(key=lambda item: item[0])
        nearest_dist, nearest_pos, nearest_lat, nearest_lon = matches[0]
        close = [m for m in matches if m[0] <= min(max_km, IDW_RADIUS_KM)][:k]
        if len(close) <= 1:
            return Cell(lat=nearest_lat, lon=nearest_lon, distance_km=nearest_dist, constants=self.constants_at(nearest_pos))
        weights = np.array([1.0 / max(m[0], IDW_MIN_DISTANCE_KM) ** 2 for m in close], dtype=np.float64)
        weights /= weights.sum()
        pos_arr = np.array([m[1] for m in close], dtype=np.intp)
        consts_arr = self.constants_at(pos_arr)
        blended = weights @ consts_arr
        return Cell(lat=nearest_lat, lon=nearest_lon, distance_km=nearest_dist, constants=blended)


# The oscillations already worked out in this pass, by set of times (``shared_oscillations``); ``None`` outside one.
_shared_oscillations: ContextVar[Optional[dict[tuple[tuple[int, ...], bytes], np.ndarray]]] = ContextVar("shared_oscillations", default=None)


@contextmanager
def shared_oscillations() -> Iterator[None]:
    """Within this block, ``TideModel.oscillations`` works out the ones of a set of times once (an overview asks the same times for
    every spot: 1,026 calls on 9 sets of times for the 171 spots of the activities). They are forgotten at the end of the block."""
    token = _shared_oscillations.set({})
    try:
        yield
    finally:
        _shared_oscillations.reset(token)


def is_semidiurnal(constituents: Sequence[str], constants: np.ndarray) -> bool:
    """Whether the tide of these constants is semi-diurnal by its form factor (``SEMIDIURNAL_FORM``): two like tides a day."""
    size = {name: abs(constant) for name, constant in zip(constituents, constants, strict=True) if name in ("k1", "o1", "m2", "s2")}
    return len(size) == 4 and bool(size["k1"] + size["o1"] < SEMIDIURNAL_FORM * (size["m2"] + size["s2"]))


def find_extremes(
    mjd: np.ndarray, heights: np.ndarray, min_difference_m: float = MIN_EXTREME_DIFFERENCE_M, *, semidiurnal: bool = False
) -> list[Extreme]:
    """The high and low waters of a regularly sampled curve, alternating; a dip smaller than ``min_difference_m`` is dropped, and with
    ``semidiurnal`` (``is_semidiurnal``) so is the second water of one tide (``_one_water_per_tide``).

    Each extreme is placed on the parabola through its sample and the two around it (the curve of a tide is smooth). An extreme at
    the first or last sample is not one (the curve may go on beyond): sample the curve wider than the window.
    """
    if len(heights) < 3:
        return []
    rising = np.diff(heights) > 0
    turns = np.nonzero(rising[:-1] != rising[1:])[0] + 1
    step = float(mjd[1] - mjd[0])
    extremes = []
    for i in turns:
        before, here, after = float(heights[i - 1]), float(heights[i]), float(heights[i + 1])
        curvature = before - 2.0 * here + after
        offset = 0.0 if curvature == 0.0 else max(-0.5, min(0.5, (before - after) / (2.0 * curvature)))
        height = here - (before - after) * offset / 4.0
        extremes.append(Extreme(float(mjd[i]) + offset * step, "high" if rising[i - 1] else "low", height))
    # Merge the ripples: while two neighbours differ by less than the threshold, drop the smaller dip and the less extreme of
    # the two extremes around it, so that what stays alternates and keeps the highest high and the lowest low.
    while len(extremes) >= 2:
        gaps = np.abs(np.diff([extreme.height_m for extreme in extremes]))
        i = int(np.argmin(gaps))
        if gaps[i] >= min_difference_m:
            break
        if len(extremes) == 2:
            extremes.clear()
            break
        # Extremes i and i + 1 are close: the dip is the one that sits between two extremes of the other kind.
        dip = i if i >= 1 else 1
        left, right = dip - 1, dip + 1
        keep_left = (extremes[left].height_m >= extremes[right].height_m) == (extremes[left].kind == "high")
        drop = right if keep_left else left
        for index in sorted((dip, drop), reverse=True):
            del extremes[index]
    return _one_water_per_tide(extremes) if semidiurnal else extremes


def _one_water_per_tide(extremes: list[Extreme]) -> list[Extreme]:
    """The waters of a semi-diurnal tide with one high and one low water per tide: of two high waters of the same tide the highest stays,
    of two low waters the lowest (``SAME_TIDE_DAYS``, ``OTHER_WATERS_DAYS``, ``SAME_TIDE_SHARE``). What stays keeps its time and its
    height."""
    extremes = list(extremes)
    while True:
        ripples = []
        for i in range(1, len(extremes) - 2):
            # The rise or the fall from ``start`` to ``end`` is interrupted by the ripple from ``first`` to ``second``.
            start, first, second, end = extremes[i - 1 : i + 3]
            up = 1.0 if end.kind == "high" else -1.0
            inside = up * (second.height_m - start.height_m) >= 0.0 and up * (end.height_m - first.height_m) >= 0.0
            nearest, farthest = sorted((end.mjd - first.mjd, second.mjd - start.mjd))
            same_tide = nearest < SAME_TIDE_DAYS and farthest < OTHER_WATERS_DAYS
            dip = abs(first.height_m - second.height_m)
            if inside and same_tide and dip < SAME_TIDE_SHARE * abs(end.height_m - start.height_m):
                ripples.append((dip, i))
        if not ripples:
            return extremes
        _, i = min(ripples)
        del extremes[i : i + 2]


def mjd_from_unix(seconds: float) -> float:
    """The Modified Julian Date of a Unix time (UTC)."""
    return seconds / 86400.0 + UNIX_EPOCH_MJD


def unix_from_mjd(mjd: float) -> float:
    """The Unix time (UTC) of a Modified Julian Date."""
    return (mjd - UNIX_EPOCH_MJD) * 86400.0


def estimated_coefficients(extremes: list[Extreme]) -> list[tuple[Extreme, int]]:
    """The estimated French coefficient of each high water of Brest that has a low water on either side (ours, ADR 0015)."""
    result: list[tuple[Extreme, int]] = []
    for i in range(1, len(extremes) - 1):
        high = extremes[i]
        if high.kind != "high" or extremes[i - 1].kind != "low" or extremes[i + 1].kind != "low":
            continue
        tide_range = high.height_m - (extremes[i - 1].height_m + extremes[i + 1].height_m) / 2.0
        result.append((high, round(100.0 * tide_range / COEFFICIENT_UNIT_M)))
    return result


_model: Optional[TideModel] = None
_model_lock = threading.Lock()


def model() -> TideModel:
    """The bundled model, read once (about 9 MB of arrays in memory)."""
    global _model
    with _model_lock:
        if _model is None:
            _model = TideModel()
        return _model


# ------------------------------------------------------------------------------------------------------------ the answers

MINUTE = 1.0 / 1440.0
# The window of a curve is read one day wider on each side, so that its first and last extremes are known with their ranges.
PADDING_DAYS = 1.0
# The coast of a box: at most one point per square of the first of these sides (degrees) that keeps the count under the limit.
COAST_SPACINGS = (0.125, 0.25, 0.5, 1.0, 2.0, 4.0, 8.0)
# The tide now along a coast is read every 5 minutes over the next 26 hours (a diurnal tide has its next high water within 25 h).
COAST_STEP_MINUTES = 5
COAST_HOURS = 26
# The longitude ranges of a box are in 1e-5 degrees (``app/services/fires.py``, ``parse_bbox``).
LON_SCALE = 100_000


def _extreme(extreme: Extreme, previous: Optional[Extreme]) -> TideExtreme:
    return TideExtreme(
        time_utc=round(unix_from_mjd(extreme.mjd) / 60.0) * 60,
        kind=extreme.kind,
        height_m=round(extreme.height_m, 2),
        range_m=None if previous is None else round(abs(extreme.height_m - previous.height_m), 2),
    )


def _now(mjd: float, first_two: np.ndarray, extremes: list[Extreme]) -> tuple[float, Literal["rising", "falling"], Optional[TideExtreme], Optional[TideExtreme]]:
    """The height at ``mjd`` (``first_two``: at ``mjd`` and a little after), whether the tide rises, and the next high and low waters. It
    rises until its high water: a dip that is not a low water (``find_extremes``) does not turn it."""
    following: dict[str, Optional[TideExtreme]] = {"high": None, "low": None}
    for i, extreme in enumerate(extremes):
        if extreme.mjd > mjd and following[extreme.kind] is None:
            following[extreme.kind] = _extreme(extreme, extremes[i - 1] if i else None)
    ahead = next((extreme for extreme in extremes if extreme.mjd > mjd), None)
    rises = first_two[1] > first_two[0] if ahead is None else ahead.kind == "high"
    return float(first_two[0]), "rising" if rises else "falling", following["high"], following["low"]


def tides_at(
    lat: float,
    lon: float,
    start_unix: int,
    days: float,
    interval_minutes: int,
    now_unix: float,
    correction: Optional[Correction] = None,
    official: Optional[Resolved] = None,
) -> TidesResponse:
    """The tide at a point over ``days`` from ``start_unix``: the official prediction of ``official`` when it holds the window
    (ADR 0073), else the model, corrected when ``correction`` carries a gap. Raises ``NoTideHere`` (no model cell near, and no
    official prediction) or ``ValueError`` (a time outside the table of the arguments)."""
    from app.services import tide_correction

    correction = correction or tide_correction.NO_CORRECTION
    prediction = _model_prediction(official)
    if official is not None and official.tide is not None:
        answer = official_answer(lat, lon, start_unix, days, interval_minutes, now_unix, official.tide, correction)
        if answer is not None:
            return answer
        prediction = TidePrediction(source="model", datum=MODEL_DATUM, provider=official.source, reason="outside_window")
    tide_model = model()
    harmonic = harmonic_station_for(lat, lon)
    cell: Optional[Cell] = None
    calibration: Optional[Calibration] = None
    if harmonic is not None:
        answer_cell = TideCell(lat=harmonic.lat, lon=harmonic.lon, distance_km=round(harmonic.distance_km, 1))
        h_indices = tide_model.constituent_indices(harmonic.constituents)
        model_label = f"{tide_model.model} + REFMAR"
        calib_answer = _harmonic_calibration_answer(harmonic)
        has_local_refmar = True
        semidiurnal = is_semidiurnal(harmonic.constituents, harmonic.constants)
    else:
        cell = tide_model.nearest_cells_idw(lat, lon)
        answer_cell = TideCell(lat=cell.lat, lon=cell.lon, distance_km=round(cell.distance_km, 1))
        calibration = calibration_for(lat, lon) if not harmonic_stations() else None
        h_indices = None
        model_label = tide_model.model
        calib_answer = _calibration_answer(calibration)
        has_local_refmar = calibration is not None
        semidiurnal = is_semidiurnal(tide_model.constituents, cell.constants)
    start = mjd_from_unix(start_unix)
    end = start + days
    now = mjd_from_unix(now_unix)
    if min(start, now) - PADDING_DAYS < tide_model.first_mjd or max(end, now + 1.5) + PADDING_DAYS > tide_model.last_mjd:
        first, last = _date(tide_model.first_mjd + PADDING_DAYS), _date(tide_model.last_mjd - PADDING_DAYS - 7.0)
        raise ValueError(f"the tide can be computed from {first} to {last}")
    grid = start + np.arange(int(round(days * 1440 / interval_minutes)) + 1) * interval_minutes * MINUTE
    curve = np.arange(start - PADDING_DAYS, end + PADDING_DAYS, MINUTE)

    def height_at(moments: np.ndarray) -> np.ndarray:
        if harmonic is not None and h_indices is not None:
            return tide_model.harmonic_heights(h_indices, harmonic.constants, moments) + correction.at(moments)
        assert cell is not None
        return calibrated_heights(tide_model, cell.constants, moments, calibration) + correction.at(moments)

    extremes = find_extremes(curve, height_at(curve), semidiurnal=semidiurnal)
    around_now = now + np.arange(-12 * 60, 36 * 60 + 1) * MINUTE
    now_curve = height_at(around_now)
    first_two = height_at(np.array([now, now + MINUTE]))
    height, trend, next_high, next_low = _now(now, first_two, find_extremes(around_now, now_curve, semidiurnal=semidiurnal))
    return TidesResponse(
        generated_utc=int(now_unix),
        query=TidesQuery(lat=lat, lon=lon, start_utc=start_unix, days=days, interval_minutes=interval_minutes),
        model=model_label,
        cell=answer_cell,
        end_utc=int(round(unix_from_mjd(end))),
        heights=[
            TideHeight(time_utc=int(round(unix_from_mjd(moment))), height_m=round(float(value), 2))
            for moment, value in zip(grid, height_at(grid), strict=True)
        ],
        extremes=[_extreme(extreme, extremes[i - 1] if i else None) for i, extreme in enumerate(extremes) if start <= extreme.mjd <= end],
        now=TideNow(time_utc=int(now_unix), height_m=round(height, 2), trend=trend, next_high=next_high, next_low=next_low),
        coefficients_estimated=_coefficients(tide_model, start, end),
        calibration=calib_answer,
        correction=tide_correction.correction_report(correction),
        derived=["heights", "extremes", "now", "coefficients_estimated"] + (["calibration"] if has_local_refmar else []) + ["correction"],
        attribution=credit_text(*(TIDES_CALIBRATED if has_local_refmar else TIDES)),
        prediction=prediction,
    )


# ------------------------------------------------------------------------------------- the official predictions (ADR 0073)

OFFICIAL_NAMES = {"kartverket_tides": "Kartverket tide prediction", "coops_tides": "NOAA CO-OPS tide prediction"}


def _model_prediction(official: Optional[Resolved]) -> TidePrediction:
    """The ``prediction`` of an answer of the model: why no official prediction answers it."""
    if official is None:
        return TidePrediction(source="model", datum=MODEL_DATUM, reason="not_asked")
    return TidePrediction(source="model", datum=MODEL_DATUM, provider=official.source, reason=official.reason, detail=official.detail)


def official_heights(tide: OfficialTide, moments: np.ndarray) -> Optional[tuple[np.ndarray, bool]]:
    """The service's heights at ``moments`` (UTC epoch seconds), and whether any was interpolated (linearly, between two of its
    heights at most ``step_s`` apart); ``None`` when a moment is outside its heights or in a gap of them."""
    times = np.array([t for t, _ in tide.heights], dtype=np.int64)
    values = np.array([h for _, h in tide.heights], dtype=np.float64)
    if moments.size == 0 or moments.min() < times[0] or moments.max() > times[-1]:
        return None
    right = np.clip(np.searchsorted(times, moments), 0, len(times) - 1)
    exact = times[right] == moments
    left = np.clip(right - 1, 0, len(times) - 1)
    if np.any(~exact & (times[right] - times[left] > tide.step_s)):
        return None
    return np.interp(moments, times, values), bool(np.any(~exact))


def _official_extreme(extremes: tuple[tuple[int, str, float], ...], i: int) -> TideExtreme:
    time_utc, kind, height = extremes[i]
    previous = extremes[i - 1][2] if i else None
    return TideExtreme(
        time_utc=time_utc,
        kind=kind,  # type: ignore[arg-type]
        height_m=round(height, 3),
        range_m=None if previous is None else round(abs(height - previous), 3),
    )


def official_answer(
    lat: float, lon: float, start_unix: int, days: float, interval_minutes: int, now_unix: float, tide: OfficialTide, correction: Correction
) -> Optional[TidesResponse]:
    """The answer from a service's official prediction, or ``None`` when its heights do not hold the window and now."""
    from app.services import tide_correction

    end_unix = int(round(start_unix + days * 86400))
    grid = start_unix + np.arange(int(round(days * 1440 / interval_minutes)) + 1, dtype=np.int64) * interval_minutes * 60
    curve = official_heights(tide, grid)
    around_now = official_heights(tide, np.array([int(now_unix), int(now_unix) + 60], dtype=np.int64))
    if curve is None or around_now is None:
        return None
    heights, between = curve
    (now_height, after), _ = around_now
    following: dict[str, Optional[TideExtreme]] = {"high": None, "low": None}
    for i, (time_utc, kind, _) in enumerate(tide.extremes):
        if time_utc > now_unix and following[kind] is None:
            following[kind] = _official_extreme(tide.extremes, i)
    return TidesResponse(
        generated_utc=int(now_unix),
        query=TidesQuery(lat=lat, lon=lon, start_utc=start_unix, days=days, interval_minutes=interval_minutes),
        model=OFFICIAL_NAMES[tide.source],
        cell=TideCell(lat=tide.place_lat, lon=tide.place_lon, distance_km=round(haversine_km(lat, lon, tide.place_lat, tide.place_lon), 1)),
        prediction=TidePrediction(
            source="official",
            provider=tide.source,
            station_id=tide.station_id,
            station_name=tide.station_name,
            datum=tide.datum,
            step_minutes=tide.step_s // 60,
            interpolated=between,
            note=tide.note,
        ),
        end_utc=end_unix,
        heights=[TideHeight(time_utc=int(t), height_m=round(float(h), 3)) for t, h in zip(grid, heights, strict=True)],
        extremes=[_official_extreme(tide.extremes, i) for i, (t, _, _) in enumerate(tide.extremes) if start_unix <= t <= end_unix],
        now=TideNow(
            time_utc=int(now_unix),
            height_m=round(float(now_height), 3),
            trend="rising" if after > now_height else "falling",
            next_high=following["high"],
            next_low=following["low"],
        ),
        coefficients_estimated=[],  # the French coefficient says nothing of these coasts (COEFFICIENT_NOTE)
        calibration=TideCalibration(applied=False),
        correction=tide_correction.correction_report(correction),
        derived=(["heights"] if between else []) + ["extremes.range_m", "now", "correction"],
        limits=OFFICIAL_LIMITS[tide.source],
        disclaimer=OFFICIAL_DISCLAIMER,
        attribution=credit_text(tide.source),
    )


def _coefficients(tide_model: TideModel, start: float, end: float) -> list[TideCoefficient]:
    curve = np.arange(start - PADDING_DAYS, end + PADDING_DAYS, MINUTE)
    brest_harmonic = next((s for s in harmonic_stations() if s.station_id == "3"), None)
    if brest_harmonic is not None:
        h_series = tide_model.harmonic_heights(tide_model.constituent_indices(brest_harmonic.constituents), brest_harmonic.constants, curve)
    else:
        brest = tide_model.nearest_cell(*BREST)
        h_series = tide_model.heights(brest.constants, curve)
    return [
        TideCoefficient(brest_high_water_utc=round(unix_from_mjd(high.mjd) / 60.0) * 60, value=value)
        for high, value in estimated_coefficients(find_extremes(curve, h_series))
        if start <= high.mjd <= end
    ]


# --------------------------------------------------------------------------------------- REFMAR nodal harmonics (ADR 0105)


@dataclass(frozen=True)
class HarmonicStation:
    """A REFMAR gauge fitted with FES nodal harmonic constants (Layer 1 of ADR 0105)."""

    station_id: str
    name: str
    lat: float
    lon: float
    radius_km: float
    confinement: str
    fit_period: tuple[str, ...]
    test_period: tuple[str, ...]
    source: str
    constituents: tuple[str, ...]
    constants: np.ndarray
    distance_km: float = 0.0


@lru_cache(maxsize=1)
def harmonic_stations(path: Path = HARMONICS_FILE) -> tuple[HarmonicStation, ...]:
    """The validated French REFMAR harmonic stations bundled in ``app/data/tides-harmonics-fr.json.gz``."""
    if not path.exists():
        return ()
    data = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    source = str(data["source"])
    default_fit = tuple(data["fit_period"])
    test_period = tuple(data["test_period"])
    stations: list[HarmonicStation] = []
    for sid, item in data["stations"].items():
        names = tuple(item["constituents"].keys())
        consts = np.array([complex(item["constituents"][name][0], item["constituents"][name][1]) for name in names], dtype=np.complex128)
        stations.append(
            HarmonicStation(
                station_id=str(sid),
                name=str(item["name"]),
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                radius_km=float(item["radius_km"]),
                confinement=str(item.get("confinement", "open_coast")),
                fit_period=tuple(item.get("fit_period", default_fit)),
                test_period=test_period,
                source=source,
                constituents=names,
                constants=consts,
            )
        )
    return tuple(stations)


# A gauge tells the tide of its own water. Where FES2022b's tide at a place is further than this from FES2022b's tide at the gauge (a share
# of the latter), the gauge is across a cape, an island or in an inlet, and the model is closer than the gauge (measured between gauges,
# ADR 0105, amendment of 2026-12-27).
OTHER_WATER_SHARE = 0.15


@lru_cache(maxsize=128)
def _model_constants_near(lat: float, lon: float) -> Optional[np.ndarray]:
    """The constants of FES2022b at a gauge; ``None`` where the model has no cell near."""
    try:
        return model().nearest_cells_idw(lat, lon).constants
    except NoTideHere:
        return None


def _in_the_water_of(station: HarmonicStation, here: Optional[np.ndarray]) -> bool:
    """Whether the model's tide at a place (its constants ``here``) is the one it has at the gauge, to ``OTHER_WATER_SHARE``. A place or a
    gauge the model does not know stays with the distance alone."""
    there = _model_constants_near(station.lat, station.lon)
    if here is None or there is None:
        return True
    return float(np.linalg.norm(here - there)) <= OTHER_WATER_SHARE * float(np.linalg.norm(there))


def harmonic_station_for(lat: float, lon: float, path: Path = HARMONICS_FILE) -> Optional[HarmonicStation]:
    """The nearest validated REFMAR harmonic station whose adaptive radius covers ``(lat, lon)`` and whose water is the one there."""
    near = sorted(
        ((haversine_km(lat, lon, item.lat, item.lon), item) for item in harmonic_stations(path)), key=lambda pair: pair[0]
    )
    near = [(distance, item) for distance, item in near if distance <= item.radius_km]
    if not near:
        return None
    try:
        here: Optional[np.ndarray] = model().nearest_cells_idw(lat, lon).constants
    except NoTideHere:
        here = None
    for distance, item in near:
        if _in_the_water_of(item, here):
            return HarmonicStation(**{**item.__dict__, "distance_km": distance})
    return None


def heights_at_point(
    tide_model: TideModel, lat: float, lon: float, mjd: np.ndarray
) -> tuple[np.ndarray, TideCell, Optional[HarmonicStation]]:
    """Evaluate the Layer 1 (REFMAR harmonic station) or Layer 2 (FES2022b IDW) tide at ``(lat, lon)`` over ``mjd``."""
    harmonic = harmonic_station_for(lat, lon)
    if harmonic is not None:
        h = tide_model.harmonic_heights(tide_model.constituent_indices(harmonic.constituents), harmonic.constants, mjd)
        return h, TideCell(lat=harmonic.lat, lon=harmonic.lon, distance_km=round(harmonic.distance_km, 1)), harmonic
    cell = tide_model.nearest_cells_idw(lat, lon)
    h = tide_model.heights(cell.constants, mjd)
    return h, TideCell(lat=cell.lat, lon=cell.lon, distance_km=round(cell.distance_km, 1)), None


@lru_cache(maxsize=4096)
def semidiurnal_at(lat: float, lon: float) -> bool:
    """Whether the tide ``heights_at_point`` gives at ``(lat, lon)`` is semi-diurnal. Raises ``NoTideHere`` as it does."""
    harmonic = harmonic_station_for(lat, lon)
    if harmonic is not None:
        return is_semidiurnal(harmonic.constituents, harmonic.constants)
    return is_semidiurnal(model().constituents, model().nearest_cells_idw(lat, lon).constants)


# The gauges of REFMAR are named in capitals with the network that runs them ("CIBOURE_VIGICRUES", "LE_HAVRE_HAROPA_RO"); the network
# is dropped and the name is written as a name. These small words stay in lower case inside it.
_GAUGE_NETWORKS = re.compile(r"_(VIGICRUES|HAROPA_RO|HAROPA_LH|HAROPA|GPMNSN)$")
_SMALL_WORDS = {"de", "du", "des", "la", "le", "les", "en", "sur", "d", "l"}


def readable_station_name(name: str) -> str:
    """``CIBOURE_VIGICRUES`` -> ``Ciboure``; ``SAINT-GILLES-CROIX-DE-VIE`` -> ``Saint-Gilles-Croix-de-Vie``."""
    words = re.split(r"([_ -])", _GAUGE_NETWORKS.sub("", name).strip())
    out: list[str] = []
    first = True
    for word in words:
        if word in ("_", " "):
            out.append(" ")
        elif word == "-":
            out.append("-")
        elif word:
            out.append(word.lower() if word.lower() in _SMALL_WORDS and not first else word.capitalize())
            first = False
    return re.sub(r"\b([dl]) (?=[A-Z])", r"\1'", "".join(out))  # "Les Sables d Olonne" -> "Les Sables d'Olonne"


def _harmonic_calibration_answer(station: HarmonicStation) -> TideCalibration:
    return TideCalibration(
        applied=True,
        station_id=station.station_id,
        station_name=readable_station_name(station.name),
        station_distance_km=round(station.distance_km, 1),
        fit_period=list(station.fit_period),
        test_period=list(station.test_period),
        source=station.source,
        method=f"harmonic_nodal_{len(station.constituents)}",
    )


# ------------------------------------------------------------------------------------------------- the calibration (ADR 0019)

# A point is corrected by a calibrated station within this distance (ours: the correction was measured at the station only).
CALIBRATION_RADIUS_KM = 15.0


@dataclass(frozen=True)
class Calibration:
    """The correction measured at a REFMAR station: ``amplitude * model(t - delay_minutes)``, kept only if it reduced the error on held-out data."""

    station_id: str
    name: str
    lat: float
    lon: float
    amplitude: float
    delay_minutes: float
    fit_period: tuple[str, ...]
    test_period: tuple[str, ...]
    source: str
    method: str
    distance_km: float = 0.0


@lru_cache(maxsize=1)
def calibrations(path: Path = CALIBRATION_FILE) -> tuple[Calibration, ...]:
    """The calibrations to apply: the stations of the file whose ``applied`` is true. No file, none."""
    if not path.exists():
        return ()
    data = json.loads(path.read_text(encoding="utf-8"))
    return tuple(
        Calibration(
            station["station_id"], station["name"], station["lat"], station["lon"], station["amplitude"], station["delay_minutes"],
            tuple(data["fit_period"]), tuple(data["test_period"]), data["source"], data["method"],
        )
        for station in data["stations"]
        if station.get("applied")
    )  # fmt: skip


def calibration_for(lat: float, lon: float, path: Path = CALIBRATION_FILE) -> Optional[Calibration]:
    """The applied calibration of the station nearest to the point, if that station is within ``CALIBRATION_RADIUS_KM``."""
    best: Optional[Calibration] = None
    for item in calibrations(path):
        distance = haversine_km(lat, lon, item.lat, item.lon)
        if distance <= CALIBRATION_RADIUS_KM and (best is None or distance < best.distance_km):
            best = Calibration(**{**item.__dict__, "distance_km": distance})
    return best


def calibrated_heights(tide_model: TideModel, constants: np.ndarray, mjd: np.ndarray, calibration: Optional[Calibration]) -> np.ndarray:
    """``TideModel.heights``, or the heights of the calibrated curve: ``amplitude * model(t - delay)``."""
    if calibration is None:
        return tide_model.heights(constants, mjd)
    return calibration.amplitude * tide_model.heights(constants, np.asarray(mjd, dtype=np.float64) - calibration.delay_minutes * MINUTE)


def _calibration_answer(calibration: Optional[Calibration]) -> TideCalibration:
    if calibration is None:
        return TideCalibration(applied=False)
    return TideCalibration(
        applied=True, station_id=calibration.station_id, station_name=calibration.name, station_distance_km=round(calibration.distance_km, 1),
        amplitude=calibration.amplitude, delay_minutes=calibration.delay_minutes, fit_period=list(calibration.fit_period),
        test_period=list(calibration.test_period), source=calibration.source, method=calibration.method,
    )  # fmt: skip


def _date(mjd: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(unix_from_mjd(mjd)))


def coastal_tides(
    south: float, north: float, lon_ranges: tuple[tuple[int, int], ...], asked: tuple[float, float, float, float], now_unix: float, limit: int
) -> CoastalTides:
    """The tide now at the model cells next to the coast inside a box, from the constants of the REFMAR gauge that covers the cell where
    there is one, as ``tides_at`` (``lon_ranges`` in 1e-5 degrees, as ``parse_bbox`` gives
    them), at most ``limit`` of them, thinned on a grid. The answer is the same for five minutes."""
    bucket = int(now_unix // (COAST_STEP_MINUTES * 60)) * COAST_STEP_MINUTES * 60
    return _coastal_tides(south, north, lon_ranges, asked, bucket, limit)


@lru_cache(maxsize=64)
def _coastal_tides(
    south: float, north: float, lon_ranges: tuple[tuple[int, int], ...], asked: tuple[float, float, float, float], now_unix: int, limit: int
) -> CoastalTides:
    tide_model = model()
    positions = np.flatnonzero(tide_model.rings == 1)
    rows, columns = np.divmod(tide_model.keys[positions], tide_model.columns)
    lats = tide_model.lat_origin + rows * tide_model.step_deg
    lons = columns * tide_model.step_deg
    lons = np.where(lons >= 180.0, lons - 360.0, lons)
    lon_e5 = np.round(lons * LON_SCALE).astype(np.int64)
    in_lon = np.zeros(len(lons), dtype=bool)
    for low, high in lon_ranges:
        in_lon |= (lon_e5 >= low) & (lon_e5 <= high)
    inside = (lats >= south) & (lats <= north) & in_lon
    positions, lats, lons = positions[inside], lats[inside], lons[inside]
    spacing, chosen = COAST_SPACINGS[0], np.arange(len(positions))
    for spacing in COAST_SPACINGS:
        blocks = np.floor(lats / spacing).astype(np.int64) * 100_000 + np.floor((lons + 180.0) / spacing).astype(np.int64)
        _, chosen = np.unique(blocks, return_index=True)
        if len(chosen) <= limit:
            break
    chosen = np.sort(chosen)[:limit]
    now = mjd_from_unix(now_unix)
    # From 13 hours before now, so that the next high and low waters have the extreme before them (their range).
    back = 13 * 60 // COAST_STEP_MINUTES
    times = now + np.arange(-back * COAST_STEP_MINUTES, COAST_HOURS * 60 + 1, COAST_STEP_MINUTES) * MINUTE
    constants = tide_model.constants_at(positions[chosen])
    curves = tide_model.heights(constants, times) if len(chosen) else np.zeros((0, len(times)))
    semidiurnal = [is_semidiurnal(tide_model.constituents, row) for row in constants]
    # A point a gauge covers has the tide of that gauge, as ``tides_at`` gives it there.
    of_gauge: dict[str, np.ndarray] = {}
    with shared_oscillations():
        for i, index in enumerate(chosen):
            gauge = harmonic_station_for(float(lats[index]), float(lons[index]))
            if gauge is None:
                continue
            if gauge.station_id not in of_gauge:
                indices = tide_model.constituent_indices(gauge.constituents)
                of_gauge[gauge.station_id] = tide_model.harmonic_heights(indices, gauge.constants, times)
            curves[i] = of_gauge[gauge.station_id]
            semidiurnal[i] = is_semidiurnal(gauge.constituents, gauge.constants)
    features = []
    for index, curve, twice_a_day in zip(chosen, curves, semidiurnal, strict=True):
        height, trend, next_high, next_low = _now(now, curve[back : back + 2], find_extremes(times, curve, semidiurnal=twice_a_day))
        lat, lon = float(lats[index]), float(lons[index])
        properties = CoastalTideProperties(lat=lat, lon=lon, height_m=round(height, 2), trend=trend, next_high=next_high, next_low=next_low)
        features.append(CoastalTideFeature(geometry={"type": "Point", "coordinates": [lon, lat]}, properties=properties))
    metadata = CoastalTidesMetadata(
        generated_utc=now_unix, model=f"{tide_model.model} + REFMAR" if of_gauge else tide_model.model,
        bbox=list(asked), spacing_deg=spacing, count=len(features),
        attribution=credit_text(*(TIDES_CALIBRATED if of_gauge else TIDES)),
    )  # fmt: skip
    return CoastalTides(features=features, metadata=metadata)
