"""Build 180-byte terrain horizon profiles offline from IGN RGE ALTI (Géoplateforme).

This offline CLI tool fetches elevation grids from IGN's Géoplateforme WMS-Raster service
(``ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES``, ``image/x-bil;bits=32``) and exact point altitude
from the Géoplateforme Altimetry API (``ign_rge_alti_wld``), caches every answer under
``--cache-dir``, and writes compact 180-byte quantized horizon profiles and solar-shadow stats
using ``app.services.terrain_horizon``.

Nothing is fetched by the API at run time. Requests stay well below the IGN Géoplateforme
fair-use limits documented in ``https://cartes.gouv.fr/cgu/`` (version 2024-10-15, Annex 3
Art. 3.2: 5 req/s for Altimetry, 40 req/s for WMS-Raster) via ``--pace-s`` (default 0.5 s).

Examples::

    python tools/build_horizon_profiles.py --cache-dir CACHE --site chamonix:45.9237:6.8694 --out out.json
    python tools/build_horizon_profiles.py --cache-dir CACHE --sites sites.json --offline --out out.json
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.services.terrain_horizon import (  # noqa: E402
    DEFAULT_STEP_DEG,
    MAX_Z0_GAP_M,
    bilinear_sample,
    compute_horizon_profile,
    compute_slope_aspect_tpi,
    compute_svf,
    compute_sx_8sectors,
    encode_horizon_u8,
    shadow_day_stats,
)
from tools.copernicus_cog import (  # noqa: E402
    COPERNICUS_GLO30_LIABILITY,
    COPERNICUS_GLO30_NOTICE,
    COPERNICUS_GLO30_SOURCE,
    sample_glo30_grid,
)

USER_AGENT = "vigie-api build_horizon_profiles (personal project)"
IGN_ALTI_URL = "https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json"
IGN_WMS_URL = "https://data.geopf.fr/wms-r"
IGN_WMS_LAYER = "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES"
IGN_WMS_FORMAT = "image/x-bil;bits=32"

DEFAULT_GRID_SIZE = 512
DEFAULT_NEAR_RADIUS_M = 2600.0  # ~10.2 m/px at 512x512
DEFAULT_FAR_RADIUS_M = 18500.0  # ~72.3 m/px at 512x512
DEFAULT_PACE_S = 0.5
NODATA_SENTINEL_M = -1_000_000.0
NODATA_THRESHOLD_M = -500.0
# Largest gap (m) allowed between the point altitude and the near grid's own centre before the grid centre is used as
# the observer: 2 m below a flat grid already lifts the horizon to atan(2 / 25) = 4.6 degrees at the first ring.
Z0_MAX_GAP_M = MAX_Z0_GAP_M

METERS_PER_DEG_LAT = 111_320.0
DOY_WINTER_SOLSTICE = 355  # 21 Dec
DOY_SUMMER_SOLSTICE = 172  # 21 Jun


def bbox_for_radius_m(
    lat: float,
    lon: float,
    radius_m: float,
    grid_size: int = DEFAULT_GRID_SIZE,
) -> tuple[float, float, float, float, float]:
    """Return ``(lat_min, lon_min, lat_max, lon_max, mpp)`` in EPSG:4326 (WMS 1.3.0 axis order)."""
    if not (-85.0 <= lat <= 85.0):
        raise ValueError(f"lat must be in [-85, 85], got {lat}")
    if not (-180.0 <= lon <= 180.0):
        raise ValueError(f"lon must be in [-180, 180], got {lon}")
    if radius_m <= 0.0 or not math.isfinite(radius_m):
        raise ValueError(f"radius_m must be finite and positive, got {radius_m}")
    if grid_size < 3:
        raise ValueError(f"grid_size must be >= 3, got {grid_size}")

    d_lat = radius_m / METERS_PER_DEG_LAT
    cos_lat = max(0.05, math.cos(math.radians(lat)))
    d_lon = radius_m / (METERS_PER_DEG_LAT * cos_lat)
    mpp = (2.0 * radius_m) / float(grid_size)
    return lat - d_lat, lon - d_lon, lat + d_lat, lon + d_lon, mpp


def parse_bil32(raw: bytes, width: int, height: int) -> np.ndarray:
    """Decode little-endian float32 BIL raster bytes into a 2D ``(height, width)`` float64 array."""
    expected = width * height * 4
    if len(raw) != expected:
        raise ValueError(f"Expected {expected} bytes for {width}x{height} BIL32 raster, got {len(raw)}")
    return np.frombuffer(raw, dtype="<f4").reshape((height, width)).astype(np.float64)


def mask_nodata(
    grid: np.ndarray,
    nodata_threshold: float = NODATA_THRESHOLD_M,
    *,
    center_px: Optional[tuple[int, int]] = None,
) -> tuple[np.ndarray, float]:
    """Replace non-finite or nodata cells (``< nodata_threshold``) with a low sentinel so they never cast fake ridges.

    Raises ``ValueError`` when the observer center pixel itself is missing/nodata.
    Returns ``(cleaned_grid, nodata_pct)``.
    """
    arr = np.asarray(grid, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[0] < 3 or arr.shape[1] < 3:
        raise ValueError(f"grid must be 2D with shape at least (3, 3), got {arr.shape}")
    bad = (~np.isfinite(arr)) | (arr < nodata_threshold)
    if center_px is not None:
        cx, cy = center_px
        if not (0 <= cx < arr.shape[1] and 0 <= cy < arr.shape[0]):
            raise ValueError(f"center_px {center_px} outside grid shape {arr.shape}")
        if bool(bad[cy, cx]):
            raise ValueError(f"Observer center pixel {center_px} is nodata")
    cleaned = arr.copy()
    cleaned[bad] = NODATA_SENTINEL_M
    nodata_pct = round(100.0 * float(np.mean(bad)), 2)
    return cleaned, nodata_pct


def _shadow_dict(stats: Any) -> Optional[dict[str, Any]]:
    if stats is None:
        return None
    return {
        "flat_sunrise_utc_min": stats.flat_sunrise_utc_min,
        "flat_sunset_utc_min": stats.flat_sunset_utc_min,
        "topo_sunrise_utc_min": stats.topo_sunrise_utc_min,
        "topo_sunset_utc_min": stats.topo_sunset_utc_min,
        "flat_hours": stats.flat_hours,
        "topo_hours": stats.topo_hours,
        "lost_min": stats.lost_min,
        "lost_pct": stats.lost_pct,
        "noon_elev_deg": stats.noon_elev_deg,
        "noon_horizon_deg": stats.noon_horizon_deg,
        "noon_clearance_deg": stats.noon_clearance_deg,
    }


def build_site_profile(
    site_id: str,
    lat: float,
    lon: float,
    dem_near: np.ndarray,
    mpp_near: float,
    dem_far: np.ndarray,
    mpp_far: float,
    *,
    z0: Optional[float] = None,
    step_deg: int = DEFAULT_STEP_DEG,
    dem_far_fill: Optional[np.ndarray] = None,
    far_fill_source: Optional[str] = None,
) -> dict[str, Any]:
    """Compute a complete 180-byte horizon profile record from near and far elevation grids.

    When ``dem_far_fill`` is supplied, it fills **only** nodata cells of ``dem_far`` (never
    ``dem_near`` or ``z0``) so the near-field DEM and observer elevation keep a single datum.
    """
    near_h, near_w = dem_near.shape
    far_h, far_w = dem_far.shape
    nx, ny = (near_w - 1) / 2.0, (near_h - 1) / 2.0
    fx, fy = (far_w - 1) / 2.0, (far_h - 1) / 2.0

    near_clean, nodata_near_pct = mask_nodata(dem_near, center_px=(int(round(nx)), int(round(ny))))

    far_work = np.asarray(dem_far, dtype=np.float64).copy()
    far_filled_pct = 0.0
    used_fill_source: Optional[str] = None
    if dem_far_fill is not None:
        fill_arr = np.asarray(dem_far_fill, dtype=np.float64)
        if fill_arr.shape != far_work.shape:
            raise ValueError(f"dem_far_fill shape {fill_arr.shape} must match dem_far shape {far_work.shape}")
        bad_far = (~np.isfinite(far_work)) | (far_work < NODATA_THRESHOLD_M)
        good_fill = np.isfinite(fill_arr) & (fill_arr >= NODATA_THRESHOLD_M)
        to_fill = bad_far & good_fill
        if bool(np.any(to_fill)):
            far_work[to_fill] = fill_arr[to_fill]
            far_filled_pct = round(100.0 * float(np.mean(to_fill)), 2)
            used_fill_source = far_fill_source or COPERNICUS_GLO30_SOURCE

    far_clean, nodata_far_pct = mask_nodata(far_work, center_px=(int(round(fx)), int(round(fy))))

    z_near_center = float(bilinear_sample(near_clean, np.array([nx]), np.array([ny]))[0])
    obs_z0 = z_near_center if z0 is None else float(z0)
    if not math.isfinite(obs_z0) or obs_z0 < NODATA_THRESHOLD_M:
        raise ValueError(f"Invalid observer elevation z0={obs_z0!r} for {site_id}")
    # The rings are sampled in dem_near: an observer set below that grid sees a ridge that is not there. Past
    # Z0_MAX_GAP_M, the grid's own centre is the observer (one DEM, one datum, as ADR 0106 requires).
    z0_gap_m = None if z0 is None else round(float(z0) - z_near_center, 2)
    z0_source = "near_grid_center" if z0 is None else "ign_point"
    if z0_gap_m is not None and abs(z0_gap_m) > Z0_MAX_GAP_M:
        obs_z0 = z_near_center
        z0_source = "near_grid_center"

    az, hor_deg = compute_horizon_profile(
        near_clean,
        nx,
        ny,
        mpp_near,
        z0=obs_z0,
        dem_far=far_clean,
        far_x=fx,
        far_y=fy,
        mpp_far=mpp_far,
        step_deg=step_deg,
    )
    payload = encode_horizon_u8(hor_deg, step_deg=step_deg)
    svf = compute_svf(hor_deg)
    local = compute_slope_aspect_tpi(near_clean, nx, ny, mpp_near)
    sx = compute_sx_8sectors(near_clean, nx, ny, mpp_near, obs_z0)
    max_idx = int(np.argmax(hor_deg))

    attribution: list[str] = ["IGN RGE ALTI (Licence Ouverte 2.0)"]
    if used_fill_source == COPERNICUS_GLO30_SOURCE:
        attribution.append(f"{COPERNICUS_GLO30_NOTICE}. {COPERNICUS_GLO30_LIABILITY}.")
    elif used_fill_source is not None:
        attribution.append(used_fill_source)

    return {
        "id": site_id,
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "source": "ign_rge_alti",
        "far_fill_source": used_fill_source,
        "far_filled_pct": far_filled_pct,
        "attribution": attribution,
        "alt_ign_point_m": round(z0, 1) if z0 is not None else None,
        "alt_near_center_m": round(z_near_center, 1),
        "z0_gap_m": z0_gap_m,
        "z0_source": z0_source,
        "mpp_near": round(mpp_near, 2),
        "mpp_far": round(mpp_far, 2),
        "nodata_near_pct": nodata_near_pct,
        "nodata_far_pct": nodata_far_pct,
        "far_incomplete": nodata_far_pct > 0.0,
        "payload_bytes": len(payload),
        "horizon_b64": base64.b64encode(payload).decode("ascii"),
        "svf": round(svf, 3),
        "horizon_max_deg": round(float(hor_deg[max_idx]), 1),
        "horizon_max_az": int(az[max_idx]),
        "slope_deg": local.slope_deg,
        "aspect_deg": local.aspect_deg,
        "exposure": local.exposure,
        "tpi_100m": local.tpi_100m,
        "tpi_1km": local.tpi_1km,
        "sx_8sectors": sx,
        "dec21": _shadow_dict(shadow_day_stats(lat, lon, DOY_WINTER_SOLSTICE, payload, step_deg=step_deg)),
        "jun21": _shadow_dict(shadow_day_stats(lat, lon, DOY_SUMMER_SOLSTICE, payload, step_deg=step_deg)),
    }


def _cache_read_or_fetch(
    path: Path,
    client: Optional[httpx.Client],
    url: str,
    params: dict[str, str],
    *,
    offline: bool,
    pace_s: float,
    validate: Optional[Callable[[bytes], object]] = None,
) -> bytes:
    """Read ``path`` or fetch it; an answer is written only once ``validate`` accepts it, through a temporary file.

    A service error sent with a 200 (an XML ``ServiceException`` instead of a raster) is never cached, so a rerun asks
    again instead of failing on the same bad file until it is removed by hand.
    """
    if path.exists():
        data = path.read_bytes()
        if validate is not None:
            validate(data)
        return data
    if offline or client is None:
        raise FileNotFoundError(f"Cache miss in --offline mode: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            resp = client.get(url, params=params, timeout=30.0)
            if resp.status_code == 429:
                time.sleep(5.0 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.content
            if validate is not None:
                validate(data)
            tmp = path.with_name(path.name + ".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            if pace_s > 0:
                time.sleep(pace_s)
            return data
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}")


def fetch_point_alt(
    cache_dir: Path,
    site_id: str,
    lat: float,
    lon: float,
    client: Optional[httpx.Client],
    *,
    offline: bool,
    pace_s: float,
) -> Optional[float]:
    path = cache_dir / f"{site_id}_{lat:.5f}_{lon:.5f}_alti.json"
    params = {"lon": f"{lon:.6f}", "lat": f"{lat:.6f}", "resource": "ign_rge_alti_wld", "zonly": "true"}
    try:
        raw = _cache_read_or_fetch(
            path, client, IGN_ALTI_URL, params, offline=offline, pace_s=pace_s, validate=lambda data: json.loads(data)
        )
    except (FileNotFoundError, httpx.HTTPError, ValueError):
        return None
    payload = json.loads(raw.decode("utf-8"))
    elevs = payload.get("elevations") or []
    if elevs and elevs[0] is not None and float(elevs[0]) > NODATA_THRESHOLD_M:
        return float(elevs[0])
    return None


def wms_cache_name(site_id: str, tag: str, lat: float, lon: float, radius_m: float, grid_size: int) -> str:
    """Cache file of one WMS grid: the place, the radius and the size are in the name, so a rerun with another radius or
    corrected coordinates never reads a grid drawn for other ones (its metres per pixel would be wrong)."""
    return f"{site_id}_{tag}_{grid_size}_{lat:.5f}_{lon:.5f}_r{int(round(radius_m))}.bil32"


def fetch_wms_grid(
    cache_dir: Path,
    site_id: str,
    tag: str,
    lat: float,
    lon: float,
    radius_m: float,
    grid_size: int,
    client: Optional[httpx.Client],
    *,
    offline: bool,
    pace_s: float,
) -> tuple[np.ndarray, float]:
    lat_min, lon_min, lat_max, lon_max, mpp = bbox_for_radius_m(lat, lon, radius_m, grid_size=grid_size)
    path = cache_dir / wms_cache_name(site_id, tag, lat, lon, radius_m, grid_size)
    params = {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetMap",
        "LAYERS": IGN_WMS_LAYER,
        "STYLES": "",
        "CRS": "EPSG:4326",
        "BBOX": f"{lat_min:.6f},{lon_min:.6f},{lat_max:.6f},{lon_max:.6f}",
        "WIDTH": str(grid_size),
        "HEIGHT": str(grid_size),
        "FORMAT": IGN_WMS_FORMAT,
    }
    raw = _cache_read_or_fetch(
        path,
        client,
        IGN_WMS_URL,
        params,
        offline=offline,
        pace_s=pace_s,
        validate=lambda data: parse_bil32(data, grid_size, grid_size),
    )
    return parse_bil32(raw, grid_size, grid_size), mpp


def _parse_sites(args: argparse.Namespace) -> list[tuple[str, float, float]]:
    sites: list[tuple[str, float, float]] = []
    if args.sites:
        data = json.loads(Path(args.sites).read_text(encoding="utf-8"))
        for entry in data:
            sites.append((str(entry["id"]), float(entry["lat"]), float(entry["lon"])))
    for spec in args.site or []:
        parts = spec.split(":")
        if len(parts) != 3:
            raise ValueError(f"--site expects id:lat:lon, got {spec!r}")
        sites.append((parts[0], float(parts[1]), float(parts[2])))
    if not sites:
        raise ValueError("Provide at least one site via --site id:lat:lon or --sites file.json")
    return sites


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build 180-byte terrain horizon profiles offline from IGN RGE ALTI.")
    parser.add_argument("--cache-dir", required=True, help="Directory holding cached IGN BIL32/JSON responses.")
    parser.add_argument("--out", required=True, help="Output JSON file path.")
    parser.add_argument("--sites", help="JSON file containing a list of {id, lat, lon} entries.")
    parser.add_argument("--site", action="append", help="Site specification as id:lat:lon (repeatable).")
    parser.add_argument("--grid-size", type=int, default=DEFAULT_GRID_SIZE, help="Raster width and height in pixels.")
    parser.add_argument("--near-radius-m", type=float, default=DEFAULT_NEAR_RADIUS_M, help="Near DEM half-width (m).")
    parser.add_argument("--far-radius-m", type=float, default=DEFAULT_FAR_RADIUS_M, help="Far DEM half-width (m).")
    parser.add_argument("--pace-s", type=float, default=DEFAULT_PACE_S, help="Sleep between network requests (seconds).")
    parser.add_argument("--offline", action="store_true", help="Read strictly from --cache-dir with no network calls.")
    parser.add_argument(
        "--fill-far-copernicus",
        action="store_true",
        help="Fill nodata cells in the far DEM grid from COP-DEM-GLO-30-F COGs (only when nodata exists).",
    )
    args = parser.parse_args(argv)

    cache_dir = Path(args.cache_dir)
    sites = _parse_sites(args)
    results: list[dict[str, Any]] = []

    client: Optional[httpx.Client] = None
    if not args.offline:
        client = httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    try:
        for site_id, lat, lon in sites:
            z0 = fetch_point_alt(cache_dir, site_id, lat, lon, client, offline=args.offline, pace_s=args.pace_s)
            dem_near, mpp_near = fetch_wms_grid(
                cache_dir, site_id, "near", lat, lon, args.near_radius_m, args.grid_size, client, offline=args.offline, pace_s=args.pace_s
            )
            dem_far, mpp_far = fetch_wms_grid(
                cache_dir, site_id, "far", lat, lon, args.far_radius_m, args.grid_size, client, offline=args.offline, pace_s=args.pace_s
            )
            dem_far_fill: Optional[np.ndarray] = None
            far_fill_source: Optional[str] = None
            if args.fill_far_copernicus and bool(np.any((~np.isfinite(dem_far)) | (dem_far < NODATA_THRESHOLD_M))):
                lat_min, lon_min, lat_max, lon_max, _ = bbox_for_radius_m(
                    lat, lon, args.far_radius_m, grid_size=args.grid_size
                )
                dem_far_fill = sample_glo30_grid(
                    cache_dir,
                    lat_min,
                    lon_min,
                    lat_max,
                    lon_max,
                    args.grid_size,
                    args.grid_size,
                    client,
                    offline=args.offline,
                    pace_s=args.pace_s,
                )
                far_fill_source = COPERNICUS_GLO30_SOURCE
            rec = build_site_profile(
                site_id,
                lat,
                lon,
                dem_near,
                mpp_near,
                dem_far,
                mpp_far,
                z0=z0,
                dem_far_fill=dem_far_fill,
                far_fill_source=far_fill_source,
            )
            results.append(rec)
    finally:
        if client is not None:
            client.close()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
