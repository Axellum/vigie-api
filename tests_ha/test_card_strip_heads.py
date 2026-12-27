"""The headers and the tiles of the strips of the classic and clouds styles, and what the review of their layout found untested
(2026-12-20): the tint of the headers, the top of the tiles of the days under them, the direction of a colour made to read
(`readableOn`), the figures of the graduations of the drawn sky (`skyMarks`), the amount and the chance of an hour, its gust and
its UV."""

from __future__ import annotations

import colorsys
import copy
import json
import re
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_forecast_style import strip
from .test_card_sky_style import LORIENT, home
from .test_card_strip_colours import GOLD, colours, sunny
from .test_card_temperature_colours import CARDS, COLUMN, contrast, luminance, over, paint_of, rgb

HEAD = re.compile(r'<span class="ph(?: phd)?" style="color:[^;"]+;background:(#[0-9a-fA-F]{6})">')
PLAIN = {"dark": "#22304A", "light": "#E2E8EF"}  # a header without sun: the glass of the drawn sky, a light grey
SUNSHINE = (8.2, 0.0, 7.6, 1.5, 3.2)  # the first days of `sunny`, made up


def saturation(hex_colour: str) -> float:
    return colorsys.rgb_to_hls(*rgb(hex_colour))[2]


def yellow(hex_colour: str) -> float:
    """How much more red and green than blue: grows from the plain tint to the gold."""
    r, g, b = rgb(hex_colour)
    return r + g - 2 * b


def hue(hex_colour: str) -> float:
    return colorsys.rgb_to_hls(*rgb(hex_colour))[0] * 360


def card_call(name: str, *args: Any) -> Any:
    """A function of the card, called by Node in the card's own file, its answer as JSON."""
    script = (
        "const vm=require('vm'),fs=require('fs');const c={console,HTMLElement:class{},customElements:{get:()=>undefined,define:()=>{}}};"
        "c.window=c;vm.createContext(c);vm.runInContext(fs.readFileSync(process.argv[1],'utf8'),c);"
        "console.log(JSON.stringify(vm.runInContext(process.argv[2],c)(...JSON.parse(process.argv[3]))));"
    )
    out = subprocess.run(["node", "-e", script, str(CARD_FILE), name, json.dumps(args)], capture_output=True, text=True, encoding="utf-8",
                         check=True)
    return json.loads(out.stdout)


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
@pytest.mark.parametrize("style", ["classic", "clouds"])
def test_each_header_is_tinted_by_its_sunshine(style: str, dark: bool) -> None:
    """Each hour and each day of the classic and clouds styles has a header tinted by its sunshine, as the drawn sky's (the owner,
    2026-12-20, "yes, in both"): plain without sun (the glass of the drawn sky in the dark theme, a light grey in the light one),
    more gold the more sun, dark in the dark theme and light in the light one. Made up: days of 8.2, 0, 7.6, 1.5 and 3.2 h of
    sunshine; the hours of Lorient, before the sunrise then in the sun of a clear day."""
    theme = "dark" if dark else "light"
    page = home(sunny(), {"forecast_style": style}, dark=dark)
    tints = {}
    for k in ("h", "d"):
        part = strip(page, k)
        tints[k] = HEAD.findall(part)
        assert len(tints[k]) == part.count('class="ph') >= 7, (k, len(tints[k]), part.count('class="ph'))  # each has its tint
        for tint in tints[k]:
            assert luminance(rgb(tint)) < 0.3 if dark else luminance(rgb(tint)) > 0.5, (k, tint)
    days = dict(zip(SUNSHINE, tints["d"], strict=False))
    assert days[0.0].upper() == PLAIN[theme], days
    assert 38 <= hue(days[8.2]) <= 50 and saturation(days[8.2]) > 0.6, days
    assert yellow(days[8.2]) > yellow(days[3.2]) > yellow(days[1.5]) > yellow(days[0.0]), days
    hours = tints["h"]
    assert hours[0].upper() == PLAIN[theme], hours[:3]  # 08:15 at Lorient, before the sunrise
    assert any(38 <= hue(t) <= 50 and saturation(t) > 0.6 for t in hours[:12]), hours[:12]


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
def test_the_top_of_a_tile_of_the_days_of_the_clouds_style_is_the_gold_its_column_had_there(dark: bool) -> None:
    """Under the headers, the tile of a day starts 26 px lower than its column did (#403). With a line of sunshine, its top takes
    the gold the column had there, down to the line, then behind the line the paint of its foot, then the column as before (its
    stops at 38 and 100 %): on a sunny day of the dark theme 0.54 at the top, not the 0.62 of the top of the column, which the line of
    sunshine of the dark theme could not read on, even white (2026-12-20). The paint of the column at its top is found again from
    its slope between the foot of the line and 38 %."""
    point = sunny()
    for day in point["daily"]:
        day["rain_mm"] = 0  # the gold fades with the rain
    part = strip(home(point, {"forecast_style": "clouds"}, dark=dark), "d")
    body = re.search(r'<div class="pv-b" style="top:([\d.]+)px', part)
    assert body, part[:200]
    shift = float(body.group(1))
    seen = gold = 0
    for _, _, _, height, gradient in COLUMN.findall(part):
        _, stops = paint_of(gradient)
        assert [o for o, _ in stops][0::3] == [0, 38] and stops[-1][0] == 100 and len(stops) == 5, stops
        (_, top), (_, flat), (foot, flat2), (o1, a1), _ = stops
        assert flat == flat2, stops  # behind the line, one paint
        a0 = (flat * o1 - a1 * foot) / (o1 - foot)  # the column's paint at its own top
        want = a0 + (a1 - a0) * (shift / (shift + float(height)) * 100) / o1
        assert abs(top - want) <= 3 / 255, (top, want, stops)
        seen += 1
        if a0 > 0.5:  # a sunny day
            gold += 1
            assert top <= a0 - 0.06, (top, a0, stops)
    assert seen >= 7 and gold >= 3, (seen, gold)


