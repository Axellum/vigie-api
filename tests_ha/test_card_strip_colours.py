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
from .test_card_temperature_colours import CARDS, colder, contrast, over, rgb, worst_on_columns

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

STEPS = {"wind": [20, 30, 40, 60], "gust": [20, 30, 40, 60], "rain": [0.1, 0.5, 1, 2, 4, 8, 16, 32], "chance": [30, 60], "sun": [1, 3, 6],
         "snow": [1, 5, 20]}
BELOW = {"wind": 19, "gust": 19, "rain": 0.05, "chance": 29, "sun": 0.9, "snow": 0.9}
DEGREES = range(-40, 46)
GOLD = {"dark": ("#FFC94A", 0.25), "light": ("#FFC94A", 0.35)}  # a sunny column of the clouds style
DAY_START = 1796972400  # 2026-12-11 07:00 UTC, the first step of LORIENT's `rain_hourly`
DASHES = ("\u2013", "\u2014", "\u2212")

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
    """LORIENT with unknown values: the wind of two hours, the rain of one, and the wind, rain and sunshine of a day."""
    point = copy.deepcopy(LORIENT)
    for i in (1, 2):
        point["hourly"][i].update(wind_kmh=None, wind_gust_kmh=None, wind_deg=None)
    point["hourly"][3].update(precipitation_mm=None, precipitation_probability_pct=None)
    point["daily"][2].update(wind_max=None, gust_max=None, wind_deg=None, rain_mm=None, sunshine_h=None)
    return point


@pytest.mark.parametrize("point", [LORIENT, holed()], ids=["real", "holed"])
@pytest.mark.parametrize("style", ["classic", "clouds", "sky"])
def test_no_dash_in_the_strips_of_the_three_styles(style: str, point: dict[str, Any]) -> None:
    page = home(point, {"forecast_style": style})
    for key in ("h", "d"):
        block = strip(page, key)
        assert 'class="kb"' not in block and 'class="rb"' not in block  # the bar of the days, the line under the rain
        words = text(block)
        assert not any(d in words for d in DASHES), (key, words)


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
    assert f'<span style="color:{tones["wind"][2]}">' in clouds and f'<small style="color:{tones["gust"][3]};font-weight:700">65</small>' in clouds
