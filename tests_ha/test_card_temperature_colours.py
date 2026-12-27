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
      scene: i.degrees.map((d) => (seaPanorama(c, {}, { temp_c: d, feels_like_c: d, weather_code: 0, is_day: true }, null, null).match(/<span style="color:#[0-9a-fA-F]{6}">[^<]*\\u00b0<\\/span>/g) || []).join(' ')),
    };
  }
  out.scene_grounds = SCENE_GROUNDS;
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
    # A break at the freezing point, not a step of the ramp: another hue, and a change ten times that of the next degree.
    assert abs(hue(cut[0]) - hue(cut[1])) > 30
    two = out["degrees"][list(DEGREES).index(2)]
    gap = [sum((a - b) ** 2 for a, b in zip(rgb(x), rgb(y), strict=True)) ** 0.5 for x, y in ((cut[0], cut[1]), (cut[1], two))]
    assert gap[0] > 10 * gap[1], gap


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
    # The reference shared with the website, the Android app and Meridien: a copy that strays from it fails.
    reference = json.loads((CARD_FILE.parents[3] / "docs" / "temperature-scale.json").read_text(encoding="utf-8"))
    assert {theme: scale[theme] for theme in ("dark", "light")} == {theme: reference[theme] for theme in ("dark", "light")}
    for theme in ("dark", "light"):
        frost_marks, above = scale[theme]["frost"], scale[theme]["above"]
        assert [d for d, _ in frost_marks] == sorted(d for d, _ in frost_marks) and frost_marks[-1][0] == 0
        assert above[0][0] == 1 and [d for d, _ in above] == sorted(d for d, _ in above)


def test_the_owners_scale_above_0() -> None:
    """The owner's words of 2026-12-27: blue, white at 14 \u00b0C, green from 18 to 20, yellow up to 24, red at 35."""
    by_degree = dict(zip(DEGREES, (c.upper() for c in colours()["dark"]["degrees"]), strict=True))
    assert (by_degree[14], by_degree[24]) == ("#FFFFFF", "#FFE600")
    assert by_degree[18] == by_degree[19] == by_degree[20] == "#1FE05A"
    assert all(215 <= hue(by_degree[d]) <= 232 for d in range(1, 14))
    assert hue(by_degree[35]) < 10


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_water_of_the_sea_takes_the_colour_of_its_degree(theme: str) -> None:
    out = colours()[theme]["water"]
    assert f'<span style="color:{out["colour"]}">14°</span>' in out["sea"]
    assert f'<b style="color:{out["colour"]}">14°</b>' in out["beach"]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_temperatures_of_the_scene_of_the_beach_read_on_its_veil(theme: str) -> None:
    """The scene of the beach is dark in both themes (white text on a navy veil): its air and its feels-like take the dark theme's
    colours, made to read at 4.5:1 on the veil over each of its skies and over the sea (`SCENE_GROUNDS`); as they are in the table,
    -10 °C read at 2.5:1 there."""
    out = colours()
    for d, spans in zip(DEGREES, out[theme]["scene"], strict=True):
        found = re.findall(r'<span style="color:(#[0-9a-fA-F]{6})">\u2212?\d+\u00b0</span>', spans)
        assert len(found) == 2, (d, spans)  # the air and the feels-like
        assert all(contrast(rgb(colour), rgb(g)) >= 4.5 for colour in found for g in out["scene_grounds"]), (d, found)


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


LABEL = re.compile(r'<span class="lb" style="left:(-?[\d.]+)px;top:(-?[\d.]+)px;width:(\d+)px;font-size:(\d+)px;[^"]*">(\u2212?\d+)\u00b0</span>')


def line_of_0(part: str) -> tuple[float, list[tuple[float, float]]]:
    """The height of the line of 0 in the strip (the top of its drawing and its y) and the stretches it is drawn over."""
    svg = next(s for s in part.split("<svg ")[1:] if FREEZE in s)
    top = float(re.search(r'style="top:(-?[\d.]+)(?:px)?"', svg).group(1))
    line = re.search(r'<line x1="([\d.]+)" y1="([\d.-]+)" x2="([\d.]+)"[^>]*stroke-dasharray="5 4"', svg)
    if line:
        return top + float(line.group(2)), [(float(line.group(1)), float(line.group(3)))]
    d = re.search(r'<path d="([^"]+)" fill="none"[^>]*stroke-dasharray="5 4"', svg).group(1)
    runs = re.findall(r"M([\d.-]+) ([\d.-]+)H([\d.-]+)", d)
    return top + float(runs[0][1]), [(float(a), float(b)) for a, _, b in runs]


