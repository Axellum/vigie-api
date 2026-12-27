"""The colours of the tables of the Sea and Mountain pages: the owner's choice of 2026-12-20, "A, the digit coloured". Only the
digit takes the colour of its step, it is still written; the first step keeps the colour of the text. The steps are those of the
card for the wind (six, on Beaufort's), the ramp of the temperature of the Vigie website, the blues of the card for the rain,
the classes of Douglas for the waves and the foot and the top of the station for the freezing level, in one table of the card
(`SCALES`), for the hours and the days of the home page too. Each coloured digit reads at 4.5:1 at least where it is written, in
both themes and on the chosen hour. The tables are drawn by Node outside a browser.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

T0 = 1_797_300_000  # an hour of 2026-12-14, any: the colours do not depend on it
# One value per column (9 columns on a card of 720 px), across the steps of each scale.
WIND = [5, 19.9, 20, 28, 29, 45, 62, 75, None]
GUST = [12, 21, 28, 33, 41, 59, 62, 90, 18]
RAIN = [0, 0.04, 0.05, 0.4, 0.5, 1, 3, 9, 40]
WAVES = [0.2, 0.49, 0.5, 1.2, 1.3, 2.6, 4.2, 7, None]
AIR = [-14, -3, 0, 6, 12, 18, 25, 33, 40]
TIDE = [-1.2, -0.4, 0, 0.3, 1, 1.8, 2.5, 3.1, 4]
FOOT, TOP = 1350, 2400
# The levels agree with the temperatures of the top (TOP_TEMP) and of the foot (FOOT_TEMP): a level the temperatures contradict is
# replaced by what they say (``test_card_mountain_freezing_guard.py``). 2 400 m at the 4th hour, where the top is at 3 °C: 2 000 m
# was below a top above 0 °C (until 2026-12-21).
ISO = [800, 1350, 1351, 2400, 2400, 2401, 3500, 4200]
TOP_TEMP = [-12, -4, 0, 3, 9, 15, 22, 30]
FOOT_TEMP = [-3, 0, 2, 6, 11, 17, 24, 31]  # at or below 0 °C under a level at or below the foot, above 0 °C under a higher one

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, out = { scales: SCALES, grounds: TONE_GROUNDS, rain_scale: SKY_RAIN, accent: { dark: PALETTES.dark.accent, light: PALETTES.light.accent } };
  for (const dark of [true, false]) {
    const c = makeContext('fr', dark, 720, null, { type: 'custom:vigie-card' });
    c.seaIndex = i.picked;
    const hours = i.wind.map((w, k) => ({ t: i.t0 + k * 3600,
      air: { temp_c: i.air[k], precipitation_mm: i.rain[k], weather_code: 3, is_day: 1 },
      sea: { wind: { speed_kmh: w, gust_kmh: i.gust[k], from_deg: 270 }, waves: { height_m: i.waves[k] }, tide: { height_m: i.tide[k] } } }));
    const rows = i.iso.map((f, k) => ({ t: i.t0 + k * 3600,
      top: { temp_c: i.top_temp[k], weather_code: 3, is_day: 1, wind_kmh: i.mwind[k], wind_gust_kmh: i.mgust[k], precipitation_mm: i.mrain[k], freezing_level_m: f },
      base: { temp_c: i.foot_temp[k] } }));
    const S = { top_m: i.top, base_m: i.foot };
    c.knots = false;
    const sea = marineTable(c, hours);
    c.knots = true;
    const knots = marineTable(c, hours, true);
    out[dark ? 'dark' : 'light'] = { sea, knots, mountain: mountainTable(c, rows, 0, S), bare: mountainTable(c, rows, 0, {}), texte: c.P.texte };
  }
  return JSON.stringify(out);
})()`, context));
"""


