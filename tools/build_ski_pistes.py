"""Build per-area downhill ski piste catalogues (``app/data/ski-pistes/*.json.gz``) from open data.

Reads OpenStreetMap extracts (Geofabrik ``.osm.pbf`` via ``osmium``, ODbL 1.0) offline and enriches
every piste and active lift with IGN ``RGE ALTI HIGHRES`` float32 BIL tiles from the Géoplateforme
WMTS (``ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES``, ``WGS84G_6_14``, Licence Ouverte 2.0)::

    python tools/build_ski_pistes.py --pbf rhone-alpes-latest.osm.pbf --cache-dir DIR
    python tools/build_ski_pistes.py --pbf rhone-alpes-latest.osm.pbf --cache-dir DIR --offline

Nothing is fetched from the Internet when the API runs. Only ``tools/build_ski_pistes.py`` requires
``osmium`` (imported lazily inside ``scan_pbfs`` so tests and the API never need it).

What Vigie works out (``derived`` in the answers):

- ``relation`` tag fallback: ``name``, ``ref`` and ``piste:difficulty`` from downhill piste
  relations are copied to member ways only when the member way lacks that tag (never invented);
- downhill orientation: a piste whose start is lower than its end is reversed (``was_flipped``);
- ground elevations (``top_m``, ``mid_m``, ``bot_m``), 3D length, slope, DEM terrain aspect
  (``adret`` / ``ubac`` / ``east`` / ``west`` / ``flat``), Sky View Factor (``svf``), 8-sector
  Winstral ``Sx`` wind shelter (100-1000 m), and 360-degree horizon profiles (180 uint8 bytes each
  at ``top``, ``mid`` and ``bot``, 0.5 deg step, Earth-curvature corrected) computed strictly in the
  same IGN ``RGE ALTI`` datum (``tm=13`` near field + ``tm=11`` far field, ``+1.5 m`` observer);
- serving lift matching (``lift_match``): closest plausible lift whose bottom is near the piste
  bottom and top is at or above ``top_m - 150 m``; uses OSM ``aerialway:duration`` when tagged, or
  a nominal speed by lift kind otherwise (``duration_source``).

What is **not** in the files: whether a piste or lift is open, groomed or safe today
(``open_status`` is always ``null``), nor any avalanche risk (see Météo-France BRA). The code keeps
its own licence; the bundled database is ODbL 1.0 + IGN Licence Ouverte 2.0 (see ``app/data/ski-pistes/NOTICE.md``).
"""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

import httpx
import numpy as np
from shapely.geometry import LineString, shape
from shapely.prepared import prep

REPO_ROOT = Path(__file__).resolve().parents[1]
SKI_AREAS_FILE = REPO_ROOT / "app" / "data" / "ski-areas.json.gz"
DEFAULT_OUT_DIR = REPO_ROOT / "app" / "data" / "ski-pistes"

USER_AGENT = "vigie-api build_ski_pistes (personal project)"
IGN_WMTS_URL = "https://data.geopf.fr/wmts"
IGN_LAYER = "ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES"
IGN_TMS = "WGS84G_6_14"
IGN_FORMAT = "image/x-bil;bits=32"
IGN_TILE_PX = 256
IGN_NO_DATA_MIN = -500.0
IGN_NO_DATA_MAX = 9000.0
IGN_PAUSE_S = 0.08  # gentle sequential fetch pace when downloading missing BIL tiles

R_EARTH_M = 6371000.0
NEAR_TM = 13  # ~9.5 m/px at 45 N
FAR_TM = 11  # ~38.2 m/px at 45 N
NEAR_BUFFER_KM = 2.6
FAR_BUFFER_KM = 18.5
MIN_PISTE_HORIZ_M = 80.0
MIN_LIFT_HORIZ_M = 40.0
HORIZON_STEP_DEG = 2
HORIZON_OBS_OFFSET_M = 1.5
# Below this mean slope (degrees, on the stored 0.1-degree value) a stretch faces no side: one threshold for
# exposure_cardinal and exposure_class (they used 2.0 and 3.0 until 2026-12-22: 105 stretches said "flat" in one and a side in
# the other), the same as terrain_horizon.compute_slope_aspect_tpi.
FLAT_SLOPE_DEG = 2.0
# The group of each of the 8 sectors: adret faces SE to SW, ubac NW to NE.
EXPOSURE_GROUP_OF_SECTOR = {"N": "ubac", "NE": "ubac", "E": "east", "SE": "adret", "S": "adret", "SW": "adret", "W": "west", "NW": "ubac"}
SECTORS_8 = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

PILOT_AREA_IDS: tuple[str, ...] = (
    "ski-les-3-vallees-e0f4",
    "ski-val-thorens-c7bc",
    "ski-tignes-val-d-isere-7747",
    "ski-les-arcs-peisey-vallandry-5161",
    "ski-la-plagne-6f35",
    "ski-alpe-d-huez-grand-domaine-fd9f",
    "ski-les-deux-alpes-ec45",
    "ski-brevent-flegere-chamonix-b29b",
    "ski-les-grands-montets-2b69",
    "ski-flaine-60bd",
    "ski-avoriaz-b83a",
    "ski-megeve-saint-gervais-6333",
    "ski-la-clusaz-74f9",
    "ski-val-cenis-e1b8",
    "ski-domaine-skiable-chamrousse-36fa",
)

