"""The rain of the home page of the clouds style, and its strips that scroll (small columns from sketch C of 2026-12-01; a veil
since 2026-12-20, the owner: "the veil").

The hours and the days draw their rain as a veil at the finest step of the answer (the nowcast, AROME-PI's quarter hours, then
the hours; the days hour by hour), as the drawn sky draws it: its height logarithmic and its colours those of the drawn sky, with
their scale in the title of the days. Each hour writes its amount under it, else its chance of rain; each day its amount, and no
chance. The strips go on over every hour of `hourly` (72) and every day of `daily`, scrolled sideways. The hours of sunshine and
the strip of AROME-PI's quarter hours are on the Details page only. The answer is the one recorded at Angoulême on 2026-11-22; the
rain of each case is made up and labelled as such. Drawn by Node outside a browser (``card_render.cjs``); the scrolling itself is
checked in a browser by the `card` job.
"""

from __future__ import annotations

import copy
import json
import math
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import HARNESS, text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_795_378_800  # 2026-11-22 20:20 UTC (21:20 in Angoulême, UTC+1)
HOUR = NOW - NOW % 3600  # 20:00 UTC, the hour under way
ANGOULEME = recorded("point_angouleme_2026-11-22.json")
# The colours of the rain of the drawn sky, by class of the radar (mm/h, each from its lower bound), read in the card.
SKY_RAIN = [(float(m), c) for m, c in re.findall(r"\[([\d.]+), '(#[0-9A-F]{6})'\]", re.search(r"const SKY_RAIN = \[(.*?)\];", CARD_FILE.read_text(encoding="utf-8")).group(1))]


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


def veil(html: str) -> tuple[list[dict[str, float]], list[str]]:
    """The runs of the veil of a strip (where it starts and ends, its height: the fade of each goes from its top to its base), and
    the colours of its steps in order, the same colour once."""
    fades = {g: (float(a), float(b)) for g, a, b in re.findall(r'<linearGradient id="(\w+?)f" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="([\d.-]+)" y2="([\d.-]+)">', html)}
    runs = []
    for d, g in re.findall(r'<path d="([^"]+)" fill="url\(#\w+c\)" mask="url\(#(\w+?)m\)"/>', html):
        x1, x0 = (float(v) for v in re.search(r" L([\d.-]+) [\d.-]+ L([\d.-]+) [\d.-]+Z$", d).groups())
        top, base = fades[g]
        runs.append({"x0": x0, "x1": x1, "h": round(base - top, 1)})
    # the gradient the runs are filled with, found by the id they name: the ids are drawn at random (`uid`), so one of another
    # gradient of the strip can end in "c" too (one render in 36, the first gradient of the strip, then read without its colours)
    named = re.search(r'fill="url\(#(\w+c)\)" mask="url\(#\w+?m\)"', html)
    shared = named and re.search(rf'<linearGradient id="{named.group(1)}"[^>]*>(.*?)</linearGradient>', html)
    stops = re.findall(r'stop-color="(#[0-9A-F]{6})"', shared.group(1)) if shared else []
    return runs, [c for i, c in enumerate(stops) if i == 0 or c != stops[i - 1]]


def amounts_of_hours(hours: str) -> list[str]:
    """What each hour writes under its rain: its amount, its chance, or nothing."""
    return [text(x) for x in re.findall(r'<span class="pc"[^>]*>(.*?)</span>', hours)]


def dry(point: dict[str, Any]) -> dict[str, Any]:
    """The point with no rain anywhere (made up): the nowcast, AROME-PI and the hours all dry."""
    point = copy.deepcopy(point)
    point["rain_nowcast"].update({"rate_5m_mm_h": [0.0] * 12, "mm_per_step": [0.0] * 4, "start_utc": NOW - NOW % 300})
    for step in point["short_term"]["steps"]:
        step.update(precipitation="none", rain_mm=0.0)
    for h in point["hourly"]:
        h["precipitation_mm"] = 0.0
    return point


