"""The card's "rain in N min": counted from now, from the start of the steps the API gives (``rain_nowcast.start_utc``).

With Open-Meteo the first 15-minute step is a quarter-hour already over; with Météo-France PIAF the twelve 5-minute rates start
at the 5-minute boundary at which the API read the rain. The answers are the one recorded at Biarritz on 2026-11-22, their rain
replaced by the steps of each case, labelled as such. Drawn by Node outside a browser (``card_render.cjs``).
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import HARNESS, text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_795_378_800  # 2026-11-22 20:20 UTC, 5 minutes into a quarter-hour
QUARTER = NOW - NOW % 900  # 20:15


def render(rain: dict[str, Any], *, width: int = 374, now: int = NOW, change: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    point = copy.deepcopy(recorded("point_biarritz_2026-11-22.json"))
    point["rain_nowcast"].update(rain)
    if change:
        change(point)
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": "fr", "width": width, "now_ms": now * 1000, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_open_meteo_skips_the_quarter_hour_already_over() -> None:
    """Steps from 20:00 (made-up values): the rain of 20:00 to 20:15 is over, the next rain starts at 20:30, in 10 minutes."""
    out = render({"rate_5m_mm_h": None, "mm_per_step": [1.0, 0.0, 0.4, 0.0], "start_utc": QUARTER - 900})
    assert out["nowcast"] == 10
    assert "Pluie dans environ 10 min" in text(out["home"])


def test_rain_only_in_the_step_already_over_is_no_rain_to_come() -> None:
    out = render({"rate_5m_mm_h": None, "mm_per_step": [1.0, 0.0, 0.0, 0.0], "start_utc": QUARTER - 900})
    assert out["nowcast"] == -1
    assert "Pas de pluie dans l’heure" in text(out["home"])


def test_the_step_in_progress_is_rain_now() -> None:
    out = render({"rate_5m_mm_h": None, "mm_per_step": [0.0, 0.3, 0.0, 0.0], "start_utc": QUARTER - 900})
    assert out["nowcast"] == 0
    assert "Il pleut" in text(out["home"])


def test_piaf_counts_its_five_minute_rates_from_their_start() -> None:
    """Twelve 5-minute rates (made-up values) from 20:20: rain from the fourth, 20:35, in 15 minutes."""
    rates = [0.0, 0.0, 0.0, 1.2] + [0.0] * 8
    out = render({"rate_5m_mm_h": rates, "mm_per_step": [0.0, 0.1, 0.0, 0.0], "start_utc": NOW - NOW % 300})
    assert out["nowcast"] == 15


def said(rates: list[float], **how: Any) -> str:
    """The words of the rain tile alone."""
    home = render({**DRY_PIAF, "rate_5m_mm_h": rates + [0.0] * (12 - len(rates))}, **how)["home"]
    return text(re.findall(r'<button class="tuile".*?</button>', home, re.S)[0])


def band(rates: list[float]) -> list[tuple[float, float]]:
    home = render({**DRY_PIAF, "rate_5m_mm_h": rates + [0.0] * (12 - len(rates))})["home"]
    return [(float(a), float(b)) for a, b in re.findall(r'<u style="left:([\d.]+)%;width:([\d.]+)%"></u>', home)]


def test_a_rain_on_its_way_is_said_with_the_window_it_is_likely_to_start_in() -> None:
    """As the website: the first step above 0.7 mm/h, 15, 20 or 30 minutes either way by how far ahead it is (now is 21:20 there)."""
    near = [0.0, 0.0, 0.2, 10.0]  # drops at 21:30, a heavy rain at 21:35: its strength is said, never the drops'
    home = said(near)
    assert "Pluie dans environ 15 min" in home and "probable d’ici 21 h 50 · forte" in home and "faible" not in home
    assert band(near) == [(0.0, 50.0)]
    assert "probable de 21 h 25 à 22 h 05" in said([0.0] * 5 + [1.2])  # 25 minutes ahead, 20 either way
    far = [0.0] * 8 + [1.2]  # 40 minutes ahead, 30 either way: cut at the end of the hour
    assert "Pluie dans environ 40 min" in said(far) and "probable de 21 h 30 à 22 h 30" in said(far)
    assert band(far) == [(16.7, 83.3)]


def test_weak_steps_alone_say_a_few_drops_with_no_time_and_no_strength() -> None:
    drops = [0.0, 0.0, 0.3, 0.7]
    home = said(drops)
    assert "Quelques gouttes possibles dans l’heure" in home
    assert "environ" not in home and "probable" not in home and "faible" not in home and band(drops) == []


@pytest.mark.parametrize(("ahead", "window"), [(16, "probable d’ici 21 h 51"), (17, "probable d’ici 21 h 57"),
                                               (36, "probable de 21 h 36 à 22 h 16"), (37, "probable de 21 h 27 à 22 h 27")])
def test_the_margin_changes_after_16_and_36_minutes(ahead: int, window: str) -> None:
    """The rain is the second step of an answer whose steps start 5 minutes before it, so that each minute can be tried."""
    rates = {**DRY_PIAF, "rate_5m_mm_h": [0.0, 1.2] + [0.0] * 10, "start_utc": NOW + ahead * 60 - 300}
    assert window in text(render(rates)["home"])


def test_the_band_starts_at_now_when_the_words_say_from_now() -> None:
    rates = {**DRY_PIAF, "rate_5m_mm_h": [0.0] * 5 + [1.2] + [0.0] * 6}
    home = render(rates, now=NOW + 60)["home"]  # 24 minutes ahead, 20 either way: from 4 minutes ahead, so from now
    assert "probable d’ici 22 h 05" in text(home) and '<u style="left:1.7%;' in home


def shower(quarter: int, mm: float) -> Callable[[dict[str, Any]], None]:
    """AROME-PI dry but for one quarter hour, counted from now (made up)."""
    def change(point: dict[str, Any]) -> None:
        point["short_term"] = {"interval_minutes": 15, "steps": [
            {"time_utc": QUARTER + 900 * (i + 1), "precipitation": "rain" if i == quarter else "none", "rain_mm": mm if i == quarter else 0.0}
            for i in range(24)]}  # fmt: skip
    return change


def test_the_amount_is_that_of_a_shower_in_the_window_not_of_another_rain() -> None:
    rates = [0.0, 0.0, 0.0, 0.8]  # in 15 minutes: until 21:50
    assert "faible · 6 mm" in said(rates, change=shower(1, 6.0))
    assert "mm" not in said(rates, change=shower(16, 6.0))  # four hours later


def test_a_narrow_tile_says_it_shorter() -> None:
    tile = said([0.0] * 8 + [1.2, 2.4], width=300, change=shower(3, 0.3))
    assert "Pluie dans ~40 min" in tile and "à 22 h 30 · modérée" in tile and "faible" not in tile and "mm" not in tile


def test_snow_and_a_storm_follow_the_same_rule() -> None:
    def snow(point: dict[str, Any]) -> None:
        shower(1, 0.3)(point)
        point["short_term"]["steps"][1]["precipitation"] = "snow"
    assert "Neige dans environ 15 min" in said([0.0] * 3 + [1.2], change=snow)
    assert "Quelques flocons possibles dans l’heure" in said([0.0] * 3 + [0.3], change=snow)

    def storm(point: dict[str, Any]) -> None:
        point["storms"] = {"hours": [{"to_utc": NOW - NOW % 3600 + 3600, "lightning_per_100km2": 0.5, "level": "possible"}]}
    tile = said([0.0] * 3 + [1.2], change=storm)
    assert "Orage possible" in tile and "Pluie dans environ 15 min · probable d’ici 21 h 50" in tile


def test_no_window_where_the_margins_were_not_measured() -> None:
    quarters = render({"rate_5m_mm_h": None, "mm_per_step": [0.0, 0.0, 0.4, 0.0], "start_utc": QUARTER})["home"]
    half = render({"rate_5m_mm_h": [0.0, 0.0, 1.2, 0.0, 0.0, 0.0], "mm_per_step": [0.1, 0.0], "start_utc": NOW - NOW % 300, "horizon_minutes": 30})["home"]
    for home in (quarters, half):
        assert "Pluie dans environ" in text(home) and "probable" not in text(home) and "<u " not in home


def test_the_half_hour_of_the_antilles_says_half_hour() -> None:
    """Martinique and Guadeloupe: six 5-minute rates of the radar extended by Vigie (made-up values), ``horizon_minutes`` 30.
    A dry half hour is no rain in the half hour, never in the hour; the Details page names the half hour and its source."""
    dry = {"rate_5m_mm_h": [0.0] * 6, "mm_per_step": [0.0, 0.0], "start_utc": NOW - NOW % 300, "horizon_minutes": 30}
    out = render(dry)
    assert out["nowcast"] == -1
    assert "Pas de pluie dans la demi-heure" in text(out["home"]) and "dans l’heure" not in text(out["home"])
    wet = {**dry, "rate_5m_mm_h": [0.0, 0.0, 1.2, 0.0, 0.0, 0.0], "mm_per_step": [0.1, 0.0]}
    out = render(wet)
    assert out["nowcast"] == 10
    assert "Pluie dans environ 10 min" in text(out["home"])
    assert "Dans la demi-heure" in text(out["details"]) and "radar prolongé par Vigie" in text(out["details"])


def test_an_answer_without_the_start_counts_from_its_first_step() -> None:
    """An older API gives no ``start_utc``: the card counts as before, from the first step."""
    out = render({"rate_5m_mm_h": None, "mm_per_step": [0.0, 0.0, 0.4, 0.0], "start_utc": None})
    assert out["nowcast"] == 30


# The shower of 2026-12-13 (ADR 0082 of the API): PIAF, published a quarter of an hour after its time, said dry now while the
# radar measured 0.5 mm/h on the place. The steps here are made up in its image; the radar fields are those the API adds.
DRY_PIAF = {"rate_5m_mm_h": [0.0] * 6 + [0.24] + [0.0] * 5, "mm_per_step": [0.0, 0.0, 0.02, 0.0], "start_utc": NOW - NOW % 300}


def radar(wet: bool, at_mm_h: float | None, near_mm_h: float | None, image: int = NOW - 120) -> dict[str, Any]:
    return {"wet_now": wet, "wet_now_source": "radar", "radar_utc": image, "radar_mm_h": at_mm_h, "radar_near_mm_h": near_mm_h}


def test_the_rain_the_radar_measures_now_is_rain_now_whatever_the_forecast_says() -> None:
    out = render({**DRY_PIAF, **radar(True, 0.5, 1.0)})
    assert out["nowcast"] == 0
    assert "Il pleut" in text(out["home"])
    without = render(DRY_PIAF)  # what the card said that day
    assert without["nowcast"] == 30 and "Il pleut" not in text(without["home"])


def test_the_rain_of_now_is_the_strongest_class_within_1_km() -> None:
    """ADR 0101 of the API: the code of now reads the strongest class of the place and of 1 km around it. A trace on the place
    (0.1 mm/h) beside a heavy shower within 1 km (16 mm/h) is a heavy rain now; the card read the place first and said light."""
    home = render({**DRY_PIAF, **radar(True, 0.1, 16.0)})["home"]
    assert "<b>Il pleut</b><small>forte</small>" in home
    assert "<b>Il pleut</b><small>modérée</small>" in render({**DRY_PIAF, **radar(True, 2.0, 0.5)})["home"]  # the place, stronger


def test_wet_with_no_rate_the_radar_gives_says_no_strength() -> None:
    """The radar says wet now with no class it can read (no rate on the place nor within 1 km) over a dry step of the forecast:
    the card wrote « Il pleut / faible » and « Pluie faible », a strength it made up (found by the review of Méridien). It says
    « Il pleut » alone, as the website does since vigie-web#425 (`w.rainSomeNoRate`)."""
    dry = {**DRY_PIAF, "rate_5m_mm_h": [0.0] * 12}
    for at, near in ((None, None), (0.0, 0.0)):
        out = render({**dry, **radar(True, at, near)})
        assert out["nowcast"] == 0 and "<b>Il pleut</b></span>" in out["home"], (at, near)
        assert "Pluie → " in text(out["details"]) and "Pluie faible" not in text(out["details"]), (at, near)
    # A rate known, the forecast's here, keeps its word.
    known = render({**DRY_PIAF, "rate_5m_mm_h": [1.2] + [0.0] * 11, **radar(True, None, None)})["home"]
    assert "<b>Il pleut</b><small>faible</small>" in known


