"""Build tool for the ADR 0105 tide bundles (offline, reproducible).

Produces:
  - app/data/tides-fes2022b.npz        (ring=1, |lat|<=80, 34 constituents, delta int16 mm)
  - app/data/tides-arguments.npz       (50-constituent unified FES nodal table, 2024 to 2045)
  - app/data/tides-harmonics-fr.json.gz (67 validated French REFMAR stations, 49 constituents)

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


def _dilate(mask: np.ndarray, cells: int) -> np.ndarray:
    grown = mask.copy()
    for _ in range(cells):
        padded = np.pad(grown, ((1, 1), (0, 0)), constant_values=False)
        rows = padded[:-2] | padded[1:-1] | padded[2:]
        grown = rows | np.roll(rows, 1, axis=1) | np.roll(rows, -1, axis=1)
    return grown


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
    out_path.write_bytes(gzip.compress(json.dumps(bundle, separators=(",", ":")).encode("utf-8"), compresslevel=9))
    return len(kept)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build ADR 0105 tide data bundles.")
    parser.add_argument("--fes-dir", type=Path, help="Directory holding *_fes2022.nc.xz files")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parents[1] / "app" / "data")
    args = parser.parse_args()
    if args.fes_dir:
        constituents = build_fes_coast(args.fes_dir, args.out_dir / "tides-fes2022b.npz")
        build_unified_arguments(constituents, args.out_dir / "tides-arguments.npz")
    else:
        url = "https://services.data.shom.fr/maregraphie/service/tidegauges"
        req = urllib.request.Request(url, headers={"User-Agent": "vigie-api build_refmar_harmonics"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            gauges = json.loads(resp.read().decode("utf-8"))
        print(f"Pass --fes-dir to rebuild FES2022b & arguments bundles. REFMAR lists {len(gauges)} gauges.")


if __name__ == "__main__":
    main()
