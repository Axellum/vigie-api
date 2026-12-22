"""Pure geometric terrain horizon profiles, topographic shadows, SVF, and wind shelter indices.

This module computes local terrain geometry from caller-supplied digital elevation model (DEM) arrays
(for example IGN RGE ALTI under Licence Ouverte 2.0 or Copernicus DEM, once verified for the target
product). It makes no network request, bundles no DEM tiles, and carries no ML dependency.

Horizon profiles use a compact 180-byte representation (``uint8``, 180 azimuths at 2-degree spacing,
0.5-degree precision covering 0..90 degrees above horizontal) so clients can compute full-day real
shadows locally in under a millisecond. Missing horizon data stays ``None``: callers never fabricate a
flat horizon to stand in for missing terrain.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Optional

import numpy as np

EARTH_RADIUS_M = 6371000.0
DEFAULT_STEP_DEG = 2
HORIZON_QUANT_STEP_DEG = 0.5
HORIZON_MAX_DEG = 90.0
HORIZON_MAX_Q = int(round(HORIZON_MAX_DEG / HORIZON_QUANT_STEP_DEG))  # 180
HORIZON_BYTES = 360 // DEFAULT_STEP_DEG  # 180 bytes at 2-degree azimuth step

NEAR_MIN_DIST_M = 25.0
NEAR_MAX_DIST_M = 2500.0
NEAR_STEP_M = 20.0
FAR_MIN_DIST_M = 1500.0
FAR_MAX_DIST_M = 18000.0
FAR_STEP_M = 80.0
# Elevations below this are nodata (the horizon builder writes -1e6 there): never averaged into an index.
NODATA_FLOOR_M = -500.0
# Largest gap (m) allowed between a caller's observer elevation and the near DEM under the observer. The rings are sampled
# in that DEM: an observer 5.5 m below it (an IGN point altitude against a Terrarium surface model, the Chamonix prototype)
# raised a phantom 12-16 degree wall at the first ring and moved the winter sunset 44 min early (review of 2026-12-22).
MAX_Z0_GAP_M = 1.0
# Mean apparent solar semi-diameter (16 arcmin). Sunrise and sunset are the upper limb on the horizon, as in almanacs.
SUN_SEMI_DIAMETER_DEG = 16.0 / 60.0

SECTORS_8 = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
Exposure = Literal["flat", "south", "north", "east_west"]


@dataclass(frozen=True)
class TerrainLocalStats:
    """Local slope, downslope aspect, exposure class, and Topographic Position Index values."""

    slope_deg: float
    aspect_deg: float
    exposure: Exposure
    tpi_100m: Optional[float]
    tpi_1km: Optional[float]


@dataclass(frozen=True)
class ShadowDayStats:
    """Theoretical flat-horizon vs topographic sunrise/sunset and daylight duration for one UTC day."""

    flat_sunrise_utc_min: Optional[int]
    flat_sunset_utc_min: Optional[int]
    topo_sunrise_utc_min: Optional[int]
    topo_sunset_utc_min: Optional[int]
    flat_hours: float
    topo_hours: float
    lost_min: int
    lost_pct: Optional[float]
    noon_elev_deg: float
    noon_horizon_deg: float
    noon_clearance_deg: float


def _validate_step_deg(step_deg: int) -> int:
    if step_deg <= 0 or 360 % step_deg != 0:
        raise ValueError(f"step_deg must be a positive divisor of 360, got {step_deg}")
    return 360 // step_deg


def _validate_dem(dem: np.ndarray, name: str) -> np.ndarray:
    arr = np.asarray(dem, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] < 3:
        raise ValueError(f"{name} must be a 2D array with shape at least (3, 3), got {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains non-finite elevation values")
    return arr


def encode_horizon_u8(horizon_deg: np.ndarray, step_deg: int = DEFAULT_STEP_DEG) -> bytes:
    """Quantize a horizon elevation profile (degrees) to ``uint8`` bytes at 0.5-degree precision."""
    expected = _validate_step_deg(step_deg)
    arr = np.asarray(horizon_deg, dtype=np.float64)
    if arr.ndim != 1 or len(arr) != expected:
        raise ValueError(f"Expected 1D horizon of length {expected}, got shape {arr.shape}")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Horizon profile contains non-finite values")
    clipped = np.clip(arr, 0.0, HORIZON_MAX_DEG)
    quantized = np.clip(np.round(clipped / HORIZON_QUANT_STEP_DEG), 0, HORIZON_MAX_Q).astype(np.uint8)
    return quantized.tobytes()


def decode_horizon_deg(payload: bytes | bytearray | memoryview, step_deg: int = DEFAULT_STEP_DEG) -> np.ndarray:
    """Decode a quantized ``uint8`` horizon payload into float64 degrees in ``[0.0, 90.0]``."""
    expected = _validate_step_deg(step_deg)
    raw = np.frombuffer(payload, dtype=np.uint8)
    if len(raw) != expected:
        raise ValueError(f"Expected horizon payload of {expected} bytes, got {len(raw)}")
    if np.any(raw > HORIZON_MAX_Q):
        raise ValueError(f"Horizon payload byte exceeds maximum quantized value {HORIZON_MAX_Q}")
    return raw.astype(np.float64) * HORIZON_QUANT_STEP_DEG


def horizon_at_azimuth(
    horizon_deg: np.ndarray,
    azimuth_deg: float | np.ndarray,
    step_deg: int = DEFAULT_STEP_DEG,
) -> float | np.ndarray:
    """Periodically linearly interpolate horizon elevation (degrees) at clockwise azimuth from North."""
    expected = _validate_step_deg(step_deg)
    h_deg = np.asarray(horizon_deg, dtype=np.float64)
    if h_deg.ndim != 1 or len(h_deg) != expected:
        raise ValueError(f"Expected 1D horizon of length {expected}, got shape {h_deg.shape}")
    scalar = np.ndim(azimuth_deg) == 0
    az = np.asarray(azimuth_deg, dtype=np.float64)
    idx = (az / step_deg) % expected
    i0 = np.floor(idx).astype(np.int32)
    i1 = (i0 + 1) % expected
    frac = idx - i0
    out = h_deg[i0] * (1.0 - frac) + h_deg[i1] * frac
    return float(out) if scalar else out


def compute_svf(horizon_deg: np.ndarray) -> float:
    """Compute isotropic Sky View Factor in ``[0.0, 1.0]`` from a horizon profile in degrees."""
    arr = np.asarray(horizon_deg, dtype=np.float64)
    if arr.ndim != 1 or len(arr) == 0 or not np.all(np.isfinite(arr)):
        raise ValueError("Horizon profile must be a non-empty 1D array of finite degrees")
    clipped = np.clip(arr, 0.0, HORIZON_MAX_DEG)
    return float(np.mean(np.cos(np.radians(clipped)) ** 2))


def bilinear_sample(dem: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    """Bilinearly sample ``dem`` at floating-point pixel coordinates ``(xs, ys)``, clamped to array bounds."""
    h, w = dem.shape
    xc = np.clip(np.asarray(xs, dtype=np.float64), 0.0, w - 1.001)
    yc = np.clip(np.asarray(ys, dtype=np.float64), 0.0, h - 1.001)
    x0 = np.floor(xc).astype(np.int32)
    y0 = np.floor(yc).astype(np.int32)
    dx = xc - x0
    dy = yc - y0
    v00 = dem[y0, x0]
    v10 = dem[y0, x0 + 1]
    v01 = dem[y0 + 1, x0]
    v11 = dem[y0 + 1, x0 + 1]
    return (v00 * (1.0 - dx) + v10 * dx) * (1.0 - dy) + (v01 * (1.0 - dx) + v11 * dx) * dy


def _observer_elevation(dem: np.ndarray, px: float, py: float, z0: Optional[float], max_gap_m: float, name: str) -> float:
    """Return the observer ground elevation, on the same DEM as the rings, refusing a foreign ``z0``."""
    ground = float(bilinear_sample(dem, np.array([px]), np.array([py]))[0])
    if z0 is None:
        return ground
    if not math.isfinite(z0):
        raise ValueError(f"z0 must be finite, got {z0}")
    if abs(z0 - ground) > max_gap_m:
        raise ValueError(
            f"z0={z0:.2f} m differs from {name} under the observer ({ground:.2f} m) by more than {max_gap_m} m: "
            "take the observer elevation from the same DEM and datum as the rings (ADR 0106)"
        )
    return float(z0)


def _sample_ring_horizon(
    dem: np.ndarray,
    px: float,
    py: float,
    mpp: float,
    z0: float,
    ux: np.ndarray,
    uy: np.ndarray,
    min_dist_m: float,
    max_dist_cap_m: float,
    dist_step_m: float,
) -> np.ndarray:
    margin_px = min(px, py, dem.shape[1] - px - 1.0, dem.shape[0] - py - 1.0)
    max_d = min(max_dist_cap_m, margin_px * mpp * 0.98)
    if max_d <= min_dist_m:
        return np.zeros_like(ux)
    dists = np.arange(min_dist_m, max_d, dist_step_m, dtype=np.float64)
    if len(dists) == 0:
        return np.zeros_like(ux)
    xs = px + ux[:, None] * (dists[None, :] / mpp)
    ys = py + uy[:, None] * (dists[None, :] / mpp)
    zs = bilinear_sample(dem, xs, ys)
    curvature = (dists**2) / (2.0 * EARTH_RADIUS_M)
    elev_deg = np.degrees(np.arctan2(zs - z0 - curvature[None, :], dists[None, :]))
    return np.max(elev_deg, axis=1)


def compute_horizon_profile(
    dem_near: np.ndarray,
    near_x: float,
    near_y: float,
    mpp_near: float,
    *,
    z0: Optional[float] = None,
    observer_height_m: float = 0.0,
    max_z0_gap_m: float = MAX_Z0_GAP_M,
    dem_far: Optional[np.ndarray] = None,
    far_x: Optional[float] = None,
    far_y: Optional[float] = None,
    mpp_far: Optional[float] = None,
    step_deg: int = DEFAULT_STEP_DEG,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute a 360-degree terrain horizon profile (degrees) with Earth curvature correction.

    Coordinates follow image orientation where ``+x`` is East and ``-y`` is North. The observer stands on
    ``dem_near``: by default its ground elevation is ``dem_near`` under the observer pixel. A caller's ``z0``
    (for example an exact point altitude) is accepted only within ``max_z0_gap_m`` of that grid, because a
    ground taken from another DEM or datum raises phantom ridges at the first ring (ADR 0106, review of
    2026-12-22). ``observer_height_m`` lifts the eye above that ground (0 m for a ground-level point).
    When ``dem_far`` is supplied, ``far_x``, ``far_y`` and ``mpp_far`` are all required.
    """
    _validate_step_deg(step_deg)
    near = _validate_dem(dem_near, "dem_near")
    if mpp_near <= 0.0 or not math.isfinite(mpp_near):
        raise ValueError(f"mpp_near must be finite and positive, got {mpp_near}")
    if not (0.0 <= near_x <= near.shape[1] - 1 and 0.0 <= near_y <= near.shape[0] - 1):
        raise ValueError("Observer pixel (near_x, near_y) is outside dem_near")
    if observer_height_m < 0.0 or not math.isfinite(observer_height_m):
        raise ValueError(f"observer_height_m must be finite and non-negative, got {observer_height_m}")
    z0 = _observer_elevation(near, near_x, near_y, z0, max_z0_gap_m, "dem_near") + observer_height_m

    azimuths = np.arange(0, 360, step_deg, dtype=np.float64)
    az_rad = np.radians(azimuths)
    ux = np.sin(az_rad)
    uy = -np.cos(az_rad)

    horizon = np.zeros_like(azimuths)
    near_h = _sample_ring_horizon(
        near,
        near_x,
        near_y,
        mpp_near,
        z0,
        ux,
        uy,
        NEAR_MIN_DIST_M,
        NEAR_MAX_DIST_M,
        NEAR_STEP_M,
    )
    horizon = np.maximum(horizon, near_h)

    if dem_far is not None:
        if far_x is None or far_y is None or mpp_far is None:
            raise ValueError("far_x, far_y and mpp_far are required when dem_far is provided")
        far = _validate_dem(dem_far, "dem_far")
        if mpp_far <= 0.0 or not math.isfinite(mpp_far):
            raise ValueError(f"mpp_far must be finite and positive, got {mpp_far}")
        if not (0.0 <= far_x <= far.shape[1] - 1 and 0.0 <= far_y <= far.shape[0] - 1):
            raise ValueError("Observer pixel (far_x, far_y) is outside dem_far")
        far_h = _sample_ring_horizon(
            far,
            far_x,
            far_y,
            mpp_far,
            z0,
            ux,
            uy,
            FAR_MIN_DIST_M,
            FAR_MAX_DIST_M,
            FAR_STEP_M,
        )
        horizon = np.maximum(horizon, far_h)

    return azimuths, np.clip(horizon, 0.0, HORIZON_MAX_DEG)


