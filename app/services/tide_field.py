"""Open-ocean harmonic tide grid for map layers (``GET /v1/tides/field``, ``GET /v1/tides/field/grid``; ADR 0104, ADR 0105).

The file ``app/data/tides-fes2022b-ocean.npz`` is built by ``tools/build_fes2022b_ocean.py`` from the AVISO+ FES2022b archive:
8 dominant constituents on a 0.25 degree grid between 80 S and 80 N, quantized to 5 mm, with a 1-cell coastal ring
(``mask == 2``). Clients load the binary grid once (with long-lived caching when ``?v=<version>`` is passed) and evaluate
heights and time derivatives locally from the astronomical arguments served by ``GET /v1/tides/field``. Not for navigation.
"""

from __future__ import annotations

import hashlib
import math
import struct
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from app.attribution import TIDES_FIELD, credit_text
from app.models.tides import NOT_FOR_NAVIGATION, TideFieldResponse
from app.services import tides
from app.services.tides import DATA_DIR, mjd_from_unix

OCEAN_FILE = DATA_DIR / "tides-fes2022b-ocean.npz"
FORMAT_NAME = "vtid-1"
FORMAT_MAGIC = b"VTID"
FORMAT_VERSION = 1
HEADER_STRUCT = struct.Struct("<4sHHHHfffff")
FIELD_STRIDES = (1, 2, 4)
MAX_GRID_CELLS = 65_000
MAX_ABS_LAT = 80.0
VALID_WINDOW_DAYS = 7
DISPLAY_SCALE_M = 5.0

FIELD_LIMITS = (
    "Open-ocean visualization grid computed by Vigie from FES2022b (0.25 degree native step, 8 dominant constituents, "
    "quantized to 5 mm, 80 S to 80 N). Heights are relative to the model's mean sea level, not to a port's chart datum. "
    "Does not resolve narrow bays, estuaries or beach run-up, and does not include weather surge. Coarser strides (0.5 or "
    "1.0 degree) are returned automatically for large boxes to stay within the cell limit."
)


@dataclass(frozen=True)
class TideGridBinary:
    """One serialized ``vtid-1`` grid slice and its metadata headers."""

    payload: bytes
    version: str
    step_deg: float
    width: int
    height: int


