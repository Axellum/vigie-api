"""Build tool for the ADR 0105 tide bundles (offline, reproducible).

Produces:
  - app/data/tides-fes2022b.npz        (ring=1, |lat|<=80, 34 constituents, delta int16 mm)
  - app/data/tides-arguments.npz       (50-constituent unified FES nodal table, 2024 to 2045)
  - app/data/tides-harmonics-fr.json.gz (64 validated French REFMAR stations, 49 constituents)

Requires pyTMD==3.0.9 and netCDF4 in an offline build environment (neither is imported at run time).
Input data:
  - FES2022b ocean_tide_20241025 from AVISO+ (doi:10.24400/527896/A01-2024.004)
  - REFMAR observations from SHOM (https://services.data.shom.fr/maregraphie/, Licence Ouverte 2.0)
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import lzma
import math
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np

COLUMNS_FES = 10800
STEP_FES = 1.0 / 30.0
MAX_ABS_LAT = 80.0
TABLE_START = dt.date(2024, 1, 1)
TABLE_END = dt.date(2045, 1, 1)
TABLE_STEP_DAYS = 10

BASE_31 = [
    "mm", "mf", "msf", "sa", "ssa",
    "q1", "o1", "p1", "k1", "j1",
    "2n2", "mu2", "n2", "nu2", "m2", "l2", "t2", "s2", "k2",
    "m3", "mk3", "mo3",
    "mn4", "m4", "ms4", "s4", "n4",
    "2mn6", "m6", "2ms6", "m8",
]
EXTENDED_49 = BASE_31 + [
    "2ms2", "mks2", "msn2", "2sm2",
    "mk4", "sk4", "3mn4",
    "2mk6", "msk6",
    "s1", "eps2", "lambda2",
    "rho1", "sigma1", "2q1", "oo1",
    "mtm", "msqm",
]

# --- ADR 0105, "Corrections of 21/12": what a bundled gauge or cell must not be ---------------------------------------------------
# A gauge of an estuary or a river (a confined gauge fitted on its raw series only) tells the tide of its own water: it applies within
# the width of a river mouth, not over the open coast around it (Le Pouldu, the Laita, 4 km: 19 places of open coast took its tide).
ESTUARY_GAUGE_RADIUS_KM = 1.0
# An open-coast gauge must give the range of the sea next to it: a tide gauge that dries out records a truncated tide (Cancale: the
# low water stays on the sill of the gauge) and its fit gives a range 30 % too small.
OPEN_COAST_RANGE_TOLERANCE = 0.20
# The record of a gauge that dries out has a flat floor: at least this share of its daily low waters lie within this band of its lowest.
FLAT_FLOOR_SHARE = 0.15
FLAT_FLOOR_BAND_M = 0.05
# The same floor shows in a fit: the low waters of a month (springs and neaps) vary much less than its high waters. A natural tide
# varies about as much below as above (0.5 to 1.0 in the bundle); a gauge held on a floor gives less than this (Cancale 0.10, Le Pouldu 0.31).
LOW_WATER_SPREAD_MIN = 0.35
# The range of a bundled gauge is measured over this many days (a lunar month: springs and neaps).
RANGE_DAYS = 29.5
# FES2022b is not trusted in a closed basin of the Atlantic coast of Europe where it amplifies the tide of the open sea beside it by more
# than this factor (Golfe du Morbihan: M2 3.0 m inside for 1.55 m outside; La Rance: 5.8 m for 3.5 m). The grid does not resolve the
# narrow mouth of these basins and the amplitude grows unchecked inside. The region is the one where REFMAR lets us check it.
BASIN_AMPLIFICATION_MAX = 1.5
# The amplification starts at the mouth of the basin and grows inward: from a cell beyond the factor, the cells within this many cells
# (about 3 km) that exceed this lower factor are dropped with it, so that the ramp is cut and not only its top.
BASIN_AMPLIFICATION_RAMP = 1.25
BASIN_RAMP_CELLS = 3
BASIN_MIN_M2_M = 1.5
BASIN_BOX = (41.0, 51.0, -6.0, 3.0)  # south, north, west, east (degrees)
# "Open water": a cell with at least this share of water in the 11 x 11 cells (about 12 km) around it; its reference is the mean M2 of the
# open-water cells in the 41 x 41 cells (about 45 km) around the coastal cell.
OPEN_WATER_SHARE = 0.45
OPEN_WATER_NEAR_CELLS = 5
OPEN_WATER_REFERENCE_CELLS = 20


def _dilate(mask: np.ndarray, cells: int) -> np.ndarray:
    grown = mask.copy()
    for _ in range(cells):
        padded = np.pad(grown, ((1, 1), (0, 0)), constant_values=False)
        rows = padded[:-2] | padded[1:-1] | padded[2:]
        grown = rows | np.roll(rows, 1, axis=1) | np.roll(rows, -1, axis=1)
    return grown


def _box_sum(grid: np.ndarray, radius: int) -> np.ndarray:
    """Sum of ``grid`` in the (2 radius + 1)-cell square around every cell: wraps in longitude, zero beyond the poles."""
    padded = np.pad(grid.astype(np.float64), ((radius, radius), (0, 0)))
    padded = np.concatenate([padded[:, -radius:], padded, padded[:, :radius]], axis=1)
    summed = np.pad(padded.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    n = 2 * radius + 1
    return summed[n:, n:] - summed[:-n, n:] - summed[n:, :-n] + summed[:-n, :-n]


def closed_basin_cells(amplitude_m: np.ndarray, valid: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """The cells (boolean, same shape as the grid) of a closed basin where FES2022b amplifies the M2 of the open sea beside it.

    A cell is one when it lies in ``BASIN_BOX``, its M2 is at least ``BASIN_MIN_M2_M`` and exceeds ``BASIN_AMPLIFICATION_MAX`` times the
    mean M2 of the open-water cells around it, together with the cells of its ramp (``BASIN_AMPLIFICATION_RAMP``). Measured on the whole
    grid: Golfe du Morbihan and La Rance; the Cotentin, the Mont-Saint-Michel bay, Arcachon, the Seine and the Gironde stay (their
    amplification is real, or below the factor with no cell beyond it next to it).
    """
    water = valid.astype(np.float64)
    near = _box_sum(water, OPEN_WATER_NEAR_CELLS) / (2 * OPEN_WATER_NEAR_CELLS + 1) ** 2
    open_water = valid & (near >= OPEN_WATER_SHARE)
    total = _box_sum(np.where(open_water, amplitude_m, 0.0), OPEN_WATER_REFERENCE_CELLS)
    count = _box_sum(open_water, OPEN_WATER_REFERENCE_CELLS)
    reference = np.where(count > 20, total / np.maximum(count, 1.0), np.nan)
    columns = np.arange(amplitude_m.shape[1])
    lon = columns * STEP_FES
    lon = np.where(lon >= 180.0, lon - 360.0, lon)
    south, north, west, east = BASIN_BOX
    in_box = ((lat >= south) & (lat <= north))[:, None] & ((lon >= west) & (lon <= east))[None, :]
    candidate = valid & in_box & (amplitude_m >= BASIN_MIN_M2_M)
    with np.errstate(invalid="ignore"):
        basin = candidate & (amplitude_m > BASIN_AMPLIFICATION_MAX * reference)
        ramp = candidate & (amplitude_m > BASIN_AMPLIFICATION_RAMP * reference)
    for _ in range(BASIN_RAMP_CELLS):
        basin |= ramp & _dilate(basin, 1)
    return basin


def build_unified_arguments(fes_constituents: list[str], out_path: Path) -> None:
    import pyTMD.constituents

    unified = list(fes_constituents) + [c for c in EXTENDED_49 if c not in fes_constituents]
    start_mjd = dt.datetime(TABLE_START.year, TABLE_START.month, TABLE_START.day, tzinfo=dt.UTC).timestamp() / 86400.0 + 40587.0
    end_mjd = dt.datetime(TABLE_END.year, TABLE_END.month, TABLE_END.day, tzinfo=dt.UTC).timestamp() / 86400.0 + 40587.0
    table_mjd = np.arange(start_mjd, end_mjd + TABLE_STEP_DAYS, TABLE_STEP_DAYS, dtype=np.float64)
    omega_day = np.asarray(pyTMD.constituents.frequency(unified), dtype=np.float64) * 86400.0
    pu, pf, G = pyTMD.constituents.arguments(table_mjd, unified, corrections="FES")
    slow = (np.radians(G) + pu) - (table_mjd - start_mjd)[:, None] * omega_day[None, :]
    phase_residual = np.unwrap((slow + math.pi) % (2.0 * math.pi) - math.pi, axis=0)
    np.savez_compressed(
        out_path,
        constituents=np.array(unified),
        origin_mjd=np.array([start_mjd], dtype=np.float64),
        omega=omega_day,
        mjd=table_mjd,
        phase=phase_residual.astype(np.float32),
        factor=np.asarray(pf, dtype=np.float32),
        inference=np.zeros((0, len(fes_constituents)), dtype=np.float64),
    )


def build_fes_coast(fes_dir: Path, out_path: Path) -> list[str]:
    import netCDF4

    xz_files = sorted(fes_dir.glob("*_fes2022.nc.xz"))
    constituents = [p.name.replace("_fes2022.nc.xz", "") for p in xz_files]

    def _read_nc(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        with tempfile.NamedTemporaryFile(suffix=".nc", delete=False) as tmp:
            tp = Path(tmp.name)
            with lzma.open(path, "rb") as fh:
                while chunk := fh.read(8 * 1024 * 1024):
                    tmp.write(chunk)
        try:
            with netCDF4.Dataset(tp) as ds:
                ds.set_auto_mask(False)
                return (
                    np.asarray(ds["lat"][:], dtype=np.float64),
                    np.asarray(ds["amplitude"][:, :COLUMNS_FES], dtype=np.float32),
                    np.asarray(ds["phase"][:, :COLUMNS_FES], dtype=np.float32),
                    np.array([]),
                )
        finally:
            tp.unlink()

    lat, amp_m2, ph_m2, _ = _read_nc(fes_dir / "m2_fes2022.nc.xz")
    valid = np.isfinite(amp_m2) & np.isfinite(ph_m2) & (np.abs(amp_m2) < 1e6) & (np.abs(ph_m2) < 1e6) & ((amp_m2 != 0) | (ph_m2 != 0))
    ring1 = valid & _dilate(~valid, 1) & (np.abs(lat) <= MAX_ABS_LAT)[:, None]
    ring1 &= ~closed_basin_cells(np.where(valid, amp_m2, 0.0) / 100.0, valid, lat)  # amplitudes are in cm in the files
    rows, cols = np.nonzero(ring1)
    keys = rows.astype(np.int64) * COLUMNS_FES + cols.astype(np.int64)
    coast_mm = np.zeros((len(constituents), 2, len(keys)), dtype=np.int16)

    for i, path in enumerate(xz_files):
        _, a_grid, p_grid, _ = _read_nc(path)
        a = a_grid[rows, cols]
        p = p_grid[rows, cols]
        ok = np.isfinite(a) & np.isfinite(p) & (np.abs(a) < 1e6) & (np.abs(p) < 1e6)
        rad = np.radians(np.where(ok, p, 0.0))
        a = np.where(ok, a, 0.0)
        coast_mm[i, 0] = np.clip(np.rint(a * 10.0 * np.cos(rad)), -32767, 32767).astype(np.int16)
        coast_mm[i, 1] = np.clip(np.rint(-a * 10.0 * np.sin(rad)), -32767, 32767).astype(np.int16)

    np.savez_compressed(
        out_path,
        model=np.array(["FES2022b"]),
        step_deg=np.array([STEP_FES], dtype=np.float64),
        lat_origin=np.array([-90.0], dtype=np.float64),
        columns=np.array([COLUMNS_FES], dtype=np.int32),
        constituents=np.array(constituents),
        cell_delta=np.diff(keys, prepend=0),
        ring=np.ones(len(keys), dtype=np.uint8),
        constants_delta=np.diff(coast_mm, axis=-1, prepend=0).astype(np.int16),
    )
    return constituents


def filter_harmonics_bundle(src_json_gz: Path, summary_json: Path, out_path: Path) -> int:
    """Apply the ADR 0105 strict anti-regression gate to a fitted REFMAR harmonics bundle."""
    bundle = json.loads(gzip.decompress(src_json_gz.read_bytes()).decode("utf-8"))
    summary = json.loads(summary_json.read_text(encoding="utf-8"))
    by_id = {str(r["station_id"]): r for r in summary["stations"]}
    kept: dict[str, Any] = {}
    for sid, st in bundle["stations"].items():
        r = by_id.get(str(sid))
        if not r:
            continue
        eot_t = r.get("eot20_t_min")
        h_t = r.get("harm_t_min")
        if (
            r.get("fit_coverage", 0) >= 0.50
            and r.get("fit_span_days", 0) >= 300.0
            and r.get("test_coverage", 0) >= 0.70
            and h_t is not None
            and h_t <= 25.0
            and (eot_t is None or h_t <= eot_t)
        ):
            kept[sid] = st
    bundle["stations"] = kept
    review_harmonics_bundle(bundle, _tide_model())
    out_path.write_bytes(gzip.compress(json.dumps(bundle, separators=(",", ":")).encode("utf-8"), compresslevel=9))
    return len(kept)


def _tide_model() -> Any:
    """The bundled tide model of the repository (the review compares a gauge with it)."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.services import tides

    return tides.model()


