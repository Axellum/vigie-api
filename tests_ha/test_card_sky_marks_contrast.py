"""The lines of the home page that carry a value part from what is under them at 3:1 (WCAG 1.4.11), in both themes, their hues
kept (asked on 2026-12-22: the line of the light and the arc of the sun read 1.6:1 at best on the drawn sky and on their own
glow, the gold course of the sun of the light theme 1.7:1 on the card, the faint bands of the air's ring 1.4 to 2:1).

* On the drawn sky (`forecast_style: sky`) the golden line of the light and the arc of the sun lie on a casing of the sky's night
  (#13203A, one pixel wider on each side), drawn under them.
* The two dotted days of reference (`SKY_SUN_REF`, the shortest and the longest day) are exempt: discreet reference marks by
  Axel's choice of 2026-12-22 (with a casing they stood out too much), they stay as they were, under 3:1.
* In the light theme the gold course of the sun (the band of the sky) lies on a darker edge of its hue (`lueurTrait`) that stops
  over the horizon, and the sun is edged, not the moon; the dark theme draws it as before. So does the band on one line.
* The bands of the air's ring other than the one of now are as faint as they can be while they part at 3:1 from the gauge's
  tinted ground (28 % before, now 44 to 80 % by colour and theme).

The stars, the moon, the drops and the clouds of the painting carry no value and keep their colours. What lies under each line
in a browser is measured by `tools/card_contrast.py` (a casing, class `casing`, is the ground its line is read against). The
home page is drawn by Node outside a browser with the answer recorded at Lorient on 2026-12-11.
"""

from __future__ import annotations

import re
import shutil

import pytest

from .test_card_forecast_style import strip
from .test_card_home_sky import EVENING
from .test_card_home_sky import render as narrow
from .test_card_sky_style import home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NIGHT = "#13203A"  # `SKY.halo`, the casing of the drawn sky's lines
GOLD = "#FFC94A"  # `SKY.gold`, the line of the light
# `SKY_SUN_REF`, the shortest and the longest day, dotted at 60 %: exempt, "repères discrets par choix d'Axel du 22/12"
REFS = ("#8FB4FF", "#FFD27A")
EDGE = "#825D00"  # `lueurTrait` of the light theme
COURSE = "#F0B400"  # `lueurSoleil` of the light theme
GROUNDS = {True: ("#19232E", "#1c1c1c", "#000000"), False: ("#ffffff", "#fafafa")}  # `TEMP_GROUNDS`
WIDE = 1024


def rgb(colour: str) -> tuple[float, ...]:
    return tuple(int(colour[i : i + 2], 16) for i in range(1, len(colour), 2))


def luminance(c: tuple[float, ...]) -> float:
    def lin(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2])


