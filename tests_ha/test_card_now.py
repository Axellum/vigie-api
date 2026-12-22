"""Day or night in "now", at the head of the home page and in the first hour of its strip: the sun at this minute, not at the start of the hour.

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


def home(minute: int, *, lang: str = "fr", place: bool = True) -> str:
    """The home page at 6 h `minute` UTC, under a clear sky now and in every hour, its strip of hours in the classic style."""
    point: dict[str, Any] = copy.deepcopy(CHAMONIX)
    point["current"]["weather_code"] = 0
    for hour in point["hourly"]:
        hour["weather_code"] = 0
    if not place:
        point["coordinates"] = None
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": 374, "now_ms": SIX_MS + minute * 60_000, "data": data, "config": {"forecast_style": "classic"}}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def now(minute: int, **how: Any) -> str:
    """What "now" says."""
    label = re.search(r'<b class="wx"[^>]*>(.*?)</b>', home(minute, **how))
    assert label
    return text(label[1])


def test_the_hour_recorded_starts_at_night() -> None:
    hour = next(h for h in CHAMONIX["hourly"] if h["time_utc"] == SIX_MS // 1000)
    assert hour["is_day"] is False  # else the tests below would prove nothing


def test_the_night_ends_at_the_sunrise_not_at_the_end_of_its_hour() -> None:
    assert now(20) == "Nuit claire" and now(20, lang="en") == "Clear night"
    assert now(55) == "Ciel clair" and "night" not in now(55, lang="en").lower()


def test_the_strip_of_the_hours_says_the_same_as_now_beside_it() -> None:
    # Its first column is the hour in progress, named by its minute ("7 h 55"): a moon there under "Clear sky" contradicted it.
    def skies(minute: int) -> list[str]:
        columns = re.findall(r'<div class="kc kce">(<svg.*?</svg>)', home(minute))
        return [re.sub(r'(id="|#)[\w-]+', r"\1", icon) for icon in columns[:3]]

    before, after = skies(20), skies(55)
    assert before[0] != before[1] == before[2]  # the night, then the day
    assert after[0] == after[1] == after[2] == before[1]


def test_without_a_place_the_hour_says_it() -> None:
    assert now(55, place=False) == "Nuit claire"
