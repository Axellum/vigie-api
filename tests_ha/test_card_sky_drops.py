"""The rain under the clouds of the sky style (sketch A, chosen by the owner on 2026-12-13: "more graphic, prettier, that tells
the amount"; then "the animation slower, classy"): drops that grow, crowd and darken with the rain, in the colours of the legend,
the drizzle in fine dots; and, as an option (`sky_animation`), drops that fall slowly and a bolt that lights the cloud. The
same day ("and if the drops went down to the ground?", then "A" of drawing 13): still, the drops keep their row under the
clouds; moving, each one falls from it to the ground, under the arcs of the sun and the moon, clear of the temperature curve.

The home page is drawn by Node outside a browser (``card_render.cjs``) with the answer recorded at Lorient on 2026-12-11 at
08:15 (UTC+1), its codes and its rain changed here and labelled as such.
"""

from __future__ import annotations

import copy
import re
import shutil
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_forecast_style import strip
from .test_card_sky_style import LORIENT, home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SOURCE = CARD_FILE.read_text(encoding="utf-8")
DROP = re.compile(r'A([\d.]+) [\d.]+ 0 0 1 [^"]*" fill="(#[0-9A-Fa-f]{6})" stroke="#0B1426"')  # a drop: its radius, its colour
# A falling drizzle dot: the length of its fall, its time, its centre; a drizzle dot; the line of the sun (the ground of the sky).
FALL = re.compile(r'<g style="--d:([\d.]+)px;animation:vcfall ([\d.]+)s linear -?[\d.]+s infinite"><circle cx="[\d.]+" cy="([\d.]+)"')
DOT = re.compile(r'<circle cx="([\d.]+)" cy="([\d.]+)" r="[\d.]+" fill="#BFE0FF"')
BASE = re.compile(r'<rect x="-?[\d.]+" y="([\d.]+)" width="[\d.]+" height="1" fill="#fff" fill-opacity=".14"/>')


def rainy(mm: float, code: int = 3) -> dict[str, Any]:
    """Made up: the same rain every hour, under the same weather code (3: covered, no rain in it)."""
    point = copy.deepcopy(LORIENT)
    point["rain_hourly"]["mm_per_step"] = [mm] * len(point["rain_hourly"]["mm_per_step"])
    point["code_hourly"]["code"] = [code] * len(point["code_hourly"]["code"])
    return point


def drops(page: str, key: str = "h") -> list[tuple[float, str]]:
    return [(float(r), fill.upper()) for r, fill in DROP.findall(strip(page, key))]


def test_the_drops_grow_crowd_and_darken_with_the_rain() -> None:
    """Light (under 1 mm/h), moderate (under 4), heavy (under 16), very heavy: each level larger drops, more of them, its colour;
    orange from 16 mm/h and red from 32, as in the legend."""
    levels = []
    for mm in (0.5, 2.5, 8.0, 22.0):
        found = drops(home(rainy(mm)))
        sizes, colours = {r for r, _ in found}, {f for _, f in found}
        assert found and len(sizes) == 1 and len(colours) == 1, (mm, sizes, colours)
        levels.append((sizes.pop(), colours.pop(), len(found)))
    assert [r for r, _, _ in levels] == sorted({r for r, _, _ in levels})  # four sizes, growing
    assert len({c for _, c, _ in levels}) == 4
    assert [n for _, _, n in levels] == sorted(n for _, _, n in levels) and levels[0][2] < levels[-1][2]
    assert levels[3][1] == "#FF8C42"
    assert {f for _, f in drops(home(rainy(40.0)))} == {"#EF4452"}
    # The days the same way, a run of hours of the same rain in one zone.
    assert {f for _, f in drops(home(rainy(22.0)), "d")} == {"#FF8C42"}


def test_the_drizzle_is_fine_dots_and_a_code_sets_the_least_level() -> None:
    drizzle = strip(home(rainy(0.2, 53)), "h")
    assert 'fill="#BFE0FF"' in drizzle and not DROP.search(drizzle)
    # A heavy rain by its code (65) with little rain measured: the drops of a heavy rain.
    heavy = {r for r, _ in drops(home(rainy(0.3, 65)))}
    assert heavy == {r for r, _ in drops(home(rainy(8.0)))}


