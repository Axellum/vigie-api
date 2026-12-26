"""The lightning of AROME and the sky by level in the card (ADR 0055, sketches A and C chosen on 2026-11-29).

Details: the 48-hour block gets a band of the sky (high, middle and low clouds) and a bolt on each hour of lightning. Home: a storm
now, or within 24 hours when no rain comes within the hour, turns the rain tile into a storm tile; the columns of the hours carry a
bolt. The answers are the ones recorded on 2026-11-22 (no storm that day): the lightning is made up here, on the hours of the
answer.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .test_card_home_details import ANGOULEME, EVENING, heights, render
from .test_card_season import text

HOUR = 3600
FIRST_END = EVENING - EVENING % HOUR + HOUR  # the end of the hour in progress (20:00 to 21:00 UTC)


def level(v: float) -> str:
    return "strong" if v >= 5 else "likely" if v >= 1 else "possible" if v >= 0.1 else "none"


def with_storms(point: dict[str, Any], strikes: dict[int, float]) -> dict[str, Any]:
    """The point with a `storms` block of 48 hours: ``strikes`` maps the index of an hour (0 = the hour in progress) to its
    strikes per 100 km2 (made-up values), the other hours 0."""
    point = copy.deepcopy(point)
    hours = [{"to_utc": FIRST_END + k * HOUR, "lightning_per_100km2": strikes.get(k, 0.0), "level": level(strikes.get(k, 0.0))} for k in range(48)]
    point["storms"] = {"source_model": "meteofrance-arome", "run_utc": FIRST_END - 6 * HOUR, "area_km": 30, "hours": hours, "next_24h": None,
                       "attribution": "Source: Météo-France", "note": "A model forecast"}
    return point


# Tomorrow (2026-11-23) from 09:00 to 16:00 in Angoulême (UTC+1): hours 12 to 18 of the list, the peak at 12:00.
TOMORROW = {12: 0.2, 13: 0.6, 14: 2.4, 15: 5.8, 16: 3.1, 17: 1.2, 18: 0.3}


def test_the_hours_of_lightning_carry_a_bolt_on_the_page_of_the_day() -> None:
    """The ribbon of today, 24 hours from now: the seven hours of the storm of tomorrow are in it."""
    bolt = '<path d="M13 2 L4 14 H11 L10 22 L20 9 H13 Z"'

    def ribbon(point: dict[str, Any]) -> str:
        return re.search(r'<div class="jr-rv">(.*?)</svg></div>', render(point)["details"], re.S).group(1)

    assert ribbon(with_storms(ANGOULEME, TOMORROW)).count(bolt) == 7
    assert bolt not in ribbon(with_storms(ANGOULEME, {})) and bolt not in ribbon(ANGOULEME)


def test_a_storm_within_a_day_turns_the_rain_tile_into_a_storm_tile() -> None:
    home = render(with_storms(ANGOULEME, TOMORROW))["home"]
    said = text(home)
    assert "Orage probable demain de 9 h à 16 h" in said and "Le plus fort vers 12 h · 6 éclairs / 100 km²" in said
    assert "6 éclairs / 100 km² Pas de pluie dans l’heure" in said  # the rain is said under the storm (audit of 2026-12-22)
    assert re.search(r'<button class="tuile" data-day-open', home)
    english = text(render(with_storms(ANGOULEME, TOMORROW), lang="en")["home"])
    assert "Storm likely tomorrow from 09:00 to 16:00" in english and "Strongest about 12:00 · 6 strikes / 100 km²" in english


def test_a_weak_storm_is_possible_and_a_storm_now_says_until_when() -> None:
    weak = text(render(with_storms(ANGOULEME, {14: 0.2, 15: 0.4}))["home"])
    assert "Orage possible demain de 11 h à 13 h" in weak and "0,4 éclair /" in weak  # the singular under 2 in French
    now = text(render(with_storms(ANGOULEME, {0: 1.5, 1: 0.5}))["home"])
    assert "Orage probable jusqu’à 23 h" in now and "Le plus fort maintenant · 2 éclairs / 100 km²" in now  # 1.5 is written 2


def test_one_strike_is_said_in_the_singular() -> None:
    """« 1 éclairs / 100 km² » was written for a peak of 1 (vigie-web#434 for the app)."""
    one = with_storms(ANGOULEME, {14: 0.2, 15: 1.0})
    assert "Le plus fort vers 12 h · 1 éclair / 100 km²" in text(render(one)["home"])
    english = text(render(one, lang="en")["home"])
    assert "Strongest about 12:00 · 1 strike / 100 km²" in english
    assert "0.4 strikes / 100 km²" in text(render(with_storms(ANGOULEME, {14: 0.2, 15: 0.4}), lang="en")["home"])


def test_rain_within_the_hour_keeps_the_rain_tile_until_the_storm_is_there() -> None:
    point = with_storms(ANGOULEME, TOMORROW)
    point["rain_nowcast"].update({"rate_5m_mm_h": [0.0, 0.0, 1.2, 2.0] + [0.0] * 8, "start_utc": EVENING - EVENING % 300})
    assert "Pluie dans environ 10 min" in text(render(point)["home"]) and "Orage" not in text(render(point)["home"])
    point = with_storms(point, {0: 0.5})
    assert "Orage possible jusqu’à 22 h" in text(render(point)["home"])  # the storm in progress wins


def test_the_storm_tile_says_the_rain_as_the_rain_tile_does() -> None:
    point = with_storms(ANGOULEME, {0: 1.5})
    point["rain_nowcast"].update({"rate_5m_mm_h": [1.2, 2.4] + [0.0] * 10, "start_utc": EVENING - EVENING % 300})
    tile = text(re.search(r'<button class="tuile".*?</button>', render(point)["home"], re.S).group(0))
    dry = {key: value for key, value in point.items() if key != "storms"}
    rain = re.search(r'<button class="tuile".*?<b>(.*?)</b>(?:<small>(.*?)</small>)?', render(dry)["home"], re.S)
    assert text(rain.group(1)) == "Il pleut" and tile.startswith("Orage probable")
    assert tile.endswith(" · ".join(text(part) for part in rain.groups() if part))
    # Not known: no line, and no "undefined".
    unknown = render({**point, "rain_nowcast": None})["home"]
    tile = re.search(r'<button class="tuile".*?</button>', unknown, re.S).group(0)
    assert "Orage" in tile and tile.count("<small>") == 1


def test_the_columns_of_the_hours_carry_a_bolt_and_the_home_page_keeps_its_size() -> None:
    before = render(ANGOULEME)["home"]
    home = render(with_storms(ANGOULEME, TOMORROW))["home"]
    assert 'class="bo"' not in before
    assert home.count('class="bo"') == 7  # an hour a column (since 2026-12-12): the storm's 7 hours, 08 to 15 UTC
    assert heights(home) == heights(before)  # nothing added under the tile: the home page has a fixed size
    lightning_beyond_a_day = text(render(with_storms(ANGOULEME, {30: 3.0}))["home"])
    assert "Orage" not in lightning_beyond_a_day and "Pas de pluie dans l’heure" in lightning_beyond_a_day
