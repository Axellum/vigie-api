"""The sentences at the head of the Sea, Water & Soil and Map pages (2026-12-22): never more than the data they are made from.

The river is said over the two days of its readings, as its block does, and not as if it moved now; an old reading, a spot of
another hour and a value that is missing say nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_797_319_800
HOME = {"lat": 43.48, "lon": -1.56}
RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now)} * 1000;`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input, c = makeContext(i.lang, true, 412, { point: { coordinates: i.home, utc_offset_s: 3600 } }, { type: 'custom:vigie-card', _pages: PAGE_IDS });
  Object.assign(c, i.ctx);
  if (i.what === 'sea') { beachFrame = () => i.frame; return JSON.stringify(seaSentence(c)); }
  return JSON.stringify(i.what === 'water' ? waterSentence(c, i.water, i.soil) : mapSentence(c));
})()`, context));
"""


def say(what: str, *, lang: str = "fr", home: dict[str, float] | None = HOME, ctx: dict[str, Any] | None = None, **more: Any) -> str:
    run = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False,
                         input=json.dumps({"what": what, "lang": lang, "now": NOW, "home": home, "ctx": ctx or {}, **more}))  # fmt: skip
    assert run.returncode == 0, run.stderr
    return re.sub(r"<[^>]+>", "", json.loads(run.stdout)).replace("\xa0", " ").replace("&nbsp;", " ")


def river(*heights: float, observed: int = NOW - 900, trend: str | None = None) -> dict[str, Any]:
    r = {"code": "A", "river": "L’Adour", "observed_utc": observed, "trend": trend}
    series = [{"time_utc": NOW - 3600 * (len(heights) - i), "height_m": h} for i, h in enumerate(heights)]
    return {"status": "available", "rivers": [r], "main": {"code": "A", "series": series}}


@pytest.mark.parametrize(
    ("heights", "fr", "en"),
    [
        ((1, 2, 3, 2.5, 2, 1.5), "L’Adour a monté depuis avant-hier.", "L’Adour has risen since two days ago."),  # a flood going down
        ((1, 3, 1), "L’Adour est au niveau d’avant-hier.", "L’Adour is at its level of two days ago."),
        ((3, 1), "L’Adour a baissé depuis avant-hier.", "L’Adour has fallen since two days ago."),
    ],
)
def test_the_river_is_said_over_its_two_days(heights: tuple[float, ...], fr: str, en: str) -> None:
    assert say("water", water=river(*heights)) == fr
    assert say("water", water=river(*heights), lang="en") == en


def test_the_river_without_readings_or_too_old() -> None:
    assert say("water", water=river(trend="falling")) == "L’Adour baisse."
    assert say("water", water=river(trend=None)) == ""
    assert say("water", water=river(1, 3, observed=NOW - 4 * 3600)) == ""
    assert say("water", water=None) == ""


def test_the_soil_is_said_only_away_from_the_normal() -> None:
    assert say("water", water=river(3, 1), soil={"soil": ["very_dry", "orange"]}) == "L’Adour a baissé depuis avant-hier, sols très secs."
    assert say("water", water=None, soil={"soil": ["very_dry", "orange"]}, lang="en") == "Very dry soils."
    assert say("water", water=None, soil={"soil": ["normal", "vert"]}) == ""


def spots(*swells: float | None, at: int = NOW - 1200, far: bool = False) -> dict[str, Any]:
    return {"map": {"spots": [{"lat": HOME["lat"] + (1 if far else 0), "lon": HOME["lon"], "now": {"time_utc": at, "swell_m": s}} for s in swells]}}


def test_the_swell_of_the_beaches_near_the_place_at_this_hour() -> None:
    assert say("map", ctx=spots(0.9, 1.4, None)) == "Houle de 0,9 à 1,4 m sur les plages à moins de 20 km."
    assert say("map", ctx=spots(1.4), lang="en") == "Swell of 1.4 m at the beaches within 20 km."
    assert say("map", ctx=spots(0.0)) == "Mer plate sur les plages à moins de 20 km."


def test_the_map_says_nothing_it_does_not_know() -> None:
    assert say("map", ctx=spots(1.4, at=NOW - 10 * 3600)) == ""  # an answer kept while the instance no longer answers
    assert say("map", ctx=spots(1.4, far=True)) == say("map", ctx=spots(None)) == say("map", ctx=spots(1.4), home=None) == ""
    assert say("map", ctx={**spots(1.4), "mapDrawn": {"tide": True}}) == ""  # the tides have their own words
    assert say("map", ctx={**spots(1.4), "mapState": "loading"}) == ""


def test_the_sea_its_waves_and_the_next_tide() -> None:
    tides = {"activities": {"tide": {"extremes": [{"kind": "low", "time_utc": NOW - 600, "height_m": 1}, {"kind": "high", "time_utc": NOW + 3600, "height_m": 4}]}}}
    frame = {"B": tides, "H0": {"waves": {"height_m": 1.0}}, "O0": None}
    assert re.fullmatch(r"Mer peu agitée, vagues de 1 m, pleine mer à \d+ h \d+\.", say("sea", frame=frame))
    assert "high water" in say("sea", frame=frame, lang="en") or "high tide" in say("sea", frame=frame, lang="en")
    assert "vagues" not in say("sea", frame={**frame, "H0": None})
    # At an hour chosen ahead, the measure of now is not the sea of that hour.
    ahead = {"B": {"water": {"wave_height_m": 2.0}}, "H0": None, "O0": None}
    assert say("sea", frame=ahead, ctx={"future": True}) == "" and "2 m" in say("sea", frame=ahead)
    assert say("sea", frame={"none": "x"}) == ""