def render(picked: int = 4) -> dict[str, Any]:
    payload = {
        "t0": T0, "picked": picked, "wind": WIND, "gust": GUST, "rain": RAIN, "waves": WAVES, "air": AIR, "tide": TIDE, "iso": ISO,
        "top": TOP, "foot": FOOT,
        "top_temp": TOP_TEMP, "foot_temp": FOOT_TEMP,  # the top and the foot of the station, their own temperatures
        "mwind": [10, 22, 35, 50, 65, 15, 25, 5], "mgust": [25, 18, 44, 61, 80, 19, 31, 12],
        "mrain": [0, 1.2, 0.3, 6, 0, 0.1, 2, 0],
    }
    result = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True,
                            encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def luminance(hex_colour: str) -> float:
    def channel(v: int) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    x, y = luminance(a), luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def rgb(hex_colour: str) -> tuple[int, int, int]:
    return tuple(int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def blend(top: tuple[int, ...], under: tuple[int, ...], alpha: float) -> tuple[float, ...]:
    return tuple(alpha * x + (1 - alpha) * y for x, y in zip(top, under, strict=True))


def hexed(colour: tuple[float, ...]) -> str:
    return "#" + "".join(f"{round(x):02x}" for x in colour)


TONED = re.compile(r'<(span|b|i) class="ton" style="--t:(#[0-9a-fA-F]{6})">([^<]*)</\1>')


def cells(table: str) -> list[list[str]]:
    """The cells of each column (a button per hour), in the order of its rows."""
    columns = re.findall(r'<button type="button" data-(?:marine|mtn)-hour="\d+"[^>]*>(.*?)</button>', table)
    return [re.findall(r"<span(?: class=\"[^\"]*\")?>(.*?)</span>(?=<span|$)", column) for column in columns]


def tone(cell: str) -> str | None:
    """The colour of the figure of a cell on its table, or None when it keeps the colour of the text."""
    m = TONED.search(cell)
    return m.group(2) if m else None


def test_one_table_of_scales() -> None:
    out = render()
    scales = out["scales"]
    # The wind on six steps of Beaufort's (the owner, 2026-12-20: "C"); under 20 km/h no colour. The waves keep their own colours.
    for kind in ("wind", "gust"):
        assert scales[kind]["from"] == [20, 29, 39, 50, 62, 75]
        assert scales[kind]["dark"] == ["#A6C8C4", "#E3CF63", "#F4A64A", "#F4795A", "#F0587A", "#D45FC0"]
        assert scales[kind]["light"] == ["#476B72", "#8A6A00", "#B45309", "#C42B2B", "#B3123F", "#A21CAF"]
    assert scales["waves"]["dark"] == ["#3a9bb5", "#4f7fd0", "#8d5fcf", "#d04a8c"]
    assert scales["waves"]["light"] == ["#3f9fb8", "#2f5fa8", "#6b3fa0", "#b0287a"]
    assert scales["waves"]["from"] == [0.5, 1.25, 2.5, 4]  # the classes of Douglas, from "slight"
    assert scales["rain"]["from"] == [m for m, _ in out["rain_scale"]] and scales["rain"]["dark"] == [k for _, k in out["rain_scale"]]
    assert scales["temp"]["from"] == [-10, 0, 14, 19, 24, 35] and scales["temp"]["ramp"] is True
    assert scales["iso0"]["station"] is True


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_each_coloured_digit_reads_at_4_5_to_1_where_it_is_written(theme: str) -> None:
    out = render()
    grounds = out["grounds"][theme]
    found = 0
    for name in ("sea", "knots", "mountain"):
        for _, t, figure in TONED.findall(out[theme][name]):
            found += 1
            for ground in grounds:  # the table, and its chosen hour
                assert contrast(t, ground) >= 4.5, (name, figure, t, ground)
    assert found > 40
    # The grounds stand for the real ones, worked out here from the card: the track of the table over the background of the card
    # (Home Assistant's default, the card's own, a black one; white or nearly in the light theme), and the chosen
    # hour, the accent at 20 % over that track.
    source = CARD_FILE.read_text(encoding="utf-8")
    alpha = re.search(r"piste: this\._dark \? 'rgba\(255,255,255,(\.\d+)\)' : 'rgba\(0,0,0,(\.\d+)\)'", source)
    mix = re.search(r"\.mc-hours button\[aria-pressed=true\]\{[^}]*color-mix\(in srgb,var\(--vc-accent\) (\d+)%,transparent\)", source)
    assert alpha and mix
    white, black = (255, 255, 255), (0, 0, 0)
    cards, over, a = (["#1c1c1c", "#19232e", "#000000"], white, float(alpha.group(1))) if theme == "dark" else (["#ffffff", "#fafafa"], black, float(alpha.group(2)))
    for card in cards:
        track = blend(over, rgb(card), a)
        for ground in (track, blend(rgb(out["accent"][theme]), track, int(mix.group(1)) / 100)):
            for _, t, figure in TONED.findall(out[theme]["mountain"]) + TONED.findall(out[theme]["sea"]):
                assert contrast(t, hexed(ground)) >= 4.5, (card, figure, t, hexed(ground))


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_sea_table_colours_each_figure_by_its_step(theme: str) -> None:
    table = render()[theme]["sea"]
    columns = cells(table)
    assert len(columns) == 9
    air, rain, wind, gust, waves, tide = ([column[k] for column in columns] for k in range(1, 7))
    # The wind: no colour under 20 km/h, then one colour per step; a gap stays empty (no dash, the owner, 2026-12-20).
    # 19.9 is written 20 and has none: the step is that of the exact speed, in the tile over the table as in it.
    assert [tone(x) is not None for x in wind] == [False, False, True, True, True, True, True, True, False] and wind[1] == "20"
    assert wind[8] == ""
    assert tone(wind[2]) == tone(wind[3]) and len({tone(x) for x in wind[3:8]}) == 5
    assert [tone(x) is not None for x in gust] == [False, True, True, True, True, True, True, True, False]
    assert tone(gust[1]) == tone(wind[2])  # the gusts on the same steps as the wind
    # The rain of the hour: "0" without colour, then its classes, by the figure as written (0.05 mm is "0,1").
    assert rain[0] == "0" and rain[1] == "0" and tone(rain[1]) is None
    assert TONED.search(rain[2]).group(3) == "0,1"
    assert all(tone(x) for x in rain[2:]) and tone(rain[2]) == tone(rain[3])  # 0.1 and 0.4 mm: the same class
    assert len({tone(x) for x in rain[2:]}) == 6
    # The waves: calm or smooth (under 0.5 m) without colour, then by the classes of Douglas.
    assert [tone(x) is not None for x in waves] == [False, True, True, True, True, True, True, True, False]  # 0.49 is written 0,5
    assert tone(waves[3]) != tone(waves[4]) != tone(waves[5]) != tone(waves[6])
    # The air on the ramp of the temperature, every figure; the tide never.
    assert all(tone(x) for x in air) and len({tone(x) for x in air}) >= 8
    assert not any(tone(x) for x in tide)
    # The figure stays written, in the colour of its step.
    assert TONED.search(wind[5]).group(3) == "45"


def test_the_wind_in_knots_keeps_the_steps_of_its_kilometres() -> None:
    columns = cells(render()["dark"]["knots"])
    direction, wind = [c[0] for c in columns], [c[1] for c in columns]
    assert not any(tone(x) for x in direction)
    assert TONED.search(wind[2]).group(3) == "11"  # 20 km/h, the first coloured step
    assert tone(wind[1]) is None  # 19.9 km/h


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_mountain_table_colours_its_figures_the_snow_and_the_freezing_level_by_the_station(theme: str) -> None:
    out = render()[theme]
    columns = cells(out["mountain"])
    assert len(columns) == 8
    top_temp, wind, mm, iso = ([column[k] for column in columns] for k in (1, 3, 4, 5))
    assert all(tone(x) for x in top_temp)
    # The wind and its gusts, each by its step, the figure in bold either way.
    assert wind[0] == '<b>10</b>' + TONED.search(wind[0]).group(0) and TONED.search(wind[0]).group(1) == "i"
    assert TONED.search(wind[1]).group(1) == "b" and wind[1].endswith("<i>/18</i>")
    assert wind[7] == "<b>5</b><i>/12</i>"
    # The rain in its classes, the snow (the top at 0 °C and under) in the colour of the text, as its bar.
    assert mm[0] == "0" and mm[4] == "0"
    assert tone(mm[3]) and tone(mm[6]) and tone(mm[3]) != tone(mm[6])
    assert re.fullmatch(r'<b style="color:#[0-9A-F]{6}">1,2</b>', mm[1]) and re.fullmatch(r'<b style="color:#[0-9A-F]{6}">0,3</b>', mm[2])
    assert f'color:{out["texte"]}' in mm[1]
    # The freezing level against the foot (1,350 m) and the top (2,400 m): under or at the foot, up to the top, above it.
    steps = [tone(x) for x in iso]
    assert steps[0] == steps[1] != steps[2] == steps[3] == steps[4] != steps[5] == steps[6] == steps[7]
    # A station whose foot or top is unknown: no colour for it.
    assert not any(tone(c[5]) for c in cells(out["bare"]))