def compute_slope_aspect_tpi(dem: np.ndarray, px: float, py: float, mpp: float) -> TerrainLocalStats:
    """Compute central-difference slope, downslope aspect, exposure class, and TPI (100 m and 1 km)."""
    arr = _validate_dem(dem, "dem")
    if mpp <= 0.0 or not math.isfinite(mpp):
        raise ValueError(f"mpp must be finite and positive, got {mpp}")
    ix, iy = int(round(px)), int(round(py))
    if not (1 <= ix < arr.shape[1] - 1 and 1 <= iy < arr.shape[0] - 1):
        raise ValueError("Observer pixel must lie strictly inside the DEM border for central differences")

    z_c = float(bilinear_sample(arr, np.array([px]), np.array([py]))[0])
    dx_m = mpp * 2.0
    dz_dx = (arr[iy, ix + 1] - arr[iy, ix - 1]) / dx_m
    dz_dy = (arr[iy - 1, ix] - arr[iy + 1, ix]) / dx_m  # north = +y
    slope_deg = math.degrees(math.atan(math.hypot(dz_dx, dz_dy)))
    aspect_deg = (math.degrees(math.atan2(-dz_dx, -dz_dy)) + 360.0) % 360.0
    exposure: Exposure
    if slope_deg < 2.0:
        exposure = "flat"
    elif 112.5 <= aspect_deg <= 247.5:
        exposure = "south"
    elif aspect_deg <= 67.5 or aspect_deg >= 292.5:
        exposure = "north"
    else:
        exposure = "east_west"

    def tpi(radius_m: float) -> Optional[float]:
        r_px = max(2, int(round(radius_m / mpp)))
        y0, y1 = max(0, iy - r_px), min(arr.shape[0], iy + r_px + 1)
        x0, x1 = max(0, ix - r_px), min(arr.shape[1], ix + r_px + 1)
        patch = arr[y0:y1, x0:x1]
        yy, xx = np.ogrid[y0:y1, x0:x1]
        disc = patch[((xx - ix) ** 2 + (yy - iy) ** 2) <= (r_px**2)]
        # A disc that holds nodata (NaN, or a sentinel below NODATA_FLOOR_M as the builder writes) has no honest
        # mean: the index stays None rather than mixing a -1e6 sentinel into it.
        if not bool(np.all(np.isfinite(disc) & (disc >= NODATA_FLOOR_M))):
            return None
        return round(z_c - float(disc.mean()), 1)

    return TerrainLocalStats(
        slope_deg=round(slope_deg, 1),
        aspect_deg=round(aspect_deg, 1),
        exposure=exposure,
        tpi_100m=tpi(100.0),
        tpi_1km=tpi(1000.0),
    )


