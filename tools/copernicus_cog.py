"""Pure-Python reader for Copernicus DEM GLO-30 (`COP-DEM-GLO-30-F`) Cloud Optimized GeoTIFF tiles.

Used offline by ``tools/build_horizon_profiles.py --fill-far-copernicus`` to fill cross-border
nodata gaps in the far-field IGN RGE ALTI grid (never the near-field grid or observer elevation
``z0``, avoiding DEM/datum mixing walls). Only standard-library ``math``, ``struct``, and ``zlib``
plus ``numpy`` and ``httpx`` are used — no ``rasterio``, ``GDAL``, or ``tifffile``.

Source licence verified in ADR 0106 (``COP-DEM-GLO-30-F``, pages 22-24 of the Copernicus DEM
licence document, read 2026-12-21): worldwide, unlimited-time reproduction, distribution,
communication to the General Public, and adaptation free of charge, subject to the mandatory
attribution notice and liability waiver defined below. Restricted ``-R`` products
(``COP-DEM-EEA-10-R``, ``COP-DEM-GLO-30-R``) are never fetched.
"""

from __future__ import annotations

import math
import struct
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import httpx
import numpy as np

COPERNICUS_GLO30_SOURCE = "copernicus_dem_glo30_f"
COPERNICUS_GLO30_BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"
COPERNICUS_GLO30_NOTICE = (
    "produced using Copernicus WorldDEM-30 \u00a9 DLR e.V. 2010-2014 and \u00a9 Airbus Defence and Space GmbH "
    "2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved"
)
COPERNICUS_GLO30_LIABILITY = (
    "The organisations in charge of the Copernicus programme by law or by delegation do not incur "
    "any liability for any use of the Copernicus WorldDEM-30"
)

HEADER_RANGE_BYTES = 32768
_TIFF_MAGIC = 42
_TIFF_TYPES: dict[int, tuple[str, int]] = {
    1: ("B", 1),   # BYTE
    2: ("s", 1),   # ASCII
    3: ("H", 2),   # SHORT
    4: ("I", 4),   # LONG
    5: ("II", 8),  # RATIONAL
    11: ("f", 4),  # FLOAT
    12: ("d", 8),  # DOUBLE
}

_TAG_IMAGE_WIDTH = 256
_TAG_IMAGE_LENGTH = 257
_TAG_BITS_PER_SAMPLE = 258
_TAG_COMPRESSION = 259
_TAG_PREDICTOR = 317
_TAG_TILE_WIDTH = 322
_TAG_TILE_LENGTH = 323
_TAG_TILE_OFFSETS = 324
_TAG_TILE_BYTE_COUNTS = 325
_TAG_SAMPLE_FORMAT = 339
_TAG_MODEL_PIXEL_SCALE = 33550
_TAG_MODEL_TIEPOINT = 33922

_COMPRESSION_DEFLATE = 8
_SAMPLE_FORMAT_FLOAT = 3
_PREDICTOR_NONE = 1
_PREDICTOR_FLOAT = 3


@dataclass(frozen=True)
class CogHeader:
    """Minimal GeoTIFF/COG layout metadata needed to fetch and decode float32 DEFLATE tiles."""

    endian: str
    width: int
    height: int
    tile_width: int
    tile_height: int
    compression: int
    predictor: int
    bits_per_sample: int
    sample_format: int
    pixel_scale_x: float
    pixel_scale_y: float
    tiepoint_lon: float
    tiepoint_lat: float
    tile_offsets: tuple[int, ...]
    tile_byte_counts: tuple[int, ...]

    @property
    def tiles_across(self) -> int:
        return math.ceil(self.width / self.tile_width)

    @property
    def tiles_down(self) -> int:
        return math.ceil(self.height / self.tile_height)


def glo30_tile_name(lat_deg: int, lon_deg: int) -> str:
    """Return the S3 tile stem for the 1x1 degree cell anchored at integer ``(lat_deg, lon_deg)``."""
    ns = "N" if lat_deg >= 0 else "S"
    ew = "E" if lon_deg >= 0 else "W"
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat_deg):02d}_00_{ew}{abs(lon_deg):03d}_00_DEM"


def glo30_tile_url(lat_deg: int, lon_deg: int, *, base_url: str = COPERNICUS_GLO30_BASE_URL) -> str:
    """Return the public AWS S3 URL for the ``COP-DEM-GLO-30-F`` COG covering ``[lat_deg, lat_deg+1)``."""
    name = glo30_tile_name(lat_deg, lon_deg)
    return f"{base_url.rstrip('/')}/{name}/{name}.tif"


