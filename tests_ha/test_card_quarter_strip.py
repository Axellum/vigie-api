"""The strip of AROME-PI's quarter hours under the rain tile of the home page (sketch B of 2026-11-29).

A bar per quarter hour of the six hours, the hours under it, the end and the amount of the whole over it; only when AROME-PI sees
rain or snow in them, and it opens the Details page. When the home page would not fit the card (``c.squeeze``, what the card
measured over its height), it leaves out its line of words, then itself. The answer is the one recorded at Biarritz on
2026-11-22, its quarter hours replaced by the made-up steps of each case. Drawn by Node outside a browser (``card_render.cjs``).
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
from .test_card_season import HARNESS, text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_795_378_800  # 2026-11-22 20:20 UTC (21:20 in Biarritz)
QUARTER = NOW - NOW % 900  # 20:15 UTC


def steps(rain: list[float], kinds: dict[int, str] | None = None) -> list[dict[str, Any]]:
    """Quarter hours from the one in progress, with their amounts (mm) and, where given, their kind (else rain when wet)."""
    kinds = kinds or {}
    return [
        {"time_utc": QUARTER + i * 900, "wind_gust_kmh": 30, "precipitation": kinds.get(i, "rain" if mm >= 0.05 else "none"), "rain_mm": mm}
        for i, mm in enumerate(rain)
    ]


def render(quarters: list[dict[str, Any]], squeeze: int = 0, width: int = 374) -> str:
    point = copy.deepcopy(recorded("point_biarritz_2026-11-22.json"))
    point["short_term"]["steps"] = quarters
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": "fr", "width": width, "now_ms": NOW * 1000, "data": data, "squeeze": squeeze}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def strip(home: str) -> str:
    found = re.search(r'<button class="q6".*?</button>', home)
    return found.group(0) if found else ""


WET = [0.0, 0.0, 0.2, 0.4, 0.1] + [0.0] * 15  # rain from 20:45 to 21:30 UTC, 0.7 mm, then dry to the six hours


def test_a_bar_per_quarter_hour_and_the_amount_of_the_whole() -> None:
    s = strip(render(steps(WET)))
    assert s, "no strip under the rain tile"
    assert s.count("<i ") == 20
    assert 'data-go="details"' in s
    assert "Jusqu’à 2 h 15 · par quart d’heure" in text(s)  # the end of the last quarter hour, in Biarritz's time
    assert "0,7 mm en tout" in text(s)
    assert "21 h 15" in text(s)  # the first quarter hour, under the bars


def test_the_quarter_hour_already_over_is_left_out() -> None:
    s = strip(render(steps([0.3, *WET])))
    assert s.count("<i ") == 21  # 21 steps from 20:15 UTC: the one of 20:15 is still in progress at 20:20, none is over
    s = strip(render([{**x, "time_utc": x["time_utc"] - 900} for x in steps([0.3, *WET])]))
    assert s.count("<i ") == 20  # the same steps a quarter hour earlier: the first, 20:00 to 20:15, is over
    assert strip(render(steps(WET * 2))).count("<i ") == 24  # six hours at most


def test_snow_alone_is_shown_even_without_an_amount() -> None:
    s = strip(render(steps([0.0] * 20, kinds={6: "snow", 7: "snow"})))
    assert s and "en tout" not in text(s)


def test_dry_quarter_hours_draw_no_strip() -> None:
    assert strip(render(steps([0.0, 0.01, 0.02] + [0.0] * 17))) == ""


def test_too_few_quarter_hours_draw_no_strip() -> None:
    assert strip(render(steps([0.3, 0.3, 0.0]))) == ""


def test_a_tight_home_page_drops_the_words_then_the_strip() -> None:
    """``squeeze`` px over: 78 are taken from the curves, 16 from the gusts of the days, then 16 from the words of the strip."""
    full = strip(render(steps(WET), squeeze=80))
    assert "par quart d’heure" in text(full)
    compact = strip(render(steps(WET), squeeze=100))
    assert compact and "par quart d’heure" not in text(compact) and compact.count("<i ") == 20
    assert strip(render(steps(WET), squeeze=120)) == ""


def test_a_wide_card_puts_it_under_the_tile_in_its_column() -> None:
    home = render(steps(WET), width=720)
    s = strip(home)
    assert s and "par quart d’heure" in text(s)
    assert home.index('class="tuile"') < home.index('class="q6"')