@pytest.mark.parametrize(("style", "by"), [("clouds", 11), ("sky", 12)])
def test_the_line_of_0_gives_way_to_the_figures_written_across_it(style: str, by: int) -> None:
    """In the colour of 0 °C, the dashes of the line went through the figures written across it ("-4\u00b0" at 1.6:1 on the pixels
    they cross, 2026-12-20). Lorient 11 °C colder (12 for the drawn sky): figures near 0 °C are written on the line; it stops before each
    figure, over the width of its characters (Roboto: a digit 0.56 of the size, the minus 0.55, the degree 0.38) and the height of its
    digits, and goes on after it."""
    page = home(colder(LORIENT, by), {"forecast_style": style})
    across = 0
    for key in ("h", "d"):
        part = strip(page, key)
        y, runs = line_of_0(part)
        for left, top, width, size, txt in LABEL.findall(part):
            fs, middle = int(size), float(left) + int(width) / 2
            if not float(top) + 0.3 * fs <= y <= float(top) + 1.05 * fs:
                continue
            w = fs * (0.56 * sum(ch.isdigit() for ch in txt) + (0.55 if txt.startswith("\u2212") else 0) + 0.38)
            across += 1
            assert not any(a < middle + w / 2 and middle - w / 2 < b for a, b in runs), (key, txt, y, runs)
    assert across >= 2, across


@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_the_days_without_their_curve_mark_0_too(style: str) -> None:
    """An instance without the temperature of each hour (`temp_hourly`): the days keep their two curves, the high and the low. Lorient
    as it is: no line; 11 °C colder they go through 0 °C, and the line goes with them, with its "0°"."""
    mild, through = copy.deepcopy(LORIENT), colder(LORIENT, 11)
    for point in (mild, through):
        del point["temp_hourly"]
    assert FREEZE not in strip(home(mild, {"forecast_style": style}), "d")
    days = strip(home(through, {"forecast_style": style}), "d")
    assert days.count(FREEZE) == 1 and ">0\u00b0</text>" in days


@pytest.mark.parametrize("hours", [True, False])
@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_a_low_near_0_is_written_under_the_line_which_stays_whole_there(style: str, hours: bool) -> None:
    """The lows of the days from 0 °C up, written across the line of 0, looked as if they touched its dashes: they go just under
    it (the owner, 2026-12-27), on the curve and without it. Those of the frost and those clear of the line stay under their point."""
    under = 0
    for by in (-3, -1, 0, 1, 3):
        point = colder(LORIENT, by)
        # Its last two days 9 °C colder than Lorient's: the line is drawn, and the lows of the first days are near it.
        last = point["temp_hourly"]["temp_c"]
        last[-48:] = [None if t is None else t - 9 + by for t in last[-48:]]
        for d in point["daily"][-2:]:
            d["tmin"], d["tmax"] = d["tmin"] - 9 + by, d["tmax"] - 9 + by
        if not hours:
            del point["temp_hourly"]
        part = strip(home(point, {"forecast_style": style}), "d")
        y, _ = line_of_0(part)
        lows = [(float(top), int(size), txt) for _, top, _, size, txt in LABEL.findall(part) if int(size) in (13, 14)]
        assert lows
        for top, fs, txt in lows:
            if txt.startswith("\u2212"):
                continue
            assert top > y + 0.9 or top + 1.2 * fs < y - 0.9, (by, txt, top, y)
            under += abs(top - y - 2) < 0.15
    assert under >= 2, under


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


# A column of the clouds style: its tile under the header of the strip (`top`), and the body of the strip as far down (`pv-b`), where
# the figures are written.
COLUMN = re.compile(r'<div class="cl" style="left:([\d.]+)px;(?:top:([\d.]+)px;)?width:([\d.]+)px;height:([\d.]+)px;[^"]*?background:linear-gradient\(to bottom,'
                    r'([^)]*)\)')
