"""The words of the home page around the sky read at 4.5:1 on what is under them, in both themes (asked on 2026-12-22, with the
words on the drawn sky of `test_card_sky_labels_halo.py`):

* the value of each gauge on its tile, tinted at 8 % by the gauge's colour (`readableOn` over those tiles: in the light theme the
  green of the air read 4.2:1 on its tile);
* the word of the UV in the band of the sky, on its track (`--vc-piste`, 4 % of white over the dark card, 3 % of black over the
  light one);
* the hours under the arc of the sun (on that track) and the levels of the clouds (on the tile of their gauge), in `t3`: in `t4`
  they read 3.8 to 4.4:1 in the dark theme;
* the N of the compass in `t2`, over the arrow, on a halo of the card's own ground (`sur`), with no tick over it: an arrow going
  north ran under it, and the tick into it;
* the peak of light of the clouds style (W/m²): in the light theme its gold (1.6:1) gives its dot to a figure in the text's ink;
  the dark theme keeps its gold.

The home page is drawn by Node outside a browser with the answer recorded at Lorient on 2026-12-11; what lies under each word in
a browser is measured by `tools/card_contrast.py`.
"""

from __future__ import annotations

import re
import shutil

import pytest

from .test_card_sky_style import home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

GROUNDS = {
    True: ("#19232E", "#1c1c1c", "#000000"),
    False: ("#ffffff", "#fafafa"),
}  # `TEMP_GROUNDS`, the card in each theme
INK = {
    True: {"texte": "#F4F7FA", "t2": "#CBD5DF", "t3": "#A3B1C0", "t4": "#7D8B9B", "sur": "#10151C"},
    False: {"texte": "#12171C", "t2": "#37424E", "t3": "#4F5C6A", "t4": "#5F6B78", "sur": "#FFFFFF"},
}
GOLD = {True: "#FFC94A", False: "#F0B400"}  # `lueurSoleil`
WIDE = 1024
THEMES = pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])


def rgb(colour: str) -> tuple[float, ...]:
    return tuple(int(colour[i : i + 2], 16) for i in range(1, 7, 2))


def luminance(c: tuple[float, ...]) -> float:
    def lin(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def contrast(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def over(top: str, under: tuple[float, ...], a: float) -> tuple[float, ...]:
    return tuple(t * a + u * (1 - a) for t, u in zip(rgb(top), under, strict=True))


def track(dark: bool) -> list[tuple[float, ...]]:
    """The track of the band of the sky (`--vc-piste`) over each ground of the card."""
    return [over("#ffffff" if dark else "#000000", rgb(g), 0.04 if dark else 0.03) for g in GROUNDS[dark]]


def tiles(dark: bool, tint: str) -> list[tuple[float, ...]]:
    """A gauge's tile (its colour at the opacity of `#RRGGBBAA`) over each ground of the card."""
    return [over(tint[:7], rgb(g), int(tint[7:], 16) / 255) for g in GROUNDS[dark]]


def reads(ink: str, grounds: list[tuple[float, ...]]) -> float:
    return min(contrast(rgb(ink), g) for g in grounds)


def gauges(page: str) -> dict[str, tuple[str, str, str]]:
    """Each gauge of the home page: its tile's tint, the colour of its value, its drawing."""
    found = re.findall(
        r'<div class="jauge" data-g="(\w+)" style="[^"]*background:(#[0-9A-Fa-f]{8})">(<svg.*?</svg>|.*?)<span><b style="color:(#[0-9A-Fa-f]{6})">',
        page,
    )
    return {key: (tint, ink, gfx) for key, tint, gfx, ink in found}


@THEMES
def test_the_value_of_each_gauge_reads_at_4_5_on_its_tinted_tile(dark: bool) -> None:
    seen = gauges(home(width=WIDE, dark=dark))
    assert {"air", "wind", "clouds"} <= set(seen), sorted(seen)
    for key, (tint, ink, _gfx) in seen.items():
        assert reads(ink, tiles(dark, tint)) >= 4.5 - 0.02, (key, ink, tint)


@THEMES
def test_the_word_of_the_uv_and_the_hours_under_the_arc_read_on_the_track_of_the_sky(dark: bool) -> None:
    page = home(width=WIDE, dark=dark)
    block = re.search(r'<div class="ciel"[^>]*>(.*?)</svg>', page)
    assert block, "no band of the sky"
    word = re.search(r'>UV <tspan font-weight="700" fill="(#[0-9A-Fa-f]{6})">', block.group(1))
    assert word, "no word of the UV"
    assert reads(word.group(1), track(dark)) >= 4.5 - 0.02, word.group(1)
    hours = re.findall(
        r'<text [^>]*font-size="9.5" fill="(#[0-9A-Fa-f]{6})" text-anchor="middle">\d+(?:&#8239;h|:00)</text>',
        block.group(1),
    )
    assert hours, "no hour under the arc"
    for ink in set(hours):
        assert ink == INK[dark]["t3"], ink
        assert reads(ink, track(dark)) >= 4.5 - 0.02, ink


@THEMES
def test_the_levels_of_the_clouds_read_on_the_tile_of_their_gauge(dark: bool) -> None:
    tint, _ink, gfx = gauges(home(width=WIDE, dark=dark))["clouds"]
    levels = re.findall(r'<text [^>]*font-size="8" font-weight="700" fill="(#[0-9A-Fa-f]{6})">[^<]+</text>', gfx)
    assert len(levels) == 3, gfx[:300]
    for ink in levels:
        assert ink == INK[dark]["t3"], ink
        assert reads(ink, tiles(dark, tint)) >= 4.5 - 0.02, ink


@THEMES
def test_the_n_of_the_compass_is_written_over_the_arrow_on_a_halo_with_no_tick_over_it(dark: bool) -> None:
    gfx = gauges(home(width=WIDE, dark=dark))["wind"][2]
    north = re.search(r"<text [^>]*>N</text>", gfx)
    assert north, gfx[:300]
    n = north.group(0)
    assert f'fill="{INK[dark]["t2"]}"' in n and f'stroke="{INK[dark]["sur"]}"' in n and 'paint-order="stroke"' in n, n
    assert gfx.index("<path") < north.start()  # drawn after the arrow
    ticks = re.findall(r'transform="rotate\((\d+)\)"/>', gfx)
    assert ticks and "0" not in ticks, ticks


@THEMES
def test_the_peak_of_light_of_the_clouds_style_reads_in_the_text_with_its_gold_on_a_dot(dark: bool) -> None:
    page = home(width=WIDE, dark=dark, config={"forecast_style": "clouds"})
    peaks = re.findall(
        r'<span class="lb2 wm" style="[^"]*color:(#[0-9A-Fa-f]{6})">(<i class="tint-dot" style="background:(#[0-9A-Fa-f]{6})[^"]*"></i>)?\d+&nbsp;W/m²',
        page,
    )
    assert peaks, "no peak of light written"
    for ink, dot, dot_colour in peaks:
        if dark:
            assert ink == GOLD[True] and not dot, (ink, dot)  # the dark theme keeps its gold
        else:
            assert ink == INK[False]["texte"] and dot_colour == GOLD[False], (ink, dot_colour)
