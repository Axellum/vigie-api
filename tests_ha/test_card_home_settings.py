"""The settings of the home page (asked on 2026-12-13: "choose what to show and how, a different look for the hours and the days,
only the hours or only the days, not the curve of the sun at the top"): a style for the hours and one for the days
(`hours_style`, `days_style`; `forecast_style` for both, as before), the blocks shown (`home_blocks`), and the rain and the wind
of the drawn sky (`sky_rain`, `sky_wind`).

The home page is drawn by Node outside a browser (``card_render.cjs``) with the answer recorded at Lorient on 2026-12-11 at
08:15 (UTC+1), some values of it changed here and labelled as such. That every setting fits the card in a browser is checked by
``tools/card_demo_fit.py``.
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
from .test_card_season import HARNESS
from .test_card_sky_style import LORIENT, NOW, VEIL, home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SOURCE = CARD_FILE.read_text(encoding="utf-8")
SKY, TILE = 'class="cols sk-i"', '<div class="kc'  # a strip of the drawn sky; a tile of the classic style


def plain(config: dict[str, Any], **kw: Any) -> str:
    """The home page with this configuration alone (`home` sets the drawn sky for both strips)."""
    return home(config={"forecast_style": None, **config}, **kw)


def test_the_hours_and_the_days_each_have_their_style() -> None:
    page = plain({"hours_style": "sky", "days_style": "classic"})
    assert SKY in strip(page, "h") and TILE not in strip(page, "h")
    assert TILE in strip(page, "d") and SKY not in strip(page, "d")
    # `forecast_style` still sets both; the style of the hours or of the days wins over it; a style the card does not know is the
    # one of both.
    both = plain({"forecast_style": "classic"})
    assert TILE in strip(both, "h") and TILE in strip(both, "d")
    over = plain({"forecast_style": "classic", "days_style": "sky"})
    assert TILE in strip(over, "h") and SKY in strip(over, "d")
    assert same_ids(plain({"forecast_style": "sky", "hours_style": "tiles"})) == same_ids(plain({"forecast_style": "sky"}))
    assert same_ids(plain({})) == same_ids(plain({"forecast_style": "clouds"}))  # the clouds, the default


def test_the_home_page_shows_only_the_blocks_asked() -> None:
    marks = {"now": 'class="now', "sky_band": 'class="ciel', "rain_hour": 'class="tuile', "season": 'class="puce', "hours": 'data-defil="h"', "days": 'data-defil="d"'}
    full = home()
    assert all(m in full for m in marks.values())
    for shown in (["days"], ["hours"], ["now", "rain_hour", "season", "hours", "days"], ["sky_band", "days"]):
        page = home(config={"home_blocks": shown})
        for block, mark in marks.items():
            assert (mark in page) == (block in shown), (shown, block)
    # In the order of the page whatever the order asked; nothing known asked, or nothing at all: everything.
    assert same_ids(home(config={"home_blocks": ["days", "hours"]})) == same_ids(home(config={"home_blocks": ["hours", "days"]}))
    for nothing in (["clock"], [], "days"):
        assert same_ids(home(config={"home_blocks": nothing})) == same_ids(full)
    # A wall screen without now: no two columns, the rain of the hour over the whole width, no row of gauges.
    wide = home(width=1024, config={"home_blocks": ["rain_hour", "hours", "days"]})
    assert 'class="duo"' not in wide and 'class="now' not in wide and 'class="tuile' in wide
    assert 'class="duo"' in home(width=1024)


def test_the_drawn_sky_draws_its_rain_the_way_asked() -> None:
    """The veil under the arc of the sun (the default), a ribbon under the sky (11 px more), or thin blue columns under the arc
    (the days by 3 hours)."""
    point = copy.deepcopy(LORIENT)
    rain = point["rain_hourly"]["mm_per_step"]
    rain[27] = rain[28] = rain[33] = 3.0  # made up: rain on the 12th at 11, 12 and 17 h (UTC+1)

    def height(page: str, key: str) -> int:
        return int(re.search(r'class="cols sk-i" style="width:[^;"]*;height:(\d+)px', strip(page, key)).group(1))

    veil, ribbon, columns, unknown = (home(point, {"sky_rain": v}) for v in ("veil", "ribbon", "columns", "drops"))
    assert same_ids(unknown) == same_ids(veil) == same_ids(home(point))
    for key in ("h", "d"):
        assert re.search(VEIL, strip(veil, key)) and not re.search(VEIL, strip(ribbon, key)) and not re.search(VEIL, strip(columns, key))
        assert 'height="7" fill="#1B2537"' in strip(ribbon, key) and 'height="7" fill="#1B2537"' not in strip(veil, key)
        assert 'fill-opacity=".85"' in strip(columns, key)
        assert height(ribbon, key) == height(veil, key) + 11 and height(columns, key) == height(veil, key)
    # The columns of the days: one per 3 hours at most.
    bars = re.findall(r'<rect x="[^"]*" y="[^"]*" width="([\d.]+)" height="[^"]*" rx="[^"]*" fill="#[0-9A-Fa-f]{6}" fill-opacity="\.85"/>', strip(columns, "d"))
    day = float(re.search(r'data-defil="d"><div class="cols sk-i" style="width:([\d.]+)px', columns).group(1)) / strip(columns, "d").count('<div class="dh">')
    assert bars and all(float(b) <= day / 8 for b in bars)


def test_the_drawn_sky_draws_its_wind_the_way_asked() -> None:
    """The band tinted by its force (the default), pills of glass (2 px more), or a curve over the band of its gusts with the
    figures under it (8 px more); each with the speed of every hour and every day, and the gust 5 km/h or more above it."""
    point = copy.deepcopy(LORIENT)
    point["hourly"][3].update(wind_kmh=65.0, wind_gust_kmh=90.0)  # made up

    def height(page: str, key: str) -> int:
        return int(re.search(r'class="cols sk-i" style="width:[^;"]*;height:(\d+)px', strip(page, key)).group(1))

    band, pills, line, unknown = (home(point, {"sky_wind": v}) for v in ("band", "pills", "line", "arrows"))
    assert same_ids(unknown) == same_ids(band)
    days = len([d for d in LORIENT["daily"] if d["date"] > "2026-12-11"])
    for page, cls, more in ((band, "wf", 0), (pills, "wp", 2), (line, "wl", 8)):
        hours = strip(page, "h")
        assert hours.count(f'<div class="{cls}">') == 72 and strip(page, "d").count(f'<div class="{cls}">') == days
        assert "65" in re.findall(rf'<div class="{cls}">(.*?)</div>', hours)[3] and "90" in re.findall(rf'<div class="{cls}">(.*?)</div>', hours)[3]
        assert height(page, "h") == height(band, "h") + more and height(page, "d") == height(band, "d") + more
    assert 'rx="12" fill="#22304A"' in strip(pills, "h")
    assert 'stroke="#E8EEF6"' in strip(line, "h") and 'stroke="#E8EEF6"' in strip(line, "d")


def test_the_editor_offers_the_blocks_and_the_ways_of_the_rain_and_the_wind_in_both_languages() -> None:
    """The blocks are a list to tick (all of them, unless the card says which); the rain and the wind in every style since
    2026-12-20 (`rain_style`, `wind_style`: tests_ha/test_card_strip_ways.py), the ways of the sky of the cards set up before
    still read; the defaults are not written in the card."""
    assert "const HOME_BLOCKS = ['now', 'sky_band', 'rain_hour', 'season', 'hours', 'days'];" in SOURCE
    assert "const SKY_RAINS = ['veil', 'ribbon', 'columns'];" in SOURCE and "const SKY_WINDS = ['band', 'pills', 'line'];" in SOURCE
    assert "{ name: 'home_blocks', selector: { select: { multiple: true, mode: 'list', options: HOME_BLOCKS.map(" in SOURCE
    assert "{ name: 'rain_style', selector:" in SOURCE and "{ name: 'wind_style', selector:" in SOURCE
    for line in ("delete config.home_blocks;", "if (config.sky_rain === SKY_RAINS[0]) delete config.sky_rain;", "if (config.sky_wind === SKY_WINDS[0]) delete config.sky_wind;"):
        assert line in SOURCE
    keys = ["home_blocks", "home_blocks_help", "rain_style", "wind_style"]
    keys += [f"block_{b}" for b in ("now", "sky_band", "rain_hour", "season", "hours", "days")]
    keys += [f"rain_{v}" for v in ("veil", "ribbon", "columns")] + [f"wind_{v}" for v in ("band", "pills", "line")]
    for key in keys:
        assert SOURCE.count(f"{key}: '") == 2, key  # French and English


def test_a_card_of_the_home_page_alone_with_some_blocks_is_as_high_as_what_it_shows() -> None:
    """The owner's choice for "only the days" (2026-12-13): the card shorter rather than its strips stretched. With the home page
    alone (`pages: [home]`) and only some of its blocks, it is as high as its content (`court`) and cuts nothing from its
    strips; any other card keeps the 824 px of the sketches at least (it grows with a longer page: 2026-12-20). A sections view
    asks both for the height of their content."""
    data = {"point": LORIENT, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}

    def grid(config: dict[str, Any]) -> dict[str, Any]:
        payload = {"lang": "fr", "width": 412, "now_ms": NOW * 1000, "data": data, "config": {"forecast_style": "sky", **config}}
        result = subprocess.run(
            ["node", str(HARNESS), str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)["grid"]

    fixed = {"columns": 12, "min_columns": 12, "rows": "auto"}
    assert grid({"_pages": ["home"], "home_blocks": ["days"]}) == {"columns": 12, "min_columns": 12, "rows": "auto"}
    for config in (
        {"home_blocks": ["days"]},  # other pages too: their height
        {"_pages": ["home"]},  # every block: the height of the sketches
        {"_pages": ["home"], "home_blocks": ["now", "sky_band", "rain_hour", "season", "hours", "days"]},
        {"_pages": ["home"], "home_blocks": ["clock"]},  # nothing known: every block
    ):
        assert grid(config) == fixed, config

    def heights(page: str) -> list[int]:
        return [int(re.search(r'class="cols sk-i" style="width:[^;"]*;height:(\d+)px', strip(page, k)).group(1)) for k in "hd"]

    blocks = ["season", "hours", "days"]
    tall, cut = heights(home(config={"_pages": ["home"], "home_blocks": blocks})), heights(home(config={"home_blocks": blocks}))
    assert 'class="puce' in home(config={"home_blocks": blocks})
    assert tall[0] > cut[0] and tall[1] > cut[1]  # the line of the season no longer takes its room from them
