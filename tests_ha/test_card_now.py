"""Day or night in "now", the moment at the head of the home page: the sun at this minute, not at the start of the hour.

"Clear night" and a moon stayed at 8:30 for a sun up since 8:07 (Chamonix, seen on 2026-12-22): the answer's hour says `is_day` as at
its start. The place is the one recorded at Chamonix on 2026-11-22, whose sun rises on the 23rd at 6:46 UTC; its hour of 6:00 says night.
"""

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
SIX_MS = 1_795_413_600_000  # 2026-11-23 06:00 UTC
CHAMONIX = recorded("point_chamonix_2026-11-22.json")


def now(minute: int, *, lang: str = "fr", place: bool = True) -> str:
    """What "now" says at 6 h `minute` UTC, under a clear sky."""
    point: dict[str, Any] = copy.deepcopy(CHAMONIX)
    point["current"]["weather_code"] = 0
    if not place:
        point["coordinates"] = None
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": 374, "now_ms": SIX_MS + minute * 60_000, "data": data}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    label = re.search(r'<b class="wx"[^>]*>(.*?)</b>', json.loads(result.stdout)["home"])
    assert label
    return text(label[1])


def test_the_hour_recorded_starts_at_night() -> None:
    hour = next(h for h in CHAMONIX["hourly"] if h["time_utc"] == SIX_MS // 1000)
    assert hour["is_day"] is False  # else the tests below would prove nothing


def test_the_night_ends_at_the_sunrise_not_at_the_end_of_its_hour() -> None:
    assert now(20) == "Nuit claire" and now(20, lang="en") == "Clear night"
    assert now(55) == "Ciel clair" and "night" not in now(55, lang="en").lower()


def test_without_a_place_the_hour_says_it() -> None:
    assert now(55, place=False) == "Nuit claire"
