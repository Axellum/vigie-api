"""The figures of the strips of the home page in the colours of their steps, and no dash (the owner, 2026-12-20: "A, the digit
coloured", the steps of the tables of the Sea and the Mountain with those the strips add, "steps yes, no setting"; "take the dash
away", the four of them: the bar of the classic days, the "-" of an unknown value, the dash between the wind and its gust in the
drawn sky, the line under the rain of the clouds style).

Each colour of a step reads at 4.5:1 at least on the grounds of the strips in both themes, worked out here: each card, and on it a
day's tile, a night's, and a sunny column of the clouds style (the gold of the sun at 25 %, 35 % in the light theme). Under the first
step a figure keeps the colour of its text. The rain of a day takes the class of the radar of its wettest hour. The temperatures keep
the colours of their scale (the owner, 2026-12-20: "the proposal", seen on a board of the classic style in the cold): in the classic
style they read on the card and its tiles as they are, and the clouds style makes each read on its column where it is written. The
card runs in Node outside a browser.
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
from .test_card_season import text
from .test_card_sky_style import LORIENT, home
from .test_card_temperature_colours import (
    BAND,
    CARDS,
    COLUMN,
    alpha_at,
    colder,
    contrast,
    nights_under,
    over,
    paint_of,
    rgb,
    worst_on_columns,
)

CARD_TEXT = CARD_FILE.read_text(encoding="utf-8")

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

STEPS = {"wind": [20, 30, 40, 60], "gust": [20, 30, 40, 60], "rain": [0.1, 0.5, 1, 2, 4, 8, 16, 32], "chance": [30, 60], "sun": [1, 3, 6],
         "snow": [1, 5, 20]}
BELOW = {"wind": 19, "gust": 19, "rain": 0.05, "chance": 29, "sun": 0.9, "snow": 0.9}
DEGREES = range(-40, 46)
GOLD = {"dark": ("#FFC94A", 0.25), "light": ("#FFC94A", 0.35)}  # a sunny column of the clouds style
DAY_START = 1796972400  # 2026-12-11 07:00 UTC, the first step of LORIENT's `rain_hourly`
DASHES = ("\u2013", "\u2014", "\u2212", "--")
LONE_HYPHEN = re.compile(r"(?<![\w\u00b0])-(?![\w])")  # a hyphen on its own, not in a word nor before a figure

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, out = {};
  for (const dark of [true, false]) {
    const P = makeContext('fr', dark, 412, null, { type: 'custom:vigie-card' }).P, tones = {}, below = {};
    for (const [kind, vs] of Object.entries(i.steps)) { tones[kind] = vs.map((v) => stripTone(P, kind, v)); below[kind] = stripTone(P, kind, i.below[kind]); }
    out[dark ? 'dark' : 'light'] = { texte: P.texte, night: P.lueurNuit, tones, below, temps: i.degrees.map((d) => tempColour(P, d)) };
  }
  return JSON.stringify(out);
})()`, context));
"""


def colours() -> dict[str, Any]:
    payload = {"steps": STEPS, "below": BELOW, "degrees": list(DEGREES)}
    result = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True,
                            encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def hue(hex_colour: str) -> float:
    return colorsys.rgb_to_hls(*rgb(hex_colour))[0] * 360


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_each_figure_of_the_strips_reads_at_4_5_to_1_on_their_grounds(theme: str) -> None:
    out = colours()[theme]
    gold, share = GOLD[theme]
    grounds = [g for card in CARDS[theme] for g in (rgb(card), over(card, out["texte"], 15 / 255), over(card, out["night"], 36 / 255),
                                                    over(card, gold, share))]
    inks = [(kind, v, c) for kind, cs in out["tones"].items() for v, c in zip(STEPS[kind], cs, strict=True)]
    worst = min((contrast(rgb(c), g), kind, v, c) for kind, v, c in inks for g in grounds)
    assert worst[0] >= 4.5, worst


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_a_day_without_sun_of_the_classic_style_reads_on_its_tile(dark: bool) -> None:
    """Its "0 h" in the muted grey of the theme, made to read at 4.5:1 on the card and the tiles (measured at 3.9:1 in the dark
    theme on 2026-12-20, in Chromium)."""
    theme = "dark" if dark else "light"
    out = colours()[theme]
    gold, share = GOLD[theme]
    grounds = [g for card in CARDS[theme] for g in (rgb(card), over(card, out["texte"], 15 / 255), over(card, out["night"], 36 / 255),
                                                    over(card, gold, share))]
    point = copy.deepcopy(LORIENT)
    point["daily"][2]["sunshine_h"] = 0.0
    days = strip(home(point, {"forecast_style": "classic"}, dark=dark), "d")
    inks = re.findall(r'<span class="ks" style="color:(#[0-9A-Fa-f]{6})">(?:(?!</span>).)*?0 h</span>', days)
    assert inks, "no day without sun"
    worst = min(contrast(rgb(ink), g) for ink in inks for g in grounds)
    assert worst >= 4.5, (inks, round(worst, 2))