def contrast(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def over(top: tuple[float, ...], under: tuple[float, ...], a: float) -> tuple[float, ...]:
    return tuple(t * a + u * (1 - a) for t, u in zip(top[:3], under[:3], strict=True))


def width(path: str) -> float:
    found = re.search(r'stroke-width="([\d.]+)"', path)
    assert found, path
    return float(found.group(1))


def cased(page: str, line: str) -> str:
    """The casing drawn before this line, along the same path."""
    d = re.search(r' d="([^"]+)"', line)
    assert d, line
    at = page.index(line)
    casings = [
        m
        for m in re.finditer(r'<path class="casing" d="([^"]+)"[^>]*/>', page)
        if m.group(1) == d.group(1) and m.start() < at
    ]
    assert casings, f"no casing under {line[:120]}"
    return casings[-1].group(0)


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_the_lines_of_the_sun_on_the_drawn_sky_lie_on_a_casing_of_the_night(dark: bool) -> None:
    page = home(width=WIDE, dark=dark)
    seen = {"light": 0, "arc": 0}
    for key in ("h", "d"):
        block = strip(page, key)
        lines = [
            ("light", m.group(0)) for m in re.finditer(rf'<path d="[^"]+" fill="none" stroke="{GOLD}"[^>]*/>', block)
        ] + [
            ("arc", m.group(0))
            for m in re.finditer(r'<path d="[^"]+" fill="none" stroke="url\(#[^)]*su\)"[^>]*/>', block)
        ]
        for kind, line in lines:
            casing = cased(block, line)
            assert f'stroke="{NIGHT}"' in casing, casing
            assert width(casing) >= width(line) + 2 - 0.05, (casing, line)  # a pixel on each side at least
            seen[kind] += 1
    assert all(seen.values()), seen
    assert contrast(rgb(GOLD), rgb(NIGHT)) >= 3  # what the casing gives the gold of the light
    # The dotted days of reference are exempt by name (`SKY_SUN_REF`): repères discrets par choix d'Axel du 22/12. They are
    # drawn as before, with no casing.
    refs = re.findall(
        rf'<path d="([^"]+)" fill="none" stroke="(?:{"|".join(REFS)})" stroke-opacity=".6"[^>]*stroke-dasharray[^>]*/>',
        page,
    )
    assert refs, "no dotted day of reference"
    for d in refs:
        assert (
            page.count(f'<path class="casing" d="{d}"') == 0
        )  # (a count: `not in` on 600 kB makes pytest's message hang)


def test_the_course_of_the_sun_has_a_darker_edge_in_the_light_theme_only() -> None:
    light, dark = home(width=WIDE, dark=False), home(width=WIDE, dark=True)
    courses = re.findall(r'<path class="course" d="[^"]+"[^>]*/>', light)
    assert courses
    for course in courses:
        edge = cased(light, course)
        assert f'stroke="{EDGE}"' in edge and width(edge) >= width(course) + 2 - 0.05, edge
    for ground in GROUNDS[False]:
        assert contrast(rgb(EDGE), rgb(ground)) >= 3, ground  # the edge on the card
        assert contrast(rgb(COURSE), rgb(ground)) < 3  # the gold alone would not read (why the edge)
    assert contrast(rgb(COURSE), rgb(EDGE)) >= 3  # and the gold on its edge
    # the dark theme draws the course as before, on no edge
    assert dark.count(f'stroke="{EDGE}"') == 0
    for course in re.findall(r'<path class="course" d="[^"]+"[^>]*/>', dark):
        assert f'stroke="{GOLD}"' in course
        d = re.search(r' d="([^"]+)"', course)
        assert d and dark.count(f'<path class="casing" d="{d.group(1)}"') == 0


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_the_faint_bands_of_the_air_ring_part_from_the_gauge_at_3_to_1(dark: bool) -> None:
    page = home(width=WIDE, dark=dark)
    gauge = re.search(
        r'<div class="jauge" data-g="air" style="[^"]*background:(#[0-9A-Fa-f]{8})">(<svg.*?</svg>)', page
    )
    assert gauge, "no air gauge on the home page"
    tint = gauge.group(1)
    grounds = [over(rgb(tint[:7]), rgb(g), int(tint[7:], 16) / 255) for g in GROUNDS[dark]]
    bands = re.findall(r'stroke="(#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?)" stroke-width="([\d.]+)"', gauge.group(2))
    faint = [b for b, _w in bands if len(b) == 9]
    assert len(bands) == 6 and len(faint) == 5, bands
    for band in faint:
        a = int(band[7:], 16) / 255
        for ground in grounds:
            assert contrast(over(rgb(band[:7]), ground, a), ground) >= 3 - 0.02, (band, ground)
        assert a < 1  # still fainter than the band of now


def test_the_band_of_the_sky_on_one_line_edges_its_course_over_the_horizon_and_the_sun_only() -> None:
    """On a narrow card the band of the sky goes on one line (Angoulême, `squeeze=57`): in the light theme its course lies on the
    same darker edge, clipped 3 px over the horizon where the course lies at night (a brown bar along the night else); the course
    itself stops over the horizon, which it hid at night at 1.7:1, as in the full band; the sun is edged in the dark gold, the moon
    in the blue of the night, as in the full band; the dark theme draws it as before."""
    for now, up in ((EVENING, False), (EVENING - 8 * 3600, True)):  # 21:20 and 13:20 in Angoulême
        line = narrow(squeeze=57, now=now, dark=False)["home"].split('class="ciel ligne">')[1].split("</svg>")[0]
        casing = re.search(
            r'<path class="casing" d="[^"]+" fill="none" stroke="([^"]+)" stroke-width="[\d.]+" clip-path="url\(#([^)]+)\)"/>',
            line,
        )
        assert casing and casing.group(1) == EDGE, line[:400]
        clip = re.search(
            rf'<clipPath id="{re.escape(casing.group(2))}"><rect x="0" y="(-?[\d.]+)" width="[\d.]+" height="([\d.]+)"/>',
            line,
        )
        horizon = re.search(r'<line x1="0" x2="[\d.]+" y1="([\d.]+)"', line)
        assert clip and horizon
        assert float(clip.group(1)) + float(clip.group(2)) <= float(horizon.group(1)) - 2  # stops over the horizon
        course = re.search(
            r'<path class="course" d="[^"]+" fill="none" stroke="[^"]+" stroke-width="2" clip-path="url\(#([^)]+)\)"/>',
            line,
        )
        assert course, line[:600]
        top = re.search(
            rf'<clipPath id="{re.escape(course.group(1))}"><rect x="0" y="(-?[\d.]+)" width="[\d.]+" height="([\d.]+)"/>',
            line,
        )
        assert (
            top and float(top.group(1)) + float(top.group(2)) < float(horizon.group(1)) - 0.5
        )  # the horizon stays seen
        dot = re.search(r'<circle [^>]*r="3.5" fill="(#[0-9A-Fa-f]{6})"([^>]*)/>', line)
        assert dot, line[-300:]
        assert (f'stroke="{EDGE}"' in dot.group(2)) == up, (now, dot.group(0))  # the sun edged in the dark gold
        assert up or 'stroke="#4a68c4e6" stroke-width="1.5"' in dot.group(2).lower(), dot.group(
            0
        )  # the moon as in the full band
        dark = narrow(squeeze=57, now=now, dark=True)["home"].split('class="ciel ligne">')[1].split("</svg>")[0]
        assert dark.count('class="casing"') == 0 and dark.count(EDGE) == 0
        # the dark theme as before: the course not clipped, the sun and the moon with no edge
        assert re.search(r'<path class="course" d="[^"]+" fill="none" stroke="[^"]+" stroke-width="2"/>', dark), dark[
            :600
        ]
        assert dark.count("clip-path") == 0 and dark.count("<clipPath") == 0
        mark = re.search(r'<circle [^>]*r="3.5" fill="#[0-9A-Fa-f]{6}"([^>]*)/>', dark)
        assert mark and "stroke" not in mark.group(1), dark[-300:]
