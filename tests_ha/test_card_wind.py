"""The wind on the card's Map page (the website's two wind layers, vigie-web ``windField.ts``, ``windFlow.ts``, ``wind.ts``): the
layers' menu and the legend under the map, the grids of the forecast wind read from their images and the wind at a point, the
trails made, stopped and taken away with the page, the badges of the wind measured and their sheet.

The grids are what the integration gives of a real answer of ``/v1/wind/field`` (``windfield_2026-11-28.json``), the badges what it
makes of the real stations and buoys (``stationwind_biarritz_2026-11-22.json``, ``seabuoys_2026-11-28.json``). The page is drawn by
Node outside a browser: MapLibre is a fake map whose pixels are degrees, the trails a fake that says when it runs."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE
from custom_components.vigie.map_weather import IMAGE_URL, field_level, wind_buoy, wind_station

from .conftest import recorded
from .test_card_map import render
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

FIELD = recorded("windfield_2026-11-28.json")
NOW = FIELD["valid_utc"] + 600  # 2026-11-28 at 16:10 UTC: the forecast of 16 UTC is the hour's
LEVELS = []
for raw in FIELD["levels"]:
    level = field_level(raw)
    assert level is not None
    stamp = level.pop("stamp")
    LEVELS.append({**level, "image": IMAGE_URL.format(entry_id="e1", level=level["id"], stamp=stamp)})
ANSWER = {"language": "fr", "status": "ok", "valid_utc": FIELD["valid_utc"], "stale": False, "levels": LEVELS, "attribution": FIELD["attribution"]}
STATIONS = [wind_station(s) for s in recorded("stationwind_biarritz_2026-11-22.json")["stations"]]
BUOYS = [b for b in map(wind_buoy, recorded("seabuoys_2026-11-28.json")["buoys"]) if b]
CAPBRETON = next(p for p in STATIONS if p and p["name"] == "CAPBRETON")
GASCOGNE = next(p for p in BUOYS if p["name"] == "Gascogne")
PARIS = {"utc_offset_s": 3600}  # the clock of the place of the card, not the machine's (CI runs in UTC)


def run(script: str, data: dict[str, Any]) -> Any:
    """Run ``script`` (an async function body, ``i`` its input) in the card's context, at ``i.now_ms``, with a document."""
    runner = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, setTimeout, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} },
  document: { hidden: false }, Float32Array, Uint8ClampedArray, atob };
