"""Offline unit tests for ``tools/build_seabed_profiles.py``: the projection, the archive of a tile, the profiles, the bar and the
steps. Nothing is downloaded: the grids are made here."""

from __future__ import annotations

import math

import numpy as np

from tools import build_seabed_profiles as sp


def test_lambert93_origin_is_the_false_origin() -> None:
    x, y = sp.lambert93(46.5, 3.0)
    assert abs(x - 700000.0) < 0.01 and abs(y - 6600000.0) < 0.01


def test_lambert93_of_capbreton_falls_in_the_tile_the_shom_gave() -> None:
    # The Shom's own grid of archives put this spot in 0340_6295 (read on 2026-12-14).
    tile = sp.tile_of(*sp.lambert93(43.6517, -1.4460))
    assert tile == (341000, 6293000)
    assert sp.archive_of(tile) == "0340_6295"


def test_archive_of_uses_west_and_north_edges_in_km() -> None:
    assert sp.archive_of((341000, 6294000)) == "0340_6295"
    assert sp.archive_of((341000, 6295000)) == "0340_6300"
    assert sp.archive_of((361000, 6381000)) == "0360_6385"
    assert sp.archive_of((344000, 6290000)) == "0340_6295"


def test_profile_points_run_to_the_sea_and_are_parallel() -> None:
    lines = sp.profile_points(43.6517, -1.4460, 264)
    assert len(lines) == len(sp.OFFSETS_M)
    assert all(len(line) == (sp.TO_M - sp.FROM_M) // sp.STEP_M + 1 for line in lines)
    centre = lines[2]
    d_first = math.hypot(centre[0][0] - centre[20][0], centre[0][1] - centre[20][1])
    d_last = math.hypot(centre[-1][0] - centre[20][0], centre[-1][1] - centre[20][1])
    assert abs(d_first - 100) < 1 and abs(d_last - 500) < 1
    # a facing of 264 degrees points to the west: x decreases offshore
    assert centre[-1][0] < centre[20][0]
    # the neighbour profile is 75 m away along the beach
    assert abs(math.hypot(lines[3][20][0] - centre[20][0], lines[3][20][1] - centre[20][1]) - 75) < 0.5


def test_height_reads_the_nearest_cell_and_keeps_missing_values_missing() -> None:
    grid = np.full((sp.TILE, sp.TILE), np.nan, dtype=np.float32)
    grid[sp.TILE - 1 - 10, 20] = 3.25  # y = 6290010.x, x = 340020.x
    tiles = {(340000, 6290000): grid}
    assert sp.height(tiles, 340020.4, 6290010.4) == 3.25
    assert sp.height(tiles, 340021.4, 6290010.4) is None
    assert sp.height(tiles, 350000.0, 6290010.4) is None  # no such tile
    assert sp.profiles_of([[(340020.4, 6290010.4), (340021.4, 6290010.4)]], tiles) == [[32, None]]


def _profile(fn) -> list[int]:
    return [int(round(fn(u) * 10)) for u in range(sp.FROM_M, sp.TO_M + 1, sp.STEP_M)]


def test_bar_is_found_and_a_step_is_not_a_bar() -> None:
    def beach(u: float) -> float:
        return max(5.0 - u * 0.05, -6.0)  # a regular slope

    def with_bar(u: float) -> float:
        return beach(u) + (0.7 * math.exp(-((u - 250) / 25) ** 2) if u > 0 else 0.0)

    bar = sp.bar_of(_profile(with_bar))
    assert bar is not None and 0.5 <= bar["amplitude_m"] <= 0.8 and abs(bar["crest_m"] - 250) <= 10

    def with_step(u: float) -> float:
        return beach(u) + (1.4 if 190 <= u < 215 else 0.0)

    assert sp.has_step(_profile(with_step))
    assert sp.bar_of(_profile(with_step)) is None
    assert sp.bar_of(_profile(beach)) is None


def test_indicators_of_a_regular_beach() -> None:
    def beach(u: float) -> float:
        return max(3.0 - u * 0.05, -6.0)  # 5 % slope, shoreline at 60 m

    profiles = [_profile(beach)] * 5
    derived = sp.indicators_of(profiles)
    assert abs(derived["shoreline_m"] - 60) <= 3
    assert abs(derived["upper_slope_pct"] - 5.0) <= 0.3
    assert abs(derived["distance_to_minus5_m"] - 160) <= 3
    assert derived["profiles_with_bar"] == 0 and derived["profiles_with_step"] == 0 and derived["missing_values"] == 0


def test_gaps_are_counted_and_never_filled() -> None:
    values: list[int | None] = list(_profile(lambda u: -1.0))
    values[40:70] = [None] * 30
    derived = sp.indicators_of([values] * 5)
    assert derived["missing_values"] == 150 and derived["profiles_complete"] == 0


def test_a_drop_farther_out_does_not_hide_a_bar() -> None:
    def beach(u: float) -> float:
        return max(5.0 - u * 0.05, -4.0)

    def bar_then_drop(u: float) -> float:
        bar = 0.7 * math.exp(-((u - 200) / 25) ** 2) if u > 0 else 0.0
        return beach(u) + bar - (1.0 if u >= 330 else 0.0)  # a 1 m drop 130 m beyond the crest

    values = _profile(bar_then_drop)
    assert sp.has_step(values)
    bar = sp.bar_of(values)
    assert bar is not None and abs(bar["crest_m"] - 200) <= 10


# --- the bundled file -------------------------------------------------------------------------------------------------


def _bundled() -> dict:  # type: ignore[type-arg]
    import gzip
    import json

    return json.loads(gzip.decompress(sp.OUTPUT.read_bytes()))


def test_the_bundled_profiles_are_those_of_known_spots_with_the_credit() -> None:
    import json

    data = _bundled()
    ids = {s["id"] for s in json.loads(sp.SPOTS.read_text(encoding="utf-8"))["spots"]}
    assert data["attribution"] == sp.CREDIT and data["not_for_navigation"] is True
    assert "IGN69" in data["vertical_reference"] and data["survey"].startswith("2020-2022")
    assert len(data["spots"]) == 145 and set(data["spots"]) <= ids
    from app.attribution import CREDITS

    assert CREDITS["shom_ign_litto3d"].text.startswith(sp.CREDIT)


def test_each_bundled_spot_has_five_profiles_of_the_right_length_and_sane_heights() -> None:
    data = _bundled()
    length = (sp.TO_M - sp.FROM_M) // sp.STEP_M + 1
    assert data["profile"]["offsets_m"] == list(sp.OFFSETS_M)
    for sid, spot in data["spots"].items():
        assert len(spot["profiles"]) == len(sp.OFFSETS_M), sid
        for row in spot["profiles"]:
            assert len(row) == length, sid
            assert all(v is None or -400 <= v <= 1500 for v in row), sid  # -40 m to +150 m above IGN69, in decimetres
        assert spot["derived"]["missing_values"] == sum(v is None for row in spot["profiles"] for v in row), sid


def test_the_bundled_derived_values_are_what_the_code_works_out_from_the_profiles() -> None:
    data = _bundled()
    for sid in ("capbreton-plage-centrale", "biscarrosse-plage-plage-centrale", "soorts-hossegor-plage-de-la-graviere"):
        assert data["spots"][sid]["derived"] == sp.indicators_of(data["spots"][sid]["profiles"]), sid


def test_the_notice_names_the_licence_and_the_survey_years() -> None:
    notice = (sp.REPO_ROOT / "app" / "data" / "surf-seabed-profiles.NOTICE.md").read_text(encoding="utf-8")
    for needle in ("Licence Ouverte", sp.CREDIT, "IGN69", "2020", "2022", "navigation"):
        assert needle in notice, needle
