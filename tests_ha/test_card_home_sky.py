"""The head and the sky of the home page in France (sketch A of 2026-12-01, "arc and gauges", chosen with its colours).

The clock and the date head the card (the time of the place), four gauges stand beside now (the wind, the pressure, the humidity,
the air; a wide card has them in a row with the clouds and the freezing level), and a band of the sky draws the course of the sun
over the day, sunrise and sunset, the length of the day and what it gained, the UV and the moon. The sun and the moon are checked
against astronomy-engine (the library the API itself uses for the aurora), whose values were read on 2026-12-01 and are written
here. The answer is the one recorded at Angoulême on 2026-11-22; the values changed for a case are made up and labelled as such.
The pages are drawn by Node outside a browser; that the home page fits the card from 300 to 720 px is checked on the demo by
`tools/card_demo_fit.py`.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

EVENING = 1_795_378_800  # 2026-11-22 20:20 UTC, 21:20 in Angoulême (UTC+1)
ANGOULEME = recorded("point_angouleme_2026-11-22.json")

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input;
  const c = makeContext(i.lang, i.dark, i.width, i.data, { type: 'custom:vigie-card', _pages: ['home', 'details', 'alerts'] });
  if (i.squeeze) c.squeeze = i.squeeze;  // what the card measured the home page over by (see _render)
  if (i.clock_less) c.clockLess = i.clock_less;  // the head measured cut (see _render)
  const day = sunDay(c), before = sunDay(c, 1);
  return JSON.stringify({ top: clockTop(c, header(c), ''), home: pageHome(c),
    day: day && { rise: day.rise, set: day.set, len: day.len }, before: before && { len: before.len },
    moons: (i.moon_at || []).map((ts) => moonPhase(ts)) });
})()`, context));
"""