def _read_tag_values(data: bytes, endian: str, field_type: int, count: int, raw_val: bytes) -> tuple[float | int, ...]:
    if field_type not in _TIFF_TYPES:
        raise ValueError(f"Unsupported TIFF field type: {field_type}")
    fmt_char, unit_size = _TIFF_TYPES[field_type]
    total_bytes = unit_size * count
    if total_bytes <= 4:
        buf = raw_val[:total_bytes]
    else:
        offset = struct.unpack(endian + "I", raw_val)[0]
        end = offset + total_bytes
        if end > len(data):
            raise ValueError(f"TIFF tag payload at offset {offset}..{end} exceeds header length {len(data)}")
        buf = data[offset:end]
    if field_type == 5:
        vals = struct.unpack(f"{endian}{count * 2}I", buf)
        return tuple(vals[i] / vals[i + 1] if vals[i + 1] != 0 else 0.0 for i in range(0, len(vals), 2))
    if field_type == 2:
        return tuple(buf)
    return struct.unpack(f"{endian}{count}{fmt_char}", buf)


def parse_cog_header(data: bytes) -> CogHeader:
    """Parse a classic TIFF/GeoTIFF header containing float32 DEFLATE-tiled COG metadata."""
    if len(data) < 8:
        raise ValueError(f"TIFF header too short: {len(data)} bytes")
    byte_order = data[:2]
    if byte_order == b"II":
        endian = "<"
    elif byte_order == b"MM":
        endian = ">"
    else:
        raise ValueError(f"Invalid TIFF byte order marker: {byte_order!r}")

    magic, ifd_offset = struct.unpack(endian + "HI", data[2:8])
    if magic != _TIFF_MAGIC:
        raise ValueError(f"Expected classic TIFF magic 42, got {magic}")
    if ifd_offset + 2 > len(data):
        raise ValueError(f"IFD offset {ifd_offset} exceeds header length {len(data)}")

    num_entries = struct.unpack(endian + "H", data[ifd_offset : ifd_offset + 2])[0]
    tags: dict[int, tuple[float | int, ...]] = {}
    wanted = {
        _TAG_IMAGE_WIDTH,
        _TAG_IMAGE_LENGTH,
        _TAG_BITS_PER_SAMPLE,
        _TAG_COMPRESSION,
        _TAG_PREDICTOR,
        _TAG_TILE_WIDTH,
        _TAG_TILE_LENGTH,
        _TAG_TILE_OFFSETS,
        _TAG_TILE_BYTE_COUNTS,
        _TAG_SAMPLE_FORMAT,
        _TAG_MODEL_PIXEL_SCALE,
        _TAG_MODEL_TIEPOINT,
    }
    pos = ifd_offset + 2
    for _ in range(num_entries):
        if pos + 12 > len(data):
            raise ValueError("Truncated TIFF IFD entry")
        tag, field_type, count = struct.unpack(endian + "HHI", data[pos : pos + 8])
        raw_val = data[pos + 8 : pos + 12]
        if tag in wanted:
            tags[tag] = _read_tag_values(data, endian, field_type, count, raw_val)
        pos += 12

    required = {
        _TAG_IMAGE_WIDTH,
        _TAG_IMAGE_LENGTH,
        _TAG_BITS_PER_SAMPLE,
        _TAG_COMPRESSION,
        _TAG_TILE_WIDTH,
        _TAG_TILE_LENGTH,
        _TAG_TILE_OFFSETS,
        _TAG_TILE_BYTE_COUNTS,
        _TAG_MODEL_PIXEL_SCALE,
        _TAG_MODEL_TIEPOINT,
    }
    missing = sorted(required - tags.keys())
    if missing:
        raise ValueError(f"Missing required COG TIFF tags: {missing}")

    compression = int(tags[_TAG_COMPRESSION][0])
    predictor = int(tags.get(_TAG_PREDICTOR, (_PREDICTOR_NONE,))[0])
    bits_per_sample = int(tags[_TAG_BITS_PER_SAMPLE][0])
    sample_format = int(tags.get(_TAG_SAMPLE_FORMAT, (_SAMPLE_FORMAT_FLOAT,))[0])

    if compression != _COMPRESSION_DEFLATE:
        raise ValueError(f"Unsupported COG compression {compression}; expected DEFLATE (8)")
    if predictor not in (_PREDICTOR_NONE, _PREDICTOR_FLOAT):
        raise ValueError(f"Unsupported TIFF predictor {predictor}; expected 1 or 3")
    if bits_per_sample != 32 or sample_format != _SAMPLE_FORMAT_FLOAT:
        raise ValueError(
            f"Unsupported COG sample format: bits_per_sample={bits_per_sample}, sample_format={sample_format}"
        )

    scale = tags[_TAG_MODEL_PIXEL_SCALE]
    tiepoint = tags[_TAG_MODEL_TIEPOINT]
    if len(scale) < 2 or len(tiepoint) < 5:
        raise ValueError("Incomplete GeoTIFF scale/tiepoint tags")

    offsets = tuple(int(v) for v in tags[_TAG_TILE_OFFSETS])
    counts = tuple(int(v) for v in tags[_TAG_TILE_BYTE_COUNTS])
    if len(offsets) != len(counts):
        raise ValueError(f"Mismatched tile offset ({len(offsets)}) and byte count ({len(counts)}) lengths")

    return CogHeader(
        endian=endian,
        width=int(tags[_TAG_IMAGE_WIDTH][0]),
        height=int(tags[_TAG_IMAGE_LENGTH][0]),
        tile_width=int(tags[_TAG_TILE_WIDTH][0]),
        tile_height=int(tags[_TAG_TILE_LENGTH][0]),
        compression=compression,
        predictor=predictor,
        bits_per_sample=bits_per_sample,
        sample_format=sample_format,
        pixel_scale_x=float(scale[0]),
        pixel_scale_y=float(scale[1]),
        tiepoint_lon=float(tiepoint[3]),
        tiepoint_lat=float(tiepoint[4]),
        tile_offsets=offsets,
        tile_byte_counts=counts,
    )