class TideOceanField:
    """The bundled 0.25 degree open-ocean harmonic constants, loaded once."""

    def __init__(self, path: Path = OCEAN_FILE) -> None:
        self.version = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        with np.load(path, allow_pickle=False) as data:
            self.model = str(data["model"][0])
            self.step_deg = float(data["step_deg"][0])
            self.lat_origin = float(data["lat_origin"][0])
            self.columns = int(data["columns"][0])
            self.unit_m = float(data["unit_m"][0])
            self.constituents = [str(name) for name in data["constituents"]]
            self.mask = data["mask"].astype(np.uint8)
            self.raw_constants = np.cumsum(data["constants_delta"], axis=-1, dtype=np.int16)
        self.rows = int(self.mask.shape[0])
        if self.mask.shape != (self.rows, self.columns):
            raise ValueError("the tide ocean mask does not match its column count")
        if self.raw_constants.shape != (len(self.constituents), 2, self.rows, self.columns):
            raise ValueError("the tide ocean constants do not match the mask shape")
        self.lat_min = self.lat_origin
        self.lat_max = self.lat_origin + (self.rows - 1) * self.step_deg

    def arguments_at(self, now_unix: float) -> tuple[int, list[float], list[float], list[float]]:
        """``(reference_utc, omega_rad_s, phase_rad, factor)`` at the hour of ``now_unix``, in ``self.constituents`` order.

        For a Unix time ``t`` near ``reference_utc`` (within ``VALID_WINDOW_DAYS``), clients compute:
            theta_k(t) = phase_rad[k] + omega_rad_s[k] * (t - reference_utc)
            h(t) = sum_k factor[k] * (re_k * cos(theta_k) - im_k * sin(theta_k))
        """
        reference_utc = int(now_unix // 3600) * 3600
        mjd_ref = mjd_from_unix(reference_utc)
        tide_model = tides.model()
        if mjd_ref < tide_model.first_mjd or mjd_ref > tide_model.last_mjd:
            raise ValueError("time outside the table of the tide arguments")
        index = int(np.clip(np.searchsorted(tide_model.table_mjd, mjd_ref, side="right") - 1, 0, len(tide_model.table_mjd) - 2))
        weight = (mjd_ref - float(tide_model.table_mjd[index])) / float(
            tide_model.table_mjd[index + 1] - tide_model.table_mjd[index]
        )
        phase_row = tide_model.table_phase[index] * (1.0 - weight) + tide_model.table_phase[index + 1] * weight
        factor_row = tide_model.table_factor[index] * (1.0 - weight) + tide_model.table_factor[index + 1] * weight
        const_idx = [tide_model.all_constituents.index(name) for name in self.constituents]
        omega_rad_day = tide_model.omega[const_idx]
        phase = (omega_rad_day * (mjd_ref - tide_model.origin_mjd) + phase_row[const_idx]) % (2.0 * math.pi)
        omega_rad_s = omega_rad_day / 86400.0
        factor = factor_row[const_idx]
        return (
            reference_utc,
            [float(value) for value in omega_rad_s],
            [round(float(value), 8) for value in phase],
            [round(float(value), 6) for value in factor],
        )

    def metadata(self, now_unix: float) -> TideFieldResponse:
        reference_utc, omega_rad_s, phase_rad, factor = self.arguments_at(now_unix)
        return TideFieldResponse(
            generated_utc=int(now_unix),
            model=self.model,
            version=self.version,
            format=FORMAT_NAME,
            grid_url=f"/v1/tides/field/grid?v={self.version}",
            native_step_deg=self.step_deg,
            lat_bounds=[self.lat_min, self.lat_max],
            constituents=list(self.constituents),
            reference_utc=reference_utc,
            omega_rad_s=omega_rad_s,
            phase_rad=phase_rad,
            factor=factor,
            valid_window_days=VALID_WINDOW_DAYS,
            scale_m=DISPLAY_SCALE_M,
            limits=FIELD_LIMITS,
            disclaimer=NOT_FOR_NAVIGATION,
            attribution=credit_text(*TIDES_FIELD),
        )

    def grid_binary(self, south: float, north: float, west: float, east: float) -> TideGridBinary:
        """Serialize the ``vtid-1`` grid covering a box (north-to-south rows, west-to-east columns, even-aligned int16 data)."""
        if north < self.lat_min or south > self.lat_max:
            raise ValueError("bbox outside tide field coverage (-80 to 80 latitude)")
        clamped_south = max(self.lat_min, south)
        clamped_north = min(self.lat_max, north)
        r_south = max(0, int(math.floor((clamped_south - self.lat_origin) / self.step_deg)))
        r_north = min(self.rows - 1, int(math.ceil((clamped_north - self.lat_origin) / self.step_deg)))
        if r_north <= r_south:
            if r_north < self.rows - 1:
                r_north += 1
            elif r_south > 0:
                r_south -= 1
        r_count = r_north - r_south + 1

        is_world = west <= -180.0 and east >= 180.0
        if is_world:
            c_start = int(round(180.0 / self.step_deg)) % self.columns
            c_count = self.columns
            grid_west = -180.0
        else:
            west_mod = west % 360.0
            span_deg = (east - west) if east >= west else (east + 360.0 - west)
            c_start = int(math.floor(west_mod / self.step_deg)) % self.columns
            c_end_offset = int(math.ceil((west_mod + span_deg) / self.step_deg)) - int(math.floor(west_mod / self.step_deg))
            c_count = min(self.columns, max(2, c_end_offset + 1))
            raw_west = c_start * self.step_deg
            grid_west = raw_west - 360.0 if raw_west >= 180.0 else raw_west

        stride = FIELD_STRIDES[-1]
        for candidate in FIELD_STRIDES:
            h_est = len(range(r_south, r_north + 1, candidate))
            w_est = len(range(0, c_count, candidate))
            if h_est * w_est <= MAX_GRID_CELLS:
                stride = candidate
                break

        # Rows ordered from north to south (row 0 = northernmost).
        r_offsets = np.arange(0, r_count, stride)
        row_idx = (r_north - r_offsets).astype(np.intp)
        c_offsets = np.arange(0, c_count, stride)
        col_idx = ((c_start + c_offsets) % self.columns).astype(np.intp)

        height = int(len(row_idx))
        width = int(len(col_idx))
        grid_north = self.lat_origin + float(row_idx[0]) * self.step_deg
        grid_south = self.lat_origin + float(row_idx[-1]) * self.step_deg
        grid_east = grid_west + float(c_offsets[-1]) * self.step_deg
        effective_step = self.step_deg * stride

        sub_mask = self.mask[np.ix_(row_idx, col_idx)]
        sub_constants = self.raw_constants[:, :, row_idx, :][:, :, :, col_idx]

        header = HEADER_STRUCT.pack(
            FORMAT_MAGIC,
            FORMAT_VERSION,
            len(self.constituents),
            width,
            height,
            float(grid_west),
            float(grid_south),
            float(grid_east),
            float(grid_north),
            float(self.unit_m),
        )
        mask_bytes = np.ascontiguousarray(sub_mask, dtype=np.uint8).tobytes()
        pad = b"\x00" if (len(mask_bytes) % 2 == 1) else b""
        const_bytes = np.ascontiguousarray(sub_constants, dtype="<i2").tobytes()
        return TideGridBinary(
            payload=header + mask_bytes + pad + const_bytes,
            version=self.version,
            step_deg=effective_step,
            width=width,
            height=height,
        )


_field: Optional[TideOceanField] = None
_field_lock = threading.Lock()


def ocean_field() -> TideOceanField:
    """The bundled coarse ocean grid, read once."""
    global _field
    with _field_lock:
        if _field is None:
            _field = TideOceanField()
        return _field
