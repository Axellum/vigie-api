"""Build ``app/data/tides-fes2022b-ocean.npz`` from the AVISO+ FES2022b NetCDF archive (ADR 0104 + ADR 0105).

Produces the coarse 0.25 degree open-ocean harmonic grid (80 S to 80 N, 641 x 1440, 8 dominant constituents
``m2, s2, n2, k2, k1, o1, p1, q1``, quantized to 5 mm, delta-encoded along longitude) used by
``GET /v1/tides/field`` and ``GET /v1/tides/field/grid``.

Uses a **1-cell** coastal ring (``mask == 2``) rather than 2 cells so the coastal cells hug the actual shoreline
instead of filling narrow seas such as the English Channel. Cells with ``M2 >= 10 m`` (narrow estuary singularities
such as the Colorado Delta) are masked out cleanly.

Usage:
    python tools/build_fes2022b_ocean.py --fes-dir H:\\AuxFilsDesIdees\\_tests\\fes2022b\\ocean_tide_20241025
"""

from __future__ import annotations

import argparse
import lzma
import os
import tempfile
from pathlib import Path

import numpy as np

CONSTITUENTS = ("m2", "s2", "n2", "k2", "k1", "o1", "p1", "q1")
STEP_DEG = 0.25
LAT_MIN = -80.0
LAT_MAX = 80.0
UNIT_M = 0.005
MAX_M2_M = 10.0
MODEL_NAME = "FES2022b"
OUT_PATH = Path(__file__).resolve().parents[1] / "app" / "data" / "tides-fes2022b-ocean.npz"


def _dilate_1(mask: np.ndarray) -> np.ndarray:
    """1-cell 8-neighbour binary dilation (wraps along longitude, clamps at poles)."""
    out = mask.copy()
    rows, cols = mask.shape
    for dr in (-1, 0, 1):
        r_src_0 = max(0, -dr)
        r_src_1 = rows - max(0, dr)
        r_dst_0 = max(0, dr)
        r_dst_1 = rows - max(0, -dr)
        shifted_r = mask[r_src_0:r_src_1, :]
        for dc in (-1, 0, 1):
            if dr == 0 and dc == 0:
                continue
            out[r_dst_0:r_dst_1, :] |= np.roll(shifted_r, dc, axis=1)
    return out


