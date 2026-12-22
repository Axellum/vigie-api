"""The home page and the page of the day outside France (asked by the owner on 2026-12-22): the weather of Vigie, as in France.

Until then a place abroad showed the weather entity of Home Assistant chosen in the editor, else the warnings, the earthquakes and
the tide. A card that has chosen an entity keeps its home page; an instance that gives no weather for the place falls back as before.
"""

from __future__ import annotations

import copy
import re
import shutil

import pytest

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
