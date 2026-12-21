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
