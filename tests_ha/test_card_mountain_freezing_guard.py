"""The freezing level of the Mountain page against the temperatures of its top and of its foot (the study of 2026-12-21, ADR 0103 of
the API): a level above an altitude where the air is below 0 °C, or under one where it is above, is not drawn as the model's. What
the temperatures say is drawn and written instead (0 °C under the foot, above the top, or between them, placed by Vigie), and the
page says why. The page is drawn by Node outside a browser, like the other pages.
"""

from __future__ import annotations

import re
import shutil
from typing import Any

import pytest

from .test_card_mountain import render, station
from .test_card_mountain_tabs import hours, ribbon_of
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

LINE = 'fill="none" stroke="#58B4FF" stroke-width="2.6"'  # the model's level
DOTTED = 'fill="none" stroke="#58B4FF" stroke-width="2.2" stroke-dasharray="2 5"'  # Vigie's
TRIANGLE = re.compile(r'<path d="M([\d.-]+) ([\d.-]+)L([\d.-]+) ([\d.-]+)L([\d.-]+) ([\d.-]+)Z" fill="#58B4FF"/>')


def agreeing() -> dict[str, Any]:
    """The station of the tests (foot 1 350 m, top 2 400 m), every hour in agreement: 0 °C at 1 800 m, -5 °C at the top, 4 °C at
    the foot."""
    answer = station()
    for h in answer["top"]["hourly"]:
        h["freezing_level_m"], h["temp_c"] = 1800, -5.0
    for h in answer["base"]["hourly"]:
        h["temp_c"] = 4.0
    return answer


def with_hours(answer: dict[str, Any], first: int, last: int, *, level: float, top: float | None, foot: float | None) -> dict[str, Any]:
    """The hours ``first`` to ``last`` of the ribbon given a level and the temperatures of the top and of the foot."""
    tops = hours(answer)
    feet = {h["time_utc"]: h for h in answer["base"]["hourly"]}
    for h in tops[first : last + 1]:
        h["freezing_level_m"], h["temp_c"] = level, top
        feet[h["time_utc"]]["temp_c"] = foot
    return answer


def iso_cells(page: str) -> list[str]:
    """The freezing level of each hour of the table under the ribbon (6 hours at 480 px), as it reads (its last figure)."""
    table = page[page.index("mtn-hours") :]
    return [text(b).split(" ")[-1] for b in re.findall(r'<button type="button" data-mtn-hour="\d+"[^>]*>(.*?)</button>', table)]


def dashed(svg: str) -> tuple[float, float]:
    """The heights of the lines of the top and of the foot in the ribbon (the top higher, so smaller)."""
    ys = sorted(float(y) for y in re.findall(r'<line x1="0" x2="[\d.]+" y1="([\d.]+)" y2="[\d.]+" stroke="[^"]+" stroke-dasharray="4 4"/>', svg))
    assert len(ys) == 2
    return ys[0], ys[1]


def segments(svg: str, style: str) -> list[int]:
    """The segments of each line of that style: one between two hours."""
    return [len(re.findall(r"[CL]", d)) for d in re.findall(rf'<path d="(M[^"]+)" {re.escape(style)}', svg)]


def test_a_level_the_temperatures_agree_with_is_the_models() -> None:
    answer = agreeing()
    area = render(answer)
    svg, _ = ribbon_of(area)
    assert iso_cells(area["page"]) == ["1800"] * 6
    assert segments(svg, LINE) == [71] and segments(svg, DOTTED) == [] and not TRIANGLE.search(svg)
    assert "contredisait" not in text(area["page"])
    assert "Iso 0 1 800 m stable sur 3 jours" in text(render(answer, tab="altitude")["page"])
    # at 0 °C an end says nothing against the level: the top at 0 °C under a level of 3 000 m is the model's
    page = render(with_hours(agreeing(), 0, 71, level=3000, top=0.0, foot=4.0))["page"]
    assert iso_cells(page) == ["3000"] * 6 and "contredisait" not in text(page)