INKED_HEAD = re.compile(r'<span class="ph(?: phd)?" style="color:(#[0-9a-fA-F]{6});background:(#[0-9a-fA-F]{6})">(.*?)</span>')
SKY_HEAD = re.compile(r'<rect x="[\d.]+" y="0" width="[\d.]+" height="\d+" rx="[78]" fill="(#[0-9a-fA-F]{6})"/>')
SKY_LABEL = {"h": re.compile(r'<span class="hr(?: jr)?" style="color:(#[0-9a-fA-F]{6})">([^<]*)</span>'),
             "d": re.compile(r'<div class="dh"><b style="color:(#[0-9a-fA-F]{6})">([^<]*)')}


def heads(page: str, style: str, k: str) -> list[tuple[str, str, str]]:
    """The headers of a strip: (ink, tint, label), in the order of the columns. The drawn sky draws its tints in its svg, a rect a
    column, and writes its labels over them."""
    part = strip(page, k)
    if style != "sky":
        found = [(ink, tint, label) for ink, tint, label in INKED_HEAD.findall(part)]
        assert len(found) == part.count('class="ph') >= 7, (k, len(found))
        return found
    tints, labels = SKY_HEAD.findall(part), SKY_LABEL[k].findall(part)
    assert len(tints) == len(labels) >= 7, (k, len(tints), len(labels))
    return [(ink, tint, label) for tint, (ink, label) in zip(tints, labels, strict=True)]


@pytest.mark.parametrize("dark", [True, False], ids=["dark", "light"])
@pytest.mark.parametrize("style", ["classic", "clouds", "sky"])
def test_each_header_reads_on_its_tint(style: str, dark: bool) -> None:
    """Each header of the hours and of the days, the time of now and today included, reads on its tint at 4.5:1 (WCAG AA for its
    text). The review of 2026-12-20 found the accent of now and today at 2.2:1 on the gold of the dark theme and white at 3.7:1; the
    owner chose C: white on the glass and on a gold dark enough for it in the dark theme and in the drawn sky (4.85:1 at the most
    gold), and in the light theme the ink made to read on its tint, the accent of now and today darkened. Made up: days of 8.2 to
    0 h of sunshine, the hours of a clear day at Lorient."""
    page = home(sunny(), {"forecast_style": style}, dark=dark)
    gold = 0
    for k in ("h", "d"):
        for ink, tint, label in heads(page, style, k):
            assert contrast(rgb(ink), rgb(tint)) >= 4.5, (k, label, ink, tint, round(contrast(rgb(ink), rgb(tint)), 2))
            gold += yellow(tint) > 0.25
    assert gold >= 4, gold  # some of them on the gold


