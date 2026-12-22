"""The pollen index of Atmo France and the moisture of the soil in the season of the card (API ADR 0058, sketch A of 2026-11-29).

The answers recorded on 2026-11-29 give every pollen level at 1 (out of season: nothing to say) and a "very dry" soil at Biarritz, an
"extremely wet" one at Chamonix; a pollen season is built here from the Biarritz answer, labelled as such. Drawn by Node outside a
browser (``card_render.cjs``), as the other lines of the season.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import ANGOULEME, HARNESS, text
from .test_card_season import pollens as cams_pollens

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOON_MS = 1_795_953_600_000  # 2026-11-29 12:00 UTC, the day of the reads
BIARRITZ = recorded("point_biarritz_2026-11-22.json")
POLLEN = recorded("pollenindex_biarritz_2026-11-29.json")
SOIL_DRY = recorded("soilmoisture_biarritz_2026-11-29.json")
SOIL_WET = recorded("soilmoisture_chamonix_2026-11-29.json")


def render(point: dict[str, Any], *, pollen: Any = None, soil: Any = None, lang: str = "fr", width: int = 374) -> dict[str, Any]:
    data = {"point": point, "forest_fire": None, "pollen_index": pollen, "soil_moisture": soil, "warnings": None, "earthquakes": None,
            "tides": None, "normals": None}  # fmt: skip
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": NOON_MS, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def in_season() -> dict[str, Any]:
    """The Biarritz answer with a day of grass pollen (built: November is out of season)."""
    answer = copy.deepcopy(POLLEN)
    tomorrow = answer["days"][1]
    tomorrow.update(level=4, label="high")
    tomorrow["taxa"]["grass"] = {"level": 4, "grains_m3": 52.3}
    tomorrow["taxa"]["olive"] = {"level": 2, "grains_m3": 3.1}
    return answer


def test_out_of_season_the_pollen_says_nothing_and_a_very_dry_soil_is_said() -> None:
    assert all(day["level"] == 1 for day in POLLEN["days"]) and SOIL_DRY["sswi_class"] == "very_dry"
    out = render(BIARRITZ, pollen=POLLEN, soil=SOIL_DRY)
    assert out["items"] == [{"id": "soil", "tone": "orange"}]
    assert "Sols · très sec" in text(out["home"])
    assert re.search(r'data-go="water"[^>]*>(?:(?!</button>).)*Sols · très sec', out["home"])  # Water & Soil, not Risks, which has no soils
    alerts = text(out["alerts"])
    assert "Sols Très sec" in alerts and "sec normal humide" in alerts
    assert "Un sol aussi sec revient une année sur 10 à 25 en cette saison." in alerts
    assert "comparée aux années 1991-2020 (Météo-France, maille de 8 km)" in alerts and "Météo-France" in alerts


def test_the_pollen_index_of_the_commune_with_its_days_and_taxa() -> None:
    out = render(BIARRITZ, pollen=in_season())
    assert out["items"] == [{"id": "pollen", "tone": "orange"}]
    assert "Pollens · élevé · graminées" in text(out["home"])
    alerts = text(out["alerts"])
    assert "Pollens Élevé" in alerts and "Aujourd’hui : très faible" in alerts and "Demain : élevé" in alerts
    assert "Graminées élevé, olivier faible" in alerts
    assert "Indice d’Atmo France pour la commune (Biarritz), sur 3 jours." in alerts and "Atmo France" in alerts
    english = text(render(BIARRITZ, pollen=in_season(), lang="en")["alerts"])
    assert "Pollen High" in english and "Tomorrow: high" in english and "Grass high, olive low" in english


def test_where_atmo_answers_the_cams_pollens_are_not_said_and_elsewhere_they_are() -> None:
    point = copy.deepcopy(ANGOULEME)
    point["air_quality"]["pollens"] = cams_pollens({"mugwort": [4.6, 2.5, 4.7]}, ["2026-11-29", "2026-11-30", "2026-12-01"])
    assert [item["id"] for item in render(point, pollen=POLLEN)["items"]] == ["drought"]  # Atmo says "very low": nothing
    assert [item["id"] for item in render(point, pollen={"status": "outside_coverage", "days": []})["items"]] == ["drought", "pollen"]
    assert "pas un comptage" in text(render(point, pollen=None)["alerts"])  # an instance without the route: CAMS as before


def test_a_wet_soil_is_said_in_blue_and_a_normal_one_not_at_all() -> None:
    out = render(BIARRITZ, soil=SOIL_WET)
    assert out["items"] == [{"id": "soil", "tone": "neutre"}]
    assert "Un sol aussi humide revient moins d’une année sur 25 en cette saison." in text(out["alerts"])
    normal = copy.deepcopy(SOIL_DRY) | {"sswi_10d": -0.4, "sswi_class": "normal"}
    assert render(BIARRITZ, soil=normal)["items"] == []
    assert render(BIARRITZ, soil={"status": "outside_coverage"})["items"] == []
