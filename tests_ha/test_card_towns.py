"""The weather of the towns on the card's Map page (the pills of the website's home map, vigie-web#164, sketch B of 2026-11-28):
the layers' button and its menu, the bar of the moments, what a pill shows at each moment, the sheet of a town, and the towns of
a view read from the background's tiles, asked once through ``vigie/card/towns`` and drawn apart.

The weather is what the integration makes (``towns.town_weather``) of a real answer of ``/v1/points`` for five cells of the
Basque coast (``points_basque_2026-11-28.json``). The page is drawn by Node outside a browser; MapLibre is a fake map whose
pixels are degrees, the real one is tried in a real Home Assistant by the ``card`` job.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE
from custom_components.vigie.towns import cell_of, town_weather

from .conftest import recorded
from .test_card_map import render
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

POINTS = recorded("points_basque_2026-11-28.json")
NOW = POINTS["server_utc"]  # 2026-11-28 at 15:49:56 UTC, 16 h 49 in the Basque Country
WEATHER = {f"{p['lat']:.2f},{p['lon']:.2f}": town_weather(p) for p in POINTS["places"]}
BIARRITZ = WEATHER["43.50,-1.55"]
PARIS = {"utc_offset_s": 3600}  # the clock of the place of the card: the labels of the bar do not hang on the machine's

# The layer of the pills, without a browser: what the card puts in it and takes away, `html` what is seen of it.
TOWNS_BOX = r"""
globalThis.townsBox = (clientWidth, clientHeight) => {
  const kids = [], seen = () => kids.filter((k) => !k.classes.has('out') && !k.classes.has('veil'));
  return { clientWidth, clientHeight, kids, seen, get lastElementChild() { return kids[kids.length - 1]; },
    get html() { return seen().map((k) => `<button data-town="${k.id}" aria-label="${k.label}">${k.innerHTML}</button>`).join(''); },
    insertAdjacentHTML(where, h) {
      const el = { id: h.match(/data-town="([^"]*)"/)[1], innerHTML: '', label: '', style: {}, classes: new Set(), setAttribute(k, v) { this.label = v; }, remove() { kids.splice(kids.indexOf(el), 1); } };
      el.classList = { add: (c) => el.classes.add(c), toggle: (c, on) => { if (on) el.classes.add(c); else el.classes.delete(c); } };
      kids.push(el);
    } };
};
"""


def run(script: str, data: dict[str, Any]) -> Any:
    """Run ``script`` (an async function body, ``i`` its input) in the card's context, at ``i.now_ms``."""
    runner = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, setTimeout, clearTimeout, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`var __now = ${Number(input.now_ms)}; Date.now = () => __now;`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
