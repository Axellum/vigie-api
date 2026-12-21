"""Offline tests for ``tools/copernicus_cog.py`` (ADR 0106)."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

from tools.copernicus_cog import (
    COPERNICUS_GLO30_BASE_URL,
    CogHeader,
    decode_cog_tile,
    glo30_tile_name,
    glo30_tile_url,
    parse_cog_header,
    sample_glo30_grid,
)


def _encode_predictor3_tile(arr: np.ndarray) -> bytes:
    """Encode a float32 2D array into DEFLATE-compressed TIFF Predictor=3 tile bytes."""
    be_u8 = np.ascontiguousarray(arr, dtype=">f4").view(np.uint8).reshape(arr.shape[0], arr.shape[1], 4)
    planes = be_u8.transpose(0, 2, 1).reshape(arr.shape[0], arr.shape[1] * 4)
    diff = np.empty_like(planes)
    diff[:, 0] = planes[:, 0]
    diff[:, 1:] = (planes[:, 1:].astype(np.int16) - planes[:, :-1].astype(np.int16)).astype(np.uint8)
    return zlib.compress(diff.tobytes())


def _build_synthetic_cog_bytes(
    width: int,
    height: int,
    tile_w: int,
    tile_h: int,
    data_arr: np.ndarray,
    *,
    tie_lon: float,
    tie_lat: float,
    scale_x: float,
    scale_y: float,
    predictor: int = 3,
) -> tuple[bytes, dict[tuple[int, int], bytes]]:
    """Build a minimal little-endian float32 DEFLATE-tiled GeoTIFF header plus tile blobs."""
    tiles_across = (width + tile_w - 1) // tile_w
    tiles_down = (height + tile_h - 1) // tile_h
    tile_blobs: dict[tuple[int, int], bytes] = {}
    tile_counts: list[int] = []
    tile_offsets: list[int] = []
    running_off = 4096
    for tr in range(tiles_down):
        for tc in range(tiles_across):
            sub = np.zeros((tile_h, tile_w), dtype=">f4")
            src = data_arr[tr * tile_h : (tr + 1) * tile_h, tc * tile_w : (tc + 1) * tile_w]
            sub[: src.shape[0], : src.shape[1]] = src
            blob = _encode_predictor3_tile(sub) if predictor == 3 else zlib.compress(sub.astype("<f4").tobytes())
            tile_blobs[(tr, tc)] = blob
            tile_offsets.append(running_off)
            tile_counts.append(len(blob))
            running_off += len(blob)

    n_tiles = len(tile_offsets)
    # Place extra tag data right after IFD0 (8 + 2 + 12*12 + 4 = 158 bytes -> start at 256)
    entries: list[tuple[int, int, int, bytes]] = []
    extra = bytearray()
    extra_base = 256

    def put_extra(raw: bytes) -> int:
        off = extra_base + len(extra)
        extra.extend(raw)
        return off

    def inline_u32(val: int) -> bytes:
        return struct.pack("<I", val)

    def inline_u16(val: int) -> bytes:
        return struct.pack("<HH", val, 0)

    def array_u32(vals: list[int]) -> bytes:
        if len(vals) == 1:
            return inline_u32(vals[0])
        off = put_extra(struct.pack(f"<{len(vals)}I", *vals))
        return struct.pack("<I", off)

    entries.append((256, 4, 1, inline_u32(width)))
    entries.append((257, 4, 1, inline_u32(height)))
    entries.append((258, 3, 1, inline_u16(32)))
    entries.append((259, 3, 1, inline_u16(8)))
    entries.append((317, 3, 1, inline_u16(predictor)))
    entries.append((322, 4, 1, inline_u32(tile_w)))
    entries.append((323, 4, 1, inline_u32(tile_h)))
    entries.append((324, 4, n_tiles, array_u32(tile_offsets)))
    entries.append((325, 4, n_tiles, array_u32(tile_counts)))
    entries.append((339, 3, 1, inline_u16(3)))
    scale_off = put_extra(struct.pack("<3d", scale_x, scale_y, 0.0))
    entries.append((33550, 12, 3, struct.pack("<I", scale_off)))
    tie_off = put_extra(struct.pack("<6d", 0.0, 0.0, 0.0, tie_lon, tie_lat, 0.0))
    entries.append((33922, 12, 6, struct.pack("<I", tie_off)))

    buf = bytearray(extra_base + len(extra))
    buf[0:8] = struct.pack("<2sHI", b"II", 42, 8)
    buf[8:10] = struct.pack("<H", len(entries))
    pos = 10
    for tag, ftype, count, val_bytes in entries:
        buf[pos : pos + 12] = struct.pack("<HHI", tag, ftype, count) + val_bytes
        pos += 12
    buf[pos : pos + 4] = struct.pack("<I", 0)
    buf[extra_base : extra_base + len(extra)] = extra
    return bytes(buf), tile_blobs


def test_glo30_tile_name_and_url_hemispheres() -> None:
    assert glo30_tile_name(45, 6) == "Copernicus_DSM_COG_10_N45_00_E006_00_DEM"
    assert glo30_tile_name(-1, -5) == "Copernicus_DSM_COG_10_S01_00_W005_00_DEM"
    url = glo30_tile_url(45, 6)
    assert url == (
        f"{COPERNICUS_GLO30_BASE_URL}/"
        "Copernicus_DSM_COG_10_N45_00_E006_00_DEM/"
        "Copernicus_DSM_COG_10_N45_00_E006_00_DEM.tif"
    )


def test_parse_cog_header_and_decode_predictor3_and_none() -> None:
    arr = np.linspace(100.25, 4800.75, 16, dtype=np.float32).reshape(4, 4)
    hdr_bytes, tiles = _build_synthetic_cog_bytes(
        4, 4, 2, 2, arr, tie_lon=6.0, tie_lat=46.0, scale_x=0.25, scale_y=0.25, predictor=3
    )
    header = parse_cog_header(hdr_bytes)
    assert isinstance(header, CogHeader)
    assert header.width == 4 and header.height == 4
    assert header.tiles_across == 2 and header.tiles_down == 2
    assert header.predictor == 3
    decoded_tl = decode_cog_tile(tiles[(0, 0)], header)
    decoded_br = decode_cog_tile(tiles[(1, 1)], header)
    assert np.allclose(decoded_tl, arr[0:2, 0:2], rtol=1e-6)
    assert np.allclose(decoded_br, arr[2:4, 2:4], rtol=1e-6)

    hdr_none, tiles_none = _build_synthetic_cog_bytes(
        4, 4, 4, 4, arr, tie_lon=6.0, tie_lat=46.0, scale_x=0.25, scale_y=0.25, predictor=1
    )
    decoded_none = decode_cog_tile(tiles_none[(0, 0)], parse_cog_header(hdr_none))
    assert np.allclose(decoded_none, arr, rtol=1e-6)


def test_parse_cog_header_rejects_invalid_format() -> None:
    with pytest.raises(ValueError, match="byte order"):
        parse_cog_header(b"XX\x2a\x00\x08\x00\x00\x00")
    with pytest.raises(ValueError, match="magic 42"):
        parse_cog_header(b"II\x2b\x00\x08\x00\x00\x00")


def test_sample_glo30_grid_offline_and_ocean_404(tmp_path: Path) -> None:
    glo_dir = tmp_path / "glo30"
    glo_dir.mkdir()

    # Land tile N45 E006: constant linear ramp north->south from 2000 m to 1000 m
    arr = np.repeat(np.linspace(2000.0, 1000.0, 4, dtype=np.float32)[:, None], 4, axis=1)
    hdr_bytes, tiles = _build_synthetic_cog_bytes(
        4, 4, 2, 2, arr, tie_lon=6.0, tie_lat=46.0, scale_x=0.25, scale_y=0.25, predictor=3
    )
    land_stem = glo30_tile_name(45, 6)
    (glo_dir / f"{land_stem}_header.bin").write_bytes(hdr_bytes)
    for (tr, tc), blob in tiles.items():
        (glo_dir / f"{land_stem}_t{tr}_{tc}.bin").write_bytes(blob)

    # Ocean tile N45 E007 marked as HTTP 404
    ocean_stem = glo30_tile_name(45, 7)
    (glo_dir / f"{ocean_stem}_header.bin.404").write_text("", encoding="utf-8")

    # Query bbox spanning [45.0, 46.0] x [6.5, 7.5] -> left half land, right half ocean (0.0 m)
    grid = sample_glo30_grid(tmp_path, 45.0, 6.5, 46.0, 7.5, 4, 4, None, offline=True)
    assert grid.shape == (4, 4)
    assert np.all(np.isfinite(grid))
    # Row 0 (northernmost) on land must be higher than row 3 (southernmost)
    assert grid[0, 0] > grid[3, 0]
    assert grid[0, 0] == pytest.approx(1875.0, abs=150.0)
    # Ocean columns (lon >= 7.0) must be exactly 0.0 m
    assert np.allclose(grid[:, 2:], 0.0)
