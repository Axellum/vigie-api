"""The path of the moon in the sky style (`forecast_style: sky`, asked on 2026-12-13; sketch B, "moonlight"): from its rise to its
set an arc as the sun's, filled with the moonlight to expect, the disc at the top in its phase and lit on the side seen from the
place; its rise and set to the minute over the hours. From the passes the API computes (`moon.passes` of `/v1/point`); nothing
without them.

The answer recorded at Lorient on 2026-12-11 at 08:15 (UTC+1) has no `moon` yet: the passes below were computed for its place by
the API's `app/services/moon.py` (astronomy-engine), as the answer gives them now.
"""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from .test_card_forecast_style import strip
from .test_card_season import text
from .test_card_sky_style import LORIENT, home

pytestmark = pytest.mark.skipif(LORIENT is None, reason="no recorded answer")

# Lorient (47.75 N, 3.37 W), the passes of 2026-12-10 to 2026-12-14 (UTC epoch seconds): a waxing crescent, lit on the right.
PASSES = [
    {"rise_utc": 1796894990, "transit_utc": 1796908732, "set_utc": 1796922628, "altitude_deg": 14.4, "illuminated": 0.022, "waxing": True, "bright_limb_deg": 77},
    {"rise_utc": 1796983729, "transit_utc": 1796998122, "set_utc": 1797012825, "altitude_deg": 16.2, "illuminated": 0.058, "waxing": True, "bright_limb_deg": 90},
    {"rise_utc": 1797071949, "transit_utc": 1797087379, "set_utc": 1797103248, "altitude_deg": 19.2, "illuminated": 0.111, "waxing": True, "bright_limb_deg": 99},
    {"rise_utc": 1797159781, "transit_utc": 1797176492, "set_utc": 1797193745, "altitude_deg": 23.3, "illuminated": 0.179, "waxing": True, "bright_limb_deg": 105},
    {"rise_utc": 1797247351, "transit_utc": 1797265481, "set_utc": 1797284240, "altitude_deg": 28.1, "illuminated": 0.26, "waxing": True, "bright_limb_deg": 109},
]


def with_moon(passes: list[dict[str, Any]], **coordinates: float) -> dict[str, Any]:
    point = copy.deepcopy(LORIENT)
    point["moon"] = {"passes": passes}
    point["coordinates"].update(coordinates)
    return point


def moon_labels(page: str) -> list[str]:
    return [text(x) for x in re.findall(r'<span class="lb2 sk-t sk-ml"[^>]*>([^<]*)</span>', strip(page, "h"))]


def header_moon_right(page: str) -> bool:
    """Whether the moon of the band of the sky is lit on its right: its outer arc is drawn clockwise from the top."""
    found = re.search(r'<div class="lune"><svg[^>]*>.*?<path d="M[\d.]+ [\d.]+ A[\d.]+ [\d.]+ 0 0 ([01]) ', page)
    assert found, "no moon in the band of the sky"
    return found.group(1) == "1"


def test_without_the_moon_of_the_answer_nothing_of_it_is_drawn() -> None:
    page = home()
    assert "sk-moon" not in page and "sk-ml" not in page


def test_the_moon_draws_its_arcs_its_discs_and_its_times() -> None:
    page = home(with_moon(PASSES))
    hours, days = strip(page, "h"), strip(page, "d")
    # An arc in the hours for each pass in view (the 11th, 12th and 13th), filled with the moonlight in silver dots.
    assert hours.count('<path class="sk-moon"') >= 3 and days.count('<path class="sk-moon"') >= 2
    assert re.search(r'fill="url\(#[^)]*mp\)"', hours) and re.search(r'fill="url\(#[^)]*mp\)"', days)
    # The disc at the top of each arc of the hours, in its phase, lit on the right (90 degrees: no turn).
    assert hours.count('<g class="sk-moon">') == 3
    assert re.search(r'transform="rotate\(0 ', hours)
    # The rise and the set to the minute, from now on: 11:08:49, 19:13:45, 11:39:09, 20:20:48, 12:03:01, 21:29:05 in Lorient.
    assert moon_labels(page) == ["☾↑ 11 h 09", "☾↓ 19 h 14", "☾↑ 11 h 39", "☾↓ 20 h 21", "☾↑ 12 h 03", "☾↓ 21 h 29"]


def test_the_lit_side_is_the_one_seen_from_the_place() -> None:
    south = [{**p, "bright_limb_deg": (p["bright_limb_deg"] + 180) % 360} for p in PASSES]
    assert re.search(r'transform="rotate\(180 ', strip(home(with_moon(south)), "h"))
    # The moon of the band of the sky: the side the API gives at the transit nearest to now; without it, the hemisphere.
    assert header_moon_right(home(with_moon(PASSES)))
    assert not header_moon_right(home(with_moon(south)))
    assert header_moon_right(home())
    assert not header_moon_right(home(with_moon([], lat=-22.28, lon=166.46)))


def test_a_pass_without_a_rise_or_a_set_is_not_drawn() -> None:
    polar = [{**p, "rise_utc": None} for p in PASSES]
    page = home(with_moon(polar))
    assert "sk-moon" not in page and "sk-ml" not in page


def test_the_other_styles_have_no_path_of_the_moon() -> None:
    for style in ("clouds", "classic"):
        assert "sk-moon" not in home(with_moon(PASSES), {"forecast_style": style})