def lab(hex_colour: str) -> tuple[float, float, float]:
    """CIE L*a*b* (D65) of an sRGB colour."""
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb(hex_colour)]
    x = (0.4124 * lin[0] + 0.3576 * lin[1] + 0.1805 * lin[2]) / 0.95047
    y = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    z = (0.0193 * lin[0] + 0.1192 * lin[1] + 0.9505 * lin[2]) / 1.08883
    f = [v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116 for v in (x, y, z)]
    return 116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_temperatures_of_the_classic_tiles_are_those_of_their_scale_and_read_on_the_card_and_both_tiles(theme: str) -> None:
    """In their own colours, not lightened for the gold of the clouds style, which the classic tiles never have: they read at 4.5:1
    on each card and on a day's tile and a night's over it, and -5, -10 and -15 stay apart as in their scale (a colour difference of 6 at least,
    7.9 between -5 and -10 in the light theme: 1.9 in the dark theme when they were lightened for the gold)."""
    out = colours()[theme]
    grounds = [g for card in CARDS[theme] for g in (rgb(card), over(card, out["texte"], 15 / 255), over(card, out["night"], 36 / 255))]
    worst = min((contrast(rgb(c), g), d, c) for d, c in zip(DEGREES, out["temps"], strict=True) for g in grounds)
    assert worst[0] >= 4.5, worst
    temps = dict(zip(DEGREES, out["temps"], strict=True))
    for a, b in ((-5, -10), (-10, -15)):
        gap = sum((p - q) ** 2 for p, q in zip(lab(temps[a]), lab(temps[b]), strict=True)) ** 0.5
        assert gap >= 6, (a, b, temps[a], temps[b], gap)


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_figure_under_the_first_step_keeps_its_text_colour_and_each_step_has_its_own(theme: str) -> None:
    out = colours()[theme]
    assert all(c is None for c in out["below"].values()), out["below"]
    for kind, cs in out["tones"].items():
        assert len(set(cs)) == len(cs), (kind, cs)
    assert all(240 <= hue(c) <= 275 for c in out["tones"]["snow"])  # lavender, apart from the blues of the rain
    assert all(30 <= hue(c) <= 50 for c in out["tones"]["sun"])  # golds
    assert out["tones"]["chance"] == out["tones"]["rain"][:2]  # the first two classes of the radar


FIRST_CLASS = r"""
const fs = require('fs'), vm = require('vm');
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
process.stdout.write(vm.runInContext(`JSON.stringify(Object.fromEntries([true, false].map((dark) => {
  const c = makeContext('fr', dark, 412, null, { type: 'custom:vigie-card' }), theme = dark ? 'dark' : 'light';
  return [theme, { rain: SCALES.rain[theme], chance: SCALES.chance[theme], radar: RAIN_SCALE.map(([, k]) => k),
                   table: toned(c, '0,2', 'rain', 0.2, null), tableChance: toned(c, '40', 'chance', 40, null) }];
})))`, context));
"""