context.window = context;
vm.createContext(context);
vm.runInContext(`var __now = ${Number(input.now_ms)}; Date.now = () => __now;`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
Promise.resolve(vm.runInContext(`(async (i) => {` + process.argv[2] + `})(__input)`, context)).then((out) => process.stdout.write(JSON.stringify(out)));
"""
    result = subprocess.run(["node", "-e", runner, str(CARD_FILE), script], input=json.dumps({"now_ms": NOW * 1000, **data}),
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_menu_offers_the_two_winds_off_at_first() -> None:
    page = render(extra={"mapMenu": True})["page"]
    items = re.findall(r'aria-checked="(true|false)" data-layer="([a-z]+)"', page)
    assert items == [("true", "towns"), ("false", "flow"), ("false", "wind"), ("false", "tide"), ("false", "radar")]
    assert "Vent prévu (animé)" in text(page) and "Vent mesuré" in text(page)
    assert "carte-legend" not in page  # nothing under the map while both are off
    page = render(extra={"mapMenu": True, "flowOff": True, "windOff": True})["page"]  # an integration without them
    assert re.findall(r'data-layer="([a-z]+)"', page) == ["towns", "tide", "radar"]


def test_the_legend_under_the_map() -> None:
    on = {"towns": True, "flow": True, "wind": True}
    legend = lambda **extra: text(render(point=PARIS, extra={"mapLayers": on, **extra})["page"]).split("Données")[0]  # noqa: E731
    words = legend(flow={"status": "ok", "valid": FIELD["valid_utc"], "stale": False}, wind={"status": "ok", "count": 4, "measured": NOW - 300})
    # The hour of the forecast and its two inks; the time of the newest measure and the seven colours of a badge.
    assert words.endswith("Vent prévu pour 17 h 39 km/h et plus 62 km/h et plus Vent mesuré à 17 h 05 <20 20–29 29–39 39–50 50–62 62–75 75+ km/h ")
    words = legend(flow={"status": "ok", "valid": FIELD["valid_utc"], "stale": True}, wind={"status": "ok", "count": 0, "measured": None})
    assert "Vent prévu pour 17 h (le suivant n’est pas encore lu)" in words and "Aucune mesure de vent dans cette zone." in words
    assert "Chargement du vent prévu… Chargement du vent…" in legend(flow={"status": "loading"}, wind={"status": "loading"})
    assert "Le vent prévu n’a pas pu être chargé. Le vent n’a pas pu être chargé." in legend(flow={"status": "failed"}, wind={"status": "failed"})
    assert "Le vent prévu n’est pas disponible pour le moment." in legend(flow={"status": "off"}, wind={"status": "loading"})
    english = text(render(point=PARIS, lang="en", extra={"mapLayers": on, "flow": {"status": "ok", "valid": FIELD["valid_utc"]}, "wind": {"status": "ok", "count": 1, "measured": NOW}})["page"])
    assert "Forecast wind for 17:00 39 km/h and more 62 km/h and more Wind measured at 17:10 <20 20–29" in english


GRIDS = r"""
  const level = (id, bbox, width, height, step, scale, more = {}) => ({ id, bbox, width, height, step_deg: step, scale_ms: scale, image: id, ...more });
  // A world of 2 x 2 nodes 1 degree apart, all of east 10 m/s; a finer grid over it (21 x 21 nodes 0.05° apart, its edge fading
  // over 0.4°), north 5 m/s, its south-east node without a value. A byte of 128 is a wind of almost nothing.
  const px = (w, h, f) => { const a = new Uint8ClampedArray(w * h * 4); for (let k = 0; k < w * h; k++) a.set(f(k), k * 4); return a; };
  const world = gridFromPixels(level('world', [0, 40, 1, 41], 2, 2, 1, 10, { whole_world: true }), px(2, 2, () => [255, 128, 255, 255]));
  const fine = gridFromPixels(level('france', [0, 40, 1, 41], 21, 21, 0.05, 5), px(21, 21, (k) => (k === 440 ? [0, 0, 0, 255] : [128, 255, 255, 255])));
  const out = [0, 0], at = (grids, lon, lat) => (sampleWind(grids, lon, lat, out) ? out.map((x) => +x.toFixed(1)) : null);
  let wrong = null;
  try { gridFromPixels(level('europe', [0, 0, 1, 1], 3, 3, 0.5, 5), new Uint8ClampedArray(8)); } catch (err) { wrong = err.message; }
  const field = { status: 'ok', levels: i.levels };
  return {
    world: [+world.u[0].toFixed(1), +world.v[0].toFixed(1), world.ramp], fine: [+fine.u[0].toFixed(1), +fine.v[0].toFixed(1), Number.isNaN(fine.u[440]), +fine.ramp.toFixed(2)],
    order: finestFirst([world, fine]).map((g) => g.id), wrong,
    inside: at([fine, world], 0.5, 40.5), edge: at([fine, world], 0.9, 40.5), nodeless: at([fine, world], 0.99, 40.01), wrapped: at([world], 360.5, 40.5), outside: at([fine], 3, 40.5),
    wanted: [[2, [-10, 35, 10, 50]], [4, [-10, 35, 10, 50]], [6, [-2, 43, -1, 44]], [6, [100, 10, 110, 20]]].map(([z, v]) => levelsWanted(field, v, z).map((l) => l.id)),
    off: levelsWanted({ status: 'off', levels: [] }, [0, 0, 1, 1], 6),
    looks: [0, 11.2, 16.7, 30].map((ms) => [flowClass(ms), +flowAlpha(ms).toFixed(2)]), counts: [flowCount(100, 100), flowCount(446, 514), flowCount(3000, 3000)],
    hour: nearestHour(i.now_ms),
  };
"""


def test_a_grid_read_from_its_image_and_the_wind_at_a_point() -> None:
    out = run(GRIDS, {"levels": LEVELS})
    assert out["world"] == [10, 0, 0] and out["fine"] == [0, 5, True, 0.4]  # the world goes round; a finer grid fades over 8 steps
    assert out["order"] == ["france", "world"] and out["wrong"] == "the image of europe is not 3 x 3"
    # The finest grid wins inside, fades into the coarser one near its edge, and gives way where a node has no value.
    assert out["inside"] == [0, 5] and out["edge"] == [7.5, 1.3] and out["nodeless"] == [10, 0] and out["outside"] is None
    assert out["wrapped"] == [10, 0]  # a longitude past the antimeridian, on the grid that goes round the world
    # The world always; Europe from zoom 3, France from zoom 5, each over its box.
    assert out["wanted"] == [["world"], ["world", "europe"], ["world", "europe", "france"], ["world"]] and out["off"] == []
    # The quiet ink below 39 km/h, then the colours of 39 and 62; fainter for a breeze; one trail per 650 px², 150 to 3000.
    assert out["looks"] == [[0, 0.2], [1, 0.54], [1, 0.66], [2, 0.66]] and out["counts"] == [150, 353, 3000]
    assert out["hour"] == FIELD["valid_utc"]


FLOW = r"""
  // A fake of the trails: what the card asks of them.
  const made = [];
  WindFlow = class { constructor(map, colours, still) { this.grids = []; this.running = false; this.colours = colours; this.gone = false; made.push(this); }
    setGrids(g) { this.grids = g.map((x) => x.id); } run(on) { this.running = on; } recolour(c) { this.colours = c; } destroy() { this.gone = true; } };
  imagePixels = async (blob, level) => new Uint8ClampedArray(level.width * level.height * 4).fill(200);
  const asked = [], fetched = [];
  let zoom = 6;
  const map = { getZoom: () => zoom, getBounds: () => ({ getWest: () => -2, getSouth: () => 43, getEast: () => -1, getNorth: () => 44 }) };
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _glReady: true, _page: 'map', isConnected: true, _dark: true, _mapOn: { towns: false, flow: true, wind: false },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' }, _render() {},
    _hass: { callWS: async (m) => { asked.push(m); return i.answer; }, fetchWithAuth: async (url) => { fetched.push(url); return { ok: true, status: 200, blob: async () => ({}) }; } } });
  const settle = async () => { for (let k = 0; k < 6; k++) await new Promise((r) => setTimeout(r, 0)); };
  const state = () => ({ grids: made[0]?.grids, running: made[0]?.running, gone: made[0]?.gone ?? null });
  card._flowSync(); await settle();
  const first = { asked: asked.map((m) => [m.type, m.entry_id]), fetched: [...fetched], ...state(), made: made.length };
  zoom = 2; card._flowSync(); const far = state();
  zoom = 6; card._flowSync();
  document.hidden = true; card._flowSync(); const hidden = state();
  document.hidden = false; card._flowSync(); const back = state();
  card._page = 'home'; card._flowSync(); const otherPage = state(); card._page = 'map';
  card.isConnected = false; card._flowSync(); const away = state(); card.isConnected = true; card._flowSync();
  __now += 9 * 60 * 1000; card._flowSync(); await settle(); const nine = asked.length;   // kept 10 minutes
  __now += 2 * 60 * 1000; card._flowSync(); await settle(); const eleven = asked.length;
  card._mapOn.flow = false; card._flowSync(); const off = { ...state(), engine: card._flowEngine };
  return { first, far, hidden, back, otherPage, away, nine, eleven, off, refetched: fetched.length, made: made.length };
