"""The days of the home page as one temperature curve through the hours (the Meridien screen's, chosen on 2026-12-10).

`temp_hourly` of the answer gives the temperature at the start of each hour over 14 days: the days it goes through whole draw it as
one curve (a veil under it, the nights in dark bands behind it), with a point and a label only at its peaks and dips, at their
hour, so that the strip says WHEN a day is coldest and warmest; the days after a hole of more than 3 unknown hours keep their two
curves of the high and the low. Without the series (an answer from before 2026-12-10, every other recorded answer here) the days
are drawn as before. The answer is the one recorded at Lorient on 2026-12-11 (336 hours, none unknown); the series of the other
cases is made up from it and labelled as such. Drawn by Node outside a browser (``card_render.cjs``).
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from collections.abc import Sequence
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import HARNESS, text
from .test_card_sky_style import home as drawn_home

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

LORIENT = recorded("point_lorient_2026-12-11.json")
NOW = LORIENT["server_utc"]  # 2026-12-11 07:15 UTC, 08:15 in Lorient (UTC+1)
OFFSET = LORIENT["utc_offset_s"]
START = LORIENT["temp_hourly"]["start_utc"]  # 07:00 UTC (08:00 in Lorient), the hour under way
MIDNIGHT = NOW - (NOW + OFFSET) % 86400  # the start of today in Lorient (UTC epoch seconds)


def render(point: dict[str, Any], *, lang: str = "fr", width: int = 412) -> str:
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": NOW * 1000, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def home_of(point: dict[str, Any], style: str) -> str:
    return drawn_home(point, {"forecast_style": style})


def days_block(home: str) -> str:
    return home.split('data-defil="d"')[1]


def strip_width(days: str) -> float:
    found = re.search(r'<div class="cols" style="width:([\d.]+)px', days)
    assert found
    return float(found.group(1))


def curve(days: str) -> str | None:
    found = re.search(r'<path d="([^"]+)" fill="none" stroke="url\(#v[0-9a-z]+c\)" stroke-width="3.5"', days)
    return found.group(1) if found else None


def points(days: str) -> list[tuple[float, float]]:
    """The circled points of the days: (x, y)."""
    return [(float(x), float(y)) for x, y in re.findall(r'<circle cx="([\d.-]+)" cy="([\d.-]+)" r="3.75"', days)]


def labels(days: str) -> list[tuple[float, float, int, str]]:
    """The temperatures written on the days: (left, top, font size, text)."""
    found = re.findall(r'<span class="lb" style="left:([\d.-]+)px;top:([\d.-]+)px;width:44px;font-size:(\d+)px;[^"]*">([-\d]+)°</span>', days)
    return [(float(left), float(top), int(size), t) for left, top, size, t in found]


def nights(days: str) -> list[tuple[float, float]]:
    return [(float(x), float(w)) for x, w in re.findall(r'<rect x="([\d.-]+)" y="[\d.]+" width="([\d.]+)" height="[\d.]+" fill="#0A1120" fill-opacity="0.3"/>', days)]


def with_series(values: Sequence[float | None], *, start: int = START) -> dict[str, Any]:
    """The Lorient answer with a temperature series made up for the test."""
    point = copy.deepcopy(LORIENT)
    point["temp_hourly"] = {"start_utc": start, "interval_minutes": 60, "temp_c": list(values)}
    return point


def test_the_days_the_series_goes_through_are_one_curve_with_their_peaks_and_dips_at_their_hour() -> None:
    """Today from 08:00: 11.2° at 10:00 (dip), 13.1° at 15:00 (peak), 10.2° at 21:00 (dip), each where its hour falls in the column."""
    days = days_block(render(LORIENT))
    path = curve(days)
    assert path is not None
    cw = strip_width(days) / 14
    first = re.match(r"M([\d.]+) ([\d.]+)", path)
    assert first
    assert abs(float(first.group(1)) - cw * 8 / 24) < 0.1  # the curve starts at the hour under way, not at midnight
    today = [lb for lb in labels(days) if lb[0] + 22 < cw]
    assert [lb[3] for lb in today] == ["11", "13", "10"]
    dots = [p for p in points(days) if p[0] < cw]
    for (x, _), hour in zip(dots, (10, 15, 21), strict=True):
        assert abs(x - cw * hour / 24) < 0.1
    # A peak written above its point in the size of the highs, a dip below in the size of the lows (16 and 14 px since 2026-12-12).
    for (left, top, size, _), (x, y), up in zip(today, dots, (False, True, False), strict=True):
        assert abs(left + 22 - x) < 0.1
        assert (top, size) == ((round((y - 27) * 10) / 10, 16) if up else (round((y + 7) * 10) / 10, 14))
    # The first point, the temperature of now (11.3° at 08:00), is never written.
    assert all(abs(x - cw * 8 / 24) > 1 for x, _ in points(days))


def test_the_title_no_longer_says_high_and_low_over_the_curve() -> None:
    home, english = text(render(LORIENT)), text(render(LORIENT, lang="en"))
    assert "14 jours" in home and "max et min" not in home
    assert "14 days" in english and "high and low" not in english


def test_nothing_is_written_for_a_move_under_one_and_a_half_degrees() -> None:
    """Made up: 10° then a wave of 1.4° all along (no label), then one of 1.5° exactly (a peak and a dip)."""
    hours = 336
    flat = [10.0 + (1.4 if (i // 6) % 2 else 0.0) for i in range(hours)]
    assert not labels(days_block(render(with_series(flat))))
    wave = [10.0 + (1.5 if (i // 6) % 2 else 0.0) for i in range(hours)]
    written = labels(days_block(render(with_series(wave))))
    assert {t for *_, t in written} == {"10", "12"}  # 11.5° is written 12° (rounded), 10° stays 10°


def test_a_hole_of_three_unknown_hours_is_crossed_and_one_of_four_ends_the_curve_at_the_last_whole_day() -> None:
    """Made up from the recorded series: three unknown hours on day 3 are crossed; four end the curve after day 2, and the days
    from there keep their high and low (two curves, their points and labels at the middle of their column)."""
    series = LORIENT["temp_hourly"]["temp_c"]
    base = (MIDNIGHT - START) // 3600  # the index of today's midnight in the series (negative: it starts at 08:00)
    hole3 = list(series)
    for i in range(base + 3 * 24 + 10, base + 3 * 24 + 13):
        hole3[i] = None
    days3 = days_block(render(with_series(hole3)))
    assert "max et min" not in text(render(with_series(hole3)))
    cw = strip_width(days3) / 14
    assert not [p for p in points(days3) if abs((p[0] / cw) % 1 - 0.5) < 0.01 and p[0] < 13 * cw]  # no max/min point anywhere
    hole4 = list(series)
    for i in range(base + 3 * 24 + 10, base + 3 * 24 + 14):
        hole4[i] = None
    days4 = days_block(render(with_series(hole4)))
    path = curve(days4)
    assert path is not None and max(float(x) for x in re.findall(r"[ CM]([\d.]+) [\d.-]+", path)) <= 3 * cw + 0.1
    middles = sorted({round(x / cw - 0.5) for x, _ in points(days4) if abs((x / cw) % 1 - 0.5) < 0.01})
    assert middles == list(range(3, 14))  # each day from the fourth on has its two points
    assert '<path d="M' in days4 and 'stroke-width="4" stroke-linecap="round"/>' in days4  # the curve of their highs


def test_a_series_that_starts_more_than_three_hours_late_draws_no_curve() -> None:
    late = with_series([12.0] * 300, start=START + 4 * 3600)
    days = days_block(render(late))
    assert curve(days) is None and "max et min" in text(render(late))


def test_without_the_series_the_days_are_as_before() -> None:
    """An answer from before 2026-12-10: the two curves, a point and a label for each high and each low."""
    point = copy.deepcopy(LORIENT)
    del point["temp_hourly"]
    days = days_block(render(point))
    assert curve(days) is None and not nights(days)
    assert len(points(days)) == 28 and len(labels(days)) == 28
    assert "14 jours · max et min" in text(render(point, width=600))


def test_the_nights_are_dark_bands_from_sunset_to_sunrise_at_the_place() -> None:
    """Lorient on 2026-12-11: sunrise about 08:52, sunset about 17:21 (local time); two bands a day, before and after."""
    days = days_block(render(LORIENT))
    cw = strip_width(days) / 14
    bands = nights(days)
    assert len(bands) == 28
    (x0, w0), (x1, w1) = bands[0], bands[1]
    assert x0 == 0 and 8.7 < w0 / cw * 24 < 9.0
    assert 17.2 < x1 / cw * 24 < 17.5 and abs(x1 + w1 - cw) < 0.2
    # A polar night (made up: the same answer at 78° N): every day is one band.
    north = copy.deepcopy(LORIENT)
    north["coordinates"]["lat"] = 78.2
    polar = nights(days_block(render(north)))
    assert len(polar) == 14 and all(abs(w - cw) < 0.2 for _, w in polar)


def test_the_labels_never_overlap_and_stay_in_the_strip() -> None:
    """Made up: a peak or a dip every two hours (each 3° away from the next): most labels must give way."""
    zigzag = [10.0 + (3.0 if i % 4 < 2 else 0.0) for i in range(336)]
    days = days_block(render(with_series(zigzag)))
    wa = strip_width(days)
    boxes = []
    for left, top, size, t in labels(days):
        w = size * (0.56 * len(t.lstrip('-')) + (0.55 if t.startswith('-') else 0) + 0.38) + 2  # the card's measure of a label
        x = left + 22 - w / 2
        assert -0.1 <= x and x + w <= wa + 0.1
        boxes.append((x, top, w, size + 3))
    for i, a in enumerate(boxes):
        for b in boxes[:i]:
            assert not (a[0] < b[0] + b[2] - 0.2 and b[0] < a[0] + a[2] - 0.2 and a[1] < b[1] + b[3] and b[1] < a[1] + a[3])
    assert 0 < len(boxes) < len([i for i in range(1, 335) if zigzag[i] != zigzag[i - 1]])


def told(point: dict[str, Any]) -> dict[str, Any]:
    """The answer with the low of each night and the high of each day, as the API gives them (ADR 0142): here on the 24 hours from 18:00
    and on 9:00 to 17:00, of the series of the answer."""
    point = copy.deepcopy(point)
    series = point["temp_hourly"]
    by_hour = {series["start_utc"] + 3600 * i: t for i, t in enumerate(series["temp_c"])}

    def extreme(first: int, last: int, choose: Any) -> dict[str, Any] | None:
        hours = [t for t in range(first, last + 1, 3600) if by_hour.get(t) is not None]
        if not hours:
            return None
        at = choose(hours, key=lambda t: by_hour[t])
        return {"temp_c": by_hour[at], "time_utc": at, "whole": first >= series["start_utc"]}

    for j, day in enumerate(point["daily"]):
        midnight = MIDNIGHT + 86400 * j
        day["night_low"] = extreme(midnight - 6 * 3600, midnight + 9 * 3600, min)
        day["day_high"] = extreme(midnight + 9 * 3600, midnight + 17 * 3600, max)
    return point


@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_a_night_cold_before_and_after_midnight_is_written_once(style: str) -> None:
    """Every other night at 2 \u00b0C at 23:00 and 0.4 \u00b0C at 3:00, the others at 4 \u00b0C, 9 \u00b0C at 14:00 (made up): the curve wrote "2\u00b0"
    then "0\u00b0" for the same night. With what the API tells, one low a night and one high a day."""
    cold, mild = {-1: 2.0, 2: 2.0, 3: 0.4, 4: 2.0, 14: 9.0}, {3: 4.0, 14: 9.0}
    values = []
    for i in range(336):
        night, hour = divmod((START + 3600 * i - MIDNIGHT) // 3600 + 1, 24)  # a night takes the 23:00 before it
        values.append((cold if night % 2 else mild).get(hour - 1, 6.0))
    before = with_series(values)
    texts = {name: [t for _, _, _, t in labels(days_block(home_of(point, style)))] for name, point in (("before", before), ("after", told(before)))}
    assert "2" in texts["before"]
    after = texts["after"]
    assert "2" not in after and len(after) >= 20
    assert all(a != b for a, b in zip(after, after[1:], strict=False)) and set(after) == {"0", "4", "9"}


def shown(point: dict[str, Any], style: str) -> list[str]:
    return [t for _, _, _, t in labels(days_block(home_of(point, style)))]


def by_local_hour(temps: dict[int, float]) -> list[float]:
    """12 °C at every hour but those told, by the local hour from the start of today."""
    return [temps.get((START + 3600 * i - MIDNIGHT) // 3600, 12.0) for i in range(336)]


@pytest.mark.parametrize("coldest", [21, 24])
def test_the_sky_style_writes_the_low_of_tomorrow_when_the_night_is_coldest_before_midnight(coldest: int) -> None:
    """It starts tomorrow at midnight: the low of 21:00 is not on it, that of midnight is its first point (made up)."""
    values = by_local_hour({coldest: 2.0, 24 + 5: 3.0, 24 + 14: 15.0})
    assert shown(told(with_series(values)), "sky")[:2] == ["3" if coldest == 21 else "2", "15"]


@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_an_unknown_hour_leaves_no_day_without_its_figures(style: str) -> None:
    point = told(with_series(by_local_hour({72 + 5: 3.0, 72 + 14: 19.0})))
    point["daily"][3]["night_low"] = point["daily"][3]["day_high"] = None
    texts = shown(point, style)
    assert texts.count("3") == texts.count("19") == 1


@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_a_low_and_a_high_at_the_same_hour_are_written_once(style: str) -> None:
    """A cold front: colder at each hour from the night to the evening, so that 9:00 is both (made up)."""
    point = told(with_series(by_local_hour({48 + h: 20.0 - h for h in range(24)})))
    assert point["daily"][2]["night_low"]["time_utc"] == point["daily"][2]["day_high"]["time_utc"]
    assert shown(point, style).count("11") == 1


def test_the_figures_of_a_day_on_its_own_are_those_of_the_curve() -> None:
    """A day off the curve is written from its low and high: those of its night and its daylight, once both are whole."""
    point = told(LORIENT)
    del point["temp_hourly"]
    for day in point["daily"]:
        day["tmin"], day["tmax"] = 33.0, 39.0
    texts = [t for _, _, _, t in labels(days_block(render(point)))]
    assert len(texts) >= 20 and texts.count("39") + texts.count("33") <= 2  # today alone, already begun
