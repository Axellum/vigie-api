"""One scale of the wind for the whole card (the owner, 2026-12-20): six steps on Beaufort's, for the figures, the gusts, the band of
the drawn sky, the compass of the home page and the badges of the Map page; each reads at 4.5:1 where it is written."""

from __future__ import annotations

import re
import shutil

import pytest

from .test_card_table_colours import contrast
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