def decode_cog_tile(raw_compressed: bytes, header: CogHeader) -> np.ndarray:
    """Decompress one DEFLATE float32 COG tile (with optional TIFF Predictor=3) into ``(tile_h, tile_w)``."""
    decomp = zlib.decompress(raw_compressed)
    expected = header.tile_width * header.tile_height * 4
    if len(decomp) != expected:
        raise ValueError(
            f"Decompressed tile length {len(decomp)} does not match {header.tile_width}x{header.tile_height}x4={expected}"
        )
    if header.predictor == _PREDICTOR_FLOAT:
        rows_u8 = np.frombuffer(decomp, dtype=np.uint8).reshape(header.tile_height, header.tile_width * 4)
        restored = np.cumsum(rows_u8, axis=1, dtype=np.uint8)
        # Adobe TIFF TN3 floating-point predictor stores byte planes in big-endian (MSB plane first).
        interleaved = np.ascontiguousarray(
            restored.reshape(header.tile_height, 4, header.tile_width).transpose(0, 2, 1)
        )
        return interleaved.view(">f4").reshape(header.tile_height, header.tile_width).astype(np.float64)
    dtype = np.dtype(header.endian + "f4")
    return np.frombuffer(decomp, dtype=dtype).reshape(header.tile_height, header.tile_width).astype(np.float64)