@pytest.mark.parametrize(("rate", "word"), [(1.9, "faible"), (2.0, "modérée"), (7.9, "modérée"), (8.0, "forte")])
def test_the_word_of_the_rain_of_now_changes_at_2_and_8_mm_h(rate: float, word: str) -> None:
    """Each bound pinned on both sides (the review of #418 found « forte » could move to 12 mm/h unseen)."""
    assert f"<b>Il pleut</b><small>{word}</small>" in render({**DRY_PIAF, "rate_5m_mm_h": [0.0] * 12, **radar(True, rate, 0.0)})["home"]


def test_a_step_wet_with_no_rate_is_drawn_as_a_dashed_outline_not_as_a_rain_measured() -> None:
    """The bar of a step wet with no rate known was drawn at 0.1 mm/h, the same to the pixel as a radar measuring 0.1 mm/h: a
    number made up. It is a dashed outline, not filled, as tall as the smallest bar (5 px), in the tile and in the minutes."""
    dry = {**DRY_PIAF, "rate_5m_mm_h": [0.0] * 12}
    mark = '<i class="nr" style="height:5px;border-color:#cfe6ff"></i>'
    out = render({**dry, **radar(True, None, None)})
    tile = out["home"][out["home"].index('<span class="bars"'):]
    assert tile.lower().startswith('<span class="bars">' + mark), tile[:160]
    assert bars_of_the_hour(out["details"]) == [(3.0, "#3a4654")] * 11  # the dry steps after it, and the mark before them
    assert out["details"].lower().count(mark) == 1
    # A rain measured at 0.1 mm/h is a bar, filled; no outline.
    measured = render({**dry, **radar(True, 0.1, None)})
    assert 'class="nr"' not in measured["home"] and 'class="nr"' not in measured["details"]
    assert bars_of_the_hour(measured["details"])[0] == (5.0, "#cfe6ff")