ALLOWED_AERIALWAYS = {
    "cable_car",
    "gondola",
    "mixed_lift",
    "chair_lift",
    "drag_lift",
    "t-bar",
    "j-bar",
    "platter",
    "rope_tow",
    "magic_carpet",
}

AERIALWAY_TO_VIGIE_KIND = {
    "cable_car": "gondola",
    "gondola": "gondola",
    "mixed_lift": "gondola",
    "chair_lift": "chair",
    "drag_lift": "drag",
    "t-bar": "drag",
    "j-bar": "drag",
    "platter": "drag",
    "rope_tow": "drag",
    "magic_carpet": "other",
}

CLOSED_LIFECYCLE = {"yes", "true", "1"}
PISTE_DIFFICULTIES = {"novice", "easy", "intermediate", "advanced", "expert", "freeride", "extreme"}

# Nominal lift travel speeds (m/s), used only when OSM aerialway:duration is absent.
LIFT_SPEED_MS: dict[str, float] = {
    "cable_car": 7.0,
    "gondola": 5.5,
    "mixed_lift": 4.8,
    "chair_lift_fast": 4.5,  # >= 4-seat heuristic (detachable proxy)
    "chair_lift_fixed": 2.4,
    "drag_lift": 2.3,
    "t-bar": 2.4,
    "j-bar": 2.1,
    "platter": 2.3,
    "rope_tow": 1.6,
    "magic_carpet": 0.7,
}


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return R_EARTH_M * 2.0 * math.asin(min(1.0, math.sqrt(a)))


def polyline_length_m(coords: list[list[float]]) -> float:
    return sum(haversine_m(coords[i - 1][1], coords[i - 1][0], coords[i][1], coords[i][0]) for i in range(1, len(coords)))


