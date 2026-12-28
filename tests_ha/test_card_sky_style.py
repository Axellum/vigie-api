"""The third style of the hours and the days of the home page, `forecast_style: sky` (asked on 2026-12-13): the drawn sky of the
Meridien screen in a case for each hour and each day (sketch C, with the owner's changes: the clouds packed at the top, the
temperatures on the sky, the arc of the sun and the rain under it, a wider case for the current hour with its details; then the
hours in a header as the days, the headers coloured by their sunshine, the sky down to just over the wind over larger arcs of the
sun, the days from tomorrow with one less in view; then the rain in a veil in shades of blue, the wind in a band tinted by its
force, the headers of the days without their hours of sunshine).

The home page is drawn by Node outside a browser (``card_render.cjs``) with the answer recorded at Lorient on 2026-12-11 at
08:15 (UTC+1), some values of it changed here and labelled as such. That the strips fit the card in a browser, at every width,
is checked by ``tools/card_demo_fit.py`` (the `fit` job of the workflow).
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

from .conftest import recorded
from .test_card_forecast_style import same_ids, strip
from .test_card_season import HARNESS, text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

LORIENT = recorded("point_lorient_2026-12-11.json")
NOW = LORIENT["server_utc"]  # 2026-12-11 07:15 UTC, 08:15 in Lorient
HOUR = LORIENT["sky_hourly"]["start_utc"]  # 07:00 UTC, the hour under way
SNOW, BOLT = "#FFFFFF", "#FFD93D"  # the colours of the signs under the cloud (the screen's)
DROP = 'stroke="#0B1426"'  # the dark rim of a drop of rain (`skyDrop`)
VEIL = r'mask="url\(#[^)]*u[ab]?\d+m\)"'  # a veil of rain (`rainCurtain`; in the hours, of the first case or of the others)


def home(point: dict[str, Any] = LORIENT, config: dict[str, Any] | None = None, *, lang: str = "fr", width: int = 412, squeeze: int = 0,
         dark: bool = True) -> str:
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    payload = {"lang": lang, "width": width, "now_ms": NOW * 1000, "data": data, "config": {"forecast_style": "sky", **(config or {})}, "dark": dark}
    if squeeze:
        payload["squeeze"] = squeeze
    result = subprocess.run(["node", str(HARNESS), str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def hour_labels(page: str) -> list[str]:
    """The labels of the headers of the hours: the time of now, then the hours (a day's name at its first hour)."""
    return [text(x) for x in re.findall(r'<span class="hr(?: jr)?" style="[^"]*">([^<]*)</span>', strip(page, "h"))]


def test_the_sky_style_draws_a_case_for_each_hour_and_each_day_without_tiles_or_strokes() -> None:
    """The same hours and days as the clouds, in cases of the drawn sky: no tile of the classic style, no clouds in strokes nor
    dotted light of the clouds style; the first case twice as wide as the others."""
    sky, clouds = home(), home(config={"forecast_style": "clouds"})
    assert len(hour_labels(sky)) == len(re.findall(r'<span class="ph[ "]', strip(clouds, "h"))) == 72  # the headers of the clouds
    today = LORIENT["daily"][0]["date"]
    assert today == "2026-12-11"  # the recorded answer starts with today
    assert strip(sky, "d").count('<div class="dh">') == len([d for d in LORIENT["daily"] if d["date"] > today])  # the hours have today
    for key in ("h", "d"):
        assert f'data-defil="{key}"><div class="cols sk-i"' in sky
    assert 'class="kc"' not in sky and 'class="ov nuages"' not in sky and 'class="ov lumiere"' not in sky
    grid = re.search(r"grid-template-columns:([\d.]+)px repeat\(71,([\d.]+)px\)", strip(sky, "h"))
    assert grid
    first, rest = map(float, grid.groups())
    assert abs(first - 2 * rest) <= 0.5
    # The hours in a header, over the sky; one day less in view than the clouds, for larger cases.
    hours = strip(sky, "h")
    assert re.search(r'<div class="gr" style="top:2px;[^"]*"><span class="hr"', hours)
    assert hours.index('class="hr') < hours.index('class="wf"')

    def day_width(page: str) -> float:
        wide = re.search(r'data-defil="d"><div class="cols[^"]*" style="width:([\d.]+)px', page)
        assert wide
        return float(wide.group(1)) / strip(page, "d").count('<div class="dh')

    assert day_width(sky) > 1.2 * day_width(clouds)
    # The clouds stay the default, and what is above the strips does not change with their style.
    assert same_ids(home(config={"forecast_style": None})) == same_ids(clouds)  # a card set up before the option
    assert sky[: sky.index('data-defil="h"')].count('class="now') == clouds[: clouds.index('data-defil="h"')].count('class="now')


def sky_gradients(page: str) -> list[tuple[str, str]]:
    """The gradients of the colour, the dawn and the light of each drawn sky and of its moon's arcs, in the order of the page: (id,
    stops). Found by their names, the id of their sky then "bg", "dy", "su", or "mb" and the number of the arc, a sky being an id
    with all three of the first: the ids are drawn at random (`uid`), so the end of an id alone can be another gradient's (one
    render in 36: "vs2j4cbg", the gradient "g" of an id drawn ending in "b", read as the colour of a sky, 2026-12-20)."""
    gradients = re.findall(r'<linearGradient id="(\w+)"[^>]*>(.*?)</linearGradient>', page)
    ids = {i for i, _ in gradients}
    skies = [i[:-2] for i in ids if i.endswith("bg") and {i[:-2] + "dy", i[:-2] + "su"} <= ids]
    return [(i, g) for i, g in gradients for s in skies if i in (s + "bg", s + "dy", s + "su") or re.fullmatch(rf"{s}mb\d+", i)]


def test_a_gradient_of_the_sky_leaves_out_the_stops_between_two_of_the_same_paint() -> None:
    """Between two stops of the same paint a gradient is that paint, so the stops in between are left out (`leanStops`): the sky
    is drawn the same, pixel for pixel in a browser, with about half its stops (1,557 of 3,345 on a rainy afternoon at 480 px,
    2026-12-13): its colour, its dawn and its light are one paint through a night, its moon's arc through a day."""
    page = home()
    lean = [stops for _, stops in sky_gradients(page)]
    assert len(lean) >= 6
    paints = [re.findall(r'<stop offset="[\d.]+%" ([^/]*)/>', g) for g in lean]
    assert all(len(p) >= 2 for p in paints) and sum(map(len, paints)) > 60
    for p in paints:
        assert not any(p[i - 1] == p[i] == p[i + 1] for i in range(1, len(p) - 1))
    # both ends of a run of one paint are kept, so the gradient changes where it did, not across the whole run
    assert any(p[i] == p[i + 1] for p in paints for i in range(len(p) - 1))


def test_the_first_case_gives_the_hour_under_way_at_the_finest_step_of_the_answer() -> None:
    """Now's temperature to a tenth, the strongest gust of the quarter hours of AROME-PI in the hour, the rain of the nowcast by 5
    minutes and its amount, the light of the hour, the time of now; the other hours as before. The cover of each layer is no
    longer written (the owner, 2026-12-13: "I do not understand the M 100 %, the B 100 %"): the cloud says it."""
    point = copy.deepcopy(LORIENT)
    rates = point["rain_nowcast"]["rate_5m_mm_h"]
    rates[2] = rates[3] = rates[4] = 3.6  # made up: 0.3 mm in each of 07:25, 07:30 and 07:35 UTC
    point["sky_hourly"]["shortwave_wm2"][0] = 40  # made up
    quarters = [q["wind_gust_kmh"] for q in point["short_term"]["steps"] if HOUR < q["time_utc"] <= HOUR + 3600]  # end times
    hours = strip(home(point), "h")
    first = text(hours.split('class="gr"')[0])  # the labels drawn on the strip, before its rows
    assert "11°" in first  # current.temp_c, in whole degrees like the other hours
    assert not re.search(r"\b[HMB] \d+ %", first) and "100 %" not in first and "18 %" not in first  # sky_hourly of 07:00 UTC
    assert "0,9 mm" in first and "40 W/m²" in first
    assert quarters and f"raf. {max(quarters)}" in text(hours)
    assert hour_labels(home(point))[0] == "8 h 15" and hour_labels(home(point))[1] == "9 h"
    english = home(point, lang="en")
    assert hour_labels(english)[0] == "08:15" and "gusts" in text(strip(english, "h")) and "18 %" not in text(strip(english, "h"))


DROP_X = re.compile(r'<path d="M([\d.]+) [\d.]+C[^"]*" fill="#[0-9A-Fa-f]{6}" stroke="#0B1426"')  # a drop: the x of its point


def first_case(page: str) -> tuple[float, list[float]]:
    """The width of the case of now and the x of the drops drawn in it."""
    hours = strip(page, "h")
    grid = re.search(r"grid-template-columns:([\d.]+)px repeat", hours)
    assert grid
    w1 = float(grid.group(1))
    return w1, [x for x in map(float, DROP_X.findall(hours)) if x < w1]


def test_the_case_of_now_rains_over_the_minutes_of_the_nowcast_that_rain() -> None:
    """The owner, 2026-12-13: the showers by 5 minutes did not show in the case of now. Its drops are the nowcast's: over the
    minutes of its wet steps only, whatever the hour's code says, none when its steps are dry; the radar's measure of now
    (`wet_now` from the `radar`, ADR 0082 of the API) makes the step of now wet."""
    point = copy.deepcopy(LORIENT)
    point["code_hourly"]["code"] = [61] * len(point["code_hourly"]["code"])  # made up: rain in every hour
    point["rain_hourly"]["mm_per_step"] = [0.5] * len(point["rain_hourly"]["mm_per_step"])
    _, dry = first_case(home(point))
    assert dry == []  # the nowcast of Lorient is dry: no drop in the case of now, the next hours rain
    assert len(DROP_X.findall(strip(home(point), "h"))) > 20
    rates = point["rain_nowcast"]["rate_5m_mm_h"]
    rates[6] = rates[7] = rates[8] = 3.6  # made up: 07:45 to 08:00 UTC, the last quarter of the hour under way (it starts at 07:15)
    w1, wet = first_case(home(point))
    assert wet and all(0.75 * w1 - 3 <= x <= w1 for x in wet), (w1, wet)
    rates[6] = rates[7] = rates[8] = 0.0
    measured = {**point["rain_nowcast"], "wet_now": True, "wet_now_source": "radar", "radar_utc": NOW - 120, "radar_mm_h": 2.0}
    w1, now = first_case(home({**point, "rain_nowcast": measured}))
    assert now and all(0.25 * w1 - 3 <= x <= 20 / 60 * w1 + 3 for x in now), (w1, now)  # 07:15 to 07:20, the step of now
    # The radar measures no rain now: the step of now is dry whatever the nowcast said; its next steps still rain.
    rates[0] = rates[6] = 3.6  # made up: 07:15 to 07:20 UTC (now) and 07:45 to 07:50
    dry_now = {**point["rain_nowcast"], "wet_now": False, "wet_now_source": "radar", "radar_utc": NOW - 120}
    w1, later = first_case(home({**point, "rain_nowcast": dry_now}))
    assert later and all(0.75 * w1 - 3 <= x <= 50 / 60 * w1 + 3 for x in later), (w1, later)
    # An image of the radar older than 20 minutes says nothing of now: the nowcast's step of now rains again.
    old = {**dry_now, "radar_utc": NOW - 1500}
    w1, again = first_case(home({**point, "rain_nowcast": old}))
    assert any(x <= 20 / 60 * w1 + 3 for x in again), (w1, again)


def test_the_snow_the_radar_sees_falls_in_flakes_in_the_case_of_now() -> None:
    """The nowcast has no kind: snow now, under an hour forecast overcast, was drawn in drops of rain. The hours after keep their own kind."""
    point = copy.deepcopy(LORIENT)
    point["short_term"] = None
    point["code_hourly"]["code"] = [3] * len(point["code_hourly"]["code"])
    for hour in point["hourly"]:
        hour["weather_code"] = 3
    point["rain_nowcast"] = {**point["rain_nowcast"], "wet_now": True, "wet_now_source": "radar", "radar_utc": NOW - 120, "radar_mm_h": 2.0}
    point["rain_hourly"]["mm_per_step"] = [0.5] * len(point["rain_hourly"]["mm_per_step"])
    flakes = lambda page: len(re.findall(r'<path d="M[^"]*V[^"]*M[^"]*L[^"]*M[^"]*L[^"]*" stroke="#[0-9A-Fa-f]{6}"', strip(page, "h")))  # noqa: E731
    point["current"]["weather_code"] = 61
    page = home(point)
    assert first_case(page)[1] and not flakes(page)
    later = len(DROP_X.findall(strip(page, "h"))) - len(first_case(page)[1])
    point["current"]["weather_code"] = 73
    page = home(point)
    assert not first_case(page)[1] and flakes(page)
    assert len(DROP_X.findall(strip(page, "h"))) == later > 0  # the rain of the next hours, of no kind, stays rain


AMOUNT = re.compile(r'<span class="lb2 sk-t" style="left:([\d.]+)px;width:60px;text-align:center;[^"]*">([\d,]+)&nbsp;mm</span>')
SLICE = re.compile(r'<rect x="([\d.]+)" y="[\d.]+" width="([\d.]+)" height="3" rx="1" fill="#[0-9A-Fa-f]{6}" fill-opacity="0.95"/>')


def test_every_hour_rains_slice_by_slice_with_its_amount_under_it() -> None:
    """The owner, 2026-12-13: the showers of AROME-PI by quarter hour did not show in the hours ("beyond, we have them by 15
    minutes"), then sketch B. Each case draws its drops over the quarter hours that rain only (a step of AROME-PI ends at its
    `time_utc`), whatever the code of its hour; writes under it the amount of its slices; and a bar at the foot of the sky
    marks the wet slices. Beyond AROME-PI's hours, the hour of `rain_hourly`."""
    point = copy.deepcopy(LORIENT)
    point["code_hourly"]["code"][3] = 61  # made up: rain in the code of 10:00 UTC, where AROME-PI is dry
    for step in point["short_term"]["steps"]:
        if step["time_utc"] in (HOUR + 9000, HOUR + 9900):  # made up: 0.4 then 0.2 mm from 09:15 to 09:45 UTC
            step.update(precipitation="rain", rain_mm=0.4 if step["time_utc"] == HOUR + 9000 else 0.2)
    point["rain_hourly"]["mm_per_step"][12] = 1.5  # made up: 1.5 mm at 19:00 UTC, beyond AROME-PI
    hours = strip(home(point), "h")
    grid = re.search(r"grid-template-columns:([\d.]+)px repeat\(\d+,([\d.]+)px\)", hours)
    assert grid
    w1, cw = map(float, grid.groups())
    left = lambda i: w1 + cw * (i - 1)  # noqa: E731 - the left of the case of the hour i (0 the case of now)
    drops = [float(x) for x in DROP_X.findall(hours)]
    assert drops and all(left(2) + cw / 4 - 4 <= x <= left(2) + 3 * cw / 4 + 4 for x in drops if x < left(12)), (left(2), drops)
    assert not [x for x in drops if left(3) <= x < left(4)]  # the code of 10:00 says rain, AROME-PI says dry
    assert [x for x in drops if left(12) <= x < left(13)]  # 19:00, from rain_hourly
    amounts = {round((float(x) + 30 - w1) // cw) + 1: v for x, v in AMOUNT.findall(hours)}
    assert {k: v for k, v in amounts.items() if k <= 12} == {2: "0,6", 12: "1,5"}, amounts  # Lorient's own rain, the next day
    slices = [(float(x), float(w)) for x, w in SLICE.findall(hours)]
    assert any(abs(x - (left(2) + cw / 4)) < 2 and w < cw / 4 for x, w in slices), slices  # the quarter of 09:15
    assert any(left(12) <= x and w > cw - 8 for x, w in slices)  # the hour of 19:00



CURTAIN = re.compile(r'<linearGradient id="[^"]+ub\d+" gradientUnits="userSpaceOnUse" x1="([\d.]+)" x2="([\d.]+)"')


def test_one_rule_says_where_it_rains() -> None:
    """The owner, 2026-12-13: "why don't we have the same thing on the detection of the rain?". The bar of the slices marked a
    quarter hour of 0.01 mm that AROME-PI calls dry, and the veil missed a quarter of light rain that the drops and the rain
    tile counted. One rule now, the tile's: a quarter of AROME-PI rains when it says a kind of precipitation or 0.05 mm at
    least; the bar, the drops and the veil all show it, and none shows a dry quarter. Its amount is written from 0.05 mm, as
    the tile writes it."""
    point = copy.deepcopy(LORIENT)
    for step in point["short_term"]["steps"]:
        if step["time_utc"] == HOUR + 8100:  # made up: 0.01 mm from 09:00 to 09:15 UTC, that AROME-PI calls dry
            step.update(precipitation="none", rain_mm=0.01)
        if step["time_utc"] == HOUR + 9900:  # made up: light rain, 0.02 mm, from 09:30 to 09:45 UTC
            step.update(precipitation="rain", rain_mm=0.02)
    hours = strip(home(point), "h")
    grid = re.search(r"grid-template-columns:([\d.]+)px repeat\(\d+,([\d.]+)px\)", hours)
    assert grid
    w1, cw = map(float, grid.groups())
    q = lambda k: (w1 + cw + cw * k / 4, w1 + cw + cw * (k + 1) / 4)  # noqa: E731 - the quarter k of the case of 09:00
    slices = [(float(x), float(w)) for x, w in SLICE.findall(hours)]
    assert any(abs(x - q(2)[0]) < 2 and abs(x + w - q(2)[1]) < 2 for x, w in slices), (q(2), slices)
    assert not [x for x, _ in slices if q(0)[0] - 2 <= x < q(1)[0]], slices
    drops = [float(x) for x in DROP_X.findall(hours)]
    assert any(q(2)[0] - 4 <= x <= q(2)[1] + 4 for x in drops), (q(2), drops)
    assert not [x for x in drops if q(0)[0] <= x < q(1)[0] - 4], drops
    veils = [(float(a), float(b)) for a, b in CURTAIN.findall(hours)]
    assert any(a <= q(2)[0] + 1 and b >= q(2)[1] - 1 for a, b in veils), (q(2), veils)
    assert not any(a < q(1)[0] - 1 and b > q(0)[0] + 1 for a, b in veils), veils
    assert not [x for x, _ in AMOUNT.findall(hours) if w1 + cw <= float(x) + 30 < w1 + 2 * cw]  # 0.02 mm: no amount

def test_the_hours_write_no_time_of_the_sun() -> None:
    """The sunrise and the sunset are a point at the foot of the arc, without their time (the owner, 2026-12-13: "do not write
    the times of the sun and the moon, it will look less crowded")."""
    hours = text(strip(home(), "h"))
    assert "↑" not in hours and "↓" not in hours
    assert len(re.findall(r'<circle cx="[\d.]+" cy="[\d.]+" r="3" fill="#FFC94A"', strip(home(), "h"))) >= 5


def test_the_curve_of_the_days_writes_the_high_and_the_low_of_each_day_in_its_column() -> None:
    """The same two figures every day (the owner, 2026-12-13: "three temperatures one day, none the next: harmonise"): the high of
    each day of the curve over it and its low under it, at their hour, each inside the column of its day."""
    from .test_card_day_curve import labels

    for width in (412, 720):
        days = strip(home(width=width), "d")
        cw = float(re.search(r'<div class="cols sk-i" style="width:([\d.]+)px', days).group(1)) / days.count('<div class="dh">')
        by_day: dict[int, list[int]] = {}
        for left, _, size, _ in labels(days):
            centre = left + 22
            day = int(centre // cw)
            assert cw * day + 2 <= centre - 4 and centre + 4 <= cw * (day + 1) - 2, (width, left, cw)
            by_day.setdefault(day, []).append(size)
        assert len(by_day) >= 10, (width, by_day)  # the 13 days of Lorient's answer, the curve over most of them
        assert all(sorted(sizes) == [14, 16] for sizes in by_day.values()), (width, by_day)


def test_what_falls_is_drawn_under_the_cloud_by_its_weather_code_and_its_rain() -> None:
    """Drops for rain, flakes for snow, a bolt for a storm, from the code of each hour beyond the quarter hours of AROME-PI (none
    here); a rain without a code is rain."""
    point = copy.deepcopy(LORIENT)
    del point["short_term"]
    del point["storms"]  # outside France: the code of the hour gives the storm (AROME decides over its hours, 2026-12-20)
    point["rain_hourly"]["mm_per_step"] = [0.0] * len(point["rain_hourly"]["mm_per_step"])  # made up: dry
    point["code_hourly"]["code"] = codes = [3] * len(point["code_hourly"]["code"])  # made up: covered
    dry = strip(home(point), "h")
    assert DROP not in dry and f'fill="{BOLT}"' not in dry
    codes[2], codes[4], codes[6] = 63, 73, 95  # made up: 09:00, 11:00 and 13:00 UTC
    page = strip(home(point), "h")
    assert DROP in page  # the rain of 63 and the storm of 95
    assert f'stroke="{SNOW}"' in page  # the flakes of 73
    assert f'fill="{BOLT}"' in page
    point["code_hourly"]["code"] = [3] * len(codes)  # made up: covered again, no rain in the code
    point["rain_hourly"]["mm_per_step"][3] = 2.0  # made up: 2 mm at 10:00 UTC
    assert DROP in strip(home(point), "h")


def test_the_arc_of_the_sun_fills_with_the_light_only_where_the_answer_gives_it() -> None:
    """Each day's arc is drawn from its sunrise to its sunset; the gold area inside it only with the light of `sky_hourly`,
    never guessed from the clouds."""
    with_light = strip(home(), "d")
    assert len(re.findall(r'fill="url\(#[^)]*li\)"', with_light)) >= 10
    assert len(re.findall(r'stroke="url\(#[^)]*su\)"', with_light)) >= 14
    point = copy.deepcopy(LORIENT)
    point["sky_hourly"]["shortwave_wm2"] = [None] * len(point["sky_hourly"]["shortwave_wm2"])  # made up: no light given
    without = strip(home(point), "d")
    assert not re.findall(r'fill="url\(#[^)]*li\)"', without)
    assert len(re.findall(r'stroke="url\(#[^)]*su\)"', without)) >= 14


# The figure of a graduation of the arc of the sun in the hours (`skyMarks`): its x, y (its foot), size and degrees.
GRADUATION = re.compile(r'<text x="(-?[\d.]+)" y="(-?[\d.]+)" font-size="([\d.]+)" fill="#fff" stroke="#13203A" stroke-width="3" stroke-linejoin="round" paint-order="stroke">(30|60)\u00b0</text>')
LIGHT = re.compile(r'<span class="lb2 sk-t" style="left:7px;top:([\d.]+)px;color:[^"]+">\d+&nbsp;W/m\u00b2</span>')


def graduations(page: str) -> tuple[float, dict[str, tuple[float, float, float]]]:
    """The width of the case of now and the figures of its graduations: degrees -> (x, foot, size)."""
    w1, _ = first_case(page)
    return w1, {deg: (float(x), float(y), float(size)) for x, y, size, deg in GRADUATION.findall(strip(page, "h"))}


@pytest.mark.parametrize("dark", [True, False])
def test_the_figures_of_the_graduations_of_30_and_60_are_written_in_the_case_of_now(dark: bool) -> None:
    """The lines of 30 and 60 degrees cross the sky of the hours; the case of now writes their figures. They were written at the
    start of the lines, an hour and 40 px left of the case: on the owner's card, 142 px left of its edge, never seen (2026-12-20).
    Lorient at 08:15, before the light of the day: both 4 px inside the left edge of the case (it starts 2 px in), just over
    their lines, under the top of the strip."""
    w1, figures = graduations(home(dark=dark))
    assert sorted(figures) == ["30", "60"], figures
    for deg, (x, foot, size) in figures.items():
        assert x == 6 and x + 3 * 0.6 * size <= w1 - 4, (deg, x, w1)
        assert foot > size, (deg, foot)


def test_a_figure_of_a_graduation_gives_way_to_the_light_of_the_hour() -> None:
    """Made up: 40 W/m2 in the hour of now, the page a little too tall (the arc lower): the line of 30 degrees passes just over
    the light written at the foot of the case. Its figure goes inside the right edge of the case, clear of it (5 px under its foot at
    least); the one of 60, far above, stays on the left. Without that light, both on the left."""
    point = copy.deepcopy(LORIENT)
    point["sky_hourly"]["shortwave_wm2"][:3] = [40.0] * 3
    page = home(point, squeeze=20)
    w1, figures = graduations(page)
    light = float(LIGHT.search(strip(page, "h")).group(1))
    x, foot, size = figures["30"]
    assert w1 / 2 < x and x + 3 * 0.6 * size <= w1 - 4, (x, w1)
    assert figures["60"][0] == 6
    for deg, (x, foot, _) in figures.items():
        assert x > 7 + 52 or foot + 5 <= light + 1, (deg, x, foot, light)  # beside it or over it, never on it
    point["sky_hourly"]["shortwave_wm2"][:3] = [0.0] * 3
    _, figures = graduations(home(point, squeeze=20))
    assert {deg: x for deg, (x, _, _) in figures.items()} == {"30": 6, "60": 6}


def test_the_headers_take_the_colour_of_their_sunshine() -> None:
    """A day's header is plain glass without sun, gold in full sun (its hours of sunshine over its daylight); an hour's header the
    same with the light of the hour over a clear sky's, plain at night and where the light is not given. The gold is dark enough
    for the white of the labels (4.85:1; #a27a12 until the owner's choice C of 2026-12-20, 3.7:1)."""
    glass, gold = "#22304a", "#8a680f"

    def heads(page: str, key: str, height: int) -> list[str]:
        return [x.lower() for x in re.findall(rf'y="0" width="[\d.]+" height="{height}" rx="\d" fill="(#[0-9A-Fa-f]{{6}})"', strip(page, key))]

    point = copy.deepcopy(LORIENT)
    point["daily"][1]["sunshine_h"] = 0  # made up: tomorrow without sun
    point["daily"][2]["sunshine_h"] = 12  # made up: more than its daylight, a day of full sun
    days = heads(home(point), "d", 22)
    assert len(days) == len(LORIENT["daily"]) - 1
    assert 'class="ds"' not in strip(home(point), "d")  # the colour says the hours of sunshine
    assert days[0] == glass and days[1] == gold
    point["sky_hourly"]["shortwave_wm2"] = [None] * len(point["sky_hourly"]["shortwave_wm2"])  # made up: no light given
    assert set(heads(home(point), "h", 19)) == {glass}
    point["sky_hourly"]["shortwave_wm2"] = [1000.0] * len(point["sky_hourly"]["shortwave_wm2"])  # made up: a clear sky all day
    hours = heads(home(point), "h", 19)
    assert len(hours) == 72 and gold in hours and glass in hours  # the hours of full sun, and the nights


def test_the_sky_goes_down_over_the_arc_of_the_sun_to_just_over_the_wind() -> None:
    """The sky ends 3 px under the line of the sun, over the wind; the arc of the sun is taller than in the first sketch (26 and
    24 px then)."""
    page = home(width=1024)  # no pill of the season: the hours keep the whole 62 px of their band (52 px with the pill, at 412 px)
    for key, arc in (("h", 62), ("d", 36)):  # the hours' band was 34 px until 2026-12-14 (the real height of the sun needs room)
        part = strip(page, key)
        top, height = map(float, re.search(r'<rect x="[^"]*" y="([\d.]+)" width="[^"]*" height="([\d.]+)" fill="url\(#[^)]*bg\)"/>', part).groups())
        base = float(re.search(r'<rect x="[^"]*" y="([\d.]+)" width="[^"]*" height="1" fill="#fff" fill-opacity="\.14"/>', part).group(1))
        under = min(float(x) for x in re.findall(r'<div class="gr" style="top:(\d+)px', part) if float(x) > base)
        assert top + height == base + 3 and base < under <= base + 6
        a, b = map(float, re.search(r'id="[^"]*li" gradientUnits="userSpaceOnUse" x1="0" x2="0" y1="([\d.]+)" y2="([\d.]+)"', part).groups())
        assert b - a == arc


def test_a_card_measured_too_tall_flattens_the_curves_and_keeps_every_figure() -> None:
    """Home Assistant's fonts can make the page taller than the card: the curves of the temperatures flatten (the sky gets
    shorter), the figures stay."""

    def heights(page: str) -> list[int]:
        return [int(x) for x in re.findall(r'class="cols sk-i" style="width:[^;"]*;height:(\d+)px', page)]

    roomy, tight = home(width=1024), home(width=1024, squeeze=500)  # a wall screen: no pill of the season to make room for
    assert heights(roomy)[0] > heights(tight)[0] and heights(roomy)[1] > heights(tight)[1]
    assert hour_labels(tight)[0] == "8 h 15" and "11°" in text(strip(tight, "h"))
    assert text(strip(roomy, "d")).count("km/h") == text(strip(tight, "d")).count("km/h")


def test_room_left_on_the_page_does_not_stretch_the_sky() -> None:
    """The owner, 2026-12-13: "the cells a bit tall for what they hold": what the page leaves under the strips (a card of several
    pages keeps the height of its longest one) stays under them; the sky keeps its own height, as the clouds do."""
    heights = lambda page: [int(x) for x in re.findall(r'class="cols sk-i" style="width:[^;"]*;height:(\d+)px', page)]  # noqa: E731
    assert heights(home(width=1024, squeeze=-96)) == heights(home(width=1024)) and len(heights(home(width=1024))) == 2


def test_the_rain_is_a_veil_in_shades_of_blue_under_the_strokes_of_the_arc() -> None:
    """No more columns in the colours of the radar: a veil smoothed through the rain of each step, blue up to 16 mm/h, orange from
    16, red from 32; drawn over the light of the arc and under its strokes, which stay legible; nothing when it stays dry."""
    blues = ["#cfe6ff", "#a0ccff", "#70b0ff", "#4a94ff", "#2f78f2", "#3a5bdd"]
    radar = ["#22c55e", "#facc15", "#f97316", "#dc2626", "#a21caf"]
    point = copy.deepcopy(LORIENT)
    rain = point["rain_hourly"]["mm_per_step"]
    rain[27], rain[33] = 20.0, 40.0  # made up: 20 and 40 mm in the hours of 11 and 17 h on the 12th (UTC+1)
    page = home(point)
    for key in ("h", "d"):
        part = strip(page, key).lower()
        assert not [x for x in radar if x in part]
        assert re.search(VEIL, part)
    days = strip(page, "d")
    masked = re.findall(r'<mask id="([^"]+u\d+)m"', days)  # a veil's mask is named after its gradient of colours
    veils = {c for g in masked for c in re.findall(r'stop-color="(#[0-9A-Fa-f]{6})"', re.search(rf'<linearGradient id="{g}"[^>]*>(.*?)</linearGradient>', days).group(1))}
    assert veils and {x.lower() for x in veils} <= {*blues, "#ff8c42", "#ef4452"}
    assert {"#FF8C42", "#EF4452"} <= veils
    light = [m.start() for m in re.finditer(r'fill="url\(#[^)]*li\)"', days)]
    veil = [m.start() for m in re.finditer(VEIL, days)]
    arc = [m.start() for m in re.finditer(r'stroke="url\(#[^)]*su\)"', days)]
    assert light and veil and arc and max(light) < min(veil) and max(veil) < min(arc)
    dry = copy.deepcopy(LORIENT)
    dry["rain_hourly"]["mm_per_step"] = [0.0] * len(rain)
    for x in dry["hourly"]:
        x["precipitation_mm"] = 0.0
    assert not re.search(VEIL, strip(home(dry), "d"))


def test_the_wind_is_a_band_tinted_by_its_force_with_its_gust() -> None:
    """Under the sky a band for each hour and each day, slate in a light wind, then the six steps of the wind (a gust counts for
    60 % of its speed); on it where the wind comes from, its speed and its gust when 5 km/h or more above it, in a small chip after
    the speed, without a dash since 2026-12-20 (the owner: "take the dash away")."""
    point = copy.deepcopy(LORIENT)
    point["hourly"][3].update(wind_kmh=65.0, wind_gust_kmh=90.0)  # made up
    point["hourly"][4].update(wind_kmh=10.0, wind_gust_kmh=12.0)  # made up
    point["hourly"][5].update(wind_kmh=12.0, wind_gust_kmh=110.0)  # made up: a gust far over its wind
    page = home(point)
    hours, days = strip(page, "h"), strip(page, "d")
    raw = re.findall(r'<div class="wf">(.*?)</div>', hours)
    speeds = [text(re.sub(r'<small class="wg[^"]*">.*?</small>', '', x)).replace(" ", "") for x in raw]
    gusts = [m.group(1) if (m := re.search(r'<small class="wg gch">(\d+)</small>', x)) else None for x in raw]
    assert len(raw) == 72 and len(re.findall(r'<div class="wf">', days)) == len([d for d in LORIENT["daily"] if d["date"] > "2026-12-11"])
    assert (speeds[3], gusts[3]) == ("65", "90") and (speeds[4], gusts[4]) == ("10", None) and (speeds[5], gusts[5]) == ("12", "110")
    assert "\u2013" not in text(hours) and "\u2013" not in text(days)
    bands = re.findall(r'height="22" rx="6" fill="(#[0-9A-Fa-f]{6})"', hours)
    assert len(bands) == 72
    assert bands[3] == "#a83e55" and bands[4] == "#2E3A4E" and bands[5] == "#a83e55"  # 110 km/h of gust: as a wind of 66
    assert 'class="vt"' not in hours and 'class="vt2"' not in days  # the rows of the wind before


def day_winds(page: str) -> list[str]:
    """The wind line of each day under the sky (from tomorrow), its arrow drawn as ``[SVG]``."""
    return [re.sub(r"<svg.*?</svg>", "[SVG]", x) for x in re.findall(r'<div class="wf">(.*?)</div>', strip(page, "d"))]


def test_a_day_past_the_72_hours_gets_its_arrow_and_its_gust_from_the_day_of_the_answer() -> None:
    """The hours of the answer cover the first days: they give those their arrow and their gust. From the fourth day on, the answer's
    own `wind_deg` and `gust_max` of the day do (the API works them out from its 14 days of hours); the gust only where it is above
    the wind of the day, as with the hours."""
    base = day_winds(home())
    assert base[0].startswith("[SVG]") and base[1].startswith("[SVG]")  # tomorrow and the day after: covered by the hours
    assert not any("[SVG]" in x or "wg" in x for x in base[2:])  # the others had no direction nor gust
    point = copy.deepcopy(LORIENT)
    days = {d["date"]: d for d in point["daily"]}
    assert days["2026-12-14"]["wind_max"] == 14.1 and days["2026-12-15"]["wind_max"] == 23.1 and days["2026-12-12"]["wind_max"] == 15.6
    days["2026-12-14"].update(wind_deg=0, gust_max=70.0)  # north (0 is a direction), a gust well above the wind
    days["2026-12-15"].update(wind_deg=225, gust_max=20.0)  # a gust below the wind of the day: not shown
    days["2026-12-16"].update(wind_deg=None, gust_max=None)  # unknown: nothing, never a zero
    days["2026-12-12"].update(wind_deg=180, gust_max=99.0)  # covered by the hours: the hours speak, not this
    page = day_winds(home(point))
    assert page[2].startswith("[SVG]14") and page[2].endswith('<small class="wg gch">70</small>')
    assert page[3].startswith("[SVG]23") and "wg" not in page[3]
    assert page[4] == base[4]
    assert page[0] == base[0]  # unchanged: the same arrow and the same gust
    arrows = re.findall(r'<div class="wf">(<svg.*?</svg>)', strip(home(point), "d"))
    assert arrows[2] != arrows[3] and arrows[0] == re.findall(r'<div class="wf">(<svg.*?</svg>)', strip(home(), "d"))[0]


def test_the_veil_of_the_rain_is_blue_by_day_and_dark_at_night() -> None:
    """Under the low cloud the rain draws a veil: blue by day (the screen's), the shade of the sky at night, so that a rainy night
    is darker than a dry one, not lighter (2026-12-13)."""

    def veils(hour: int) -> tuple[int, int]:
        point = copy.deepcopy(LORIENT)
        point["rain_hourly"]["mm_per_step"] = [0.0] * len(point["rain_hourly"]["mm_per_step"])
        for x in point["hourly"]:
            x["precipitation_mm"] = 0.0
        point["rain_hourly"]["mm_per_step"][hour] = 4.0  # made up: 4 mm in that hour
        days = strip(home(point), "d")
        return len(re.findall(r'fill="url\(#[^)]*rv\)"', days)), len(re.findall(r'fill="url\(#[^)]*rn\)"', days))

    assert veils(18) == (0, 1)  # 02:00 on the 12th in Lorient (UTC+1): night
    assert veils(28) == (1, 0)  # noon on the 12th: day
