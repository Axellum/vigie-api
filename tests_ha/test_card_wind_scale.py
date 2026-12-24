"""One scale of the wind for the whole card (the owner, 2026-12-20): six steps on Beaufort's, for the figures, the gusts, the band of
the drawn sky, the compass of the home page and the badges of the Map page; each reads at 4.5:1 where it is written."""

from __future__ import annotations

import re
import shutil
from typing import Any

import pytest

from . import test_card_sea as sea_page
from . import test_card_surf_plage as tabs
from .test_card_table_colours import cells, contrast, tone
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

STEPS = [20, 29, 39, 50, 62, 75]


def mixed(top: str, under: str, share: float) -> str:
    return "#" + "".join(f"{round(share * int(top[i : i + 2], 16) + (1 - share) * int(under[i : i + 2], 16)):02x}" for i in (1, 3, 5))


def test_the_same_steps_everywhere() -> None:
    got = run(r"""
const speeds = Array.from({ length: 100 }, (_, v) => v), turns = (f) => speeds.filter((v) => v && f(v) !== f(v - 1));
return ['dark', 'light'].map((theme) => { const P = PALETTES[theme]; return [
  turns((v) => scaleColour(P, 'wind', v)), turns((v) => scaleColour(P, 'gust', v)), turns((v) => windTone(P, v)), turns(windForce),
  turns((v) => /fill="var\((--w\d)\)"/.exec(windBadgeSvg({ kmh: v }, 14))[1])]; });
""", {})  # fmt: skip
    assert got == [[STEPS] * 5] * 2


def test_the_white_figures_of_the_band_read_on_each_step() -> None:
    band = run("return WIND_BAND;", {})
    assert len(band) == 7
    for fill in band:
        assert contrast("#ffffff", fill) >= 4.5, fill
        assert contrast(mixed("#ffffff", fill, 0.9), fill) >= 4.5, fill  # its gust


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_figure_of_a_badge_reads_on_each_step(theme: str) -> None:
    colours = run("return WIND_COLOURS;", {})[theme]
    assert len(set(colours["w"])) == 7
    assert min(contrast(colours["on"], fill) for fill in colours["w"]) >= 4.5


def test_the_legend_of_the_map_names_each_step_and_the_trails_two_of_them() -> None:
    html = run(r"""
const c = makeContext('fr', true, 480, null, { type: 'custom:vigie-card' });
c.mapDrawn = { flow: true, wind: true }; c.flow = { status: 'ok', valid: 1797300000 }; c.wind = { status: 'ok', count: 3, measured: 1797300000 };
return mapLegend(c);
""", {})  # fmt: skip
    assert re.findall(r'class="ink" style="background:var\(--w(\d)\)"></i>[^<]*?(\d+)', html) == [("3", "39"), ("5", "62")]
    steps = re.findall(r'class="dot" style="background:var\(--w(\d)\)"></i>([^<]*)<', html)
    assert steps == [(str(k), said) for k, said in enumerate(["&lt;20", "20\u201329", "29\u201339", "39\u201350", "50\u201362", "62\u201375", "75+"])]


def test_the_compass_is_grey_under_the_first_step() -> None:
    assert run("return ['dark', 'light'].map((t) => windTone(PALETTES[t], 19) === PALETTES[t].t2);", {}) == [True, True]


@pytest.mark.parametrize("wind", [30, 40, 60])
@pytest.mark.parametrize("gust", [45, 55, 65, 80])
def test_the_gust_of_now_reads_on_the_glass_of_its_pill(wind: int, gust: int) -> None:
    """In the case of now the gust has no chip of its own: it is written on the glass (3.9:1 for the last step before)."""
    drawn = run(r"""
const c = makeContext('fr', true, 480, null, { type: 'custom:vigie-card' });
const r = windPills(c, [{ v: i.wind, g: i.gust, deg: 200, first: true }, { v: i.wind, g: i.gust, deg: 200 }], (n) => n * 60, () => 60, 0);
return { cells: r.cells, glass: SKY.glass };
""", {"wind": wind, "gust": gust})  # fmt: skip
    inks = [re.search(r'<small class="wg[^"]*" style="color:(#[0-9A-Fa-f]{6})', cell) for cell in drawn["cells"]]
    for ink in inks:
        assert (ink is not None) == (gust >= wind + 5)
        if ink:
            assert contrast(ink.group(1), drawn["glass"]) >= 4.5

