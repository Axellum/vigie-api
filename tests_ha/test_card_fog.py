"""The line of a measured fog under "now" on the home page (`measured_fog` of the point, ADR 0123): there only while a near station
measures fog and its measure is recent, with its distance and its hour; the icon and the words of now do not follow it."""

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
CHAMONIX = recorded("point_chamonix_2026-11-22.json")
NOW = 1_795_413_600  # 2026-11-23 06:00 UTC, 7 h at the place
# Made up for the test: no station measured this fog.
FOG = {"status": "fog", "distance_km": 7.6, "visibility_m": 300, "measured_utc": NOW - 24 * 60, "stale": False, "max_age_minutes": 30}


def home(fog: Any, *, lang: str = "fr", width: int = 374, squeeze: int = 0, ctx: dict[str, Any] | None = None, config: dict[str, Any] | None = None) -> str:
    point: dict[str, Any] = copy.deepcopy(CHAMONIX)
    if fog is not None:
        point["measured_fog"] = fog
    data = {"point": point, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}
    result = subprocess.run(
        ["node", str(HARNESS), str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": NOW * 1000, "data": data, "squeeze": squeeze, "ctx": ctx, "config": config or {}}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["home"]


def lines(html: str) -> list[str]:
    return [text(line).replace("\xa0", " ") for line in re.findall(r'<div class="brume-l"[^>]*>(.*?)</div>', html)]


def test_it_says_the_distance_and_the_hour_of_the_measure() -> None:
    assert lines(home(FOG)) == ["Brouillard mesuré à 8 km, à 6 h 36"]
    assert lines(home(FOG, lang="en")) == ["Fog measured 8 km away, at 06:36"]


def test_a_station_at_the_place_is_less_than_one_km_away() -> None:
    near = {**FOG, "distance_km": 0.4}
    assert lines(home(near)) == ["Brouillard mesuré à moins de 1 km, à 6 h 36"]
    assert lines(home(near, lang="en")) == ["Fog measured less than 1 km away, at 06:36"]


@pytest.mark.parametrize("status", ["no_fog", "precipitation", "no_measure", "unavailable", None])
def test_any_other_status_shows_nothing(status: str | None) -> None:
    assert lines(home({**FOG, "status": status})) == []


def test_an_instance_without_the_field_shows_nothing() -> None:
    assert lines(home(None)) == []


@pytest.mark.parametrize("missing", ["measured_utc", "max_age_minutes", "distance_km"])
def test_a_measure_without_its_hour_its_limit_or_its_distance_shows_nothing(missing: str) -> None:
    assert lines(home({**FOG, missing: None})) == []


@pytest.mark.parametrize(("age_s", "shown"), [(1800, True), (1801, False), (-300, True), (-301, False)])
def test_only_a_recent_measure_is_said(age_s: int, shown: bool) -> None:
    assert bool(lines(home({**FOG, "measured_utc": NOW - age_s}))) is shown


def test_the_icon_and_the_words_of_now_do_not_follow_it() -> None:
    with_fog, without = home(FOG), home(None)

    def bare(html: str) -> str:  # the identifiers of the drawings are drawn at random
        return re.sub(r'(id="|#)[\w-]+', r"\1", re.sub(r'<div>(<div class="now.*?)<div class="brume-l"[^>]*>.*?</div></div>', r"\1", html))

    assert with_fog != without and bare(with_fog) == bare(without)


@pytest.mark.parametrize(("width", "ctx"), [(300, None), (374, {"nowLess": 1}), (560, None), (900, None)])
def test_it_is_there_once_in_every_layout_of_now(width: int, ctx: dict[str, Any] | None) -> None:
    assert len(lines(home(FOG, width=width, ctx=ctx))) == 1


def test_a_wide_card_keeps_two_cells_beside_each_other() -> None:
    # The line was a cell of its own: it took the place of the rain, which went under now.
    assert re.search(r'<div class="duo"[^>]*><div><div class="now"', home(FOG, width=900))


def test_it_goes_with_the_block_of_now() -> None:
    assert lines(home(FOG, config={"home_blocks": ["hours", "days"]})) == []


def test_the_gauges_under_now_stay_a_block_of_the_page() -> None:
    # In the same box as the line they touched now: the room between the blocks of the page is that of its column.
    assert re.search(r'<div class="brume-l"[^>]*>[^<]*</div></div><div class="jauges quatre"', home(FOG, ctx={"nowLess": 1}))


def test_the_band_of_the_sky_leaves_its_place_on_the_fullest_page_only() -> None:
    def band(fog: Any, squeeze: int) -> bool:
        return SUNRISE in home(fog, squeeze=squeeze, ctx={"snugFrom": 60})

    SUNRISE = "\u2191"  # the arrow of the sunrise, in that band alone
    assert band(FOG, 0) and band(None, 400) and not band(FOG, 400)


def test_an_open_card_drops_the_line_once_its_measure_is_too_old() -> None:
    script = """
    const fs = require('fs'), vm = require('vm');
    const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: (t, k) => { if (t === 'vigie-card') context.Card = k; } } };
    context.window = context; vm.createContext(context);
    vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context);
    const drawn = [0, 1].map((late) => {
      let n = 0; vm.runInContext(`Date.now = () => ${(1000 + late) * 1000}`, context);
      const root = { querySelector: (q) => (q.startsWith('.brume-l') ? { dataset: { until: '1000' } } : null) };
      context.Card.prototype._clockSync.call({ shadowRoot: root, _render: () => { n += 1; } });
      return n;
    });
    console.log(JSON.stringify(drawn));
    """
    result = subprocess.run(["node", "-e", script, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [0, 1]