vm.runInContext(process.argv[3], context);
context.__input = input;
Promise.resolve(vm.runInContext(`(async (i) => {` + process.argv[2] + `})(__input)`, context)).then((out) => process.stdout.write(JSON.stringify(out)));
"""
    result = subprocess.run(["node", "-e", runner, str(CARD_FILE), script, TOWNS_BOX], input=json.dumps({"now_ms": NOW * 1000, **data}),
                            capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_layers_button_its_menu_and_the_bar_of_the_moments() -> None:
    page = render(point=PARIS)["page"]  # 2026-11-28 at 12 h 05
    assert 'data-layers aria-expanded="false" aria-label="Calques"' in page and "clq-menu" not in page
    bar = page[page.index('<div class="vt-moments"'):]
    assert bar.count("data-moment=") == 8 and 'aria-pressed="true" data-moment="0"' in bar
    assert text(bar).startswith("Maintenant 15 h 18 h 21 h Demain 8 h Demain 14 h Lun 30 Mar 1")
    assert text(render(point=PARIS, lang="en")["page"]).count("Now 15:00 18:00 21:00 Tomorrow 08:00 Tomorrow 14:00 Mon 30 Tue 1") == 1
    assert 'aria-pressed="true" data-moment="6"' in render(point=PARIS, extra={"townMoment": 6})["page"]
    # the menu: the towns' layer, on at first; off, no bar; its pause said under it
    menu = render(extra={"mapMenu": True})["page"]
    assert 'aria-expanded="true"' in menu and 'role="menuitemcheckbox" aria-checked="true" data-layer="towns"' in menu and "Calques Météo des villes" in text(menu)
    off = render(extra={"mapMenu": True, "mapLayers": {"towns": False}})["page"]
    assert 'aria-checked="false" data-layer="towns"' in off and "vt-moments" not in off
    paused = render(extra={"mapMenu": True, "townsPaused": True})["page"]
    assert "Météo des villes En pause : le serveur public limite les lectures de l’heure." in text(paused)
    # an integration without the command: no layer to show, no button; the map not drawn yet, or a sheet open: no bar
    assert "data-layers" not in render(extra={"townsAvailable": False, "flowOff": True, "windOff": True, "tideOff": True, "radarOff": True})["page"]
    loading = render(state="loading")["page"]
    assert "data-layers" not in loading and "vt-moments" not in loading
    assert "vt-moments" not in render(town={"name": "Biarritz", "lat": 43.4832, "lon": -1.5586, "weather": BIARRITZ})["page"]


def test_what_a_town_shows_at_each_moment() -> None:
    w, hours = BIARRITZ, BIARRITZ["hourly"]

    def wet_hours(n: int) -> dict[str, float]:
        return {"precipitation_mm": [0.6, 1.4, 0.4][n]} if n < 3 else {}

    out = run("""
      const m = townMoments(Math.floor(Date.now() / 1000));
      return { moments: m, read: m.map((x) => townReadAt(i.w, x, Math.floor(Date.now() / 1000))), wet: townReadAt(i.wet, m[0], Math.floor(Date.now() / 1000)),
        wetRadar: townReadAt(i.wet_radar, m[0], Math.floor(Date.now() / 1000)),
        windy: townReadAt(i.windy, m[0], Math.floor(Date.now() / 1000)), mean: townReadAt(i.mean, m[0], Math.floor(Date.now() / 1000)),
        calm: townReadAt(i.calm, m[0], Math.floor(Date.now() / 1000)), far: townReadAt(i.w, { kind: 'day', days: 9 }, Math.floor(Date.now() / 1000)),
        cell: townCell(43.4832, -1.5586), cell2: townCell(-21.1151, 55.5364), key: cellKey(townCell(43.4832, -1.5586)),
        names: [townOf({ class: 'city', name: 'Baiona', 'name:fr': 'Bayonne', name_en: 'Bayonne' }, [-1.47, 43.49], 'fr'),
          townOf({ class: 'town', name: 'Donostia', 'name:latin': 'Donostia' }, [-1.98, 43.32], 'fr'),
          townOf({ class: 'village', name: 'Biarritz', name_en: 'Biarritz' }, [-1.56, 43.48], 'en'),
          townOf({ class: 'hamlet', name: 'Ilbarritz' }, [-1.57, 43.46], 'fr'), townOf({ class: 'suburb', name: 'Saint-Esprit' }, [-1.47, 43.5], 'fr')] };
    """, {"w": w, **{k: {**w, "current": {**w["current"], **cur}, "hourly": [{**h, **(more(n) if callable(more) else {})} for n, h in enumerate(hours)],
                         **extra}
                     for k, cur, more, extra in (
                         ("wet", {}, wet_hours, {"rain_nowcast": None}),  # no nowcast: the model's 3 hours
                         ("wet_radar", {}, wet_hours, {}),  # the recorded nowcast (PIAF), dry over its hour
                         ("windy", {"gust_kmh": 52, "wind_deg": 250}, None, {}),
                         ("mean", {"gust_kmh": None, "wind_kmh": 31}, lambda n: {"wind_gust_kmh": None}, {}),  # no gust known: the mean wind
                         ("calm", {"gust_kmh": 44, "wind_kmh": 29}, None, {}))}})
    nxt = NOW - NOW % 3600 + 3600
    assert [m["kind"] for m in out["moments"]] == ["now", "hour", "hour", "hour", "local", "local", "day", "day"]
    assert [m.get("t") for m in out["moments"][1:4]] == [nxt + 2 * 3600, nxt + 5 * 3600, nxt + 8 * 3600]  # 18 h, 21 h and 0 h UTC
    now, *later = out["read"]
    assert now == {"kind": "couvert", "temp": w["current"]["temp_c"], "low": None, "rain": 0, "wind": None, "deg": w["current"]["wind_deg"]}
    at = {h["time_utc"]: h for h in hours}
    for read, t in zip(later[:3], (nxt + 2 * 3600, nxt + 5 * 3600, nxt + 8 * 3600), strict=True):
        assert read["temp"] == at[t]["temp_c"] and read["deg"] == at[t]["wind_deg"]
    # tomorrow at 8 and 14 h at the town's clock (UTC+1), the two days after with their highest and lowest
    assert later[3]["temp"] == at[1_795_935_600]["temp_c"]  # 2026-11-29 at 7:00 UTC, 8 h there
    assert later[4]["temp"] == at[1_795_935_600 + 6 * 3600]["temp_c"]
    days = {d["date"]: d for d in w["daily"]}
    for read, date in zip(later[5:], ("2026-11-30", "2026-12-01"), strict=True):
        assert (read["temp"], read["low"], read["rain"]) == (days[date]["tmax"], days[date]["tmin"], days[date]["rain_mm"])
    assert out["far"] is None  # past the days of the forecast
    night = {"temp_c": 3.5, "time_utc": NOW, "whole": True}
    place = next(p for p in POINTS["places"] if town_weather(p) == w)  # through what the integration keeps of the answer
    told = town_weather({**place, "daily": [{**d, "night_low": night, "day_high": {**night, "temp_c": 8.5}} for d in place["daily"]]})
    read = run("return townReadAt(i.w, { kind: 'day', days: 2 }, Math.floor(Date.now() / 1000));", {"w": told})
    assert (read["temp"], read["low"]) == (8.5, 3.5)  # the low of the night and the high of the daylight, when given
    # the rain of 3 hours from the moment, the gust from 45 km/h, else the mean wind from 30
    assert out["wet"]["rain"] == pytest.approx(2.4) and out["windy"]["wind"] == 52 and out["windy"]["deg"] == 250
    # with the nowcast, as on the website (vigie-web `nowcastRainMm`): its dry hour (12 steps of 5 minutes from 15:45 UTC, to
    # 16:45), then the model's hours that start after it, 17 h only (0.4 mm); not the 15 and 16 h of the model
    assert w["rain_nowcast"]["start_utc"] == NOW - NOW % 300 and len(w["rain_nowcast"]["rate_5m_mm_h"]) == 12
    assert out["wetRadar"]["rain"] == pytest.approx(0.4)
    assert out["mean"]["wind"] == 31 and out["calm"]["wind"] is None
    assert out["cell"] == list(cell_of(43.4832, -1.5586)) and out["cell2"] == list(cell_of(-21.1151, 55.5364)) and out["key"] == "43.50,-1.55"
    assert out["names"] == [{"name": "Bayonne", "lat": 43.49, "lon": -1.47}, {"name": "Donostia", "lat": 43.32, "lon": -1.98},
                            {"name": "Biarritz", "lat": 43.48, "lon": -1.56}, None, None]


def test_a_pill_its_drop_its_gust_and_its_width() -> None:
    out = run("""
      const c = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
      const pill = (r) => ({ html: pillHtml(c, 'Anglet', r), label: pillLabel(c, 'Anglet', r), w: pillWidth(r, 'Anglet') });
      return { plain: pill({ kind: 'couvert', temp: 14.6, low: null, rain: 0.1, wind: null, deg: 143 }),
        wet: pill({ kind: 'pluie', temp: 14.2, low: null, rain: 2.44, wind: 52, deg: 250 }),
        day: pill({ kind: 'eclaircies', temp: 15.5, low: 6.8, rain: 12.3, wind: null, deg: null }),
        long: pillWidth(null, 'Saint-Jean-de-Luz-sur-la-Nivelle-et-Ailleurs') };
    """, {})
    plain, wet, day = out["plain"], out["wet"], out["day"]
    assert plain["html"].startswith('<span class="tpl"><svg') and ">15°</b></span>" in plain["html"] and '<span class="nm">Anglet</span>' in plain["html"]
    assert "dr" not in plain["html"] and plain["w"] == 62 and plain["label"] == "Anglet : 15°"
    assert 'class="rn"' in wet["html"] and "</svg>2,4</span>" in wet["html"] and 'class="wd"' in wet["html"] and "rotate(430deg)" in wet["html"] and "</svg>52</span>" in wet["html"]
    assert wet["w"] == 62 + 36 + 34 and wet["label"] == "Anglet : 14°, pluie 2,4 mm, rafales 52 km/h"
    assert '<span class="lo"' in day["html"] and ">7°</span>" in day["html"] and "</svg>12</span>" in day["html"] and day["w"] == 62 + 22 + 36
    assert out["long"] == 150


def test_a_day_under_half_a_millimetre_is_dry_on_its_pill_and_in_the_sheet_as_on_the_strips() -> None:
    """The strips said "sec" under 0.5 mm, the sheet of the same town "0,3 mm" and its pill drew a drop from 0.2 mm."""
    def of(mm: float | None, chance: int = 20) -> dict[str, Any]:
        weather = {**BIARRITZ, "daily": [{**d, "rain_mm": mm, "rain_probability_pct": chance} for d in BIARRITZ["daily"]]}
        out = run("""
          const c = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
          const r = townReadAt(i.w, { kind: 'day', days: 2 }, i.now_ms / 1000);
          return { html: pillHtml(c, 'Anglet', r), label: pillLabel(c, 'Anglet', r), w: pillWidth(r, 'Anglet'),
            hours: pillHtml(c, 'Anglet', { ...r, whole: false }) };
        """, {"w": weather})
        town = {"name": "Biarritz", "lat": 43.5, "lon": -1.55, "weather": weather}
        return {**out, "sheet": text(render(town=town, now_ms=NOW * 1000)["page"])}

    dry, wet = of(0.4), of(0.5)
    assert 'class="rn"' not in dry["html"] and "pluie" not in dry["label"] and dry["w"] == 62 + 22
    assert 'class="rn"' in wet["html"] and "pluie 0,5 mm" in wet["label"] and wet["w"] == 62 + 22 + 36
    assert 'class="rn"' in dry["hours"]  # the 3 hours of a moment keep their 0.2 mm
    today = f"Aujourd’hui {round(BIARRITZ['daily'][0]['tmax'])}° {round(BIARRITZ['daily'][0]['tmin'])}°"
    assert f"{today} sec" in dry["sheet"] and f"{today} 0,5 mm" in wet["sheet"]
    likely, unknown = of(0.4, 98)["sheet"].replace("\u00a0", " "), of(None)["sheet"]
    assert f"{today} 98 %" in likely and f"{today} sec" not in likely and f"{today} sec" not in unknown


def test_the_sheet_of_a_town() -> None:
    town = {"name": "Biarritz", "lat": 43.4832, "lon": -1.5586, "weather": BIARRITZ}
    page = render(town=town, now_ms=NOW * 1000)["page"]
    words = text(page)
    hours, today = BIARRITZ["hourly"], BIARRITZ["daily"][0]
    assert "Biarritz Maintenant · 16 h 49 15° Couvert ressenti 15° · humidité 72 % 2 km/h du sud-est · rafales 5" in words
    assert "Pas de pluie dans l’heure" in words and 'data-day-open' not in page  # the rain of the hour opens nothing here
    cols = page[page.index('<div class="thrs">'):page.index('<div class="tday">')]
    assert len(re.findall(r'class="thr( first)?"', cols)) == 6 and cols.count('class="thr first"') == 1
    assert text(cols).split(" ")[::4][:6] == ["16", "17", "18", "19", "20", "21"]  # its hours, at its clock
    assert [f"{round(h['temp_c'])}°" for h in hours[:6]] == [w for w in text(cols).split(" ") if w.endswith("°")]
    assert f"Aujourd’hui {round(today['tmax'])}° {round(today['tmin'])}° sec" in words
    assert "data-sheet-close" in page and 'role="dialog" aria-label="Biarritz"' in page


TOWNS = r"""
  // A map whose pixels are degrees: x = (lon + 2) * 400, y = (44 - lat) * 400, 400 x 500 px around Biarritz.
  const project = ([lon, lat]) => ({ x: (lon + 2) * 400, y: (44 - lat) * 400 });
  const feature = (p, lon, lat) => ({ properties: p, geometry: { type: 'Point', coordinates: [lon, lat] } });
  const features = i.features.map((f) => feature(f.p, f.lon, f.lat));
  const asked = [], sources = { pins: { data: null, setData(d) { this.data = d; } } }, images = {};
  const map = { getZoom: () => 10, project, getSource: (id) => sources[id], hasImage: (id) => id in images, addImage: (id) => { images[id] = 1; },
    getStyle: () => ({ layers: [{ id: 'water_name', type: 'symbol', source: 'openmaptiles', 'source-layer': 'water_name' },
      { id: 'label_village', type: 'symbol', source: 'openmaptiles', 'source-layer': 'place' }] }),
    querySourceFeatures: (source, o) => (source === 'openmaptiles' && o.sourceLayer === 'place' ? features : []) };
  const box = townsBox(400, 500), kids = box.kids;
  const card = Object.create(VigieCard.prototype);
  Object.assign(card, { _gl: map, _lang: 'fr', _mapBox: { querySelector: (s) => (s === '.carte-towns' ? box : null) },
    _config: { type: 'custom:vigie-card', entry_id: 'e1' },
    _hass: { callWS: async (m) => { if (m.type === 'vigie/card/towns_now') throw { code: 'unknown_command' }; asked.push(m); return { language: 'fr', attribution: 'Source: Météo-France', retry_s: 120, paused: false,
      towns: m.at.map(([lat, lon]) => ({ lat, lon, weather: i.weather[`${lat.toFixed(2)},${lon.toFixed(2)}`] || null })) }; } } });
  card._mapC = makeContext('fr', true, 480, { point: null }, { type: 'custom:vigie-card' });
  const settle = () => new Promise((r) => setTimeout(r, 0));
  card._mapTowns(); await settle();
  const first = { asked: asked.map((m) => m.at), html: box.html, room: sources.pins.data?.features.map((f) => f.properties), moved: box.seen().map((k) => k.style.transform) };
  card._mapTowns(); await settle();                 // the same towns in view: not asked again
  card._fetchTowns(true); await settle();           // nor before the time the integration said
  const before = asked.length;
  __now += 121 * 1000; card._fetchTowns(true); await settle();
  card._townMoment = 6; card._mapTownsLayout();     // the day after tomorrow: the highest and the lowest
  return { first, before, after: asked.length, entry: asked[0].entry_id, day: box.html, attribution: card._townsAttr };
