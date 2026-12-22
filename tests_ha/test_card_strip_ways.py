"""The rain and the wind of the strips of the home page in the three styles (the owner, 2026-12-20: "2 shared settings").

`rain_style` (`auto`, `veil`, `ribbon`, `columns`, `figures`) and `wind_style` (`auto`, `band`, `pills`, `line`, `figures`) draw the
same way in every style; `auto`, the default, the drawing of each style: the veil and the band in the drawn sky (or `sky_rain` and
`sky_wind`, the settings of the cards set up before, still read there and only there), the veil and the figures in the clouds,
the figures in the classic. A way of the wind has the gusts in it: the line of the gusts goes, and the days of the clouds and the
classic write the wind without its unit ("18 km/h" and its gust went past a column of 54 px). What the classic and the clouds
draw on their tiles reads at 4.5:1 there in both themes, the line of the wind too (the drawn sky's, nearly white, could hardly be
seen on them). `sky_animation` moves the drops and the bolts of the icons of the classic and the clouds, as the drawn sky's.

The home page is drawn by Node outside a browser; that every way fits the card in a browser is checked by
``tools/card_demo_fit.py`` (`VARIANTS`).
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_forecast_style import same_ids, strip
from .test_card_sky_style import LORIENT, VEIL, home
from .test_card_strip_colours import GOLD
from .test_card_temperature_colours import CARDS, contrast, over, rgb

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SOURCE = CARD_FILE.read_text(encoding="utf-8")
RAIN_MARK = {
    "veil": re.compile(r'mask="url\(#[^)]*r\d+m\)"'),  # the veil of a strip (`stripVeil`), run by run
    "columns": re.compile(r'<rect x="[^"]*" y="[^"]*" width="[\d.]+" height="[^"]*" rx="[^"]*" fill="#[0-9A-Fa-f]{6}" fill-opacity="\.85"/>'),  # `rainColumns`
    "ribbon": re.compile(r'<rect x="0" y="[\d.]+" width="100%" height="7"'),  # the track of the ribbon
}
WIND_CELL = {"band": '<div class="wf">', "pills": '<div class="wp">', "line": '<div class="wl">'}
FIGURES = {"classic": ('class="kv"', 'class="vt2"'), "clouds": ('<div class="vt">', 'class="vt2"')}  # the wind in figures: hours, days
GUSTS = {"classic": 'class="kg"', "clouds": 'class="pc rf"'}  # the line of the gusts under the wind


def wet() -> dict[str, Any]:
    """LORIENT with rain in its hours and its days (made up): 3 mm in an hour on the 11th from 9 to 11 h and on the 12th at 11,
    12 and 17 h (UTC+1)."""
    point = copy.deepcopy(LORIENT)
    rain = point["rain_hourly"]["mm_per_step"]
    for k in (2, 3, 4, 27, 28, 33):
        rain[k] = 3.0
    for h in point["hourly"][1:4]:
        h["precipitation_mm"] = 3.0
    point["hourly"][3].update(wind_kmh=65.0, wind_gust_kmh=90.0)  # a strong wind and its gust
    return point


def heads(part: str) -> int:
    """The columns of a strip of the classic or clouds style: one header each."""
    return len(re.findall(r'<span class="ph[ "]', part))


@pytest.mark.parametrize("way", ["veil", "ribbon", "columns", "figures"])
@pytest.mark.parametrize("style", ["classic", "clouds"])
def test_the_rain_of_the_classic_and_clouds_strips_the_way_asked(style: str, way: str) -> None:
    point = wet()
    page = home(point, {"forecast_style": style, "rain_style": way})
    for key in ("h", "d"):
        part = strip(page, key)
        for other, mark in RAIN_MARK.items():
            assert bool(mark.search(part)) == (other == way), (key, other)
        assert ('<span class="kp" style="color:' if (style, key) == ("classic", "h") else "mm") in part, key  # the amounts stay
    own = {"classic": "figures", "clouds": "veil"}[style]
    if way == own:  # the style's own drawing, as without the setting or with `auto`
        assert same_ids(page) == same_ids(home(point, {"forecast_style": style})) == same_ids(home(point, {"forecast_style": style, "rain_style": "auto"}))


@pytest.mark.parametrize("way", ["band", "pills", "line", "figures"])
@pytest.mark.parametrize("style", ["classic", "clouds"])
def test_the_wind_of_the_classic_and_clouds_strips_the_way_asked(style: str, way: str) -> None:
    point = wet()
    page = home(point, {"forecast_style": style, "wind_style": way})
    for key, figures in zip(("h", "d"), FIGURES[style], strict=True):
        part = strip(page, key)
        n = heads(part)
        assert n >= 7, (key, n)
        for other, cell in WIND_CELL.items():
            assert part.count(cell) == (n if other == way else 0), (key, other, part.count(cell))
        if way == "figures":
            assert figures in part
            continue
        assert figures not in part and GUSTS[style] not in part, key  # the gusts are in the way
        assert "90" in "".join(re.findall(rf'{WIND_CELL[way]}(.*?)</div>', strip(page, "h")))  # the gust of the strong hour
        if key == "d":
            cells = re.findall(rf'{WIND_CELL[way]}(.*?)</div>', part)
            assert cells and not any("km/h" in c for c in cells), cells[:2]  # without its unit in the days
    if way == "figures":
        assert same_ids(page) == same_ids(home(point, {"forecast_style": style})) == same_ids(home(point, {"forecast_style": style, "wind_style": "auto"}))


def test_the_days_of_the_clouds_style_give_back_their_room_in_every_way_when_the_page_is_tight() -> None:
    """A way of the wind has no line of gusts to leave out nor a foot to shorten (`snug`): its veil goes 8 px lower and its gaps
    closer, so that the days are at most 2 px taller than with the figures (the curve of the wind went 11 px past the card in the
    demo, 2026-12-20; `tools/card_demo_fit.py`, `clouds-tall`)."""
    point = wet()

    def height(config: dict[str, Any]) -> int:
        page = home(point, {"forecast_style": "clouds", **config}, squeeze=200)
        return int(re.search(r'data-defil="d"><div class="cols" style="width:[^;"]*;height:(\d+)px', page).group(1))

    figures = height({})
    for way in ("band", "pills", "line"):
        assert height({"wind_style": way}) <= figures + 2, way


def test_the_drawn_sky_writes_its_rain_and_its_wind_in_figures_alone() -> None:
    """No veil, ribbon nor columns under the arc of the sun; the wind of each case in figures, no band, pill nor curve; the
    amounts of the rain as before."""
    point = wet()
    page, veil = home(point, {"rain_style": "figures", "wind_style": "figures"}), home(point)
    for key in ("h", "d"):
        part = strip(page, key)
        assert not re.search(VEIL, part) and 'height="7" fill="#1B2537"' not in part and not RAIN_MARK["columns"].search(part), key
        assert re.search(VEIL, strip(veil, key)), key
        assert not any(cell in part for cell in WIND_CELL.values()), key
        assert part.count('<div class="wn"') == strip(veil, key).count('<div class="wf">') >= 7, key
        assert "mm" in part


def test_the_settings_of_the_drawn_sky_of_before_still_draw_it_and_it_alone() -> None:
    """`sky_rain` and `sky_wind` of a card set up before the shared settings: the drawn sky draws them as before; the other styles
    their own drawing; a way chosen for every style takes their place; a value the card does not know is `auto`."""
    point = wet()
    old = {"sky_rain": "ribbon", "sky_wind": "line"}
    assert same_ids(home(point, old)) == same_ids(home(point, {"rain_style": "ribbon", "wind_style": "line"}))
    assert same_ids(home(point, old)) != same_ids(home(point))
    for style in ("classic", "clouds"):
        assert same_ids(home(point, {"forecast_style": style, **old})) == same_ids(home(point, {"forecast_style": style}))
        assert same_ids(home(point, {"forecast_style": style, "rain_style": "drops", "wind_style": "arrows"})) == same_ids(home(point, {"forecast_style": style}))
    assert same_ids(home(point, {**old, "rain_style": "columns", "wind_style": "pills"})) == same_ids(home(point, {"rain_style": "columns", "wind_style": "pills"}))
    mixed = home(point, {"forecast_style": None, "hours_style": "sky", "days_style": "clouds", **old})
    assert 'height="7" fill="#1B2537"' in strip(mixed, "h") and not RAIN_MARK["ribbon"].search(strip(mixed, "d"))


PALETTE_RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
process.stdout.write(vm.runInContext(`JSON.stringify({ dark: PALETTES.dark, light: PALETTES.light, sky: SKY })`, context));
"""


