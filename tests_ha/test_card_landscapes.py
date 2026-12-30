"""The landscapes of the Sea and Mountain pages (ADR 0144): what the card asks of the engine of the website, what it says of a drawing,
and when it opens and closes one. The engine is a stand-in here: the drawings themselves are looked at in a browser."""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_mountain import EVENING, STATIONS, station
from .test_card_season import text
from .test_card_surf_plage import NEAR, NOW, beach

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

# `made`: what the stand-in says of every place. Prints the page, what it asks of the engine and, for `life`, what the card did.
RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const node = () => ({ classList: { add() {} }, clientWidth: 320, parentNode: null, remove() { this.parentNode = null; }, append(x) { x.parentNode = this; } });
const context = { console: { ...console, warn() {} }, HTMLElement: class {}, customElements: { get: () => undefined, define: (tag, cls) => { context.defined[tag] = cls; } }, defined: {},
  document: { createElement: node }, node, matchMedia: () => ({ matches: false }) };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
vm.runInContext(`(async () => {
  const i = __input, log = [];
  const lib = { sceneOf: (site) => ({ site, credits: [], runs: false, made: true, ...i.known }),
    open: async (canvas, drawing, still, on) => { log.push('open ' + (drawing.site.name || drawing.site.id) + (still ? ' still' : '')); lib.on = on; if (i.breaks) throw new Error('no');
      return { show: (h) => log.push('show ' + h.t), close: () => log.push('close') }; } };
  if (i.known) for (const kind of ['beach', 'mountain']) { landLibs[kind] = lib; landLoads[kind] = Promise.resolve(lib); }
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS, stations: i.stations, beaches: i.spot ? [i.spot.id] : [], _beach: 0 };
  const c = makeContext(i.lang || 'fr', true, i.width || 392, { point: i.home || null, warnings: null, tides: null, normals: null, spot: null, activities: null }, config);
  if (i.mountain) { c.mountain = i.mountain; c.mtnTime = i.time ?? null; }
  if (i.beach) { c.beach = i.beach; c.spots = [i.spot]; c.keptReady = false; c.seaTab = i.tab || 'plage'; c.seaTime = i.time ?? null; }
  const page = i.beach ? pageMarine(c) : pageMountain(c), out = { page, land: c.land || null, later: c.mountainView ? c.mountainView.view(3).scene ?? null : null };
  if (i.life) {
    const Card = defined['vigie-card'], card = Object.create(Card.prototype), wait = () => new Promise((r) => setImmediate(r));
    let box = node();
    card.shadowRoot = { querySelector: (s) => (s === '.lsc-art' ? box : null) };
    card._config = { ...config, animations: i.animations }; card._renderSoon = () => {};
    const land = c.land, later = { ...land, hour: { ...land.hour, t: land.hour.t + 3600 } }, other = { ...land, site: { ...land.site, name: 'Other', id: 'other' } };
    const steps = {
      draw: () => card._landscape(land), later: () => card._landscape(later), other: () => card._landscape(other), none: () => card._landscape(null),
      again: () => { box = node(); card._landscape(land); log.push('there ' + (card._land.canvas.parentNode === box)); },
      unknown: () => card._landscape({ ...land, hour: null }), slow: () => lib.on.slow(), gone: () => { card._offScreen = true; card._landscape(land); },
    };
    for (const step of i.life) { if (step === 'wait') { for (let k = 0; k < 6; k++) await wait(); } else steps[step](); }
    out.log = log;
  }
  return JSON.stringify(out);
})()`, Object.assign(context, { setImmediate })).then((s) => process.stdout.write(s));
"""


def render(now: float, **given: Any) -> dict[str, Any]:
    result = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps({"now_ms": now * 1000, **given}), capture_output=True,
                            text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def sea(data: dict[str, Any] | None = None, **given: Any) -> dict[str, Any]:
    return render(NOW, beach=data or beach(), spot=NEAR, **given)


def mountain(answer: dict[str, Any], **given: Any) -> dict[str, Any]:
    return render(EVENING, mountain=answer, stations=[STATIONS[0]], **given)


AREA = {"id": "ski-la-clusaz-74f9", "name": "La Clusaz", "country": "FR", "lat": 45.89, "lon": 6.44, "foot_m": 1350, "top_m": 2400}


def test_the_beach_is_drawn_at_the_hour_chosen_with_its_own_weather_and_waves() -> None:
    data = beach()
    now = sea(data)["land"]
    assert now["kind"] == "beach" and now["site"]["name"] == data["spot"]["name"] and now["site"]["bathing"] == (data["bathing"] or {}).get("id")
    assert now["hour"]["t"] == NOW // 600 * 600  # painted again every ten minutes, not at each drawing of the page
    hours = data["forecast"]["hours"]
    later = next(h for h in hours if h["time_utc"] > NOW + 3 * 3600)
    asked = sea(data, time=later["time_utc"])["land"]["hour"]
    assert (asked["t"], asked["waveM"], asked["periodS"]) == (later["time_utc"] + 1800, later["waves"]["height_m"], later["waves"]["period_s"])
    air = next(h for h in data["weather"]["hourly"] if h["time_utc"] == later["time_utc"])
    assert (asked["code"], asked["mm"]) == (air["weather_code"], air["precipitation_mm"])


def test_nothing_is_made_up_for_a_beach_without_its_waves_or_its_sky() -> None:
    data = copy.deepcopy(beach())
    data["water"] = None
    data["outlook"] = None
    for hour in data["forecast"]["hours"]:
        hour["waves"] = None
    out = sea(data, known={})
    assert out["land"]["hour"]["waveM"] is None and "Vagues inconnues" in text(out["page"]) and "eau" not in text(out["page"].split('class="lsc-t"')[1].split("mc-time")[0])
    data = copy.deepcopy(beach())
    data["weather"] = None
    out = sea(data, known={})
    assert out["land"]["hour"] is None and 'class="lsc seul"' in out["page"] and "Ciel inconnu" in text(out["page"]) and "lsc-art" not in out["page"] and "illustration" not in out["page"]  # no drawing: the words alone


def test_a_landscape_made_up_is_called_an_illustration_and_a_real_one_names_whose_ground_it_is() -> None:
    assert "illustration" not in text(sea()["page"])  # before the engine is there, nothing is said of the drawing
    assert text(sea(known={})["page"]).count("illustration") == 1
    real = sea(known={"made": False, "credits": ["IGN", "NASA SRTM"]})["page"]
    assert "illustration" not in real and "NASA SRTM" in text(real.split('class="pied"')[1])
    runs = mountain({**station(), "landscape_area": AREA}, known={"made": False, "runs": True, "credits": ["IGN"]})["page"]
    assert 'href="https://www.openstreetmap.org/copyright"' in runs and "IGN" in text(runs.split('class="pied"')[1])


def test_the_mountain_is_its_area_with_the_weather_of_both_ends_and_the_foot_of_the_snow() -> None:
    answer = {**station(), "landscape_area": AREA,
              "snow": {"status": "available", "levels": [{"elevation_m": m, "depth_cm": d} for m, d in ((2400, 90), (1350, 0), (1800, 12))]}}
    land = mountain(answer)["land"]
    assert land["site"] == {"id": AREA["id"], "country": "FR", "lat": 45.89, "lon": 6.44, "footM": 1350, "topM": 2400}
    hour = land["hour"]
    assert hour["snowFromM"] == 1800 and hour["top"]["tempC"] < hour["foot"]["tempC"]
    assert "inconnue" not in text(mountain(answer)["page"].split('class="lsc"')[1].split("mtn-sec")[0])


def test_the_snow_not_known_is_said_and_a_mountain_abroad_has_no_landscape() -> None:
    out = mountain({**station(), "landscape_area": AREA, "snow": None})
    assert out["land"]["hour"]["snowFromM"] is None and text(out["page"]).count("Neige au sol inconnue") == 1
    abroad = mountain({**station(), "landscape_area": {**AREA, "country": "CH"}})
    assert abroad["land"] is None and 'class="lsc"' not in abroad["page"] and 'class="mth"' in abroad["page"]


def test_the_water_measured_now_is_said_so_at_another_hour() -> None:
    hour = next(h for h in beach()["forecast"]["hours"] if h["time_utc"] > NOW + 3 * 3600)["time_utc"]
    assert "eau 16°" in text(sea()["page"]) and "eau actuelle 16°" in text(sea(time=hour)["page"])


def test_a_station_without_an_area_is_french_only_when_every_area_around_is() -> None:
    near = [{"id": "a", "name": "A", "country": "FR"}, {"id": "b", "name": "B", "country": "IT"}]
    assert mountain({**station(), "nearby": near[:1]})["land"]["site"]["country"] == "FR"
    assert mountain({**station(), "nearby": near})["land"] is None and mountain(station())["land"] is None


def test_the_snow_known_is_drawn_without_the_altitude_of_the_base() -> None:
    snow = {"status": "available", "levels": [{"elevation_m": 2400, "depth_cm": 90}, {"elevation_m": 1350, "depth_cm": 40}]}
    land = render(EVENING, mountain={**station(), "landscape_area": AREA, "snow": snow}, stations=[{**STATIONS[0], "base_m": None}])["land"]
    assert land["site"]["footM"] == 1350 and land["hour"]["snowFromM"] == 1350


def test_another_hour_gets_its_frame_when_its_sky_is_known() -> None:
    answer = {**station(), "landscape_area": AREA}
    for end in ("top", "base"):
        answer[end]["current"]["weather_code"] = None
        answer[end]["hourly"][0]["weather_code"] = None
    out = mountain(answer, known={})
    # The frame stays, for the ribbon under it not to jump; what is said of the drawing comes with the drawing.
    assert out["land"]["hour"] is None and "lsc-art" in out["page"] and "Ciel inconnu" in out["page"] and "illustration" not in out["page"]
    assert "Ciel inconnu" not in out["later"] and "illustration" in out["later"]


def test_a_landscape_is_opened_once_and_follows_the_page() -> None:
    log = sea(known={}, life=["draw", "wait", "later", "again", "wait", "other", "wait", "none"])["log"]
    name, t = beach()["spot"]["name"], NOW // 600 * 600
    assert log == [f"open {name}", f"show {t}", f"show {t + 3600}", f"show {t}", "there true", "close", "open Other", f"show {t}", "close"]


def test_a_page_left_while_its_landscape_loads_closes_it() -> None:
    assert sea(known={}, life=["draw", "none", "wait"])["log"] == []
    assert sea(known={}, life=["draw", "wait", "gone"])["log"][-1] == "close"
    assert sea(known={}, life=["draw", "wait", "unknown"])["log"][-1] == "close"


def test_nothing_moves_for_who_asked_for_it_nor_on_a_screen_that_does_not_keep_up() -> None:
    name = beach()["spot"]["name"]
    assert sea(known={}, animations="none", life=["draw", "wait"])["log"][0] == f"open {name} still"
    log = sea(known={}, life=["draw", "wait", "slow", "wait", "other", "wait"])["log"]
    assert [line for line in log if line.startswith("open")] == [f"open {name}", f"open {name} still", "open Other still"]


def test_a_landscape_that_cannot_be_drawn_is_not_asked_again_at_each_drawing() -> None:
    log = sea(known={}, breaks=True, life=["draw", "wait", "draw", "wait"])["log"]
    assert len(log) == 1
