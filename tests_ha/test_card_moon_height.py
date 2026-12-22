"""The arc of the moon of the drawn sky (`forecast_style: sky`) is its real height (asked on 2026-12-15, after the sun's), on the
same scale as the sun's arc so that the two are read against each other: the highest the sun goes in the year at the place.

The API gives the moon's height at the transit (`altitude_deg`); between the rise and the transit the card works the rest out
(`moonHeight`: the sine of the height follows the cosine of the hour angle). The reference heights are astronomy-engine's, with the
standard refraction, at Lorient (47.7483 N, 3.37 W); the passes are the ones the API's `app/services/moon.py` computes for it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from .test_card_forecast_style import CARD_FILE, strip
from .test_card_sky_moon import PASSES, with_moon
from .test_card_sky_style import home
from .test_card_sun_height import DAYS_BAND, HOURS_BAND, SCALE, WIDE, ground, rise_of

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

# (rise, transit, set, height at the transit), then the height at 10, 25, 50, 75 and 90 % of the way from the rise to the set.
DEC_11 = ((1796983728, 1796998122, 1797012825, 16.2), [5.0, 11.6, 16.2, 11.6, 5.0])
DEC_24 = ((1798039610, 1798070974, 1798102014, 69.3), [12.9, 37.2, 69.3, 37.8, 13.3])  # a full moon: higher than the sun ever goes
JUN_30 = ((1782765071, 1782778739, 1782792595, 14.2), [4.4, 10.2, 14.2, 10.2, 4.4])  # a full moon in summer: low
SHARES = [0.1, 0.25, 0.5, 0.75, 0.9]


def heights(pass_: tuple, ref: float = SCALE) -> list[float]:
    """`moonHeight` of the card (0 to 1 of `ref`) at the shares of the pass, in degrees, worked out by Node from the card's own file."""
    rise, top, set_, alt = pass_
    script = (
        "const vm=require('vm'),fs=require('fs');const c={console,HTMLElement:class{},customElements:{get:()=>undefined,define:()=>{}}};"
        "c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);"
        "const [p,ref,shares]=JSON.parse(process.argv[2]);"
        "console.log(JSON.stringify(shares.map(s=>vm.runInContext('moonHeight',c)({ref},p,p.rise+(p.set-p.rise)*s)*ref)));"
    )
    arg = json.dumps([{"rise": rise, "top": top, "set": set_, "alt": alt}, ref, SHARES])
    out = subprocess.run(["node", "-e", script, str(CARD_FILE), arg], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize("case", [DEC_11, JUN_30], ids=["dec-11", "jun-30"])
def test_the_height_between_the_rise_and_the_transit_is_the_moons_within_a_degree(case: tuple) -> None:
    pass_, truth = case
    assert all(abs(got - want) <= 1.0 for got, want in zip(heights(pass_), truth, strict=True)), (heights(pass_), truth)


def test_a_moon_higher_than_the_suns_highest_day_is_not_flattened() -> None:
    """A full moon of December goes to 69.3 degrees at Lorient, the sun's highest day to 65.7: the arc goes on over the band's top
    (it was held there, a flat top, with its disc under it: asked by the owner, 2026-12-15, "the moon is lower and lower than its parabola")."""
    got = heights(DEC_24[0])
    assert max(got) == pytest.approx(69.3, abs=0.1)
    assert all(abs(g - w) <= 1.0 for g, w in zip(got, DEC_24[1], strict=True)), got


def arc_tops(block: str) -> list[float]:
    """How high each arc of the moon goes over the horizon (px), in order."""
    base = ground(block)
    return [base - rise_of(d) for d in re.findall(r'<path class="sk-moon" d="([^"]+)"', block)]


def test_the_arc_of_each_pass_reaches_its_height_in_the_days_and_the_hours() -> None:
    page = home(with_moon(PASSES), width=WIDE)
    for key, band in (("h", HOURS_BAND), ("d", DAYS_BAND)):
        tops = arc_tops(strip(page, key))
        # The passes of the 11th, 12th and 13th (16.2, 19.2 and 23.3 degrees) are in view; their arcs are as high as their degrees say.
        want = [a / SCALE * band for a in (14.4, 16.2, 19.2, 23.3, 28.1)]
        assert len(tops) >= 3, key
        for top in tops:
            assert any(abs(top - w) <= 1.6 for w in want), (key, top, want)  # it was four fifths of the band for each, 34 px


def test_the_hours_write_the_height_of_each_moon_at_its_transit_and_the_days_do_not() -> None:
    page = home(with_moon(PASSES), width=WIDE)
    hours, days = strip(page, "h"), strip(page, "d")
    figures = re.findall(r'font-weight="700" fill="#A3B6FF" stroke="#13203A" stroke-width="3" stroke-linejoin="round" paint-order="stroke">(\d+)°</text>', hours)
    assert set(figures) <= {"14", "16", "19", "23", "28"} and len(figures) >= 3, figures
    assert "#A3B6FF\" stroke=\"#13203A\"" not in days


@pytest.mark.parametrize("height", [14.4, 40.0, 58.0, 69.3])
def test_the_disc_sits_on_the_top_of_its_arc_at_every_height(height: float) -> None:
    """Its centre is on the arc where the moon crosses the meridian, from a low moon to one above the sun's highest day (a disc
    held in the band sat a radius under the top of its arc, more and more as the moon rose through the month)."""
    high = {**PASSES[2], "altitude_deg": height, "illuminated": 1.0}
    page = home(with_moon([high]), width=WIDE)
    for key, band in (("h", HOURS_BAND), ("d", DAYS_BAND)):
        block = strip(page, key)
        base = ground(block)
        arc = re.findall(r'<path class="sk-moon" d="([^"]+)"', block)
        centres = [float(y) for y in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)" r="[\d.]+" fill="#202A44"', block)]
        assert len(arc) == 1 and len(centres) == 1, key
        assert abs(base - rise_of(arc[0]) - height / SCALE * band) <= 1.0, key  # the arc reaches its height, even over the band
        assert abs(centres[0] - rise_of(arc[0])) <= 0.6, (key, centres, rise_of(arc[0]))


def test_a_pass_without_its_height_keeps_the_old_picture_four_fifths_of_the_band() -> None:
    old = [{k: v for k, v in p.items() if k != "altitude_deg"} for p in PASSES]
    page = home(with_moon(old), width=WIDE)
    for key, band in (("h", HOURS_BAND), ("d", DAYS_BAND)):
        assert all(abs(t - 0.8 * band) <= 0.6 for t in arc_tops(strip(page, key))), key
    assert "#A3B6FF\" stroke=\"#13203A\"" not in strip(page, "h")  # no degrees to write


def path_points(path: str) -> list[tuple[float, float]]:
    """The points a smoothed path goes through: its start, then the end of each cubic."""
    n = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", path)]
    return [(n[0], n[1])] + [(n[i + 4], n[i + 5]) for i in range(2, len(n) - 5, 6)]


def test_the_light_of_the_sun_fills_the_arc_of_the_day_and_never_leaves_it() -> None:
    """The area of the light is the arc scaled by the share of light forecast (0 to 1): it follows the arc's whole shape, reaches
    its line where the sun is forecast in full and stays under it under the clouds."""
    page = home(width=WIDE)
    for key in ("h", "d"):
        block = strip(page, key)
        base = ground(block)
        fills = re.findall(r'<path d="M[\d.]+ [\d.]+ L([^"]+)Z" fill="url\(#[^)]*li\)"', block)
        arcs = re.findall(r'<path d="([^"]+)" fill="none" stroke="url\(#[^)]*su\)"', block)
        assert fills and arcs, key
        top = {round(x, 1): y for a in arcs for x, y in path_points(a)}
        checked = 0
        for f in fills:
            for x, y in path_points("M" + f.replace(" C", " C")):
                if round(x, 1) in top:
                    checked += 1
                    assert y >= top[round(x, 1)] - 0.15, (key, x, y, top[round(x, 1)])  # under the line of the arc (y grows down)
                    assert y <= base + 0.15
        assert checked >= 5, key