"""


def test_the_trails_follow_the_page_and_stop_when_it_is_not_seen() -> None:
    out = run(FLOW, {"answer": ANSWER})
    first = out["first"]
    assert first["asked"] == [["vigie/card/wind_field", "e1"]] and first["made"] == 1
    assert first["fetched"] == [level["image"] for level in LEVELS]  # with the screen's login, at Home Assistant's address
    assert first["grids"] == ["france", "europe", "world"] and first["running"] is True
    assert out["far"]["grids"] == ["world"]  # zoomed out: the world alone
    assert out["hidden"]["running"] is False and out["back"]["running"] is True  # the browser's tab hidden, then shown again
    assert out["otherPage"]["running"] is False and out["away"]["running"] is False  # another page; the card off the screen
    assert out["nine"] == 1 and out["eleven"] == 2  # the list asked again after 10 minutes
    assert out["refetched"] == 3  # the images are read once for every card of the page
    assert out["off"]["gone"] is True and out["off"]["engine"] is None and out["made"] == 1


BADGES = r"""
  // A map whose pixels are degrees: x = (lon + 2) * 400, y = (44 - lat) * 400, 400 x 500 px around Biarritz.
  const project = ([lon, lat]) => ({ x: (lon + 2) * 400, y: (44 - lat) * 400 });
  let html = '';
  const kids = [];
  const box = { clientWidth: 400, clientHeight: 500, get children() { return kids; },
    set innerHTML(h) { html = h; kids.length = 0; for (let n = h.split('<button').length - 1; n > 0; n--) kids.push({ style: {} }); } };
  const asked = [];
  let bounds = [-2, 42.75, -1, 44];
  const map = { getZoom: () => 9, project, getBounds: () => ({ getWest: () => bounds[0], getSouth: () => bounds[1], getEast: () => bounds[2], getNorth: () => bounds[3] }) };
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _glReady: true, _page: 'map', isConnected: true, _lang: 'fr', _mapOn: { towns: false, flow: false, wind: true },
    _mapBox: { querySelector: (s) => (s === '.carte-wind' ? box : null) }, _config: { type: 'custom:vigie-card', entry_id: 'e1' }, _render() {},
    _mapTownsLayout() {}, _hass: { callWS: async (m) => { asked.push(m); return { language: 'fr', points: i.points, measured_utc: 1795352400, stale: false, attribution: 'Source: Météo-France', available: true }; } } });
  card._mapC = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
  const settle = async () => { for (let k = 0; k < 4; k++) await new Promise((r) => setTimeout(r, 0)); };
  card._windSync(); await settle();
  const first = { asked: asked.map((m) => m.bbox), html, moved: kids.map((k) => k.style.transform), boxes: card._windBoxes };
  card._windSync(); await settle();                           // the same view: not asked again
  bounds = [-1.9, 42.8, -1.1, 43.9]; card._windSync(); await settle();   // a small move, still inside the box asked
  const still = asked.length;
  bounds = [2, 45, 3, 46]; card._windSync(); await settle();  // another view
  const moved = asked.map((m) => m.bbox);
  __now += 6 * 60 * 1000 + 1; card._windSync(); await settle();
  return { first, still, moved, later: asked.length, name: [mfStationName('OUESSANT-STIFF'), mfStationName('ST GIRONS'), mfStationName("L'ILE-ROUSSE")] };