def _fetch_range(
    path: Path,
    client: Optional[httpx.Client],
    url: str,
    start: int,
    end_inclusive: int,
    *,
    offline: bool,
    pace_s: float,
) -> Optional[bytes]:
    """Read a cached HTTP Range chunk or fetch it; returns ``None`` on HTTP 404 (ocean tile)."""
    missing_marker = path.with_suffix(path.suffix + ".404")
    if path.exists():
        return path.read_bytes()
    if missing_marker.exists():
        return None
    if offline or client is None:
        raise FileNotFoundError(f"Cache miss in --offline mode: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    headers = {"Range": f"bytes={start}-{end_inclusive}"}
    for attempt in range(3):
        try:
            resp = client.get(url, headers=headers, timeout=30.0)
            if resp.status_code == 404:
                missing_marker.write_text("", encoding="utf-8")
                return None
            if resp.status_code == 429:
                time.sleep(5.0 * (attempt + 1))
                continue
            resp.raise_for_status()
            data = resp.content
            path.write_bytes(data)
            if pace_s > 0:
                time.sleep(pace_s)
            return data
        except httpx.HTTPError:
            if attempt == 2:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch range {start}-{end_inclusive} from {url}")


def _bilinear_in_tile(tile: np.ndarray, local_x: np.ndarray, local_y: np.ndarray) -> np.ndarray:
    th, tw = tile.shape
    x = np.clip(local_x, 0.0, float(tw - 1))
    y = np.clip(local_y, 0.0, float(th - 1))
    x0 = np.floor(x).astype(np.int64)
    y0 = np.floor(y).astype(np.int64)
    x1 = np.minimum(x0 + 1, tw - 1)
    y1 = np.minimum(y0 + 1, th - 1)
    fx = x - x0
    fy = y - y0
    v00 = tile[y0, x0]
    v01 = tile[y0, x1]
    v10 = tile[y1, x0]
    v11 = tile[y1, x1]
    top = v00 * (1.0 - fx) + v01 * fx
    bot = v10 * (1.0 - fx) + v11 * fx
    return top * (1.0 - fy) + bot * fy


def sample_glo30_grid(
    cache_dir: Path,
    lat_min: float,
    lon_min: float,
    lat_max: float,
    lon_max: float,
    width: int,
    height: int,
    client: Optional[httpx.Client],
    *,
    offline: bool = False,
    pace_s: float = 0.0,
    base_url: str = COPERNICUS_GLO30_BASE_URL,
) -> np.ndarray:
    """Sample ``COP-DEM-GLO-30-F`` onto a ``(height, width)`` EPSG:4326 grid (row 0 = ``lat_max``).

    Downloads only the COG header and overlapping internal tiles via HTTP Range requests, caching
    them under ``cache_dir / "glo30"``. Missing S3 tiles (HTTP 404 over open ocean) evaluate to
    ``0.0 m``. Pixel coordinates follow OGC WMS pixel-center convention matching ``fetch_wms_grid``.
    """
    if width < 1 or height < 1:
        raise ValueError(f"width and height must be >= 1, got {width}x{height}")
    if not (lat_min < lat_max and lon_min < lon_max):
        raise ValueError(f"Invalid bbox: ({lat_min}, {lon_min}, {lat_max}, {lon_max})")

    d_lat = (lat_max - lat_min) / float(height)
    d_lon = (lon_max - lon_min) / float(width)
    lats_1d = lat_max - (np.arange(height, dtype=np.float64) + 0.5) * d_lat
    lons_1d = lon_min + (np.arange(width, dtype=np.float64) + 0.5) * d_lon
    lon_grid, lat_grid = np.meshgrid(lons_1d, lats_1d)

    out = np.full((height, width), np.nan, dtype=np.float64)
    glo_cache = cache_dir / "glo30"

    lat_tile_min = math.floor(float(np.min(lat_grid)))
    lat_tile_max = math.floor(float(np.max(lat_grid)))
    lon_tile_min = math.floor(float(np.min(lon_grid)))
    lon_tile_max = math.floor(float(np.max(lon_grid)))

    for t_lat in range(lat_tile_min, lat_tile_max + 1):
        for t_lon in range(lon_tile_min, lon_tile_max + 1):
            cell_mask = (np.floor(lat_grid) == t_lat) & (np.floor(lon_grid) == t_lon)
            if not np.any(cell_mask):
                continue
            name = glo30_tile_name(t_lat, t_lon)
            url = glo30_tile_url(t_lat, t_lon, base_url=base_url)
            header_path = glo_cache / f"{name}_header.bin"
            header_bytes = _fetch_range(
                header_path,
                client,
                url,
                0,
                HEADER_RANGE_BYTES - 1,
                offline=offline,
                pace_s=pace_s,
            )
            if header_bytes is None:
                # Open-ocean 1x1 deg tiles are omitted from S3 -> sea level (0.0 m).
                out[cell_mask] = 0.0
                continue

            header = parse_cog_header(header_bytes)
            px = np.clip((lon_grid[cell_mask] - header.tiepoint_lon) / header.pixel_scale_x, 0.0, float(header.width - 1))
            py = np.clip((header.tiepoint_lat - lat_grid[cell_mask]) / header.pixel_scale_y, 0.0, float(header.height - 1))

            tile_col = np.floor(px / header.tile_width).astype(np.int64)
            tile_row = np.floor(py / header.tile_height).astype(np.int64)
            tile_col = np.clip(tile_col, 0, header.tiles_across - 1)
            tile_row = np.clip(tile_row, 0, header.tiles_down - 1)

            sampled = np.empty(px.shape, dtype=np.float64)
            pairs = sorted(set(zip(tile_row.tolist(), tile_col.tolist(), strict=True)))
            for tr, tc in pairs:
                sub = (tile_row == tr) & (tile_col == tc)
                tile_idx = tr * header.tiles_across + tc
                offset = header.tile_offsets[tile_idx]
                count = header.tile_byte_counts[tile_idx]
                if count <= 0:
                    sampled[sub] = 0.0
                    continue
                tile_path = glo_cache / f"{name}_t{tr}_{tc}.bin"
                raw_tile = _fetch_range(
                    tile_path,
                    client,
                    url,
                    offset,
                    offset + count - 1,
                    offline=offline,
                    pace_s=pace_s,
                )
                if raw_tile is None:
                    sampled[sub] = 0.0
                    continue
                tile_arr = decode_cog_tile(raw_tile, header)
                lx = px[sub] - float(tc * header.tile_width)
                ly = py[sub] - float(tr * header.tile_height)
                sampled[sub] = _bilinear_in_tile(tile_arr, lx, ly)

            out[cell_mask] = sampled

    return out


__all__ = [
    "COPERNICUS_GLO30_BASE_URL",
    "COPERNICUS_GLO30_LIABILITY",
    "COPERNICUS_GLO30_NOTICE",
    "COPERNICUS_GLO30_SOURCE",
    "CogHeader",
    "HEADER_RANGE_BYTES",
    "decode_cog_tile",
    "glo30_tile_name",
    "glo30_tile_url",
    "parse_cog_header",
    "sample_glo30_grid",
]
