"""Offline tests for ``tools/build_horizon_profiles.py`` (ADR 0106)."""

from __future__ import annotations

import base64
import json
import math
from pathlib import Path

import numpy as np
import pytest

from app.services.terrain_horizon import HORIZON_BYTES, decode_horizon_deg
from tools.build_horizon_profiles import (
    DEFAULT_FAR_RADIUS_M,
    DEFAULT_NEAR_RADIUS_M,
    NODATA_SENTINEL_M,
    _cache_read_or_fetch,
    bbox_for_radius_m,
    build_site_profile,
    main,
    mask_nodata,
    parse_bil32,
    wms_cache_name,
)


def test_bbox_for_radius_m_uses_wms130_axis_order_and_cos_lat() -> None:
    lat_min, lon_min, lat_max, lon_max, mpp = bbox_for_radius_m(45.0, 6.0, 1000.0, grid_size=200)
    assert lat_min < 45.0 < lat_max
    assert lon_min < 6.0 < lon_max
    assert mpp == pytest.approx(10.0)
    # At 45 deg latitude, 1 deg longitude is ~cos(45) of 1 deg latitude -> delta_lon > delta_lat
    d_lat = lat_max - lat_min
    d_lon = lon_max - lon_min
    assert d_lon == pytest.approx(d_lat / math.cos(math.radians(45.0)), rel=1e-4)

    with pytest.raises(ValueError, match="radius_m"):
        bbox_for_radius_m(45.0, 6.0, 0.0)


def test_parse_bil32_validates_length_and_endianness() -> None:
    arr = np.arange(16, dtype="<f4").reshape(4, 4)
    parsed = parse_bil32(arr.tobytes(), 4, 4)
    assert parsed.shape == (4, 4)
    assert parsed.dtype == np.float64
    assert np.allclose(parsed, arr)

    with pytest.raises(ValueError, match="Expected 64 bytes"):
        parse_bil32(b"\x00" * 12, 4, 4)


def test_mask_nodata_replaces_bad_cells_and_rejects_center_nodata() -> None:
    grid = np.full((10, 10), 500.0, dtype=np.float64)
    grid[0, 0] = -99999.0
    grid[0, 1] = np.nan
    cleaned, pct = mask_nodata(grid, center_px=(5, 5))
    assert cleaned[0, 0] == NODATA_SENTINEL_M
    assert cleaned[0, 1] == NODATA_SENTINEL_M
    assert cleaned[5, 5] == 500.0
    assert pct == pytest.approx(2.0)

    grid[5, 5] = -99999.0
    with pytest.raises(ValueError, match="center pixel"):
        mask_nodata(grid, center_px=(5, 5))


def test_build_site_profile_encodes_180_bytes_and_flags_incomplete_far() -> None:
    near = np.full((61, 61), 1000.0, dtype=np.float64)
    far = np.full((61, 61), 1000.0, dtype=np.float64)
    far[0:5, :] = -99999.0  # simulate cross-border nodata
    rec = build_site_profile("demo", 45.9237, 6.8694, near, 15.0, far, 100.0, z0=1000.0)
    assert rec["source"] == "ign_rge_alti"
    assert rec["far_fill_source"] is None
    assert rec["far_filled_pct"] == 0.0
    assert rec["attribution"] == ["IGN RGE ALTI (Licence Ouverte 2.0)"]
    assert rec["payload_bytes"] == HORIZON_BYTES
    assert rec["far_incomplete"] is True
    assert rec["nodata_far_pct"] > 0.0
    assert rec["nodata_near_pct"] == 0.0
    decoded = decode_horizon_deg(base64.b64decode(rec["horizon_b64"]))
    assert decoded.shape == (HORIZON_BYTES,)
    assert np.allclose(decoded, 0.0)
    assert rec["svf"] == pytest.approx(1.0)
    assert rec["dec21"] is not None and rec["jun21"] is not None