def test_the_scale_of_the_veil_is_in_the_title_of_the_days() -> None:
    """A swatch per class of the radar in the colours of the veil, those of the drawn sky (its last, 32 mm/h, said "32+"), every
    other bound and the unit; no line of its own."""
    assert [m for m, _ in SKY_RAIN] == [0.1, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0]
    home = render(ANGOULEME)["home"]
    title = re.search(r'<b>10 jours · max et min</b><i>›</i></button><span>(.*?)</span></div>', home).group(1)
    assert re.findall(r'background:(#[0-9A-F]{6})', title) == [c for _, c in SKY_RAIN]
    assert text(title) == "0,1 1 4 16 32+ mm/h"
    assert "0.1 1 4 16 32+ mm/h" in text(render(ANGOULEME, lang="en")["home"])
    assert "soleil · pluie · vent" not in text(home) and "pluie · vent" not in text(home)


def test_the_hours_write_their_amount_and_their_chance_the_days_their_amount_or_dry() -> None:
    """Made-up rain at every hour of 14 days (`rain_hourly`) and a chance of rain each hour and each day: past the nowcast and
    AROME-PI (the first six hours, from the recorded answer: dry, then a little rain), each hour writes its amount, and its chance on the
    line below; the days write theirs (the daily total, since 2026-12-12), else "dry", or their chance alone when it is one in two or more."""
    point = copy.deepcopy(ANGOULEME)
    point["rain_hourly"] = {"start_utc": HOUR, "interval_minutes": 60, "mm_per_step": [0.6] * 336}
    for h in point["hourly"]:
        h.update(precipitation_mm=0.6, precipitation_probability_pct=40)
    for d in point["daily"]:
        d["rain_probability_pct"] = 40
    home = render(point)["home"]
    hours = amounts_of_hours(hours_block(home))
    assert len(hours) == 144 and hours[6:72] == ["0,6 mm"] * 66 and hours[72:] == ["40 %"] * 72
    assert all(x == "" or x.endswith(" mm") for x in hours[:6]) and "" in hours[:6] and " sec " not in f" {text(hours_block(home))} "
    assert amounts(days_block(home)) == ["21 mm", "0,5 mm", "4 mm", "8 mm", "sec", "sec", "sec", "0,8 mm", "sec", "sec"]
    assert "%" not in text(days_block(home))
    for d in point["daily"]:
        d["rain_probability_pct"] = 80
    likely = amounts(days_block(render(point)["home"]))
    assert likely == ["21 mm", "0,5 mm", "4 mm", "8 mm", "80 %", "80 %", "80 %", "0,8 mm", "80 %", "80 %"]
    parched = dry(ANGOULEME)
    for h in parched["hourly"]:
        h["precipitation_probability_pct"] = 40
    assert amounts_of_hours(hours_block(render(parched)["home"])) == ["40 %"] * 72


def test_hours_with_neither_an_amount_nor_a_chance_leave_out_their_line() -> None:
    """Made up: the hours dry and the answer without a chance of rain (as the recorded answer of Chamonix in the demo): no hour
    writes anything under the rain, and the strip leaves that line out (15 px), as it did the line of the chance before the veil;
    the home page of Chamonix went 1 to 13 px past the card with it."""
    point = dry(ANGOULEME)
    for h in point["hourly"]:
        h["precipitation_probability_pct"] = None
    hours = hours_block(render(point)["home"])
    assert amounts_of_hours(hours) == []
    wet = dry(ANGOULEME)
    wet["hourly"][10]["precipitation_mm"] = 1.0
    for h in wet["hourly"]:
        h["precipitation_probability_pct"] = None
    said = amounts_of_hours(hours_block(render(wet)["home"]))
    assert len(said) == 72 and said[10] == "1 mm" and said.count("") == 71
    height = lambda block: int(re.search(r'<div class="cols" style="width:[\d.]+px;height:(\d+)px">', block).group(1))  # noqa: E731
    assert height(hours_block(render(wet)["home"])) - height(hours) == 15


