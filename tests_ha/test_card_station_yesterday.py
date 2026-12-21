"""What the nearest Météo-France station measured yesterday, on the Normal? page of the card (sketch A of 2026-11-29).

The answers are the ones recorded at Biarritz and Chamonix on 2026-11-29 (``/v1/climate/recent?days=1``: the day of 2026-11-28),
with the normals and the point of Biarritz of 2026-11-22; a few are changed to make a case, labelled as such. Drawn by Node outside
a browser (``card_render.cjs``).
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

AFTERNOON = 1_795_964_400  # 2026-11-29 15:00 UTC: 2026-11-28 is yesterday
BIARRITZ = recorded("climaterecent_biarritz_2026-11-29.json")
CHAMONIX = recorded("climaterecent_chamonix_2026-11-29.json")


def render(recent: Any, now: int = AFTERNOON, lang: str = "fr", width: int = 374, ctx: dict[str, Any] | None = None) -> str:
    data = {
        "point": recorded("point_biarritz_2026-11-22.json"), "normals": recorded("normals_biarritz_2026-11-22.json"),
        "climate_recent": recent, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None,
    }  # fmt: skip
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": now * 1000, "data": data, "ctx": ctx}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    assert result.returncode == 0, result.stderr
    return text(json.loads(result.stdout)["normal"])


def test_yesterday_at_the_station_in_a_line() -> None:
    page = render(BIARRITZ)
    assert "Hier à Biarritz-Pays-Basque" in page and "station à 2,5 km" in page
    assert "4° / 17°" in page  # 3.5 and 16.7 °C
    assert "sec · vent moyen 6 km/h" in page  # 0 mm, 1.8 m/s
    assert "Normale de novembre : 8° / 15°" in page


def test_a_station_without_wind_and_a_name_with_its_article() -> None:
    page = render(CHAMONIX)
    assert "Hier à Les Houches" in page and "station à 6,4 km" in page and "-4° / 0°" in page  # -4.4 and -0.5 °C
    assert "vent moyen" not in page and "sec" in page


def test_the_distance_of_the_station_measured_cut_beside_a_longer_title_is_left_out() -> None:
    """In English the title takes two lines at 390 px and "station 6.4 km away" was cut by 7.9 px (the fit of the demo,
    2026-12-19): the card measures it so (`stationLess`, see _render) and draws it without; the name says where it is."""
    page = render(CHAMONIX, lang="en", width=390)
    assert "Yesterday at Les Houches" in page and "station 6.4 km away" in page
    cut = render(CHAMONIX, lang="en", width=390, ctx={"stationLess": True})
    assert "Yesterday at Les Houches" in cut and "6.4 km" not in cut and "-4° / 0°" in cut
    assert "station 2.4 km away" in cut  # the station of the records and normals keeps its own


def test_rain_is_said_in_millimetres() -> None:
    wet = copy.deepcopy(BIARRITZ)
    wet["days"][0]["rain_mm"] = 12.4  # made-up
    assert "12 mm de pluie" in render(wet)


def test_before_yesterday_is_published_it_is_the_day_before() -> None:
    assert "Avant-hier à Biarritz-Pays-Basque" in render(BIARRITZ, now=AFTERNOON + 86400)


def test_an_older_day_is_not_shown() -> None:
    assert "Biarritz-Pays-Basque" not in render(BIARRITZ, now=AFTERNOON + 2 * 86400)


def test_measures_under_verification_are_named() -> None:
    doubt = copy.deepcopy(BIARRITZ)
    doubt["days"][0]["tmin_c"] = None  # made-up: left out by the API, named in `doubtful`
    doubt["days"][0]["doubtful"] = ["tmin_c"]
    page = render(doubt)
    assert "max 17°" in text(page) and "–" not in text(page)  # the high alone says which, no dash for the low
    assert "Des mesures en cours de vérification ne sont pas montrées." in page


def test_nothing_without_an_answer_or_outside_coverage() -> None:
    assert "Hier à" not in render(None)
    outside = {**BIARRITZ, "status": "outside_coverage", "days": [], "station": None}
    assert "Hier à" not in render(outside)


def test_in_english_and_on_a_wide_card() -> None:
    page = render(BIARRITZ, lang="en", width=720)
    assert "Yesterday at Biarritz-Pays-Basque" in page and "dry · mean wind 6 km/h" in page and "Normal for November: 8° / 15°" in page
