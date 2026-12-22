"""Offline tests for ``app/services/terrain_horizon.py`` (ADR 0106)."""

from __future__ import annotations

import math

import astronomy
import numpy as np
import pytest

from app.services.terrain_horizon import (
    EARTH_RADIUS_M,
    HORIZON_BYTES,
    SECTORS_8,
    compute_horizon_profile,
    compute_slope_aspect_tpi,
    compute_svf,
    compute_sx_8sectors,
    decode_horizon_deg,
    encode_horizon_u8,
    horizon_at_azimuth,
    shadow_day_stats,
    solar_position_utc,
)


def _fmt_utc(minute: int | None) -> str:
    assert minute is not None
    return f"{minute // 60:02d}h{minute % 60:02d}"


def test_encode_decode_horizon_round_trip_and_size() -> None:
    angles = np.linspace(0.0, 90.0, HORIZON_BYTES)
    payload = encode_horizon_u8(angles)
    assert isinstance(payload, bytes)
    assert len(payload) == 180

    decoded = decode_horizon_deg(payload)
    assert decoded.shape == (180,)
    assert np.max(np.abs(decoded - angles)) <= 0.25 + 1e-9


def test_encode_decode_reject_bad_inputs() -> None:
    with pytest.raises(ValueError, match="length 180"):
        encode_horizon_u8(np.zeros(179))
    with pytest.raises(ValueError, match="non-finite"):
        encode_horizon_u8(np.array([np.nan] + [0.0] * 179))
    with pytest.raises(ValueError, match="180 bytes"):
        decode_horizon_deg(b"\x00" * 10)
    with pytest.raises(ValueError, match="maximum quantized"):
        decode_horizon_deg(bytes([181] + [0] * 179))


def test_horizon_at_azimuth_wraps_periodically() -> None:
    h = np.zeros(HORIZON_BYTES, dtype=np.float64)
    h[0] = 20.0  # North (0 deg)
    h[-1] = 10.0  # 358 deg
    assert horizon_at_azimuth(h, 0.0) == pytest.approx(20.0)
    assert horizon_at_azimuth(h, 360.0) == pytest.approx(20.0)
    assert horizon_at_azimuth(h, 359.0) == pytest.approx(15.0)
    assert horizon_at_azimuth(h, -1.0) == pytest.approx(15.0)


def test_flat_dem_produces_zero_horizon_and_unit_svf() -> None:
    dem = np.full((60, 60), 500.0, dtype=np.float64)
    az, h = compute_horizon_profile(dem, 30.0, 30.0, 15.0, z0=500.0)
    assert len(az) == HORIZON_BYTES
    assert np.allclose(h, 0.0)
    assert compute_svf(h) == pytest.approx(1.0)

    stats = compute_slope_aspect_tpi(dem, 30.0, 30.0, 15.0)
    assert stats.slope_deg == 0.0
    assert stats.exposure == "flat"
    assert stats.tpi_100m == 0.0
    assert stats.tpi_1km == 0.0

    sx = compute_sx_8sectors(dem, 30.0, 30.0, 15.0, 500.0)
    assert tuple(sx.keys()) == SECTORS_8
    assert all(val == 0.0 for val in sx.values())


def test_ridge_and_earth_curvature_geometry() -> None:
    dem_near = np.zeros((200, 200), dtype=np.float64)
    # Place a 300 m high ridge (3 px wide so sampling near 1000 m hits its flat crest) due East (90 deg)
    dem_near[:, 149:152] = 300.0
    az, h = compute_horizon_profile(dem_near, 100.0, 100.0, 20.0, z0=0.0)
    curv = (1000.0**2) / (2.0 * EARTH_RADIUS_M)
    expected_east = math.degrees(math.atan2(300.0 - curv, 1000.0))
    east_idx = int(np.where(az == 90.0)[0][0])
    west_idx = int(np.where(az == 270.0)[0][0])
    assert h[east_idx] == pytest.approx(expected_east, abs=0.35)
    assert h[west_idx] == pytest.approx(0.0)
    assert compute_svf(h) < 1.0

    # Far ridge at 15 km tests Earth curvature drop (~17.66 m at 15 km)
    dem_far = np.zeros((500, 500), dtype=np.float64)
    dem_far[61:64, :] = 1000.0  # centered 188 px north of (250, 250) at 80 m/px = 15,040 m
    _, h_far = compute_horizon_profile(
        np.zeros((20, 20), dtype=np.float64),
        10.0,
        10.0,
        20.0,
        z0=0.0,
        dem_far=dem_far,
        far_x=250.0,
        far_y=250.0,
        mpp_far=80.0,
    )
    far_d = 188.0 * 80.0
    curv_far = (far_d**2) / (2.0 * EARTH_RADIUS_M)
    expected_north = math.degrees(math.atan2(1000.0 - curv_far, far_d))
    assert h_far[0] == pytest.approx(expected_north, abs=0.2)
    assert h_far[0] < math.degrees(math.atan2(1000.0, far_d))