def test_under_a_foot_below_0_the_level_is_said_under_the_foot() -> None:
    answer = with_hours(agreeing(), 0, 8, level=1800, top=-9.0, foot=-2.0)
    area = render(answer)
    svg, _ = ribbon_of(area)
    assert iso_cells(area["page"]) == ["<1350"] * 6
    # no line for those 9 hours, two triangles (one more past 6 hours) under the line of the foot, pointing down
    assert segments(svg, LINE) == [62] and segments(svg, DOTTED) == []
    _, foot = dashed(svg)
    triangles = [tuple(map(float, t)) for t in TRIANGLE.findall(svg)]
    assert len(triangles) == 2 and all(y1 > foot and tip > y1 for _, y1, _, _, _, tip in triangles)
    words = text(area["page"])
    assert "▼ 0 °C sous le pied (<) : ce que disent les températures du pied et du haut, là où l’iso 0 °C du modèle les contredisait." in words
    assert "Iso 0 < 1 350 m 0 °C sous le pied, d’après les températures" in text(render(answer, tab="altitude")["page"])
    english = text(render(answer, lang="en")["page"])
    assert "▼ 0 °C below the base (<): what the temperatures of the base and of the top say, where the model’s freezing level contradicted them." in english
    assert "Freezing level < 1,350 m 0 °C below the base, from the temperatures" in text(render(answer, lang="en", tab="altitude")["page"])


def test_over_a_top_above_0_the_level_is_said_above_the_top() -> None:
    answer = with_hours(agreeing(), 0, 2, level=1800, top=3.0, foot=9.0)
    area = render(answer)
    svg, _ = ribbon_of(area)
    assert iso_cells(area["page"]) == [">2400"] * 3 + ["1800"] * 3
    top, _ = dashed(svg)
    triangles = [tuple(map(float, t)) for t in TRIANGLE.findall(svg)]
    assert len(triangles) == 1 and triangles[0][1] < top and triangles[0][5] < triangles[0][1]  # above the top's line, pointing up
    assert "▲ 0 °C au-dessus du haut (>) : ce que disent" in text(area["page"])
    assert "Iso 0 > 2 400 m 0 °C au-dessus du haut, d’après les températures" in text(render(answer, tab="altitude")["page"])


def test_the_case_of_the_study_a_level_under_a_foot_above_0_is_placed_by_vigie() -> None:
    """GFS's level under the foot of the area while the foot is above 0 °C: 58 hours out of 187 in the Alps (the study of
    2026-12-21). Between a foot above 0 °C and a top below it, 0 °C is between them: Vigie places it on the straight line between
    the two temperatures, and says so."""
    answer = with_hours(agreeing(), 0, 4, level=900, top=-6.0, foot=1.0)  # 1 350 + 1 050 × 1 / 7 = 1 500 m
    area = render(answer)
    svg, _ = ribbon_of(area)
    assert iso_cells(area["page"]) == ["≈1500"] * 5 + ["1800"]
    # a dotted line for those 5 hours, the model's line going on from its last one, no triangle
    assert segments(svg, DOTTED) == [4] and segments(svg, LINE) == [67] and not TRIANGLE.search(svg)
    words = text(area["page"])
    assert ("Iso 0 °C en pointillés (≈ dans le tableau) : placée par Vigie entre les températures du pied et du haut, là où celle du "
            "modèle les contredisait.") in words
    assert "Iso 0 ≈ 1 500 m calcul de Vigie entre pied et haut" in text(render(answer, tab="altitude")["page"])
    assert "Freezing level ≈ 1,500 m Vigie’s, between base and top" in text(render(answer, lang="en", tab="altitude")["page"])
    # above a top below 0 °C, with a foot above it: the same line (1 350 + 1 050 × 3 / 7 = 1 800 m)
    page = render(with_hours(agreeing(), 0, 71, level=3000, top=-4.0, foot=3.0))["page"]
    assert iso_cells(page) == ["≈1800"] * 6


def test_with_one_temperature_the_level_is_said_against_that_end() -> None:
    cases = [
        (dict(level=3000, top=-5.0, foot=None), "<2400", "0 °C sous le haut", "▼"),  # above a top below 0 °C
        (dict(level=2000, top=4.0, foot=None), ">2400", "0 °C au-dessus du haut", "▲"),  # under a top above 0 °C
        (dict(level=900, top=None, foot=2.0), ">1350", "0 °C au-dessus du pied", "▲"),  # under a foot above 0 °C
        (dict(level=1800, top=None, foot=-1.0), "<1350", "0 °C sous le pied", "▼"),  # above a foot below 0 °C
    ]
    for hour, cell, said, glyph in cases:
        answer = with_hours(agreeing(), 0, 71, **hour)
        page = render(answer)["page"]
        assert iso_cells(page) == [cell] * 6, hour
        assert f"{glyph} {said} ({cell[0]})" in text(page), hour
        assert f"{said}, d’après les températures" in text(render(answer, tab="altitude")["page"]), hour