def compute_sx_8sectors(
    dem: np.ndarray,
    px: float,
    py: float,
    mpp: float,
    z0: Optional[float] = None,
    *,
    max_z0_gap_m: float = MAX_Z0_GAP_M,
) -> dict[str, float]:
    """Compute Winstral Sx maximum upwind slope angle (degrees) over 100 m to 1 000 m per 45-degree sector.

    Positive values indicate terrain rising upwind (sheltered); negative values indicate an exposed crest. The
    observer stands on ``dem`` (``z0`` defaults to it, and a foreign ``z0`` is refused, as in
    :func:`compute_horizon_profile`).
    """
    arr = _validate_dem(dem, "dem")
    if mpp <= 0.0 or not math.isfinite(mpp):
        raise ValueError(f"mpp must be finite and positive, got {mpp}")
    if not (0.0 <= px <= arr.shape[1] - 1 and 0.0 <= py <= arr.shape[0] - 1):
        raise ValueError("Observer pixel (px, py) is outside dem")
    z0 = _observer_elevation(arr, px, py, z0, max_z0_gap_m, "dem")

    dists = np.arange(100.0, 1001.0, 50.0, dtype=np.float64)
    out: dict[str, float] = {}
    for idx, name in enumerate(SECTORS_8):
        center_az = idx * 45.0
        azs = np.radians([center_az - 15.0, center_az, center_az + 15.0])
        vals = []
        for az in azs:
            xs = px + math.sin(az) * (dists / mpp)
            ys = py - math.cos(az) * (dists / mpp)
            zs = bilinear_sample(arr, xs, ys)
            angles = np.degrees(np.arctan2(zs - z0, dists))
            vals.append(float(np.max(angles)))
        out[name] = round(float(np.mean(vals)), 1)
    return out