"""


def test_the_towns_in_view_asked_once_and_drawn_apart() -> None:
    def place(cls: str, name: str, lon: float, lat: float, **more: Any) -> dict[str, Any]:
        return {"p": {"class": cls, "name": name, **more}, "lon": lon, "lat": lat}

    features = [
        place("city", "Baiona", -1.4748, 43.52, rank=4, **{"name:fr": "Bayonne"}),     # the first: a city of a lower rank
        place("city", "Baiona", -1.4748, 43.52, rank=4, **{"name:fr": "Bayonne"}),     # the same, from another tile
        place("town", "Anglet", -1.5150, 43.4850, rank=8),                              # its pill would touch Bayonne's
        place("city", "Dax", -1.0536, 43.676, rank=5),                                  # near the right side: its pill moved in
        place("town", "Hossegor", -1.43, 43.66, rank=10),                           # a cell the API did not read: its name alone
        place("village", "Ciboure", -1.6700, 43.3800, rank=12),
        place("hamlet", "Ilbarritz", -1.5700, 43.4600),                                 # not a town
        place("city", "Pau", -0.3700, 43.3000, rank=5),                                 # out of view
        place("city", "Boucau", -1.4900, 43.9900, rank=6),                              # too near the top for its pill
    ]
    out = run(TOWNS, {"features": features, "weather": WEATHER})
    first = out["first"]
    # one request: the cells of the four towns drawn, the most important first, those a side moves in (Dax) last
    assert first["asked"] == [[[43.5, -1.45], [43.65, -1.45], [43.4, -1.65], [43.7, -1.05]]] and out["entry"] == "e1"
    pills = first["html"]
    assert [p.split('"')[0] for p in pills.split('data-town="')[1:]] == ["Baiona@43.520,-1.475", "Dax@43.676,-1.054", "Hossegor@43.660,-1.430", "Ciboure@43.380,-1.670"]  # names and places of towns: vie-privee-ok
    temps = [round(WEATHER[k]["current"]["temp_c"]) for k in ("43.50,-1.45", "43.70,-1.05", "43.40,-1.65")]
    assert re.findall(r'aria-label="([^"]+)"', pills) == [f"Bayonne : {temps[0]}°", f"Dax : {temps[1]}°", "Hossegor", f"Ciboure : {temps[2]}°"]
    assert '<span class="nm">Bayonne</span>' in pills and "Anglet" not in pills and '<span class="tpl none"></span><span class="nm">Hossegor</span>' in pills
    # each pill above its point (7 px under its name), Dax moved in from the side by 12 px; their room kept on the map, so that
    # no name of the background goes under them
    assert first["moved"] == [f"translate({x}px,{y}px) translate(-50%,-100%)" for x, y in ((210, 199), (367, 137), (228, 143), (132, 255))]
    assert first["room"] == [{"img": f"vigie-room-{w}x44", "anchor": "bottom", "off": off} for w, off in ((64, [0, 7]), (104, [0, 7]), (64, [0, 7]), (64, [-12, 7]))]
    # asked again only when the integration said (`retry_s`: 120 s)
    assert out["before"] == 1 and out["after"] == 2 and out["attribution"] == "Source: Météo-France"
    assert out["day"].count('<span class="lo"') == 3
