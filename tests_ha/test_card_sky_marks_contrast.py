"""The lines of the home page that carry a value part from what is under them at 3:1 (WCAG 1.4.11), in both themes, their hues
kept (asked on 2026-12-22: the line of the light and the arc of the sun read 1.35 to 1.6:1 on the drawn sky and on their own
glow, the gold course of the sun of the light theme 1.7:1 on the card, the faint bands of the air's ring 1.4 to 2:1).

* On the drawn sky (`forecast_style: sky`) the golden line of the light and the arc of the sun lie on a casing of the sky's night
  (#13203A, one pixel wider on each side), drawn under them.
* The two dotted days of reference (`SKY_SUN_REF`, the shortest and the longest day) are exempt: discreet reference marks by
  Axel's choice of 2026-12-22 (with a casing they stood out too much), they stay as they were, under 3:1.
* In the light theme the gold course of the sun (the band of the sky) lies on a darker edge of its hue (`lueurTrait`); the dark
  theme draws it as before.
* The bands of the air's ring other than the one of now are as faint as they can be while they part at 3:1 from the gauge's
  tinted ground (28 % before, now 44 to 79 % by colour and theme).

The stars, the moon, the drops and the clouds of the painting carry no value and keep their colours. What lies under each line
in a browser is measured by `tools/card_contrast.py` (a casing, class `casing`, is the ground its line is read against). The
home page is drawn by Node outside a browser with the answer recorded at Lorient on 2026-12-11.
"""

from __future__ import annotations

import re
import shutil

import pytest

from .test_card_forecast_style import strip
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
        assert f'<path class="casing" d="{d}"' not in page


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
    assert f'stroke="{EDGE}"' not in dark
    for course in re.findall(r'<path class="course" d="[^"]+"[^>]*/>', dark):
        assert f'stroke="{GOLD}"' in course
        d = re.search(r' d="([^"]+)"', course)
        assert d and f'<path class="casing" d="{d.group(1)}"' not in dark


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
