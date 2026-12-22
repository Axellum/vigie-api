"""The home page and the page of the day outside France (asked by the owner on 2026-12-22): the weather of Vigie, as in France.

Until then a place abroad showed the weather entity of Home Assistant chosen in the editor, else the warnings, the earthquakes and
the tide. A card that has chosen an entity keeps its home page; an instance that gives no weather for the place falls back as before.
"""

from __future__ import annotations

import copy
import re
import shutil
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_day import NOW, answer, day, rain

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

QUARTERS = {"start_utc": NOW - NOW % 900, "interval_minutes": 15, "horizon_minutes": 60, "mm_per_step": [0.0] * 4, "rate_5m_mm_h": None,
            "attribution": "Weather data by Open-Meteo.com (https://open-meteo.com/)"}  # fmt: skip
ABROAD = answer(weather_provider="Open-Meteo", weather_attribution="Weather data by Open-Meteo.com (https://open-meteo.com/)", rain_nowcast=QUARTERS)
ENTITY = {"_weatherState": {"state": "cloudy", "attributes": {"temperature": 7.0, "wind_speed": 9, "wind_speed_unit": "km/h"}},
          "_forecast": [{"datetime": "2026-12-23", "condition": "rainy", "temperature": 8, "templow": 3}]}  # fmt: skip
QUAKE = {"earthquakes": [{"id": "x", "magnitude": 3.1, "depth_km": 10.0, "place": "Vogtland", "time_utc": NOW - 7200, "distance_km": 214.0}]}


def words(page: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", page).replace("&nbsp;", " ").split())


def test_abroad_the_home_page_is_the_one_of_france() -> None:
    home = day(ABROAD)["home"]
    for strip in ("h", "d"):
        assert f'data-defil="{strip}"' in home
    assert "Pas de pluie dans l’heure" in words(home)


def test_a_chosen_weather_entity_keeps_the_home_page() -> None:
    home = day(ABROAD, config=ENTITY)["home"]
    assert "data-defil" not in home and "7" in words(home)
    assert "data-defil" in day(answer(), config=ENTITY)["home"]  # in France it never showed


@pytest.mark.parametrize("gone", ["hourly", "daily", "current"])
def test_without_the_weather_of_the_instance_nothing_changes(gone: str) -> None:
    point = copy.deepcopy(ABROAD)
    point[gone] = {} if gone == "current" else []
    assert "data-defil" not in day(point)["home"]


def test_the_page_of_the_day_opens_abroad_without_the_models_of_france() -> None:
    page = day(ABROAD)["page"]
    assert "data-day-range" in page and "Open-Meteo" in words(page)
    assert "PE-AROME" not in page and "AROME-PI" not in page and "PIAF" not in page
    assert "data-day-range" in day(ABROAD, "2026-12-24", config=ENTITY)["page"]


def test_the_word_of_a_rain_is_the_one_of_its_strongest_hour() -> None:
    point = rain(ABROAD, 0, {18: 0.4, 19: 0.4, 20: 10.7, 21: 0.3}, code=51)
    for h in point["hourly"]:
        if h["precipitation_mm"] == 10.7:
            h["weather_code"] = 65
    chips = words(day(point)["page"]).split("La pluie d", 1)[1]
    assert "Pluie →" in chips and "Bruine" not in chips


def test_the_last_earthquake_takes_the_free_line_abroad_only() -> None:
    assert "214 km" in words(day(ABROAD, quakes=QUAKE)["home"])
    assert "214 km" not in words(day(answer(), quakes=QUAKE)["home"])


def test_where_no_warning_is_relayed_the_head_says_so() -> None:
    source = CARD_FILE.read_text(encoding="utf-8")
    assert "silent = !LEVEL_COLOUR[w?.max_level] && !!w?.note && !(w.vigilances || []).length;" in source


def moved(point: dict[str, Any], seconds: int) -> dict[str, Any]:
    """The same local hours where the offset has half hours: every start is moved as the API serves them (at half past in UTC)."""
    out = copy.deepcopy(point)
    out["utc_offset_s"] -= seconds
    for h in out["hourly"]:
        h["time_utc"] += seconds
    for key in ("temp_hourly", "rain_hourly", "code_hourly"):
        out[key]["start_utc"] += seconds
    return out


def drawn(page: str) -> int:
    """How many paths and lines the strips draw: a sign of rain or a bolt that goes missing is some less (the sun, the stars and the
    glow of the hours, circles and rectangles, follow the real time)."""
    return len(re.findall(r"<(?:path|line)\b", page))


def test_a_time_zone_with_half_hours_draws_the_same_hours_and_the_same_signs() -> None:
    point = rain(rain(ABROAD, 1, {8: 2.0, 9: 2.0, 10: 2.0}, code=63), 2, {15: 6.0}, code=95)
    here, there = day(point, config={"forecast_style": "sky"})["home"], day(moved(point, 1800), config={"forecast_style": "sky"}, now=NOW + 1800)["home"]
    # The strips alone: the sun, the moon and the hour of the nowcast have their own times.
    here, there = (page.split('data-defil="h"', 1)[1] for page in (here, there))
    assert drawn(here) == drawn(there)
    same = words(here) == words(there)
    assert same