INKS = r"""return i.pairs.map(([kind, v]) => stripTone(PALETTES[i.theme], kind, v) || PALETTES[i.theme].texte);"""
TABLE_INKS = r"""return i.pairs.map(([kind, v]) => { const cell = toned({ P: PALETTES[i.theme] }, 'x', kind, v); return cell === 'x' ? null : cell; });"""


def tile_ink(page: str, label: str) -> str:
    """The colour of the value of the tile named ``label``, its arrow included (the same)."""
    found = re.search(rf'<div class="bt[^>]*><span class="k">{label}\b.*?</span><b class="v" style="color:(#[0-9A-Fa-f]{{6}})">(.*?)</b>', page)
    assert found, label
    assert set(re.findall(r'(?:stroke|fill)="(#[0-9A-Fa-f]{6})"', found.group(2))) <= {found.group(1)}
    return found.group(1)


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize(("wind", "gust"), [(12, 15), (19.6, 28.7), (21, 30), (33, 64), (55, 80), (76, 90)])
def test_the_tiles_of_the_sea_page_take_the_step_of_their_wind(theme: str, wind: float, gust: float) -> None:
    """They were blue, and orange for any gust: 15 km/h and 90 km/h alike."""
    def blown(answer: dict[str, Any]) -> dict[str, Any]:
        for hour in answer["forecast"]["hours"]:
            hour["wind"] = {**(hour.get("wind") or {}), "speed_kmh": wind, "gust_kmh": gust}
        return answer

    out = tabs.render(blown(tabs.beach()), dark=theme == "dark")
    if theme == "dark":  # the page of the beach is drawn in the dark theme by its tests
        out["page"] = sea_page.render(blown(sea_page.beach()))["page"]
    mean_ink, gust_ink = run(INKS, {"theme": theme, "pairs": [["wind", wind], ["gust", gust]]})
    written = [i if i is None else re.findall(r"--t:(#[0-9A-Fa-f]{6})", i)[0] for i in run(TABLE_INKS, {"theme": theme, "pairs": [["wind", wind], ["gust", gust]]})]
    # The page of the beach, its Surf tab, then Wind in knots and in km/h: the step is that of the km/h, whatever the unit written.
    for page in ("page", "surf", "wind", "windKmh"):
        if page in out:
            assert tile_ink(out[page], "Vent") == mean_ink, page
    # The gust written small under it, on the page of the beach and in the Surf tab, on the same scale.
    for page in ("page", "surf"):
        if page in out:
            small = re.search(r'<span class="d">rafales <b(?: style="color:(#[0-9A-Fa-f]{6})")?>(\d+)</b>', out[page])
            assert small and int(small.group(2)) == round(gust), page
            assert (small.group(1) or run(INKS, {"theme": theme, "pairs": [["gust", 0]]})[0]) == gust_ink, page
    for page in ("wind", "windKmh"):
        assert tile_ink(out[page], "Rafales") == gust_ink, page
        # The table under the tiles, the same step: 19.6 and 28.7 km/h, written "20" and "29", keep the one of their exact speed.
        columns = cells(out[page].split('class="mc-hours"')[1])
        assert columns and all([tone(figure) for figure in column[1:3]] == written for column in columns), page


def test_the_wind_of_a_weather_entity_takes_its_step_whatever_its_unit() -> None:
    """The entity gives its speeds in the unit of the instance; one the card does not know has no colour, and is still written."""
    moments = [[None, 40, 64], ["km/h", 40, 64], ["m/s", 11.2, 17.8], ["mph", 24.9, 39.8], ["kn", 21.6, 34.6], ["ft/s", 40, 64], ["km/h", 12, None]]
    drawn = run(r"""
const c = makeContext('fr', true, 480, null, { type: 'custom:vigie-card' });
return i.moments.map(([windUnit, wind, gust]) => moment(c, { temp: 7, wind, gust, deg: 200, windUnit }));
""", {"moments": moments})  # fmt: skip
    third, fifth, plain = run(INKS, {"theme": "dark", "pairs": [["wind", 40], ["gust", 64], ["wind", 0]]})
    inks = [re.findall(r'<b style="color:(#[0-9A-Fa-f]{6})">([^<]+)</b>', page.split('class="vent"')[1]) for page in drawn]
    assert [[ink for ink, _ in pair] for pair in inks] == [[third, fifth]] * 5 + [[plain, plain], [plain]]
    assert [said for _, said in inks[5]] == ["40", "64"]