def test_the_first_class_of_the_radar_is_written_in_the_owners_blue_in_the_light_theme() -> None:
    """The owner, 2026-12-21 at 10:38, asked "the very light rain (0.1 mm/h) is too pale in the light theme: which tint? (now
    #536772)": "A #356d8b (Recommandé)". #536772 was the first class of the radar, #a6cee3, darkened until it read at 4.5:1 on
    the grounds of the strips. #356d8b is now the base of that class in the light theme, and of the chance of 30 % with it (the
    same class, one scale everywhere); the radar keeps its colours, the dark theme its #a6cee3. The rule of 4.5:1 stays: #356d8b
    reads at 4.497:1 on a night's tile over the light card #fafafa, so the strips write it 5 % darker, #326884 (4.84:1 at worst,
    #536772 read 4.70:1 there), and the tables of the Sea and the Mountain #2d5d76 (4.81:1 on their worst ground, the chosen hour
    under the accent of the light theme darkened on 2026-12-22, where #30627d fell to 4.46:1; #4b5d66 before); the chosen hour of
    the Sea table of the dark theme, drawn in the colour of the text, takes #356d8b as it is."""
    result = subprocess.run(["node", "-e", FIRST_CLASS, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    light, dark = out["light"], out["dark"]
    assert light["rain"] == ["#356d8b", *light["radar"][1:]] and light["chance"] == light["rain"][:2]
    assert dark["rain"] == dark["radar"] and dark["rain"][0] == "#a6cee3" and dark["chance"] == dark["rain"][:2]
    tones = colours()
    assert tones["light"]["tones"]["rain"][0] == "#326884" and tones["light"]["tones"]["chance"][0] == "#326884"
    assert tones["dark"]["tones"]["rain"][0] == "#a6cee3" and tones["dark"]["tones"]["chance"][0] == "#a6cee3"
    assert "--t:#2d5d76;" in light["table"] and "--t:#2d5d76;" in light["tableChance"]
    assert "--ti:#356d8b" in dark["table"] and "--t:#a6cee3;" in dark["table"]



@pytest.mark.parametrize("by", [0, 20], ids=["mild", "frost"])
@pytest.mark.parametrize("style", ["classic", "clouds"])
def test_every_temperature_written_in_the_strips_reads_where_it_is(style: str, by: int) -> None:
    """The hours and the days, the peaks and dips of the one curve of the days alike (Lorient, and colder by 20: its frost). In the
    classic style each takes the colour of its scale; in the clouds style each is made to read on its column where it is written
    (`tempOnGlow`)."""
    temps = dict(zip(DEGREES, colours()["dark"]["temps"], strict=True))
    page = home(colder(LORIENT, by), {"forecast_style": style})
    for key in ("h", "d"):
        found = re.findall(r'color:(#[0-9a-fA-F]{6})">([-\u2212]?\d+)\u00b0<', strip(page, key))
        assert len(found) > 5, (key, found)
        if style == "classic":
            wrong = [(deg, col) for col, deg in found if col != temps[int(deg.replace("\u2212", "-"))]]
            assert not wrong, (key, wrong)
        else:
            worst, n = worst_on_columns(page, "dark", key)
            assert n > 5 and worst >= 4.5, (key, n, worst)


# The line of sunshine of a day of the clouds style: its colour (none for an unknown sunshine) and its words.
SUN_LINE = re.compile(r'<span class="ds"(?: style="color:(#[0-9a-fA-F]{6})")?>(?:<i [^>]*></i>)?([^<]*)</span>')


def sunny() -> dict[str, Any]:
    """LORIENT with sunny days (made up): up to 8.2 h of sunshine in days of 8 h 40 of daylight, and 0 h on the second."""
    point = copy.deepcopy(LORIENT)
    for d, h in zip(point["daily"], (8.2, 0.0, 7.6, 1.5, 3.2, 6.4, 8.0, 0.5), strict=False):
        d["sunshine_h"] = h
    return point


@pytest.mark.parametrize("squeeze", [0, 200], ids=["roomy", "snug"])
@pytest.mark.parametrize("point", [LORIENT, sunny()], ids=["real", "sunny"])
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_line_of_sunshine_of_the_days_of_the_clouds_style_reads_on_its_column(theme: str, point: dict[str, Any], squeeze: int) -> None:
    """The line of sunshine of each day of the clouds style is written under the icon of the day (the name of the day is in the
    header over the column): the icon 3 px down the body, then 1 px, then the line, 14 px tall (`.aere .dh .ds`): 38 to 52 px down
    with the icons at full size (34 px), 34 to 48 px with the icons 4 px smaller (`snug`, measured in Chromium at 412 px). It was
    read 4 px above that, in both (the review of 2026-12-20). There, the gold of a sunny column is stronger than on the grounds the
    steps are made for: in the colours of their steps, 7 to 9 h read at 2.9:1 to 3.5:1 there in the dark theme (the review of
    2026-12-20), and "0 h" at 3.3:1; under the headers, on the top of the tile (0.62 of gold), even white read at 4.3:1 on the
    made-up day of 8.2 h of sunshine. Each reads at 4.5:1 at least, on every card of the theme, 2 px above and below the line, on
    the paint of its column as it is drawn (its stops read between them) and on the top of a night where it reaches it."""
    assert ".aere .dh .ds{display:flex;align-items:center;gap:3px;height:14px;" in CARD_TEXT and ".dh{display:flex;flex-direction:column;align-items:center;gap:1px}" in CARD_TEXT
    part = strip(home(point, {"forecast_style": "clouds"}, dark=theme == "dark", squeeze=squeeze), "d")
    icons = {int(s) for s in re.findall(r'<div class="gr" style="top:3px;[^"]*"><div class="dh"><svg width="(\d+)"', part)}
    assert icons == ({30} if squeeze else {34}), icons
    top = 3 + icons.pop() + 1  # the line, 14 px tall from there
    columns, lines = COLUMN.findall(part), SUN_LINE.findall(part)
    bands = [(float(x), float(y), float(w), float(h), c, float(a)) for x, y, w, h, c, a in BAND.findall(part)]
    assert len(lines) == len(columns) >= 5 and bands, (len(lines), len(columns), len(bands))
    worst: tuple[float, str, str] = (99.0, "", "")
    seen = 0
    for (left, _, width, height, gradient), (colour, words) in zip(columns, lines, strict=True):
        if not colour:
            continue
        paint, stops = paint_of(gradient)
        # Behind the line, 2 px above and below it, the paint of its foot (`SUN_LINE`): the place the card reads the line at.
        assert [round(o * float(height) / 100) for o, _ in stops[1:3]] == [top - 2, top + 16], (stops, height, top)
        x = float(left) + float(width) / 2
        for y in (top - 2, top + 14 + 2):
            a = alpha_at(stops, y / float(height))
            for card in CARDS[theme]:
                for band in nights_under(bands, x - 24, x + 24, y):
                    ground = over(card, paint, a)
                    if band:
                        ground = tuple(g + (b - g) * band[5] for g, b in zip(ground, rgb(band[4]), strict=True))
                    worst = min(worst, (round(contrast(rgb(colour), ground), 2), words, colour))
        seen += 1
    assert seen >= 5 and worst[0] >= 4.5, (seen, worst)


def test_an_amount_of_the_hours_of_the_drawn_sky_under_a_tenth_takes_the_first_class_of_the_rain() -> None:
    """From 0.05 to 0.099 mm in an hour, the drawn sky writes "0,1 mm" under its case, in the first class of the rain, as the
    amount of the case of now (the review of 2026-12-20: it had no colour, `color:null`). Made up: 0.07 mm in the quarter hour
    from 08:30 to 08:45 UTC, the second case."""
    point = copy.deepcopy(LORIENT)
    for s in point["short_term"]["steps"]:
        if s["time_utc"] == DAY_START + 3600 + 2700:
            s.update(precipitation="rain", rain_mm=0.07)
    hours = strip(home(point), "h")
    found = re.findall(r'<span class="lb2 sk-t" style="left:[\d.]+px;width:60px;text-align:center;top:[\d.]+px;color:([^"]+)">0,1&nbsp;mm</span>', hours)
    assert found == [colours()["dark"]["tones"]["rain"][0]], found
    assert "color:null" not in hours


def rainy_days() -> dict[str, Any]:
    """LORIENT with two wet days: the 13th 12 mm with its wettest hour at 3 mm, the 14th 12 mm with one hour at 10 mm (made up)."""
    point = copy.deepcopy(LORIENT)
    steps = point["rain_hourly"]["mm_per_step"]
    for k in range(40, 88):  # the 13th and the 14th, local time (UTC+1)
        steps[k] = 0.0
    steps[50], steps[70] = 3.0, 10.0
    for d in point["daily"]:
        if d["date"] in ("2026-12-13", "2026-12-14"):
            d["rain_mm"] = 12.0
    return point


def test_the_rain_of_a_day_takes_the_class_of_its_wettest_hour_in_the_three_styles() -> None:
    tones = colours()["dark"]["tones"]["rain"]
    green, orange = tones[STEPS["rain"].index(2)], tones[STEPS["rain"].index(8)]
    point = rainy_days()
    classic = strip(home(point, {"forecast_style": "classic"}), "d")
    found = re.findall(r'<span class="kr" style="color:(#[0-9a-f]{6})">.*?12&nbsp;mm', classic)
    assert found[:2] == [green, orange], found
    for style in ("clouds", "sky"):
        days = strip(home(point, {"forecast_style": style}), "d")
        amounts = re.findall(r'<b class="dm" style="color:(#[0-9a-fA-F]{6})">12&nbsp;mm</b>', days)
        assert amounts == [green, orange], (style, amounts)


def holed() -> dict[str, Any]:
    """LORIENT with unknown values: the wind of two hours, the rain of one, the temperature of one, and the wind, rain and sunshine
    of a day."""
    point = copy.deepcopy(LORIENT)
    for i in (1, 2):
        point["hourly"][i].update(wind_kmh=None, wind_gust_kmh=None, wind_deg=None)
    point["hourly"][3].update(precipitation_mm=None, precipitation_probability_pct=None)
    point["hourly"][5].update(temp_c=None, feels_like_c=None)
    point["daily"][2].update(wind_max=None, gust_max=None, wind_deg=None, rain_mm=None, sunshine_h=None)
    return point


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
@pytest.mark.parametrize("point", [LORIENT, holed()], ids=["real", "holed"])
@pytest.mark.parametrize("config", [{"forecast_style": "classic"}, {"forecast_style": "clouds"}, {"forecast_style": "sky"},
                                    {"forecast_style": "sky", "sky_wind": "pills"}, {"forecast_style": "sky", "sky_wind": "line"}],
                         ids=["classic", "clouds", "sky", "sky-pills", "sky-line"])
def test_no_dash_in_the_strips_of_the_three_styles(config: dict[str, str], point: dict[str, Any], dark: bool) -> None:
    """No dash written, nor drawn: the bar of the classic days (a range in per cent of the column) and the line under the rain of
    the clouds style (in the colour of the hollows, `creux`) under any name of class; an unknown value is left out, not "NaN"."""
    page = home(point, config, dark=dark)
    for key in ("h", "d"):
        block = strip(page, key)
        assert 'class="kb"' not in block and 'class="rb"' not in block  # the bar of the days, the line under the rain
        assert not re.search(r'<i [^>]*style="left:[\d.]+%;width:[\d.]+%', block), key  # the bar, by another name
        assert "#3A4654" not in block and "#C9D1DA" not in block, key  # the line, by another name
        assert "NaN" not in block and "undefined" not in block and "null" not in block, key
        words = text(block)
        assert not any(d in words for d in DASHES) and not LONE_HYPHEN.search(words), (key, words)


def test_each_kind_of_figure_takes_the_colour_of_its_step() -> None:
    """A colour of a step worked out and not written is caught (the review of 2026-12-20 left aside: the chance of rain, the
    sunshine, the snow, the rain of the hours, the wind and the gust of the days). Made up: an hour of 2.5 mm, a dry hour with a
    chance of 70 %, a day of 6 cm of snow, 6.6 h of sunshine, wind 45 km/h and gusts 65, a day of 3 mm with a chance of 70 % (written
    where the tile of a day has room, 96 px); 2.4 mm/h in the case of now of the drawn sky."""
    tones = colours()["dark"]["tones"]
    point = copy.deepcopy(LORIENT)
    point["hourly"][2].update(precipitation_mm=2.5, precipitation_probability_pct=70)  # the 2 mm step
    point["hourly"][4].update(precipitation_mm=0.0, precipitation_probability_pct=70)  # the 60 % step
    point["daily"][3].update(snowfall_cm=6.0, wind_max=45.0, gust_max=65.0, sunshine_h=6.6)
    point["daily"][4].update(rain_probability_pct=70, rain_mm=3.0, snowfall_cm=0.0)
    classic = home(point, {"forecast_style": "classic"})
    hours, days = strip(classic, "h"), strip(classic, "d")
    assert f'<span class="kp" style="color:{tones["rain"][3]}">' in hours
    assert f'<span class="kp" style="color:{tones["chance"][1]};font-weight:500">70&nbsp;%</span>' in hours
    icon = "(?:<svg .*?</svg>)?"  # the flake, the sun
    assert re.search(f'<span class="kr" style="color:{tones["snow"][1]}">{icon}6&nbsp;cm</span>', days)
    assert re.search(f'<span class="ks" style="color:{tones["sun"][2]}">{icon}7 h</span>', days)
    assert f'<span class="vt2" style="color:{tones["wind"][2]}">45<small>' in days
    assert f'<small class="kg" style="color:{tones["gust"][3]};font-weight:700">raf. 65</small>' in days
    wide = strip(home(point, {"forecast_style": "classic"}, width=1000), "d")
    assert f'<small style="color:{tones["chance"][1]}">70&nbsp;%</small>' in wide
    clouds = home(point, {"forecast_style": "clouds"})
    assert f'<span class="pc" style="color:{tones["chance"][1]}">70&nbsp;%' in strip(clouds, "h")
    # The sunshine of the days of the clouds style, from the gold of its step (lightened on its column), never the grey of the text.
    suns = [(colour, int(h)) for colour, words in SUN_LINE.findall(strip(clouds, "d")) for h in re.findall(r"(\d+) h", words)]
    assert sum(h >= 1 for _, h in suns) >= 4, suns
    assert all(30 <= hue(colour) <= 55 for colour, h in suns if h >= 1), suns
    # The rain of the case of now of the drawn sky: its strongest rate, 2.4 mm/h (the radar's 5 minutes).
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.0, 0.0, 2.4, 2.4, 1.2] + [0.0] * (len(point["rain_nowcast"]["rate_5m_mm_h"]) - 5)
    sky = strip(home(point), "h")
    assert re.search(rf'text-align:right;top:[\d.]+px;color:{tones["rain"][3]}">0,5&nbsp;mm</span>', sky)


def test_an_unknown_wind_is_left_out_not_dashed() -> None:
    point = holed()
    classic = strip(home(point, {"forecast_style": "classic"}), "h")
    assert classic.count('<span class="kv"></span>') == 2
    clouds = strip(home(point, {"forecast_style": "clouds"}), "h")
    assert clouds.count('<div class="vt"><span></span></div>') == 2


def test_the_wind_and_the_gust_of_an_hour_take_the_colours_of_their_steps() -> None:
    tones = colours()["dark"]["tones"]
    point = copy.deepcopy(LORIENT)
    point["hourly"][2].update(wind_kmh=45.0, wind_gust_kmh=65.0)  # made up
    classic = strip(home(point, {"forecast_style": "classic"}), "h")
    assert f'<span class="kv" style="color:{tones["wind"][2]}">' in classic  # 40 km/h step
    assert f'<small class="kg" style="color:{tones["gust"][3]};font-weight:700">raf. 65</small>' in classic  # 60 km/h step
    clouds = strip(home(point, {"forecast_style": "clouds"}), "h")
    # The gust of the clouds style written as in the classic one (since 2026-12-20, 5 km/h or more above the wind).
    assert f'<span style="color:{tones["wind"][2]}">' in clouds and f'<small style="color:{tones["gust"][3]};font-weight:700">raf.&nbsp;65</small>' in clouds
