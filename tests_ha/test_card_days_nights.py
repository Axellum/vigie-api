"""The nights of the days of the clouds style (the owner, 2026-12-20: "A", and in the light theme "darken it").

A night of the curve's days runs from the top of the clouds down to just above the amounts of the rain: behind the clouds, the
curve, the light and the veil of the rain, inside the tiles (2 px off their sides, as they are drawn). The icon and the line of
sunshine above it, the amounts, the wind and the gusts under it stay on the tile alone. In the light theme a night shows at least
as much as in the dark theme (at 7 % of the text it could hardly be seen). Every temperature of the strip of the days reads at
4.5:1 at least where it is written, with the night under it, in both themes, the icons at full size and smaller (`snug`: a page
too tall for the card). The card runs in Node outside a browser.
"""

from __future__ import annotations

import re
import shutil

import pytest

from .test_card_forecast_style import strip
from .test_card_sky_style import LORIENT, home
from .test_card_temperature_colours import (
    BAND,
    CARDS,
    COLUMN,
    alpha_at,
    colder,
    colours,
    contrast,
    nights_under,
    over,
    paint_of,
    rgb,
    worst_on_columns,
)
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SNUG = 200  # px missing on the card: the page is drawn `snug`, its icons of the days 4 px smaller
# The svg of the nights, the first thing in the body of the strip: its clip (the tiles), then its bands.
NIGHTS = re.compile(r'<div class="pv-b" style="[^"]*"><svg class="ov" style="top:0" [^>]*><defs><clipPath id="([^"]+)">(.*?)</clipPath>'
                    r'</defs><g clip-path="url\(#\1\)">(.*?)</g></svg>')
CLIP = re.compile(r"M([\d.]+) 0h([\d.]+)v([\d.]+)h-[\d.]+Z")
# The "0°" at the left end of the freezing line of the curve, 10 px tall, written from x 3 (about 10 px wide).
ZERO = re.compile(r'<text x="3" y="([\d.]+)" font-size="10" font-weight="700" fill="(#[0-9A-Fa-f]{6})">0\u00b0</text>')


def days(dark: bool, squeeze: int, by: int = 0) -> str:
    return strip(home(colder(LORIENT, by), {"forecast_style": "clouds"}, dark=dark, squeeze=squeeze), "d")


def icon_size(part: str) -> int:
    found = {int(s) for s in re.findall(r'<div class="dh"><svg width="(\d+)"', part)}
    assert len(found) == 1, found
    return found.pop()


@pytest.mark.parametrize("squeeze", [0, SNUG], ids=["roomy", "snug"])
@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_a_night_runs_from_the_top_of_the_clouds_to_just_above_the_amounts_inside_the_tiles(dark: bool, squeeze: int) -> None:
    part = days(dark, squeeze)
    assert icon_size(part) == (30 if squeeze else 34)
    found = NIGHTS.search(part)
    assert found, part[part.index('<div class="pv-b"') :][:300]  # the first thing in the body: under all the rest
    bands = BAND.findall(found.group(3))
    assert len(bands) >= 2 and len(BAND.findall(part)) == len(bands)  # the curve draws no night of its own
    clouds = re.search(r'<svg class="ov nuages" style="top:([\d.]+)px"', part)
    amounts = re.search(r'<div class="gr" style="top:([\d.]+)px;[^"]*"><div class="db">', part)
    assert clouds and amounts
    for _, y, _, h, colour, alpha in bands:
        assert float(y) == float(clouds.group(1)), (y, clouds.group(1))
        assert float(amounts.group(1)) - 3 <= float(y) + float(h) <= float(amounts.group(1)) - 1, (y, h, amounts.group(1))
        assert (colour, float(alpha)) == (("#0A1120", 0.3) if dark else ("#0A1120", 0.14))
    # Its clip is the tiles as they are drawn (left and width), as high as the body.
    tiles = [(float(left), float(width)) for left, _, width, _, _ in COLUMN.findall(part)]
    clip = [(float(x), float(w)) for x, w, _ in CLIP.findall(found.group(2))]
    assert len(clip) == len(tiles) >= 7
    assert all(abs(a - c) <= 0.1 and abs(b - d) <= 0.1 for (a, b), (c, d) in zip(clip, tiles, strict=True)), (clip[:2], tiles[:2])


def test_the_night_of_the_light_theme_shows_at_least_as_much_as_the_dark_ones() -> None:
    """On a tile of each card of its theme (the text at 6 % over it), the contrast of a night with the tile beside it: in the
    light theme at least the dark theme's (1.13:1 on its card at the most; the light night of before, at 7 % of the text, made
    1.15:1, which the owner could hardly see on the tiles, 2026-12-20)."""
    seen = {}
    for dark in (True, False):
        theme = "dark" if dark else "light"
        _, _, _, _, colour, alpha = BAND.findall(days(dark, 0))[0]
        texte = colours()[theme]["texte"]
        ratios = []
        for card in CARDS[theme]:
            tile = over(card, texte, 15 / 255)
            r, g, b = (t + (n - t) * float(alpha) for t, n in zip(tile, rgb(colour), strict=True))
            night = (r, g, b)
            ratios.append(contrast(tile, night))
        seen[theme] = (min(ratios), max(ratios))
    assert seen["light"][0] >= 1.25 and seen["light"][0] >= seen["dark"][1], seen