def test_the_hours_draw_their_rain_in_a_veil_at_the_finest_step_in_the_colours_of_the_drawn_sky() -> None:
    """Made up: the nowcast rains 2 mm/h from 20:20 to 20:30 UTC, AROME-PI 0.25 mm in its quarter hour of 21:30 (the step that ends
    at 21:45), the hours 4 mm at 06:00 the next day and 20 mm 40 hours on, beyond the hours in view; dry elsewhere."""
    point = dry(ANGOULEME)
    point["rain_nowcast"]["rate_5m_mm_h"] = [2.0, 2.0] + [0.0] * 10
    for step in point["short_term"]["steps"]:
        if step["time_utc"] == HOUR + 105 * 60:
            step.update(precipitation="rain", rain_mm=0.25)
    for h in point["hourly"]:
        if h["time_utc"] in (HOUR + 10 * 3600, HOUR + 40 * 3600):
            h["precipitation_mm"] = 4.0 if h["time_utc"] == HOUR + 10 * 3600 else 20.0
    home = render(point)["home"]
    runs, colours = veil(hours_block(home))
    sky = dict(SKY_RAIN)
    assert colours == [sky[2.0], sky[1.0], sky[4.0], sky[16.0]]  # 2, 1, 4 and 20 mm/h
    cw = 380 / 7  # 412 px wide: 380 inside, 7 hours in view (since 2026-12-12)
    starts = [(r["x0"], r["x1"]) for r in runs]
    expected = [(cw / 3, cw / 2), (1.5 * cw, 1.75 * cw), (10 * cw, 11 * cw), (40 * cw, 41 * cw)]  # from 20:00 UTC, an hour a column
    assert len(starts) == 4 and all(abs(a - x) < 0.1 and abs(b - y) < 0.1 for (a, b), (x, y) in zip(starts, expected, strict=True))
    assert runs[3]["x0"] > 380  # scrolled to
    # No line under the hours since 2026-12-20 (the owner: "take the dash away"): a dry hour has nothing under it.
    assert 'class="rb"' not in hours_block(home)


def test_the_height_of_the_veil_is_logarithmic_each_class_one_notch_higher() -> None:
    point = dry(ANGOULEME)
    # Hours from now (after AROME-PI's six hours), mm (made up).
    rates = {8: 0.5, 10: 1.0, 12: 2.0, 14: 4.0, 16: 8.0, 18: 16.0, 20: 32.0, 22: 64.0}
    for h in point["hourly"]:
        k = (h["time_utc"] - HOUR) // 3600
        if k in rates:
            h["precipitation_mm"] = rates[k]
    heights = [r["h"] for r in veil(hours_block(render(point)["home"]))[0]]
    assert len(heights) == 8
    steps = [round(b - a, 1) for a, b in zip(heights, heights[1:], strict=False)]
    notch = 30 / math.log2(32 / 0.05)  # the zone is 30 px
    assert all(abs(s - notch) <= 0.2 for s in steps[1:6]) and steps[6] == 0  # 64 mm/h no higher than 32
    assert heights[-1] == 30