"""


def test_the_badges_of_the_wind_measured() -> None:
    near = {**CAPBRETON, "id": "near", "name": "NEAR", "lat": CAPBRETON["lat"] - 0.01, "kmh": 20.0}  # would touch Capbreton's
    calm = {**STATIONS[2], "from_deg": None}
    points = [p for p in (*STATIONS[:2], calm, near) if p]
    out = run(BADGES, {"points": points})
    first = out["first"]
    # The box asked: whole degrees around the view with a margin, so that a small move asks nothing new.
    assert first["asked"] == [[-3, 41, 0, 45]]
    html = first["html"]
    ids = re.findall(r'data-wind="([^"]+)"', html)
    assert ids == ["40065002", "64189001", calm["id"]]  # the strongest first; "near" touched Capbreton's badge
    labels = re.findall(r'aria-label="([^"]+)"', html)
    assert labels[0] == "Capbreton : Vent 52 km/h d’ouest, Rafales 72 km/h"
    assert ", sans direction" in labels[2] and "<path transform=" not in html.split(f'data-wind="{calm["id"]}"')[1]  # calm: no beak
    # 52 km/h: the fourth step, from 50; the gust in small when it is 15 km/h above the mean
    assert 'fill="var(--w4)"' in html and '<span class="gust">72</span>' in html and "<circle" in html
    assert first["moved"][0] == f"translate({round((CAPBRETON['lon'] + 2) * 400)}px,{round((44 - CAPBRETON['lat']) * 400)}px) translate(-50%,-50%)"
    assert len(first["boxes"]) == 3  # the pills of the towns keep off them
    assert out["still"] == 1 and out["moved"][-1] == [1, 44, 4, 47] and out["later"] == 3
    assert out["name"] == ["Ouessant-Stiff", "St Girons", "L'Ile-Rousse"]


def test_the_sheet_of_a_station_and_of_a_buoy() -> None:
    on = {"towns": True, "flow": False, "wind": True}
    sheet = text(render(point=PARIS, extra={"mapLayers": on, "mapSelected": {"wind": CAPBRETON}})["page"])
    assert sheet.startswith("Capbreton Station à 11 m · mesure de ")  # the page has no chips of activities over the map any more
    assert "Vent 52 km/h d’ouest Rafales 72 km/h Mesuré, pas une prévision : la moyenne sur 10 minutes ; le bec montre où va le vent." in sheet
    buoy = render(point=PARIS, extra={"mapLayers": on, "mapSelected": {"wind": GASCOGNE}})["page"]
    assert "Bouée Gascogne Bouée au large · mesure de " in text(buoy) and "<rect " in buoy  # a buoy is a rounded square
    english = text(render(point=PARIS, lang="en", extra={"mapLayers": on, "mapSelected": {"wind": GASCOGNE}})["page"])
    assert "Gascogne buoy Offshore buoy · measured at " in english and "Wind 24 km/h from the" in english
