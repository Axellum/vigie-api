"""The clouds by level and the light of the home page's strips (sketch C, "Traits", chosen on 2026-12-01).

Under the icons of the hours and of the days, three rows of small strokes give the high, middle and low clouds, an hour each in
the hours and 3 hours in the days (the cut of the rain), more opaque as the sky is more covered; under the temperatures, a dotted
line gives the solar radiation to come, its scale a clear sky, the peak of each day written in W/m² in the hours. They come from
`sky_hourly` of the answer (14 days, the radiation of a step the mean over it), else from the hours of `hourly` (72 hours, the
radiation of a time the mean of the hour before it). Nothing is drawn, and no room taken, where the answer gives none. The card
is one row higher for them (824 px). The answer is the one recorded at Angoulême on 2026-11-22; the sky of each case is made up
and labelled as such. Drawn by Node outside a browser (``card_render.cjs``).
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .test_card_rain_columns import ANGOULEME, HOUR, days_block, hours_block, render

SKY_KEYS = ("cloud_high_pct", "cloud_mid_pct", "cloud_low_pct", "shortwave_wm2")
ROW_Y = {1.4: "high", 6.2: "mid", 11.0: "low"}


def strokes(html: str) -> list[dict[str, Any]]:
    """The strokes of the clouds: their x, row, width and opacity."""
    found = re.findall(r'<rect class="nu" x="([\d.-]+)" y="([\d.]+)" width="([\d.]+)" height="3.2" rx="1.6" fill="[^"]+" fill-opacity="([\d.]+)"/>', html)
    return [{"x": float(x), "row": ROW_Y[float(y)], "w": float(w), "o": float(o)} for x, y, w, o in found]


def peaks(html: str) -> list[int]:
    """The peaks of light written in the hours (W/m²)."""
    return [int(v) for v in re.findall(r'<span class="lb2 wm"[^>]*>(?:<i class="tint-dot"[^>]*></i>)?(\d+)&nbsp;W/m²</span>', html)]


def heights(html: str) -> list[int]:
    return [int(h) for h in re.findall(r'class="cols" style="width:[^;"]*;height:(\d+)px"', html)]


def opacity(pct: float) -> float:
    return round((0.07 + pct / 100 * 0.78) * 100, 1) / 100


def test_the_hours_draw_three_rows_of_clouds_an_hour_each_from_the_hours_of_the_answer() -> None:
    """Without `sky_hourly` (an instance from before it, this recording), the clouds of `hourly`: 72 hours, an hour a column (7 in
    view on a phone since 2026-12-12), a stroke per row and per hour, 4 px off the sides of its column; a covered sky more opaque."""
    hours = hours_block(render(ANGOULEME)["home"])
    drawn = strokes(hours)
    given = [h for h in ANGOULEME["hourly"] if h["time_utc"] >= HOUR]
    assert len(given) == 72
    expected = sum(h[k] is not None for h in given for k in SKY_KEYS[:3])
    assert len(drawn) == expected
    # The first hour, the three levels top to bottom (high, middle, low), the opacity by the cover.
    first = [s for s in drawn if s["x"] < drawn[0]["x"] + 0.5]
    assert [s["row"] for s in first] == ["high", "mid", "low"]
    for s, key in zip(first, SKY_KEYS[:3], strict=True):
        assert abs(s["o"] - opacity(given[0][key])) < 0.002, (key, s, given[0][key])
    # An hour a column of 380 / 7 px: its stroke as wide as the column less 4 px each side, the next one in the next column.
    highs = [s for s in drawn if s["row"] == "high"]
    cw = 380 / 7
    assert abs(highs[0]["x"] - 4) < 0.15 and abs(highs[0]["w"] - (cw - 8)) < 0.15
    assert abs(highs[1]["x"] - (cw + 4)) < 0.15


def test_the_light_is_a_dotted_line_and_the_hours_write_the_peak_of_each_day() -> None:
    """The radiation of an hour is the value of the next one in `hourly` (the mean of the hour before it); the peak of each day
    is written in W/m², not the one of the day under way at night (none: its light is over)."""
    home = render(ANGOULEME)["home"]
    hours, days = hours_block(home), days_block(home)
    assert 'class="ov lumiere"' in hours and 'stroke-dasharray="0.1 4.2"' in hours and 'class="ov lumiere"' in days
    by_time = {h["time_utc"]: h for h in ANGOULEME["hourly"]}
    offset = ANGOULEME["utc_offset_s"]
    best: dict[int, float] = {}
    for t in range(HOUR, HOUR + 72 * 3600, 3600):
        v = by_time.get(t + 3600, {}).get("shortwave_wm2")
        if v is not None:
            day = (t + offset) // 86400
            best[day] = max(best.get(day, 0.0), v)
    expected = [round(v) for day, v in sorted(best.items()) if v >= 25 and day != (HOUR + offset) // 86400]
    assert len(expected) >= 2 and peaks(hours) == expected
    assert "W/m²" not in days  # the days draw the line, without a number


def test_sky_hourly_comes_first_and_reaches_the_days_after_the_hours() -> None:
    """With `sky_hourly` (made up: only low clouds, full), the strokes are its own, and the days get some past the 72 hours."""
    point = copy.deepcopy(ANGOULEME)
    n = 14 * 24
    offset = point["utc_offset_s"]
    point["sky_hourly"] = {
        "start_utc": HOUR, "interval_minutes": 60,
        "cloud_low_pct": [100] * n, "cloud_mid_pct": [None] * n, "cloud_high_pct": [None] * n,
        "shortwave_wm2": [300 if 10 <= ((HOUR + i * 3600 + offset) // 3600) % 24 < 15 else 0 for i in range(n)],
    }
    home = render(point)["home"]
    hours, days = strokes(hours_block(home)), strokes(days_block(home))
    assert hours and all(s["row"] == "low" and s["o"] == 0.85 for s in hours)
    assert peaks(hours_block(home)) == [300, 300, 300]
    # The days: 5 in view on a phone (380 / 5 px each, 7 before 2026-12-12), the 10 of the answer scrolled to; strokes in all of them.
    cw = 380 / 5
    assert {int(s["x"] // cw) for s in days} == set(range(10))
    # Without it, the clouds of the 72 hours only: nothing past the fourth day.
    assert max(s["x"] for s in strokes(days_block(render(ANGOULEME)["home"]))) < 4 * cw


def test_without_clouds_nor_light_nothing_is_drawn_and_no_room_is_taken() -> None:
    """An answer without them (made up): the strips as before the clouds and the light; with the clouds alone, their rows."""
    bare = copy.deepcopy(ANGOULEME)
    for h in bare["hourly"]:
        for key in SKY_KEYS:
            h.pop(key, None)
    home = render(bare)["home"]
    assert 'class="ov nuages"' not in home and 'class="ov lumiere"' not in home and "W/m²" not in home
    # The pill of the season flattens the curves by 13 and 25 px; the days have their line of gusts and, since 2026-12-12, the
    # line of their amounts of rain (`am`, 16 px). Since 2026-12-20 each strip has a header over its body (22 and 26 px): the body
    # of the hours is 189 px high (the rain in a veil 30 px high, its amount under it, the wind), that of the days 20 px less high
    # than when the name of the day was in it.
    am = 16
    assert heights(home) == [22 + 189 - 13, 26 + 241 - 20 + 16 - 25 + am]
    clouds = copy.deepcopy(ANGOULEME)
    for h in clouds["hourly"]:
        h.pop("shortwave_wm2", None)
    home = render(clouds)["home"]
    assert 'class="ov nuages"' in home and 'class="ov lumiere"' not in home
    hours, days = 22 + 189 - 13, 26 + 241 - 20 + 16 - 25 + am
    assert heights(home) == [hours + 16, days + 16]
    assert heights(render(ANGOULEME)["home"]) == [hours + 16 + 17 - 4, days + 16 + 17 - 2]