def test_the_days_draw_the_rain_hours_of_the_answer_in_a_veil_hour_by_hour() -> None:
    """Made-up `rain_hourly` for 14 days from the hour under way: 3 mm at 09:00, 10:00 and 11:00 (local) on the 27th, the 4th
    to 7th days of the hours beyond `hourly`; one day all unknown (null), which has no veil but its amount (the daily total)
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
    assert 'class="rb"' not in days  # no line under the rain of the days (2026-12-20)
    runs, colours = veil(days)
    assert colours == [dict(SKY_RAIN)[2.0]] and len(runs) == 1  # 3 mm/h, from 09:00 to 12:00
    cw = 380 / 5  # 5 days in view on a phone (7 before 2026-12-12)
    assert abs(runs[0]["x0"] - (5 * cw + 6 + 9 / 24 * (cw - 12))) < 0.1 and abs(runs[0]["x1"] - (5 * cw + 6 + 12 / 24 * (cw - 12))) < 0.1
    assert amounts(days) == ["21 mm", "0,5 mm", "4 mm", "8 mm", "sec", "sec", "sec", "0,8 mm", "sec", "sec"]


def test_without_rain_hourly_the_days_take_the_hours_and_a_day_without_any_says_its_amount() -> None:
    """An API from before `rain_hourly`, or a recorded answer: the 72 hours of `hourly` for the first days, never a dry look for
    the others: their total under their columns, as every day."""
    days = days_block(render(ANGOULEME)["home"])
    assert amounts(days) == ["21 mm", "0,5 mm", "4 mm", "8 mm", "sec", "sec", "sec", "0,8 mm", "sec", "sec"]
    assert 'class="rb"' not in days  # no line under the rain of the days (2026-12-20: "take the dash away")


def test_the_strips_go_on_over_every_hour_and_every_day_scrolled_to() -> None:
    """7 hours and 5 days in view on a phone (since 2026-12-12; 24 hours by 2 and 7 days before; 18 hours and 9 days on a wide
    card), the others to the right; the temperatures on one scale for all."""
    point = copy.deepcopy(ANGOULEME)
    hot = next(h for h in point["hourly"] if h["time_utc"] == HOUR + 50 * 3600)
    hot["temp_c"] = 30.0  # made up, 50 hours on
    point["daily"][9]["tmax"] = 31.0  # made up, the tenth day
    home = render(point)["home"]
    assert 'data-defil="h"><div class="cols" style="width:3908.6px' in home  # 72 hours of 380 / 7 px
    assert 'data-defil="d"><div class="cols" style="width:760px' in home  # 10 days of 380 / 5 px
    assert "72 h · heure par heure" in text(home) and "10 jours · max et min" in text(home)
    english = text(render(point, lang="en")["home"])
    assert "72 h · hour by hour" in english and "10 days · high and low" in english
    # The scale of the hours over all of them: 30° at the top of the curve (y 22, its label 9 px under, 16 px lower again under
    # the rows of the clouds), the 7 hours in view in its lower half (the curve is 13 px flatter here, for the pill of the season).
    labels = re.findall(r'<span class="lb" style="left:[\d.-]+px;top:([\d.-]+)px;width:44px;[^"]*">([-\d]+)°</span>', hours_block(home))
    assert ("47", "30") in labels and min(float(top) for top, _ in labels[:7]) > 70
    assert "31°" in text(days_block(home))
    wide = render(point, width=1200)["home"]
    assert 'data-defil="d"><div class="cols" style="width:1284.4px' in wide  # 9 days of 1156 / 9 px in view


def test_a_swipe_on_a_strip_scrolls_it_and_never_changes_the_page() -> None:
    """The page changes with a swipe of 50 px across the card; one that starts on a strip is the strip's (a finger scrolls it
    by itself, the mouse drags it). Checked in a browser by the `card` job (tools/card_in_home_assistant.py)."""
    source = CARD_FILE.read_text(encoding="utf-8")
    assert "this._swipe = ev.target.closest('.carte-zone,[data-marine-range],[data-mtn-range],[data-day-range]') || strip ? null" in source
    assert re.search(r"\n\.defil\{overflow-x:auto;overflow-y:hidden;scrollbar-width:none", source)
    assert "if (start && (this._page !== start || scrolled || this._day)) { this._day = null; this._aimed = null; this._page = start; if (start === 'place') this._placeView = this._startTab(); this._defil = {}; this._render(); }" in source


def test_the_home_page_has_no_strip_of_quarter_hours_and_details_keep_theirs() -> None:
    """Moved to the Details page on 2026-12-01: it said again what the columns of the hours show."""
    point = dry(ANGOULEME)
    for step in point["short_term"]["steps"][2:5]:
        step.update(precipitation="rain", rain_mm=0.3)
    out = render(point)
    assert 'class="q6"' not in out["home"] and "par quart d’heure" not in text(out["home"])
    assert "Jusqu’à 2 h · par quart d’heure" in text(out["details"])
