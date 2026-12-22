"""The words written on the drawn sky (`forecast_style: sky`) read at 4.5:1 in both themes: on the painting they keep their own
colour (a temperature, the gold of the light) and stand on a solid halo of the sky's night, as the labels of the tide map stand
on theirs (asked on 2026-12-22: "7°" read 2.6 to 3.3:1 on the blue of a sunny hour, measured around its letters).

* The HTML words of the strips (`.sk-t`, the labels and headers of `.sk-i`, the figures of the wind's band `.wf`) have a halo
  of #13203A one pixel all round with no blur, then two pixels, then a soft edge: what is around their letters is the halo,
  not the painting under it (`tools/card_contrast.py` measures the pixels within 2 px of the letters).
* The SVG figures of the sky (the graduations of 30 and 60 degrees, the highest height of the sun, the height of the moon) are
  written in full over a stroke of that night drawn under them, no longer at 60 % or 95 % of white.

The home page is drawn by Node outside a browser with the answer recorded at Lorient on 2026-12-11.
"""

from __future__ import annotations

import re
import shutil

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_forecast_style import strip
from .test_card_sky_style import home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HALO = "#13203A"
WIDE = 1024  # a wall screen: the whole band of the sun, with its graduations


def halo_rule() -> str:
    """The text-shadow of the words on the drawn sky, in the card's style sheet."""
    css = CARD_FILE.read_text(encoding="utf-8")
    found = re.search(r"\n\.sk-t,[^{]*\.wf\{text-shadow:([^}]*)\}", css)
    assert found, "the halo of the words on the sky is not in the style sheet"
    return found.group(1)


def test_the_words_on_the_sky_have_a_solid_halo_all_round() -> None:
    shadows = [s.strip() for s in halo_rule().split(",")]
    solid = {tuple(s.split()[:2]) for s in shadows if s.endswith(HALO) and s.split()[2] == "0"}
    one = {(f"{x}px" if x else "0", f"{y}px" if y else "0") for x in (-1, 0, 1) for y in (-1, 0, 1) if x or y}
    assert one <= solid, sorted(one - solid)  # every pixel around a letter, with no blur
    # then two pixels
    assert any(s.startswith("2px 0 ") for s in shadows) and any(s.startswith("0 -2px ") for s in shadows)


def test_the_figures_drawn_on_the_sky_are_written_in_full_on_a_stroke_of_the_night() -> None:
    page = home(width=WIDE)
    for key in ("h", "d"):
        block = strip(page, key)
        figures = re.findall(r"<text [^>]*>-?\d+°</text>", block)
        for text in figures:
            assert "fill-opacity" not in text, text
            assert f'stroke="{HALO}"' in text and 'paint-order="stroke"' in text, text
    hours = strip(page, "h")
    assert re.findall(r">(?:30|60)°</text>", hours), "no graduation drawn in the hours"


def test_the_wind_band_writes_its_figures_and_units_in_full() -> None:
    css = CARD_FILE.read_text(encoding="utf-8")
    rule = re.search(r"\n\.wf\{[^}]*\}\.wf small\{([^}]*)\}\.wf \.wg\{([^}]*)\}", css)
    assert rule, "the rule of the wind's band is not in the style sheet"
    # "km/h" was at 85 % of white (3.6:1 on ochre)
    assert "opacity" not in rule.group(1) and "opacity" not in rule.group(2)