def solar_position_utc(lat_deg: float, lon_deg: float, doy: int, minutes_utc: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized NOAA solar elevation and azimuth (degrees, 0 = North clockwise) for a UTC day."""
    if not (-90.0 <= lat_deg <= 90.0):
        raise ValueError(f"lat_deg must be in [-90, 90], got {lat_deg}")
    if not (-180.0 <= lon_deg <= 180.0):
        raise ValueError(f"lon_deg must be in [-180, 180], got {lon_deg}")
    if not (1 <= doy <= 366):
        raise ValueError(f"doy must be in [1, 366], got {doy}")

    mins = np.asarray(minutes_utc, dtype=np.float64)
    gamma = 2.0 * math.pi / 365.0 * (doy - 1 + (mins / 60.0 - 12.0) / 24.0)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * np.cos(gamma)
        - 0.032077 * np.sin(gamma)
        - 0.014615 * np.cos(2.0 * gamma)
        - 0.040849 * np.sin(2.0 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * np.cos(gamma)
        + 0.070257 * np.sin(gamma)
        - 0.006758 * np.cos(2.0 * gamma)
        + 0.000907 * np.sin(2.0 * gamma)
        - 0.002697 * np.cos(3.0 * gamma)
        + 0.00148 * np.sin(3.0 * gamma)
    )
    tst = (mins + eqtime + 4.0 * lon_deg) % 1440.0
    ha_deg = tst / 4.0 - 180.0
    ha = np.radians(ha_deg)
    lat = math.radians(lat_deg)
    cos_zen = np.clip(math.sin(lat) * np.sin(decl) + math.cos(lat) * np.cos(decl) * np.cos(ha), -1.0, 1.0)
    zen = np.arccos(cos_zen)
    elev = 90.0 - np.degrees(zen)

    sin_zen = np.maximum(np.sin(zen), 1e-9)
    denom = math.cos(lat) * sin_zen
    if abs(math.cos(lat)) < 1e-9:
        cos_az = np.zeros_like(cos_zen)
    else:
        cos_az = np.clip((math.sin(lat) * cos_zen - np.sin(decl)) / denom, -1.0, 1.0)
    az = np.degrees(np.arccos(cos_az))
    az = np.where(ha_deg > 0.0, (az + 180.0) % 360.0, (540.0 - az) % 360.0)
    return elev, az


def apparent_upper_limb_deg(true_elev_deg: float | np.ndarray) -> float | np.ndarray:
    """Apparent elevation (degrees) of the Sun's upper limb from the true (airless) elevation of its centre.

    Adds standard atmospheric refraction (Saemundsson 1986, Sky & Telescope 72:70: ``R = 1.02 / tan(h + 10.3 / (h + 5.11))``
    arcmin, 10 degC and 1010 hPa) and the mean semi-diameter (16 arcmin). At the true elevation -0.833 degrees used by
    almanacs for sunrise and sunset, the upper limb sits on a flat horizon. Below -2 degrees the refraction is held at its
    -2 degree value (the Sun is then far below any horizon this module handles).
    """
    scalar = np.ndim(true_elev_deg) == 0
    h = np.asarray(true_elev_deg, dtype=np.float64)
    hr = np.maximum(h, -2.0)
    refraction_deg = 1.02 / np.tan(np.radians(hr + 10.3 / (hr + 5.11))) / 60.0
    out = h + refraction_deg + SUN_SEMI_DIAMETER_DEG
    return float(out) if scalar else out


def _first_last_minute(mask: np.ndarray) -> tuple[Optional[int], Optional[int]]:
    nz = np.flatnonzero(mask)
    if len(nz) == 0:
        return None, None
    return int(nz[0]), int(nz[-1])


def shadow_day_stats(
    lat_deg: float,
    lon_deg: float,
    doy: int,
    horizon_payload: Optional[bytes | bytearray | memoryview],
    step_deg: int = DEFAULT_STEP_DEG,
) -> Optional[ShadowDayStats]:
    """Compute flat-horizon vs topographic sunrise/sunset and lost daylight for one UTC day.

    A minute is lit when the apparent upper limb of the Sun (true elevation plus standard refraction plus the
    semi-diameter, :func:`apparent_upper_limb_deg`) is above the horizon: the flat times are the almanac's sunrise and
    sunset, and the terrain horizon (a geometric angle, terrestrial refraction neglected) is compared the same way.
    ``noon_elev_deg`` and ``noon_clearance_deg`` stay the true elevation of the Sun's centre and its gap to the horizon.

    Returns ``None`` when ``horizon_payload`` is ``None`` so callers never fabricate a flat terrain profile.
    """
    if horizon_payload is None:
        return None
    h_deg = decode_horizon_deg(horizon_payload, step_deg=step_deg)
    mins = np.arange(0, 1440, dtype=np.float64)
    elev, az = solar_position_utc(lat_deg, lon_deg, doy, mins)
    h_at_az = np.asarray(horizon_at_azimuth(h_deg, az, step_deg=step_deg), dtype=np.float64)

    limb = np.asarray(apparent_upper_limb_deg(elev), dtype=np.float64)
    flat_lit = limb > 0.0
    topo_lit = flat_lit & (limb > h_at_az)
    flat_min = int(flat_lit.sum())
    topo_min = int(topo_lit.sum())
    lost_min = flat_min - topo_min
    fsr, fss = _first_last_minute(flat_lit)
    tsr, tss = _first_last_minute(topo_lit)
    noon_idx = int(np.argmax(elev))
    return ShadowDayStats(
        flat_sunrise_utc_min=fsr,
        flat_sunset_utc_min=fss,
        topo_sunrise_utc_min=tsr,
        topo_sunset_utc_min=tss,
        flat_hours=round(flat_min / 60.0, 2),
        topo_hours=round(topo_min / 60.0, 2),
        lost_min=lost_min,
        lost_pct=round(100.0 * lost_min / flat_min, 1) if flat_min > 0 else None,
        noon_elev_deg=round(float(elev[noon_idx]), 1),
        noon_horizon_deg=round(float(h_at_az[noon_idx]), 1),
        noon_clearance_deg=round(float(elev[noon_idx] - h_at_az[noon_idx]), 1),
    )


__all__ = [
    "DEFAULT_STEP_DEG",
    "EARTH_RADIUS_M",
    "HORIZON_BYTES",
    "HORIZON_MAX_DEG",
    "HORIZON_MAX_Q",
    "HORIZON_QUANT_STEP_DEG",
    "MAX_Z0_GAP_M",
    "SECTORS_8",
    "SUN_SEMI_DIAMETER_DEG",
    "ShadowDayStats",
    "TerrainLocalStats",
    "apparent_upper_limb_deg",
    "bilinear_sample",
    "compute_horizon_profile",
    "compute_slope_aspect_tpi",
    "compute_svf",
    "compute_sx_8sectors",
    "decode_horizon_deg",
    "encode_horizon_u8",
    "horizon_at_azimuth",
    "shadow_day_stats",
    "solar_position_utc",
]
