"""The arc of the sun of the drawn sky (`forecast_style: sky`) is the real height of the sun (asked on 2026-12-14: "B for the days,
D for the hours"), not a parabola of the same height every day.

The home page is drawn by Node outside a browser with the answer recorded at Lorient (47.7483 N, 3.37 W) on 2026-12-11. The
reference heights are astronomy-engine's, with the standard refraction, at that place:

* 2026-12-11 19.28 deg, 2026-12-12 19.20 deg, 2026-12-21 18.86 deg (the lowest day of the year), 2026-06-21 65.70 deg (the highest);
* the scale of the arc is the highest the sun goes in the year here, 90 - 47.7483 + 23.44 = 65.69 deg, so the arc of a day of
  December is 29 % of its band: 10.5 px of the 36 px of the days, 18.1 px of the 62 px of the hours.
"""

from __future__ import annotations

import copy
import re
import shutil

import pytest

from .test_card_forecast_style import strip
from .test_card_sky_style import LORIENT, home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SCALE = 65.69  # the highest height of the sun at Lorient over the year, in degrees
DEC_12, DEC_21, JUNE_21 = 19.20, 18.86, 65.70  # astronomy-engine, see above
DAYS_BAND, HOURS_BAND = 36, 62  # px
GOLD, BLUE = "#FFD27A", "#8FB4FF"  # the two days of reference, dotted behind the arc
WIDE = 1024  # a wall screen: no pill of the season taking room, so the hours keep their whole band of 62 px


def ground(block: str) -> float:
    """The row of the horizon of a strip: where the arcs of the sun stand."""
    rows = {float(y) for y in re.findall(r'<rect x="[\d.-]+" y="([\d.]+)" width="[\d.]+" height="1" fill="#fff" fill-opacity="\.14"/>', block)}
    assert len(rows) == 1, rows
    return rows.pop()


def rise_of(path: str) -> float:
    """How high a path goes above `ground`, the smallest y of its points (every second number of its commands)."""
    return min(float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", path)[1::2])


def arcs(block: str) -> list[str]:
    """The arcs of the sun (stroke of the gradient `su`), one for each day."""
    return re.findall(r'<path d="([^"]+)" fill="none" stroke="url\(#[^)]*su\)"', block)


def references(block: str, colour: str) -> list[str]:
    return re.findall(rf'<path d="([^"]+)" fill="none" stroke="{colour}" stroke-opacity="\.6"[^>]*stroke-dasharray', block)


def test_the_arc_of_a_day_of_december_is_low_in_the_days_and_the_hours() -> None:
    page = home(width=WIDE)
    for key, band in (("d", DAYS_BAND), ("h", HOURS_BAND)):
        block = strip(page, key)
        base, found = ground(block), arcs(block)
        assert len(found) >= 3, key
        for arc in found:
            height = base - rise_of(arc)
            assert abs(height - DEC_12 / SCALE * band) <= 1.5, (key, height)  # it was the whole band, 36 or 34 px, with the parabola


def test_the_two_days_of_reference_stand_behind_the_arc_in_the_days_and_the_hours() -> None:
    page = home(width=WIDE)
    for key, band in (("d", DAYS_BAND), ("h", HOURS_BAND)):
        block = strip(page, key)
        base = ground(block)
        high, low = references(block, GOLD), references(block, BLUE)
        assert high and low and len(high) == len(low) >= len(arcs(block)) - 1, key
        # The highest day of the year reaches the top of the band, the lowest is about the arc of today.
        assert all(abs(base - rise_of(p) - JUNE_21 / SCALE * band) <= 1.2 for p in high), key
        assert all(abs(base - rise_of(p) - DEC_21 / SCALE * band) <= 1.2 for p in low), key
        # They are drawn before the arc, which stays over them.
        assert block.index(f'stroke="{GOLD}"') < block.index("su)")


def test_the_hours_write_the_highest_height_of_each_day_and_graduate_the_band_and_the_days_do_not() -> None:
    page = home(width=WIDE)
    hours, days = strip(page, "h"), strip(page, "d")
    marks = re.findall(r'font-weight="700" fill="#fff" stroke="#13203A" stroke-width="3" stroke-linejoin="round" paint-order="stroke">(\d+)°</text>', hours)
    assert marks and set(marks) == {"19"}, marks  # 19.3, 19.2 and 19.1 degrees: one figure for each day of the strip in view
    assert len(re.findall(r">30°</text>", hours)) == 1 and len(re.findall(r">60°</text>", hours)) == 1
    assert re.findall(r'paint-order="stroke">\d+°</text>', days) == [] and ">30°</text>" not in days


def moved(lat: float) -> dict:
    """The recorded answer of Lorient, its place moved to a latitude (the sun is the card's own calculation, from the place)."""
    point = copy.deepcopy(LORIENT)
    point["coordinates"]["lat"] = lat
    return point


def test_the_arc_follows_the_place_none_in_a_polar_night_and_half_the_band_near_the_tropic() -> None:
    """At 69 N the sun does not rise in mid-December: no arc, no reference of a day that is not there to read it against. At 20 N
    it reaches 46.8 degrees (90 - 20 - 23.2) of the 90 degrees that scale is capped at: 52 % of the 36 px, 18.7 px."""
    assert arcs(strip(home(moved(69.0)), "d")) == []
    block = strip(home(moved(20.0)), "d")
    found = arcs(block)
    assert found
    assert all(abs(ground(block) - rise_of(a) - 46.8 / 90 * DAYS_BAND) <= 1.5 for a in found)


def band_of(block: str) -> float:
    """The height of the band of the sun of a strip: the span of the gradient of its light."""
    a, b = map(float, re.search(r'id="[^"]*li" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="([\d.]+)" y2="([\d.]+)"', block).groups())
    return b - a


def test_a_page_too_tall_takes_first_what_the_hours_band_of_the_sun_has_over_its_old_34_px() -> None:
    """After the two curves (10 px of the hours, 18 of the days) what is still missing is given by the band of the sun of the
    hours, which goes down to 34 px; the days' band stays 36 px. Without it, the tallest settings of the sky scrolled by 16 to 20 px."""
    for squeeze, hours in ((0, 62), (40, 50), (100, 34), (300, 34)):  # missing 0 px, then 12 px over the curves, 72, 272
        page = home(width=WIDE, squeeze=squeeze)
        assert band_of(strip(page, "h")) == hours, squeeze
        assert band_of(strip(page, "d")) == DAYS_BAND