def low_water_spread(model: Any, constituents: tuple[str, ...], constants: np.ndarray) -> float:
    """The spread (5th to 95th percentile) of the low waters of a lunar month over that of its high waters, from the fitted constants."""
    from app.services import tides

    mjd = 61_310.0 + np.arange(0.0, RANGE_DAYS * 2, 10.0 / 1440.0)
    extremes = tides.find_extremes(mjd, model.harmonic_heights(model.constituent_indices(constituents), constants, mjd))
    spread = {
        kind: np.percentile([e.height_m for e in extremes if e.kind == kind], 95) - np.percentile([e.height_m for e in extremes if e.kind == kind], 5)
        for kind in ("low", "high")
    }
    return float(spread["low"] / spread["high"]) if spread["high"] > 0 else 1.0


def has_flat_floor(daily_lows_m: np.ndarray) -> bool:
    """True when a record of daily low waters has a flat floor: a gauge that dries out (or whose sensor sits on a sill) stops at the
    same level at every spring tide, so a large share of its low waters lie within ``FLAT_FLOOR_BAND_M`` of the lowest."""
    lows = np.asarray(daily_lows_m, dtype=np.float64)
    lows = lows[np.isfinite(lows)]
    return bool(lows.size >= 20 and np.ptp(lows) > 4 * FLAT_FLOOR_BAND_M and np.mean(lows <= lows.min() + FLAT_FLOOR_BAND_M) >= FLAT_FLOOR_SHARE)