def test_in_an_inversion_the_level_stays_the_models_and_the_page_says_why() -> None:
    """Below 0 °C at the foot and above it at the top (the review of #423): the air does not cool going up, so a level above the top
    says nothing against the temperatures. No level is placed between them: the model's stays, in a full line, and a note says the
    foot is colder than the top."""
    answer = with_hours(agreeing(), 0, 71, level=3000, top=3.0, foot=-2.0)
    area = render(answer)
    svg, _ = ribbon_of(area)
    assert iso_cells(area["page"]) == ["3000"] * 6
    assert segments(svg, LINE) == [71] and segments(svg, DOTTED) == [] and not TRIANGLE.search(svg)
    words = text(area["page"])
    assert "Plus froid au pied qu’en haut (inversion) : l’iso 0 °C reste celle du modèle." in words and "contredisait" not in words
    english = text(render(answer, lang="en")["page"])
    assert "Colder at the base than at the top (inversion): the freezing level stays the model’s." in english
    assert "Iso 0 3 000 m stable sur 3 jours" in text(render(answer, tab="altitude")["page"])
    # an inversion for some hours, Vigie's level for others: both notes, each for its own hours
    answer = with_hours(with_hours(agreeing(), 0, 5, level=3000, top=3.0, foot=-2.0), 6, 11, level=900, top=-6.0, foot=1.0)
    page = render(answer, time=hours(answer)[6]["time_utc"])["page"]
    assert "(inversion)" in text(page) and "Iso 0 °C en pointillés" in text(page)
    assert not any(c.startswith("≈") for c in iso_cells(render(answer, time=hours(answer)[2]["time_utc"])["page"])[:3])


@pytest.mark.parametrize(
    ("top", "foot", "cell", "note"),
    [
        pytest.param(3.0, 0.0, "≈1350", "pointillés", id="0 °C at the foot, above it at the top: 0 °C at the foot"),
        pytest.param(0.0, -2.0, "≈2400", "pointillés", id="below 0 °C at the foot, 0 °C at the top: 0 °C at the top"),
        pytest.param(0.0, 0.0, "1800", None, id="0 °C at both: the model's, no note"),
    ],
)
def test_an_inversion_is_below_0_c_at_the_foot_and_above_it_at_the_top_strictly(
    top: float, foot: float, cell: str, note: str | None
) -> None:
    """The bounds of an inversion (the review of #423, 2026-12-21): 0 °C at the foot or at the top is not one. Air at 0 °C at the
    foot under air above it at the top puts 0 °C at the foot, and air below it at the foot under 0 °C at the top puts it at the top:
    the model's 1 800 m contradicts them, and Vigie's level is drawn. At 0 °C at both, the model's level stays, without a note."""
    page = render(with_hours(agreeing(), 0, 71, level=1800, top=top, foot=foot))["page"]
    assert iso_cells(page) == [cell] * 6
    words = text(page)
    assert "(inversion)" not in words
    assert (f"Iso 0 °C en {note}" in words) if note else ("Iso 0 °C en" not in words and "contredisait" not in words)


def test_vigies_level_is_written_to_the_nearest_50_m_half_up() -> None:
    """Two temperatures and a straight line do not give the metre (the decision of 2026-12-21): Vigie's level is rounded to 50 m,
    half up, in the table and in the tile; the model's keeps its metre."""
    # 1 350 + 1 050 × 0.7 / 7 = 1 455 m: written 1 450
    answer = with_hours(agreeing(), 0, 71, level=900, top=-6.3, foot=0.7)
    assert iso_cells(render(answer)["page"]) == ["≈1450"] * 6
    assert "Iso 0 ≈ 1 450 m calcul de Vigie entre pied et haut" in text(render(answer, tab="altitude")["page"])
    # 1 350 + 1 050 × 1.25 / 10.5 = 1 475 m: written 1 500
    answer = with_hours(agreeing(), 0, 71, level=900, top=-9.25, foot=1.25)
    assert iso_cells(render(answer)["page"]) == ["≈1500"] * 6
    assert "Freezing level ≈ 1,500 m Vigie’s, between base and top" in text(render(answer, lang="en", tab="altitude")["page"])
    # the model's level to the metre
    answer = with_hours(agreeing(), 0, 71, level=1817, top=-5.0, foot=4.0)
    assert iso_cells(render(answer)["page"]) == ["1817"] * 6