def clean_tag(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    text = val.strip()
    return text if text else None


def parse_optional_float(val: Optional[str]) -> Optional[float]:
    if val is None:
        return None
    try:
        parsed = float(val.strip().replace(",", "."))
        return parsed if math.isfinite(parsed) and parsed >= 0 else None
    except ValueError:
        return None


def parse_optional_int(val: Optional[str]) -> Optional[int]:
    parsed = parse_optional_float(val)
    return int(round(parsed)) if parsed is not None else None


def cardinal_8(deg: float) -> str:
    return SECTORS_8[int(((deg + 22.5) % 360.0) // 45.0)]


def exposure_of(aspect_deg: Optional[float], slope_deg: float) -> tuple[str, str]:
    """``(exposure_cardinal, exposure_class)`` of a stretch, from one rule so they never disagree.

    ``exposure_cardinal`` is one of the 8 sectors (what the rose of the HA card counts), ``exposure_class`` its group
    (adret, ubac, east, west). Both are ``"flat"`` below ``FLAT_SLOPE_DEG`` of mean slope, or without a terrain aspect.
    """
    if aspect_deg is None or round(slope_deg, 1) < FLAT_SLOPE_DEG:
        return "flat", "flat"
    sector = cardinal_8(aspect_deg)
    return sector, EXPOSURE_GROUP_OF_SECTOR[sector]


def exposure_group(aspect_deg: float, slope_deg: float) -> str:
    return exposure_of(aspect_deg, slope_deg)[1]


def reclassify_exposure(dataset: dict[str, Any]) -> int:
    """Apply :func:`exposure_of` to a built area from its stored ``terrain_aspect_deg`` and ``avg_slope_deg``.

    Returns how many stretches changed. Used to correct a catalogue without fetching OSM or IGN again; a stretch whose
    terrain was flat everywhere keeps the bearing it was given (that case is only told apart when the area is rebuilt).
    """
    changed = 0
    for piste in dataset["pistes"]:
        cardinal, group = exposure_of(piste["terrain_aspect_deg"], piste["avg_slope_deg"])
        if (piste["exposure_cardinal"], piste["exposure_class"]) != (cardinal, group):
            changed += 1
        piste["exposure_cardinal"], piste["exposure_class"] = cardinal, group
    dataset["exposure_counts"] = dict(Counter(p["exposure_class"] for p in dataset["pistes"]))
    return changed


def bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def circular_mean_deg(angles_deg: list[float], weights: Optional[list[float]] = None) -> float:
    if not angles_deg:
        return 0.0
    ws = weights if weights is not None else [1.0] * len(angles_deg)
    sx = sum(w * math.sin(math.radians(a)) for a, w in zip(angles_deg, ws, strict=True))
    cx = sum(w * math.cos(math.radians(a)) for a, w in zip(angles_deg, ws, strict=True))
    if abs(sx) < 1e-9 and abs(cx) < 1e-9:
        return angles_deg[0]
    return (math.degrees(math.atan2(sx, cx)) + 360.0) % 360.0


def sample_polyline(
    coords: list[list[float]], spacing_m: float = 55.0, max_pts: int = 30
) -> list[tuple[float, float, float]]:
    cum = [0.0]
    for i in range(1, len(coords)):
        cum.append(cum[-1] + haversine_m(coords[i - 1][1], coords[i - 1][0], coords[i][1], coords[i][0]))
    total = cum[-1]
    if total <= 1.0:
        return [(coords[0][0], coords[0][1], 0.0)]
    n_pts = max(3, min(max_pts, int(round(total / spacing_m)) + 1))
    targets = [total * i / (n_pts - 1) for i in range(n_pts)]
    out: list[tuple[float, float, float]] = []
    j = 0
    for d in targets:
        while j < len(cum) - 2 and cum[j + 1] < d:
            j += 1
        seg = cum[j + 1] - cum[j]
        frac = 0.0 if seg <= 0 else (d - cum[j]) / seg
        lon = coords[j][0] + (coords[j + 1][0] - coords[j][0]) * frac
        lat = coords[j][1] + (coords[j + 1][1] - coords[j][1]) * frac
        out.append((lon, lat, d))
    return out


def apply_relation_fallback(piste: dict[str, Any], rel_tags: Optional[dict[str, Optional[str]]]) -> dict[str, Any]:
    """Fill missing name, ref or difficulty from a parent piste relation without overwriting way tags."""
    if not rel_tags:
        return piste
    updated = dict(piste)
    for field in ("name", "ref", "difficulty"):
        if updated.get(field) is None and rel_tags.get(field) is not None:
            updated[field] = rel_tags[field]
    return updated


def lift_speed_for(lift: dict[str, Any]) -> float:
    kind = lift["aerialway"]
    if kind == "chair_lift":
        occ = lift.get("occupancy")
        return LIFT_SPEED_MS["chair_lift_fast"] if (occ is not None and occ >= 4) else LIFT_SPEED_MS["chair_lift_fixed"]
    return LIFT_SPEED_MS.get(kind, 2.5)


def match_serving_lift(piste: dict[str, Any], lifts: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Find the closest plausible lift serving a piste (bottom near piste bottom, top >= piste top - 150 m)."""
    p_top = piste["key_points"]["top"]
    p_bot = piste["key_points"]["bot"]
    best_cost = float("inf")
    best_lift: Optional[dict[str, Any]] = None
    best_d_bot = 0.0
    best_d_top = 0.0
    for lift in lifts:
        if lift["top_m"] + 150.0 < piste["top_m"]:
            continue
        l_bot = lift["bot_ll"]
        l_top = lift["top_ll"]
        d_bot = haversine_m(p_bot[1], p_bot[0], l_bot[1], l_bot[0])
        d_top = haversine_m(p_top[1], p_top[0], l_top[1], l_top[0])
        if d_bot > 1100.0 or d_top > 1800.0:
            continue
        cost = d_bot * 1.4 + d_top * 1.0
        if cost < best_cost:
            best_cost = cost
            best_lift = lift
            best_d_bot = d_bot
            best_d_top = d_top
    if best_lift is None:
        return None
    if best_lift.get("duration_min_osm") is not None and best_lift["duration_min_osm"] > 0:
        ascent_min = float(best_lift["duration_min_osm"])
        dur_src = "osm_tag"
    else:
        ascent_min = best_lift["length_3d_m"] / lift_speed_for(best_lift) / 60.0
        dur_src = "estimated_by_kind"
    return {
        "osm_id": best_lift["osm_id"],
        "name": best_lift["name"],
        "aerialway": best_lift["aerialway"],
        "kind": best_lift["kind"],
        "ascent_min": round(ascent_min, 1),
        "duration_source": dur_src,
        "dist_bot_m": int(round(best_d_bot)),
        "dist_top_m": int(round(best_d_top)),
    }


# --- IGN RGE ALTI HIGHRES (WGS84G_6_14, image/x-bil;bits=32) ----------------------------------------------------------------


def _deg_per_tile(tm: int) -> float:
    return 180.0 / (2 ** tm)


class IgnBilMosaic:
    """In-memory mosaic of IGN ``WGS84G_6_14`` float32 BIL elevation tiles."""

    def __init__(self, grid: np.ndarray, tm: int, col0: int, row0: int, ref_lat: float) -> None:
        self.grid = grid
        self.tm = tm
        self.col0 = col0
        self.row0 = row0
        self.deg_per_tile = _deg_per_tile(tm)
        self.deg_per_px = self.deg_per_tile / IGN_TILE_PX
        self.m_per_px_y = self.deg_per_px * 111195.0
        self.m_per_px_x = self.deg_per_px * 111195.0 * math.cos(math.radians(ref_lat))

    def px_of(self, lat: float, lon: float) -> tuple[float, float]:
        txf = (lon + 180.0) / self.deg_per_tile
        tyf = (90.0 - lat) / self.deg_per_tile
        return (txf - self.col0) * IGN_TILE_PX - 0.5, (tyf - self.row0) * IGN_TILE_PX - 0.5

    def sample(self, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
        h, w = self.grid.shape
        xc = np.clip(xs, 0.0, w - 1.001)
        yc = np.clip(ys, 0.0, h - 1.001)
        ix0 = np.floor(xc).astype(np.int32)
        iy0 = np.floor(yc).astype(np.int32)
        dx = xc - ix0
        dy = yc - iy0
        v00 = self.grid[iy0, ix0]
        v10 = self.grid[iy0, ix0 + 1]
        v01 = self.grid[iy0 + 1, ix0]
        v11 = self.grid[iy0 + 1, ix0 + 1]
        out = (v00 * (1.0 - dx) + v10 * dx) * (1.0 - dy) + (v01 * (1.0 - dx) + v11 * dx) * dy
        return np.where(np.isfinite(out), out, 0.0)

    def sample_ll(self, lat: float, lon: float) -> Optional[float]:
        px, py = self.px_of(lat, lon)
        val = float(self.sample(np.array([px]), np.array([py]))[0])
        if not math.isfinite(val) or val < IGN_NO_DATA_MIN or val > IGN_NO_DATA_MAX:
            return None
        return val


def fetch_ign_bil_tile(client: Optional[httpx.Client], cache_dir: Path, tm: int, row: int, col: int, offline: bool) -> np.ndarray:
    """Read one 256x256 little-endian float32 BIL tile from disk cache or IGN Géoplateforme WMTS."""
    tile_dir = cache_dir / f"tm{tm}"
    tile_dir.mkdir(parents=True, exist_ok=True)
    path = tile_dir / f"{row}_{col}.bil"
    if not path.exists():
        if offline or client is None:
            raise FileNotFoundError(f"--offline: missing IGN BIL tile {tm}/{row}/{col}")
        params = {
            "SERVICE": "WMTS",
            "REQUEST": "GetTile",
            "VERSION": "1.0.0",
            "LAYER": IGN_LAYER,
            "STYLE": "normal",
            "TILEMATRIXSET": IGN_TMS,
            "TILEMATRIX": str(tm),
            "TILEROW": str(row),
            "TILECOL": str(col),
            "FORMAT": IGN_FORMAT,
        }
        last_exc: Optional[Exception] = None
        for attempt in range(4):
            try:
                resp = client.get(IGN_WMTS_URL, params=params, timeout=30.0)
                if resp.status_code == 404:
                    raw = np.zeros(IGN_TILE_PX * IGN_TILE_PX, dtype="<f4").tobytes()
                    path.write_bytes(raw)
                    break
                resp.raise_for_status()
                if len(resp.content) != IGN_TILE_PX * IGN_TILE_PX * 4:
                    raise ValueError(f"Unexpected IGN BIL byte count {len(resp.content)} for {tm}/{row}/{col}")
                path.write_bytes(resp.content)
                time.sleep(IGN_PAUSE_S)
                break
            except Exception as exc:
                last_exc = exc
                if attempt == 3:
                    raise RuntimeError(f"Failed IGN BIL tile {tm}/{row}/{col}: {last_exc}") from exc
                time.sleep(1.5 * (attempt + 1))
    arr = np.fromfile(path, dtype="<f4").reshape((IGN_TILE_PX, IGN_TILE_PX))
    return np.where((arr >= IGN_NO_DATA_MIN) & (arr <= IGN_NO_DATA_MAX), arr, np.nan).astype(np.float32)


def load_ign_mosaic(
    client: Optional[httpx.Client],
    cache_dir: Path,
    bbox: tuple[float, float, float, float],
    buffer_km: float,
    tm: int,
    offline: bool,
) -> IgnBilMosaic:
    w, s, e, n = bbox
    ref_lat = 0.5 * (s + n)
    dlat = buffer_km / 111.195
    dlon = buffer_km / (111.195 * math.cos(math.radians(ref_lat)))
    dpt = _deg_per_tile(tm)
    col0 = int((w - dlon + 180.0) / dpt)
    col1 = int((e + dlon + 180.0) / dpt)
    row0 = int((90.0 - (n + dlat)) / dpt)
    row1 = int((90.0 - (s - dlat)) / dpt)
    rows = []
    for row in range(row0, row1 + 1):
        cols = [fetch_ign_bil_tile(client, cache_dir, tm, row, col, offline) for col in range(col0, col1 + 1)]
        rows.append(np.concatenate(cols, axis=1))
    grid = np.concatenate(rows, axis=0)
    # Replace rare missing edge pixels with nearest finite fallback zero so ray-casting stays numeric
    grid = np.where(np.isfinite(grid), grid, 0.0)
    return IgnBilMosaic(grid, tm, col0, row0, ref_lat)


def compute_horizon_180(
    near: IgnBilMosaic,
    far: IgnBilMosaic,
    lat: float,
    lon: float,
    z0_dem: float,
    step_deg: int = HORIZON_STEP_DEG,
) -> np.ndarray:
    """Compute quantized uint8 360-degree horizon angles (0.5 deg step -> 180 bytes)."""
    nx, ny = near.px_of(lat, lon)
    fx, fy = far.px_of(lat, lon)
    z_obs = z0_dem + HORIZON_OBS_OFFSET_M
    az_rad = np.radians(np.arange(0, 360, step_deg, dtype=np.float64))
    ux = np.sin(az_rad)
    uy = -np.cos(az_rad)
    hor = np.zeros(len(az_rad), dtype=np.float64)

    max_dx_n = min(nx, near.grid.shape[1] - nx - 1) * near.m_per_px_x
    max_dy_n = min(ny, near.grid.shape[0] - ny - 1) * near.m_per_px_y
    max_d_near = min(2500.0, min(max_dx_n, max_dy_n) * 0.98)
    if max_d_near > 50.0:
        d_near = np.arange(45.0, max_d_near, 25.0)
        xs = nx + ux[:, None] * (d_near[None, :] / near.m_per_px_x)
        ys = ny + uy[:, None] * (d_near[None, :] / near.m_per_px_y)
        zs = near.sample(xs, ys)
        curv = (d_near ** 2) / (2.0 * R_EARTH_M)
        elev_deg = np.degrees(np.arctan2(zs - z_obs - curv[None, :], d_near[None, :]))
        hor = np.maximum(hor, np.max(elev_deg, axis=1))

    max_dx_f = min(fx, far.grid.shape[1] - fx - 1) * far.m_per_px_x
    max_dy_f = min(fy, far.grid.shape[0] - fy - 1) * far.m_per_px_y
    max_d_far = min(18000.0, min(max_dx_f, max_dy_f) * 0.98)
    if max_d_far > 1600.0:
        d_far = np.arange(1500.0, max_d_far, 90.0)
        xs = fx + ux[:, None] * (d_far[None, :] / far.m_per_px_x)
        ys = fy + uy[:, None] * (d_far[None, :] / far.m_per_px_y)
        zs = far.sample(xs, ys)
        curv = (d_far ** 2) / (2.0 * R_EARTH_M)
        elev_deg = np.degrees(np.arctan2(zs - z_obs - curv[None, :], d_far[None, :]))
        hor = np.maximum(hor, np.max(elev_deg, axis=1))

    return np.clip(np.round(np.clip(hor, 0.0, 90.0) * 2.0), 0, 180).astype(np.uint8)


def slope_aspect_at(near: IgnBilMosaic, lat: float, lon: float) -> tuple[float, float]:
    px, py = near.px_of(lat, lon)
    ix = int(np.clip(round(px), 1, near.grid.shape[1] - 2))
    iy = int(np.clip(round(py), 1, near.grid.shape[0] - 2))
    dz_dx = float(near.grid[iy, ix + 1] - near.grid[iy, ix - 1]) / (2.0 * near.m_per_px_x)
    dz_dy = float(near.grid[iy - 1, ix] - near.grid[iy + 1, ix]) / (2.0 * near.m_per_px_y)
    slope_deg = math.degrees(math.atan(math.hypot(dz_dx, dz_dy)))
    aspect_deg = (math.degrees(math.atan2(-dz_dx, -dz_dy)) + 360.0) % 360.0
    return slope_deg, aspect_deg


def sx_8sectors_at(near: IgnBilMosaic, lat: float, lon: float, z0_dem: float) -> dict[str, float]:
    px, py = near.px_of(lat, lon)
    dists = np.arange(100.0, 1001.0, 60.0)
    out: dict[str, float] = {}
    for i, name in enumerate(SECTORS_8):
        center = i * 45.0
        vals = []
        for az_d in (center - 15.0, center, center + 15.0):
            az = math.radians(az_d)
            xs = px + math.sin(az) * (dists / near.m_per_px_x)
            ys = py - math.cos(az) * (dists / near.m_per_px_y)
            zs = near.sample(xs, ys)
            vals.append(float(np.max(np.degrees(np.arctan2(zs - z0_dem, dists)))))
        out[name] = round(float(np.mean(vals)), 1)
    return out


# --- OSM PBF extraction -----------------------------------------------------------------------------------------------------


def scan_pbfs(
    pbf_paths: list[Path], target_bbox: tuple[float, float, float, float]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, dict[str, Optional[str]]]]:
    """Scan Geofabrik .osm.pbf files in two light passes: relations (tag fallback) then ways."""
    import osmium  # Lazy import so pytest and the API runtime do not need pyosmium

    def is_inactive(tags: Any) -> bool:
        if tags.get("disused") in CLOSED_LIFECYCLE or tags.get("abandoned") in CLOSED_LIFECYCLE:
            return True
        if tags.get("construction") is not None:
            return True
        if tags.get("aerialway") in {"construction", "disused", "abandoned", "proposed"}:
            return True
        return any(k in tags for k in ("disused:aerialway", "abandoned:aerialway", "disused:piste:type", "abandoned:piste:type"))

    class RelationHandler(osmium.SimpleHandler):
        def __init__(self) -> None:
            super().__init__()
            self.way_fallback: dict[int, dict[str, Optional[str]]] = {}
            self.rel_count = 0

        def relation(self, r: Any) -> None:
            tags = r.tags
            if tags.get("piste:type") != "downhill" and tags.get("route") != "piste":
                return
            name = clean_tag(tags.get("name") or tags.get("piste:name"))
            ref = clean_tag(tags.get("piste:ref") or tags.get("ref"))
            diff_raw = clean_tag(tags.get("piste:difficulty"))
            diff = diff_raw.lower() if diff_raw and diff_raw.lower() in PISTE_DIFFICULTIES else None
            if name is None and ref is None and diff is None:
                return
            self.rel_count += 1
            meta = {"name": name, "ref": ref, "difficulty": diff}
            for m in r.members:
                if m.type == "w":
                    existing = self.way_fallback.get(int(m.ref))
                    if existing is None:
                        self.way_fallback[int(m.ref)] = dict(meta)
                    else:
                        for k, v in meta.items():
                            if existing.get(k) is None and v is not None:
                                existing[k] = v

    class WayHandler(osmium.SimpleHandler):
        def __init__(self, bbox: tuple[float, float, float, float]) -> None:
            super().__init__()
            self.w, self.s, self.e, self.n = bbox
            self.pistes: list[dict[str, Any]] = []
            self.lifts: list[dict[str, Any]] = []

        def way(self, w: Any) -> None:
            tags = w.tags
            is_downhill = tags.get("piste:type") == "downhill"
            aerialway = tags.get("aerialway")
            is_lift = aerialway in ALLOWED_AERIALWAYS
            if not is_downhill and not is_lift:
                return
            if is_inactive(tags):
                return
            coords: list[list[float]] = []
            for nd in w.nodes:
                if not nd.location.valid():
                    return
                coords.append([round(nd.location.lon, 5), round(nd.location.lat, 5)])
            if len(coords) < 2:
                return
            xs = [c[0] for c in coords]
            ys = [c[1] for c in coords]
            if max(xs) < self.w or min(xs) > self.e or max(ys) < self.s or min(ys) > self.n:
                return

            if is_downhill:
                is_closed = len(coords) >= 4 and coords[0] == coords[-1]
                is_area = is_closed and tags.get("area") in CLOSED_LIFECYCLE
                if not is_area:
                    diff_raw = clean_tag(tags.get("piste:difficulty"))
                    diff = diff_raw.lower() if diff_raw and diff_raw.lower() in PISTE_DIFFICULTIES else None
                    self.pistes.append(
                        {
                            "osm_id": int(w.id),
                            "name": clean_tag(tags.get("name") or tags.get("piste:name")),
                            "ref": clean_tag(tags.get("piste:ref") or tags.get("ref")),
                            "difficulty": diff,
                            "grooming": clean_tag(tags.get("piste:grooming")),
                            "lit": clean_tag(tags.get("lit")),
                            "surface": clean_tag(tags.get("surface")),
                            "coords": coords,
                        }
                    )

            if is_lift:
                self.lifts.append(
                    {
                        "osm_id": int(w.id),
                        "name": clean_tag(tags.get("name")),
                        "aerialway": aerialway,
                        "kind": AERIALWAY_TO_VIGIE_KIND[aerialway],
                        "occupancy": parse_optional_int(tags.get("aerialway:occupancy")),
                        "capacity_pph": parse_optional_int(tags.get("aerialway:capacity")),
                        "duration_min_osm": parse_optional_float(tags.get("aerialway:duration")),
                        "coords": coords,
                    }
                )

    rel_handler = RelationHandler()
    way_handler = WayHandler(target_bbox)
    for pbf in pbf_paths:
        print(f"Scanning relations in {pbf.name}...", flush=True)
        rel_handler.apply_file(str(pbf), locations=False)
        print(f"Scanning ways in {pbf.name}...", flush=True)
        way_handler.apply_file(str(pbf), locations=True, idx="flex_mem")
    print(
        f"OSM extract: {len(way_handler.pistes)} downhill line ways, {len(way_handler.lifts)} lifts, "
        f"{rel_handler.rel_count} relations ({len(rel_handler.way_fallback)} way fallbacks)",
        flush=True,
    )
    return way_handler.pistes, way_handler.lifts, rel_handler.way_fallback


# --- Per-area enrichment ----------------------------------------------------------------------------------------------------


def build_area_dataset(
    area: dict[str, Any],
    pistes_raw: list[dict[str, Any]],
    lifts_raw: list[dict[str, Any]],
    near: IgnBilMosaic,
    far: IgnBilMosaic,
    osm_data_utc: str,
    ign_read_utc: str,
) -> dict[str, Any]:
    """Enrich one ski area's pistes and lifts with IGN RGE ALTI elevations, horizons and lift matches."""
    lifts: list[dict[str, Any]] = []
    for lf in lifts_raw:
        cs = list(lf["coords"])
        z0 = near.sample_ll(cs[0][1], cs[0][0])
        z1 = near.sample_ll(cs[-1][1], cs[-1][0])
        if z0 is None or z1 is None:
            continue
        if z0 > z1:
            cs.reverse()
            z0, z1 = z1, z0
        hlen = polyline_length_m(cs)
        if hlen < MIN_LIFT_HORIZ_M:
            continue
        lifts.append(
            {
                "osm_id": lf["osm_id"],
                "name": lf["name"],
                "aerialway": lf["aerialway"],
                "kind": lf["kind"],
                "occupancy": lf["occupancy"],
                "capacity_pph": lf["capacity_pph"],
                "duration_min_osm": lf["duration_min_osm"],
                "bot_m": round(z0, 1),
                "top_m": round(z1, 1),
                "length_horiz_m": round(hlen, 1),
                "length_3d_m": round(math.hypot(hlen, z1 - z0), 1),
                "bot_ll": cs[0],
                "top_ll": cs[-1],
                "coords": cs,
            }
        )

    pistes: list[dict[str, Any]] = []
    flipped = 0
    for p in pistes_raw:
        cs = list(p["coords"])
        hlen = polyline_length_m(cs)
        if hlen < MIN_PISTE_HORIZ_M:
            continue
        z_start = near.sample_ll(cs[0][1], cs[0][0])
        z_end = near.sample_ll(cs[-1][1], cs[-1][0])
        if z_start is None or z_end is None:
            continue
        was_flipped = False
        if z_start < z_end:
            cs.reverse()
            z_start, z_end = z_end, z_start
            was_flipped = True
            flipped += 1

        samples = sample_polyline(cs, spacing_m=55.0, max_pts=30)
        z_samples = [near.sample_ll(lat, lon) for lon, lat, _ in samples]
        if any(z is None for z in z_samples):
            continue
        zs = [float(z) for z in z_samples]  # type: ignore[arg-type]
        mid_idx = len(samples) // 2
        mid_lon, mid_lat, _ = samples[mid_idx]
        z_mid = zs[mid_idx]

        l3d = 0.0
        seg_slopes: list[float] = []
        for k in range(1, len(samples)):
            dh = max(0.01, samples[k][2] - samples[k - 1][2])
            dz = zs[k - 1] - zs[k]
            l3d += math.hypot(dh, dz)
            if dh >= 12.0:
                seg_slopes.append(math.degrees(math.atan2(max(0.0, dz), dh)))

        drop = max(0.0, z_start - z_end)
        avg_slope = math.degrees(math.atan2(drop, max(1.0, hlen)))
        max_slope = float(np.percentile(seg_slopes, 95)) if seg_slopes else avg_slope

        dem_aspects: list[float] = []
        dem_weights: list[float] = []
        # Aspect of the terrain under the stretch; with no sloped sample, the bearing stands in for the stored angle only.
        for lon, lat, _ in samples:
            slp, asp = slope_aspect_at(near, lat, lon)
            if slp >= 2.0:
                dem_aspects.append(asp)
                dem_weights.append(min(45.0, slp))
        terr_aspect = circular_mean_deg(dem_aspects, dem_weights) if dem_aspects else bearing_deg(cs[0][1], cs[0][0], cs[-1][1], cs[-1][0])
        exposure_cardinal, exposure_class = exposure_of(terr_aspect if dem_aspects else None, avg_slope)

        hor_top = compute_horizon_180(near, far, cs[0][1], cs[0][0], z_start)
        hor_mid = compute_horizon_180(near, far, mid_lat, mid_lon, z_mid)
        hor_bot = compute_horizon_180(near, far, cs[-1][1], cs[-1][0], z_end)
        svf = round(
            sum(float(np.mean(np.cos(np.radians(h.astype(np.float64) * 0.5)) ** 2)) for h in (hor_top, hor_mid, hor_bot)) / 3.0,
            3,
        )

        sx_t = sx_8sectors_at(near, cs[0][1], cs[0][0], z_start)
        sx_m = sx_8sectors_at(near, mid_lat, mid_lon, z_mid)
        sx_b = sx_8sectors_at(near, cs[-1][1], cs[-1][0], z_end)
        sx_avg = {k: round((sx_t[k] + sx_m[k] + sx_b[k]) / 3.0, 1) for k in SECTORS_8}

        prof_step = max(1, len(samples) // 13)
        profile = [[int(round(samples[k][2])), int(round(zs[k]))] for k in range(0, len(samples), prof_step)]
        if profile[-1][0] != int(round(samples[-1][2])):
            profile.append([int(round(samples[-1][2])), int(round(zs[-1]))])

        key_points = {
            "top": [cs[0][0], cs[0][1]],
            "mid": [round(mid_lon, 5), round(mid_lat, 5)],
            "bot": [cs[-1][0], cs[-1][1]],
        }
        rec: dict[str, Any] = {
            "id": f"piste-{p['osm_id']}",
            "osm_id": p["osm_id"],
            "name": p["name"],
            "ref": p["ref"],
            "difficulty": p["difficulty"],
            "grooming": p["grooming"],
            "lit": p["lit"],
            "surface": p["surface"],
            "was_flipped": was_flipped,
            "open_status": None,
            "top_m": round(z_start, 1),
            "mid_m": round(z_mid, 1),
            "bot_m": round(z_end, 1),
            "drop_m": round(drop, 1),
            "length_horiz_m": round(hlen, 1),
            "length_3d_m": round(l3d, 1),
            "avg_slope_deg": round(avg_slope, 1),
            "max_slope_deg": round(max_slope, 1),
            "terrain_aspect_deg": round(terr_aspect, 1),
            "exposure_cardinal": exposure_cardinal,
            "exposure_class": exposure_class,
            "svf": svf,
            "sx_8sectors": sx_avg,
            "key_points": key_points,
            "horizon_b64": {
                "top": base64.b64encode(hor_top.tobytes()).decode("ascii"),
                "mid": base64.b64encode(hor_mid.tobytes()).decode("ascii"),
                "bot": base64.b64encode(hor_bot.tobytes()).decode("ascii"),
            },
            "profile": profile,
            "coords": cs,
        }
        rec["lift_match"] = match_serving_lift(rec, lifts)
        pistes.append(rec)

    pistes.sort(key=lambda x: x["osm_id"])
    lifts.sort(key=lambda x: x["osm_id"])
    matched_lifts = sum(1 for p in pistes if p["lift_match"] is not None)
    named = sum(1 for p in pistes if p["name"] is not None)
    return {
        "area_id": area["id"],
        "name": area["name"],
        "country": "FR",
        "lat": area["lat"],
        "lon": area["lon"],
        "bbox": area["bbox"],
        "foot_m": area["foot_m"],
        "top_m": area["top_m"],
        "dem_source": f"ign_rge_alti_wmts_{IGN_LAYER}_tm{NEAR_TM}_tm{FAR_TM}",
        "osm_data_utc": osm_data_utc,
        "ign_read_utc": ign_read_utc,
        "piste_count": len(pistes),
        "lift_count": len(lifts),
        "pistes_named": named,
        "pistes_with_lift_match": matched_lifts,
        "flipped_to_downhill": flipped,
        "exposure_counts": dict(Counter(p["exposure_class"] for p in pistes)),
        "pistes": pistes,
        "lifts": lifts,
    }


def write_gz(path: Path, data: dict[str, Any]) -> int:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with (
        open(path, "wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as handle,
    ):
        handle.write(payload)
    return path.stat().st_size


def main(argv: Optional[Iterable[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--pbf", type=Path, action="append", required=True, help="Geofabrik .osm.pbf extract(s)")
    parser.add_argument("--cache-dir", type=Path, required=True, help="Disk cache directory for IGN BIL tiles")
    parser.add_argument("--offline", action="store_true", help="Do not download tiles; cache must be complete")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--area-id", action="append", help="Override pilot area ID(s)")
    args = parser.parse_args(list(argv) if argv is not None else None)

    ski_data = json.load(gzip.open(SKI_AREAS_FILE, "rt", encoding="utf-8"))
    areas_by_id = {a["id"]: a for a in ski_data["areas"]}
    selected_ids = list(args.area_id) if args.area_id else list(PILOT_AREA_IDS)
    selected_areas = []
    for aid in selected_ids:
        if aid not in areas_by_id:
            raise SystemExit(f"Unknown ski area id in {SKI_AREAS_FILE.name}: {aid}")
        selected_areas.append(areas_by_id[aid])

    w = min(a["bbox"][0] for a in selected_areas) - 0.02
    s = min(a["bbox"][1] for a in selected_areas) - 0.02
    e = max(a["bbox"][2] for a in selected_areas) + 0.02
    n = max(a["bbox"][3] for a in selected_areas) + 0.02

    pistes_all, lifts_all, rel_fallback = scan_pbfs(args.pbf, (w, s, e, n))
    # Apply parent relation tag fallback before assigning to areas
    pistes_enriched_tags = [apply_relation_fallback(p, rel_fallback.get(p["osm_id"])) for p in pistes_all]
    raw_named = sum(1 for p in pistes_all if p["name"] is not None)
    fb_named = sum(1 for p in pistes_enriched_tags if p["name"] is not None)
    print(f"Relation fallback names: {raw_named} -> {fb_named} / {len(pistes_all)} way segments named", flush=True)

    # Precompute midpoints once so overlapping areas (Les 3 Vallées / Val Thorens) each keep their own pistes
    from shapely.geometry import Point

    piste_pts = [(p, LineString(p["coords"]).interpolate(0.5, normalized=True)) for p in pistes_enriched_tags]
    lift_pts = [(lf, LineString(lf["coords"]).interpolate(0.5, normalized=True)) for lf in lifts_all]

    ign_read_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    osm_data_utc = ski_data["osm_data_utc"]
    index_rows: list[dict[str, Any]] = []
    total_gz_bytes = 0

    args.out_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True) as client:
        for area in selected_areas:
            t0 = time.perf_counter()
            geom = shape(area["shape"])
            if not geom.is_valid:
                geom = geom.buffer(0)
            inside = prep(geom)
            area_pistes = [p for p, pt in piste_pts if inside.contains(Point(pt.x, pt.y))]
            area_lifts = [lf for lf, pt in lift_pts if inside.contains(Point(pt.x, pt.y))]
            bbox = (float(area["bbox"][0]), float(area["bbox"][1]), float(area["bbox"][2]), float(area["bbox"][3]))
            near = load_ign_mosaic(client if not args.offline else None, args.cache_dir, bbox, NEAR_BUFFER_KM, NEAR_TM, args.offline)
            far = load_ign_mosaic(client if not args.offline else None, args.cache_dir, bbox, FAR_BUFFER_KM, FAR_TM, args.offline)
            dataset = build_area_dataset(area, area_pistes, area_lifts, near, far, osm_data_utc, ign_read_utc)
            out_path = args.out_dir / f"{area['id']}.json.gz"
            gz_bytes = write_gz(out_path, dataset)
            total_gz_bytes += gz_bytes
            elapsed = time.perf_counter() - t0
            print(
                f"  {area['name']:30s} | pistes={dataset['piste_count']:3d} (named={dataset['pistes_named']:3d}, "
                f"lifts={dataset['lift_count']:2d}, match={dataset['pistes_with_lift_match']:3d}) | "
                f"{gz_bytes / 1024:.1f} KiB gz | {elapsed:.1f}s",
                flush=True,
            )
            index_rows.append(
                {
                    "id": area["id"],
                    "name": area["name"],
                    "country": "FR",
                    "lat": area["lat"],
                    "lon": area["lon"],
                    "bbox": area["bbox"],
                    "foot_m": area["foot_m"],
                    "top_m": area["top_m"],
                    "piste_count": dataset["piste_count"],
                    "lift_count": dataset["lift_count"],
                    "gzip_bytes": gz_bytes,
                }
            )

    index_payload = {
        "osm_data_utc": osm_data_utc,
        "ign_read_utc": ign_read_utc,
        "dem_source": f"ign_rge_alti_wmts_{IGN_LAYER}_tm{NEAR_TM}_tm{FAR_TM}",
        "count": len(index_rows),
        "total_gzip_bytes": total_gz_bytes,
        "areas": sorted(index_rows, key=lambda r: (-r["piste_count"], r["id"])),
    }
    index_path = args.out_dir / "index.json"
    index_path.write_text(json.dumps(index_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"\nWrote {len(index_rows)} pilot areas: {total_gz_bytes / 1024:.1f} KiB total gzipped ({index_path})")


if __name__ == "__main__":
    main()
