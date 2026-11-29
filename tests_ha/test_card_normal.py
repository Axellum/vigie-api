"""The Normal? page of the card (sketch D "le thermomètre du mois", chosen on 2026-11-29): a thermometer of the month from the
cold record of the station to its heat record, the normals, the day forecast, then the rain of the day against its record.

The page is drawn by Node outside a browser (``card_render.cjs``) with the answers recorded at Biarritz on 2026-11-22 (normals of
November: 15.4 / 7.9 °C; records of November: 27.8 °C on 2020-11-01, −5.7 °C on 1988-11-23, 74.6 mm in a day on 1967-11-05);
the forecast of the day is set by each test, labelled as such. The look at every width is checked by ``tools/card_demo_fit.py``.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import NORMALS, POINT, recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

HARNESS = Path(__file__).with_name("card_render.cjs")
NOON_MS = 1_795_353_120_000  # 2026-11-22 13:12 UTC, just after the read of Biarritz


def render(tmax: float | None, tmin: float | None, rain: float | None = 14.7, lang: str = "fr", width: int = 374, **normals: Any) -> str:
    """The Normal? page with a day forecast BUILT for the test (`tmax`, `tmin`, `rain`), the recorded normals changed by `normals`."""
    point = recorded(POINT)
    point["daily"][0].update({"tmax": tmax, "tmin": tmin, "rain_mm": rain})
    answer = copy.deepcopy(recorded(NORMALS))
    for key, value in normals.items():
        answer[key] = value
    data = {"point": point, "warnings": None, "earthquakes": None, "tides": None, "normals": answer}
    run = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": NOON_MS, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )  # fmt: skip
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)["normal"]


def test_the_thermometer_names_the_records_the_normals_and_the_day() -> None:
    words = text(render(15.3, 10.4))
    # Milder on average (+1.2 °C), mostly at night (+2.5 against −0.1): the rule of the card.
    assert "Plus doux que la normale" in words
    assert "Surtout la nuit : minimum 2,5° au-dessus de la normale" in words
    assert "Novembre, records et normales" in words and "station à 2,4 km" in words
    # Each mark of the thermometer, with the day of each record of November.
    assert "27,8° record de chaleur" in words and "1er nov. 2020" in words
    assert "-5,7° record de froid" in words
    assert "23 nov. 1988" in words
    assert "15,3° maximum du jour · −0,1°" in words and "10,4° minimum du jour · +2,5°" in words
    assert "15,4° normale du maximum" in words and "7,9° normale du minimum" in words
    # The rain of the day against the record of rain in one day of November.
    assert "Pluie du jour 14,7 mm" in words and "record 74,6 mm · 5 nov. 1967" in words
    assert "records depuis 1956" in words
    # Météo-France gives the records of a month, never of a day: the page never says "record du jour".
    assert "record du jour" not in words


def test_a_day_past_a_record_says_so_but_not_at_a_station_that_stopped() -> None:
    assert "Au-dessus du record de chaleur de novembre" in text(render(29.0, 12.0))
    assert "Sous le record de froid de novembre" in text(render(2.0, -7.0))
    stopped = copy.deepcopy(recorded(NORMALS)["station"]) | {"active": False}
    words = text(render(29.0, 12.0, station=stopped))
    assert "Au-dessus du record" not in words and "27,8° record de chaleur" in words


def test_near_the_normals_no_mostly_line_and_no_rain_without_a_forecast() -> None:
    words = text(render(15.9, 8.2, rain=None))
    assert "Proche des normales" in words and "Surtout" not in words
    assert "Pluie du jour" not in words


def test_in_english_and_on_a_wide_card() -> None:
    words = text(render(15.3, 10.4, lang="en", width=720))
    assert "Milder than normal" in words and "Mostly at night: minimum 2.5° above normal" in words
    assert "November records and normals" in words and "heat record" in words and "Nov 1, 2020" in words
    # Wide, the rain says the normal of the month, and the gusts and the wind measured stay on the right.
    assert "monthly normal 207 mm" in words and "Gusts, in km/h" in words


def test_without_records_the_page_still_shows_the_day_against_the_normals() -> None:
    words = text(render(15.3, 10.4, records={}))
    assert "Today, compared with" not in words and "Aujourd’hui, comparé à novembre" in words
    assert "record de chaleur" not in words and "15,4° normale du maximum" in words
