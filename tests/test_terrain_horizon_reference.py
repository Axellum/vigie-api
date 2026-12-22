"""Terrain sunshine against references computed outside the module (ADR 0106, amendment of 2026-12-22).

The Sun comes from the US Naval Observatory and the relief from IGN RGE ALTI line profiles, both read on 2026-12-22 and
worked by hand in ``docs/measurements/chamonix-sunset-reference-2026-12.md``. Nothing here calls the network.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from app.services.terrain_horizon import (
    HORIZON_BYTES,
    apparent_upper_limb_deg,
    compute_horizon_profile,
    compute_sx_8sectors,
    encode_horizon_u8,
    shadow_day_stats,
)

CHAMONIX = (45.9237, 6.8694)
DOY_2026_12_21 = 355
DOY_2026_06_21 = 172

# USNO rstt/oneday for 45.9237 N, 6.8694 E, tz=0 (upper limb, standard refraction), in UTC minutes.
USNO_FLAT = {
    DOY_2026_12_21: (7 * 60 + 11, 15 * 60 + 50),
    DOY_2026_06_21: (3 * 60 + 42, 19 * 60 + 27),
}

# IGN RGE ALTI elevationLine profiles from Chamonix centre, horizon angle (deg) per azimuth 220..250 (measurement note, part 2).
IGN_HAND_HORIZON = {
    220: 8.28,
    222: 7.30,
    224: 7.16,
    226: 7.11,
    228: 6.51,
    230: 5.40,
    232: 4.75,
    234: 4.47,
    236: 4.22,
    238: 3.57,
    240: 4.21,
    242: 5.65,
    244: 6.33,
    246: 7.85,
    248: 9.09,
    250: 10.33,
}
# Crossing of the upper limb over that ridge, by hand from USNO hc/zn (measurement note, part 3): 14:55.2 UTC.
HAND_TOPO_SUNSET_UTC_MIN = 14 * 60 + 55


def _hand_payload() -> bytes:
    horizon = np.zeros(HORIZON_BYTES)
    for az, deg in IGN_HAND_HORIZON.items():
        horizon[az // 2] = deg
    return encode_horizon_u8(horizon)


@pytest.mark.parametrize("doy", [DOY_2026_12_21, DOY_2026_06_21])
def test_flat_sunrise_and_sunset_match_the_usno_within_a_minute(doy: int) -> None:
    stats = shadow_day_stats(*CHAMONIX, doy, encode_horizon_u8(np.zeros(HORIZON_BYTES)))
    assert stats is not None
    rise, set_ = USNO_FLAT[doy]
    # The module gives the first and last lit minute; the USNO rounds the event to the nearest minute.
    assert abs(stats.flat_sunrise_utc_min - rise) <= 1
    assert abs(stats.flat_sunset_utc_min - set_) <= 1
    assert stats.topo_sunrise_utc_min == stats.flat_sunrise_utc_min
    assert stats.topo_sunset_utc_min == stats.flat_sunset_utc_min


def test_chamonix_sunset_behind_the_ign_ridge_matches_the_hand_calculation() -> None:
    stats = shadow_day_stats(*CHAMONIX, DOY_2026_12_21, _hand_payload())
    assert stats is not None
    assert stats.topo_sunset_utc_min is not None
    # 14:55 by hand; the centre of the Sun without refraction (the rule before 2026-12-22) set it at 14:51.
    assert abs(stats.topo_sunset_utc_min - HAND_TOPO_SUNSET_UTC_MIN) <= 1


def test_the_upper_limb_sits_on_a_flat_horizon_at_the_almanac_depression() -> None:
    # Almanacs set the Sun when its centre is 50 arcmin below the horizon (34' refraction + 16' semi-diameter).
    assert apparent_upper_limb_deg(-50.0 / 60.0) == pytest.approx(0.0, abs=0.06)
    # Higher up, refraction shrinks: about 0.12 degrees at 7 degrees (USNO's correction at 14:50 is 0.123).
    assert apparent_upper_limb_deg(7.231309) - 7.231309 - 16.0 / 60.0 == pytest.approx(0.12, abs=0.01)


def test_an_observer_taken_from_another_dem_is_refused() -> None:
    # The Chamonix prototype: point altitude 1035.7 m (IGN) against a surface 1041.2 m high (Terrarium) under the point.
    surface = np.full((400, 400), 1041.2)
    with pytest.raises(ValueError, match="same DEM"):
        compute_horizon_profile(surface, 200.0, 200.0, 10.0, z0=1035.7)
    with pytest.raises(ValueError, match="same DEM"):
        compute_sx_8sectors(surface, 200.0, 200.0, 10.0, 1035.7)
    # What that mistake produced: a phantom wall of atan(5.5 / 25) = 12.4 degrees all around, from the first ring.
    phantom = math.degrees(math.atan2(1041.2 - 1035.7, 25.0))
    assert phantom > 12.0
    # On its own grid the observer sees a flat horizon.
    _, horizon = compute_horizon_profile(surface, 200.0, 200.0, 10.0)
    assert np.allclose(horizon, 0.0)
    _, within = compute_horizon_profile(surface, 200.0, 200.0, 10.0, z0=1040.5)
    assert float(np.max(within)) < 1.7  # 0.7 m under the grid: atan(0.7 / 25)


def test_an_eye_above_the_ground_lowers_the_horizon() -> None:
    dem = np.zeros((300, 300))
    dem[:, 200:203] = 100.0  # a 100 m ridge 500 m to the East
    _, ground = compute_horizon_profile(dem, 150.0, 150.0, 10.0)
    _, eye = compute_horizon_profile(dem, 150.0, 150.0, 10.0, observer_height_m=20.0)
    assert ground[45] == pytest.approx(math.degrees(math.atan2(100.0, 500.0)), abs=0.3)
    assert eye[45] == pytest.approx(math.degrees(math.atan2(80.0, 500.0)), abs=0.3)
    with pytest.raises(ValueError, match="observer_height_m"):
        compute_horizon_profile(dem, 150.0, 150.0, 10.0, observer_height_m=-1.0)