def _range_of(heights: np.ndarray) -> float:
    return float(heights.max() - heights.min())


def review_station(
    station: dict[str, Any], model: Any, daily_lows_m: np.ndarray | None = None
) -> tuple[bool, float, str]:
    """Whether a fitted gauge may be bundled, and with which radius: ``(keep, radius_km, reason)``.

    1. A gauge whose record has a flat floor (``daily_lows_m``, when the record is at hand) is dropped: it dries out. So is one whose
       fit shows the floor (``LOW_WATER_SPREAD_MIN``): the bundle keeps the constants only, and the floor is in them.
    2. A confined gauge fitted on its raw series only (a river or an estuary: ``source`` is ``s1``) applies within
       ``ESTUARY_GAUGE_RADIUS_KM``, never farther: its tide is that of its water, not of the open coast around.
    3. A gauge that still applies beyond that (an open coast, a lagoon fitted on a validated series) must give the range of the sea model
       next to it (within ``OPEN_COAST_RANGE_TOLERANCE``) over a lunar month: a truncated or enclosed tide gives a range far off. Without
       a model cell within the gauge's radius there is nothing to compare.
    """
    radius = float(station["radius_km"])
    if daily_lows_m is not None and has_flat_floor(daily_lows_m):
        return False, radius, "the gauge dries out: its low waters have a flat floor"
    constituents = tuple(station["constituents"])
    constants = np.array([complex(*station["constituents"][name]) for name in constituents], dtype=np.complex128)
    spread = low_water_spread(model, constituents, constants)
    if spread < LOW_WATER_SPREAD_MIN:
        return False, radius, f"its low waters are held on a floor (their spread is {spread:.2f} of the high waters')"
    narrowed = station.get("confinement", "open_coast") != "open_coast" and station.get("source") == "s1"
    if narrowed:
        radius = min(radius, ESTUARY_GAUGE_RADIUS_KM)
    if radius > ESTUARY_GAUGE_RADIUS_KM:
        # Every gauge that applies beyond a river mouth, open coast or lagoon, must give the range of the sea around it: the gauge of
        # Mimizan sits in the Courant (the outflow of the lake), its range is 0.75 of the sea's and 11 places of the open coast took it.
        mjd = 61_310.0 + np.arange(0.0, RANGE_DAYS, 10.0 / 1440.0)
        own = _range_of(model.harmonic_heights(model.constituent_indices(constituents), constants, mjd))
        try:
            cell = model.nearest_cells_idw(float(station["lat"]), float(station["lon"]), max_km=radius)
        except LookupError:
            return True, radius, "no model cell to compare with"
        sea = _range_of(model.heights(cell.constants, mjd))
        if abs(own / sea - 1.0) > OPEN_COAST_RANGE_TOLERANCE:
            return False, radius, f"its range is {own / sea:.2f} times the range of the sea model beside it"
        return True, radius, "its range agrees with the sea model"
    if narrowed:
        return True, radius, "an estuary or river gauge applies within a river mouth"
    return True, radius, "kept"