@pytest.mark.parametrize(("rates", "words"), [([0.0, 0.0, 10.0, 10.0], "puis forte"), ([0.0, 1.0, 10.0], "puis faible, puis forte"),
                                              ([0.0, 0.0, 0.0], None)])
def test_after_a_step_with_no_rate_the_strengths_are_said_from_the_first_step_known(rates: list[float], words: str | None) -> None:
    """Wet now with no rate known, then 10 mm/h ten minutes later: the tile said « Il pleut » alone while it drew the heavy bar.
    The usual rule applies from the first step whose rate is known: « Il pleut, puis forte »."""
    home = render({**DRY_PIAF, "rate_5m_mm_h": rates + [0.0] * (12 - len(rates)), **radar(True, None, None)})["home"]
    assert f"<b>Il pleut</b><small>{words}</small>" in home if words else "<b>Il pleut</b></span>" in home


def test_no_rain_measured_now_leaves_the_rain_to_come_to_the_forecast() -> None:
    """The forecast's step of now is wet, its next one too; the radar measures nothing: the rain is in 5 minutes, not now."""
    wet_piaf = {**DRY_PIAF, "rate_5m_mm_h": [1.2, 1.2] + [0.0] * 10}
    out = render({**wet_piaf, **radar(False, 0.0, 0.1)})
    assert out["nowcast"] == 5
    assert "Pluie dans environ 5 min" in text(out["home"]) and "Il pleut" not in text(out["home"])


