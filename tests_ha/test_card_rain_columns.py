"""The rain of the home page in small columns, and its strips that scroll (sketch C chosen on 2026-12-01, then the scrolling).

The hours and the days draw their rain as small columns at the finest step of the answer (the nowcast by quarter hour,
AROME-PI's quarter hours, then the hours; the days by 3 hours), their height logarithmic and their colour the radar's of the
Vigie website, with its scale in the title of the days; no amount is written, except for a day the answer gives no hour of. The
strips go on over every hour of `hourly` (72) and every day of `daily`, 24 hours and 7 days in view, scrolled sideways. The
hours of sunshine and the strip of AROME-PI's quarter hours are on the Details page only, and the days no longer say their chance
of rain. The answer is the one recorded at Angoulême on 2026-11-22; the rain of each case is made up and labelled as such.
Drawn by Node outside a browser (``card_render.cjs``); the scrolling itself is checked in a browser by the `card` job.
"""

from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import HARNESS, text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_795_378_800  # 2026-11-22 20:20 UTC (21:20 in Angoulême, UTC+1)
HOUR = NOW - NOW % 3600  # 20:00 UTC, the hour under way
ANGOULEME = recorded("point_angouleme_2026-11-22.json")
# The classes of the radar of the Vigie website, read where the site's legend is set.
RAIN_LEGEND = Path(__file__).resolve().parents[1] / "app" / "collectors" / "meteofrance_rain_field.py"


def render(point: dict[str, Any], *, lang: str = "fr", width: int = 412) -> dict[str, Any]:
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": NOW * 1000, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def hours_block(home: str) -> str:
    return home.split('data-defil="h"')[1].split('data-defil="d"')[0]


def days_block(home: str) -> str:
    return home.split('data-defil="d"')[1]


def amounts(days: str) -> list[str]:
    """The amount of rain written under each day (since 2026-12-12): "21 mm", "0,5 mm" or "sec"."""
    return [text(x) for x in re.findall(r'<b class="dm"[^>]*>(.*?)</b>', days)]


def columns(html: str) -> list[dict[str, Any]]:
    """The columns of rain: their x, width, height and colour."""
    found = re.findall(r'<rect class="rc" x="([\d.]+)" y="[\d.-]+" width="([\d.]+)" height="([\d.]+)" rx="[\d.]+" fill="(#[0-9a-f]{6})"/>', html)
    return [{"x": float(x), "w": float(w), "h": float(h), "fill": f} for x, w, h, f in found]


def dry(point: dict[str, Any]) -> dict[str, Any]:
    """The point with no rain anywhere (made up): the nowcast, AROME-PI and the hours all dry."""
    point = copy.deepcopy(point)
    point["rain_nowcast"].update({"rate_5m_mm_h": [0.0] * 12, "mm_per_step": [0.0] * 4, "start_utc": NOW - NOW % 300})
    for step in point["short_term"]["steps"]:
        step.update(precipitation="none", rain_mm=0.0)
    for h in point["hourly"]:
        h["precipitation_mm"] = 0.0
    return point


def legend() -> list[tuple[float, str]]:
    return [(float(m), c) for m, c in re.findall(r'RainLegendClass\(([\d.]+), "(#[0-9a-f]{6})"', RAIN_LEGEND.read_text(encoding="utf-8"))]


def test_the_scale_of_the_radar_is_in_the_title_of_the_days() -> None:
    """A swatch per class of the site's radar (its last, 64 mm/h, said "32+"), every other bound and the unit; no line of its own."""
    site = legend()
    assert [m for m, _ in site][:8] == [0.1, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0]
    home = render(ANGOULEME)["home"]
    title = re.search(r'<div class="st"><b>10 jours · max et min</b><span>(.*?)</span></div>', home).group(1)
    assert re.findall(r'background:(#[0-9a-f]{6})', title) == [c for _, c in site][:8]
    assert text(title) == "0,1 1 4 16 32+ mm/h"
    assert "0.1 1 4 16 32+ mm/h" in text(render(ANGOULEME, lang="en")["home"])
    assert "soleil · pluie · vent" not in text(home) and "pluie · vent" not in text(home)


def test_the_hours_write_no_amount_of_rain_the_days_write_theirs_and_no_chance() -> None:
    """Made-up rain at every hour of 14 days (`rain_hourly`) and a chance of rain each hour and each day: the hours keep their
    chance and write no amount ("mm" only in the unit of the scale), the days lose their chance and write their amount (the daily
    total, since 2026-12-12)."""
    point = copy.deepcopy(ANGOULEME)
    point["rain_hourly"] = {"start_utc": HOUR, "interval_minutes": 60, "mm_per_step": [0.6] * 336}
    for h in point["hourly"]:
        h.update(precipitation_mm=0.6, precipitation_probability_pct=40)
    for d in point["daily"]:
        d["rain_probability_pct"] = 80
    home = render(point)["home"]
    assert re.sub(r"mm/h", "", text(hours_block(home))).count("mm") == 0 and " sec " not in f" {text(hours_block(home))} "
    assert amounts(days_block(home)) == ["21 mm", "0,5 mm", "4 mm", "8 mm", "sec", "sec", "sec", "0,8 mm", "sec", "sec"]
    assert "40 %" in text(hours_block(home)) and "%" not in text(days_block(home))