def test_slope_aspect_exposure_and_winstral_sx() -> None:
    yy, xx = np.mgrid[0:100, 0:100].astype(np.float64)
    # Rising toward the North (smaller y) -> downward slope faces South
    south_facing = (100.0 - yy) * 10.0
    stats = compute_slope_aspect_tpi(south_facing, 50.0, 50.0, 20.0)
    assert stats.exposure == "south"
    assert stats.slope_deg == pytest.approx(math.degrees(math.atan(0.5)), abs=0.1)

    sx = compute_sx_8sectors(south_facing, 50.0, 50.0, 20.0, float(south_facing[50, 50]))
    assert sx["N"] > 10.0  # sheltered from the North (upslope)
    assert sx["S"] < -10.0  # exposed to the South (downslope)

    north_facing = yy * 10.0
    assert compute_slope_aspect_tpi(north_facing, 50.0, 50.0, 20.0).exposure == "north"

    east_facing = (100.0 - xx) * 10.0
    assert compute_slope_aspect_tpi(east_facing, 50.0, 50.0, 20.0).exposure == "east_west"


def test_non_finite_dem_and_missing_far_params_fail_cleanly() -> None:
    bad = np.zeros((10, 10), dtype=np.float64)
    bad[5, 5] = np.nan
    with pytest.raises(ValueError, match="non-finite"):
        compute_horizon_profile(bad, 5.0, 5.0, 20.0, z0=0.0)
    with pytest.raises(ValueError, match="non-finite"):
        compute_slope_aspect_tpi(bad, 5.0, 5.0, 20.0)
    with pytest.raises(ValueError, match="far_x, far_y and mpp_far"):
        compute_horizon_profile(np.zeros((10, 10)), 5.0, 5.0, 20.0, z0=0.0, dem_far=np.zeros((10, 10)))


def test_shadow_day_stats_none_never_fabricates_flat_horizon() -> None:
    assert shadow_day_stats(45.9237, 6.8694, 355, None) is None


def test_shadow_day_stats_matches_chamonix_and_east_west_asymmetry() -> None:
    # Flat profile gives the almanac times at Chamonix on 21 Dec (doy 355): USNO 07:11-15:50 UTC (upper limb, refraction)
    flat = encode_horizon_u8(np.zeros(HORIZON_BYTES))
    s_flat = shadow_day_stats(45.9237, 6.8694, 355, flat)
    assert s_flat is not None
    assert _fmt_utc(s_flat.flat_sunrise_utc_min) == "07h11"
    assert _fmt_utc(s_flat.flat_sunset_utc_min) == "15h50"
    assert s_flat.lost_min == 0
    assert s_flat.lost_pct == 0.0

    # High eastern horizon (azimuth 100..160 deg) delays sunrise while leaving sunset unchanged
    east_wall = np.zeros(HORIZON_BYTES)
    east_wall[50:81] = 30.0
    s_east = shadow_day_stats(45.9237, 6.8694, 355, encode_horizon_u8(east_wall))
    assert s_east is not None
    assert s_east.topo_sunrise_utc_min is not None and s_east.flat_sunrise_utc_min is not None
    assert s_east.topo_sunrise_utc_min > s_east.flat_sunrise_utc_min + 120
    assert s_east.topo_sunset_utc_min == s_east.flat_sunset_utc_min
    assert s_east.lost_min > 120

    # Polar night gives lost_pct=None instead of dividing by zero
    s_polar = shadow_day_stats(78.22, 15.63, 355, flat)
    assert s_polar is not None
    assert s_polar.flat_hours == 0.0
    assert s_polar.lost_pct is None


def test_solar_position_agrees_with_astronomy_engine_at_solar_noon() -> None:
    lat, lon, doy = 45.9237, 6.8694, 172  # 21 June 2026
    mins = np.array([690.0, 720.0, 750.0])  # around 11:30-12:30 UTC
    elev, az = solar_position_utc(lat, lon, doy, mins)
    observer = astronomy.Observer(lat, lon, 0.0)
    for m, e, a in zip(mins, elev, az, strict=True):
        hour = int(m // 60)
        minute = int(m % 60)
        t = astronomy.Time.Make(2026, 6, 21, hour, minute, 0)
        eq = astronomy.Equator(astronomy.Body.Sun, t, observer, True, True)
        hor = astronomy.Horizon(t, observer, eq.ra, eq.dec, astronomy.Refraction.Airless)
        assert e == pytest.approx(hor.altitude, abs=0.3)
        diff = ((a - hor.azimuth) + 180.0) % 360.0 - 180.0
        assert abs(diff) < 1.0


def test_tpi_ignores_no_disc_that_holds_nodata() -> None:
    # A third of the grid is nodata (the builder writes -1e6 there): its mean is no position index.
    dem = np.full((240, 240), 500.0, dtype=np.float64)
    dem[:, :80] = -1_000_000.0
    stats = compute_slope_aspect_tpi(dem, 120.0, 120.0, 10.0)
    assert stats.tpi_100m == 0.0
    assert stats.tpi_1km is None