def palettes() -> dict[str, Any]:
    result = subprocess.run(["node", "-e", PALETTE_RUNNER, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def tile_grounds(theme: str) -> list[tuple[float, float, float]]:
    """The grounds of the tiles of the classic and clouds styles: each card, a day's tile and a night's over it, a sunny column."""
    P = palettes()[theme]
    gold, share = GOLD[theme]
    return [g for card in CARDS[theme] for g in (rgb(card), over(card, P["texte"], 15 / 255), over(card, P["lueurNuit"], 36 / 255), over(card, gold, share))]


def inks_of(part: str, cell: str) -> set[str]:
    """The colours written in the cases of a way of the wind: its arrows, its unit and its gusts."""
    return {ink for body in re.findall(rf"{cell}(.*?)</div>", part) for ink in re.findall(r'(?:fill="|color:)(#[0-9A-Fa-f]{6})', body)}


@pytest.mark.parametrize("style", ["classic", "clouds"])
@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_the_wind_drawn_on_the_tiles_reads_on_them(dark: bool, style: str) -> None:
    """The line of the wind, its dots and its figures (the text of the theme, `--vc-t2`), their arrows, their gusts and their unit
    on the tiles; the same on the pills, on their pill: at 4.5:1 at least."""
    theme = "dark" if dark else "light"
    P, grounds = palettes()[theme], tile_grounds(theme)
    line = home(wet(), {"forecast_style": style, "wind_style": "line"}, dark=dark)
    pills = home(wet(), {"forecast_style": style, "wind_style": "pills"}, dark=dark)
    for key in ("h", "d"):
        part = strip(line, key)
        strokes = set(re.findall(r'fill="none" stroke="(#[0-9A-Fa-f]{6})" stroke-width="2.2" stroke-linecap="round"/>', part))
        dots = set(re.findall(r'<circle cx="[^"]*" cy="[^"]*" r="2(?:\.2)?" fill="(#[0-9A-Fa-f]{6})"/>', part))
        inks = strokes | dots | inks_of(part, WIND_CELL["line"]) | {P["t2"]}
        assert len(strokes) == 1 and dots and len(inks) >= 3, (strokes, dots, inks)
        worst = min((contrast(rgb(ink), g), ink) for ink in inks for g in grounds)
        assert worst[0] >= 4.5, (key, round(worst[0], 2), worst[1])
        part = strip(pills, key)
        fills = set(re.findall(r'height="24" rx="12" fill="(#[0-9A-Fa-f]{6})"', part))
        inks = inks_of(part, WIND_CELL["pills"]) | {P["t2"]}
        assert len(fills) == 1 and len(inks) >= 2, (fills, inks)
        worst = min((contrast(rgb(ink), rgb(fill)), ink) for ink in inks for fill in fills)
        assert worst[0] >= 4.5, (key, fills, round(worst[0], 2), worst[1])
        if not dark:  # no dark chip under a gust on the light tiles (the class, not the letters: an id drawn by chance can hold them)
            assert not CHIP.search(strip(line, key)) and not CHIP.search(part)


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_the_figures_of_the_wind_of_the_drawn_sky_read_on_its_ground(dark: bool) -> None:
    """The ground under the sky (`SKY.ground`, the past veiled), the same in both themes."""
    sky = palettes()["sky"]
    grounds = [rgb(sky["ground"]), over(sky["ground"], sky["past"], 0.42)]
    page = home(wet(), {"wind_style": "figures"}, dark=dark)
    inks = set()
    for key in ("h", "d"):
        part = strip(page, key)
        inks |= set(re.findall(r'<div class="wn" style="color:(#[0-9A-Fa-f]{6})"', part)) | set(re.findall(r'<small class="wg[^"]*" style="color:(#[0-9A-Fa-f]{6})"', part))
    assert len(inks) >= 2, inks
    worst = min(contrast(rgb(ink), g) for ink in inks for g in grounds)
    assert worst >= 4.5, round(worst, 2)


@pytest.mark.parametrize("style", ["classic", "clouds"])
def test_the_animation_moves_the_icons_of_the_classic_and_clouds_styles(style: str) -> None:
    """Their strips are `anim` with `sky_animation: true` only; the drops of the icons fall and the bolts flash (the drops are the
    strokes of the water of an icon, never the ground of a badge), and nothing moves when the system asks for less motion."""
    still, moving = home(wet(), {"forecast_style": style}), home(wet(), {"forecast_style": style, "sky_animation": True})
    assert " anim" not in still and same_ids(still) == same_ids(home(wet(), {"forecast_style": style, "sky_animation": "yes"}))
    assert len(re.findall(r'<div class="bloc aere[^"]* anim"', moving)) == 2
    assert '.anim .ve>g[fill="none"]>*,.anim .ve>circle{transform-box:fill-box;animation:vidrip ' in SOURCE
    assert ".anim .vx>g[stroke]{animation:viflash " in SOURCE
    assert "@media (prefers-reduced-motion:reduce){.anim .ve *,.anim .vx>g{animation:none!important;opacity:1}}" in SOURCE
    icons = SOURCE[SOURCE.index("const ICON_SETS") : SOURCE.index("// </icons>")]
    for name in ("pluie", "averses", "bruine", "orage"):
        drawings = re.findall(rf"\n    {name}: '([^']*)'", icons)
        assert len(drawings) == 4, name  # one in each set of icons
        for d in drawings:
            if name == "orage":
                assert re.search(r'class="vx"><g [^>]*stroke="', d), d[:120]
            else:
                assert re.search(r'class="ve"><(?:g fill="none"|circle )', d), d[:120]
            for ground in re.findall(r'class="v[ex]"><g ([^>]*)><rect', d):  # the ground of a badge moves neither way
                assert 'fill="none"' not in ground and "stroke" not in ground, ground


CHIP = re.compile(r'class="[^"]*\bgch\b')  # the dark chip under a gust

EDITOR = r"""
const fs = require('fs'), vm = require('vm');
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} },
  CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init.detail; } } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
process.stdout.write(vm.runInContext(`(() => {
  const out = {}, editor = new VigieCardEditor(), emitted = [];
  editor.dispatchEvent = (e) => emitted.push(e.detail.config);
  const change = (config, value) => { editor.setConfig(config); editor._fromForm(value); return emitted[emitted.length - 1]; };
  // All in the drawn sky with the ways of before: the form shows them as the shared ways, and writes those in their place.
  const sky = { hours_style: 'sky', days_style: 'sky', sky_rain: 'ribbon', sky_wind: 'pills' };
  out.sky_shown = formWays(sky, ['sky', 'sky']);
  out.sky_saved = change(sky, { ...out.sky_shown, name: 'Ciel' });
  // "Automatic" chosen there: the drawing of the drawn sky comes back, the ways of before go; a way kept stays.
  out.sky_auto = change(sky, { ...out.sky_shown, rain_style: 'auto', wind_style: 'auto', name: 'Ciel' });
  out.sky_auto_shown = formWays(out.sky_auto, ['sky', 'sky']);
  out.sky_rain_auto = change(sky, { ...out.sky_shown, rain_style: 'auto', name: 'Ciel' });
  // Another style beside: automatic shown, the ways of the sky kept for the drawn sky.
  const mixed = { hours_style: 'sky', days_style: 'clouds', sky_rain: 'ribbon' };
  out.mixed_shown = formWays(mixed, ['sky', 'clouds']);
  out.mixed_saved = change(mixed, { ...out.mixed_shown, sky_animation: false, name: 'Mixte' });
  // The defaults are not written; a way chosen is.
  out.plain_saved = change({}, { rain_style: 'auto', wind_style: 'auto', sky_animation: false, name: 'Rien' });
  out.chosen_saved = change({}, { rain_style: 'columns', wind_style: 'figures', sky_animation: true });
  return JSON.stringify(out);
})()`, context));
"""


def test_the_editor_shows_the_shared_ways_and_moves_the_ways_of_the_sky_to_them() -> None:
    result = subprocess.run(["node", "-e", EDITOR, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["sky_shown"] == {"rain_style": "ribbon", "wind_style": "pills"}
    assert out["sky_saved"] == {"hours_style": "sky", "days_style": "sky", "rain_style": "ribbon", "wind_style": "pills", "name": "Ciel"}
    # "Automatic" chosen on that card: the veil and the band of the drawn sky come back (the review of #412: the list came back on
    # "Ribbon", the card kept `sky_rain: ribbon`).
    assert out["sky_auto"] == {"hours_style": "sky", "days_style": "sky", "name": "Ciel"}
    assert out["sky_auto_shown"] == {"rain_style": "auto", "wind_style": "auto"}
    assert out["sky_rain_auto"] == {"hours_style": "sky", "days_style": "sky", "wind_style": "pills", "name": "Ciel"}
    assert out["mixed_shown"] == {"rain_style": "auto", "wind_style": "auto"}
    assert out["mixed_saved"] == {"hours_style": "sky", "days_style": "clouds", "sky_rain": "ribbon", "name": "Mixte"}
    assert out["plain_saved"] == {"name": "Rien"}
    assert out["chosen_saved"] == {"rain_style": "columns", "wind_style": "figures", "sky_animation": True}


def test_the_editor_offers_the_ways_of_the_rain_and_the_wind_in_every_style_in_both_languages() -> None:
    assert "const RAIN_STYLES = ['auto', 'veil', 'ribbon', 'columns', 'figures'];" in SOURCE
    assert "const WIND_STYLES = ['auto', 'band', 'pills', 'line', 'figures'];" in SOURCE
    form = SOURCE[SOURCE.index("  _fields() {") : SOURCE.index("  _rows(")]
    for field in ("pick('rain_style', RAIN_STYLES,", "pick('wind_style', WIND_STYLES,", "{ name: 'sky_animation', selector:"):
        assert field in form, field
    assert "styles.includes('sky')" not in form  # in every style, not only with the drawn sky
    keys = ["rain_style", "rain_style_help", "wind_style", "wind_style_help", "sky_animation", "sky_animation_help"]
    keys += [f"rain_{v}" for v in ("auto", "veil", "ribbon", "columns", "figures")] + [f"wind_{v}" for v in ("auto", "band", "pills", "line", "figures")]
    for key in keys:
        assert SOURCE.count(f"{key}: '") == 2, key  # French and English