def test_the_hours_draw_a_column_per_quarter_hour_then_per_hour_in_the_colours_of_the_radar() -> None:
    """Made up: the nowcast rains 2 mm/h from 20:20 to 20:30 UTC (its quarter hour, 20:15), AROME-PI 0.25 mm in its quarter hour
    of 21:30 (the step that ends at 21:45), the hours 4 mm at 06:00 the next day and 20 mm 40 hours on, beyond the 24 hours in view; dry elsewhere."""
    point = dry(ANGOULEME)
    point["rain_nowcast"]["rate_5m_mm_h"] = [2.0, 2.0] + [0.0] * 10
    for step in point["short_term"]["steps"]:
        if step["time_utc"] == HOUR + 105 * 60:
            step.update(precipitation="rain", rain_mm=0.25)
    for h in point["hourly"]:
        if h["time_utc"] in (HOUR + 10 * 3600, HOUR + 40 * 3600):
            h["precipitation_mm"] = 4.0 if h["time_utc"] == HOUR + 10 * 3600 else 20.0
    home = render(point)["home"]
    cols = columns(hours_block(home))
    assert [c["fill"] for c in cols] == ["#22c55e", "#2563eb", "#facc15", "#dc2626"]  # 2, 1, 4 and 20 mm/h
    cw = 380 / 7  # 412 px wide: 380 inside, 7 hours in view (since 2026-12-12; 12 slots of 2 hours before)
    assert cols[0]["w"] < cw / 4 + 0.5 and cols[1]["w"] < cw / 4 + 0.5  # a quarter hour of an hour's column
    assert abs(cols[2]["w"] - (cw - 8 - 1)) < 0.1  # an hour: the whole column, 4 px off its sides, 1 px apart
    assert cols[3]["x"] > 380  # scrolled to
    # A thin line under every hour, the 72 hours.
    assert hours_block(home).count('class="rb"') == 72


def test_the_height_of_a_column_is_logarithmic_each_class_one_notch_higher() -> None:
    point = dry(ANGOULEME)
    # Hours from now (after AROME-PI's six hours), mm (made up).
    rates = {8: 0.5, 10: 1.0, 12: 2.0, 14: 4.0, 16: 8.0, 18: 16.0, 20: 32.0, 22: 64.0}
    for h in point["hourly"]:
        k = (h["time_utc"] - HOUR) // 3600
        if k in rates:
            h["precipitation_mm"] = rates[k]
    heights = [c["h"] for c in columns(hours_block(render(point)["home"]))]
    assert len(heights) == 8
    steps = [round(b - a, 1) for a, b in zip(heights, heights[1:], strict=False)]
    notch = 30 / math.log2(32 / 0.05)  # the zone is 30 px
    assert all(abs(s - notch) <= 0.15 for s in steps[1:6]) and steps[6] == 0  # 64 mm/h no higher than 32
    assert heights[-1] == 30