def test_the_drops_fall_and_the_bolt_lights_the_cloud_only_when_asked() -> None:
    point = rainy(0.5)
    del point["storms"]  # outside France: the code of the hour gives the storm (AROME decides over its hours, 2026-12-20)
    point["code_hourly"]["code"][3] = 95  # made up: a storm at 10:00 UTC
    still = home(point)
    assert "animation:" not in strip(still, "h") and "animation:" not in strip(still, "d")
    moving = home(point, {"sky_animation": True})
    hours = strip(moving, "h")
    assert "animation:vcfall 4.8s linear" in hours and "animation:vcfall" in strip(moving, "d")
    assert "animation:vcflash 10s" in hours
    # Slow, and slower when it rains less (3 s for a very heavy rain; the owner, 2026-12-13: "slower animations"); nothing moves
    # for who asks the system for less motion.
    assert "animation:vcfall 3s linear" in strip(home(rainy(22.0), {"sky_animation": True}), "h")
    assert '@media (prefers-reduced-motion:reduce){[style*="animation:vc"]{animation:none!important' in SOURCE
    assert "@keyframes vcfall{" in SOURCE and "vcdrop" not in SOURCE
    assert "animation:" not in strip(home(point, {"sky_animation": "yes"}), "h")  # only true moves it


BOLT = re.compile(r'<polygon points="([\d.,\s]+)" fill="#FFD93D"')


def test_the_bolt_of_a_storm_is_in_the_clouds() -> None:
    """The owner, 2026-12-13: "the lightning in the clouds". The bolt of a storm hour sits between the middle and the low clouds,
    over the row of the rain under them; its flash lights it there."""
    point = rainy(0.5)
    del point["storms"]  # outside France: the code of the hour gives the storm (AROME decides over its hours, 2026-12-20)
    point["code_hourly"]["code"][3] = point["code_hourly"]["code"][30] = 95  # made up: storms at 10:00 UTC and tomorrow 13:00
    for key, row in (("h", 37), ("d", 44)):  # the top of the row of the rain under the clouds (`SKY_HOURS`, `SKY_DAYS`)
        page = strip(home(point, {"sky_animation": True}), key)
        bolts = BOLT.findall(page)
        assert bolts, key
        for pts in bolts:
            ys = [float(q.split(",")[1]) for q in pts.split()]
            assert max(ys) < 26 + row, (key, ys)  # above the rain, under the header (26 px)
            assert min(ys) > 26 + 8, (key, ys)  # under the high clouds
        assert re.search(r'<circle cx="[\d.]+" cy="[\d.]+" r="20" fill="url\(#[^)]+\)" opacity="0" style="animation:vcflash 10s', page)


def test_moving_the_drops_fall_from_their_row_to_the_ground_under_the_arcs() -> None:
    """Still, the row as it was, over the arcs; moving, the same drops, each falling from its place to 3 px over the line of the
    sun, drawn before the stroke of the sun's arc and through a mask that clears a lane along the curve of the temperatures."""
    point = rainy(0.2, 53)  # made up: drizzle every hour (dots, their centre read plainly)
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.2] * 12  # made up: and in the nowcast, which the case of now follows
    still, moving = home(point), home(point, {"sky_animation": True})
    for key in ("h", "d"):
        st, mv = strip(still, key), strip(moving, key)
        assert "vcfall" not in st and not re.search(r'mask="url\(#[^"]+fm\)"|<mask id="[^"]+fm"', st)  # no mask of the falls
        assert sorted(DOT.findall(st)) == sorted(DOT.findall(mv)) and DOT.findall(st), key  # the same places
        base, falls = float(BASE.search(mv).group(1)), FALL.findall(mv)
        assert len(falls) == len(DOT.findall(mv)), key  # every dot falls
        for d, time, cy in falls:
            assert time == "5.4" and abs(float(cy) + float(d) - (base - 3)) <= 0.15, (key, d, cy, base)
        assert mv.index("animation:vcfall") < mv.index('su)"')  # under the arc of the sun
        assert re.search(r'<mask id="[^"]+fm" maskUnits="userSpaceOnUse"', mv), key
        assert 'fill="none" stroke="#000" stroke-width="13"' in mv and 'rx="4" fill="#000"' in mv, key  # the lane, the figures


def test_the_editor_offers_the_animation_in_both_languages() -> None:
    assert "{ name: 'sky_animation', selector: { boolean: {} } }," in SOURCE
    assert "if (config.sky_animation !== true) delete config.sky_animation;" in SOURCE
    for key in ("sky_animation", "sky_animation_help"):
        assert SOURCE.count(f"{key}: '") == 2, key  # French and English