def test_an_old_radar_image_is_left_to_the_forecast() -> None:
    """An answer kept more than 20 minutes after its radar image: the forecast says the rest, as before the radar."""
    out = render({**DRY_PIAF, **radar(True, 0.5, 1.0, image=NOW - 1500)})
    assert out["nowcast"] == 30
    assert render({**DRY_PIAF, "wet_now": True, "wet_now_source": "forecast"})["nowcast"] == 30  # not the radar's: the steps say it


BLUES = ["#70b0ff", "#70b0ff", "#4a94ff", "#2f78f2", "#2f78f2", "#3a5bdd", "#ff8c42"]  # the classes from 1, 2, 4, 8 and 16 mm/h of the one scale


def bars_of_the_hour(details: str) -> list[tuple[float, str]]:
    """The bars of the chart of the hour of the Details page: (height in px, colour)."""
    block = details[details.index('<div class="bars5"'):]
    block = block[: block.index("</div>")]
    return [(float(h), bg.lower()) for h, bg in re.findall(r'<i style="height:([\d.]+)px;background:(#[0-9A-Fa-f]{6})"></i>', block)]


def test_the_rain_of_the_hour_is_worded_and_coloured_at_2_and_8_mm_h() -> None:
    """The bounds of the API for the rain of now (ADR 0101; the owner's choice of 2026-12-20, « C : 2 et 8 mm/h »): light under
    2 mm/h, moderate under 8, heavy from 8. The card said moderate from 1 and heavy from 3, so the same rain had two words."""
    rates = [1.2, 1.9, 2.0, 4.0, 7.9, 8.0, 16.0, 0.0, 0.0, 0.0, 0.0, 0.0]
    out = render({"rate_5m_mm_h": rates, "start_utc": NOW - NOW % 300})
    assert "<b>Il pleut</b><small>faible, puis forte" in out["home"]
    bars = bars_of_the_hour(out["details"])
    assert [colour for _, colour in bars[:7]] == BLUES
    # The bars by the square root of the rate, 36 px at a heavy rain, 18 at a moderate one (as the app), 5 to 48; 3 when dry.
    assert [height for height, _ in bars] == [13.9, 17.5, 18.0, 25.5, 35.8, 36.0, 48.0, 3.0, 3.0, 3.0, 3.0, 3.0]
    # The dashed levels at those two heights over the foot of the bars (50 px): heavy at 14, moderate at 32.
    assert re.search(r'class="dl" style="top:14px;[^"]*"></div><span class="lb2" style="[^"]*top:7px">forte</span>', out["details"])
    assert re.search(r'class="dl" style="top:32px;[^"]*"></div><span class="lb2" style="[^"]*top:25px">modérée</span>', out["details"])


def test_a_rain_that_stays_under_2_mm_h_is_light_in_the_periods() -> None:
    """The periods of the rain until tomorrow noon say « Pluie faible » when its known rates all stay under 2 mm/h (1 before)."""
    details = text(render({"rate_5m_mm_h": [1.5] * 6 + [0.0] * 6, "start_utc": NOW - NOW % 300})["details"])
    assert "Pluie faible →" in details