def render(point: dict[str, Any] | None = None, *, lang: str = "fr", width: int = 412, now: int = EVENING, dark: bool = True,
           warnings: dict[str, Any] | None = None, squeeze: int = 0, clock_less: int = 0, moon_at: list[int] | None = None) -> dict[str, Any]:
    data = {"point": ANGOULEME if point is None else point, "forest_fire": None, "warnings": warnings, "earthquakes": None, "tides": None,
            "normals": None, "title": "Vigie Angoulême", "read_utc": EVENING - 300}
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps({"lang": lang, "dark": dark, "width": width, "now_ms": now * 1000, "data": data, "squeeze": squeeze,
                          "clock_less": clock_less, "moon_at": moon_at or []}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def utc(iso: str) -> int:
    return int(datetime.fromisoformat(iso).replace(tzinfo=UTC).timestamp())


def gauge(home: str, key: str) -> tuple[str, str]:
    """The colour of a gauge's value and what the gauge says."""
    found = re.search(rf'<div class="jauge" data-g="{key}"[^>]*>.*?<b style="color:(#[0-9A-Fa-f]{{6}})">(.*?)</div>', home)
    assert found, key
    return found.group(1), text(found.group(2))


def with_current(**values: Any) -> dict[str, Any]:
    point = copy.deepcopy(ANGOULEME)
    point["current"].update(values)
    return point


def test_the_head_of_the_home_page_has_the_clock_and_the_date_of_the_place() -> None:
    top = render()["top"]
    assert re.search(r'<span class="hh" data-tz="3600" data-day="2026-11-22" style="font-size:40px">21:20</span>', top)
    assert "Dimanche 22 novembre" in text(top) and "Angoulême · màj 21 h 15" in text(top)
    assert "Sunday November 22" in text(render(lang="en")["top"]) and "updated 21:15" in text(render(lang="en")["top"])
    first = render(now=utc("2026-12-01T12:00:00"))["top"]  # the 1st of the month, as French writes it
    assert "13:00" in first and "Mardi" in first and "1<sup>er</sup>&nbsp;décembre" in first
    assert 'font-size:46px' in render(width=1200)["top"] and 'class="entete mur horloge-tete"' in render(width=1200)["top"]


def test_a_warning_takes_the_side_of_the_head_and_the_place_goes_under_it() -> None:
    warnings = {"max_level": "orange", "vigilances": [{"level": "orange", "phenomenon": "wind", "onset": None, "expires": None}]}
    top = render(warnings=warnings)["top"]
    assert 'class="pastille petite"' in top and "Vent orange" in text(top) and "Angoulême" in text(top) and "màj" not in top
    assert 'class="pastille"' in render(warnings=warnings, width=1200)["top"]


def test_a_head_measured_cut_loses_the_time_of_the_answer_then_takes_a_shorter_date() -> None:
    assert "màj" not in render(clock_less=1)["top"] and "Dimanche 22 novembre" in text(render(clock_less=1)["top"])
    short = render(clock_less=2)["top"]
    assert "Dim 22 nov" in text(short) and "font-size:34px" in short


def test_a_long_pill_goes_on_two_lines_then_loses_its_sign_rather_than_hide_the_date() -> None:
    warnings = {"max_level": "orange", "vigilances": [{"level": "orange", "phenomenon": "coastal", "onset": None, "expires": None}]}
    one = render(warnings=warnings, clock_less=2)["top"]
    assert "Vagues-submersion orange" in text(one) and 'class="sur2"' not in one
    two = render(warnings=warnings, clock_less=3)["top"]
    assert '<span class="sur2">Vagues-submersion <span>orange</span></span>' in two
    assert 'class="cote serre"' in two and 'class="cote"' in one  # drawn tighter, so that the head is no higher than with one line
    assert "Dim 22 nov" in text(two) and "font-size:34px" in two
    sign = re.compile(r'<button class="pastille petite"[^>]*><svg')
    bare = render(warnings=warnings, clock_less=4)["top"]
    assert sign.search(two) and not sign.search(bare)
    assert "Vagues-submersion orange" in text(bare) and "Dim 22 nov" in text(bare) and "font-size:30px" in bare
    assert '<span class="sur2"><span>Orange</span> waves and flooding</span>' in render(warnings=warnings, clock_less=3, lang="en")["top"]
    # A phenomenon the card has no word for: the level alone.
    unknown = {"max_level": "orange", "vigilances": []}
    assert '<span class="sur2">Vigilance <span>orange</span></span>' in render(warnings=unknown, clock_less=3)["top"]


def test_sunrise_sunset_and_the_length_of_the_day_are_the_ephemeris_s() -> None:
    """astronomy-engine at Angoulême (45.6484 N, 0.1562 E): sunrise 07:08:09 UTC, sunset 16:22:26 UTC on 2026-11-22, 554.3 minutes
    of day, 556.4 the day before."""
    out = render()
    assert abs(out["day"]["rise"] - utc("2026-11-22T07:08:09")) <= 60 and abs(out["day"]["set"] - utc("2026-11-22T16:22:26")) <= 60
    assert abs(out["day"]["len"] / 60 - 554.3) <= 1 and abs(out["before"]["len"] / 60 - 556.4) <= 1
    band = text(out["home"].split('class="ciel"')[1].split('class="tuile')[0])
    assert "↑ 8 h 08" in band and "↓ 17 h 22" in band and "9 h 14 de jour · −2 min" in band
    assert "9h 14m of daylight" in text(render(lang="en")["home"])
    # At night, the moon on the curve under the horizon; by day, the sun over it.
    night, day = (render(now=t)["home"] for t in (EVENING, utc("2026-11-22T11:00:00")))
    assert re.search(r'<circle class="astre"[^>]*r="5"', night) and re.search(r'<circle class="astre"[^>]*r="6.5"', day)


def test_the_moon_is_the_ephemeris_s_to_one_percent() -> None:
    """The part of the moon lit by astronomy-engine, and whether it grows (its phase angle under 180°), away from the new moon."""
    reference = [  # time, % lit, growing
        ("2026-11-22T20:20:00", 95.38, True), ("2026-12-01T12:00:00", 47.48, False), ("2026-12-09T12:00:00", 0.34, None),
        ("2026-12-16T12:00:00", 42.73, True), ("2026-08-12T18:00:00", 0.01, None), ("2027-03-05T06:00:00", 9.23, False),
    ]
    moons = render(moon_at=[int(utc(t)) for t, _, _ in reference])["moons"]
    for (when, lit, growing), moon in zip(reference, moons, strict=True):
        assert abs(moon["lit"] * 100 - lit) <= 1.5, when
        assert growing is None or moon["waxing"] is growing, when
    lune = text(render()["home"].split('class="lune">')[1])
    assert lune.startswith(("lune 95 % croissante", "lune 96 % croissante"))
    assert "moon" in text(render(lang="en")["home"]) and "waxing" in text(render(lang="en")["home"])


# The wind: the one scale of 2026-12-20 since (tests_ha/test_card_wind_scale.py), grey under 20 km/h.
@pytest.mark.parametrize(
    ("key", "field", "value", "colour", "word"),
    [
        ("wind", "wind_kmh", 19, "#CBD5DF", None), ("wind", "wind_kmh", 20, "#A6C8C4", None), ("wind", "wind_kmh", 45, "#F4A64A", None),
        ("wind", "wind_kmh", 65, "#f16081", None), ("wind", "wind_kmh", 80, "#d667c3", None),
        ("pressure", "pressure_hpa", 985, "#FF6B5E", "en hausse"), ("pressure", "pressure_hpa", 1000, "#58B4FF", "en hausse"),
        ("pressure", "pressure_hpa", 1015, "#CBD5DF", "en hausse"), ("pressure", "pressure_hpa", 1030, "#FFD25C", "en hausse"),
        ("pressure", "pressure_hpa", 1040, "#FFA24D", "en hausse"),
        ("humidity", "humidity_pct", 25, "#FFA24D", "sec"), ("humidity", "humidity_pct", 45, "#6FE3B0", "confort"),
        ("humidity", "humidity_pct", 70, "#7FD1FF", "humide"), ("humidity", "humidity_pct", 85, "#58B4FF", "très humide"),
        ("air", "aqi_eu", 22, "#6FE3B0", "Assez bon"), ("air", "aqi_eu", 50, "#FFD25C", "Moyen"), ("air", "aqi_eu", 90, "#FF6B5E", "Mauvais"),
    ],
)
def test_the_gauges_take_the_colours_and_the_words_chosen_on_2026_12_01(key: str, field: str, value: float, colour: str, word: str | None) -> None:
    """Made-up values at the bounds: the wind on its scale; the pressure from 990, 1005, 1020 and 1035 hPa; the
    humidity from 30, 60 and 80 %; the air in the bands of the site."""
    found, says = gauge(render(with_current(**{field: value}))["home"], key)
    assert found == colour and (word is None or says.endswith(word) or says.startswith(word))


@pytest.mark.parametrize(("uv", "colour", "word"), [(0, "#6FE3B0", "faible"), (4, "#FFD25C", "modéré"), (7, "#FFA24D", "élevé"),
                                                   (9, "#FF6B5E", "très élevé"), (11, "#C39BFF", "extrême")])
def test_the_uv_of_the_band_is_in_the_colours_of_the_who(uv: float, colour: str, word: str) -> None:
    home = render(with_current(uv_index=uv))["home"]
    assert f'<rect x="{412 - 32 - 88 - 22}" y="1" width="20" height="16" rx="5" fill="{colour}"/>' in home
    assert f'UV <tspan font-weight="700" fill="{colour}">{word}</tspan> · max 1</text>' in home  # 1.2, the UV said whole


def test_the_pressure_says_its_trend_and_never_a_weather() -> None:
    """"Fair" stood beside "overcast" and rain at 1033 hPa (three reviews of 2026-12-27): the word is the trend's, over 3 hours."""
    point = with_current(pressure_hpa=1033)
    end = point["pressure_history"][-1]["time_utc"]
    for was, fr, en in ((1036, "en baisse", "falling"), (1033.4, "stable", "steady"), (1030, "en hausse", "rising")):
        point["pressure_history"] = [{"time_utc": end - 10800, "pressure_hpa": was}, {"time_utc": end, "pressure_hpa": 1033}]
        assert gauge(render(point)["home"], "pressure")[1].endswith(fr) and gauge(render(point, lang="en")["home"], "pressure")[1].endswith(en)
    point["pressure_history"] = []
    assert gauge(render(point)["home"], "pressure")[1] == "1033 hPa"


def test_the_band_on_one_line_names_the_moon_where_it_has_the_room() -> None:
    """"88 %" alone at the end of the line was read as a humidity or a chance of rain (2026-12-27)."""
    assert re.search(r'class="ml2" title="lune [^"]+">.*?lune \d+&nbsp;%</span>', render(squeeze=57, width=374)["home"])
    narrow = render(squeeze=57, width=268)["home"]
    assert 'class="ml2" title="lune ' in narrow and not re.search(r"lune \d+&nbsp;%</span>", narrow)


def test_the_light_theme_has_its_own_violet() -> None:
    assert 'fill="#7C3AED"' in render(with_current(uv_index=12), dark=False)["home"]


def test_a_wide_card_has_its_gauges_in_a_row_with_the_clouds_and_the_freezing_level() -> None:
    hours = copy.deepcopy(ANGOULEME)
    hours["hourly"][0]["freezing_level_m"] = 2080  # made up: Angoulême's answer has none
    wide = render(hours, width=1200)["home"]
    assert 'class="jauges rang"' in wide and gauge(wide, "clouds")[1] == "48 % nuages" and gauge(wide, "freezing")[1] == "2080 m isotherme 0"
    assert "clouds" in text(render(hours, width=1200, lang="en")["home"])
    narrow = render(hours)["home"]
    assert 'data-g="clouds"' not in narrow and 'data-g="freezing"' not in narrow


# The words of the band of the sky against the course of the sun and the moon's side, at Hossegor (43.66 N, 1.44 W). The widths of the
# letters are Roboto's (the files of the demo, the font of Home Assistant), measured by Chromium for a font of 1 px.
ROBOTO = {
    False: {**dict.fromkeys("0123456789", 0.562), **dict.fromkeys("\u2191\u2193", 0.472), "\u00a0": 0.248, " ": 0.248, ":": 0.242, "\u00b7": 0.261, "+": 0.567,
            "\u2212": 0.571, "U": 0.648, "V": 0.636, "a": 0.544, "b": 0.561, "d": 0.564, "e": 0.53, "\u00e8": 0.53, "\u00e9": 0.53, "f": 0.347, "g": 0.561, "h": 0.551, "i": 0.243,
            "j": 0.239, "l": 0.243, "m": 0.876, "n": 0.552, "o": 0.57, "r": 0.338, "s": 0.516, "t": 0.327, "u": 0.551, "v": 0.484, "w": 0.751, "x": 0.496, "y": 0.473},
    True: {**dict.fromkeys("0123456789", 0.574), **dict.fromkeys("\u2191\u2193", 0.472), "\u00a0": 0.249, " ": 0.249, ":": 0.282, "a": 0.536, "b": 0.563, "d": 0.563,
           "e": 0.541, "\u00e8": 0.541, "\u00e9": 0.541, "f": 0.358, "g": 0.571, "h": 0.56, "i": 0.265, "l": 0.265, "m": 0.866, "o": 0.565, "r": 0.365, "s": 0.514, "t": 0.338, "u": 0.56, "v": 0.505,
           "w": 0.743, "x": 0.509, "y": 0.502},
}
SEASONS = {"december": "2026-12-29", "february": "2027-02-19", "equinox": "2027-03-20", "april": "2027-04-15", "june": "2027-06-21", "august": "2027-08-10"}
UV_MAX = {"december": 1, "february": 2, "equinox": 4, "april": 5, "june": 9, "august": 7}


def sky(season: str, width: int, *, lang: str = "fr", dark: bool = True, lat: float = 43.66, lon: float = -1.44) -> dict[str, Any]:
    """The band of the sky at 15:00 on a card `width` px wide (its border takes 2): its width, its course, its texts (what they say, where, how high, how wide) and its ticks."""
    day = SEASONS[season]
    point = copy.deepcopy(ANGOULEME)
    point["coordinates"].update(lat=lat, lon=lon)
    point["utc_offset_s"] = 7200 if "2027-03-28" <= day < "2027-10-31" else 3600
    point["current"]["uv_index"], point["daily"][0]["uv_max"] = UV_MAX[season] - 1, UV_MAX[season]
    home = render(point, lang=lang, dark=dark, width=width - 2, now=utc(f"{day}T15:00:00") - point["utc_offset_s"])["home"]
    svg = home.split('<div class="ciel" style="height:60px">')[1].split("</svg>")[0]
    course = [tuple(map(float, p.split())) for p in re.split("[ML]", re.search(r'class="course" d="([^"]+)"', svg)[1]) if p]
    texts = {}
    for x, y, size, bold, anchor, inside in re.findall(
        r'<text x="([\d.-]+)" y="([\d.]+)" font-size="([\d.]+)"(?: font-weight="(\d+)")?[^>]*?(?: text-anchor="(\w+)")?>(.*?)</text>', svg):
        parts = [(True if tag else bool(bold), text(words)) for tag, words in re.findall(r"(<tspan[^>]*>)?([^<]+)(?:</tspan>)?", inside)]
        # `text` strips the ends: the spaces between two parts are counted on the whole.
        whole = text(inside)
        wide = float(size) * (sum(ROBOTO[b][ch] for b, words in parts for ch in words) + 0.248 * (len(whole) - sum(len(w) for _, w in parts)))
        left = float(x) - {"end": wide, "middle": wide / 2}.get(anchor, 0)
        texts[whole.replace("\u00a0", " ").replace("\u202f", " ")] = (left, left + wide, float(y))
    ticks = [float(a) for a, b in re.findall(r'<line x1="([\d.]+)" x2="([\d.]+)" y1="30"', svg) if a == b]
    return {"wide": float(re.match(r'<svg width="(\d+)"', svg)[1]), "course": course, "texts": texts, "ticks": ticks}


def ends(band: dict[str, Any], start: str) -> tuple[float, float, float]:
    return next(where for words, where in band["texts"].items() if words.startswith(start))


@pytest.mark.parametrize(("lang", "dark"), [("fr", True), ("en", True), ("en", False)])
@pytest.mark.parametrize("width", [300, 360, 412])
@pytest.mark.parametrize("season", list(SEASONS))
def test_no_word_of_the_band_of_the_sky_is_on_the_moon_nor_on_the_course_of_the_sun(season: str, width: int, lang: str, dark: bool) -> None:
    """On a phone, from the end of the winter to the autumn, the hour of the sunset ran over the moon and the curve went through the
    words at the top (seen at 300, 360 and 412 px on 2026-12-29)."""
    band, half = sky(season, width, lang=lang, dark=dark), 1.25 if dark else 2.25  # half the line of the curve, with its edge in the light theme
    for words, (left, right, y) in band["texts"].items():
        assert left > -5 and right < band["wide"] + 5, words  # the line of the moon is 6 px past the drawing, the edge of the band 8 before
        if y == 13 and not words.isdigit():
            assert not [p for p in band["course"] if left < p[0] < right and p[1] < 13 + half], words
    under = sorted(where[:2] for where in band["texts"].values() if where[2] == 51)
    assert all(a[1] < b[0] for a, b in zip(under, under[1:], strict=False)), band["texts"]


def test_the_sunset_goes_under_the_line_only_where_it_has_no_room_beside_its_point() -> None:
    def under(lang: str) -> dict[str, list[int]]:
        return {s: [w for w in (300, 360, 412, 600) if ends(sky(s, w, lang=lang), "\u2193")[2] == 51] for s in ("december", "equinox", "june")}

    assert under("fr") == {"december": [], "equinox": [300], "june": [300, 360, 412, 600]}
    assert under("en") == {"december": [], "equinox": [300], "june": [300, 360, 412]}
    june = sky("june", 360)
    assert abs(ends(june, "\u2193 21 h 50")[1] - june["wide"]) < 0.1  # at the edge
    assert ends(june, "\u2191 6 h 24")[2] == 28  # the sunrise has its room


def test_an_hour_of_the_ticks_gives_way_to_the_sunset_written_under_the_line_and_its_mark_stays() -> None:
    june = sky("june", 300)
    assert "12 h" in june["texts"] and "18 h" not in june["texts"] and len(june["ticks"]) == 3
    assert "18 h" in sky("december", 300)["texts"] and "18 h" in sky("june", 360)["texts"]


def test_the_words_at_the_top_take_the_longest_form_the_course_leaves_alone() -> None:
    def said(season: str, width: int, lang: str = "fr") -> list[str]:
        return [words for words, where in sky(season, width, lang=lang)["texts"].items() if where[2] == 13]

    assert said("december", 412) == ["0", "UV faible \u00b7 max 1", "8 h 58 de jour"]
    assert said("april", 600) == ["4", "UV mod\u00e9r\u00e9 \u00b7 max 5", "13 h 25 de jour \u00b7 +3 min"]
    assert said("april", 412) == ["4", "UV mod\u00e9r\u00e9", "13 h 25 de jour \u00b7 +3 min"]
    assert said("april", 360) == ["4", "UV", "13 h 25 de jour"]
    assert said("equinox", 300, "en") == ["3", "UV", "12h 08m"]  # the length of the day and the value of the UV always stay


def test_a_sunrise_too_early_for_its_hour_goes_under_the_line_too() -> None:
    """Oslo in June (the summer time of France is Norway's): the sun rises before 4."""
    oslo = sky("june", 300, lat=59.91, lon=10.75)
    assert ends(oslo, "\u2191 3 h 54")[0::2] == (0, 51) and ends(oslo, "\u2193 22 h 44")[2] == 51
    assert "12 h" in oslo["texts"] and "6 h" not in oslo["texts"] and "18 h" not in oslo["texts"] and len(oslo["ticks"]) == 3


def test_past_the_gusts_of_the_days_the_band_of_the_sky_goes_on_one_line() -> None:
    """Angoulême has a pill of the season (38 px on a phone): 40 px more and the curves are at their flattest, 16 more and the days
    leave out their gusts, past that the band of the sky goes on one line and the blocks come 2 px closer."""
    assert '<div class="ciel" style="height:60px">' in render(squeeze=56)["home"]
    line = render(squeeze=57)["home"]
    assert '<div class="ciel ligne">' in line and '<div class="pile" style="gap:6px">' in line
    assert "↑ 8 h 08 · ↓ 17 h 22" in text(line) and "UV 0" in text(line)
    assert '<svg width="54"' in line.split('class="ciel ligne">')[1]


def test_on_the_narrowest_card_the_line_of_the_sky_is_tighter() -> None:
    """A card of 300 px (268 inside): the line of the sky was 11 px too wide for its band in Roboto, and in CI its moon went past
    the edge (2026-12-01): a shorter course, closer blocks, the two times without their dot; the times give way before the moon."""
    line = render(width=300, squeeze=57)["home"]
    band = line.split('<div class="ciel ligne serre">')[1]
    assert band.startswith('<svg width="40"') and "↑ 8 h 08 ↓ 17 h 22" in text(band)
    assert '<div class="ciel ligne">' in render(width=352, squeeze=57)["home"]  # 320 inside: room enough


def test_without_sunrise_nor_sunset_the_band_still_draws_the_day() -> None:
    """Made up: the place moved to Svalbard (78° N), in its polar night: the curve under the horizon, the moon, no sunrise."""
    polar = copy.deepcopy(ANGOULEME)
    polar["coordinates"].update(lat=78.2, lon=15.6)
    out = render(polar)
    assert out["day"]["rise"] is None and out["day"]["set"] is None and out["day"]["len"] is None
    band = out["home"].split('class="ciel"')[1].split('class="tuile')[0]
    assert "↑" not in band and "de jour" not in band and 'class="lune"' in band
    nowhere = copy.deepcopy(ANGOULEME)
    nowhere["coordinates"] = None
    assert 'class="ciel' not in render(nowhere)["home"]


def test_the_clock_keeps_time_by_itself_and_heads_the_full_home_page_only() -> None:
    """Every 5 s with the other checks of `_idle`: its minute as it changes, the whole card at midnight."""
    source = CARD_FILE.read_text(encoding="utf-8")
    assert "  _idle() {\n    this._clockSync();\n" in source
    assert "const clockHead = this._page === 'home' && c.homeFull;" in source
    assert "if (d.toISOString().slice(0, 10) !== el.dataset.day) { this._render(); return; }" in source
