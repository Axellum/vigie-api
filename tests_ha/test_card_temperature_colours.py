"""The colours of the temperature below 0 °C (the owner, 2026-12-20: a very distinct colour code below 0, the freezing point well
marked, a gradient to show how cold, on every page and every value, easy to change in one place; "frost B": lavender to violet to
magenta, the ramp above 0 unchanged).

One table (`TEMP_SCALE`) for the whole card; a value written "0°" or below takes the frost's colours, one written "1°" does not.
Each degree reads at 4.5:1 at least on the card's grounds and on the tiles of the strips over them, in both themes. A dashed line
marks 0 °C on the curves of the clouds and drawn-sky styles when they go through it, not only their scale. A figure
written on a column of the clouds style reads at 4.5:1 there, through the paint of the column at its height. The feels-like and the water
(the owner, 2026-12-20: "yes, coloured") take the colour of their degree as the air. The card runs in Node outside a browser.
"""

from __future__ import annotations

import colorsys
import copy
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_forecast_style import strip
from .test_card_sky_style import LORIENT, home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

DEGREES = range(-40, 46)
CUT = [-0.5, -0.4, 0, 0.4, 0.5, 1]
# The grounds a temperature is read on, worked out here and not taken from the card: the card's own background (its CSS),
# Home Assistant's default card in each theme (home-assistant/frontend, src/resources/theme/color/color.globals.ts), black (an
# OLED theme); on each, a day's tile and a night's of the strips (`tileBg`: the text at 6 %, the night's glow at 14 %, as `alpha`
# writes them in the page: 15/255 and 36/255).
CARDS = {"dark": ["#19232E", "#1c1c1c", "#000000"], "light": ["#ffffff", "#fafafa"]}
FREEZE = 'stroke-dasharray="5 4"'  # the dashed line of 0 °C (`freezeLine`)

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, out = { scale: TEMP_SCALE };
  for (const dark of [true, false]) {
    const c = makeContext('fr', dark, 412, null, { type: 'custom:vigie-card' }), P = c.P;
    out[dark ? 'dark' : 'light'] = {
      texte: P.texte, night: P.lueurNuit,
      degrees: i.degrees.map((d) => tempColour(P, d)),
      cut: i.cut.map((d) => tempColour(P, d)),
      water: { sea: seaParts(c, { sea_surface_temperature_c: i.water }).join(' '), beach: beachHead(c, { water: { sea_surface_temperature_c: i.water } }, 'x', null), colour: tempColour(P, i.water) },
    };
  }
  return JSON.stringify(out);
})()`, context));
"""


def colours() -> dict[str, Any]:
    payload = {"degrees": list(DEGREES), "cut": CUT, "water": 14.2}
    result = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True,
                            encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def rgb(hex_colour: str) -> tuple[float, float, float]:
    h = hex_colour.lstrip("#")[:6]
    return int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255


def over(ground: str, ink: str, a: float) -> tuple[float, float, float]:
    (r, g, b), (x, y, z) = rgb(ground), rgb(ink)
    return r + (x - r) * a, g + (y - g) * a, b + (z - b) * a


def luminance(c: tuple[float, float, float]) -> float:
    lin = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    x, y = luminance(a), luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def hue(hex_colour: str) -> float:
    return colorsys.rgb_to_hls(*rgb(hex_colour))[0] * 360


def frost(hex_colour: str) -> bool:
    """Lavender, violet or magenta: the frost's hues, which no temperature above 0 °C takes."""
    return 235 <= hue(hex_colour) <= 340


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_each_degree_reads_at_4_5_to_1_on_the_cards_and_the_tiles_of_the_strips(theme: str) -> None:
    out = colours()[theme]
    grounds = [g for card in CARDS[theme] for g in (rgb(card), over(card, out["texte"], 15 / 255), over(card, out["night"], 36 / 255))]
    worst = min((contrast(rgb(c), g), d) for d, c in zip(DEGREES, out["degrees"], strict=True) for g in grounds)
    assert worst[0] >= 4.5, worst


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_frost_starts_at_the_value_written_0_and_not_at_1(theme: str) -> None:
    """The colour follows the figure as written: -0.4 and 0 are written "0°" (frost), 0.5 and 1 "1°" (not)."""
    out = colours()[theme]
    cut = dict(zip(CUT, out["cut"], strict=True))
    assert cut[-0.5] == cut[-0.4] == cut[0] and frost(cut[0])
    assert cut[0.5] == cut[1] and not frost(cut[1])
    assert abs(hue(cut[0]) - hue(cut[1])) > 40  # a break at the freezing point, not a step of the ramp


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_frost_has_its_own_hues_deeper_as_it_gets_colder(theme: str) -> None:
    out = colours()[theme]
    by_degree = dict(zip(DEGREES, out["degrees"], strict=True))
    assert all(frost(c) for d, c in by_degree.items() if d <= 0)
    assert not any(frost(c) for d, c in by_degree.items() if d >= 1)
    steps = [by_degree[d] for d in (-1, -5, -10, -20, -30)]
    assert len(set(steps)) == len(steps)  # a gradient of the cold
    assert hue(by_degree[-10]) < hue(by_degree[-20]) < hue(by_degree[-30])  # from violet towards magenta


def test_one_table_gives_the_frost_and_the_mild_in_both_themes() -> None:
    scale = colours()["scale"]
    for theme in ("dark", "light"):
        frost_marks, above = scale[theme]["frost"], scale[theme]["above"]
        assert [d for d, _ in frost_marks] == sorted(d for d, _ in frost_marks) and frost_marks[-1][0] == 0
        assert above[0][0] == 0 and [d for d, _ in above] == sorted(d for d, _ in above)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_water_of_the_sea_takes_the_colour_of_its_degree(theme: str) -> None:
    out = colours()[theme]["water"]
    assert f'<span style="color:{out["colour"]}">14°</span>' in out["sea"]
    assert f'<b style="color:{out["colour"]}">14°</b>' in out["beach"]


def test_the_feels_like_takes_the_colour_of_its_degree() -> None:
    page = home(LORIENT, {"forecast_style": "clouds"})
    found = re.findall(r'ressenti <span style="color:(#[0-9A-Fa-f]{6})">9°</span>', page)
    assert found and set(found) == {colours()["dark"]["degrees"][list(DEGREES).index(9)]}


def colder(point: dict[str, Any], by: float) -> dict[str, Any]:
    """The answer with every temperature lower by ``by`` degrees."""
    point = copy.deepcopy(point)
    point["temp_hourly"]["temp_c"] = [None if t is None else t - by for t in point["temp_hourly"]["temp_c"]]
    for h in point["hourly"]:
        for k in ("temp_c", "feels_like_c", "dew_point_c"):
            if h.get(k) is not None:
                h[k] -= by
    for d in point["daily"]:
        for k in ("tmin", "tmax"):
            if d.get(k) is not None:
                d[k] -= by
    for k in ("temp_c", "feels_like_c"):
        if point["current"].get(k) is not None:
            point["current"][k] -= by
    return point


@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_a_dashed_line_marks_0_on_the_curves_that_go_through_it(style: str) -> None:
    """Lorient from 7 to 14 °C: no line. 11 degrees colder, its hours and its days go through 0 °C: a line in each strip, with its
    "0°". 20 degrees colder, all below 0 (a station in the mountains): no line."""
    mild, through, below = (home(p, {"forecast_style": style}) for p in (LORIENT, colder(LORIENT, 11), colder(LORIENT, 20)))
    for key in ("h", "d"):
        assert FREEZE not in strip(mild, key) and FREEZE not in strip(below, key)
        assert strip(through, key).count(FREEZE) == 1 and ">0\u00b0</text>" in strip(through, key)


def test_the_classic_style_has_no_curve_and_no_line_of_0() -> None:
    page = home(colder(LORIENT, 11), {"forecast_style": "classic"})
    assert FREEZE not in strip(page, "h") and FREEZE not in strip(page, "d")


def test_no_line_of_0_where_the_curves_stay_above_it() -> None:
    """The line went with the scale of the curves (their low less a degree): a week of 0.5 °C at the lowest drew it under its
    curves (the review of 2026-12-20). It goes with the curves: one of their temperatures under 0 and one above."""
    near = colder(LORIENT, 9)  # Lorient from 7 to 14 °C: -2 to 5 °C, then nothing under 0.5 °C
    near["temp_hourly"]["temp_c"] = [None if t is None else max(t, 0.5) for t in near["temp_hourly"]["temp_c"]]
    for h in near["hourly"]:
        if h.get("temp_c") is not None:
            h["temp_c"] = max(h["temp_c"], 0.5)
    for d in near["daily"]:
        for k in ("tmin", "tmax"):
            if d.get(k) is not None:
                d[k] = max(d[k], 0.5)
    for style in ("clouds", "sky"):
        page = home(near, {"forecast_style": style})
        assert FREEZE not in strip(page, "h") and FREEZE not in strip(page, "d"), style


COLUMN = re.compile(r'<div class="cl" style="left:([\d.]+)px;width:([\d.]+)px;height:([\d.]+)px;[^"]*?background:linear-gradient\(to bottom,'
                    r'#(\w{6})(\w{2}) 0%,#\w{6}(\w{2}) 38%,#\w{6}(\w{2}) 100%\)')
FIGURE = re.compile(r'<span class="lb" style="left:(-?[\d.]+)px;top:(-?[\d.]+)px;width:44px;font-size:(\d+)px;(?:font-weight:500;)?'
                    r'color:(#[0-9a-fA-F]{6})">[^<]*\u00b0</span>')
# The nights behind the curve of the days (`nuitJours` of each theme).
BAND = re.compile(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" fill="(#0A1120|#12171C)" fill-opacity="([\d.]+)"/>')


def worst_on_columns(page: str, theme: str, key: str) -> tuple[float, int]:
    """The lowest contrast of the temperatures written on the columns of a strip of the clouds style, each on its ground at the top
    and at the foot of its figures: a card of the theme, the paint of its column at that height (its stops as drawn, read between
    them), and the band of a night over it there; and how many figures."""
    part = strip(page, key)
    columns = [(float(x), float(w), float(h), "#" + c, [int(a, 16) / 255 for a in stops]) for x, w, h, c, *stops in COLUMN.findall(part)]
    bands = [(float(x), float(y), float(w), float(h), c, float(a)) for x, y, w, h, c, a in BAND.findall(part)]
    worst, n = 99.0, 0
    for left, top, size, colour in FIGURE.findall(part):
        x, middle = float(left) + 22, float(top) + 0.6 * int(size)
        cx, cw, ch, paint, (a0, a1, a2) = next(col for col in columns if col[0] - 2 <= x <= col[0] + col[1] + 2)
        for y in (middle - 0.4 * int(size), middle + 0.4 * int(size)):  # the top and the foot of its figures
            f = min(max(y / ch, 0), 1)
            a = a0 + (a1 - a0) * f / 0.38 if f <= 0.38 else a1 + (a2 - a1) * (f - 0.38) / 0.62
            for card in CARDS[theme]:
                ground = over(card, paint, a)
                for bx, by, bw, bh, bc, ba in bands:
                    if bx <= x < bx + bw and by <= y <= by + bh:  # two nights meet at midnight: one of them
                        ground = tuple(g + (b - g) * ba for g, b in zip(ground, rgb(bc), strict=True))
                worst = min(worst, contrast(rgb(colour), ground))
        n += 1
    return worst, n


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("by", [0, 20, 35, -22])
def test_the_figures_of_the_clouds_style_read_on_their_columns_where_they_are(theme: str, by: int) -> None:
    """The colours of the table are made to read on the tiles of the classic style. On the columns of the clouds style, gold at the
    top of a sunny one and a deeper blue at night, the figures of the frost read at 4.05:1 at night and 2.15:1 by day where the
    hours of Val Thorens (-11 to -10 °C) are written (the review of 2026-12-20). Each figure is made to read where it is: at 4.5:1 at
    least on every card of the theme, in the hours and in the days, from Lorient as it is to 35 °C colder and 22 °C warmer."""
    page = home(colder(LORIENT, by), {"forecast_style": "clouds"}, dark=theme == "dark")
    for key in ("h", "d"):
        worst, n = worst_on_columns(page, theme, key)
        assert n >= 10 and worst >= 4.5, (key, n, round(worst, 2))