def review_harmonics_bundle(bundle: dict[str, Any], model: Any) -> dict[str, str]:
    """Apply ``review_station`` to a bundle in place; returns the reason for each gauge dropped or narrowed (by station id)."""
    changes: dict[str, str] = {}
    for sid in list(bundle["stations"]):
        station = bundle["stations"][sid]
        keep, radius, reason = review_station(station, model)
        if not keep:
            del bundle["stations"][sid]
            changes[sid] = f"{station['name']}: dropped, {reason}"
        elif radius != float(station["radius_km"]):
            station["radius_km"] = radius
            changes[sid] = f"{station['name']}: radius {radius:g} km, {reason}"
    return changes


def main() -> None:
    parser = argparse.ArgumentParser(description="Build ADR 0105 tide data bundles.")
    parser.add_argument("--fes-dir", type=Path, help="Directory holding *_fes2022.nc.xz files")
    parser.add_argument("--review-harmonics", action="store_true", help="Apply the review of ADR 0105 (21/12) to the bundled REFMAR stations, in place")
    parser.add_argument("--fes-only", action="store_true", help="With --fes-dir: rebuild the FES2022b bundle only (no pyTMD needed)")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[1] / "app" / "data")
    args = parser.parse_args()
    if args.review_harmonics:
        path = args.out_dir / "tides-harmonics-fr.json.gz"
        bundle = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
        for reason in review_harmonics_bundle(bundle, _tide_model()).values():
            print(reason)
        path.write_bytes(gzip.compress(json.dumps(bundle, separators=(",", ":")).encode("utf-8"), compresslevel=9))
        print(f"{len(bundle['stations'])} stations bundled")
    elif args.fes_dir:
        constituents = build_fes_coast(args.fes_dir, args.out_dir / "tides-fes2022b.npz")
        if not args.fes_only:
            build_unified_arguments(constituents, args.out_dir / "tides-arguments.npz")
    else:
        url = "https://services.data.shom.fr/maregraphie/service/tidegauges"
        req = urllib.request.Request(url, headers={"User-Agent": "vigie-api build_refmar_harmonics"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            gauges = json.loads(resp.read().decode("utf-8"))
        print(f"Pass --fes-dir to rebuild FES2022b & arguments bundles. REFMAR lists {len(gauges)} gauges.")


if __name__ == "__main__":
    main()