@pytest.mark.parametrize("style", ["classic", "clouds", "sky"])
def test_the_dark_theme_writes_every_header_in_white(style: str) -> None:
    """In the dark theme every header is written in white, the time of now, today and the name of a new day too (the owner's choice
    C, 2026-12-20): one ink, the ring of their column saying now and today. The accent would read on the glass of now, and made to
    read it would pass on the gold of today: the contrast alone does not say it."""
    page = home(sunny(), {"forecast_style": style}, dark=True)
    for k in ("h", "d"):
        found = heads(page, style, k)
        assert {ink.upper() for ink, _, _ in found} == {"#F6F8FB"}, (k, found[:3])
        assert found[0][0].upper() == "#F6F8FB", (k, found[0])  # now, today (the drawn sky's days start with their date)


def test_a_colour_made_to_read_goes_toward_the_end_that_reads_better_on_its_worst_ground() -> None:
    """`readableOn` takes a colour toward white or black until it reads on all its grounds. It chose the direction by the first
    ground alone: toward black on a light first ground, whatever the others. On a light gold and the dark card, black cannot read on
    the card (1.3:1) and white reads on both better (2.6:1 at worst): it goes toward white. With the gold of the top of the tiles
    of the days under their headers (`eb02e20`) the first ground of the line of sunshine is dark, and no figure of the card is drawn
    differently: this is a made-up case."""
    grounds = ["#C49A30", "#1C2330"]
    got = card_call("readableOn", "#3DDC97", grounds, 4.5)
    assert luminance(rgb(got)) > luminance(rgb("#3DDC97")), got  # lighter: toward white
    assert min(contrast(rgb(got), rgb(g)) for g in grounds) >= 2.5, got


GRADUATION = re.compile(r'<text x="(-?[\d.]+)" y="(-?[\d.]+)" font-size="([\d.]+)" fill="#fff" stroke="#13203A"[^>]*>(30|60)\u00b0</text>')


def marks(ref: float, base: float, band: float, w1: float, u: float, taken: list[dict[str, float]]) -> dict[str, tuple[float, float, float]]:
    """The figures `skyMarks` writes: degrees -> (x, foot, size)."""
    return {deg: (float(x), float(y), float(s)) for x, y, s, deg in GRADUATION.findall(card_call("skyMarks", {"ref": ref}, base, band, w1, u, taken))}


def test_a_figure_of_a_graduation_goes_right_of_the_one_before_it_where_their_lines_are_close() -> None:
    """Where the sun climbs to 90 degrees (the Antilles, Reunion) on the shortest arc (34 px), the lines of 30 and 60 degrees are
    11 px apart, less than a figure is high: the figure of 30 takes the left of the case of now, the one of 60 its right, never
    on it. Further apart, both on the left."""
    u, w1 = 0.85, 109.0
    fw = 3 * 0.6 * 7.5 * u
    close = marks(90.0, 140.0, 34.0, w1, u, [])
    assert close["30"][0] == 6 and close["60"][0] == pytest.approx(w1 - 6 - fw, abs=0.1), close
    apart = marks(65.7, 140.0, 62.0, w1, u, [])
    assert {deg: x for deg, (x, _, _) in apart.items()} == {"30": 6, "60": 6}, apart


def test_a_figure_of_a_graduation_with_no_room_in_the_case_of_now_is_not_written() -> None:
    """Both its places taken (the light of the hour, the temperature, the rain): no figure, its line says it."""
    assert marks(65.7, 140.0, 62.0, 109.0, 0.85, [{"x": 0, "y": 0, "w": 200, "h": 300}]) == {}