def test_the_days_take_the_rain_hours_of_the_answer_by_three_hours() -> None:
    """Made-up `rain_hourly` for 14 days from the hour under way: 3 mm at 09:00, 10:00 and 11:00 (local) on the 27th, the 4th
    to 7th days of the hours beyond `hourly`; one day all unknown (null), which has no columns but its amount (the daily total)
    as every day."""
    point = copy.deepcopy(ANGOULEME)
    values: list[float | None] = [0.0] * 336
    start_27 = 1_795_734_000  # 2026-11-27 00:00 in Angoulême (UTC+1), in UTC
    for k in (9, 10, 11):
        values[(start_27 + k * 3600 - HOUR) // 3600] = 3.0
    start_29 = start_27 + 2 * 86400
    for k in range(24):
        values[(start_29 + k * 3600 - HOUR) // 3600] = None
    point["rain_hourly"] = {"start_utc": HOUR, "interval_minutes": 60, "mm_per_step": values}
    home = render(point)["home"]
    days = days_block(home)
    assert days.count('class="rb"') == 9  # every day but the unknown one
    cols = columns(days)
    assert [c["fill"] for c in cols] == ["#22c55e"]  # 3 mm/h, the bin 09:00 to 12:00
    cw = 380 / 5  # 5 days in view on a phone (7 before 2026-12-12)
    assert 5 * cw < cols[0]["x"] < 6 * cw  # the 27th is the sixth day
    assert abs(cols[0]["x"] - (5 * cw + 6 + 9 / 24 * (cw - 12))) < 0.2 and abs(cols[0]["w"] - ((cw - 12) / 8 - 1)) < 0.2
    assert amounts(days) == ["21 mm", "0,5 mm", "4 mm", "8 mm", "sec", "sec", "sec", "0,8 mm", "sec", "sec"]


def test_without_rain_hourly_the_days_take_the_hours_and_a_day_without_any_says_its_amount() -> None:
    """An API from before `rain_hourly`, or a recorded answer: the 72 hours of `hourly` for the first days, never a dry look for
    the others: their total under their columns, as every day."""
    days = days_block(render(ANGOULEME)["home"])
    assert amounts(days) == ["21 mm", "0,5 mm", "4 mm", "8 mm", "sec", "sec", "sec", "0,8 mm", "sec", "sec"]
    bases = re.findall(r'<rect class="rb" x="([\d.]+)" y="24" width="([\d.]+)"', days)
    assert len(bases) == 4
    cw = 380 / 5
    assert abs(float(bases[1][1]) - (cw - 12)) < 0.2  # a whole day
    # Today from 21:00 (local), the fourth day to 21:00, the end of the 72 hours.
    assert abs(float(bases[0][1]) - 3 / 24 * (cw - 12)) < 0.2 and abs(float(bases[3][1]) - 21 / 24 * (cw - 12)) < 0.2


def test_the_strips_go_on_over_every_hour_and_every_day_scrolled_to() -> None:
    """7 hours and 5 days in view on a phone (since 2026-12-12; 24 hours by 2 and 7 days before; 18 hours and 9 days on a wide
    card), the others to the right; the temperatures on one scale for all."""
    point = copy.deepcopy(ANGOULEME)
    hot = next(h for h in point["hourly"] if h["time_utc"] == HOUR + 50 * 3600)
    hot["temp_c"] = 30.0  # made up, 50 hours on
    point["daily"][9]["tmax"] = 31.0  # made up, the tenth day
    home = render(point)["home"]
    assert '<div class="defil" data-defil="h"><div class="cols" style="width:3908.6px' in home  # 72 hours of 380 / 7 px
    assert '<div class="defil" data-defil="d"><div class="cols" style="width:760px' in home  # 10 days of 380 / 5 px
    assert "72 h · heure par heure" in text(home) and "10 jours · max et min" in text(home)
    english = text(render(point, lang="en")["home"])
    assert "72 h · hour by hour" in english and "10 days · high and low" in english
    # The scale of the hours over all of them: 30° at the top of the curve (y 22, its label 9 px under, 16 px lower again under
    # the rows of the clouds), the 7 hours in view in its lower half (the curve is 13 px flatter here, for the pill of the season).
    labels = re.findall(r'<span class="lb" style="left:[\d.-]+px;top:([\d.-]+)px;width:44px;[^"]*">([-\d]+)°</span>', hours_block(home))
    assert ("47", "30") in labels and min(float(top) for top, _ in labels[:7]) > 70
    assert "31°" in text(days_block(home))
    wide = render(point, width=1200)["home"]
    assert '<div class="defil" data-defil="d"><div class="cols" style="width:1284.4px' in wide  # 9 days of 1156 / 9 px in view


def test_a_swipe_on_a_strip_scrolls_it_and_never_changes_the_page() -> None:
    """The page changes with a swipe of 50 px across the card; one that starts on a strip is the strip's (a finger scrolls it
    by itself, the mouse drags it). Checked in a browser by the `card` job (tools/card_in_home_assistant.py)."""
    source = CARD_FILE.read_text(encoding="utf-8")
    assert "this._swipe = ev.target.closest('.carte-zone,[data-marine-range],[data-mtn-range]') || strip ? null" in source
    assert re.search(r"\n\.defil\{overflow-x:auto;overflow-y:hidden;scrollbar-width:none", source)
    assert "if (start && (this._page !== start || scrolled)) { this._page = start; if (start === 'place') this._placeView = this._startTab(); this._defil = {}; this._render(); }" in source


def test_the_home_page_has_no_strip_of_quarter_hours_and_details_keep_theirs() -> None:
    """Moved to the Details page on 2026-12-01: it said again what the columns of the hours show."""
    point = dry(ANGOULEME)
    for step in point["short_term"]["steps"][2:5]:
        step.update(precipitation="rain", rain_mm=0.3)
    out = render(point)
    assert 'class="q6"' not in out["home"] and "par quart d’heure" not in text(out["home"])
    assert "Jusqu’à 2 h · par quart d’heure" in text(out["details"])