def _read_constituent_025(xz_path: Path, lat_target: np.ndarray, lon_target: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Read a 1/30 deg FES2022b ``.nc.xz`` file and bilinearly sample complex (re, im) in metres on the 0.25 deg grid."""
    import netCDF4

    with lzma.open(xz_path, "rb") as fh:
        raw_nc = fh.read()
    with tempfile.NamedTemporaryFile(suffix=".nc", delete=False) as tf:
        tf.write(raw_nc)
        tmp_path = tf.name
    try:
        with netCDF4.Dataset(tmp_path) as ds:
            lat_src = np.asarray(ds.variables["lat"][:], dtype=np.float64)
            lon_src = np.asarray(ds.variables["lon"][:], dtype=np.float64)
            amp_raw = ds.variables["amplitude"][:]
            pha_raw = ds.variables["phase"][:]

            amp = np.ma.filled(amp_raw, np.nan).astype(np.float64)
            pha = np.ma.filled(pha_raw, np.nan).astype(np.float64)
            valid_src = np.isfinite(amp) & np.isfinite(pha) & (amp < 1e6) & (amp >= 0.0)

            step_lat = float(lat_src[1] - lat_src[0])
            step_lon = float(lon_src[1] - lon_src[0])

            # Fractional grid indices on the source 1/30 deg grid.
            gy = (lat_target - float(lat_src[0])) / step_lat
            gx = (lon_target - float(lon_src[0])) / step_lon

            r0 = np.clip(np.floor(gy).astype(np.intp), 0, len(lat_src) - 2)
            c0 = np.clip(np.floor(gx).astype(np.intp), 0, len(lon_src) - 2)
            ty = (gy - r0)[:, None]
            tx = (gx - c0)[None, :]

            # Complex components in metres (Vigie convention: h = Re*cos(theta) - Im*sin(theta), so z = A*exp(-i*g)).
            amp_m = np.where(valid_src, amp * 0.01, 0.0)
            g_rad = np.where(valid_src, np.radians(pha), 0.0)
            re_src = amp_m * np.cos(g_rad)
            im_src = -amp_m * np.sin(g_rad)

            rr0, cc0 = np.ix_(r0, c0)
            rr1, cc1 = np.ix_(r0 + 1, c0 + 1)

            w00 = ((1.0 - ty) * (1.0 - tx)) * valid_src[rr0, cc0]
            w10 = ((1.0 - ty) * tx) * valid_src[rr0, cc1]
            w01 = (ty * (1.0 - tx)) * valid_src[rr1, cc0]
            w11 = (ty * tx) * valid_src[rr1, cc1]
            w_sum = w00 + w10 + w01 + w11

            # Require meaningful ocean weight (>= 0.5) so bilinear sampling does not smear across coastlines.
            valid_out = w_sum >= 0.5
            safe_w = np.where(valid_out, w_sum, 1.0)
            re_out = np.where(
                valid_out,
                (re_src[rr0, cc0] * w00 + re_src[rr0, cc1] * w10 + re_src[rr1, cc0] * w01 + re_src[rr1, cc1] * w11) / safe_w,
                0.0,
            )
            im_out = np.where(
                valid_out,
                (im_src[rr0, cc0] * w00 + im_src[rr0, cc1] * w10 + im_src[rr1, cc0] * w01 + im_src[rr1, cc1] * w11) / safe_w,
                0.0,
            )
            return re_out, im_out, valid_out
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def build(fes_dir: Path, out_path: Path = OUT_PATH) -> None:
    lat_target = np.round(np.arange(LAT_MIN, LAT_MAX + 0.001, STEP_DEG), 4)
    lon_target = np.round(np.arange(0.0, 360.0, STEP_DEG), 4)
    rows, cols = len(lat_target), len(lon_target)
    print(f"Target grid: {rows} x {cols} ({LAT_MIN}..{LAT_MAX}, step {STEP_DEG} deg)")

    re_list: list[np.ndarray] = []
    im_list: list[np.ndarray] = []
    valid_all = np.ones((rows, cols), dtype=bool)
    for name in CONSTITUENTS:
        xz = fes_dir / f"{name}_fes2022.nc.xz"
        if not xz.exists():
            raise FileNotFoundError(f"Missing constituent file: {xz}")
        print(f"  Reading {xz.name}...")
        re_arr, im_arr, valid = _read_constituent_025(xz, lat_target, lon_target)
        re_list.append(re_arr)
        im_list.append(im_arr)
        valid_all &= valid

    # Mask out extreme estuary singularities (e.g. Colorado Delta M2 = 13.72 m).
    m2_amp = np.hypot(re_list[0], im_list[0])
    dropped_extreme = int((valid_all & (m2_amp >= MAX_M2_M)).sum())
    ocean_valid = valid_all & (m2_amp < MAX_M2_M)
    coastal = _dilate_1(~ocean_valid) & ocean_valid

    mask = np.zeros((rows, cols), dtype=np.uint8)
    mask[ocean_valid] = 1
    mask[coastal] = 2

    stacked = []
    inv_unit = 1.0 / UNIT_M
    for re_arr, im_arr in zip(re_list, im_list, strict=True):
        re_q = np.where(mask > 0, re_arr * inv_unit, 0.0)
        im_q = np.where(mask > 0, im_arr * inv_unit, 0.0)
        stacked.append(np.stack([re_q, im_q]))
    scaled = np.stack(stacked)
    max_abs = float(np.abs(scaled).max())
    if max_abs > 32767.0:
        raise RuntimeError(f"Quantized constant exceeds int16 range: {max_abs}")

    exact = np.round(scaled).astype(np.int16)
    delta = np.diff(exact, axis=-1, prepend=np.zeros((len(CONSTITUENTS), 2, rows, 1), dtype=np.int16)).astype(np.int16)
    if not np.array_equal(np.cumsum(delta, axis=-1, dtype=np.int16), exact):
        raise RuntimeError("Delta round-trip mismatch!")

    np.savez_compressed(
        out_path,
        model=np.array([MODEL_NAME]),
        step_deg=np.array([STEP_DEG]),
        lat_origin=np.array([LAT_MIN]),
        columns=np.array([cols]),
        unit_m=np.array([UNIT_M]),
        constituents=np.array(CONSTITUENTS),
        mask=mask,
        constants_delta=delta,
    )

    ocean_n = int((mask > 0).sum())
    coast_n = int((mask == 2).sum())
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"Wrote {out_path} ({size_mb:.2f} MB)")
    print(f"  Ocean cells: {ocean_n:,} (coastal ring=1: {coast_n:,}), dropped M2>={MAX_M2_M}m: {dropped_extreme}")
    print(f"  Max ocean M2 amplitude: {float(np.hypot(exact[0, 0], exact[0, 1])[mask > 0].max()) * UNIT_M:.3f} m")

    # Sanity checks on key reference locations.
    checks = [
        ("Saint-Malo", 48.75, 358.0),
        ("Brest offshore", 48.25, 355.0),
        ("Biarritz offshore", 43.5, 358.25),
        ("Tromso", 69.75, 19.0),
    ]
    for label, lat_c, lon_c in checks:
        ri = int(round((lat_c - LAT_MIN) / STEP_DEG))
        ci = int(round(lon_c / STEP_DEG)) % cols
        re_m = exact[0, 0, ri, ci] * UNIT_M
        im_m = exact[0, 1, ri, ci] * UNIT_M
        amp = float(np.hypot(re_m, im_m))
        g_deg = float(np.degrees(np.arctan2(-im_m, re_m)) % 360.0)
        print(f"  {label:18} ({lat_c:5.2f},{lon_c:6.2f}) mask={mask[ri, ci]} M2={amp:.3f} m g={g_deg:.1f} deg")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fes-dir", type=Path, required=True, help="Directory holding *_fes2022.nc.xz files")
    parser.add_argument("--out", type=Path, default=OUT_PATH, help="Output .npz path")
    args = parser.parse_args()
    build(args.fes_dir, args.out)


if __name__ == "__main__":
    main()