def test_an_hour_writes_its_amount_in_the_class_of_its_wettest_slice_and_its_chance_from_10_percent() -> None:
    """The clouds style writes under each hour its amount in the class of the radar of its wettest slice (2.4 mm/h in the 5
    minutes of the nowcast: the 2 mm step), and on the line below its chance from 10 %, as the classic style; 9 % says nothing. Made up."""
    tones = colours()["dark"]["tones"]
    point = copy.deepcopy(LORIENT)
    rates = point["rain_nowcast"]["rate_5m_mm_h"]
    point["rain_nowcast"]["rate_5m_mm_h"] = [0.0, 0.0, 2.4, 2.4, 1.2] + [0.0] * (len(rates) - 5)
    for i, p in ((6, 10), (7, 9)):
        point["hourly"][i].update(precipitation_mm=0.0, precipitation_probability_pct=p)
    clouds = re.findall(r'<span class="pc"(?: style="([^"]*)")?>([^<]*)</span>', strip(home(point, {"forecast_style": "clouds"}), "h"))
    assert clouds[0] == (f"color:{tones['rain'][3]};font-weight:700", "0,5&nbsp;mm"), clouds[0]
    half = len(clouds) // 2  # the line of the amounts, then the line of the chances
    assert clouds[half + 6][1] == "10&nbsp;%" and clouds[half + 7] == ("", ""), clouds[half + 6 : half + 8]
    classic = re.findall(r'<span class="kp"(?: style="[^"]*")?>([^<]*)</span>', strip(home(point, {"forecast_style": "classic"}), "h"))
    assert classic[13] == "10&nbsp;%" and classic[15] == "", classic[12:16]  # two lines a tile


def test_a_gust_is_written_from_5_km_h_over_the_wind() -> None:
    """An hour writes its gust when it blows 5 km/h or more over the wind, in both styles: 30 and 35 km/h say it, 30 and 34 not."""
    point = copy.deepcopy(LORIENT)
    point["hourly"][6].update(wind_kmh=30.0, wind_gust_kmh=34.0)
    point["hourly"][7].update(wind_kmh=30.0, wind_gust_kmh=35.0)
    cells = re.findall(r'<div class="vt">(.*?)</div>', strip(home(point, {"forecast_style": "clouds"}), "h"))
    assert "raf." not in cells[6] and "raf.&nbsp;35" in cells[7], cells[6:8]
    gusts = re.findall(r'<small class="kg"[^>]*>([^<]*)</small>', strip(home(point, {"forecast_style": "classic"}), "h"))
    assert gusts[6] == "" and gusts[7] == "raf. 35", gusts[6:8]


def test_the_uv_of_an_hour_is_written_from_3_by_day_in_a_colour_that_reads() -> None:
    """The classic style writes the UV of a day hour from 3 (the WHO's moderate), none under it nor at night, its chip in the colour
    of its class made to read on the grounds of the strips (the card, a tile, a night tile, a sunny column): the yellow of 3 to 5
    of the light theme and the orange of 6 to 7 of the dark one read under 4.5:1 on the gold as they are. Made up."""
    point = copy.deepcopy(LORIENT)
    day = [i for i, h in enumerate(point["hourly"][:24]) if h["is_day"]]
    night = next(i for i, h in enumerate(point["hourly"][:24]) if not h["is_day"] and i > day[0])
    for h in point["hourly"]:
        h["uv_index"] = 0.0
    for i, uv in ((day[2], 2.9), (day[3], 3.0), (day[4], 7.0), (night, 5.0)):
        point["hourly"][i]["uv_index"] = uv
    out = colours()
    for theme in ("dark", "light"):
        gold, share = GOLD[theme]
        grounds = [g for card in CARDS[theme] for g in (rgb(card), over(card, out[theme]["texte"], 15 / 255), over(card, out[theme]["night"], 36 / 255),
                                                        over(card, gold, share))]
        chips = re.findall(r'<span class="kuvl">(.*?)</span>(?=<span class="kv")', strip(home(point, {"forecast_style": "classic"}, dark=theme == "dark"), "h"))
        assert chips[day[2]] == "" and chips[night] == "", (chips[day[2]], chips[night])
        for i, uv in ((day[3], "3"), (day[4], "7")):
            found = re.search(rf'<span class="kuv" style="color:(#[0-9a-fA-F]{{6}});[^"]*">UV&nbsp;{uv}</span>', chips[i])
            assert found, chips[i]
            worst = min(contrast(rgb(found.group(1)), g) for g in grounds)
            assert worst >= 4.5, (theme, uv, found.group(1), worst)
