"""The line of the heavy rains of the nights under the days of the home page (`night_rain` of a day, ADR 0128 of the API)."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HARNESS = Path(__file__).with_name("card_render.cjs")
CHAMONIX = recorded("point_chamonix_2026-11-22.json")
NOW = 1_795_413_600  # Monday 2026-11-23 06:00 UTC, 7 h at the place


def night(mm: float, heavy: bool = True) -> dict[str, Any]:
    return {"rain_mm": mm, "peak_mm_h": 3.0, "heavy": heavy}


def home(nights: dict[str, Any], *, lang: str = "fr", config: dict[str, Any] | None = None, width: int = 374, squeeze: int = 0,
         ctx: dict[str, Any] | None = None) -> str:
    point: dict[str, Any] = copy.deepcopy(CHAMONIX)
    by_date = {day["date"]: day for day in point["daily"]}
    for date, value in nights.items():
        by_date[date]["night_rain"] = value  # made up for the test
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": NOW * 1000, "data": data, "squeeze": squeeze, "config": config or {}, "ctx": ctx or {}}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def lines(nights: dict[str, Any], **options: Any) -> list[str]:
    page = home(nights, **options)
    return [text(line).replace("\xa0", " ") for line in re.findall(r'<div class="nuit-l[^"]*">.*?<span>(.*?)</span></div>', page)]


@pytest.mark.parametrize("style", ["clouds", "classic", "sky"])
@pytest.mark.parametrize("width", [374, 900])
def test_it_names_the_two_days_and_about_how_much(style: str, width: int) -> None:
    config = {"forecast_style": style}
    assert lines({"2026-11-24": night(11.2)}, config=config, width=width) == ["Nuit pluvieuse de mardi à mercredi, environ 11 mm"]
    assert lines({"2026-11-24": night(11.2)}, config=config, width=width, lang="en") == ["Rainy night from Tuesday to Wednesday, about 11 mm"]


@pytest.mark.parametrize("style", ["clouds", "sky"])
def test_several_nights_share_one_sentence_the_coming_one_first(style: str) -> None:
    nights = {"2026-11-23": night(2.5), "2026-11-24": night(11.2), "2026-11-26": night(20)}
    assert lines(nights, config={"forecast_style": style}) == [
        "Nuits pluvieuses de lundi à mardi (environ 3 mm), de mardi à mercredi (environ 11 mm) et de jeudi à vendredi (environ 20 mm)"
    ]
    assert lines(nights, config={"forecast_style": style}, lang="en") == [
        "Rainy nights: Monday to Tuesday (about 3 mm), Tuesday to Wednesday (about 11 mm) and Thursday to Friday (about 20 mm)"
    ]


def test_a_night_that_is_not_heavy_or_not_known_says_nothing() -> None:
    assert lines({}) == []
    assert lines({"2026-11-24": night(6, heavy=False), "2026-11-25": None}) == []
    assert lines({"2026-11-24": {"heavy": True, "rain_mm": None}}) == []


def test_only_the_nights_of_the_days_shown_are_said() -> None:
    fifth = {"2026-11-28": night(12)}
    assert lines(fifth, config={"home_days": 5}) == []
    assert lines(fifth, config={"home_days": 7}) != []
    assert lines(fifth, config={"home_days": 5, "forecast_style": "sky"}) != []  # its five days start tomorrow


def test_without_the_days_the_line_goes_too() -> None:
    assert lines({"2026-11-24": night(12)}, config={"home_blocks": ["now", "hours"]}) == []


def test_a_page_with_no_room_left_says_it_short() -> None:
    nights = {"2026-11-23": night(2.5), "2026-11-24": night(11.2), "2026-11-26": night(20)}
    assert lines({"2026-11-24": night(11.2)}, squeeze=200) == ["Nuit pluvieuse de mardi à mercredi"]
    assert lines({"2026-11-24": night(11.2)}, squeeze=200, lang="en") == ["Rainy night from Tuesday to Wednesday"]
    assert lines(nights, squeeze=200) == ["Nuits pluvieuses de lun., mar. et jeu."]
    assert lines(nights, squeeze=200, lang="en") == ["Rainy nights: Mon, Tue and Thu"]


@pytest.mark.parametrize("width", [374, 900])
def test_the_line_comes_after_the_days_in_their_own_box(width: int) -> None:
    # The ids of the drawings are drawn at random: one name for all.
    page, without = (re.sub(r'(id="|url\(#|href="#)[^")]*', r"\1x", home(n, width=width)) for n in ({"2026-11-24": night(11.2)}, {}))
    found = re.search(r'<div class="nuit-l">.*?</span></div>', page)
    assert found
    start = next(i for i, (a, b) in enumerate(zip(page, without, strict=False)) if a != b)
    start = page.rindex("<div>", 0, start + 5)  # the box opens where the two pages part
    days = page[start + len("<div>"):found.start()]
    assert page == without[:start] + "<div>" + days + found.group() + "</div>" + without[start + len(days):]
    assert days.count("jours") and "72 h" not in days


def test_the_band_of_the_sky_leaves_its_place_on_the_fullest_page_only() -> None:
    sunrise, nights = "\u2191", {"2026-11-24": night(11.2)}  # the arrow of the sunrise, in that band alone
    full = {"squeeze": 400, "ctx": {"snugFrom": 60}}
    assert sunrise in home(nights) and sunrise in home({}, **full) and sunrise not in home(nights, **full)
    assert '<div class="nuit-l court ras">' in home(nights, **full)