@pytest.mark.parametrize("by", [0, 20, 35, -22])
@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_every_temperature_of_the_days_reads_on_its_column_and_its_night_with_smaller_icons(dark: bool, by: int) -> None:
    """The temperatures of the days, the icons 4 px smaller (`snug`), every one on its ground where it is written (`worst_on_columns`:
    each card, the paint of its column, the night over it there), from Lorient as it is to 35 °C colder and 22 °C warmer. The
    page as it is drawn without squeezing is held so by `test_the_figures_of_the_clouds_style_read_on_their_columns_where_they_are`."""
    page = home(colder(LORIENT, by), {"forecast_style": "clouds"}, dark=dark, squeeze=SNUG)
    assert icon_size(strip(page, "d")) == 30
    worst, n = worst_on_columns(page, "dark" if dark else "light", "d")
    assert n >= 10 and worst >= 4.5, (n, round(worst, 2))


@pytest.mark.parametrize("squeeze", [0, SNUG], ids=["roomy", "snug"])
@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_the_0_of_the_freezing_line_of_the_days_reads_on_its_column_and_its_night(dark: bool, squeeze: int) -> None:
    """The "0°" of the dashed line at 0 °C (Lorient 10 °C colder: the curve goes through it) reads at 4.5:1 on each card, the paint
    of its column and the night over it, at its top and its foot: in the violet of 0 °C it read at 3.7:1 on the night of the light
    theme (measured in Chromium at Chamonix, 2026-12-20)."""
    theme = "dark" if dark else "light"
    part = strip(home(colder(LORIENT, 10), {"forecast_style": "clouds"}, dark=dark, squeeze=squeeze), "d")
    found = ZERO.findall(part)
    assert len(found) == 1, found
    base, ink = float(found[0][0]), found[0][1]
    body = re.search(r'<div class="pv-b" style="top:([\d.]+)px', part)
    shift = float(body.group(1)) if body else 0.0
    columns = [(float(x), float(top or 0) - shift, float(w), float(h), *paint_of(g)) for x, top, w, h, g in COLUMN.findall(part)]
    bands = [(float(x), float(y), float(w), float(h), c, float(a)) for x, y, w, h, c, a in BAND.findall(part)]
    under = [col for col in columns if col[0] < 13 and 3 < col[0] + col[2]]
    assert under
    worst = 99.0
    for _, top, _, height, paint, stops in under:
        for y in (base - 7.5, base):
            a = alpha_at(stops, (y - top) / height)
            for card in CARDS[theme]:
                for band in nights_under(bands, 3, 13, y):
                    ground = over(card, paint, a)
                    if band:
                        ground = tuple(g + (b - g) * band[5] for g, b in zip(ground, rgb(band[4]), strict=True))
                    worst = min(worst, contrast(rgb(ink), ground))
    assert worst >= 4.5, (ink, round(worst, 2))


# The curve of the days called alone: its labels where the test puts them (`yOf` gives each temperature its height), and the
# grounds its ink is asked to read on, recorded. The night of the curve's days runs from 47 to 178 px (`nightSpan`).
CURVE = r"""
const c = makeContext('fr', true, 420, { point: null });
const calls = [], day = 86400;
const C = { start: 0, pts: i.v.map((v, k) => ({ t: (k * day) / 2, v })), nights: [[-day, 10 * day]], turns: i.turns };
const g = { cw: 100, wa: 400, cut: 0, dC: 0, yOf: (v) => i.y[String(v)] ?? 120, mx: [], mn: [], id: 't', dot: () => '', on: () => true,
  lo: -10, hi: 30, nightSpan: [47, 178],
  ink: (v, x, y, grounds) => { calls.push({ v, y: Math.round(y * 10) / 10, nights: [...new Set(grounds.map(([n]) => (n ? 'band' : 'none')))] }); return '#FFFFFF'; } };
oneCurve(c, C, [], g);
return calls;
"""


def test_the_temperatures_of_the_curve_read_on_the_night_from_its_top_to_its_bottom() -> None:
    """A temperature of the curve is read on the night where the night is under it, from the top of the night (47 px, the top of
    the clouds) to its bottom (178 px, above the amounts), and on the bare column outside it; on both astride an edge. The labels
    of the pages drawn by the other tests all fall between 73 and 150 px, so they could not tell the night's old top (63 px) or a
    night without a bottom from the right ones (the review of 2026-12-20, two mutants left alive). The middle of a peak's figure is
    17.4 px above its point, that of a dip's 15.4 px under it."""
    turns = [{"i": 1, "top": True}, {"i": 2, "top": False}, {"i": 3, "top": True}, {"i": 4, "top": False}]
    y = {"11": 72.4, "5": 174.6, "12": 62.4, "6": 155.0}
    calls = run(CURVE, {"v": [10, 11, 5, 12, 6, 13, 7], "turns": turns, "y": y})
    read = {call["v"]: (call["y"], call["nights"]) for call in calls}
    assert read[11] == (55.0, ["band"])  # 8 px under the top of the night, wholly on it
    assert read[12] == (45.0, ["band", "none"])  # astride the top
    assert read[6] == (170.4, ["band"])  # 7.6 px above the bottom, wholly on it
    assert read[5] == (190.0, ["none"])  # under the bottom: the bare column