def test_the_tile_says_where_the_level_goes_from_the_models_levels_alone() -> None:
    """The tile of the Altitude tab names the highest or the lowest level to come (the review of #423): from the model's levels the
    temperatures agree with, in the 72 hours of the Area tab; never a level Vigie placed, nor the end a level is beyond."""
    def tile(answer: dict[str, Any], lang: str = "fr") -> str:
        words = text(render(answer, lang=lang, tab="altitude")["page"])
        return words[words.index("Iso 0" if lang == "fr" else "Freezing level") :][:80]

    steady = "Iso 0 1 800 m stable sur 3 jours"
    assert tile(agreeing()).startswith(steady)
    # Vigie's level for 11 hours (1 350 + 1 050 × 9 / 10 = 2 295 m): not « jusqu'à 2 295 m »
    assert tile(with_hours(agreeing(), 30, 40, level=3000, top=-1.0, foot=9.0)).startswith(steady)
    # above the top, then under the foot, for 11 hours: not « jusqu'à 2 400 m », nor « descend à 1 350 m »
    assert tile(with_hours(agreeing(), 30, 40, level=1800, top=3.0, foot=9.0)).startswith(steady)
    assert tile(with_hours(agreeing(), 30, 40, level=1800, top=-9.0, foot=-2.0)).startswith(steady)
    # a model's level that agrees, in those hours: named, with its day
    rising = tile(with_hours(agreeing(), 30, 40, level=2300, top=-1.0, foot=9.0))
    assert rising.startswith("Iso 0 1 800 m jusqu’à 2 300 m")
    # past the 72 hours of the Area tab: not named
    answer = agreeing()
    last = hours(answer)[-1]
    later = [h for h in answer["top"]["hourly"] if h["time_utc"] > last["time_utc"]]
    if not later:
        later = [{**last, "time_utc": last["time_utc"] + 3600 * k} for k in range(1, 7)]
        answer["top"]["hourly"].extend(later)
    for h in later:
        h["freezing_level_m"], h["temp_c"] = 2600, 2.0
    assert tile(answer).startswith(steady)


def test_the_words_of_the_top_leave_room_for_the_triangles_above_it() -> None:
    """A warm day, every hour above the top (the review of #423): its last three triangles were drawn under « Sommet 2 400 m ». The
    words of the top go under its line when triangles stand above it under them; on other days they stay above it."""
    for width in (300, 480, 720):
        svg, _ = ribbon_of(render(with_hours(agreeing(), 0, 71, level=2000, top=8.0, foot=15.0), width=width))
        top, _ = dashed(svg)
        triangles = [tuple(map(float, t)) for t in TRIANGLE.findall(svg)]
        assert len(triangles) == 12 and all(max(y1, tip) < top for _, y1, _, _, _, tip in triangles), width
        said = re.search(r'<text x="[\d.]+" y="([\d.]+)" text-anchor="end"[^>]*>Sommet 2&nbsp;400&nbsp;m</text>', svg)
        assert said and float(said.group(1)) > top, width
        svg, _ = ribbon_of(render(agreeing(), width=width))
        top, _ = dashed(svg)
        said = re.search(r'<text x="[\d.]+" y="([\d.]+)" text-anchor="end"[^>]*>Sommet 2&nbsp;400&nbsp;m</text>', svg)
        assert said and float(said.group(1)) < top, width


def test_the_wind_is_named_for_what_it_is_in_every_legend() -> None:
    """The wind of the model is 10 m above the ground of its cell, never the summit's: the title, the legend and the description of
    the ribbon, and the legend of the days, say so in French and in English (the review of #423: a legend or a description changed
    back went unseen)."""
    with_snow = station()
    without_snow = station()
    for part in ("top", "base"):
        for day in without_snow[part]["daily"]:
            day.pop("snowfall_cm", None)
    said = {
        "fr": ("Frise 72 h · iso 0 °C et vent à 10 m", "iso 0 °C · vent à 10 m · rafales · précipitations",
               'aria-label="Iso 0 °C, vent à 10 m du sol et précipitations · 72 h"', "neige fraîche · max/min · vent 10 m", "max/min · vent 10 m"),
        "en": ("72 h · freezing level and wind at 10 m", "freezing level · wind at 10 m · gusts · precipitation",
               'aria-label="Freezing level, wind 10 m above the ground and precipitation · 72 h"', "fresh snow · high / low · wind 10 m",
               "high / low · wind 10 m"),
    }
    for lang, (title, legend, described, days, days_nosnow) in said.items():
        area = render(with_snow, lang=lang, width=720)
        words = text(area["page"])
        assert title in words and legend in words, lang
        svg, _ = ribbon_of(area)
        assert described in svg, lang
        assert days in text(render(with_snow, lang=lang, tab="altitude")["page"]), lang
        assert days_nosnow in text(render(without_snow, lang=lang, tab="altitude")["page"]), lang
    # the English of a level above the top
    answer = with_hours(agreeing(), 0, 2, level=1800, top=3.0, foot=9.0)
    assert "▲ 0 °C above the top (>): what the temperatures" in text(render(answer, lang="en")["page"])
    assert "Freezing level > 2,400 m 0 °C above the top, from the temperatures" in text(render(answer, lang="en", tab="altitude")["page"])