STOP = re.compile(r"#(\w{6})(\w{2}) ([\d.]+)%")


def paint_of(gradient: str) -> tuple[str, list[tuple[float, float]]]:
    """The colour of the paint of a column and its stops as drawn: (offset in per cent, opacity)."""
    stops = STOP.findall(gradient)
    assert stops and len({c for c, _, _ in stops}) == 1, gradient
    return "#" + stops[0][0], [(float(o), int(a, 16) / 255) for _, a, o in stops]


def alpha_at(stops: list[tuple[float, float]], f: float) -> float:
    """The opacity of a paint `f` (0 to 1) down its column, read between its stops."""
    at = min(max(f, 0), 1) * 100
    for (o0, a0), (o1, a1) in zip(stops, stops[1:], strict=False):
        if at <= o1:
            return a0 + (a1 - a0) * (at - o0) / (o1 - o0) if o1 > o0 else a1
    return stops[-1][1]
FIGURE = re.compile(r'<span class="lb" style="left:(-?[\d.]+)px;top:(-?[\d.]+)px;width:44px;font-size:(\d+)px;(?:font-weight:500;)?'
                    r'color:(#[0-9a-fA-F]{6})">[^<]*\u00b0</span>')
# The nights behind the curve of the days (`nuitJours` of each theme).
BAND = re.compile(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" fill="(#0A1120|#12171C)" fill-opacity="([\d.]+)"/>')


def nights_under(bands: list[tuple[float, float, float, float, str, float]], x0: float, x1: float, y: float) -> list[Any]:
    """The bands of night under a figure from ``x0`` to ``x1`` at the height ``y``: none, the one it stands in (two nights meet at
    midnight: they cover it together), or, for a figure astride the edge of a band, the band and none: it is on both grounds."""
    hit = sorted((b for b in bands if b[0] < x1 and x0 < b[0] + b[2] and b[1] <= y <= b[1] + b[3]), key=lambda b: b[0])
    if not hit:
        return [None]
    reach = x0
    for b in hit:
        if b[0] <= reach:
            reach = max(reach, b[0] + b[2])
    return [hit[0]] if reach >= x1 else [hit[0], None]


def worst_on_columns(page: str, theme: str, key: str) -> tuple[float, int]:
    """The lowest contrast of the temperatures written on the columns of a strip of the clouds style, each on its ground at the top
    and at the foot of its figures: a card of the theme, the paint of its column at that height (its stops as drawn, read between
    them), and the band of a night over it there, over the whole width of the figures ("-18°" is 26 px wide at 15 px: a figure
    astride the edge of a band, or of two columns, is on both grounds, the review of 2026-12-20); and how many figures."""
    part = strip(page, key)
    body = re.search(r'<div class="pv-b" style="top:([\d.]+)px', part)
    shift = float(body.group(1)) if body else 0.0  # the figures and the nights are written in the body, that far down
    columns = [(float(x), float(top or 0) - shift, float(w), float(h), *paint_of(gradient)) for x, top, w, h, gradient in COLUMN.findall(part)]
    bands = [(float(x), float(y), float(w), float(h), c, float(a)) for x, y, w, h, c, a in BAND.findall(part)]
    worst, n = 99.0, 0
    for left, top, size, colour in FIGURE.findall(part):
        x, middle = float(left) + 22, float(top) + 0.6 * int(size)
        under = [col for col in columns if col[0] < x + 13 and x - 13 < col[0] + col[2]]
        assert under, (key, x)  # every figure is written on a column
        for _, ct, _, ch, paint, stops in under:
            for y in (middle - 0.4 * int(size), middle + 0.4 * int(size)):  # the top and the foot of its figures
                a = alpha_at(stops, (y - ct) / ch)
                for card in CARDS[theme]:
                    for band in nights_under(bands, x - 13, x + 13, y):
                        ground = over(card, paint, a)
                        if band:
                            ground = tuple(g + (b - g) * band[5] for g, b in zip(ground, rgb(band[4]), strict=True))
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