def test_build_site_profile_fills_only_far_nodata_and_attaches_notice() -> None:
    near = np.full((61, 61), 1000.0, dtype=np.float64)
    far = np.full((61, 61), 1000.0, dtype=np.float64)
    far[0:6, :] = -99999.0
    # Supply a fill grid with a ridge in the nodata band AND a huge fake wall inside valid IGN pixels
    fill = np.full((61, 61), 9999.0, dtype=np.float64)
    fill[0:6, :] = 1500.0
    rec = build_site_profile(
        "border",
        45.9237,
        6.8694,
        near,
        15.0,
        far,
        100.0,
        z0=1000.0,
        dem_far_fill=fill,
        far_fill_source="copernicus_dem_glo30_f",
    )
    assert rec["far_fill_source"] == "copernicus_dem_glo30_f"
    assert rec["far_filled_pct"] == pytest.approx(round(100.0 * 6 / 61, 2))
    assert rec["nodata_far_pct"] == 0.0
    assert rec["far_incomplete"] is False
    # Valid IGN pixels must not have been overwritten by 9999.0 m -> max horizon stays realistic (< 20 deg)
    assert rec["horizon_max_deg"] < 20.0
    assert any("WorldDEM-30" in line and "DLR" in line for line in rec["attribution"])

    # When far has no nodata, fill must stay unused (far_fill_source=None, no extra attribution)
    far_complete = np.full((61, 61), 1000.0, dtype=np.float64)
    rec_clean = build_site_profile(
        "inland",
        48.8217,
        2.3378,
        near,
        15.0,
        far_complete,
        100.0,
        z0=1000.0,
        dem_far_fill=fill,
        far_fill_source="copernicus_dem_glo30_f",
    )
    assert rec_clean["far_fill_source"] is None
    assert rec_clean["far_filled_pct"] == 0.0
    assert rec_clean["attribution"] == ["IGN RGE ALTI (Licence Ouverte 2.0)"]


def test_cli_offline_round_trip(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    grid_size = 32
    dem = np.full((grid_size, grid_size), 250.0, dtype="<f4")
    lat, lon = 48.8217, 2.3378
    (cache / f"testsite_{lat:.5f}_{lon:.5f}_alti.json").write_text(json.dumps({"elevations": [250.5]}), encoding="utf-8")
    near_name = wms_cache_name("testsite", "near", lat, lon, DEFAULT_NEAR_RADIUS_M, grid_size)
    far_name = wms_cache_name("testsite", "far", lat, lon, DEFAULT_FAR_RADIUS_M, grid_size)
    (cache / near_name).write_bytes(dem.tobytes())
    (cache / far_name).write_bytes(dem.tobytes())

    out_file = tmp_path / "profiles.json"
    rc = main([
        "--cache-dir", str(cache),
        "--out", str(out_file),
        "--site", "testsite:48.8217:2.3378",
        "--grid-size", str(grid_size),
        "--offline",
    ])
    assert rc == 0
    rows = json.loads(out_file.read_text(encoding="utf-8"))
    assert len(rows) == 1
    assert rows[0]["id"] == "testsite"
    assert rows[0]["alt_ign_point_m"] == pytest.approx(250.5)
    assert rows[0]["far_incomplete"] is False
    assert rows[0]["payload_bytes"] == HORIZON_BYTES


def test_observer_far_below_the_near_grid_takes_the_grid_centre() -> None:
    # 2 m below a flat grid, the first ring at 25 m would show atan(2 / 25) = 4.6 degrees of fake horizon.
    near = np.full((64, 64), 500.0)
    far = np.full((64, 64), 500.0)
    rec = build_site_profile("flat", 45.0, 6.0, near, 15.0, far, 100.0, z0=498.0)
    assert rec["z0_gap_m"] == pytest.approx(-2.0)
    assert rec["z0_source"] == "near_grid_center"
    assert rec["horizon_max_deg"] == 0.0
    close = build_site_profile("flat", 45.0, 6.0, near, 15.0, far, 100.0, z0=500.4)
    assert close["z0_source"] == "ign_point"


def test_a_grid_name_carries_the_place_and_the_radius() -> None:
    a = wms_cache_name("site", "near", 45.0, 6.0, 2600.0, 512)
    assert a != wms_cache_name("site", "near", 45.0, 6.0, 1300.0, 512)
    assert a != wms_cache_name("site", "near", 45.001, 6.0, 2600.0, 512)


class _Answer:
    status_code = 200

    def __init__(self, content: bytes) -> None:
        self.content = content

    def raise_for_status(self) -> None:
        return None


class _Client:
    def __init__(self, content: bytes) -> None:
        self.content = content

    def get(self, url: str, params: dict[str, str], timeout: float) -> _Answer:
        return _Answer(self.content)


def test_a_service_error_sent_with_a_200_is_never_cached(tmp_path: Path) -> None:
    path = tmp_path / "grid.bil32"
    error = b"<ServiceExceptionReport>no</ServiceExceptionReport>"
    with pytest.raises(ValueError):
        _cache_read_or_fetch(
            path, _Client(error), "https://example.invalid", {}, offline=False, pace_s=0.0,
            validate=lambda data: parse_bil32(data, 4, 4),
        )
    assert not path.exists()
    good = np.zeros((4, 4), dtype="<f4").tobytes()
    data = _cache_read_or_fetch(
        path, _Client(good), "https://example.invalid", {}, offline=False, pace_s=0.0,
        validate=lambda data: parse_bil32(data, 4, 4),
    )
    assert data == good and path.read_bytes() == good
    assert not (tmp_path / "grid.bil32.part").exists()
