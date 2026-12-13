"""The card's "rain in N min": counted from now, from the start of the steps the API gives (``rain_nowcast.start_utc``).

With Open-Meteo the first 15-minute step is a quarter-hour already over; with Météo-France PIAF the twelve 5-minute rates start
at the 5-minute boundary at which the API read the rain. The answers are the one recorded at Biarritz on 2026-11-22, their rain
replaced by the steps of each case, labelled as such. Drawn by Node outside a browser (``card_render.cjs``).
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import HARNESS, text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_795_378_800  # 2026-11-22 20:20 UTC, 5 minutes into a quarter-hour
QUARTER = NOW - NOW % 900  # 20:15


def render(rain: dict[str, Any]) -> dict[str, Any]:
    point = copy.deepcopy(recorded("point_biarritz_2026-11-22.json"))
    point["rain_nowcast"].update(rain)
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": "fr", "width": 374, "now_ms": NOW * 1000, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_open_meteo_skips_the_quarter_hour_already_over() -> None:
    """Steps from 20:00 (made-up values): the rain of 20:00 to 20:15 is over, the next rain starts at 20:30, in 10 minutes."""
    out = render({"rate_5m_mm_h": None, "mm_per_step": [1.0, 0.0, 0.4, 0.0], "start_utc": QUARTER - 900})
    assert out["nowcast"] == 10
    assert "Pluie dans 10 min" in text(out["home"])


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
    assert "Pluie dans 10 min" in text(out["home"])
    assert "Dans la demi-heure" in text(out["details"]) and "radar prolongé par Vigie" in text(out["details"])


def test_an_answer_without_the_start_counts_from_its_first_step() -> None:
    """An older API gives no ``start_utc``: the card counts as before, from the first step."""
    out = render({"rate_5m_mm_h": None, "mm_per_step": [0.0, 0.0, 0.4, 0.0], "start_utc": None})
    assert out["nowcast"] == 30


# The shower of 2026-12-13 (ADR 0082 of the API): PIAF, published a quarter of an hour after its time, said dry now while the
# radar measured 0.5 mm/h on the place. The steps here are made up in its image; the radar fields are those the API adds.
DRY_PIAF = {"rate_5m_mm_h": [0.0] * 6 + [0.24] + [0.0] * 5, "mm_per_step": [0.0, 0.0, 0.02, 0.0], "start_utc": NOW - NOW % 300}


def radar(wet: bool, at_mm_h: float, near_mm_h: float, image: int = NOW - 120) -> dict[str, Any]:
    return {"wet_now": wet, "wet_now_source": "radar", "radar_utc": image, "radar_mm_h": at_mm_h, "radar_near_mm_h": near_mm_h}


def test_the_rain_the_radar_measures_now_is_rain_now_whatever_the_forecast_says() -> None:
    out = render({**DRY_PIAF, **radar(True, 0.5, 1.0)})
    assert out["nowcast"] == 0
    assert "Il pleut" in text(out["home"])
    without = render(DRY_PIAF)  # what the card said that day
    assert without["nowcast"] == 30 and "Il pleut" not in text(without["home"])


def test_no_rain_measured_now_leaves_the_rain_to_come_to_the_forecast() -> None:
    """The forecast's step of now is wet, its next one too; the radar measures nothing: the rain is in 5 minutes, not now."""
    wet_piaf = {**DRY_PIAF, "rate_5m_mm_h": [1.2, 1.2] + [0.0] * 10}
    out = render({**wet_piaf, **radar(False, 0.0, 0.1)})
    assert out["nowcast"] == 5
    assert "Pluie dans 5 min" in text(out["home"]) and "Il pleut" not in text(out["home"])


def test_an_old_radar_image_is_left_to_the_forecast() -> None:
    """An answer kept more than 20 minutes after its radar image: the forecast says the rest, as before the radar."""
    out = render({**DRY_PIAF, **radar(True, 0.5, 1.0, image=NOW - 1500)})
    assert out["nowcast"] == 30
    assert render({**DRY_PIAF, "wet_now": True, "wet_now_source": "forecast"})["nowcast"] == 30  # not the radar's: the steps say it
