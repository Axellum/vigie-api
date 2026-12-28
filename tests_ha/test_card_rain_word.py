"""What the card says of the rain of an hour and of a day: the rule and the cases it shares with the API, the website and the Android app.

"Dry" asks for hardly any water and less than one chance in two of rain, else the chance speaks alone; the rain the radar sees now
goes before a dry forecast.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_day import NOW, answer, day, rain, sentence
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

CASES = json.loads((Path(__file__).parent / "rain-word.json").read_text(encoding="utf-8"))
RUNNER = r"""
const fs = require('fs'), vm = require('vm'), context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
context.__c = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(vm.runInContext(`JSON.stringify({
  hours: __c.hours.map((x) => hourRain(x.mm, x.chancePct, x.radarWet)), days: __c.days.map((x) => dayRain(x.mm, x.chancePct)) })`, context));
"""


def test_the_card_says_the_word_of_the_shared_cases() -> None:
    run = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False, input=json.dumps(CASES))
    assert run.returncode == 0, run.stderr
    said = json.loads(run.stdout)
    for part in ("hours", "days"):
        assert {c["name"]: w for c, w in zip(CASES[part], said[part], strict=True)} == {c["name"]: c["word"] for c in CASES[part]}


def radar(wet: bool = True, age: int = 300) -> dict[str, Any]:
    return {"start_utc": NOW - NOW % 300, "interval_minutes": 5, "rate_5m_mm_h": [0.0] * 12, "wet_now": wet, "wet_now_source": "radar",
            "radar_utc": NOW - age, "radar_mm_h": 1.0}  # fmt: skip


def reading(out: dict[str, Any], i: int = 0) -> str:
    return text(out["hours"][i]["read"]).replace("\u00a0", " ")


def test_the_hour_in_progress_says_it_rains_when_the_radar_sees_it() -> None:
    wet = answer(rain_nowcast=radar(), current={"temp_c": 9.0, "weather_code": 61})
    out = day(wet, at=(0, 1))
    assert "il pleut" in reading(out) and "vu par le radar" in reading(out) and "Pluie faible" in reading(out) and "sec" not in reading(out)
    assert "sec" in reading(out, 1) and "chance 10 %" in reading(out, 1)  # the next hour keeps its forecast
    assert ">sec</text>" not in out["hours"][0]["ribbon"]
    snow = day(answer(rain_nowcast=radar(), current={"temp_c": 0.0, "weather_code": 71}), at=(0,))
    assert "il neige" in reading(snow)
    old = day(answer(rain_nowcast=radar(age=1500), current={"temp_c": 9.0, "weather_code": 61}), at=(0,))
    assert "il pleut" not in reading(old)  # an image over 20 minutes old says nothing of now
    flakes = answer(rain_nowcast=radar(), current={"temp_c": 0.0, "weather_code": 61})
    flakes["short_term"] = {"interval_minutes": 15, "steps": [{"time_utc": NOW - NOW % 900 + 900, "precipitation": "snow", "precipitation_mm": 0.2}]}
    out = day(flakes, at=(0,))
    assert "Il neige" in sentence(out) and "il neige" in reading(out)  # the hour and the sentence say the same
    more = day(rain(wet, 0, {15: 1.2}), at=(0,))
    assert "1,2 mm" in reading(more) and "il pleut" not in reading(more)


SLOTS = RUNNER.split("process.stdout")[0] + r"""
process.stdout.write(vm.runInContext(`JSON.stringify(hourSlots({ now: __c.now, offset: 0, point: __c.point, config: {} }, 400).slots.slice(0, 2).map((s) => s.kind))`, context));
"""


def drawn(mm: float = 0.0, code: int = 61, age: int = 300, wet: bool = True, forecast: int = 3) -> list[str]:
    """The drawings of the hour in progress and of the next one on the home page, both forecast overcast."""
    first = NOW - NOW % 3600
    hourly = [{"time_utc": first + i * 3600, "temp_c": 9.0, "weather_code": 3 if i else forecast, "is_day": True, "precipitation_mm": 0.0 if i else mm} for i in range(6)]
    point = {"current": {"temp_c": 9.0, "weather_code": code}, "rain_nowcast": radar(wet, age), "hourly": hourly}
    run = subprocess.run(["node", "-e", SLOTS, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False, input=json.dumps({"now": NOW, "point": point}))
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_hour_in_progress_of_the_home_page_is_drawn_with_the_rain_the_radar_sees() -> None:
    assert drawn() == ["pluie", "couvert"]
    assert drawn(code=73) == ["neige", "couvert"]
    assert drawn(forecast=95) == ["orage", "couvert"]  # a storm forecast in the hour is kept
    assert drawn(mm=0.4) == ["pluie", "couvert"]  # an amount under a sky without rain: as on the page of the day
    for dry in (drawn(code=3), drawn(age=1500), drawn(wet=False)):
        assert dry == ["couvert", "couvert"]


def test_the_snow_of_an_old_answer_is_not_that_of_a_rain_of_the_evening() -> None:
    def said(age: int, code: int = 3) -> str:
        point = rain(answer(server_utc=NOW - age, current={"temp_c": 0.0, "weather_code": 73}), 0, {18: 1.0}, code=code)
        point["hourly"][1]["precipitation_probability_pct"] = 60
        return sentence(day(point)).replace("\u00a0", " ")

    assert said(300) == "Neige."
    assert said(4000) == "Sec jusqu’à 16 h, puis pluie possible (60 %), pluie vers 18 h."
    assert said(4000, code=73) == "Sec jusqu’à 16 h, puis pluie possible (60 %), neige vers 18 h."  # the hour has its own kind


def test_a_likely_hour_and_a_likely_day_are_not_said_dry() -> None:
    point = answer()
    point["hourly"][2]["precipitation_probability_pct"] = 60
    hour = day(point, at=(2,))
    assert "60 %" in reading(hour) and "chance de pluie" in reading(hour) and "sec" not in reading(hour)
    assert ">sec</text>" not in hour["hours"][0]["ribbon"] and ">sec</text>" in day(at=(0,))["hours"][0]["ribbon"]
    point = answer()
    point["daily"][0]["rain_probability_pct"] = 98  # the likely part of today can be over: its hours left say it
    assert ">sec</text>" in day(point, at=(0,))["hours"][0]["ribbon"]
    point = answer()
    point["daily"][2]["rain_probability_pct"] = 98
    out = day(point, asked="2026-12-24", at=(12,))
    assert sentence(out).replace("\u00a0", " ") == "Chance de pluie 98 %, de 5° à 10°."
    assert ">sec</text>" not in out["hours"][0]["ribbon"]


@pytest.mark.parametrize(("fields", "said"), [
    ({"rain_mm": 1.0, "code": 51}, "Bruine faible, 1 mm, de 5° à 10°, rafales à 80 km/h vers 12 h."),
    ({"rain_mm": 1.0, "code": 71}, "Neige faible, de 5° à 10°, rafales à 80 km/h vers 12 h."),
    ({"rain_mm": 0.3, "code": 3, "snowfall_cm": 2.0}, "Neige, de 5° à 10°, rafales à 80 km/h vers 12 h."),
])  # fmt: skip
def test_a_day_with_rain_or_snow_that_wets_no_hour_is_not_said_dry(fields: dict[str, Any], said: str) -> None:
    point = rain(answer(), 2, {}, gust={12: 80.0})
    point["daily"][2].update(fields)
    out = day(point, asked="2026-12-24", at=(12,))
    assert sentence(out).replace("\u00a0", " ") == said
    assert ">sec</text>" not in out["hours"][0]["ribbon"]


@pytest.mark.parametrize("style", ["clouds", "classic", "sky"])
def test_the_tile_of_a_likely_day_gives_its_chance_in_the_place_of_dry(style: str) -> None:
    point = answer()
    point["daily"][2].update(rain_probability_pct=98, rain_mm=0.4)
    config = {"forecast_style": style, "days_style": style}
    said, before = (text(day(p, config=config)["home"]).replace("\u00a0", " ") for p in (point, answer()))
    assert said.count("98 %") == before.count("98 %") + 1
    assert said.count("sec") == before.count("sec") - 1
